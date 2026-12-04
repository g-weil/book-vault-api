// DOM simplificado com eventos reais do frontend e HTTP contra o banco descartável.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

class Elemento {
  constructor() {
    this.value = ""; this.children = []; this.eventos = {}; this.elementos = new Map();
    this.hidden = false; this.disabled = false; this.dataset = {}; this.textContent = "";
    this.classList = { add() {}, remove() {} };
    this.content = { cloneNode: () => new Elemento() };
  }
  querySelector(s) { if (!this.elementos.has(s)) this.elementos.set(s, new Elemento()); return this.elementos.get(s); }
  addEventListener(e, f) { this.eventos[e] = f; }
  async emitir(e) { if (e === "click" && this.disabled) return; await this.eventos[e]?.({ preventDefault() {} }); }
  append(...itens) { this.children.push(...itens); }
  replaceChildren(...itens) { this.children = itens; }
  setAttribute() {} removeAttribute() {} focus() {}
  showModal() { this.open = true; } close() { this.open = false; }
  reportValidity() { return true; }
}

const html = fs.readFileSync("frontend/index.html", "utf8");
const javascript = ["autenticacao.js", "avaliacoes.js", "app.js"].map(nome => fs.readFileSync(`frontend/${nome}`, "utf8")).join("\n");
for (const [, id] of javascript.matchAll(/querySelector\("#([^"$]+)"\)/g)) assert.ok(html.includes(`id="${id}"`), id);
assert.match(html, /id="conteudo-privado" hidden/);
assert.match(html, /id="conta-senha"[^>]+type="password"[^>]+minlength="7"/);
assert.match(html, /id="login-email"[^>]+autocomplete="username"/);
assert.match(html, /id="login-senha"[^>]+autocomplete="current-password"/);
assert.doesNotMatch(javascript, /localStorage|sessionStorage|console\.log/);

async function aguardar(condicao) {
  for (let i = 0; i < 250; i++) {
    if (condicao()) return;
    await new Promise(r => setTimeout(r, 20));
  }
  throw new Error("Estado esperado não foi alcançado.");
}

function pagina(cookieInicial = "") {
  const document = new Elemento();
  document.createElement = () => new Elemento();
  const elemento = s => document.querySelector(s);
  const pedidos = [];
  elemento("#form-cadastro").reset = () => {
    for (const id of ["titulo", "autores", "status", "capa"]) elemento(`#cadastro-${id}`).value = "";
  };
  elemento("#form-cadastro").querySelectorAll = () => elemento("#cadastro-generos").children
    .map(label => label.children[0]).filter(campo => campo.checked);
  let cookie = cookieInicial;
  let falharLogout = false;
  let falharSessao = false;
  let falharAvaliacao = false;
  let limitarLogin = false;
  let suspenderLivros = null;
  let liberarLivros = null;
  const contexto = vm.createContext({ document, console, URLSearchParams, setTimeout, clearTimeout, TypeError,
    fetch: async (caminho, opcoes = {}) => {
      const metodo = opcoes.method || "GET";
      // Registrar somente rota/método, nunca o corpo de senha ou o cookie.
      pedidos.push({ caminho, metodo });
      if (falharLogout && caminho === "/auth/logout") throw new Error("Falha simulada");
      if (falharSessao && caminho === "/auth/me") throw new Error("Falha simulada");
      if (falharAvaliacao && caminho.endsWith("/avaliacao") && metodo === "PATCH") throw new TypeError("Falha simulada");
      if (limitarLogin && caminho === "/auth/login") return new Response(JSON.stringify({detail:"Muitas tentativas. Aguarde 60 segundos e tente novamente."}),
        {status:429,headers:{"Content-Type":"application/json","Retry-After":"60"}});
      const resposta = await fetch(new URL(caminho, process.argv[2]), {
        ...opcoes, headers: { ...opcoes.headers, ...(cookie ? { Cookie: cookie } : {}) },
      });
      const recebido = resposta.headers.get("set-cookie");
      if (recebido) cookie = recebido.includes("Max-Age=0") ? "" : recebido.split(";")[0];
      if (suspenderLivros && caminho === "/livros" && metodo === "GET") {
        const confirmar = suspenderLivros;
        suspenderLivros = null;
        await new Promise(resolve => { liberarLivros = resolve; confirmar(); });
      }
      return resposta;
    },
  });
  vm.runInContext(javascript, contexto);
  return { elemento, pedidos, executar: codigo => vm.runInContext(codigo, contexto),
    getCookie: () => cookie, setCookie: c => { cookie = c; },
    falharLogout: valor => { falharLogout = valor; }, falharSessao: valor => { falharSessao = valor; },
    falharAvaliacao: valor => { falharAvaliacao = valor; },
    limitarLogin: valor => { limitarLogin = valor; },
    suspenderLivros: () => new Promise(resolve => { suspenderLivros = resolve; }),
    liberarLivros: () => liberarLivros(),
  };
}

async function cadastrar(p, email, senha = "teste77") {
  await p.elemento("#escolher-cadastro").emitir("click");
  p.elemento("#conta-nome").value = "Pessoa de teste";
  p.elemento("#conta-email").value = email;
  p.elemento("#conta-senha").value = senha;
  p.elemento("#conta-confirmacao").value = senha;
  await Promise.all([p.elemento("#form-conta").emitir("submit"), p.elemento("#form-conta").emitir("submit")]);
}

async function entrar(p, email, senha = "teste77") {
  await p.elemento("#escolher-login").emitir("click");
  p.elemento("#login-email").value = email;
  p.elemento("#login-senha").value = senha;
  await p.elemento("#form-login").emitir("submit");
}

async function executar() {
  const p = pagina();
  await aguardar(() => !p.executar("acessoEnviando"));
  assert.equal(p.elemento("#conteudo-privado").hidden, true);
  assert.equal(p.pedidos.some(r => r.caminho === "/livros"), false);
  await p.elemento("#escolher-cadastro").emitir("click");
  p.elemento("#conta-senha").value = "teste77";
  p.elemento("#conta-confirmacao").value = "outra77";
  await p.elemento("#form-conta").emitir("submit");
  assert.match(p.elemento("#mensagem-acesso").textContent, /não coincidem/);
  assert.equal(p.pedidos.some(r => r.caminho === "/usuarios"), false);
  assert.equal(p.elemento("#conta-senha").value, "");

  await cadastrar(p, "frontend-a@example.com");
  assert.equal(p.pedidos.filter(r => r.caminho === "/usuarios").length, 1);
  assert.equal(p.elemento("#form-login").hidden, false);
  assert.match(p.elemento("#mensagem-acesso").textContent, /Conta criada/);
  assert.equal(p.elemento("#login-email").value, "frontend-a@example.com");
  assert.equal(p.elemento("#conta-senha").value, "");
  await cadastrar(p, "frontend-a@example.com");
  assert.match(p.elemento("#mensagem-acesso").textContent, /Já existe/);
  assert.equal(p.elemento("#conta-confirmacao").value, "");
  await entrar(p, "frontend-a@example.com", "errada77");
  assert.match(p.elemento("#mensagem-acesso").textContent, /inválidos/);
  assert.equal(p.elemento("#login-senha").value, "");
  assert.equal(p.elemento("#conteudo-privado").hidden, true);

  p.limitarLogin(true);
  await entrar(p, "frontend-a@example.com");
  assert.equal(p.elemento("#conteudo-privado").hidden, true);
  assert.match(p.elemento("#mensagem-acesso").textContent, /Aguarde 60 segundos/);
  assert.equal(p.elemento("#login-senha").value, "");
  p.limitarLogin(false);
  p.elemento("#login-manter-conectado").checked = true;
  await entrar(p, "frontend-a@example.com");
  assert.ok(Date.parse(p.executar("sessaoAtual.expira_em")) - Date.now() > 29 * 86400000);
  assert.equal(p.elemento("#area-acesso").hidden, true);
  assert.equal(p.elemento("#nome-conta").textContent, "Pessoa de teste");
  assert.equal(p.elemento("#conteudo-privado").hidden, false);
  assert.equal(p.elemento("#estante").children.length, 0);
  assert.equal(p.elemento("#coluna-acoes-autores").hidden, true);
  const livro = await p.executar(`requisitar('/livros', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({titulo:'Livro privado A',autores:['Autora do teste'],genero_ids:[1],status:'Lido'})})`);
  await p.executar("carregarBiblioteca()");
  assert.equal(p.elemento("#estante").children.length, 1);
  await p.executar("carregarAutores()");
  assert.ok(p.elemento("#lista-autores").children.every(linha => linha.children[2].hidden));
  p.elemento("#livros-titulo").value = "privado";
  p.elemento("#cadastro-titulo").value = "Título ainda no formulário";
  p.falharLogout(true);
  await p.elemento("#sair-conta").emitir("click");
  assert.equal(p.elemento("#conteudo-privado").hidden, false);
  assert.match(p.elemento("#erro-conta").textContent, /Não foi possível confirmar/);
  p.falharLogout(false);
  await p.elemento("#sair-conta").emitir("click");
  assert.equal(p.getCookie(), "");
  assert.equal(p.elemento("#login-manter-conectado").checked, false);
  assert.equal(p.elemento("#conteudo-privado").hidden, true);
  assert.equal(p.elemento("#estante").children.length, 0);
  assert.equal(p.elemento("#lista-autores").children.length, 0);
  assert.equal(p.elemento("#livros-titulo").value, "");
  assert.equal(p.elemento("#cadastro-titulo").value, "");

  await cadastrar(p, "frontend-b@example.com");
  await entrar(p, "frontend-b@example.com");
  assert.equal(p.elemento("#estante").children.length, 0);
  const restaurada = pagina(p.getCookie());
  await aguardar(() => restaurada.executar("sessaoAtual !== null && !acessoEnviando"));
  assert.equal(restaurada.elemento("#conteudo-privado").hidden, false);
  assert.equal(restaurada.elemento("#estante").children.length, 0);
  await restaurada.elemento("#sair-conta").emitir("click");
  await p.executar("carregarBiblioteca()");
  assert.equal(p.elemento("#conteudo-privado").hidden, true);
  assert.match(p.elemento("#mensagem-acesso").textContent, /expirou/);

  // Uma resposta da conta A que chega depois do logout não repõe seus cards.
  await entrar(p, "frontend-a@example.com");
  const suspensa = p.suspenderLivros();
  const cargaAntiga = p.executar("carregarBiblioteca()");
  await suspensa;
  await p.elemento("#sair-conta").emitir("click");
  await entrar(p, "frontend-b@example.com");
  p.liberarLivros();
  await cargaAntiga;
  assert.equal(p.elemento("#estante").children.length, 0);

  // Cookie substituído em outra aba: impedir que um formulário antigo grave em B.
  const outra = pagina();
  await aguardar(() => !outra.executar("acessoEnviando"));
  await entrar(outra, "frontend-a@example.com");
  outra.setCookie(p.getCookie());
  const antes = outra.pedidos.filter(r => r.metodo === "PATCH").length;
  await assert.rejects(outra.executar(`requisitar('/livros/${livro.livro.id}', {method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({titulo:'Incorreto'})})`));
  assert.equal(outra.pedidos.filter(r => r.metodo === "PATCH").length, antes);
  assert.equal(outra.elemento("#conteudo-privado").hidden, true);

  p.falharSessao(true);
  await p.executar("inicializarSessao()");
  assert.equal(p.elemento("#tentar-sessao").hidden, false);
  assert.equal(p.elemento("#conteudo-privado").hidden, true);
  p.falharSessao(false);
  await p.elemento("#tentar-sessao").emitir("click");
  assert.equal(p.elemento("#conteudo-privado").hidden, false);
  console.log("OK: cadastro, confirmação, duplicidade, login, sessão restaurada, logout, expiração, contas distintas, CSRF e respostas antigas.");
}

module.exports = { pagina, aguardar, cadastrar, entrar };
if (require.main === module) executar().catch(erro => { console.error(erro); process.exitCode = 1; });
