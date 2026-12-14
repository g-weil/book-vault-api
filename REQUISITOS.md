# Book Vault API — requisitos e decisões vigentes

Revisão: 14/12/2026. Este documento consolida as decisões aprovadas e substitui
as descrições históricas da versão de biblioteca única. Não confundir planos
futuros com funcionalidades já implementadas.

## Objetivo e escopo atual

Organizar as leituras de cada usuário em uma biblioteca particular, com livros,
autores, gêneros, capas e avaliações. Não controlar estoque físico ou quantidade
de exemplares. Projeto de aprendizado e portfólio com API REST, interface web e
menu de terminal. O catálogo bibliográfico é compartilhado; presença na biblioteca,
status, nota e personalizações são particulares.

## Tecnologias e execução

- Python 3.12, FastAPI, Pydantic, SQLAlchemy e Uvicorn.
- PostgreSQL 18 com Psycopg 3 no Docker Compose. SQLite permanece para
  compatibilidade e testes; não existe sincronização entre os dois bancos.
- HTML, CSS e JavaScript puro, servidos pela mesma aplicação FastAPI.
- Argon2id com `argon2-cffi` para senhas; `email-validator` para sintaxe de e-mail.
- unittest, HTTP real e eventos JavaScript com Node.js 24; GitHub Actions.
- Dois serviços Compose: `book-vault` (API e frontend) e `postgres`. Volume
  `postgres-data`, nome completo local `book-vault-postgres-local_postgres-data`,
  montado em `/var/lib/postgresql`. API usa `postgres:5432` na rede interna.

## Modelo de dados

| Tabela | Responsabilidade e integridade |
| --- | --- |
| `usuarios` | ID, nome, e-mail, e-mail normalizado único, hash, ativo, papel e data. Conta ativa exige hash. |
| `sessoes_usuario` | Usuário, hash único do identificador aleatório, criação e expiração. |
| `livros` | Catálogo: ID, título original, título normalizado e URL opcional de capa. O campo `status` é legado e não governa as bibliotecas pessoais. |
| `autores` | ID, nome de exibição e nome normalizado único. Homônimos ainda não são diferenciados. |
| `generos` | Catálogo fixo de 19 gêneros. |
| `livros_autores` | Associação N:N, chave composta sem repetir o par livro/autor. |
| `livros_generos` | Associação N:N, chave composta sem repetir o par livro/gênero. |
| `biblioteca_usuario` | Usuário/livro únicos, status pessoal, avaliação opcional, data e JSON de personalizações. |

Um livro pode ter vários autores e gêneros. Um autor/gênero pode estar ligado a
vários livros. Cada livro cadastrado pela API precisa de pelo menos um gênero.
Um livro do catálogo pode estar na biblioteca de várias contas, com estados
independentes. Nenhuma avaliação pertence ao registro global de `livros`.

## Cadastro, identidade e duplicidade

- Título obrigatório e não vazio após normalizar espaços com `" ".join(texto.split())`.
  Preservar a capitalização enviada para exibição; comparar com `casefold()`.
- Normalizar nomes de autores para comparação com espaços e `casefold()`, sem
  remover acentos. Preservar o nome de exibição; reutilizar autores existentes.
- Informar ao usuário: se nenhum autor for fornecido, inclusive nomes somente
  em branco, utilizar um único registro reutilizável chamado `Autor desconhecido`.
- Identidade inicial do catálogo: título normalizado + conjunto de autores,
  independentemente da ordem. Mesmo título com autores diferentes é permitido.
  ISBN, edições e homônimos ficam para evolução futura.
- Cadastro em outra conta reutiliza o registro compartilhado e cria um vínculo
  particular (201), sem copiar status ou notas de outras contas.
- Na própria biblioteca, não repetir um livro do catálogo nem uma identidade
  efetiva de título/autores já presente. Retornar 409 com `detail.mensagem` e
  `detail.livro` da própria biblioteca. Nunca alterar status automaticamente.
- Se título/autores/status já coincidirem, informar que o livro está cadastrado
  e já possui esse status. Se o status for diferente, o frontend pode oferecer
  alteração, confirmada por PATCH separado.
- Gêneros devem existir; IDs inexistentes retornam 422 e são listados no erro.
  Repetições de gêneros/autores não criam vínculos duplicados. IDs devem ser
  positivos; IDs de gêneros recebidos no cadastro são inteiros estritos.
- Capa é uma URL HTTP/HTTPS opcional. Guardar somente a URL, sem upload.
  Usar imagem padrão quando faltar capa ou seu carregamento falhar.

## Status de leitura

| Status | Significado |
| --- | --- |
| Quero ler | Leitura desejada, ainda não iniciada. |
| Lendo | Leitura em andamento. |
| Lido | Leitura concluída. |
| Relendo | Nova leitura em andamento de um livro já concluído. |
| Abandonado | Leitura iniciada e interrompida sem conclusão. |

Escolha obrigatória no cadastro, sem valor padrão. Rejeitar qualquer outra opção
com 422 e a mensagem: `Status inválido: essa opção não existe. Escolha uma das
opções: Quero ler, Lendo, Lido, Relendo ou Abandonado.` As opções devem aparecer
no Swagger e nas interfaces. Guardar o estado atual; histórico de releituras não
está implementado. Alterar status preserva os demais campos e a avaliação.

## Bibliotecas, edição e exclusão

- Exigir sessão em todas as rotas de livros, autores e gêneros. Selecionar no
  banco somente os vínculos do usuário para consultar sua biblioteca.
- Administradores também não herdam acesso às bibliotecas pessoais alheias.
- ID ausente da própria biblioteca retorna 404 em edição, status, avaliação e
  exclusão, mesmo que exista no catálogo ou em outra conta.
- Editar título, autores, gêneros e capa guarda diferenças em `personalizacoes`,
  sem alterar o catálogo ou outras contas. O cliente envia campos normais
  validados, nunca o JSON interno diretamente.
- Campos omitidos preservam os valores atuais. `titulo`, `autores` e
  `genero_ids` não aceitam null na edição. Objeto vazio devolve o estado atual.
- Autores enviados substituem a lista inteira; lista vazia ou somente nomes em
  branco preserva os atuais, sem atribuir Autor desconhecido na edição.
- Autores particulares existentes no catálogo usam seu ID. Nomes novos ficam
  apenas na entrada particular, com `id: null` nas respostas do livro. Não criar
  sugestões públicas a partir dessas correções privadas.
- Gêneros enviados substituem a lista, precisam existir e conter pelo menos um ID.
- Omitir capa preserva; string vazia ou null explícito remove apenas a capa pessoal.
  No cadastro de um livro já presente no catálogo, capa omitida herda a global.
- Verificar duplicidade entre os valores efetivos da própria biblioteca; erro
  desfaz toda a edição. Preservar status e nota nos PATCHs dos demais campos.
- Excluir remove somente `biblioteca_usuario`. Livro global, autores, gêneros e
  outras bibliotecas continuam. Sucesso: 204 sem corpo; repetir a exclusão: 404.

## Autores, consultas e filtros

- Autores são compartilhados. Contas autenticadas podem listar, pesquisar e
  cadastrar; somente administração pode corrigir ou excluir registros globais.
- Nome obrigatório e não vazio. Nome normalizado já cadastrado retorna 409.
  Edição mantém o ID; corrigir capitalização ou reenviar o próprio nome é permitido.
  Não unir autores automaticamente. Registro ausente retorna 404.
- Exclusão de autor com qualquer livro do catálogo vinculado retorna 409, mesmo
  que esse livro não esteja mais em uma biblioteca pessoal. Sem vínculo: 204.
- `GET /autores?nome=` aceita parte do nome, normaliza espaços/caixa e trata `%`
  e `_` literalmente. Sem parâmetro, listar todos por ID, inclusive sem livros.
  Sem resultado: 200 com `[]`; filtro vazio/só espaços: 422.
- `GET /livros` aceita `titulo` combinado com `autor_id` ou `autor_nome`.
  Rejeitar os dois filtros de autor juntos (422). Nome/título vazio: 422.
- Pesquisar os valores efetivos, inclusive personalizações. Restringir vínculos
  por conta no SQL e filtrar esses valores em Python nesta versão.
- Resposta inclui todos os autores/gêneros de cada livro, sem repeti-lo quando
  vários autores correspondem. Não remover acentos nem interpretar curingas.
- Biblioteca vazia: 200, `mensagem: "Sua biblioteca está vazia"`, `livros: []`.
  Sem livros para autor, inclusive ID inexistente: `Nenhum livro encontrado para
  esse autor`. Sem resultado com título: `Nenhum livro encontrado para os filtros
  informados`. Consultas vazias são sucesso, não erro.
- O filtro de status é do frontend, sobre os resultados recebidos; a API não tem
  parâmetro de status. Debounce de 300 ms e Enter antecipam buscas nas interfaces.

## Avaliações particulares

- Nota atual opcional: 0,5; 1; 1,5; 2; 2,5; 3; 3,5; 4; 4,5; 5. Zero é inválido;
  null representa sem avaliação. Decimal/NUMERIC sem escala fixa e CHECK no banco
  evitam aceitar valores arredondados como 3,51.
- Somente **Lido e Relendo** permitem adicionar/alterar nota. Outros status
  retornam 409 nessa tentativa, mas preservam a nota existente e permitem removê-la.
- `PATCH /livros/{livro_id}/avaliacao` exige o campo `avaliacao` (nota ou null),
  sessão, CSRF e vínculo pessoal. Campos extras/notas inválidas: 422.
- Respostas pessoais incluem `avaliacao` como número JSON ou null. Contas podem
  avaliar o mesmo livro de maneiras diferentes.
- Cards mostram nota e estrelas, ou Sem avaliação. Modal com cinco estrelas e
  dez opções radio nativas, clicáveis por metade e selecionáveis com Tab/setas.
  Exibir a nota numericamente e fornecer rótulos acessíveis.
- Seleção é rascunho. Somente Salvar/Remover envia a operação. Cancelar, Agora
  não, fechar ou Escape preserva a nota anterior e não desfaz cadastro/status.
- Oferecer o modal após cadastro como Lido/Relendo ou mudança para esses status,
  inclusive Lido para Relendo e vice-versa e alteração confirmada após duplicidade.
  Mesmo status não oferece de novo. Pré-selecionar nota existente.
- Falha mantém a seleção para nova tentativa, sem desfazer a operação anterior.
  Bloquear repetição/fechamento durante envio e limpar o modal ao encerrar a sessão.

## Contas e autenticação

- Oferecer **Manter conectado por 30 dias** no login, desmarcado por padrão.
  Aceitar apenas booleano no campo `manter_conectado`; omissão equivale a falso.
  Usar o mesmo prazo absoluto no banco e no cookie; leituras não renovam a sessão.
  Logout revoga a sessão independentemente do prazo. Sessões existentes não mudam.
- Permitir que o gerenciador de senhas do navegador salve/preencha as credenciais
  com atributos autocomplete apropriados. A oferta depende do navegador; não
  guardar senha em armazenamento JavaScript ou cookie da aplicação.

- Limitação implementada por IP/rota antes de validar/processar a senha: 10 chamadas
  de login em 60 segundos e 5 cadastros em 600 segundos, em janela deslizante.
  Contar sucessos e erros. Retornar 429 com Retry-After e no-store; chamadas
  bloqueadas não estendem o prazo nem alteram contas/sessões. Consultas e logout
  não entram nessas cotas. Defaults configuráveis por inteiros positivos.
- Contadores em memória, relógio monotônico, reserva atômica e capacidade máxima
  de 10.000 pares IP/rota. Limpam expirados oportunisticamente e reiniciam com o
  processo. Adequado ao único worker atual; múltiplas instâncias exigem limite
  compartilhado. A proteção é por IP, não por conta ou contra origens distribuídas.
  Usar somente o IP interpretado pelo servidor; configurar proxy confiável antes
  da publicação. Contrato, variáveis e verificações em `docs/LIMITES.md`.

- Cadastro livre com nome de 1 a 120 caracteres (espaços normalizados), e-mail
  validado e único por `casefold()`, senha de 7 a 128 caracteres. Não normalizar
  a senha; rejeitar somente espaços. Nunca aceitar papel/ativação/hash pelo cadastro.
- Criar somente contas comuns ativas, sem livros, e retornar ID/nome/e-mail (201).
  E-mail repetido: 409 sem substituir senha; dados inválidos/extras: 422 sem
  devolver valores de entrada. Não há confirmação de e-mail ou recuperação de senha.
- Armazenar somente hash Argon2id com salt aleatório. Credenciais do PostgreSQL
  são distintas das credenciais das contas do Book Vault.
- Primeira conta administrativa é preparada de forma controlada por ferramenta
  local, inativa até definir senha pelo terminal oculto. Nunca promover o primeiro
  cadastro público automaticamente. Não versionar identidade/credenciais reais.
- Sessão opaca com prazo absoluto de 24 horas por padrão ou 30 dias ao marcar
  `manter_conectado: true` no login, cookie HttpOnly, SameSite=Lax,
  host-only e Secure em HTTPS. Banco guarda hash SHA-256 do identificador aleatório
  de 256 bits, usuário e validade, sem depender da memória do servidor.
- Novo login troca o identificador e revoga a sessão recebida no cookie; outras
  sessões de dispositivos continuam independentes. Logout revoga no banco e apaga
  o cookie. Expiração, conta inativa ou sessão inválida retorna 401.
- Login exige `X-BookVault-Client: book-vault`. Escritas autenticadas exigem
  `X-CSRF-Token`, derivado da sessão. Conferir origem e não habilitar CORS aberto
  com credenciais. Falha de permissão/CSRF: 403. Respostas privadas sem cache.
- Frontend recupera sessão ao abrir, confirma a conta antes das operações e
  descarta respostas antigas. Senhas são limpas dos campos após envio; nada de
  senha/token em localStorage. Sair/expirar/trocar conta limpa os dados da interface.
- Depois de criar conta pelo site, abrir login com e-mail preenchido, sem login
  automático. Em falha de rede no logout, não informar saída concluída.
- Menu pede login com senha oculta e usa cookies/CSRF em memória; 0 faz logout.
  Avaliações, capas e busca por título não têm formulário próprio no terminal.

## Persistência, testes e documentação

- Transações confirmam operações relacionadas juntas; erros fazem rollback.
  PostgreSQL usa bloqueio consultivo transacional comum e READ COMMITTED;
  SQLite usa BEGIN IMMEDIATE. Escritas SQL externas precisam respeitar o protocolo.
- Inicialização idempotente cria tabelas/gêneros e acrescenta colunas opcionais
  de capa e avaliação em instalações anteriores. Não é um sistema geral de
  migrações versionadas. Nunca apagar/recriar dados reais para atualizar a aplicação.
- `migracao.py` é somente para cinco tabelas do legado SQLite: backup consistente,
  destino legado vazio, IDs/vínculos preservados e sequências ajustadas. Não usar
  para transportar contas, sessões ou bibliotecas multiusuário.
- Transferir a instalação atual para outra máquina exige backup PostgreSQL completo
  e restauração planejada, não o importador legado. Volume não substitui backup.
- Mudanças de banco reais exigem backup e ensaio de restauração. Nos cortes locais,
  os sete livros/vínculos foram preservados; as contagens são registros históricos.
- Última suíte completa: **113 testes aprovados**, com SQLite, PostgreSQL temporário,
  HTTP real e eventos JavaScript. Node usa DOM simplificado; conferências visuais
  e de cliques/teclado foram feitas separadamente no Chrome.
- CI executa em push/PR/acionamento manual, sem acesso ao banco pessoal. Resultado
  local não comprova Actions remoto; as execuções remotas das etapas anteriores
  foram conferidas com 113 testes aprovados. Hospedagem foi feita manualmente,
  separada desses testes; não há implantação automática pelo Actions.
- Guias devem refletir o código e distinguir implementado, histórico e futuro.
  A revisão documental de 02/12/2026 não altera regras de negócio.

## Próximas etapas e limitações conhecidas

- Preparação em 08/12/2026: `compose.producao.yaml` independente, credenciais
  separadas e PostgreSQL sem publicação de porta. A aplicação será dona dos
  objetos do próprio schema para manter a inicialização atual; não é limitada
  somente a DML. Implantado na VPS; roteiro em `docs/PRODUCAO.md`.

- Publicado em `https://bookvault.gabrielweil.cloud/`: Caddy no host com HTTPS e
  redirecionamento HTTP, origem/cookies Secure configurados, banco restaurado e
  credencial da aplicação sem privilégios administrativos. O estudante confirmou
  login com duas contas, adição, edição e remoção no site. Banco local e VPS não
  sincronizam. Contagens e ownership foram conferidos no destino; igualdade
  integral de registros/sequências foi ensaiada localmente, não comprovada na VPS.
- Validação pública confirmada: IP real e rejeição de cabeçalho forjado, porta
  443 acessível com 5432/8000 inacessíveis externamente, cookie Secure/HttpOnly/Lax
  e logout removendo o cookie e mantendo login após F5. Casos negativos de sessão,
  CSRF e rate limit seguem cobertos localmente/CI; não são auditoria pública.
- Pendências operacionais: testar reinício e configurar backup automático externo
  com retenção e restauração. Não foram concluídos nesta etapa.
- Busca e seleção explícitas no catálogo local compartilhado continuam pendentes;
  reutilização de registro no cadastro manual já funciona, mas não é essa busca.
- Próxima funcionalidade aprovada: Open Library, ainda não implementada.
  Pesquisa sob demanda com identificação,
  cache, controle agregado de chamadas e respeito às regras do fornecedor; sem
  dumps ou coleta em massa. Rever diretrizes e termos ao retomar a integração.
- Histórico de releituras, ISBN/edições, homônimos e upload de capas são futuros.
  Confirmação/recuperação de e-mail/senha também não está implementada.
- Depois da revisão documental: preparar proteções de publicação em etapas,
  versionar/enviar as alterações quando autorizado e conferir CI remoto.

## Catálogo fixo de gêneros

Subgêneros entre parênteses orientam a escolha; não são registros separados.
Nenhuma conta cadastra novos gêneros pela API. Outros é escolha explícita, nunca
preenchimento automático. IDs devem ser consultados em `GET /generos`.

- Fantasia (alta fantasia, fantasia urbana, fantasia sombria, realismo mágico).
- Ficção científica (distopia, cyberpunk, viagens no tempo, exploração espacial).
- Mistério e suspense (policial, investigação, espionagem, suspense psicológico).
- Terror (sobrenatural, psicológico, gótico).
- Romance amoroso (contemporâneo, histórico, comédia romântica).
- Ficção geral (drama, aventura, humor, ficção histórica, ficção contemporânea).
- Poesia e textos breves (poesia, contos, crônicas).
- Teatro (tragédia, comédia, drama teatral).
- Quadrinhos (HQ, mangá, graphic novel).
- Biografias e memórias (biografia, autobiografia, diários, relatos pessoais).
- História e sociedade (história, política, sociologia, antropologia).
- Filosofia e espiritualidade (filosofia, religião, teologia, espiritualidade).
- Ciência e tecnologia (ciências naturais, matemática, computação, engenharia).
- Desenvolvimento pessoal e saúde (autoajuda, psicologia, bem-estar, saúde).
- Educação e estudos (pedagogia, idiomas, materiais didáticos).
- Negócios e economia (administração, empreendedorismo, finanças, economia).
- Artes e cultura (música, cinema, fotografia, arquitetura, crítica cultural).
- Interesses e vida prática (culinária, viagens, esportes, jardinagem, hobbies).
- Outros (quando nenhum dos gêneros anteriores representar adequadamente o livro; escolha explícita do usuário, não preenchimento automático).

### Manutenção das sessões

- Remover somente sessões com `expira_em <=` horário UTC de referência.
- Executar ao iniciar a API e após validar as credenciais de um login bem-sucedido.
- Comando manual: `docker compose exec book-vault python limpar_sessoes.py`.
- Preservar sessões válidas, seus prazos, contas e dados da biblioteca.
- Usar transação com rollback em caso de erro; a rotina pode ser repetida.
- Não há agendador periódico nesta etapa. Sessões expiradas continuam retornando 401 mesmo antes de sua remoção.
