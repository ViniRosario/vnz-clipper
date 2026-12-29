// VNZ Clipper: interface local. Fala com a API em /api (app/backend/main.py).
// Três abas: Início (o que está acontecendo e o que espera você), Cortes (tudo que foi cortado) e Configurar.
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const REDES = { tiktok: "TikTok", instagram: "Instagram", youtube: "YouTube" };
const STATUS = { sent: "publicado", scheduled: "agendado", sending: "enviando", error: "erro", draft: "rascunho" };
let ESTADO = {};
const VERSAO = 7;   // igual ao VERSAO do main.py; diferente = o servidor aberto é de antes da tela (precisa reabrir)

async function api(metodo, url, corpo) {
  const r = await fetch(url, {
    method: metodo,
    headers: corpo ? { "Content-Type": "application/json" } : {},
    body: corpo ? JSON.stringify(corpo) : undefined,
  });
  const dados = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof dados.detail === "string" ? dados.detail : `erro ${r.status}`);
  return dados;
}

let tAviso;
// aviso normal some sozinho; o de erro fica até você fechar, com o botão pra mandar pro Claude consertar
function aviso(msg, erro = false, extra = {}) {
  const el = $("#aviso");
  el.className = erro ? "erro" : "";
  el.innerHTML = `<span>${esc(msg)}</span>` + (erro
    ? `<button class="mini consertar">Consertar com o Claude</button><button class="mini fechar" title="fechar">✕</button>` : "");
  el.hidden = false;
  clearTimeout(tAviso);
  if (erro) {
    $(".fechar", el).onclick = () => (el.hidden = true);
    $(".consertar", el).onclick = () => { el.hidden = true; consertarComClaude({ erro: msg, ...extra }); };
  } else tAviso = setTimeout(() => (el.hidden = true), 3500);
}

// abre uma janela do Claude Code na pasta do projeto com o erro (e o log da tarefa) pra achar a causa e consertar
async function consertarComClaude({ titulo = "", erro, tarefa = null, detalhes = {} }) {
  try {
    await api("POST", "/api/consertar", { titulo, erro, tarefa, detalhes });
    aviso("Abri o Claude numa janela nova com o erro. Ele vai explicar a causa antes de mexer em algo.");
  } catch (e) { aviso(`Não consegui abrir o Claude: ${e.message}`); }
}

const dur = (s) => { s = Math.round(s || 0); const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60); return h ? `${h}h${String(m).padStart(2, "0")}` : `${m} min`; };
const mil = (n) => (n == null ? "?" : n >= 1e6 ? (n / 1e6).toFixed(1) + " mi" : n >= 1e3 ? Math.round(n / 1e3) + " mil" : n);
const diaBR = (d) => d.split("-").reverse().join("/");
const relogio = (s) => [s / 3600, (s % 3600) / 60, s % 60].map((x) => String(Math.floor(x)).padStart(2, "0")).join(":");
const linkSeguro = (u) => (/^https?:\/\//.test(u || "") ? esc(u) : "#");
const quandoBR = (iso) => (iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)} ${iso.slice(11, 16)}` : "");

// ------------------------------------------------------------------ abas e sub-vistas
const VISTAS = { cortes: "dia", configurar: "postagem" };
const carregarVista = {
  dia: carregarCortes, buffer: carregarPostagens, historico: carregarHistorico,
  presets: carregarPresets, postagem: carregarAuto,
};
const carregarAba = {
  inicio: carregarInicio,
  cortes: () => carregarVista[VISTAS.cortes](),
  configurar: () => carregarVista[VISTAS.configurar](),
};
function irPara(aba) {
  $$("#abas button").forEach((x) => x.classList.toggle("ativa", x.dataset.aba === aba));
  $$(".aba").forEach((s) => (s.hidden = s.id !== `aba-${aba}`));
  carregarAba[aba]?.();
}
$("#abas").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-aba]");
  if (b) irPara(b.dataset.aba);
});
const abaAtiva = () => $("#abas .ativa").dataset.aba;

for (const [aba, grupo] of [["cortes", "#vista-cortes"], ["configurar", "#vista-config"]]) {
  $(grupo).addEventListener("click", (e) => {
    const b = e.target.closest("button[data-vista]");
    if (!b) return;
    VISTAS[aba] = b.dataset.vista;
    $$(`${grupo} button`).forEach((x) => x.classList.toggle("ativa", x === b));
    $$(`#aba-${aba} [id^="vista-"]:not(.chave)`).forEach((s) => (s.hidden = s.id !== `vista-${b.dataset.vista}`));
    carregarVista[b.dataset.vista]();
  });
}

// ------------------------------------------------------------------ saúde (só aparece o que está faltando)
async function carregarEstado() {
  ESTADO = await api("GET", "/api/estado");
  const falta = [
    !ESTADO.skill && ["Skill", "a skill de cortes não está instalada"],
    !ESTADO.claude && ["Claude", "instale o Claude Code (veja o README do app)"],
    !ESTADO.buffer && ["Buffer", "falta BUFFER_ACCESS_TOKEN no .env"],
  ].filter(Boolean);
  aplicarSimples();
  $("#reabrir").hidden = ESTADO.versao === VERSAO;
  $("#saude").innerHTML = falta.map(([nome, dica]) => `<span class="chip ruim" title="${esc(dica)}">✗ ${nome}</span>`).join("");
  atualizarContador();
}
// modo simples: presets e modo automático ficam escondidos, a não ser que você peça (Configurar) ou o automático
// esteja ligado (aí nada pode rodar escondido)
const mostrarAuto = () => localStorage.getItem("vnz-mostrar-auto") === "1";
function aplicarSimples() {
  const simples = !mostrarAuto() && ESTADO.modo !== "automatico";
  document.body.classList.toggle("simples", simples);
  $("#mostrar-auto").checked = !simples;
  $("#mostrar-auto").disabled = ESTADO.modo === "automatico";
  $("#mostrar-auto").title = ESTADO.modo === "automatico" ? "o automático está ligado: desligue no Início pra esconder" : "";
  if (simples && VISTAS.configurar === "presets") $('#vista-config button[data-vista="postagem"]').click();
}
$("#mostrar-auto").addEventListener("change", (e) => {
  localStorage.setItem("vnz-mostrar-auto", e.target.checked ? "1" : "0");
  aplicarSimples();
});

function atualizarContador() {
  const n = (ESTADO.pendentes || 0) + $$("#escolhas [data-tarefa]").length;
  $("#conta-pendentes").textContent = n;
  $("#conta-pendentes").hidden = !n;
  $("#conta-pendentes").title = "esperando você";
}

// ------------------------------------------------------------------ INÍCIO
let PENDENTES = [];
// ------------------------------------------------------------------ INÍCIO › automático simples (lives e repost)
let AUTO_S = null;
function desenharAutoSimples(r) {
  AUTO_S = r;
  // preset ligado com o modo em manual não roda: aparece desligado (marcar liga o modo automático junto)
  const ligado = (t) => r[t].ativo && r.modo === "automatico";
  const ligados = ["lives", "repost"].filter(ligado);
  $("#auto-situacao").textContent = ligados.length
    ? `Rodando sozinho: ${ligados.map((t) => (t === "lives" ? "lives" : "repost")).join(" e ")}${r.agendado ? "" : " (falta o Agendador do Windows)"}`
    : "Desligado";
  $("#auto-avisos").innerHTML = (r.avisos || []).map((x) => `<p class="aviso-auto">${esc(x)}</p>`).join("");
  for (const tipo of ["lives", "repost"]) {
    const c = r[tipo], el = $(`.auto-cartao[data-tipo="${tipo}"]`);
    el.classList.toggle("ligado", ligado(tipo));
    $(".ligar", el).checked = ligado(tipo);
    $(".canais", el).innerHTML = c.canais.length
      ? c.canais.map((u, i) => `<li><a href="${esc(u)}" target="_blank" rel="noopener">${esc(u.replace(/^https?:\/\/(www\.)?/, ""))}</a>
          <button class="mini tirar" data-i="${i}" title="parar de vigiar">✕</button></li>`).join("")
      : `<li class="vazio">Nenhum canal ainda.</li>`;
    if (tipo === "repost") {
      $(".marca", el).value = c.marca || "";
      $(".nome-canal", el).value = c.nome_canal || "";
    }
  }
}

async function carregarAutoSimples() {
  try { desenharAutoSimples(await api("GET", "/api/auto-simples")); } catch (e) { $("#auto-situacao").textContent = e.message; }
}

async function mudarAutoSimples(tipo, mudanca, ok) {
  try {
    desenharAutoSimples(await api("PUT", `/api/auto-simples/${tipo}`, mudanca));
    if (ok) aviso(ok);
    carregarEstado().then(() => carregarInicio());
  } catch (e) { aviso(e.message, true); carregarAutoSimples(); }
}

$("#auto-simples").addEventListener("change", (e) => {
  if (!e.target.classList.contains("ligar")) return;
  const tipo = e.target.closest(".auto-cartao").dataset.tipo;
  mudarAutoSimples(tipo, { ativo: e.target.checked },
    e.target.checked ? "Ligado: a próxima volta (a cada 30 min) já busca, monta e agenda." : "Desligado.");
});
$("#auto-simples").addEventListener("submit", (e) => {
  e.preventDefault();
  const cartao = e.target.closest(".auto-cartao"), tipo = cartao.dataset.tipo;
  if (e.target.classList.contains("add-canal")) {
    const novo = $("input", e.target).value.trim();
    if (!novo) return;
    mudarAutoSimples(tipo, { canais: [...AUTO_S[tipo].canais, novo] }, "Canal adicionado.").then(() => ($("input", e.target).value = ""));
  } else if (e.target.classList.contains("meu-arroba")) {
    mudarAutoSimples(tipo, { marca: $(".marca", cartao).value, nome_canal: $(".nome-canal", cartao).value }, "Salvo.");
  }
});
$("#auto-simples").addEventListener("click", (e) => {
  const b = e.target.closest("button.tirar");
  if (!b) return;
  const tipo = b.closest(".auto-cartao").dataset.tipo;
  mudarAutoSimples(tipo, { canais: AUTO_S[tipo].canais.filter((_, i) => i !== +b.dataset.i) });
});

async function carregarInicio({ cartoes = true } = {}) {
  carregarAutoSimples();
  let a, ps;
  try { [a, ps] = await Promise.all([api("GET", "/api/automatico"), api("GET", "/api/presets")]); }
  catch (e) { $("#status-titulo").textContent = "Não consegui ler o estado"; $("#status-texto").textContent = e.message; return; }
  const auto = a.modo === "automatico";
  $$("#modo button").forEach((b) => {
    b.classList.toggle("ativa", b.dataset.modo === a.modo);
    b.setAttribute("aria-pressed", b.dataset.modo === a.modo);
  });
  $("#rodar-agora").disabled = a.rodando;
  $("#rodar-agora").textContent = a.rodando ? "Rodando…" : "Rodar agora";
  $("#rodar-agora").title = auto ? "Faz uma rodada agora em vez de esperar o horário" : "Faz uma rodada do automático só desta vez, sem postar";

  const ligados = ps.presets.filter((p) => p.ativo && !p.erro);
  $("#status-titulo").textContent = a.rodando ? "Rodando agora…"
    : auto ? (ligados.length ? "Automático ligado" : "Automático parado") : "Manual";
  $("#status-texto").textContent = auto
    ? (a.agendado_cada ? `A cada ${a.agendado_cada} min o PC busca vídeos, escolhe os momentos, monta e posta.`
      : a.agendado_as ? `Todo dia às ${a.agendado_as} o PC busca vídeos, escolhe os momentos, monta e posta.`
      : "Busca vídeos, escolhe os momentos, monta e posta sozinho.")
    : "Nada roda sozinho. Cole o link de uma live logo abaixo.";
  $("#status-presets").innerHTML = ligados.map((p) => `<span class="selo ${p.auto_publish ? "" : "pendente"}"
      title="${p.auto_publish ? "os cortes deste preset vão direto pras redes" : "os cortes deste preset esperam você aprovar"}">
      ${esc(p.nome)} · ${p.auto_publish ? "posta direto" : "espera aprovação"}</span>`).join("");

  $("#avisos").hidden = !a.avisos.length;
  $("#avisos").innerHTML = a.avisos.map((t) => `<li>${esc(t)}</li>`).join("");

  $("#alertas").hidden = !a.alertas.length;
  $("#lista-alertas").innerHTML = a.alertas.map((x) => `<div class="alerta ${x.nivel === "info" ? "info" : ""}">
      <b>${esc(x.titulo)}</b>${x.vezes > 1 ? ` <small>(${x.vezes} vezes)</small>` : ""} <small>${esc(x.quando.replace("T", " ").slice(0, 16))}</small>
      <br>${esc(x.texto)}</div>`).join("");

  const nomes = [...new Set(a.pendentes.map((c) => c.ficha.preset).filter(Boolean))];
  const filtro = $("#filtro-preset");
  const antes = filtro.value;
  filtro.innerHTML = `<option value="">todos</option>` + nomes.map((n) => `<option>${esc(n)}</option>`).join("");
  filtro.value = nomes.includes(antes) ? antes : "";
  $("#filtro-preset-rotulo").hidden = nomes.length < 2;
  PENDENTES = a.pendentes;
  if (cartoes) desenharPendentes();

  const item = (c, extra) => `<div class="fila-item"><span class="nota">${esc(c.nota)}</span><b>${esc(c.titulo)}</b>
      <span class="espaco"></span>${extra}
      <small>${esc(c.video)} · ${relogio(c.inicio)} · <a href="${linkSeguro(c.url)}" target="_blank" rel="noopener">abrir</a></small></div>`;
  $("#titulo-hoje").textContent = `Hoje (${a.hoje.length} de ${a.cortes_por_dia})`;
  $("#fila-hoje").innerHTML = a.hoje.map((c) => item(c, c.situacao === "agendado" ? `<div class="redes">${selosRedes(c.postado)}</div>`
    : `<span class="selo ${c.situacao === "esperando aprovação" ? "pendente" : ""}">${esc(c.situacao)}</span>`)).join("")
    || `<p class="vazio">Nada escolhido pra hoje ainda.</p>`;
  $("#fila-reserva").innerHTML = a.reserva.map((c) => item(c, "")).join("")
    || `<p class="vazio">Vazia. Momento bom que sobra numa rodada fica aqui.</p>`;
  carregarFila();
}

function desenharPendentes() {
  const f = $("#filtro-preset").value;
  const lista = PENDENTES.filter((c) => !f || c.ficha.preset === f);
  if (lista.length) desenharCartoes($("#lista-pendentes"), lista);
  else $("#lista-pendentes").innerHTML = $$("#escolhas [data-tarefa]").length ? ""
    : `<p class="vazio tudo-em-dia">Nada esperando você. ✓</p>`;
}
$("#filtro-preset").addEventListener("change", desenharPendentes);

$("#alertas-vistos").addEventListener("click", async () => {
  try { await api("POST", "/api/alertas/resolver"); } catch (e) { aviso(e.message, true); }
  carregarInicio({ cartoes: false });
});

$("#modo").addEventListener("click", async (e) => {
  const b = e.target.closest("button[data-modo]");
  if (!b || b.classList.contains("ativa")) return;
  if (b.dataset.modo === "automatico" && !confirm("Ligar o automático?\n\nO PC vai buscar, montar e postar sozinho. "
    + "Os cortes de preset com \"aprovar antes de postar\" esperam você aqui no Início; os outros vão direto.")) return;
  try { await api("PUT", "/api/automatico", { modo: b.dataset.modo }); aviso(`Modo ${b.textContent.toLowerCase()}.`); }
  catch (err) { aviso(err.message, true); }
  carregarInicio();
  carregarEstado();
});

$("#rodar-agora").addEventListener("click", async () => {
  if (!confirm("Rodar agora? Leva uns 20 minutos ou mais e usa bastante o PC. Só completa o que falta de hoje. "
    + (ESTADO.modo !== "automatico" ? "No modo manual, nada é postado." : "No fim, os cortes liberados são agendados."))) return;
  try { await api("POST", "/api/automatico/rodar"); aviso("Rodando. Acompanhe à direita."); atualizarTarefas(); carregarInicio({ cartoes: false }); }
  catch (e) { aviso(e.message, true); }
});

// fila por etapa (dentro de "Como está a fila") e falhas
const DESCARTE = {
  video: "O vídeo sai da fila de vez: o automático não tenta mais e a busca não traz ele de volta.",
  corte: "O trecho é descartado e a vaga do dia fica livre pra outro corte.",
  envio: "O automático para de tentar postar nessa rede. Ainda dá pra postar pelo botão do corte, em Cortes.",
};
async function carregarFila() {
  let r;
  try { r = await api("GET", "/api/fila"); } catch { return; }
  const ponto = (ev) => (ev ? `<span class="ponto ${ev.ok ? "ok" : "ruim"}" title="${esc(quandoBR(ev.quando) + (ev.ok ? " deu certo" : " falhou: " + ev.msg))}"></span>` : "");
  const extra = (n, txt) => (n ? `<small>${n} ${txt}</small>` : "");
  $("#tabela-fila").innerHTML = `<tr><th>Preset</th><th>Buscar</th><th>Escolher</th><th>Montar</th><th>Aprovar</th><th>Postar</th></tr>`
    + (r.fila.map((l) => `<tr><td><b>${esc(l.preset)}</b></td>
        <td><span class="n">${l.buscar.na_fila}</span> vídeo(s) na fila${ponto(l.ultimo.buscar)}${extra(l.buscar.esperando, "esperando nova tentativa")}${extra(l.buscar.fora, "fora da fila")}</td>
        <td><span class="n">${l.escolher.reserva}</span> na reserva${ponto(l.ultimo.escolher)}</td>
        <td><span class="n">${l.editar.montando}</span> pra montar hoje${ponto(l.ultimo.editar)}${extra(l.editar.desistiu, "desistiu")}</td>
        <td><span class="n">${l.aprovar.esperando}</span> esperando você</td>
        <td><span class="n">${l.postar.esperando}</span> esperando horário<small>${l.postar.agendados} agendado(s)</small>${extra(l.postar.com_erro, "com erro no envio")}</td></tr>`).join("")
      || `<tr><td colspan="6" class="vazio">Nenhum preset ligado.</td></tr>`);

  $("#bloco-falhas").hidden = !r.falhas.length;
  const ETAPA = { video: "vídeo", corte: "montagem", envio: "envio" };
  const MOSTRA = 3;
  $("#lista-falhas").classList.toggle("tudo", r.falhas.length <= MOSTRA || $("#lista-falhas").classList.contains("tudo"));
  $("#lista-falhas").innerHTML = r.falhas.map((f, i) => `<div class="falha ${i >= MOSTRA ? "extra" : ""}">
      <span class="selo">${ETAPA[f.tipo]}${f.rede ? " · " + esc(REDES[f.rede] || f.rede) : ""}</span>
      ${f.preset ? `<span class="selo">${esc(f.preset)}</span>` : ""}
      <b>${esc(f.titulo)}</b>${f.url ? ` <a href="${linkSeguro(f.url)}" target="_blank" rel="noopener"><small>abrir</small></a>` : ""}
      <span class="espaco"></span>
      <small class="vazio">${f.tentativas} tentativa(s) · ${f.desistiu ? "desistiu" : f.proxima ? "tenta de novo " + esc(quandoBR(f.proxima)) : ""}</small>
      <button class="mini tentar" data-i="${i}">Tentar de novo</button>
      <button class="mini consertar-falha" data-i="${i}">Consertar com o Claude</button>
      <button class="mini perigo descartar-falha" data-i="${i}" title="${esc(DESCARTE[f.tipo])}">Descartar</button>
      ${f.erro ? `<span class="erro">${esc(f.erro)}</span>` : ""}</div>`).join("")
    + (r.falhas.length > MOSTRA ? `<button class="mini ver-todas">Ver todos os ${r.falhas.length}</button>` : "");
  $("#lista-falhas").onclick = async (e) => {
    if (e.target.closest(".ver-todas")) return $("#lista-falhas").classList.add("tudo");
    const cf = e.target.closest("button.consertar-falha");
    if (cf) {
      const f = r.falhas[+cf.dataset.i];
      return consertarComClaude({ titulo: `${ETAPA[f.tipo]}: ${f.titulo}`, erro: f.erro || "sem mensagem", detalhes: f });
    }
    const d = e.target.closest("button.descartar-falha");
    if (d) {      // some da tela na hora; se o servidor recusar, volta com o motivo
      const f = r.falhas[+d.dataset.i];
      d.closest(".falha").remove();
      if (!$("#lista-falhas .falha")) $("#bloco-falhas").hidden = true;
      try { await api("POST", "/api/falhas/descartar", { tipo: f.tipo, id: f.id, rede: f.rede || null }); }
      catch (err) { aviso(`Não deu pra descartar: ${err.message}`, true); carregarFila(); }
      return;
    }
    const b = e.target.closest("button.tentar");
    if (!b) return;
    const f = r.falhas[+b.dataset.i];
    try { await api("POST", "/api/falhas/tentar", { tipo: f.tipo, id: f.id, rede: f.rede || null }); aviso("Volta pra fila na próxima rodada."); }
    catch (err) { aviso(err.message, true); }
    carregarFila();
  };
}

// ------------------------------------------------------------------ novo corte
$("#abrir-novo").addEventListener("click", () => {   // a caixa do link fica no Início
  irPara("inicio");
  $("#painel-novo").scrollIntoView({ behavior: "smooth", block: "start" });
  $("#link").focus();
});

// duas opções: cortar live (acha os momentos) ou repostar meme (vai inteiro)
let TIPO_NOVO = "live";
$("#tipo-novo").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-tipo]");
  if (!b) return;
  TIPO_NOVO = b.dataset.tipo;
  const meme = TIPO_NOVO === "meme";
  $$("#tipo-novo button").forEach((x) => x.classList.toggle("ativa", x === b));
  $$("#painel-novo .so-live").forEach((x) => (x.hidden = meme));
  $$("#painel-novo .so-meme").forEach((x) => (x.hidden = !meme));
  $("#link").placeholder = meme ? "Cole o link do meme (YouTube, TikTok, Instagram, X…)" : "Cole o link da live ou do vídeo longo (YouTube, Twitch…)";
  $("#botao-novo").textContent = meme ? "Baixar meme" : "Preparar cortes";
  $("#link").focus();
});

$("#form-link").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (await pedirCorte($("#link").value, TIPO_NOVO)) $("#link").value = "";
});

async function pedirCorte(link, tipo = "live") {
  try {
    await api("POST", "/api/novo", { link, tipo });
    aviso(tipo === "meme" ? "Baixando o meme. Ele aparece em Esperando você quando ficar pronto."
      : "Preparando (baixa e transcreve). Os momentos aparecem em Esperando você quando ficarem prontos.");
    atualizarTarefas();
    return true;
  } catch (err) { aviso(err.message, true); return false; }
}

$("#form-busca").addEventListener("submit", async (e) => {
  e.preventDefault();
  const caixa = $("#resultados");
  caixa.innerHTML = `<p class="vazio">Buscando…</p>`;
  try {
    const lista = await api("GET", "/api/buscar?termo=" + encodeURIComponent($("#termo").value));
    caixa.innerHTML = lista.length ? lista.map((v) => `
      <div class="resultado">
        <img src="${esc(v.thumb)}" alt="" loading="lazy">
        <div>
          <b>${esc(v.titulo)}</b>
          <small>${esc(v.canal)} · ${dur(v.duracao)} · ${mil(v.views)} views</small>
          <a href="${linkSeguro(v.url)}" target="_blank" rel="noopener"><small>abrir</small></a>
          <button class="mini primario" data-link="${esc(v.url)}">Cortar esta</button>
        </div>
      </div>`).join("") : `<p class="vazio">Nada encontrado. Tente outra palavra.</p>`;
  } catch (err) { caixa.innerHTML = ""; aviso(err.message, true); }
});
$("#resultados").addEventListener("click", async (e) => {
  const b = e.target.closest("button[data-link]");
  if (!b) return;
  b.disabled = true;
  b.textContent = (await pedirCorte(b.dataset.link)) ? "Na fila" : "Cortar esta";
  b.disabled = b.textContent === "Na fila";
});

// escolha dos momentos de uma live preparada (fica em Início › Esperando você). Desenha uma vez só pra não apagar
// o que você editou.
const escolhasDesenhadas = new Set();
function desenharEscolha(t) {
  if (escolhasDesenhadas.has(t.id)) return;
  escolhasDesenhadas.add(t.id);
  const ms = t.resultado.momentos || [];
  const q = t.resultado.quantos || 3;
  const meme = !!t.resultado.meme;
  const div = document.createElement("div");
  div.className = "bloco escolha";
  div.dataset.tarefa = t.id;
  div.innerHTML = `
    <div class="linha"><h2>${meme ? "Meme pronto pra montar" : "Escolha os momentos"}: ${esc(t.titulo)}</h2><span class="espaco"></span>
      <a href="${linkSeguro(t.resultado.url)}" target="_blank" rel="noopener">${meme ? "abrir o original" : "abrir a live"}</a></div>
    <p class="dica">${meme ? "Vai inteiro, sem cortar. Dá pra mudar o título antes de montar."
      : `O Claude achou ${ms.length} momento(s) bom(ns) e todos vêm marcados. Desmarque o que não quiser e mude o título se precisar.`}</p>
    ${ms.map((m, i) => `
      <div class="momento ${i < q ? "" : "fora"}">
        <input type="checkbox" data-i="${i}" ${i < q ? "checked" : ""}>
        <div>
          <div class="meta"><span class="nota">${esc(m.nota)}</span><span>${esc(m.tipo || "")}</span>
            <span>${esc(m.inicio)} – ${esc(m.fim)}</span>${m.gancho?.inicio ? `<span>gancho ${esc(m.gancho.inicio)}</span>` : ""}</div>
          <input class="titulo-m" data-i="${i}" value="${esc(m.titulo)}">
          <p>${esc(m.porque || "")}</p>
          <p><b>Post:</b> ${esc(m.post || "")}</p>
        </div>
      </div>`).join("")}
    <div class="linha">
      <label class="pequeno">Visual <select class="estilo">${meme
        ? `<option value="desfocado">Vídeo inteiro com fundo desfocado</option><option value="tela_cheia">Tela cheia (corta as bordas)</option><option value="tweet">Tweet (do canal)</option>`
        : `<option value="tweet">Tweet (do canal)</option><option value="classico">Clássico (câmera em cima)</option>`}</select></label>
      <span class="espaco"></span>
      <button class="primario fazer">${meme ? "Montar o meme" : "Montar os marcados"}</button>
    </div>`;
  div.addEventListener("change", (e) => {
    if (e.target.type === "checkbox") e.target.closest(".momento").classList.toggle("fora", !e.target.checked);
  });
  $(".fazer", div).addEventListener("click", async (e) => {
    const escolhidos = $$("input[type=checkbox]:checked", div).map((c) => {
      const m = { ...ms[+c.dataset.i] };
      m.titulo = $(`input.titulo-m[data-i="${c.dataset.i}"]`, div).value.trim() || m.titulo;
      return m;
    });
    if (!escolhidos.length) return aviso("Marque pelo menos um momento.", true);
    e.target.disabled = true;
    try {
      await api("POST", `/api/tarefas/${t.id}/fazer`, { momentos: escolhidos, estilo: $(".estilo", div).value });
      aviso(`Montando ${escolhidos.length} corte(s). Eles aparecem em Cortes quando ficarem prontos.`);
      div.remove();
      atualizarContador();
      desenharPendentes();
      atualizarTarefas();
    } catch (err) { e.target.disabled = false; aviso(err.message, true); }
  });
  $("#escolhas").prepend(div);
  $(".tudo-em-dia")?.remove();
  atualizarContador();
}

// ------------------------------------------------------------------ tarefas (painel à direita, só quando tem algo)
const statusAnterior = {};
let ULTIMAS = [];
const ATIVAS = ["na fila", "rodando", "aguardando", "erro"];
const fechadas = new Set(JSON.parse(sessionStorage.getItem("vnz-fechadas") || "[]"));   // tarefas que você tirou da lateral
const chaveTarefa = (t) => `${t.id}-${t.criada}`;
async function atualizarTarefas() {
  let lista;
  try { lista = await api("GET", "/api/tarefas"); } catch { return; }
  ULTIMAS = lista;
  const abertas = lista.filter((t) => !fechadas.has(chaveTarefa(t)));
  const visiveis = abertas.some((t) => ATIVAS.includes(t.status)) ? abertas : [];
  $("#painel-tarefas").hidden = !visiveis.length;
  $("#tarefas").innerHTML = visiveis.map((t) => {
    const indef = t.status === "rodando" && t.progresso == null;
    return `<div class="tarefa">
      <div class="tt">${esc(t.titulo)}</div>
      <div class="et">${esc(t.status === "aguardando" ? "escolha os momentos em Início" : t.etapa || t.tipo)}</div>
      ${t.status === "rodando" ? `<div class="barra ${indef ? "indef" : ""}"><i style="width:${t.progresso || 0}%"></i></div>` : ""}
      ${t.erro ? `<div class="err">${esc(t.erro)}</div><button class="mini consertar-t" data-tarefa="${t.id}">Consertar com o Claude</button>` : ""}
      ${t.resultado?.faltaram && !t.resultado.refeita && t.status === "erro"
        ? `<button class="mini primario refazer" data-refazer="${t.id}">Refazer os que faltaram</button>` : ""}
      <div class="rodape-t"><span class="st ${esc(t.status.replace(" ", "-"))}">${esc(t.status)}</span>
        <span><button class="mini" data-log="${t.id}">detalhes</button>${["ok", "erro"].includes(t.status)
          ? ` <button class="mini" data-fechar="${esc(chaveTarefa(t))}" title="tirar daqui">✕</button>` : ""}</span></div>
    </div>`;
  }).join("");

  // painel de escolha de uma live que já foi mandada pra montagem (por outra janela, por exemplo) sai da tela
  for (const div of $$("#escolhas [data-tarefa]")) {
    const t = lista.find((x) => String(x.id) === div.dataset.tarefa);
    if (!t || t.status !== "aguardando") { div.remove(); atualizarContador(); }
  }
  for (const t of lista) {
    if (t.tipo === "novo" && t.status === "aguardando") desenharEscolha(t);
    const antes = statusAnterior[t.id];
    if (antes && antes !== t.status) {
      if (t.status === "aguardando" && t.tipo === "novo") aviso("Momentos prontos! Escolha em Início.");
      if (t.status === "ok" && t.tipo === "fazer") { aviso("Cortes prontos! Veja em Cortes."); recarregarCortes(); }
      if (t.status === "ok" && t.tipo === "postar") { aviso("Enviado pro Buffer."); recarregarCortes(); }
      if (t.status === "erro" && t.resultado?.faltaram) {
        aviso(`Alguns cortes ficaram prontos, mas ${t.resultado.faltaram.split(",").length} faltou(aram): use "Refazer os que faltaram" à direita.`, true);
        recarregarCortes();
      } else if (t.status === "erro") aviso(`Falhou: ${t.titulo}`, true, { titulo: t.titulo, erro: t.erro || "falhou", tarefa: t.id });
      if (t.tipo === "auto") {
        if (t.status === "ok") aviso("Rodada pronta!");
        carregarEstado();
        if (abaAtiva() === "inicio") carregarInicio();
      }
    }
    statusAnterior[t.id] = t.status;
  }
}
const recarregarCortes = () => { if (abaAtiva() === "cortes" && VISTAS.cortes === "dia") carregarCortes(); };
$("#tarefas").addEventListener("click", async (e) => {
  const c = e.target.closest("button.consertar-t");
  if (c) {
    const t = ULTIMAS.find((x) => String(x.id) === c.dataset.tarefa);
    return consertarComClaude({ titulo: t?.titulo || "", erro: t?.erro || "erro sem mensagem", tarefa: +c.dataset.tarefa });
  }
  const x = e.target.closest("button[data-fechar]");
  if (x) {
    fechadas.add(x.dataset.fechar);
    sessionStorage.setItem("vnz-fechadas", JSON.stringify([...fechadas]));
    return atualizarTarefas();
  }
  const r = e.target.closest("button[data-refazer]");
  if (r) {
    r.disabled = true;
    try { await api("POST", `/api/tarefas/${r.dataset.refazer}/refazer`); aviso("Na fila: montando só os que faltaram."); atualizarTarefas(); }
    catch (err) { r.disabled = false; aviso(err.message, true); }
    return;
  }
  const b = e.target.closest("button[data-log]");
  if (!b) return;
  const t = await api("GET", `/api/tarefas/${b.dataset.log}`);
  $("#log").textContent = (t.log || []).join("\n") || "(sem log ainda)";
  $("#dlg-log").showModal();
});

// ------------------------------------------------------------------ CORTES › por dia
let CORTES = [];
async function carregarCortes() {
  const sel = $("#dia");
  const dias = await api("GET", "/api/dias");
  const atual = sel.value;
  const opcoes = [...new Set([ESTADO.hoje, ...dias])];
  sel.innerHTML = opcoes.map((d) => `<option value="${d}">${diaBR(d)}${d === ESTADO.hoje ? " (hoje)" : ""}</option>`).join("");
  sel.value = opcoes.includes(atual) ? atual : (dias.includes(ESTADO.hoje) ? ESTADO.hoje : dias[0] || ESTADO.hoje);
  await desenharCortes();
}
$("#dia").addEventListener("change", desenharCortes);
$("#filtro-situacao").addEventListener("change", filtrarCortes);

const situacao = (c) => (Object.keys(c.postado).length ? "agendado" : c.pendente ? "esperando" : "pronto");

async function desenharCortes() {
  CORTES = await api("GET", "/api/cortes?dia=" + $("#dia").value);
  filtrarCortes();
}
function filtrarCortes() {
  const f = $("#filtro-situacao").value;
  const lista = CORTES.filter((c) => !f || situacao(c) === f);
  const caixa = $("#lista-cortes");
  if (lista.length) return desenharCartoes(caixa, lista);
  caixa.innerHTML = `<p class="vazio">${CORTES.length ? "Nenhum corte assim nesse dia." : "Nenhum corte nesse dia. Pra cortar uma live, cole o link no Início."}</p>`;
}

function selosRedes(postado) {
  return Object.keys(REDES).map((r) => postado[r]
    ? `<span class="selo scheduled" title="${esc(postado[r].quando)}">${REDES[r]} ✓ ${esc(postado[r].quando.slice(11, 16))}</span>`
    : `<span class="selo">${REDES[r]}</span>`).join("");
}

// de onde veio um corte do modo automático e por que foi escolhido
const origemCorte = (f) => (f.id ? `
        <div class="redes"><span class="nota">${esc(f.nota)}</span>
          ${f.preset ? `<span class="selo">${esc(f.preset)}</span>` : ""}
          <span class="selo">${f.origem === "novo" ? "vídeo novo" : "acervo"}</span>
          <a class="selo" href="${linkSeguro(f.fonte)}" target="_blank" rel="noopener">${esc(f.inicio)} no original ↗</a></div>
        <p class="porque">${esc(f.porque)}</p>` : "");

const SELO = { esperando: `<span class="selo pendente">esperando aprovação</span>`, pronto: `<span class="selo">pronto, sem agendar</span>`, agendado: "" };

function desenharCartoes(caixa, lista) {
  const hora = (ESTADO.horarios || "12:00").split(",")[0];
  caixa.innerHTML = lista.map((c, i) => {
    const s = situacao(c);
    const feito = s === "agendado";
    const padrao = `${c.dia < ESTADO.hoje ? ESTADO.hoje : c.dia}T${hora}`;
    return `<div class="corte ${s === "esperando" ? "pendente" : ""}" data-i="${i}">
      <video src="/midia/${encodeURIComponent(c.dia)}/${encodeURIComponent(c.arquivo)}" controls preload="metadata"></video>
      <div class="campos">
        <div class="nome">${esc(c.arquivo.replace(/\.mp4$/, ""))} <small class="vazio">· ${c.mb} MB</small></div>
        <div class="redes">${SELO[s]}${feito ? selosRedes(c.postado) : ""}</div>
        ${origemCorte(c.ficha)}
        <label>Título do YouTube Shorts<input class="f-titulo" value="${esc(c.titulo)}" maxlength="100" ${feito ? "disabled" : ""}></label>
        <label>Legenda (TikTok e Reels)<textarea class="f-legenda" rows="2" ${feito ? "disabled" : ""}>${esc(c.legenda)}</textarea></label>
        <label>Hashtags<input class="f-hashtags" value="${esc(c.hashtags)}" ${feito ? "disabled" : ""}></label>
        <label>Pergunta pra fixar nos comentários<input class="f-pergunta" value="${esc(c.pergunta)}" ${feito ? "disabled" : ""}></label>
        <small class="salvo vazio"></small>
        ${feito ? "" : `<div class="acoes">
          ${s === "esperando" ? `<button class="primario mini aprovar">Aprovar</button>` : `<button class="primario mini agora">Postar agora</button>`}
          <details class="agendar-em"><summary class="mini-botao">Agendar…</summary>
            <input type="datetime-local" class="quando" value="${padrao}"><button class="mini agendar">Agendar</button></details>
          <span class="espaco"></span>
          <button class="mini perigo descartar">Descartar</button>
        </div>`}
      </div>
    </div>`;
  }).join("");

  $$(".corte", caixa).forEach((el) => {
    const c = lista[+el.dataset.i];
    const textos = () => ({ titulo: $(".f-titulo", el).value, legenda: $(".f-legenda", el).value,
      hashtags: $(".f-hashtags", el).value, pergunta: $(".f-pergunta", el).value });
    const salvar = () => api("PUT", `/api/cortes/${c.dia}/${encodeURIComponent(c.arquivo)}`, textos());
    // os textos se salvam sozinhos quando você sai do campo
    el.addEventListener("change", async (e) => {
      if (!e.target.matches(".f-titulo, .f-legenda, .f-hashtags, .f-pergunta")) return;
      try { await salvar(); $(".salvo", el).textContent = "textos salvos ✓"; } catch (err) { aviso(err.message, true); }
    });
    // sem redesenhar os outros cartões: pode ter texto editado neles
    const depois = (sumiu) => {
      if (sumiu || caixa.id === "lista-pendentes") el.remove();
      carregarEstado();
      if (caixa.id === "lista-pendentes") { PENDENTES = PENDENTES.filter((x) => x !== c); if (!caixa.children.length) desenharPendentes(); }
      else desenharCortes();
    };
    if ($(".aprovar", el)) $(".aprovar", el).onclick = async () => {
      try {
        await salvar();
        const r = await api("POST", `/api/cortes/${c.dia}/${encodeURIComponent(c.arquivo)}/aprovar`);
        aviso(r.quando ? `Aprovado: sai ${r.quando.replace(" ", " às ")}.`
          : ESTADO.modo === "automatico" ? "Aprovado. Entra no próximo horário livre."
          : "Aprovado. Agende em Cortes quando quiser.");
        depois(false);
        if (r.quando) atualizarTarefas();
      } catch (e) { aviso(e.message, true); }
    };
    const postar = async (quando) => {
      try {
        await salvar();
        await api("POST", "/api/postar", { dia: c.dia, arquivo: c.arquivo, quando });
        aviso(quando ? "Agendando no Buffer…" : "Enviando pro Buffer (sai em ~2 min)…");
        $$("button, input, textarea", el).forEach((x) => (x.disabled = true));
        atualizarTarefas();
        carregarEstado();
      } catch (e) { aviso(e.message, true); }
    };
    if ($(".agora", el)) $(".agora", el).onclick = () => confirm(`Postar AGORA nas redes?\n\n${c.arquivo}`) && postar(null);
    if ($(".agendar", el)) $(".agendar", el).onclick = () => {
      const q = $(".quando", el).value;
      if (!q) return aviso("Escolha data e hora.", true);
      confirm(`Agendar pra ${q.replace("T", " às ")}?`) && postar(q);
    };
    if ($(".descartar", el)) $(".descartar", el).onclick = async () => {
      if (!confirm("Descartar este corte? Ele vai pra pasta 'descartados' (não é apagado).")) return;
      try {
        await api("POST", `/api/cortes/${c.dia}/${encodeURIComponent(c.arquivo)}/descartar`);
        aviso(c.ficha.id ? "Descartado. A próxima rodada traz outro no lugar." : "Descartado.");
        depois(true);
      } catch (e) { aviso(e.message, true); }
    };
  });
}

$("#agendar-dia").addEventListener("click", async () => {
  const dia = $("#dia").value;
  if (!confirm(`Agendar os cortes de ${diaBR(dia)} que ainda não foram postados nos próximos horários livres (${ESTADO.horarios})?`)) return;
  try { await api("POST", "/api/agendar-dia", { dia }); aviso("Agendando no Buffer…"); atualizarTarefas(); }
  catch (e) { aviso(e.message, true); }
});

// ------------------------------------------------------------------ CORTES › publicados (Buffer)
async function carregarPostagens() {
  const caixa = $("#lista-postagens");
  caixa.innerHTML = `<p class="vazio">Consultando o Buffer…</p>`;
  try {
    const lista = (await api("GET", "/api/postagens")).reverse();
    caixa.innerHTML = lista.length ? lista.map((p) => `
      <div class="post"><b>${esc(p.video.replace(/\.mp4$/, ""))}</b>
        <div class="redes">${Object.entries(p.redes).map(([r, s]) => {
          const rot = `${REDES[r] || r}: ${STATUS[s.status] || s.status} · ${esc((s.quando || "").replace("T", " ").slice(0, 16))}`;
          return s.link ? `<a class="selo ${esc(s.status)}" href="${linkSeguro(s.link)}" target="_blank" rel="noopener">${rot} ↗</a>`
                        : `<span class="selo ${esc(s.status)}" title="${esc(s.erro || "")}">${rot}</span>`;
        }).join("")}</div></div>`).join("") : `<p class="vazio">Nada postado ainda.</p>`;
  } catch (e) { caixa.innerHTML = ""; aviso(e.message, true); }
}
$("#atualizar-postagens").addEventListener("click", carregarPostagens);

// ------------------------------------------------------------------ CORTES › desempenho
async function carregarRitmo() {
  let r;
  try { r = await api("GET", "/api/metricas"); } catch { return; }
  const quando = r.coletado ? new Date(r.coletado).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }) : "";
  $("#ritmo").innerHTML = `
    <div class="linha"><b>Posts por dia</b>
      <span class="dica">${r.ligado ? "ajusta sozinho pelas views, no máximo 1 por semana" : "fixo (ritmo automático desligado no config.yaml)"}</span>
      <span class="espaco"></span>
      <span class="dica">${!r.tem_buffer ? "falta a chave do Buffer no .env" : quando ? `números de ${esc(quando)}` : "números ainda não puxados"}</span>
      <button id="puxar-metricas" ${r.tem_buffer ? "" : "disabled"}>Atualizar números</button></div>
    ${r.erro ? `<p class="aviso-auto">Não consegui puxar: ${esc(r.erro)}</p>` : ""}
    <div class="ritmo-redes">${r.redes.map((x) => `
      <div class="ritmo-rede"><span class="num">${x.por_dia}</span><span>${esc(REDES[x.rede] || x.rede)}<small>até ${x.teto}/dia</small></span>
        <p class="dica">${esc(x.motivo || "Ainda sem números pra comparar.")}</p></div>`).join("")}</div>`;
  $("#puxar-metricas").onclick = async () => {
    try { await api("POST", "/api/metricas/atualizar"); aviso("Puxando os números das redes…"); setTimeout(carregarHistorico, 15000); }
    catch (e) { aviso(e.message, true); }
  };
}

async function carregarHistorico() {
  carregarRitmo();
  const linhas = await api("GET", "/api/historico");
  const tabela = $("#tabela-historico");
  if (!linhas.length) { tabela.innerHTML = `<tr><td class="vazio">Nenhum vídeo ainda.</td></tr>`; return; }
  const campo = (l, k, cls = "") => `<input class="${cls}" data-data="${esc(l.data)}" data-arquivo="${esc(l.arquivo)}" data-campo="${k}" value="${esc(l[k])}">`;
  tabela.innerHTML = `<tr><th>Data</th><th>Título</th><th>Tipo / gancho</th><th>Duração</th><th>Postado</th>
      <th>Views TikTok</th><th>Views Shorts</th><th>Views Reels</th><th>Retenção %</th>
      <th title="Instagram: taxa de pulo (%)">IG pulo %</th><th title="Instagram: compartilhamentos">IG compart.</th>
      <th title="TikTok: % que assistiu até o fim">TT % completo</th><th title="TikTok: % das views vindas do Para Você">TT Para Você %</th>
      <th title="YouTube Shorts: visualizado x deslizado (%)">YT vistos %</th><th title="YouTube Shorts: views engajadas">YT engajadas</th>
      <th>Obs</th></tr>` +
    linhas.map((l) => `<tr>
      <td>${esc(diaBR(l.data))}</td>
      <td>${esc(l.titulo)}</td><td>${esc([l.tipo, l.gancho].filter(Boolean).join(" / ") || "—")}</td><td>${esc(l.duracao_s)} s</td>
      <td>${Object.keys(l.postado || {}).map((r) => REDES[r]).join(", ") || "—"}</td>
      <td>${campo(l, "views_tiktok")}</td><td>${campo(l, "views_shorts")}</td><td>${campo(l, "views_reels")}</td>
      <td>${campo(l, "retencao_%")}</td><td>${campo(l, "ig_taxa_pulo")}</td><td>${campo(l, "ig_compartilhamentos")}</td>
      <td>${campo(l, "tt_pct_completo")}</td><td>${campo(l, "tt_origem_paravoce")}</td>
      <td>${campo(l, "yt_visualizado_vs_deslizado")}</td><td>${campo(l, "yt_views_engajadas")}</td>
      <td>${campo(l, "obs", "obs")}</td></tr>`).join("");
}
$("#tabela-historico").addEventListener("change", async (e) => {
  const i = e.target;
  if (!i.dataset.campo) return;
  try { await api("PUT", "/api/historico", { data: i.dataset.data, arquivo: i.dataset.arquivo, campo: i.dataset.campo, valor: i.value }); aviso("Salvo."); }
  catch (err) { aviso(err.message, true); }
});

// ------------------------------------------------------------------ CONFIGURAR › presets
async function carregarPresets() {
  let r;
  try { r = await api("GET", "/api/presets"); } catch (e) { aviso(e.message, true); return; }
  const fontes = (f) => [f.canais && `${f.canais} canal(is)`, f.links && `${f.links} link(s)`, f.pastas && `${f.pastas} pasta(s)`].filter(Boolean).join(", ") || "sem fontes ainda";
  $("#lista-presets").innerHTML = r.presets.map((p) => p.erro ? `
    <div class="preset quebrado" data-arquivo="${esc(p.arquivo)}">
      <div class="topo"><b>${esc(p.nome)}</b><span class="selo error">com erro</span></div>
      <p class="aviso-auto">${esc(p.erro)}</p>
      <div class="acoes"><span class="espaco"></span><button class="mini editar">Arrumar</button></div></div>` : `
    <div class="preset ${p.ativo ? "" : "desligado"}" data-arquivo="${esc(p.arquivo)}">
      <div class="topo"><b>${esc(p.nome)}</b><span class="selo">${p.tratamento === "curto" ? "vídeos curtos" : "lives e podcasts"}</span></div>
      <small>${esc(fontes(p.fontes))} · ${p.cortes_por_dia} corte(s) por dia</small>
      <label class="interruptor ${p.ativo ? "ligado" : ""}"><input type="checkbox" class="p-ativo" ${p.ativo ? "checked" : ""}><span>${p.ativo ? "Ligado" : "Desligado"}</span></label>
      <label class="interruptor ${p.auto_publish ? "" : "amarelo"}" title="ligado: os cortes deste preset esperam você em Início">
        <input type="checkbox" class="p-revisao" ${p.auto_publish ? "" : "checked"}><span>Aprovar antes de postar</span></label>
      <div class="acoes"><span class="espaco"></span><button class="mini editar">Editar</button></div>
    </div>`).join("") || `<p class="vazio">Nenhum preset ainda. Crie um acima.</p>`;
}
$("#lista-presets").addEventListener("change", async (e) => {
  const card = e.target.closest(".preset");
  const corpo = e.target.classList.contains("p-ativo") ? { ativo: e.target.checked }
    : e.target.classList.contains("p-revisao") ? { auto_publish: !e.target.checked } : null;
  if (!card || !corpo) return;
  if (corpo.auto_publish && !confirm("Desligar a aprovação deste preset?\n\nOs próximos cortes dele vão pras redes sem você assistir.")) {
    e.target.checked = true;
    return;
  }
  try { await api("PATCH", `/api/presets/${encodeURIComponent(card.dataset.arquivo)}`, corpo); aviso("Salvo."); }
  catch (err) { aviso(err.message, true); }
  carregarPresets();
  carregarEstado();
});

// editor: formulário com o que mais se muda; "Editar o arquivo" abre o YAML inteiro
const LISTAS = ["canais", "links", "pastas"];
const CAIXAS = ["ativo", "legenda", "titulo_na_tela", "cortar_silencio", "versao_ig"];
const TEXTOS = ["nome", "tratamento", "tema", "nome_canal", "marca", "tom", "regras", "hashtags_base", "credito", "rodape", "layout"];
const NUMEROS = ["cortes_por_dia", "nota_minima"];
let editando = "", avancado = false, campoOriginal = {};

function plano(p) {   // preset por seção -> chaves soltas, como o formulário usa
  return { nome: p.nome, ativo: p.ativo, tratamento: p.tratamento, ...p.fontes, ...p.escolha, ...p.texto, ...p.estilo,
    aprovar: !p.publicacao.auto_publish };
}
function modoEditor(av) {
  avancado = av;
  $("#preset-form").hidden = av;
  $("#preset-avancado").hidden = !av;
  $("#preset-modo").textContent = av ? "Voltar pro formulário" : "Editar o arquivo (avançado)";
}
$("#preset-modo").addEventListener("click", async () => {
  if (!avancado) return modoEditor(true);
  // voltando do texto: relê do disco, o que foi digitado no texto e não salvo se perde
  if (!confirm("Voltar pro formulário? O que você mudou no texto e não salvou se perde.")) return;
  abrirPreset(editando);
});

async function abrirPreset(arquivo) {
  editando = arquivo;
  try {
    const p = await api("GET", `/api/presets/${encodeURIComponent(arquivo)}`);
    $("#dlg-preset-titulo").textContent = p.campos?.nome || arquivo.replace(/\.yaml$/, "");
    $("#preset-texto").value = p.texto;
    $("#preset-erro").textContent = p.campos ? "" : "Este preset tem um erro: arrume no texto abaixo.";
    $("#preset-modo").hidden = !p.campos;
    if (p.campos) {
      campoOriginal = plano(p.campos);
      const f = $("#preset-form");
      for (const k of TEXTOS.concat(NUMEROS)) f.querySelector(`[name="${k}"]`).value = campoOriginal[k] ?? "";
      for (const k of CAIXAS.concat(["aprovar"])) f.querySelector(`[name="${k}"]`).checked = !!campoOriginal[k];
      for (const k of LISTAS) f.querySelector(`[name="${k}"]`).value = (campoOriginal[k] || []).join("\n");
    }
    modoEditor(!p.campos);
    $("#dlg-preset").showModal();
  } catch (err) { aviso(err.message, true); }
}
function mudancasDoFormulario() {
  const f = $("#preset-form"), novas = {};
  const igual = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  for (const k of TEXTOS) { const v = f.querySelector(`[name="${k}"]`).value; if (v !== (campoOriginal[k] ?? "")) novas[k] = v; }
  for (const k of NUMEROS) { const v = +f.querySelector(`[name="${k}"]`).value; if (v !== campoOriginal[k]) novas[k] = v; }
  for (const k of CAIXAS) { const v = f.querySelector(`[name="${k}"]`).checked; if (v !== campoOriginal[k]) novas[k] = v; }
  for (const k of LISTAS) {
    const v = f.querySelector(`[name="${k}"]`).value.split("\n").map((x) => x.trim()).filter(Boolean);
    if (!igual(v, campoOriginal[k] || [])) novas[k] = v;
  }
  const aprovar = f.querySelector(`[name="aprovar"]`).checked;
  if (aprovar !== campoOriginal.aprovar) novas.auto_publish = !aprovar;
  return novas;
}

$("#lista-presets").addEventListener("click", (e) => {
  const b = e.target.closest("button.editar");
  if (b) abrirPreset(b.closest(".preset").dataset.arquivo);
});
$("#preset-salvar").addEventListener("click", async (e) => {
  e.preventDefault();       // só fecha se salvou: com erro o que você digitou fica pra corrigir
  try {
    if (avancado) await api("PUT", `/api/presets/${encodeURIComponent(editando)}`, { texto: $("#preset-texto").value });
    else {
      const novas = mudancasDoFormulario();
      if (novas.auto_publish && !confirm("Desligar a aprovação deste preset?\n\nOs próximos cortes dele vão pras redes sem você assistir.")) return;
      if (Object.keys(novas).length) await api("PATCH", `/api/presets/${encodeURIComponent(editando)}`, novas);
    }
    $("#dlg-preset").close();
    aviso("Preset salvo.");
    carregarPresets();
    carregarEstado();
  } catch (err) { $("#preset-erro").textContent = err.message; }
});
$("#form-preset").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const r = await api("POST", "/api/presets", { nome: $("#preset-nome").value });
    $("#preset-nome").value = "";
    aviso("Preset criado, desligado. Ponha de onde vêm os vídeos e ligue.");
    await carregarPresets();
    abrirPreset(r.arquivo);
  } catch (err) { aviso(err.message, true); }
});

// ------------------------------------------------------------------ CONFIGURAR › postagem
async function carregarAuto() {
  let a;
  try { a = await api("GET", "/api/auto"); } catch (e) { $("#auto-estado").textContent = e.message; return; }
  const r = a.regras;
  $("#auto-ligado").checked = r.automatico;
  $("#auto-ligado").closest("label").classList.toggle("ligado", r.automatico);
  $("#auto-horarios").value = r.horarios;
  $("#auto-max").value = r.max_por_dia;
  $("#auto-intervalo").value = r.intervalo_h;
  $("#auto-variacao").value = r.variacao_min;
  $("#auto-carencia").value = r.carencia_min;
  $$(".auto-rede").forEach((c) => (c.checked = r.redes.includes(c.value)));

  const e = a.estado;
  const hora = (iso) => (iso ? iso.slice(11, 16) : "");
  $("#auto-estado").innerHTML = (a.aviso ? `<div class="aviso-auto">⚠ ${esc(a.aviso)}</div>` : "") + (e.erro
    ? `<span class="aviso-auto">⚠ ${esc(e.erro)}</span>${e.pausado_ate ? ` · tenta de novo às ${hora(e.pausado_ate)}` : ""}`
    : e.ultima ? `Último envio às ${hora(e.ultima)}: ${esc(e.resultado)}.` : "");

  const nome = (x) => esc(x.arquivo.replace(/\.mp4$/, ""));
  $("#auto-plano").innerHTML = (a.plano.length ? a.plano.map((p) => `
      <div class="fila-item"><b>${nome(p)}</b><small class="vazio">${esc(diaBR(p.dia))}</small>
        <span class="espaco"></span>
        <div class="redes">${Object.entries(p.quando).map(([rede, q]) => `<span class="selo">${REDES[rede]} ${esc(q)}</span>`).join("")}</div>
      </div>`).join("")
    : `<p class="vazio">Nada esperando horário agora.</p>`) +
    (a.sem_vaga.length ? `<p class="vazio">${a.sem_vaga.length} corte(s) sem vaga até ${r.dias_a_frente ? "amanhã" : "o fim do dia"}: entram quando abrir horário.</p>` : "");
}

const num = (s) => ($(s).value.trim() === "" ? undefined : +$(s).value);   // campo vazio: mantém o que estava
$("#auto-salvar").addEventListener("click", async () => {
  const ligar = $("#auto-ligado").checked;
  if (ligar && !ESTADO.auto && !confirm("Postar sozinho os cortes feitos à mão?\n\nCom o app aberto, os que você montar vão pro Buffer nos próximos horários livres, depois da espera.")) return;
  try {
    await api("PUT", "/api/auto", {
      automatico: ligar, horarios: $("#auto-horarios").value, max_por_dia: num("#auto-max"), intervalo_h: num("#auto-intervalo"),
      variacao_min: num("#auto-variacao"), carencia_min: num("#auto-carencia"),
      redes: $$(".auto-rede:checked").map((c) => c.value),
    });
    aviso("Salvo.");
  } catch (err) { aviso(err.message, true); }
  carregarAuto();
  carregarEstado();
});
$("#auto-agora").addEventListener("click", async () => {
  if (!confirm("Mandar agora pro Buffer os cortes da lista, nos horários mostrados?")) return;
  try { await api("POST", "/api/auto/agora"); aviso("Agendando no Buffer…"); atualizarTarefas(); }
  catch (err) { aviso(err.message, true); }
});

// ------------------------------------------------------------------ começo
carregarEstado().then(() => carregarInicio()).catch((e) => aviso("Não consegui falar com o app: " + e.message, true));
atualizarTarefas();
setInterval(atualizarTarefas, 2000);
