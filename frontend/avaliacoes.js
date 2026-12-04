// Selecionar estrelas altera apenas o rascunho. Somente Salvar/Remover chama a API.
const modalAvaliacao = document.querySelector("#modal-avaliacao");
const formAvaliacao = document.querySelector("#form-avaliacao");
const opcoesAvaliacao = document.querySelector("#opcoes-avaliacao");
let livroAvaliacao = null;
let notaSelecionada = null;
let avaliacaoEnviando = false;
let versaoAvaliacao = 0;
const radiosAvaliacao = [];

function permiteAvaliar(livro) {
  return ["Lido", "Relendo"].includes(livro.status);
}

function textoNota(nota) {
  return Number(nota).toLocaleString("pt-BR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
}

function desenharEstrelas(container, nota) {
  container.replaceChildren();
  for (let i = 0; i < 5; i++) {
    const estrela = document.createElement("span");
    estrela.className = "rating-star";
    estrela.textContent = "★";
    estrela.dataset.preenchimento = String(Math.max(0, Math.min(100, (Number(nota || 0) - i) * 100)));
    container.append(estrela);
  }
}

function atualizarControlesAvaliacao() {
  const podeEditar = livroAvaliacao && permiteAvaliar(livroAvaliacao);
  document.querySelector("#campos-avaliacao").disabled = avaliacaoEnviando || !podeEditar;
  for (const id of ["fechar-avaliacao", "cancelar-avaliacao", "remover-avaliacao"]) {
    document.querySelector(`#${id}`).disabled = avaliacaoEnviando;
  }
  document.querySelector("#salvar-avaliacao").disabled = avaliacaoEnviando || !podeEditar || notaSelecionada === null;
  document.querySelector("#salvar-avaliacao").hidden = !podeEditar;
  document.querySelector("#salvar-avaliacao").textContent = avaliacaoEnviando ? "Salvando…" : "Salvar avaliação";
}

function selecionarNota(nota) {
  if (avaliacaoEnviando || !livroAvaliacao || !permiteAvaliar(livroAvaliacao)) return;
  notaSelecionada = nota;
  for (const radio of radiosAvaliacao) radio.checked = Number(radio.value) === nota;
  desenharEstrelas(document.querySelector("#estrelas-avaliacao"), nota);
  document.querySelector("#nota-avaliacao").textContent = `${textoNota(nota)} / 5 estrelas`;
  document.querySelector("#erro-avaliacao").textContent = "";
  atualizarControlesAvaliacao();
}

for (let metade = 1; metade <= 10; metade++) {
  const nota = metade / 2;
  const label = document.createElement("label");
  const radio = document.createElement("input");
  radio.type = "radio";
  radio.name = "avaliacao";
  radio.value = String(nota);
  radio.className = "sr-only";
  radio.setAttribute("aria-label", `${textoNota(nota)} de 5 estrelas`);
  radio.addEventListener("change", () => { if (radio.checked) selecionarNota(nota); });
  const descricao = document.createElement("span");
  descricao.className = "sr-only";
  descricao.textContent = `${textoNota(nota)} de 5 estrelas`;
  label.append(radio, descricao);
  opcoesAvaliacao.append(label);
  radiosAvaliacao.push(radio);
}

function abrirModalAvaliacao(livro, opcional = false) {
  if (!sessaoAtual || (!permiteAvaliar(livro) && livro.avaliacao == null)) return;
  versaoAvaliacao++;
  livroAvaliacao = livro;
  notaSelecionada = livro.avaliacao == null ? null : Number(livro.avaliacao);
  avaliacaoEnviando = false;
  document.querySelector("#livro-avaliacao").textContent = livro.titulo;
  document.querySelector("#erro-avaliacao").textContent = "";
  document.querySelector("#ajuda-avaliacao").textContent = !permiteAvaliar(livro)
    ? "Sua nota foi preservada. Para alterá-la, o status precisa ser Lido ou Relendo. Você pode removê-la agora."
    : opcional ? "O livro já foi salvo. Quer avaliá-lo agora? Esta etapa é opcional."
    : "Escolha sua nota para esta leitura. A avaliação pertence somente à sua biblioteca.";
  document.querySelector("#cancelar-avaliacao").textContent = opcional ? "Agora não" : "Cancelar";
  document.querySelector("#remover-avaliacao").hidden = livro.avaliacao == null;
  for (const radio of radiosAvaliacao) radio.checked = notaSelecionada !== null && Number(radio.value) === notaSelecionada;
  desenharEstrelas(document.querySelector("#estrelas-avaliacao"), notaSelecionada);
  document.querySelector("#nota-avaliacao").textContent = notaSelecionada === null ? "Escolha uma nota." : `${textoNota(notaSelecionada)} / 5 estrelas`;
  atualizarControlesAvaliacao();
  if (!modalAvaliacao.open) modalAvaliacao.showModal();
  if (permiteAvaliar(livro)) (radiosAvaliacao.find(r => r.checked) || radiosAvaliacao[0]).focus();
  else document.querySelector("#remover-avaliacao").focus();
}

function oferecerAvaliacao(livro, sessaoDaOperacao) {
  if (sessaoAtual && versaoSessao === sessaoDaOperacao && permiteAvaliar(livro)) abrirModalAvaliacao(livro, true);
}

function limparAvaliacao() {
  versaoAvaliacao++;
  livroAvaliacao = null;
  notaSelecionada = null;
  avaliacaoEnviando = false;
  for (const radio of radiosAvaliacao) radio.checked = false;
  document.querySelector("#livro-avaliacao").textContent = "";
  document.querySelector("#nota-avaliacao").textContent = "Escolha uma nota.";
  document.querySelector("#erro-avaliacao").textContent = "";
  desenharEstrelas(document.querySelector("#estrelas-avaliacao"), null);
  if (modalAvaliacao.open) modalAvaliacao.close();
}

for (const id of ["fechar-avaliacao", "cancelar-avaliacao"]) {
  document.querySelector(`#${id}`).addEventListener("click", () => { if (!avaliacaoEnviando) limparAvaliacao(); });
}
modalAvaliacao.addEventListener("cancel", evento => {
  evento.preventDefault();
  if (!avaliacaoEnviando) limparAvaliacao();
});

async function salvarAvaliacao(nota) {
  if (avaliacaoEnviando || !livroAvaliacao) return;
  if (nota !== null && (!permiteAvaliar(livroAvaliacao) || !Number.isFinite(nota) || nota < 0.5 || nota > 5 || nota * 2 % 1)) return;
  const versao = versaoAvaliacao;
  avaliacaoEnviando = true;
  atualizarControlesAvaliacao();
  document.querySelector("#erro-avaliacao").textContent = "";
  try {
    const atualizado = await requisitar(`/livros/${livroAvaliacao.id}/avaliacao`, {
      method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ avaliacao: nota }),
    });
    if (versao !== versaoAvaliacao) return;
    livros = livros.map(l => l.id === atualizado.id ? atualizado : l);
    renderizar();
    const aviso = document.querySelector("#notificacao");
    aviso.textContent = nota === null ? `Avaliação de “${atualizado.titulo}” removida.` : `Avaliação de “${atualizado.titulo}” salva: ${textoNota(nota)} / 5.`;
    aviso.hidden = false;
    limparAvaliacao();
  } catch (erro) {
    if (versao !== versaoAvaliacao) return;
    document.querySelector("#erro-avaliacao").textContent = erro instanceof TypeError
      ? "Não foi possível salvar a avaliação. O livro e o status já foram mantidos. Tente novamente."
      : erro.message;
  } finally {
    if (versao === versaoAvaliacao) {
      avaliacaoEnviando = false;
      atualizarControlesAvaliacao();
    }
  }
}

formAvaliacao.addEventListener("submit", async evento => {
  evento.preventDefault();
  if (notaSelecionada !== null) await salvarAvaliacao(notaSelecionada);
});
document.querySelector("#remover-avaliacao").addEventListener("click", () => salvarAvaliacao(null));
