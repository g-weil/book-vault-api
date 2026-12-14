# Usuários, bibliotecas pessoais e avaliações

Revisão documental: 14/12/2026. Cadastro, login, sessão de 24 horas ou 30 dias, isolamento,
interface web e avaliações estão implementados. A última suíte completa passou
com 113 testes. As contagens menores nas seções datadas registram etapas anteriores,
não a contagem atual. Publicação manual em HTTPS concluída; o estudante confirmou
login e uso de duas bibliotecas, adição, edição e remoção pelo site. Cookies,
Secure/HttpOnly/SameSite=Lax foram conferidos no navegador. Sair removeu o cookie
e F5 manteve a tela de login. IP real e rejeição de cabeçalho forjado também foram
confirmados nos testes públicos; replay após logout foi coberto localmente/CI.
Estado e operação da VPS em [PRODUCAO.md](PRODUCAO.md). Esta revisão não muda regras.

## Modelos e preparação da biblioteca

`Usuario` contém identificação, e-mail normalizado único, hash de senha opcional
enquanto a conta não estiver ativada, indicador de conta ativa, papel e data.
O papel padrão é `usuario`; privilégios administrativos nunca serão escolhidos
pelo formulário público. Uma restrição impede ativar a conta sem um hash.

`BibliotecaUsuario` relaciona uma conta a um livro do catálogo. Guarda seu próprio
status, data de adição e personalizações. A restrição única de usuário/livro impede
adicionar o mesmo registro duas vezes à mesma biblioteca. Duas contas podem ter
o mesmo livro com estados e personalizações diferentes.

`personalizacoes` guarda diferenças locais em JSON, validadas pelos endpoints:
`titulo`, `autores`, `genero_ids` e `capa_url`. Uma chave ausente herda o catálogo; capa explicitamente nula
remove a imagem apenas daquela entrada. O usuário não editará esse JSON diretamente.
A alteração local não cria uma nova identidade no catálogo nem afeta sugestões
para outras contas. As atualizações substituem o dicionário validado,
evitando depender da detecção automática de alterações aninhadas do ORM.

Remover um `BibliotecaUsuario` preserva o livro do catálogo e os vínculos de
outros usuários. Correções globais e exclusão de registros compartilhados ficam
restritas à administração; permissões administrativas detalhadas ainda serão fechadas.

## Compatibilidade durante a transição

O campo `Livro.status` permanece no banco por compatibilidade com o legado, mas as
rotas utilizam exclusivamente `BibliotecaUsuario.status`. O corte foi executado com
backup restaurado e comparação integral dos dados. Não sincronizar novamente o
status legado com as bibliotecas: isso sobrescreveria estados pessoais posteriores.

Os modelos foram testados com bancos isolados. A estrutura e a conta administrativa
inativa foram aplicadas à biblioteca local após backup e restauração validados,
conforme o registro abaixo. A ativação foi executada pelo proprietário e confirmada
sem exibir o hash. Os dados da primeira
conta são fornecidos localmente, sem senha em chat e sem informações pessoais no
código versionado.

O importador `migracao.py` permanece específico às cinco tabelas do legado SQLite.
Não pode ser usado para transportar contas e bibliotecas multiusuário. A leitura
rejeita fontes com dados nessas novas tabelas em vez de descartá-los silenciosamente.

**Cadastro, login, sessão e isolamento das bibliotecas estão implementados na API.**
A interface de cadastro/login também está implementada. Consultas explícitas do
catálogo compartilhado continuam pendentes; limites de tentativas já estão
implementados. Configurar o proxy e os demais itens de produção antes da publicação.

## Estado das etapas

1. Concluído: preparação, vinculação dos livros, ativação local e cadastro público.
2. Concluído: login, sessão de 24 horas, identificação e logout na API.
3. Concluído: operações por vínculo da conta, personalizações e recusa de acesso
   direto a entradas alheias, incluindo para administradores.
4. Criar consultas do catálogo e a adição de livros existentes à biblioteca,
   preservando as informações pessoais na resposta e os metadados globais intactos.
5. Concluído: cadastro/login/logout no frontend. Menu e Swagger também usam sessões;
   testes com duas contas cobrem permissões, remoção pessoal e mudanças particulares.
6. Concluído: avaliações particulares na API e frontend, com meias estrelas,
   teclado, edição/remoção e modal opcional após cadastro ou mudança de status.
7. Concluído: revisão documental de 02/12/2026. Antes da hospedagem, implementar
   validar limites/IP do proxy e configurar produção. A limpeza de sessões foi implementada posteriormente, conforme a seção ao final deste guia.

O cadastro é livre: qualquer pessoa pode criar sua conta com papel de usuário
comum. O formulário público nunca permitirá escolher privilégios administrativos.

## Preparação local concluída em 01/12/2026

Foi gerado um backup PostgreSQL no formato custom em `backups/`, fora do Git,
antes das alterações. A restauração em banco temporário foi validada comparando
integralmente os registros de todas as tabelas existentes; esse banco descartável
foi removido após a verificação. O volume real foi preservado.

`preparar_usuarios.py` cria apenas as tabelas aditivas de usuários e bibliotecas,
uma conta administrativa inativa e os vínculos com os livros legados. A operação
é transacional, preserva os IDs e copia o status de cada livro para seu vínculo.
A biblioteca local recebeu sete vínculos. A identidade é fornecida somente por
variáveis locais `BOOK_VAULT_ADMIN_NAME` e `BOOK_VAULT_ADMIN_EMAIL`.

Uma repetição para o mesmo proprietário não duplica vínculos, não recopia status
e não adota livros cadastrados posteriormente. A ferramenta recusa executar com
outras contas existentes. Não é um importador contínuo nem um endpoint público.

Na preparação inicial, a conta ficou inativa e sem hash. Depois, a ativação foi
executada pelo proprietário. A autenticação e o corte para bibliotecas pessoais
foram concluídos com outro backup e conferência, conforme a seção de isolamento.
As rotas agora usam o status do vínculo, sem sincronização contínua do legado.

O backup contém os dados da biblioteca e deve ser mantido também fora desta máquina.
Testes isolados cobrem criação a partir do legado, repetição sem sobrescrever status,
recusa de outro proprietário e rejeição de identidade inválida antes de criar tabelas.

Open Library continua em espera. As avaliações foram implementadas no
vínculo da biblioteca e no frontend.

## Preparar a primeira conta administrativa em uma instalação nova

O cadastro público nunca cria administradores. Antes de abrir uma instalação nova
ao público, com Docker e PostgreSQL funcionando e sem contas cadastradas, fornecer
nome/e-mail por variáveis locais. Não enviar senha por essas variáveis.

PowerShell, na raiz do projeto:

```powershell
$env:BOOK_VAULT_ADMIN_NAME = "Seu nome"
$env:BOOK_VAULT_ADMIN_EMAIL = "voce@example.com"
docker compose run --rm -e BOOK_VAULT_ADMIN_NAME -e BOOK_VAULT_ADMIN_EMAIL book-vault python preparar_usuarios.py
Remove-Item -LiteralPath Env:BOOK_VAULT_ADMIN_NAME
Remove-Item -LiteralPath Env:BOOK_VAULT_ADMIN_EMAIL
```

Bash, na raiz:

```bash
export BOOK_VAULT_ADMIN_NAME='Seu nome'
export BOOK_VAULT_ADMIN_EMAIL='voce@example.com'
docker compose run --rm -e BOOK_VAULT_ADMIN_NAME -e BOOK_VAULT_ADMIN_EMAIL book-vault python preparar_usuarios.py
unset BOOK_VAULT_ADMIN_NAME BOOK_VAULT_ADMIN_EMAIL
```

A ferramenta prepara uma conta inativa e vincula os livros legados presentes,
se houver, ao proprietário. Em instalação vazia, a biblioteca fica vazia. Não
usar para promover cadastro comum, adotar livros de outras contas ou repetir o
corte de uma instalação multiusuário. Ela recusa outras contas existentes e não
reatribui novos livros quando encontra a conta administrativa já preparada.

Depois, executar o comando de ativação abaixo. A instalação local do proprietário
já foi preparada e ativada; não precisa repetir o procedimento.

## Definir a senha localmente

O comando de ativação foi executado pelo proprietário na instalação local.
As instruções abaixo servem para uma instalação nova com conta já preparada.
Não há senha padrão ou ativação automática.
`senhas.py` gera hashes Argon2id com salt aleatório pela biblioteca `argon2-cffi`.
A senha deve ter de 7 a 128 caracteres, pode ser uma frase e não é normalizada
ou cortada. Espaços fazem parte da senha; uma entrada só de espaços é rejeitada.

Com o Docker Desktop aberto, na raiz do projeto:

```powershell
docker compose up -d --build --wait
docker compose exec book-vault python ativar_usuario.py
```

Digite o e-mail da conta administrativa preparada. Digite a nova senha e repita-a:
os caracteres não aparecem, nem asteriscos. Não coloque a senha no comando, no
chat ou no `.env.postgres` (que contém credenciais técnicas do banco).
O comando exige terminal interativo e PostgreSQL configurado; se não puder ocultar
a entrada, interrompe. Senhas diferentes, dados inválidos, conta ausente ou comum
não ativam contas. Uma conta já ativa ou com hash não pode ter sua senha substituída
por esse comando; recuperação de senha é uma etapa futura.

`ativar_usuario.py` verifica o hash gerado e grava `senha_hash` e `ativo=true` na
mesma transação, preservando livros e vínculos. Nunca imprime a senha nem o hash.
Só execute o comando em máquina/contêiner sob seu controle. A conta ativada pode
fazer login na API; a proteção das rotas legadas permanece na próxima etapa.

Referência: [API oficial do argon2-cffi](https://argon2-cffi.readthedocs.io/en/stable/api.html).


## Cadastro público implementado

`POST /usuarios` recebe `nome`, `email` e `senha`. Normaliza os espaços do nome
(1 a 120 caracteres), valida o e-mail com EmailStr/email-validator (até 320
caracteres) e compara por casefold(). Não envia e-mail nem verifica a titularidade
da caixa postal nesta etapa. Senhas de 7 a 128 caracteres não são normalizadas;
somente espaços são rejeitados. SecretStr oculta a senha na representação do schema.

Sucesso retorna HTTP 201 somente com `id`, `nome` e `email`. O cadastro cria conta
ativa com papel `usuario` e biblioteca vazia, sem iniciar uma sessão. Campos extras,
inclusive papel, ativo e senha_hash, retornam 422. Erros dessa rota omitem valores
de entrada para não devolver senhas. E-mail repetido retorna 409 sem alterar a
conta existente. Não há listagem pública de usuários; o formulário já está no frontend.

A criação usa a transação de escrita e a restrição de unicidade do e-mail;
o hash é calculado antes do bloqueio. Testes HTTP verificam criação, permissões,
validações e duplicidade em SQLite e PostgreSQL isolados, incluindo concorrência
no PostgreSQL. A suíte completa passou com 62 testes.

Login, identificação e logout estão implementados conforme a seção seguinte.
As rotas de livros, autores e gêneros agora exigem sessão válida.

Referência: [tipos de rede do Pydantic](https://docs.pydantic.dev/latest/api/networks/).

## Sessão de 24 horas ou 30 dias — implementada

- `POST /auth/login`: recebe JSON com `email` e `senha`, exige o cabeçalho
  `X-BookVault-Client: book-vault`. Credenciais incorretas, conta ausente ou inativa
  retornam 401 com a mesma mensagem. Dados inválidos retornam 422 sem valores de
  entrada. Cabeçalho ausente/incorreto ou origem não permitida retornam 403.
- Sucesso retorna 200 com `usuario` (ID, nome, e-mail), `expira_em` e `csrf_token`.
  O navegador recebe o cookie host-only `book_vault_sessao`, HttpOnly,
  SameSite=Lax, caminho `/` e Max-Age=86400. O identificador de sessão não é
  devolvido no JSON. Não armazenar esse cookie no localStorage.
- `GET /auth/me`: usa o cookie para identificar a conta e devolve o mesmo formato,
  inclusive o token CSRF para recuperar o estado após recarregar a página. Sem
  cookie válido, com sessão expirada ou conta desativada, retorna 401.
- `POST /auth/logout`: exige o cookie e `X-CSRF-Token` igual ao `csrf_token` da
  sessão. Retorna 204 sem corpo, remove a sessão no banco e expira o cookie.
  Token CSRF ausente/incorreto retorna 403; sessão ausente/expirada retorna 401.

A sessão tem prazo absoluto de 24 horas por padrão, ou 30 dias com a opção
**Manter conectado**: consultar a conta não renova esse prazo.
Um novo login gera outro identificador e revoga a sessão anterior recebida no
cookie. Sessões de outros dispositivos permanecem independentes. O banco guarda
somente SHA-256 do identificador aleatório de 256 bits, com usuário e validade,
na nova tabela aditiva `sessoes_usuario`. A verificação não depende de memória do
processo e sobrevive ao reinício da aplicação. O logout invalida o identificador
mesmo se alguém tentar reutilizar uma cópia do cookie.

O token CSRF é derivado com HMAC-SHA256 a partir do identificador secreto da sessão;
ele não permite recuperar o cookie. Respostas de autenticação usam Cache-Control:
no-store. Login e logout conferem Origin e Sec-Fetch-Site quando presentes; clientes
de terminal sem Origin são aceitos com os cabeçalhos exigidos. Não habilitar CORS
aberto com credenciais, pois os cabeçalhos personalizados fazem parte da proteção.

Para testar no Swagger, use sempre o mesmo endereço (127.0.0.1 ou localhost):

1. Abra `POST /auth/login`, clique em Try it out e informe `book-vault` no campo
   `x-bookvault-client`; digite e-mail/senha localmente no JSON e execute.
2. Execute `GET /auth/me`: o navegador envia o cookie sem precisar copiá-lo.
3. Copie apenas `csrf_token` para `x-csrf-token` em `POST /auth/logout` e execute.
4. Repita `GET /auth/me`: deve retornar 401. Feche/recarregue o Swagger para não
   deixar a senha preenchida no formulário; não compartilhe capturas com senhas.

No desenvolvimento HTTP local, o cookie não usa Secure. Em produção HTTPS,
defina no ambiente da aplicação `BOOK_VAULT_PUBLIC_ORIGIN=https://seu-dominio`
(origem exata, sem barra final) e `BOOK_VAULT_COOKIE_SECURE=true`. A origem HTTPS
também força Secure automaticamente. O frontend será servido pela mesma origem.
O formulário de login está implementado no frontend. O menu solicita credenciais
com senha oculta, mantém cookies em memória, envia CSRF e faz logout ao escolher 0.

Testes HTTP em SQLite e PostgreSQL temporários cobrem identificação de duas contas,
flags do cookie, hash no banco, troca do identificador, expiração, desativação,
revogação, replay, erros sem senha e rejeição de origem/CSRF inválidos. A suíte
completa nesta etapa passou com 78 testes, incluindo isolamento dos livros e menu.
Limitação de tentativas implementada (consulte LIMITES.md). Antes da publicação,
validar o proxy; a limpeza de sessões expiradas está implementada conforme a seção ao final deste guia. Não há recuperação de senha nesta etapa.

Referências: [cookies no Starlette](https://starlette.dev/responses/) e
[proteção CSRF da OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html).

## Isolamento das bibliotecas — concluído

`GET /livros`, `POST /livros`, `PATCH /livros/{id}`, `PATCH /livros/{id}/status`,
`DELETE /livros/{id}`, `GET /autores`, `POST /autores` e `GET /generos` exigem
sessão válida. Todas as escritas protegidas exigem também `X-CSRF-Token`; o Swagger
mostra esse campo. Sem sessão válida: 401; CSRF ou origem incorretos: 403.
`PATCH /autores/{id}` e `DELETE /autores/{id}` exigem conta administrativa, pois
corrigem o catálogo público. Contas comuns podem consultar e cadastrar autores.

As consultas selecionam no banco apenas os vínculos da conta. Título, autores,
gêneros, capa e status retornam os valores efetivos da entrada pessoal. Os filtros
de título/nome de autor são aplicados sobre esses valores em Python, após restringir
os vínculos por usuário, para incluir também personalizações. Isso é adequado à
biblioteca inicial; avaliar paginação e índices das personalizações ao crescer.

O mesmo título normalizado e conjunto de autores reutilizam o livro do catálogo
ao cadastrar em outra biblioteca, criando um vínculo com status próprio (201).
Dados opcionais particulares ficam no vínculo. Sem capa no pedido, herdar a capa
do catálogo; `capa_url=null` explícito remove somente a imagem pessoal. Duplicidade
é verificada dentro da biblioteca e retorna 409 apenas com seus dados pessoais.
Ter o mesmo livro em duas contas não é conflito. Livros com personalizações não
ganham outra identidade no catálogo.

Edições guardam diferenças no JSON `personalizacoes`: título, autores, IDs de gêneros
e capa. A API recebe campos normais validados, nunca o JSON interno diretamente.
Omitir campo preserva seu valor; autores vazios preservam os atuais. Nomes de autores
particulares são resolvidos para IDs do catálogo quando já existem; um nome novo
fica com `id=null` na resposta do livro, sem criar ou alterar um autor público.
Essa personalização não entra nas sugestões de autores do catálogo. As demais
rotas de autores continuam retornando IDs inteiros.

Excluir remove somente `biblioteca_usuario`, preservando livro, autores, gêneros e
outras bibliotecas. ID ausente da própria biblioteca retorna 404 em edição, status
e exclusão, mesmo quando existe no catálogo ou em outra conta. Administradores
também precisam ter o livro em sua biblioteca para essas operações pessoais.
Correção global de autores não autoriza consultar ou editar bibliotecas alheias.

O corte local foi feito em 01/12/2026 com a API parada: novo pg_dump, restauração
em banco temporário e comparação integral das tabelas. Sete livros e sete vínculos
foram preservados; nenhum status precisava de reconciliação. Relatório e backup
estão em `backups/`, ignorados pelo Git; não repetir o procedimento depois do corte.
Contas, hashes e vínculos do catálogo permaneceram intactos. Bancos de teste são
descartáveis; os testes nunca preenchem a biblioteca real.

O JavaScript consulta `/auth/me` antes das operações privadas e envia CSRF nas
escritas com o cookie que o navegador já mantém. Cadastro, login e logout podem
ser feitos diretamente no site. O menu pode ser iniciado com `python menu.py`.

`GET /health` é público e testa a conexão com o banco, retornando apenas
`{"status":"ok"}`. O healthcheck Docker usa essa rota, sem precisar de conta.
As páginas estáticas, documentação, cadastro e login continuam públicos.

## Acesso pelo frontend — implementado em 02/12/2026

`frontend/autenticacao.js` controla formulários, mensagens e estado de sessão.
`frontend/app.js` permanece responsável pela biblioteca e pelo catálogo de autores.
Os scripts são carregados nessa ordem pelo HTML; o painel privado começa oculto,
sem solicitar livros antes de confirmar a sessão em `GET /auth/me`.

- **Criar conta:** nome, e-mail, senha de 7 a 128 caracteres e confirmação. Campos
  usam validação HTML, com validação definitiva no backend. Confirmação diferente
  impede a chamada de cadastro. Durante o envio, controles são desabilitados para
  evitar submissões repetidas. Sucesso mostra o login com o e-mail preenchido;
  cadastrar não inicia uma sessão automaticamente.
- **Entrar:** envia e-mail/senha a `/auth/login` com `X-BookVault-Client`. Mostra
  a conta conectada e carrega apenas sua biblioteca. E-mail repetido, dados
  inválidos, credenciais incorretas e falhas de conexão aparecem no próprio painel.
- **Recarregar:** recupera a sessão existente em `/auth/me` sem pedir a senha
  novamente durante sua validade. As respostas de sessão incluem o `papel` da
  própria conta para apresentar a interface; isso não permite escolher privilégios
  e o backend continua sendo a autoridade das permissões.
- **Sair:** envia CSRF, aguarda a revogação no servidor e limpa a interface. Se
  falhar a conexão, informa que a saída não foi confirmada e permite tentar outra
  vez. Não apresenta saída bem-sucedida enquanto a sessão permanecer válida.
- **Sessão expirada:** respostas 401 retornam à tela de acesso. A interface limpa
  cards, autores carregados, filtros, sugestões, modais, campos e estado da conta.
  Uma falha ao verificar a sessão oferece um botão para tentar novamente.

Senhas são limpas dos campos após o envio e ao alternar formulários; não há senha
ou token em localStorage/sessionStorage. O cookie é HttpOnly e gerenciado pelo
navegador. O JavaScript guarda em memória apenas a resposta de sessão e o CSRF.
Antes das operações privadas, confirma que o cookie ainda pertence à conta exibida;
se outra aba trocou a conta, impede o envio do formulário antigo e pede para
recarregar. Versões de sessão descartam respostas atrasadas de contas anteriores.

Contas comuns consultam/cadastram autores, mas não veem botões de edição/exclusão
global. Administradores veem essas ações. A ocultação é apenas de interface:
os endpoints continuam rejeitando usuários sem permissão com 403.

Os 80 testes passaram com SQLite e PostgreSQL descartáveis. Os novos testes Node
executam os eventos do frontend com DOM simplificado e HTTP real: cadastro,
confirmação, duplicidade, senha incorreta, login, restauração, logout, expiração,
limpeza de dados, troca de contas, falha de rede e respostas atrasadas. Os fluxos
anteriores de livros/autores também continuam cobertos. O layout foi conferido
em Chrome sem contas reais, em desktop e com emulação de viewport móvel de 390px;
login e cadastro não apresentaram rolagem horizontal. Não houve criação de contas
de teste ou alteração de livros no banco pessoal.

## Avaliações particulares — API e frontend concluídos em 02/12/2026

`BibliotecaUsuario.avaliacao` é opcional, com Decimal no Python e NUMERIC no banco.
A ausência de escala fixa evita arredondar silenciosamente valores inválidos como
3,51. Uma restrição CHECK aceita apenas null ou uma das dez notas: 0,5; 1; 1,5; 2;
2,5; 3; 3,5; 4; 4,5; 5. Pydantic também verifica intervalo, passo e valor exato.

`PATCH /livros/{livro_id}/avaliacao` exige sessão e CSRF, aceita somente o campo
obrigatório `avaliacao` e retorna 200 com o livro pessoal atualizado. Exemplo:

```json
{"avaliacao": 4.5}
```

Para remover:

```json
{"avaliacao": null}
```

Adicionar ou alterar nota exige status Lido/Relendo; outros status retornam 409.
Remover é permitido em qualquer status. Mudanças de status e edições dos demais
campos preservam a nota. Notas inválidas, corpo vazio e campos adicionais retornam
422. Sem sessão: 401; CSRF incorreto: 403; livro fora da biblioteca pessoal: 404.
Duas contas podem ter notas diferentes para o mesmo registro compartilhado.
`LivroConsulta` inclui `avaliacao` como número JSON ou null, sem expor outras contas.

Foi feito novo pg_dump, restauração em banco temporário, comparação integral das
tabelas e ensaio da migração repetida antes de atualizar o banco real. A inclusão
aditiva mantém IDs, contas, sessões e sete livros/vínculos, iniciando as notas com
null. Não foi atribuída nota aos livros pessoais durante os testes. O relatório
local está ao lado do backup em `backups/`, fora do Git.

Os 88 testes aprovados cobrem as dez notas, valores inválidos, status elegíveis,
preservação, remoção, isolamento, CSRF, migração repetida e rejeição de SQL inválido,
em SQLite e PostgreSQL descartáveis. A interface também foi concluída conforme
descrito abaixo; a suíte completa agora tem 90 testes aprovados.

`frontend/avaliacoes.js` controla o rascunho e a gravação da nota. Os cards mostram
cinco estrelas e uma nota numérica, ou Sem avaliação. O modal usa dez opções radio
nativas em cinco estrelas: cada metade corresponde a uma nota; Tab e setas também
selecionam. A nota só é enviada ao salvar ou remover, sempre com sessão e CSRF.
Cancelar, Agora não, fechar e Escape mantêm o que estava salvo. Durante o envio,
bloquear novos envios e o fechamento para evitar operações concorrentes.

O cadastro como Lido/Relendo oferece o modal depois de salvar o livro. Mudanças
para esses status também oferecem, inclusive Lido para Relendo e vice-versa e a
alteração confirmada no fluxo de livro duplicado. Mesmo status não oferece de novo.
Notas existentes são pré-selecionadas. Nos demais status, a nota fica nos cards e
Ver avaliação permite removê-la, com escolha de estrelas desabilitada. Não oferecer
avaliação quando o status não permite e não existe nota.

Falhas mantêm a seleção e permitem tentar novamente, sem desfazer o cadastro ou
status já confirmado. O estado do modal é limpo ao encerrar/trocar a sessão;
respostas atrasadas não restauram notas de outra conta. Os testes Node simulam
os eventos e verificam as gravações com HTTP real, em bancos descartáveis, incluindo
cancelamento, duplicidade, remoção, erros, novas tentativas e limpeza ao sair.
O layout foi conferido em desktop e viewport móvel de 390px. Um Chrome temporário
com dados fictícios somente em memória confirmou os cliques nas duas metades e a
seleção nativa pela seta direita (3,5 para 4). Nenhuma nota real foi alterada.

Referências: [Numeric no SQLAlchemy](https://docs.sqlalchemy.org/en/21/core/type_basics.html)
e [Decimal no Pydantic](https://docs.pydantic.dev/latest/api/standard_library_types/).

## Manter conectado e preenchimento do login

O login aceita `manter_conectado`, booleano estrito, opcional e desmarcado por
padrão. Quando verdadeiro, a validade gravada no banco e o Max-Age do cookie
são de 30 dias (2.592.000 segundos); quando omitido ou falso, de 24 horas
(86.400 segundos). Não há renovação automática. Sessões existentes mantêm seu
vencimento original; para usar o novo prazo, faça login novamente com a opção marcada.
O logout revoga a sessão nos dois casos. Não é necessário alterar tabelas.

O formulário usa `autocomplete="username"` e `autocomplete="current-password"`
para permitir o preenchimento pelo gerenciador de senhas do navegador. Salvar
e preencher depende das preferências e da oferta do próprio navegador; a aplicação
não armazena a senha em localStorage, cookies ou arquivos. O servidor guarda somente
o hash Argon2id. Em dispositivos compartilhados, use **Sair** ao terminar.

## Limpeza de sessões expiradas

A API remove registros de sessões com `expira_em` menor ou igual ao horário UTC
no início da aplicação e após validar as credenciais de um login bem-sucedido.
Tentativas de login inválidas não executam a limpeza. Sessões válidas são
preservadas, sem renovar seu prazo de 24 horas ou 30 dias. Contas e bibliotecas não são alteradas.

Para executar manualmente no PostgreSQL configurado no contêiner:

```powershell
docker compose exec book-vault python limpar_sessoes.py
```

O comando retorna apenas uma contagem, por exemplo:

```json
{"sessoes_expiradas_removidas": 0}
```

Zero é normal se a inicialização ou um login já fez a limpeza. O comando pode
ser repetido e recusa a conexão SQLite para evitar operar no banco errado.
Falhas na operação desfazem a transação. Não são exibidos tokens nem credenciais.

Não existe tarefa periódica em segundo plano nesta etapa. Se a aplicação ficar
ociosa, registros expirados podem permanecer até o próximo disparo da rotina.
Isso não permite usá-los: a autenticação verifica o prazo e retorna **401**,
independentemente de o registro já ter sido removido.

A verificação automatizada cobre a fronteira exata do vencimento, conversão de
fuso horário, repetição, rollback, inicialização e login, além do comando manual
em um PostgreSQL temporário. Os testes preservam a biblioteca real.
