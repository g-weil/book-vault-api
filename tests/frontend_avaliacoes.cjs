const assert = require("node:assert/strict");
const { pagina, aguardar, cadastrar, entrar } = require("./frontend_autenticacao.cjs");

async function executar() {
  const p = pagina();
  const e = p.elemento;
  await aguardar(() => !p.executar("acessoEnviando"));
  await cadastrar(p, "estrelas@example.com");
  await entrar(p, "estrelas@example.com");
  const notas = e("#opcoes-avaliacao").children.map(label => Number(label.children[0].value));
  assert.deepEqual(notas, Array.from({length:10}, (_, i) => (i + 1) / 2));

  const patches = () => p.pedidos.filter(r => r.metodo === "PATCH" && r.caminho.endsWith("/avaliacao")).length;
  const biblioteca = () => p.executar("requisitar('/livros')");
  const card = () => e("#estante").children[0];
  async function selecionar(nota) {
    const radio = e("#opcoes-avaliacao").children[nota * 2 - 1].children[0];
    radio.checked = true;
    await radio.emitir("change");
  }
  async function novo(titulo, status) {
    await e("#novo-livro").emitir("click");
    await aguardar(() => e("#cadastro-generos").children.length === 19);
    e("#cadastro-titulo").value = titulo;
    e("#cadastro-status").value = status;
    e("#cadastro-generos").children[0].children[0].checked = true;
    await e("#form-cadastro").emitir("submit");
  }
  async function mudar(status) {
    await card().querySelector(".status-button").emitir("click");
    e("#novo-status").value = status;
    await e("#form-status").emitir("submit");
  }

  await novo("Livro avaliado", "Lido");
  assert.equal(e("#modal-avaliacao").open, true);
  assert.equal(e("#cancelar-avaliacao").textContent, "Agora não");
  assert.equal(e("#salvar-avaliacao").disabled, true);
  await e("#form-avaliacao").emitir("submit");
  assert.equal(patches(), 0);
  await e("#cancelar-avaliacao").emitir("click");
  assert.equal((await biblioteca()).livros[0].avaliacao, null);
  assert.equal(card().querySelector(".rating-value").textContent, "Sem avaliação");

  await card().querySelector(".rating-button").emitir("click");
  for (const nota of notas) {
    await selecionar(nota);
    assert.equal(p.executar("notaSelecionada"), nota);
  }
  await selecionar(3.5);
  assert.equal(patches(), 0);
  assert.match(e("#nota-avaliacao").textContent, /3,5/);
  assert.deepEqual(e("#estrelas-avaliacao").children.map(s => s.dataset.preenchimento), ["100", "100", "100", "50", "0"]);
  await Promise.all([e("#form-avaliacao").emitir("submit"), e("#form-avaliacao").emitir("submit")]);
  assert.equal(patches(), 1);
  assert.equal((await biblioteca()).livros[0].avaliacao, 3.5);
  assert.match(card().querySelector(".rating-value").textContent, /3,5/);
  assert.equal(e("#modal-avaliacao").open, false);

  await card().querySelector(".rating-button").emitir("click");
  assert.equal(p.executar("notaSelecionada"), 3.5);
  await selecionar(4.5);
  await e("#modal-avaliacao").emitir("cancel");
  assert.equal(e("#modal-avaliacao").open, false);
  assert.equal((await biblioteca()).livros[0].avaliacao, 3.5);
  assert.equal(patches(), 1);

  await mudar("Relendo");
  assert.equal(e("#modal-avaliacao").open, true);
  assert.equal(p.executar("notaSelecionada"), 3.5);
  await e("#cancelar-avaliacao").emitir("click");
  assert.equal((await biblioteca()).livros[0].status, "Relendo");
  await mudar("Relendo");
  assert.equal(e("#modal-avaliacao").open, false);
  assert.match(e("#erro-status").textContent, /possui esse status/);
  await e("#cancelar-status").emitir("click");

  await mudar("Lendo");
  assert.equal(e("#modal-avaliacao").open, false);
  assert.equal((await biblioteca()).livros[0].avaliacao, 3.5);
  assert.equal(card().querySelector(".rating-button").textContent, "Ver avaliação");
  await card().querySelector(".rating-button").emitir("click");
  assert.equal(e("#campos-avaliacao").disabled, true);
  assert.equal(e("#salvar-avaliacao").hidden, true);
  await selecionar(5);
  assert.equal(p.executar("notaSelecionada"), 3.5);
  await e("#remover-avaliacao").emitir("click");
  assert.equal((await biblioteca()).livros[0].avaliacao, null);
  assert.equal(card().querySelector(".rating-button").hidden, true);

  await mudar("Lido");
  assert.equal(e("#modal-avaliacao").open, true);
  p.falharAvaliacao(true);
  await selecionar(0.5);
  await e("#form-avaliacao").emitir("submit");
  assert.equal(e("#modal-avaliacao").open, true);
  assert.match(e("#erro-avaliacao").textContent, /Não foi possível salvar/);
  assert.equal(e("#salvar-avaliacao").disabled, false);
  assert.equal((await biblioteca()).livros[0].status, "Lido");
  assert.equal((await biblioteca()).livros[0].avaliacao, null);
  p.falharAvaliacao(false);
  await e("#form-avaliacao").emitir("submit");
  assert.equal((await biblioteca()).livros[0].avaliacao, 0.5);

  await card().querySelector(".rating-button").emitir("click");
  p.falharAvaliacao(true);
  await e("#remover-avaliacao").emitir("click");
  assert.equal((await biblioteca()).livros[0].avaliacao, 0.5);
  p.falharAvaliacao(false);
  await e("#remover-avaliacao").emitir("click");
  assert.equal((await biblioteca()).livros[0].avaliacao, null);

  // O caminho de duplicidade oferece nota só depois de confirmar a mudança.
  await novo("Duplicado", "Quero ler");
  assert.equal(e("#modal-avaliacao").open, false);
  await novo("Duplicado", "Lido");
  assert.equal(e("#cadastro-duplicado").hidden, false);
  assert.equal(e("#modal-avaliacao").open, false);
  await e("#alterar-duplicado").emitir("click");
  assert.equal(e("#modal-avaliacao").open, true);
  await e("#cancelar-avaliacao").emitir("click");

  await novo("Releitura nova", "Relendo");
  assert.equal(e("#modal-avaliacao").open, true);
  await selecionar(5);
  await e("#sair-conta").emitir("click");
  assert.equal(e("#modal-avaliacao").open, false);
  assert.equal(p.executar("livroAvaliacao"), null);
  assert.equal(e("#livro-avaliacao").textContent, "");
  assert.equal(e("#estante").children.length, 0);
  console.log("OK: dez notas, meias estrelas, cards, modal opcional, cancelamento, status, remoção, falhas, retry, CSRF e limpeza ao sair.");
}

executar().catch(erro => { console.error(erro); process.exitCode=1; });
