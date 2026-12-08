# Preparação da produção

08/12/2026: arquivos preparados, ainda não implantados na VPS. Domínio planejado:
`bookvault.gabrielweil.cloud`. Este roteiro substitui o Compose local para a VPS.

Validação local desta etapa: Compose analisado sem resolver arquivos privados;
confirmados banco sem porta, bind local da API e ambientes distintos. SQL ensaiado
em banco PostgreSQL temporário: criação das oito tabelas e escrita permitidas ao
papel da aplicação, privilégios especiais desativados e CREATE ROLE rejeitado.
O ensaio foi desfeito e o banco temporário removido. Restauração com ownership,
autenticação por senha e publicação HTTPS ainda exigem o ensaio e testes seguintes.

## Estrutura

Usar `compose.producao.yaml` isoladamente, nunca como override de `compose.yaml`.
Projeto `book-vault-producao`, volume `book-vault-producao_postgres-data`.
PostgreSQL 18 sem porta publicada; API/frontend em `127.0.0.1:8000`.
O proxy HTTPS no host será preparado depois. Banco e aplicação recebem arquivos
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

## 3. Restaurar — próxima etapa acompanhada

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

## Pendências antes da publicação

- Proxy HTTPS no host, certificado e redirecionamento HTTP.
- Configurar `FORWARDED_ALLOW_IPS` com o IP/rede do proxy real, nunca `*`.
- Verificar IP real para limites de login e testar cadastro, sessão, CSRF,
  isolamento, livros, autores, notas e logout pelo domínio.
- Confirmar externamente que 5432 e 8000 não estão acessíveis.
- Backup automático fora da VPS, restauração conferida e rotina de atualização.

Sempre usar `-f compose.producao.yaml`. Não alterar o nome do projeto após criar
o volume. **Não executar `down -v`**, pois exclui os dados. Não afirmar implantação
concluída antes da validação externa. Nenhum dado local é transferido pelo Git.

Referências: [Docker Compose env_file](https://docs.docker.com/reference/compose-file/services/#env_file)
e [pg_restore PostgreSQL 18](https://www.postgresql.org/docs/18/app-pgrestore.html).
