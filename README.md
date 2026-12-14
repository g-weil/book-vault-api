# Book Vault API

<img width="1916" height="919" alt="image" src="https://github.com/user-attachments/assets/148583d6-ad07-43dd-b9b3-e650374ee206" />

Aplicação web para organizar sua biblioteca pessoal, acompanhar leituras e avaliar livros.

![Biblioteca do Book Vault com livros em cards](docs/images/book-vault.png)

**[Acessar aplicação](https://bookvault.gabrielweil.cloud/)** · **[Documentação da API](https://bookvault.gabrielweil.cloud/docs)**

Crie uma conta para explorar o projeto. Cada usuário possui sua própria biblioteca, com status de leitura, avaliações e personalizações independentes.

## Funcionalidades

- Cadastro e autenticação de usuários, com opção de manter a sessão por 30 dias.
- Cadastro, consulta, edição e exclusão de livros.
- Busca por título e autor, combinada com filtro por status.
- Associação de múltiplos autores e gêneros por livro.
- Cinco status de leitura: Quero ler, Lendo, Lido, Relendo e Abandonado.
- Avaliações de 0,5 a 5 estrelas, com edição e remoção.
- Capas opcionais por URL, biblioteca em cards e formulários em modais.
- Catálogo compartilhado com bibliotecas e alterações particulares por usuário.
- Gerenciamento de autores, com edição e exclusão do catálogo restritas à administração.

## Tecnologias

| Camada | Ferramentas |
|---|---|
| Backend | Python, FastAPI, SQLAlchemy e Pydantic |
| Banco de dados | PostgreSQL e Psycopg |
| Frontend | HTML, CSS e JavaScript |
| Testes | unittest e testes JavaScript com Node.js |
| Integração contínua | GitHub Actions |
| Hospedagem | VPS Ubuntu, Docker Compose e Caddy com HTTPS |
| Versionamento | Git e GitHub |

## Qualidade e implantação

- 113 testes automatizados aprovados no GitHub Actions.
- Validação de dados e prevenção de cadastros duplicados.
- Senhas protegidas com hash Argon2id.
- Sessões com cookies HttpOnly, Secure em produção e proteção CSRF.
- Limitação de tentativas de login e cadastro por IP.
- Migração de SQLite para PostgreSQL com backup e conferência dos dados.
- Aplicação e banco em contêineres separados, com volume persistente.
- Publicação com domínio próprio, HTTPS e banco sem porta pública.

## Documentação

- [Configuração e operação em produção](docs/PRODUCAO.md)
- [Requisitos e regras de negócio](REQUISITOS.md)
- [Usuários, autenticação e bibliotecas particulares](docs/USUARIOS.md)
- [Limites de tentativas](docs/LIMITES.md)

## Próxima evolução

Integração com a Open Library para pesquisar livros e adicioná-los à biblioteca pessoal. A funcionalidade ainda não está implementada.

## Executar com Docker — recomendado

Instale Docker com Docker Compose. No Windows, abra o Docker Desktop e aguarde o mecanismo iniciar. Python, PostgreSQL e as dependências da aplicação são instalados nas imagens; não é necessário instalá-los diretamente no computador para usar a interface web. Node.js também não é necessário para executar a aplicação.

```bash
git clone https://github.com/g-weil/book-vault-api.git
cd book-vault-api
```

Na primeira instalação, crie o arquivo local de configuração. No PowerShell:

```powershell
Copy-Item .env.postgres.example .env.postgres
```

No Linux ou macOS:

```bash
cp .env.postgres.example .env.postgres
```

**Faça a cópia somente se `.env.postgres` ainda não existir.** Abra o arquivo e substitua a senha de exemplo por uma senha local. Não sobrescreva as credenciais de uma instalação existente nem envie esse arquivo ao Git. Alterar a senha no arquivo não altera automaticamente a senha de um banco já inicializado.

Na raiz do projeto, valide a configuração e inicie os serviços:

```bash
docker compose config --quiet
docker compose up -d --build --wait
docker compose ps
```

O comando baixa as imagens necessárias, constrói a aplicação e inicia os dois serviços em segundo plano. Ambos devem aparecer como `healthy`. Não é necessário executar Uvicorn em outro terminal.

| Acesso | Endereço |
| --- | --- |
| Interface web | http://127.0.0.1:8000/ |
| Swagger | http://127.0.0.1:8000/docs |
| OpenAPI | http://127.0.0.1:8000/openapi.json |

A aplicação serve a API e os arquivos estáticos do frontend no mesmo contêiner. O PostgreSQL fica em outro contêiner, com volume persistente. A API aguarda o banco estar pronto e cria as tabelas e o catálogo de gêneros, sem apagar registros existentes. Uma instalação nova começa sem livros; a biblioteca do desenvolvedor não é incluída na imagem.

Uma conta criada no site é sempre comum e começa com biblioteca vazia. A conta
administrativa é preparada por procedimento local controlado, sem privilégios no
formulário público. Para uma instalação nova, veja [a preparação administrativa](docs/USUARIOS.md#preparar-a-primeira-conta-administrativa-em-uma-instalação-nova).

Se aparecer `ERR_CONNECTION_REFUSED`, confira se o Docker está executando e consulte `docker compose ps` e `docker compose logs --tail=100 book-vault`. Atualizar a página não inicia o servidor.

### Iniciar novamente, atualizar e parar

```bash
# Iniciar uma instalação já construída
docker compose up -d --wait

# Reconstruir após alterar o código ou as dependências
docker compose up -d --build --wait

# Parar os serviços sem remover os contêineres
docker compose stop
```

O código é copiado para a imagem; mudanças locais exigem reconstrução. `docker compose down` remove os contêineres e preserva o volume. **Não use `docker compose down -v` se quiser manter os dados.** Um volume persistente não substitui backups.

## Como usar a interface web

Abra [o site](http://127.0.0.1:8000/). Use **Criar conta** para informar nome,
e-mail, senha de 7 a 128 caracteres e confirmação. Após cadastrar, use **Entrar**;
o e-mail já estará preenchido. Quem já tem conta pode entrar diretamente. A sessão
dura 24 horas por padrão, ou 30 dias ao marcar **Manter conectado**, e é recuperada ao recarregar a página. **Sair** encerra a sessão e
limpa os dados exibidos. O frontend envia o CSRF automaticamente.

O Swagger continua disponível para testes técnicos: `POST /auth/login` exige
`x-bookvault-client: book-vault`; escritas protegidas exigem `x-csrf-token` obtido
no login ou em `GET /auth/me`. Veja o [guia de usuários](docs/USUARIOS.md).

Cada conta vê e altera somente sua biblioteca. Excluir um livro remove seu vínculo,
preservando o catálogo e outras contas. Edições ficam na entrada particular; autores
particulares sem registro público podem retornar `id: null`. Corrigir/excluir um
autor do catálogo exige conta administrativa. O menu já pede login com senha oculta.

### Cadastrar livro

1. Abra o formulário de cadastro na biblioteca.
2. Informe o título. A capitalização digitada é preservada e os espaços são normalizados.
3. Informe os autores, separados por ponto e vírgula. Se deixar em branco, será utilizado **Autor desconhecido**.
4. Escolha pelo menos um gênero do catálogo.
5. Selecione um dos cinco status. O campo é obrigatório, sem valor padrão.
6. Opcionalmente, informe uma URL HTTP/HTTPS de imagem para a capa e confirme.

O banco guarda somente o endereço da capa. O navegador carrega a imagem desse endereço; se estiver vazio ou a imagem falhar, aparece uma capa padrão.

Na própria biblioteca, título normalizado e conjunto de autores identificam uma
duplicidade, independentemente da ordem dos nomes. Títulos iguais com autores
diferentes são permitidos. Outra conta pode adicionar o mesmo livro e ter status,
nota e personalizações independentes, reutilizando o catálogo compartilhado.

Ao tentar cadastrar um livro existente:

- Se o status também for igual, a interface informa que o livro já está cadastrado e já possui esse status.
- Se o status for diferente, oferece a alteração mediante confirmação. Somente o status é alterado; os demais dados do livro existente são preservados.

### Consultar a biblioteca

Os cards mostram título, autores, gêneros, capa, status e avaliação particular.

- **Título:** digite parte do nome e selecione uma sugestão para localizar um livro específico. As sugestões distinguem os livros pelos autores e ID.
- **Autor:** digite parte do nome, selecione um autor encontrado e consulte seus livros.
- **Status:** selecione o estado de leitura desejado.

Os filtros podem ser combinados e limpos separadamente. As buscas são atualizadas enquanto você digita; Enter antecipa a pesquisa. Use a atualização da biblioteca para buscar novamente os dados após alterações feitas pelo Swagger ou terminal.

Título e autor são pesquisados pela API. O filtro de status é aplicado pelo JavaScript sobre os livros recebidos. As comparações normalizam espaços e usam `casefold()`, sem remover acentos.

As sugestões de autores vêm do catálogo compartilhado. Um nome particular sem
registro público não aparece nessas sugestões; a API permite pesquisá-lo por
`autor_nome`. A pesquisa de títulos já considera os títulos particulares.

Uma biblioteca vazia apresenta **Sua biblioteca está vazia**. Consultas sem resultados são bem-sucedidas e retornam HTTP 200.

### Editar livro, capa e status

| Ação no card | Comportamento |
| --- | --- |
| Editar livro | Altera título, autores, gêneros e capa; envia apenas os campos modificados. |
| Atualizar status | Permite escolher um dos cinco status e confirmar. |
| Editar capa | Altera ou remove o endereço da imagem. |

Mantenha os valores preenchidos para preservar o que não deseja alterar. Uma lista de autores ou gêneros enviada substitui a lista anterior inteira: para manter dois autores, ambos devem continuar na lista.

Deixar autores em branco na edição preserva os atuais; não os substitui por Autor desconhecido. Pelo menos um gênero continua obrigatório. Apagar a URL remove a capa personalizada. Cancelar não grava alterações.

A edição não permite duplicar outra entrada da própria biblioteca. Alterações de
título/autores/gêneros/capa ficam na sua entrada particular, sem corrigir o catálogo
global. Autores particulares sem registro compartilhado retornam `id: null`.
Corrigir um autor compartilhado na área **Autores** exige conta administrativa.

### Excluir livro

Use a ação no card, confira o livro e confirme. A exclusão remove somente o vínculo
da sua biblioteca. Livro do catálogo, autores, gêneros e outras bibliotecas ficam
preservados. Adicionar novamente não recupera a nota ou personalizações removidas.

A API responde com HTTP **204**, sem corpo de resposta. A interface remove o card após o sucesso.

### Gerenciar autores

Selecione **Autores** na barra lateral para listar nomes e IDs, inclusive autores sem livros.

- **Consultar:** digite parte do nome para buscar automaticamente após uma pausa de 300 ms; Enter antecipa a consulta. Sem botão Buscar, com **Mostrar todos** para limpar o filtro.
- **Cadastrar:** informe um nome não vazio. Um nome normalizado já existente é rejeitado.
- **Editar:** altere o nome mantendo o mesmo ID. A correção afeta o catálogo e as entradas que herdam o nome; personalizações particulares permanecem.
- **Excluir:** confira o autor e confirme. Só é permitido quando não possui livros vinculados; caso contrário, a API retorna HTTP 409.

Consultar/cadastrar está disponível a contas autenticadas; editar/excluir aparece
somente para administração e é validado também na API. Os vínculos considerados
são com o catálogo: remover um livro da biblioteca não libera automaticamente a
exclusão de seu autor. Uma personalização privada de nome não altera sugestões.

## Menu de terminal

Com a aplicação executando pelo Compose, utilize Python 3.12 no computador para iniciar o menu. Na primeira utilização, prepare o ambiente virtual e as dependências.

Windows:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe menu.py
```

Linux ou macOS:

```bash
python3 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
./.venv/bin/python menu.py
```

O menu consome a API em `http://127.0.0.1:8000` por padrão e utiliza o mesmo banco da interface web. Oferece cadastro e consulta de livros, busca por autor, alteração de status, gerenciamento de autores, edição e exclusão de livros.

Ao iniciar, pede e-mail e senha de uma conta existente. A senha fica oculta e os
cookies/CSRF são mantidos em memória. A opção 0 encerra a sessão no servidor.
Permissões continuam sendo verificadas pela API, mesmo quando o menu exibe a ação.

Separe autores por ponto e vírgula e IDs dos gêneros por vírgula. As opções de gêneros e status são exibidas antes da escolha. Na edição, entradas em branco preservam os dados atuais. Use `0` nas opções indicadas para voltar ou sair. Busca por título, capas e avaliações estão disponíveis na web e na API, sem formulário específico no menu.

## Endpoints da API

| Método | Rota | Operação | Sucesso |
| --- | --- | --- | --- |
| POST | `/usuarios` | Criar conta comum (público) | 201 |
| POST | `/auth/login` | Entrar e criar sessão (público) | 200 |
| GET | `/auth/me` | Consultar conta/sessão conectada | 200 |
| POST | `/auth/logout` | Revogar sessão e apagar cookie | 204 |
| GET | `/health` | Conferir conexão com banco (público) | 200 |
| GET | `/livros` | Consultar e filtrar livros | 200 |
| POST | `/livros` | Cadastrar livro | 201 |
| PATCH | `/livros/{livro_id}` | Editar dados do livro | 200 |
| PATCH | `/livros/{livro_id}/status` | Alterar status | 200 |
| PATCH | `/livros/{livro_id}/avaliacao` | Avaliar ou remover nota particular | 200 |
| DELETE | `/livros/{livro_id}` | Excluir livro | 204 |
| GET | `/autores` | Listar ou buscar autores | 200 |
| POST | `/autores` | Cadastrar autor | 201 |
| PATCH | `/autores/{autor_id}` | Editar autor | 200 |
| DELETE | `/autores/{autor_id}` | Excluir autor sem livros | 204 |
| GET | `/generos` | Consultar catálogo fixo | 200 |

Rotas de livros/autores/gêneros exigem sessão válida (401 sem login). Escritas
exigem CSRF (403 quando inválido); editar/excluir autores exige administração.
`GET /health` é público e usado pelo Docker, retornando somente o estado da conexão.
Essa rota de monitoramento não aparece no Swagger; pode ser acessada diretamente.
Cadastro e autenticação: `POST /usuarios`, `POST /auth/login`, `GET /auth/me` e
`POST /auth/logout`. A biblioteca de uma conta nova começa vazia.

No Swagger, abra a operação, clique em **Try it out**, preencha os parâmetros e use **Execute** para conferir o código e o corpo da resposta.

### Consultas

```text
GET /livros
GET /livros?titulo=hobbit
GET /livros?autor_id=1
GET /livros?autor_nome=tolkien
GET /livros?titulo=hobbit&autor_id=1
GET /autores?nome=tolkien
GET /generos
```

Use IDs obtidos no seu banco. O título pode ser combinado com um filtro de autor. Enviar `autor_id` e `autor_nome` juntos retorna 422. Não há parâmetro de status em `GET /livros`; esse filtro é aplicado na interface web.

### Cadastro e edição

Para cadastrar com `POST /livros`, consulte antes `GET /generos` e substitua o ID do exemplo por um existente:

```json
{
  "titulo": "O Hobbit",
  "autores": ["J. R. R. Tolkien"],
  "genero_ids": [1],
  "status": "Quero ler",
  "capa_url": null
}
```

A resposta contém `mensagem`, `livro` e `autores_reutilizados`. Autores existentes são reutilizados; os demais são criados na mesma transação. Omitir `autores` ou enviar uma lista vazia utiliza Autor desconhecido.

Em `PATCH /livros/{livro_id}`, envie somente os campos desejados:

```json
{
  "titulo": "O Hobbit: Uma Jornada Inesperada",
  "capa_url": null
}
```

Campos omitidos são preservados. `capa_url: null` remove a capa; os demais campos editáveis não aceitam `null`. Para autores e gêneros, envie a lista completa desejada em `autores` ou `genero_ids`.

Para alterar o status, use `PATCH /livros/{livro_id}/status`:

```json
{
  "status": "Lendo"
}
```

Para cadastrar ou editar um autor, use respectivamente `POST /autores` ou `PATCH /autores/{autor_id}`:

```json
{
  "nome": "J. R. R. Tolkien"
}
```

### Respostas e validações

| Código | Significado |
| --- | --- |
| 200 | Consulta ou alteração bem-sucedida, inclusive consulta vazia. |
| 201 | Cadastro realizado. |
| 204 | Exclusão realizada, sem JSON na resposta. |
| 401 | Sessão ausente, inválida/expirada ou credenciais incorretas no login. |
| 403 | Permissão, origem ou proteção CSRF insuficiente. |
| 404 | Registro ausente da própria biblioteca ou autor inexistente. |
| 409 | Duplicidade, autor vinculado ou status que não permite atribuir nota. |
| 422 | Dados inválidos, campos obrigatórios ausentes ou filtros incompatíveis. |
| 429 | Limite temporário de login/cadastro; aguarde o prazo de Retry-After. |

Status diferentes das cinco opções são rejeitados com orientação sobre os valores permitidos. IDs devem ser positivos; títulos vazios e gêneros inexistentes não são aceitos.

## Modelagem e regras

O PostgreSQL é o banco da execução pelo Compose. A biblioteca local foi transferida do SQLite com IDs e vínculos preservados e comparação integral antes e depois do commit. O SQLite original foi mantido como cópia anterior, sem sincronização automática com PostgreSQL. Consulte o [guia de PostgreSQL local](docs/POSTGRES_LOCAL.md).

- `usuarios`: identificação, e-mail normalizado único, hash Argon2id e papel.
- `sessoes_usuario`: hash do identificador aleatório, usuário e validade de 24 horas ou 30 dias.
- `livros`: catálogo com título, título normalizado e URL opcional da capa. Seu status legado não é usado nas operações pessoais.
- `autores`: nome e nome normalizado, com unicidade do nome normalizado.
- `generos`: catálogo fixo, sem cadastro livre pelo usuário.
- `livros_autores` e `livros_generos`: relações muitos-para-muitos, sem repetição do mesmo par de IDs.
- `biblioteca_usuario`: par usuário/livro único, status, nota, data e personalizações privadas. Excluir esse vínculo não exclui o catálogo.
- A identidade do livro considera título normalizado e conjunto de autores; status, capa e gêneros não definem duplicidade.
- Escritas são transacionais: alterações relacionadas são confirmadas juntas ou desfeitas em caso de erro.
- No PostgreSQL, as operações de escrita da aplicação usam um bloqueio transacional compartilhado antes das validações, impedindo duplicidades em requisições simultâneas. No SQLite, a compatibilidade utiliza `BEGIN IMMEDIATE`. Escritas SQL externas precisam respeitar o mesmo protocolo; a identidade por título e conjunto de autores é uma regra da aplicação.

As decisões detalhadas estão em [REQUISITOS.md](REQUISITOS.md). A inicialização
acrescenta as colunas opcionais de capa e avaliação em instalações anteriores.
`create_all` e essas alterações aditivas não substituem migrações versionadas.

### Transferir uma biblioteca SQLite existente

`migracao.py` gera um backup consistente, verifica integridade e vínculos, copia as cinco tabelas em ordem de dependência e compara os registros integralmente antes de confirmar. Preserva IDs e ajusta as sequências dos próximos cadastros. Falhas desfazem a cópia no PostgreSQL e preservam o backup.

**O destino precisa estar vazio.** A ferramenta recusa sobrescrever ou mesclar dados. A API deve ficar parada durante a transferência; iniciá-la antes em um destino novo já cria o catálogo e deixa esse banco preenchido.

Para uma biblioteca que ainda não foi migrada, configure `BOOK_VAULT_MIGRATION_DATABASE_URL` no processo com a URL PostgreSQL do destino e execute pelo ambiente Python local:

```powershell
.\.venv\Scripts\python.exe migracao.py --origem book_vault.db --backups backups
```

Não repita esse comando no banco já migrado. Os backups ficam fora do Git e da imagem. Preserve cópias também fora do computador; depois da troca, use somente PostgreSQL para novos cadastros. Veja o [procedimento detalhado](docs/POSTGRES_LOCAL.md).

Esse importador é exclusivo do legado de cinco tabelas. Ele não transporta contas,
sessões, status particulares ou avaliações. Para transferir a instalação atual
para uma VPS, use backup completo do PostgreSQL e restauração planejada conforme
o [guia de hospedagem](docs/DEPLOY_VPS.md#backup-do-postgresql).

## Testes

### Execução automática no GitHub

O workflow [Testes automatizados](.github/workflows/testes.yml) executa a suíte a cada `push` e `pull request`. Também pode ser iniciado manualmente pela aba **Actions**, em **Run workflow**, quando o arquivo estiver na branch padrão.

O workflow prepara Linux, Python 3.12, Node.js 24 e um serviço PostgreSQL 18 temporário. Aguarda o healthcheck do banco, verifica uma conexão real e executa os testes SQLite, PostgreSQL, menu, frontend e transferência. As credenciais são exclusivas desse ambiente descartável; o workflow não acessa a biblioteca pessoal, a VPS nem faz implantação.

Após enviar as alterações, abra a aba **Actions** ou os checks da pull request. Em caso de falha, consulte as etapas de conexão e **Executar testes SQLite, PostgreSQL, menu e frontend**. Para impedir merges com testes falhando, configure uma regra de proteção da branch exigindo o check **API, menu e frontend**. A execução local não confirma o resultado no GitHub; o workflow atualizado precisa ser enviado e conferido remotamente.

### Execução local

Prepare o ambiente Python e instale `requirements.txt` conforme os comandos da seção do menu. Execute na raiz:

Windows:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Linux ou macOS:

```bash
./.venv/bin/python -m unittest discover -s tests -v
```

Para habilitar também PostgreSQL, forneça `BOOK_VAULT_TEST_DATABASE_URL` ao processo de testes, apontando para um servidor de desenvolvimento acessível, com permissão para criar um banco descartável. Exemplo de formato, sem credenciais reais:

```text
postgresql+psycopg://USUARIO:SENHA_CODIFICADA@127.0.0.1:5432/BANCO
```

O arquivo `.env.postgres` é lido pelo Compose, não automaticamente pelo Python executado no computador. Configure a variável separadamente e não exponha a URL real no Git ou em mensagens. Caracteres especiais na senha exigem codificação quando inseridos em uma URL textual.

Os testes PostgreSQL criam um banco `book_vault_test_` com sufixo aleatório, executam somente nele e o removem ao concluir; não removem tabelas do banco indicado pela URL. Sem a variável, esses testes são explicitamente ignorados. Os testes SQLite usam memória ou arquivos temporários.

A última suíte completa passou nos **113 testes**, sem testes ignorados, com
PostgreSQL e Node.js disponíveis. Além de CRUD, filtros, concorrência, rollback e
migração, cobre cadastro/login/logout, CSRF, isolamento, avaliações e eventos dos
formulários. Os dados pessoais não são utilizados como massa de testes. A
suíte foi reexecutada na etapa de limites; o resultado local não confirma CI remoto.

Se Node.js estiver disponível, a suíte também verifica interações do JavaScript com um DOM simplificado e requisições reais à API temporária. Isso não substitui testes visuais e de interação em um navegador. Node.js não é necessário para executar a aplicação.

Para uma verificação manual, use uma conta de teste separada: cadastre um livro,
localize-o pelos filtros, altere status, avalie, edite e remova-o da biblioteca.
Confira que o catálogo permanece. A exclusão global de autor continua bloqueada
enquanto houver livro vinculado no catálogo, independentemente das bibliotecas.

## Docker e VPS

O Compose mantém dois serviços na mesma rede:

```text
Navegador ou menu
        |
        v
book-vault: API FastAPI + frontend
        |
        v
postgres: PostgreSQL 18
        |
        v
Volume persistente postgres-data
```

Na rede interna, a API usa `postgres:5432`. No computador, os acessos publicados são `127.0.0.1:8000` para a aplicação e `127.0.0.1:5432` para o banco. `localhost` dentro da API apontaria para o próprio contêiner, não para PostgreSQL.

Para conferir o estado e os logs:

```bash
docker compose config --quiet
docker compose ps
docker compose logs --tail=100 book-vault
docker compose logs --tail=100 postgres
```

O PostgreSQL grava no volume `book-vault-postgres-local_postgres-data`, montado em `/var/lib/postgresql`, conforme a imagem 18. O nome do projeto `book-vault-postgres-local` foi mantido para reutilizar o volume da migração. Não altere esse nome nem use outro `-p` em uma instalação existente sem planejar a mudança. O nome interno não determina o domínio público.

`compose.postgres.yaml` mantém a configuração do banco para preparação e diagnóstico. `compose.yaml` a reutiliza e adiciona a aplicação; use o Compose integrado na rotina. A API executa sem root, e os dois serviços têm verificações de disponibilidade e política de reinício. O Docker precisa estar funcionando; serviços parados manualmente não são ligados automaticamente por essa política.

| Configuração | Padrão | Uso |
| --- | --- | --- |
| `BIND_ADDRESS` | `127.0.0.1` | Interface do host que publica a porta no Compose. |
| `PORT` | `8000` | Porta publicada no host. |
| `POSTGRES_DB` | Definido em `.env.postgres` | Nome do banco PostgreSQL. |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` | Definidos em `.env.postgres` | Credenciais locais, não versionadas. |
| `POSTGRES_HOST` / `POSTGRES_PORT` | `postgres` / `5432` no serviço da API | Destino interno da conexão; a senha original é tratada por `URL.create`. |
| `DATABASE_URL` | Opcional | URL explícita com prioridade sobre a configuração por campos. |
| `BOOK_VAULT_DB_PATH` | `book_vault.db` | Compatibilidade SQLite fora do Compose, quando não há URL nem host PostgreSQL. |
| `BOOK_VAULT_PUBLIC_ORIGIN` | Origem da requisição no desenvolvimento | Em produção, configurar a origem HTTPS exata, sem barra final. |
| `BOOK_VAULT_COOKIE_SECURE` | HTTP local sem Secure; HTTPS força Secure | Definir `true` na aplicação em produção. |
| `BOOK_VAULT_TEST_DATABASE_URL` | Não definido | Servidor de desenvolvimento/CI para bancos descartáveis dos testes. |
| `BOOK_VAULT_ADMIN_NAME` / `BOOK_VAULT_ADMIN_EMAIL` | Não definidos | Somente preparação local da conta administrativa, sem senha. |
| `BOOK_VAULT_LOGIN_LIMITE` / `BOOK_VAULT_LOGIN_JANELA_SEGUNDOS` | 10 / 60 | Tentativas de login por IP e janela em segundos. |
| `BOOK_VAULT_CADASTRO_LIMITE` / `BOOK_VAULT_CADASTRO_JANELA_SEGUNDOS` | 5 / 600 | Tentativas de cadastro por IP e janela em segundos. |
| `FORWARDED_ALLOW_IPS` | Padrão do Uvicorn | Em produção, somente o IP/rede do proxy confiável; não liberar qualquer origem. |

**Não inicie a biblioteca migrada pelo comando antigo do Uvicorn sem configurar a conexão.** Sem `DATABASE_URL` e sem `POSTGRES_HOST`, o código ainda utiliza SQLite por compatibilidade; os dois bancos não sincronizam. A execução pelo Compose configura PostgreSQL explicitamente.

Por padrão, o acesso fica restrito à máquina hospedeira. Para acessar a VPS por túnel SSH, execute no seu computador:

```bash
ssh -L 8080:127.0.0.1:8000 usuario@IP_DA_VPS
```

O túnel é uma alternativa para instalações privadas de desenvolvimento. Na produção
atual, usar o domínio HTTPS: cookies Secure não são destinados ao login por HTTP
do túnel. Caddy encaminha ao serviço local; detalhes em [PRODUCAO.md](docs/PRODUCAO.md).

`docker compose down` preserva o volume. **Não use `docker compose down -v` se quiser manter os dados**, pois remove o volume. Mantenha o nome do projeto Compose ao atualizar para continuar utilizando o mesmo volume.

Consulte [o roteiro de produção](docs/PRODUCAO.md) para configuração, atualizações
e backup. A VPS usa credenciais separadas e a aplicação é dona somente dos seus
objetos, sem superuser; o Compose local continua usando a configuração de estudo.
Alterar somente este README não exige reconstruir ou reiniciar os serviços.

## Estrutura principal

```text
frontend/           Interface web: HTML, CSS, JavaScript, acesso e biblioteca
frontend/autenticacao.js Formulários e estado da sessão
frontend/avaliacoes.js Estrelas, rascunho e gravação de avaliações
tests/              Testes automatizados
docs/DEPLOY_VPS.md   Hospedagem e backup
docs/POSTGRES_LOCAL.md PostgreSQL, migração e execução integrada
.github/workflows/  Testes automáticos no GitHub Actions
main.py             Aplicação FastAPI, rotas e entrega do frontend
models.py           Modelos SQLAlchemy e relacionamentos
schemas.py          Contratos de entrada, saída e validações
database.py         Conexões, sessões, preparo das tabelas e transações
biblioteca.py       Vínculos, consultas e personalizações da conta conectada
autenticacao.py     Login, cookies, CSRF e permissões
limites.py          Cotas por IP/rota para login e cadastro
limpar_sessoes.py   Limpeza transacional de sessões expiradas
usuarios.py         Cadastro público de contas comuns
senhas.py           Hash e verificação Argon2id
preparar_usuarios.py Preparação administrativa controlada
ativar_usuario.py   Definição oculta da senha da conta preparada
migracao.py         Backup e transferência de SQLite para PostgreSQL
cadastro.py         Regras de cadastro de livros
edicao.py           Regras de edição de livros
autores.py          Gerenciamento de autores
catalogo.py         Catálogo fixo de gêneros
cliente_api.py      Cliente HTTP do menu
menu.py             Interface de terminal
Dockerfile          Imagem da aplicação
compose.yaml        Aplicação e PostgreSQL integrados
compose.postgres.yaml Configuração do serviço PostgreSQL e volume
.env.postgres.example Modelo de configuração sem credenciais reais
requirements.txt    Dependências Python
```

## Avaliações particulares — API e frontend disponíveis

O backend está implementado em `PATCH /livros/{livro_id}/avaliacao`, com sessão e
CSRF. Envie `{"avaliacao": 4.5}` para adicionar/alterar ou `{"avaliacao": null}`
para remover. As consultas pessoais incluem `avaliacao` como número ou null.
Status Lido/Relendo permitem avaliar; outros status preservam a nota e permitem
removê-la. Os cards mostram estrelas e nota numérica, ou **Sem avaliação**.
Use **Avaliar** ou **Editar avaliação** para abrir o modal; fora dos status
permitidos, **Ver avaliação** permite consultar/remover uma nota existente.
As regras completas estão em [REQUISITOS.md](REQUISITOS.md).

Clique na metade esquerda de uma estrela para meia estrela ou na direita para a
estrela inteira. Pelo teclado, use Tab e as setas nas opções. **Salvar avaliação**
grava a nota; **Cancelar**, **Agora não**, fechar ou Escape preservam a anterior.
Após cadastrar como Lido/Relendo ou mudar para um desses status, o modal é oferecido
opcionalmente, com a nota anterior selecionada quando existir. Dispensar ou falhar
na avaliação não desfaz o cadastro nem a mudança de status. **Remover avaliação**
volta para null, inclusive quando o status atual é outro.

## Limitação de tentativas

Implementada: 10 logins/minuto e 5 cadastros/10 minutos por IP, com 429 e
Retry-After. Os contadores são em memória para um processo e reiniciam junto da
aplicação. Contam chamadas válidas/inválidas e não bloqueiam contas no banco.
IP real do proxy e rejeição de cabeçalho forjado conferidos na VPS; o rate limit
tem testes locais/CI. Veja [os limites](docs/LIMITES.md).

## Manutenção das sessões

- Limpeza de sessões expiradas implementada na inicialização, após login válido e por comando manual. Consulte [o guia de usuários](docs/USUARIOS.md#limpeza-de-sessões-expiradas).

O login oferece **Manter conectado por 30 dias**, desmarcado por padrão. O
gerenciador de senhas do navegador pode oferecer salvar e preencher as credenciais;
essa oferta depende das configurações do navegador. A aplicação não guarda a senha
no armazenamento JavaScript. **Sair** revoga a sessão em qualquer prazo.

## Publicação e verificações operacionais

Publicado em `https://bookvault.gabrielweil.cloud/` com Compose de produção
independente, credenciais separadas, PostgreSQL sem porta publicada e Caddy no
host encaminhando à API local. O banco foi restaurado de backup completo, com
checksum conferido, oito tabelas e contagens correspondentes ao backup. O ensaio
local comparou registros e sequências integralmente; na VPS foram verificadas
contagens e propriedade das tabelas, além do teste de conexão como aplicação.

- Confirmados pelo estudante: IP real e rejeição de cabeçalho forjado, HTTPS
  acessível com 8000/5432 inacessíveis externamente, cookie Secure/HttpOnly/Lax
  e saída com remoção do cookie e tela de login preservada após F5.
- Ensaiar reinício e configurar backups automáticos fora da VPS, com restauração.
- Atualizar código por Git e reconstruir a imagem manualmente; Actions executa
  testes, não faz implantação automática. Alterar documentação não exige rebuild.

O banco da VPS e o local são independentes e não sincronizam alterações.
Veja [o roteiro atual](docs/PRODUCAO.md); os comandos Compose sem `-f` deste README
são para desenvolvimento local, não para atualizar a instalação pública.

## Evoluções planejadas

- Pesquisa e seleção explícitas no catálogo local compartilhado. Reutilizar um
  registro no cadastro manual já funciona, mas a tela de busca no catálogo é futura.
- Próxima funcionalidade escolhida: integração sob demanda com Open Library,
  sem importar dumps; a
  [revisão e o plano](docs/OPEN_LIBRARY.md) precisam ser retomados antes de integrar.
- Confirmação de e-mail, recuperação de senha, ISBN/edições, autores homônimos,
  histórico de releituras e upload de capas.

As regras atuais estão em [REQUISITOS.md](REQUISITOS.md). O histórico técnico de
contas, isolamento e avaliações está no [guia de usuários](docs/USUARIOS.md).
