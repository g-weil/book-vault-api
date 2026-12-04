# Limitação de tentativas de acesso

Implementada em 02/12/2026. Proteção local por IP e rota, em `limites.py`, aplicada
pelo middleware antes da validação do corpo e do processamento Argon2.
Não bloqueia ou modifica contas no banco e não exige uma migração.

## Valores padrão

| Rota | Limite por IP | Janela deslizante |
| --- | --- | --- |
| POST `/auth/login` | 10 tentativas | 60 segundos |
| POST `/usuarios` | 5 tentativas | 600 segundos |

Todas as chamadas a essas rotas contam, inclusive as bem-sucedidas, com senha
incorreta, origem/cabeçalho inválido ou dados que geram 422. O objetivo é limitar
também o trabalho de validação e hash. O limitador não lê ou guarda o corpo, senha
ou e-mail; mantém somente rota, IP e instantes de tentativas em memória.

Ao exceder o limite, a API retorna **429** com JSON `detail`, `Retry-After` com
segundos de espera arredondados para cima e `Cache-Control: no-store`. As tentativas
rejeitadas não estendem a janela. Ao expirar a tentativa mais antiga, uma vaga pode
ser liberada; não é um bloqueio permanente nem uma alteração no estado da conta.

Login e cadastro têm contadores separados. Consultas, operações da biblioteca,
`/auth/me`, `/auth/logout` e `/health` não entram nesses limites. Uma sessão válida
permanece utilizável mesmo se novas tentativas de login forem limitadas. Frontend
e menu mostram a mensagem de espera; não fazem novas tentativas automaticamente.

## Configuração

| Variável | Padrão |
| --- | --- |
| `BOOK_VAULT_LOGIN_LIMITE` | 10 |
| `BOOK_VAULT_LOGIN_JANELA_SEGUNDOS` | 60 |
| `BOOK_VAULT_CADASTRO_LIMITE` | 5 |
| `BOOK_VAULT_CADASTRO_JANELA_SEGUNDOS` | 600 |

Valores precisam ser inteiros positivos; configuração inválida impede iniciar a
aplicação. Sem variáveis, os padrões já funcionam. O modelo `.env.postgres.example`
contém essas chaves. Para ajustar uma instalação, acrescentar apenas essas chaves
ao `.env.postgres` existente ou ao ambiente da aplicação, preservando credenciais.
Não copiar o modelo por cima do arquivo real. Recriar o serviço para reler valores:

```bash
docker compose up -d --build --wait
```

## Escopo e memória

O Dockerfile atual usa **um processo Uvicorn**. O limitador usa relógio monotônico
e trava para reservar tentativas atomicamente. Não depende de hora/fuso do sistema.
Os contadores reiniciam quando a aplicação reinicia e não são compartilhados entre
processos, instâncias ou réplicas. Antes de escalar, escolher armazenamento de
limites compartilhado ou controle equivalente no proxy; aumentar workers sem
adaptar isso multiplica as cotas disponíveis.

A memória admite no máximo 10.000 pares IP/rota. Entradas expiradas são removidas
oportunisticamente em novas chamadas. Não expulsar um par ativo para abrir vaga:
se a capacidade estiver cheia, novas chaves recebem 429 até liberar espaço.
Pessoas que compartilham o mesmo IP público também compartilham a cota. Esta é
limitação por origem, não por conta, e não impede tentativas distribuídas por IPs
diferentes. A estratégia poderá ser ampliada conforme o uso real.

## IP real atrás do proxy

O código usa `request.client.host`, interpretado pelo Uvicorn; não lê diretamente
`X-Forwarded-For` ou `X-Real-IP`. O proxy precisa produzir cabeçalhos corretos,
e somente seu endereço/rede deve ser confiável no servidor.

Na VPS, configurar **`FORWARDED_ALLOW_IPS`** no ambiente da aplicação com o IP/rede
real do proxy que alcança o contêiner. A variável é lida pelo Uvicorn, cujo suporte
a proxy headers vem habilitado por padrão, restrito aos pares confiáveis.
Não usar `*` indiscriminadamente nem expor a porta interna ao público. No Compose
local, o host/gateway visto pelo contêiner pode diferir de 127.0.0.1; conferir na
implantação, sem copiar um IP ilustrativo como configuração real.

Sem a configuração correta, visitantes podem aparecer como o mesmo IP do proxy
e dividir uma única cota. Confiar em cabeçalhos vindos de qualquer cliente permite
forjar endereços e contornar a proteção. Validar esse caminho na VPS antes de
liberar o acesso público. Ver [o guia de implantação](DEPLOY_VPS.md).

## Verificação

A suíte completa passou com **102 testes**, incluindo:

- Janela deslizante, liberação sem sleeps, arredondamento do prazo e rejeição que
  não estende a espera, usando relógio controlado.
- IPs/rotas independentes, IPv4 mapeado em IPv6, configuração e memória limitada.
- Reservas simultâneas sem ultrapassar a cota.
- HTTP real em SQLite/PostgreSQL temporários: 429 antes da verificação de senha,
  tentativas inválidas contadas, liberação após o prazo, ausência de contas criadas
  por pedidos bloqueados e preservação de sessão/logout.
- Cabeçalhos de IP forjados rejeitados como mecanismo de troca de IP, com proxy
  headers desabilitados no servidor dos testes (cliente direto não confiável).
- Frontend exibindo a espera diante de uma resposta 429 simulada e limpando a senha.

Os cenários gerais de CRUD usam cotas altas e independentes por teste, para não
misturar seus resultados com throttling. Os testes específicos usam cotas pequenas
e relógios controlados. Nenhuma conta real foi usada para provocar um bloqueio.

Referências: [429 e Retry-After no RFC 6585](https://www.rfc-editor.org/rfc/rfc6585#section-4),
[proxy headers no Uvicorn](https://uvicorn.dev/settings/) e
[throttling na OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html).
