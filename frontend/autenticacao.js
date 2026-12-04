// A senha só é enviada ao endpoint correspondente. Sessão/CSRF ficam em memória;
// o navegador controla o cookie HttpOnly, que o JavaScript não consegue ler.
let sessaoAtual = null;
let versaoSessao = 0;
let acessoEnviando = false;

const areaAcesso = document.querySelector("#area-acesso");
const mensagemAcesso = document.querySelector("#mensagem-acesso");
const formLogin = document.querySelector("#form-login");
const formConta = document.querySelector("#form-conta");

function limparSenhasAcesso() {
  for (const id of ["login-senha", "conta-senha", "conta-confirmacao"]) {
    document.querySelector(`#${id}`).value = "";
  }
}

function mensagemDeAcesso(texto, erro = false) {
  mensagemAcesso.textContent = texto;
  if (erro) mensagemAcesso.classList.add("error");
  else mensagemAcesso.classList.remove("error");
}

function acessoOcupado(ocupado) {
  acessoEnviando = ocupado;
  for (const id of ["campos-login", "campos-conta", "escolher-login", "escolher-cadastro", "tentar-sessao"]) {
    document.querySelector(`#${id}`).disabled = ocupado;
  }
}

function escolherAcesso(cadastro, aviso = "") {
  limparSenhasAcesso();
  formLogin.hidden = cadastro;
  formConta.hidden = !cadastro;
  document.querySelector("#escolher-login").setAttribute("aria-pressed", String(!cadastro));
  document.querySelector("#escolher-cadastro").setAttribute("aria-pressed", String(cadastro));
  document.querySelector("#titulo-acesso").textContent = cadastro
    ? "Uma estante só sua." : "Entre para continuar sua história.";
  mensagemDeAcesso(aviso);
  document.querySelector(cadastro ? "#conta-nome" : "#login-email").focus();
}

function encerrarSessaoVisual(aviso = "") {
  versaoSessao++;
  sessaoAtual = null;
  document.querySelector("#login-manter-conectado").checked = false;
  limparDadosDaConta();
  limparSenhasAcesso();
  for (const id of ["login-email", "conta-nome", "conta-email"]) document.querySelector(`#${id}`).value = "";
  document.querySelector("#conteudo-privado").hidden = true;
  document.querySelector("#conta-conectada").hidden = true;
  document.querySelector("#nome-conta").textContent = "";
  document.querySelector("#erro-conta").textContent = "";
  document.querySelector("#nav-biblioteca").disabled = true;
  document.querySelector("#nav-autores").disabled = true;
  document.querySelector("#secao-atual").textContent = "Acesso";
  document.title = "Entre · Book Vault";
  areaAcesso.hidden = false;
  escolherAcesso(false, aviso);
  acessoOcupado(false);
}

async function abrirSessao(dados) {
  versaoSessao++;
  limparDadosDaConta();
  limparSenhasAcesso();
  sessaoAtual = dados;
  areaAcesso.hidden = true;
  document.querySelector("#conteudo-privado").hidden = false;
  document.querySelector("#conta-conectada").hidden = false;
  document.querySelector("#nome-conta").textContent = dados.usuario.nome;
  document.querySelector("#erro-conta").textContent = "";
  document.querySelector("#nav-biblioteca").disabled = false;
  document.querySelector("#nav-autores").disabled = false;
  document.querySelector("#coluna-acoes-autores").hidden = dados.usuario.papel !== "administrador";
  document.querySelector("#secao-atual").textContent = "Biblioteca";
  document.title = "Minha biblioteca · Book Vault";
  await carregarBiblioteca();
  document.querySelector("#titulo-acervo").focus();
}

async function solicitarAcesso(caminho, dados, headers = {}) {
  const resposta = await fetch(caminho, {
    method: "POST", credentials: "same-origin",
    headers: { "Content-Type": "application/json", ...headers }, body: JSON.stringify(dados),
  });
  if (resposta.status === 204) return null;
  const conteudo = await resposta.json();
  if (!resposta.ok) {
    const erro = new Error(typeof conteudo.detail === "string" ? conteudo.detail : "Confira os dados informados e tente novamente.");
    erro.codigo = resposta.status;
    throw erro;
  }
  return conteudo;
}

async function inicializarSessao() {
  const versao = ++versaoSessao;
  acessoOcupado(true);
  document.querySelector("#tentar-sessao").hidden = true;
  mensagemDeAcesso("Verificando sua sessão…");
  try {
    const resposta = await fetch("/auth/me", { credentials: "same-origin" });
    if (versao !== versaoSessao) return;
    if (resposta.status === 401) {
      encerrarSessaoVisual();
      return;
    }
    if (!resposta.ok) throw new Error();
    const dados = await resposta.json();
    if (versao !== versaoSessao) return;
    await abrirSessao(dados);
  } catch {
    if (versao !== versaoSessao) return;
    encerrarSessaoVisual("Não foi possível conectar ao Book Vault. Confira a conexão e tente novamente.");
    mensagemAcesso.classList.add("error");
    document.querySelector("#tentar-sessao").hidden = false;
  } finally {
    acessoOcupado(false);
  }
}

document.querySelector("#escolher-login").addEventListener("click", () => escolherAcesso(false));
document.querySelector("#escolher-cadastro").addEventListener("click", () => escolherAcesso(true));
document.querySelector("#tentar-sessao").addEventListener("click", inicializarSessao);

formLogin.addEventListener("submit", async evento => {
  evento.preventDefault();
  if (acessoEnviando || !formLogin.reportValidity()) return;
  acessoOcupado(true);
  mensagemDeAcesso("Entrando…");
  try {
    const dados = await solicitarAcesso("/auth/login", {
      email: document.querySelector("#login-email").value.trim(),
      senha: document.querySelector("#login-senha").value,
      manter_conectado: document.querySelector("#login-manter-conectado").checked,
    }, { "X-BookVault-Client": "book-vault" });
    limparSenhasAcesso();
    await abrirSessao(dados);
  } catch (erro) {
    mensagemDeAcesso(erro.codigo ? erro.message : "Não foi possível entrar. Confira a conexão e tente novamente.", true);
  } finally {
    limparSenhasAcesso();
    acessoOcupado(false);
  }
});

formConta.addEventListener("submit", async evento => {
  evento.preventDefault();
  if (acessoEnviando || !formConta.reportValidity()) return;
  const senha = document.querySelector("#conta-senha").value;
  if (senha !== document.querySelector("#conta-confirmacao").value) {
    mensagemDeAcesso("As senhas não coincidem. Digite novamente.", true);
    limparSenhasAcesso();
    document.querySelector("#conta-senha").focus();
    return;
  }
  acessoOcupado(true);
  mensagemDeAcesso("Criando sua conta…");
  const email = document.querySelector("#conta-email").value.trim();
  try {
    await solicitarAcesso("/usuarios", { nome: document.querySelector("#conta-nome").value, email, senha });
    escolherAcesso(false, "Conta criada! Entre com seu e-mail e senha para abrir sua biblioteca.");
    document.querySelector("#login-email").value = email;
    document.querySelector("#conta-nome").value = "";
    document.querySelector("#conta-email").value = "";
    document.querySelector("#login-senha").focus();
  } catch (erro) {
    mensagemDeAcesso(erro.codigo ? erro.message : "Não foi possível criar a conta. Confira a conexão e tente novamente.", true);
  } finally {
    limparSenhasAcesso();
    acessoOcupado(false);
  }
});

document.querySelector("#sair-conta").addEventListener("click", async () => {
  const botao = document.querySelector("#sair-conta");
  if (!sessaoAtual || botao.disabled) return;
  botao.disabled = true;
  document.querySelector("#erro-conta").textContent = "";
  try {
    await solicitarAcesso("/auth/logout", undefined, { "X-CSRF-Token": sessaoAtual.csrf_token });
    encerrarSessaoVisual("Você saiu da sua conta.");
  } catch (erro) {
    if (erro.codigo === 401) encerrarSessaoVisual("Sua sessão expirou. Entre novamente.");
    else document.querySelector("#erro-conta").textContent = "Não foi possível confirmar a saída. Tente novamente.";
  } finally {
    botao.disabled = false;
  }
});
