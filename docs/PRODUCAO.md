# Produção — implantação e operação

Revisão: 14/12/2026. Aplicação publicada em
[bookvault.gabrielweil.cloud](https://bookvault.gabrielweil.cloud/).
Este roteiro substitui o Compose local para a VPS. As seções 1 a 4 registram a
instalação inicial; não repetir criação de papéis ou restauração em banco existente.

## Estado confirmado da implantação

- Ubuntu 24.04 LTS, usuário administrativo com sudo, SSH por chave e root remoto
  desabilitado; UFW ativo com TCP 22/80/443 liberados, conforme testes do estudante.
- Dois contêineres saudáveis: API/frontend e PostgreSQL 18 com volume persistente.
- Credenciais separadas, oito tabelas restauradas pertencendo a `bookvault_app`;
  privilégios administrativos consultados como falsos. Conexão TCP pela aplicação
  confirmou usuário correto e oito livros. Banco sem mapeamento de porta no host.
- Backup completo transferido por SCP, SHA-256 conferido e restauração concluída
  sem erro. Contagens das oito tabelas corresponderam ao backup; isso, isoladamente,
  não constitui comparação integral dos registros da VPS.
- Caddy instalado no host, configuração validada e serviço ativo; HTTP retorna 308
  para HTTPS. Health público retornou `{"status":"ok"}`. HEAD na raiz retornou
  405 porque essa rota aceita GET; o navegador abriu a aplicação normalmente.
- O estudante confirmou login com duas contas e testes públicos de adição,
  edição e remoção, mantendo perfil e biblioteca de cada conta. Não atribuir a esses
  testes uma auditoria de segurança nem afirmar cobertura pública de todos os casos.
- IP público observado nos logs após corrigir a variável de confiança; requisição
  externa com `X-Forwarded-For: 203.0.113.123` manteve o IP real, sem aceitar o
  endereço forjado. Healthchecks internos continuam identificados por loopback.
- Testes TCP externos pelo estudante: 443 acessível, 8000 e 5432 inacessíveis.
- Cookie conferido no navegador: Secure/HttpOnly marcados e SameSite=Lax.
  Após Sair, cookie desapareceu e F5 manteve a tela de login. Isso confirma o
  fluxo visual de saída; replay do cookie revogado foi coberto pela suíte local/CI,
  não repetido como teste público nesta etapa. Nenhum valor de cookie é documentado.

## Caddy e acesso público

Configuração aplicada em `/etc/caddy/Caddyfile` no host:

```caddyfile
bookvault.gabrielweil.cloud {
    reverse_proxy 127.0.0.1:8000
}
```

Caddy gerencia certificado/renovação e encaminha as requisições. A configuração do
host não é enviada automaticamente pelo Git. Ao modificá-la, preservar backup,
validar com `sudo caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile`
e somente então executar `sudo systemctl reload caddy`.

Na VPS, `.env.producao.app` recebeu `FORWARDED_ALLOW_IPS=172.16.1.1`, gateway
consultado da rede Compose desta instalação. Não copiar cegamente esse IP para
outras instalações: ele pode mudar se a rede for recriada. A configuração foi
aplicada recriando a API. Inicialmente a linha estava comentada com `#`, e o
contêiner não recebia a variável. Após remover o comentário e recriar apenas a
API, `printenv FORWARDED_ALLOW_IPS` confirmou o valor; logs passaram a exibir IPs
públicos. Cabeçalho forjado foi testado e não substituiu o IP real. Não usar `*`.

Local e produção não sincronizam dados. Cadastros no site ficam na VPS; o backup
local usado na transferência é uma fotografia anterior, não um backup contínuo.

Validação local desta etapa: Compose analisado sem resolver arquivos privados;
confirmados banco sem porta, bind local da API e ambientes distintos. SQL ensaiado
em banco PostgreSQL temporário: criação das oito tabelas e escrita permitidas ao
papel da aplicação, privilégios especiais desativados e CREATE ROLE rejeitado.
O ensaio foi desfeito e o banco temporário removido. Restauração com ownership,
autenticação por senha e publicação HTTPS foram depois executadas na VPS conforme
o estado acima; não confundir o ensaio local com uma comparação integral remota.

## Estrutura

Usar `compose.producao.yaml` isoladamente, nunca como override de `compose.yaml`.
Projeto `book-vault-producao`, volume `book-vault-producao_postgres-data`.
PostgreSQL 18 sem porta publicada; API/frontend em `127.0.0.1:8000`.
O proxy HTTPS está no host. Banco e aplicação recebem arquivos
de credenciais distintos. Compose 2.30+ é necessário para `env_file: format: raw`.
Os valores são literais depois de `=`, sem aspas externas, preservando `$`.

`bookvault_app` não é superusuário e não pode criar bancos/papéis, replicar nem
ignorar RLS. Será dono das tabelas e terá CREATE em `public`, pois a aplicação
atual cria/verifica a estrutura ao iniciar. NÃO é um papel restrito só a CRUD.
Separar migrações da execução da aplicação ficará para uma evolução futura.
O usuário sudo/Docker continua tendo acesso administrativo ao host.

## 1. Arquivos privados na VPS

Depois de receber os novos arquivos pelo Git, na pasta do projeto:

```bash
umask 077
cp -n .env.producao.postgres.example .env.producao.postgres
cp -n .env.producao.app.example .env.producao.app
chmod 600 .env.producao.postgres .env.producao.app
nano .env.producao.postgres
nano .env.producao.app
sudo docker compose -f compose.producao.yaml config --quiet
```

`cp -n` preserva arquivos existentes. Escolher duas senhas fortes diferentes,
sem enviar ao chat ou colocá-las em comandos. Preservar nomes do banco/papéis
dos exemplos. Não usar `config` sem `--quiet`, pois imprimiria os segredos.
Os arquivos preenchidos são ignorados pelo Git; só os exemplos são versionados.

## 2. Iniciar somente o banco novo

Após revisão, executar apenas no novo ambiente:

```bash
sudo docker compose -f compose.producao.yaml up -d --wait postgres
sudo docker compose -f compose.producao.yaml exec -T postgres psql -U bookvault_admin -d book_vault -v ON_ERROR_STOP=1 < deploy/preparar_permissoes.sql
sudo docker compose -f compose.producao.yaml exec postgres psql -U bookvault_admin -d book_vault
```

Dentro do psql:

```text
\password bookvault_app
\q
```

Digitar a mesma senha guardada em `.env.producao.app`. `\password` evita senha
literal no histórico. Se o papel já existir ou ocorrer erro, parar e revisar.
Não apagar banco, papel ou volume para repetir. Variáveis POSTGRES_* inicializam
somente volumes novos; editar o arquivo não troca a senha de um banco existente.

## 3. Restaurar — procedimento inicial já concluído

Não iniciar a API antes de restaurar: ela criaria as tabelas no destino.
Preparar backup completo PostgreSQL com `pg_dump -Fc` no computador original,
preservar uma cópia e transferir via SCP para a VPS; comparar checksums.
O dump contém contas, hashes, sessões e bibliotecas: permissão 600 e fora do Git.
Não usar `migracao.py`, que cobre somente o legado SQLite.

Após ensaio em banco separado e confirmação de destino novo e vazio, com o dump
na pasta privada `backups/transferencia.dump`, os comandos planejados são:

```bash
sudo docker compose -f compose.producao.yaml cp backups/transferencia.dump postgres:/tmp/transferencia.dump
sudo docker compose -f compose.producao.yaml exec -T postgres pg_restore -U bookvault_admin -d book_vault --role=bookvault_app --no-owner --no-privileges --single-transaction --exit-on-error /tmp/transferencia.dump
```

`--role` torna a aplicação dona dos objetos; `--no-owner` e `--no-privileges`
evitam importar proprietários e permissões locais. A transação desfaz a operação
se houver erro. Não usar `--clean`/`--create` nem restaurar sobre dados existentes.
Comparar integralmente registros, relacionamentos, sequências e permissões antes
de iniciar a API. Leitores em `usuarios` não são papéis técnicos PostgreSQL.

## 4. Verificação e início da aplicação

Após aprovar a comparação da restauração:

```bash
sudo docker compose -f compose.producao.yaml exec -T postgres psql -U bookvault_admin -d book_vault -c "SELECT rolname, rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls FROM pg_roles WHERE rolname = 'bookvault_app';"
sudo docker compose -f compose.producao.yaml exec -T postgres psql -U bookvault_admin -d book_vault -c "SELECT tablename, tableowner FROM pg_tables WHERE schemaname = 'public';"
sudo docker compose -f compose.producao.yaml up -d --build --wait
sudo docker compose -f compose.producao.yaml ps
curl -f http://127.0.0.1:8000/health
```

Esperar privilégios especiais `f`, tabelas pertencendo a `bookvault_app`, serviços
saudáveis e health `{"status":"ok"}`. Testar também escrita autenticada: health
sozinho não comprova permissões de escrita. O contêiner da API não recebe senha
administrativa. Origem HTTPS e cookies Secure já estão configurados; login por
HTTP local não é a validação final dessa configuração.

## Verificações operacionais ainda pendentes

- Teste controlado de reinício dos serviços/VPS e persistência dos dados.
- Backup automático fora da VPS com política de retenção e restauração conferida.
- Casos negativos de CSRF, limites e replay de sessão já têm testes locais/CI;
  a conferência pública desta etapa não repetiu todos eles e não é auditoria.

A próxima funcionalidade escolhida é a integração Open Library. A etapa de
validação manual acima foi encerrada pelo estudante; as pendências operacionais
permanecem registradas, sem impedir o planejamento da próxima funcionalidade.

Sempre usar `-f compose.producao.yaml`. Não alterar o nome do projeto após criar
o volume. **Não executar `down -v`**, pois exclui os dados. Não afirmar implantação
totalmente validada antes das verificações pendentes. Nenhum dado local é transferido pelo Git.

## Atualizar a aplicação existente

Na VPS, depois de merge aprovado e backup atual do banco:

```bash
cd ~/apps/book-vault-api
git status
git pull --ff-only origin main
sudo docker compose -f compose.producao.yaml config --quiet
sudo docker compose -f compose.producao.yaml up -d --build --wait book-vault
curl -f https://bookvault.gabrielweil.cloud/health
```

Parar se houver alterações locais inesperadas, erro no pull ou mudança de schema
sem plano. Não restaurar o dump inicial a cada atualização. Alterar só Markdown
não exige reconstruir/reiniciar serviços. Actions executa testes em push/PR;
deploy continua manual. Backups automáticos externos ainda não estão configurados.

Referências: [Docker Compose env_file](https://docs.docker.com/reference/compose-file/services/#env_file)
e [pg_restore PostgreSQL 18](https://www.postgresql.org/docs/18/app-pgrestore.html).
