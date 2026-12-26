// VNZ Clipper: interface local. Fala com a API em /api (app/backend/main.py).
const $ = (s, el = document) => el.querySelector(s);
const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const REDES = { tiktok: "TikTok", instagram: "Instagram", youtube: "YouTube" };
const STATUS = { sent: "publicado", scheduled: "agendado", sending: "enviando", error: "erro", draft: "rascunho" };
let ESTADO = {};

async function api(metodo, url, corpo) {
  const r = await fetch(url, {
    method: metodo,
    headers: corpo ? { "Content-Type": "application/json" } : {},
    body: corpo ? JSON.stringify(corpo) : undefined,
  });
  const dados = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(dados.detail || `erro ${r.status}`);
  return dados;
}

let tAviso;
function aviso(msg, erro = false) {
  const el = $("#aviso");
  el.textContent = msg;
  el.className = erro ? "erro" : "";
  el.hidden = false;
  clearTimeout(tAviso);
  tAviso = setTimeout(() => (el.hidden = true), erro ? 7000 : 3500);
}

const dur = (s) => { s = Math.round(s || 0); const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60); return h ? `${h}h${String(m).padStart(2, "0")}` : `${m} min`; };
const mil = (n) => (n == null ? "?" : n >= 1e6 ? (n / 1e6).toFixed(1) + " mi" : n >= 1e3 ? Math.round(n / 1e3) + " mil" : n);

// ------------------------------------------------------------------ abas
const carregar = { automatico: carregarModo, presets: carregarPresets, cortes: carregarCortes, postagens: () => { carregarAuto(); carregarPostagens(); }, historico: carregarHistorico };
$("#abas").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-aba]");
  if (!b) return;
  document.querySelectorAll("#abas button").forEach((x) => x.classList.toggle("ativa", x === b));
  document.querySelectorAll(".aba").forEach((s) => (s.hidden = s.id !== `aba-${b.dataset.aba}`));
  carregar[b.dataset.aba]?.();
});
const abaAtiva = () => $("#abas .ativa").dataset.aba;

// ------------------------------------------------------------------ saúde
async function carregarEstado() {
  ESTADO = await api("GET", "/api/estado");
  const chip = (ok, nome, dica) => `<span class="chip ${ok ? "ok" : "ruim"}" title="${esc(dica)}">${ok ? "✓" : "✗"} ${nome}</span>`;
  $("#saude").innerHTML =
    chip(ESTADO.skill, "Skill", "skill de cortes instalada") +
    chip(ESTADO.claude, "Claude", ESTADO.claude ? "Claude Code instalado" : "instale o Claude Code (veja o README do app)") +
    chip(ESTADO.buffer, "Buffer", ESTADO.buffer ? "chave do Buffer no .env" : "falta BUFFER_ACCESS_TOKEN no .env") +
    (ESTADO.auto ? `<span class="chip ok" title="postagem automática ligada (aba Postagens)">✓ Postagem auto</span>` : "") +
    `<span class="chip" title="troque na aba Automático">Modo ${ESTADO.modo === "automatico" ? "automático" : "manual"}</span>`;
  $("#conta-pendentes").textContent = ESTADO.pendentes;
  $("#conta-pendentes").hidden = !ESTADO.pendentes;
  $("#conta-pendentes").title = "cortes esperando sua aprovação";
  $("#agendar-dia").textContent = "Agendar os que faltam do dia";
  $("#agendar-dia").title = `Próximos horários livres (${ESTADO.horarios.replaceAll(",", ", ")}), com as regras da postagem automática`;
}

// ------------------------------------------------------------------ novo corte
$("#form-link").addEventListener("submit", async (e) => {
  e.preventDefault();
  await pedirCorte($("#link").value, +$("#quantos").value);
  $("#link").value = "";
});

async function pedirCorte(link, quantos) {
  try {
    await api("POST", "/api/novo", { link, quantos });
    aviso("Na fila: baixando e transcrevendo. Acompanhe em Tarefas →");
    atualizarTarefas();
  } catch (err) { aviso(err.message, true); }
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
          <a href="${esc(v.url)}" target="_blank" rel="noopener"><small>abrir no YouTube</small></a>
          <button class="mini primario" data-link="${esc(v.url)}">Cortar esta</button>
        </div>
      </div>`).join("") : `<p class="vazio">Nada encontrado. Tente outro termo.</p>`;
  } catch (err) { caixa.innerHTML = ""; aviso(err.message, true); }
});
$("#resultados").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-link]");
  if (b) { pedirCorte(b.dataset.link, +$("#quantos").value); b.disabled = true; b.textContent = "Na fila"; }
});

// painéis de escolha (uma por live preparada); só desenha uma vez pra não apagar o que você editou
const escolhasDesenhadas = new Set();
function desenharEscolha(t) {
  if (escolhasDesenhadas.has(t.id)) return;
  escolhasDesenhadas.add(t.id);
  const ms = t.resultado.momentos || [];
  const q = t.resultado.quantos || 3;
  const div = document.createElement("div");
  div.className = "bloco";
  div.dataset.tarefa = t.id;
  div.innerHTML = `
    <div class="linha"><h2>Escolha os momentos: ${esc(t.titulo)}</h2><span class="espaco"></span>
      <a href="${esc(t.resultado.url)}" target="_blank" rel="noopener">abrir a live</a></div>
    <p class="dica">O Claude sugeriu ${ms.length}. Os ${q} melhores já vêm marcados. Dá pra editar o título antes de montar.</p>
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
      <label class="pequeno">Estilo <select class="estilo"><option value="tweet">Tweet (do canal)</option><option value="classico">Clássico (tela cheia)</option></select></label>
      <span class="espaco"></span>
      <button class="primario fazer">Montar os marcados</button>
    </div>`;
  div.addEventListener("change", (e) => {
    if (e.target.type === "checkbox") e.target.closest(".momento").classList.toggle("fora", !e.target.checked);
  });
  $(".fazer", div).addEventListener("click", async (e) => {
    const escolhidos = [...div.querySelectorAll("input[type=checkbox]:checked")].map((c) => {
      const m = { ...ms[+c.dataset.i] };
      m.titulo = $(`input.titulo-m[data-i="${c.dataset.i}"]`, div).value.trim() || m.titulo;
      return m;
    });
    if (!escolhidos.length) return aviso("Marque pelo menos um momento.", true);
    e.target.disabled = true;
    try {
      await api("POST", `/api/tarefas/${t.id}/fazer`, { momentos: escolhidos, estilo: $(".estilo", div).value });
      aviso(`Montando ${escolhidos.length} corte(s). Eles aparecem em "Cortes do dia" quando ficarem prontos.`);
      div.remove();
      atualizarTarefas();
    } catch (err) { e.target.disabled = false; aviso(err.message, true); }
  });
  $("#escolhas").prepend(div);
}

// ------------------------------------------------------------------ tarefas
const statusAnterior = {};
async function atualizarTarefas() {
  let lista;
  try { lista = await api("GET", "/api/tarefas"); } catch { return; }
  $("#tarefas").innerHTML = lista.length ? lista.map((t) => {
    const indef = t.status === "rodando" && t.progresso == null;
    return `<div class="tarefa">
      <div class="tt">${esc(t.titulo)}</div>
      <div class="et">${esc(t.etapa || t.tipo)}</div>
      ${t.status === "rodando" ? `<div class="barra ${indef ? "indef" : ""}"><i style="width:${t.progresso || 0}%"></i></div>` : ""}
      ${t.erro ? `<div class="err">${esc(t.erro)}</div>` : ""}
      ${t.resultado?.faltaram && !t.resultado.refeita && t.status === "erro"
        ? `<button class="mini primario refazer" data-refazer="${t.id}">Refazer os que faltaram</button>` : ""}
      <div class="rodape-t"><span class="st ${esc(t.status.replace(" ", "-"))}">${esc(t.status)}</span>
        <button class="mini" data-log="${t.id}">log</button></div>
    </div>`;
  }).join("") : `<p class="vazio">Nada rodando.</p>`;

  // painel de escolha de uma live que já foi mandada pra montagem (por outra aba, por exemplo) sai da tela
  for (const div of document.querySelectorAll("#escolhas [data-tarefa]")) {
    const t = lista.find((x) => String(x.id) === div.dataset.tarefa);
    if (!t || t.status !== "aguardando") div.remove();
  }
  for (const t of lista) {
    if (t.tipo === "novo" && t.status === "aguardando") desenharEscolha(t);
    const antes = statusAnterior[t.id];
    if (antes && antes !== t.status) {
      if (t.status === "ok" && t.tipo === "fazer") { aviso("Cortes prontos! Veja em Cortes do dia."); if (abaAtiva() === "cortes") carregarCortes(); }
      if (t.status === "ok" && t.tipo === "postar") { aviso("Enviado pro Buffer."); if (abaAtiva() === "cortes") carregarCortes(); }
      if (t.status === "erro" && t.resultado?.faltaram) {
        aviso(`Alguns cortes ficaram prontos, mas ${t.resultado.faltaram.split(",").length} faltou(aram): use "Refazer os que faltaram" em Tarefas.`, true);
        if (abaAtiva() === "cortes") carregarCortes();
      } else if (t.status === "erro") aviso(`Falhou: ${t.titulo}`, true);
      if (t.tipo === "auto") {
        if (t.status === "ok") aviso("Rodada pronta! Veja na aba Automático.");
        carregarEstado();
        if (abaAtiva() === "automatico") carregarModo();
      }
    }
    statusAnterior[t.id] = t.status;
  }
}
$("#tarefas").addEventListener("click", async (e) => {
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

// ------------------------------------------------------------------ cortes do dia
async function carregarCortes() {
  const sel = $("#dia");
  const dias = await api("GET", "/api/dias");
  const atual = sel.value;
  const opcoes = [...new Set([ESTADO.hoje, ...dias])];
  sel.innerHTML = opcoes.map((d) => `<option value="${d}">${d.split("-").reverse().join("/")}${d === ESTADO.hoje ? " (hoje)" : ""}</option>`).join("");
  sel.value = opcoes.includes(atual) ? atual : (dias.includes(ESTADO.hoje) ? ESTADO.hoje : dias[0] || ESTADO.hoje);
  await desenharCortes();
}
$("#dia").addEventListener("change", desenharCortes);

function selosRedes(postado) {
  return Object.keys(REDES).map((r) => postado[r]
    ? `<span class="selo scheduled" title="${esc(postado[r].quando)}">${REDES[r]} ✓ ${esc(postado[r].quando.slice(11, 16))}</span>`
    : `<span class="selo">${REDES[r]}</span>`).join("");
}

async function desenharCortes() {
  const dia = $("#dia").value;
  const caixa = $("#lista-cortes");
  const lista = await api("GET", "/api/cortes?dia=" + dia);
  if (!lista.length) { caixa.innerHTML = `<p class="vazio">Nenhum corte nesse dia.</p>`; return; }
  desenharCartoes(caixa, lista);
}

const relogio = (s) => [s / 3600, (s % 3600) / 60, s % 60].map((x) => String(Math.floor(x)).padStart(2, "0")).join(":");
const linkSeguro = (u) => (/^https?:\/\//.test(u || "") ? esc(u) : "#");

// de onde veio um corte do modo automático e por que foi escolhido
const origemCorte = (f) => (f.id ? `
        <div class="redes"><span class="nota">${esc(f.nota)}</span>
          ${f.preset ? `<span class="selo">${esc(f.preset)}</span>` : ""}
          <span class="selo">${f.origem === "novo" ? "vídeo novo" : "acervo"}</span>
          <a class="selo" href="${linkSeguro(f.fonte)}" target="_blank" rel="noopener">${esc(f.inicio)} no original ↗</a></div>
        <p class="porque">${esc(f.porque)}</p>` : "");

function desenharCartoes(caixa, lista) {
  const hora = (ESTADO.horarios || "12:00").split(",")[0];
  caixa.innerHTML = lista.map((c, i) => {
    const postado = Object.keys(c.postado).length > 0;
    const padrao = `${c.dia < ESTADO.hoje ? ESTADO.hoje : c.dia}T${hora}`;
    return `<div class="corte ${c.pendente && !postado ? "pendente" : ""}" data-i="${i}">
      <video src="/midia/${encodeURIComponent(c.dia)}/${encodeURIComponent(c.arquivo)}" controls preload="metadata"></video>
      <div class="campos">
        <div class="nome">${esc(c.arquivo.replace(/\.mp4$/, ""))} <small class="vazio">· ${c.mb} MB</small></div>
        <div class="redes">${c.pendente && !postado ? `<span class="selo pendente">esperando aprovação</span>` : ""}${selosRedes(c.postado)}</div>
        ${origemCorte(c.ficha)}
        <label>Título do YouTube Shorts</label><input class="f-titulo" value="${esc(c.titulo)}" maxlength="100">
        <label>Legenda (TikTok e Reels)</label><textarea class="f-legenda" rows="2">${esc(c.legenda)}</textarea>
        <label>Hashtags</label><input class="f-hashtags" value="${esc(c.hashtags)}">
        <label>Pergunta pra fixar nos comentários</label><input class="f-pergunta" value="${esc(c.pergunta)}">
        <div class="acoes">
          ${c.pendente && !postado ? `<button class="primario mini aprovar">Aprovar</button>` : ""}
          <button class="salvar mini" ${postado ? "disabled" : ""}>Salvar textos</button>
          <button class="${c.pendente ? "" : "primario"} mini agora" ${postado ? "disabled" : ""}>Postar agora</button>
          <input type="datetime-local" class="quando" value="${padrao}" ${postado ? "disabled" : ""}>
          <button class="mini agendar" ${postado ? "disabled" : ""}>Agendar</button>
          <span class="espaco"></span>
          <button class="mini perigo descartar" ${postado ? "disabled" : ""}>Descartar</button>
        </div>
      </div>
    </div>`;
  }).join("");

  caixa.querySelectorAll(".corte").forEach((el) => {
    const c = lista[+el.dataset.i];
    const textos = () => ({ titulo: $(".f-titulo", el).value, legenda: $(".f-legenda", el).value,
      hashtags: $(".f-hashtags", el).value, pergunta: $(".f-pergunta", el).value });
    const salvar = () => api("PUT", `/api/cortes/${c.dia}/${encodeURIComponent(c.arquivo)}`, textos());
    // sem redesenhar os outros cartões: pode ter texto editado e ainda não salvo neles
    const depois = (sumiu) => {
      if (sumiu || caixa.id === "lista-pendentes") el.remove();
      else {
        el.classList.remove("pendente");
        el.querySelectorAll(".aprovar, .selo.pendente").forEach((x) => x.remove());
        $(".agora", el).classList.add("primario");
      }
      carregarEstado();
      if (abaAtiva() === "automatico") carregarModo({ cartoes: !caixa.children.length });
    };
    if ($(".aprovar", el)) $(".aprovar", el).onclick = async () => {
      try {
        await salvar();
        const r = await api("POST", `/api/cortes/${c.dia}/${encodeURIComponent(c.arquivo)}/aprovar`);
        aviso(r.quando ? `Aprovado: sai ${r.quando.replace(" ", " às ")}. Enviando pro Buffer…`
          : ESTADO.auto || ESTADO.modo === "automatico" ? "Aprovado, mas não tem horário livre agora: entra quando abrir vaga."
          : "Aprovado. Agora é só agendar em Cortes do dia.");
        depois(false);
        if (r.quando) atualizarTarefas();
      } catch (e) { aviso(e.message, true); }
    };
    $(".salvar", el).onclick = async () => { try { await salvar(); aviso("Textos salvos."); } catch (e) { aviso(e.message, true); } };
    const postar = async (quando) => {
      try {
        await salvar();
        await api("POST", "/api/postar", { dia: c.dia, arquivo: c.arquivo, quando });
        aviso(quando ? "Agendando no Buffer…" : "Enviando pro Buffer (sai em ~2 min)…");
        el.querySelectorAll("button, input, textarea").forEach((x) => (x.disabled = true));
        atualizarTarefas();
        carregarEstado();
      } catch (e) { aviso(e.message, true); }
    };
    $(".agora", el).onclick = () => confirm(`Postar AGORA nas 3 redes?\n\n${c.arquivo}`) && postar(null);
    $(".agendar", el).onclick = () => {
      const q = $(".quando", el).value;
      if (!q) return aviso("Escolha data e hora.", true);
      confirm(`Agendar pra ${q.replace("T", " às ")} nas 3 redes?`) && postar(q);
    };
    $(".descartar", el).onclick = async () => {
      if (!confirm("Descartar este corte? Ele vai pra pasta 'descartados' (não é apagado).")) return;
      try { await api("POST", `/api/cortes/${c.dia}/${encodeURIComponent(c.arquivo)}/descartar`);
        aviso(c.ficha.id ? "Descartado. A próxima rodada traz outro no lugar." : "Descartado.");
        depois(true); }
      catch (e) { aviso(e.message, true); }
    };
  });
}

$("#agendar-dia").addEventListener("click", async () => {
  const dia = $("#dia").value;
  if (!confirm(`Agendar os cortes pendentes de ${dia.split("-").reverse().join("/")} nos próximos horários livres (${ESTADO.horarios})?\n\nSegue as regras da postagem automática: no máximo alguns por dia em cada rede, com distância entre eles.`)) return;
  try { await api("POST", "/api/agendar-dia", { dia }); aviso("Agendando no Buffer…"); atualizarTarefas(); }
  catch (e) { aviso(e.message, true); }
});

// ------------------------------------------------------------------ modo automático
async function carregarModo({ cartoes = true } = {}) {
  let a;
  try { a = await api("GET", "/api/automatico"); } catch (e) { $("#modo-erro").textContent = e.message; return; }
  const auto = a.modo === "automatico";
  document.querySelectorAll("#modo button").forEach((b) => {
    b.classList.toggle("ativa", b.dataset.modo === a.modo);
    b.setAttribute("aria-pressed", b.dataset.modo === a.modo);
  });
  $("#aprovacao").checked = a.modo_aprovacao;
  // com mais de um preset, a aprovação é de cada um (na fila abaixo e na aba Presets)
  $("#aprovacao").closest("label").hidden = a.presets.length > 1;
  $("#aprovacao").closest("label").classList.toggle("ligado", a.modo_aprovacao);
  $("#rodar-agora").disabled = a.rodando;
  $("#rodar-agora").textContent = a.rodando ? "Rodando…" : "Rodar agora";
  $("#modo-texto").textContent = (auto
    ? (a.agendado_cada ? `Automático: a cada ${a.agendado_cada} min o PC confere as fontes, escolhe, monta e posta o que falta.`
      : a.agendado_as ? `Automático: todo dia às ${a.agendado_as} o PC acha, escolhe e monta os cortes sozinho.`
      : "Automático, mas ainda sem horário no Windows: rode scripts\\agendar-auto.ps1 uma vez (veja o README) ou clique em Rodar agora.")
    : "Manual: você escolhe a live em Novo corte. Rodar agora faz uma rodada do automático só desta vez, sem postar.")
    + (a.modo_aprovacao ? (auto ? " Corte aprovado vai sozinho pro próximo horário livre; sem aprovar, nada é postado." : " Nada é postado sem você aprovar.")
      : (auto ? " Aprovação desligada: os próximos cortes são postados sem você assistir." : " Aprovação desligada: os próximos cortes já saem liberados pra postar."));
  $("#modo-erro").textContent = a.erro ? `⚠ ${a.erro}. Enquanto isso vale a configuração padrão.` : "";

  $("#alertas").hidden = !a.alertas.length;
  $("#lista-alertas").innerHTML = a.alertas.map((x) => `<div class="alerta ${x.nivel === "info" ? "info" : ""}">
      <b>${esc(x.titulo)}</b>${x.vezes > 1 ? ` <small>(${x.vezes} vezes)</small>` : ""}<br>${esc(x.texto)}
      <br><small>${esc(x.quando.replace("T", " ").slice(0, 16))}</small></div>`).join("");

  carregarFila();
  const nomes = [...new Set(a.pendentes.map((c) => c.ficha.preset).filter(Boolean))];
  const filtro = $("#filtro-preset");
  const antes = filtro.value;
  filtro.innerHTML = `<option value="">todos</option>` + nomes.map((n) => `<option>${esc(n)}</option>`).join("");
  filtro.value = nomes.includes(antes) ? antes : "";
  $("#filtro-preset-rotulo").hidden = nomes.length < 2;
  PENDENTES = a.pendentes;
  const caixa = $("#lista-pendentes");
  if (cartoes && a.pendentes.length) desenharPendentes();
  else if (!a.pendentes.length) caixa.innerHTML = `<p class="vazio">Nenhum corte esperando aprovação.</p>`;

  const item = (c, extra) => `<div class="fila-item"><span class="nota">${esc(c.nota)}</span><b>${esc(c.titulo)}</b>
      <span class="espaco"></span>${extra}
      <small>${esc(c.video)} · ${relogio(c.inicio)} · <a href="${linkSeguro(c.url)}" target="_blank" rel="noopener">abrir</a></small></div>`;
  $("#titulo-hoje").textContent = `Hoje (${a.hoje.length} de ${a.cortes_por_dia})`;
  $("#fila-hoje").innerHTML = a.hoje.map((c) => item(c, c.situacao === "agendado" ? `<div class="redes">${selosRedes(c.postado)}</div>`
    : `<span class="selo ${c.situacao === "esperando aprovação" ? "pendente" : ""}">${esc(c.situacao)}</span>`)).join("")
    || `<p class="vazio">Nada escolhido pra hoje ainda.</p>`;
  $("#fila-reserva").innerHTML = a.reserva.map((c) => item(c, "")).join("")
    || `<p class="vazio">Vazia. Momento bom que sobra numa rodada fica aqui pros próximos dias.</p>`;
}

$("#alertas-vistos").addEventListener("click", async () => {
  try { await api("POST", "/api/alertas/resolver"); } catch (e) { aviso(e.message, true); }
  carregarModo({ cartoes: false });
});

let PENDENTES = [];
function desenharPendentes() {
  const f = $("#filtro-preset").value;
  const lista = PENDENTES.filter((c) => !f || c.ficha.preset === f);
  if (lista.length) desenharCartoes($("#lista-pendentes"), lista);
  else $("#lista-pendentes").innerHTML = `<p class="vazio">Nenhum corte desse preset esperando aprovação.</p>`;
}
$("#filtro-preset").addEventListener("change", desenharPendentes);

// ------------------------------------------------------------------ fila por etapa e falhas
const quandoBR = (iso) => (iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)} ${iso.slice(11, 16)}` : "");
let APROVACAO = {};     // preset -> auto_publish, pra chave de cada linha da fila

async function carregarFila() {
  let r, ps;
  try { [r, ps] = await Promise.all([api("GET", "/api/fila"), api("GET", "/api/presets")]); } catch (e) { return; }
  APROVACAO = Object.fromEntries(ps.presets.map((p) => [p.nome, p]));
  const ponto = (ev) => (ev ? `<span class="ponto ${ev.ok ? "ok" : "ruim"}" title="${esc(quandoBR(ev.quando) + (ev.ok ? " deu certo" : " falhou: " + ev.msg))}"></span>` : "");
  const extra = (n, txt) => (n ? `<small>${n} ${txt}</small>` : "");
  $("#tabela-fila").innerHTML = `<tr><th>Preset</th><th>Buscar</th><th>Escolher</th><th>Editar</th><th>Aprovar</th><th>Postar</th><th>Revisão</th></tr>`
    + (r.fila.map((l) => {
      const p = APROVACAO[l.preset] || {};
      return `<tr><td><b>${esc(l.preset)}</b></td>
        <td><span class="n">${l.buscar.na_fila}</span> na fila${ponto(l.ultimo.buscar)}${extra(l.buscar.esperando, "esperando nova tentativa")}${extra(l.buscar.fora, "fora da fila")}</td>
        <td><span class="n">${l.escolher.reserva}</span> na reserva${ponto(l.ultimo.escolher)}</td>
        <td><span class="n">${l.editar.montando}</span> pra montar hoje${ponto(l.ultimo.editar)}${extra(l.editar.desistiu, "desistiu")}</td>
        <td><span class="n">${l.aprovar.esperando}</span> esperando você</td>
        <td><span class="n">${l.postar.esperando}</span> esperando horário<small>${l.postar.agendados} agendado(s)</small>${extra(l.postar.com_erro, "com erro no envio")}</td>
        <td><label class="interruptor ${p.auto_publish === false ? "ligado" : ""}" title="ligado: os cortes desse preset esperam você aprovar">
          <input type="checkbox" class="revisao" data-arquivo="${esc(p.arquivo || "")}" ${p.auto_publish === false ? "checked" : ""} ${p.arquivo ? "" : "disabled"}>
          <span>aprovar antes</span></label></td></tr>`;
    }).join("") || `<tr><td colspan="7" class="vazio">Nenhum preset ligado. Ligue um na aba Presets.</td></tr>`);

  $("#bloco-falhas").hidden = !r.falhas.length;
  const ETAPA = { video: "vídeo", corte: "montagem", envio: "envio" };
  $("#lista-falhas").innerHTML = r.falhas.map((f, i) => `<div class="falha">
      <span class="selo">${ETAPA[f.tipo]}${f.rede ? " · " + esc(REDES[f.rede] || f.rede) : ""}</span>
      ${f.preset ? `<span class="selo">${esc(f.preset)}</span>` : ""}
      <b>${esc(f.titulo)}</b>${f.url ? ` <a href="${linkSeguro(f.url)}" target="_blank" rel="noopener"><small>abrir</small></a>` : ""}
      <span class="espaco"></span>
      <small class="vazio">${f.tentativas} tentativa(s) · ${f.desistiu ? "desistiu" : f.proxima ? "tenta de novo " + esc(quandoBR(f.proxima)) : ""}</small>
      <button class="mini tentar" data-i="${i}">Tentar de novo</button>
      ${f.erro ? `<span class="erro">${esc(f.erro)}</span>` : ""}</div>`).join("");
  $("#lista-falhas").onclick = async (e) => {
    const b = e.target.closest("button.tentar");
    if (!b) return;
    const f = r.falhas[+b.dataset.i];
    try { await api("POST", "/api/falhas/tentar", { tipo: f.tipo, id: f.id, rede: f.rede || null }); aviso("Volta pra fila na próxima vez."); }
    catch (err) { aviso(err.message, true); }
    carregarFila();
  };
}
$("#tabela-fila").addEventListener("change", async (e) => {
  const c = e.target.closest("input.revisao");
  if (!c) return;
  try {
    await api("PATCH", `/api/presets/${encodeURIComponent(c.dataset.arquivo)}`, { auto_publish: !c.checked });
    aviso(c.checked ? "Os próximos cortes desse preset esperam você aprovar." : "Os próximos cortes desse preset já saem aprovados.");
  } catch (err) { aviso(err.message, true); }
  carregarFila();
});

// ------------------------------------------------------------------ presets
async function carregarPresets() {
  let r;
  try { r = await api("GET", "/api/presets"); } catch (e) { aviso(e.message, true); return; }
  const fontes = (f) => [f.canais && `${f.canais} canal(is)`, f.links && `${f.links} link(s)`, f.pastas && `${f.pastas} pasta(s)`].filter(Boolean).join(", ") || "sem fontes";
  $("#lista-presets").innerHTML = r.presets.map((p) => p.erro ? `
    <div class="preset quebrado" data-arquivo="${esc(p.arquivo)}">
      <div class="topo"><b>${esc(p.nome)}</b><span class="selo">com erro</span></div>
      <small>${esc(p.arquivo)}</small><p class="aviso-auto">${esc(p.erro)}</p>
      <div class="acoes"><button class="mini editar">Editar</button></div></div>` : `
    <div class="preset ${p.ativo ? "" : "desligado"}" data-arquivo="${esc(p.arquivo)}">
      <div class="topo"><b>${esc(p.nome)}</b><span class="selo">${p.tratamento === "curto" ? "curto (memes, clipes)" : "longo (lives, podcasts)"}</span></div>
      <small>${esc(p.arquivo)} · ${esc(fontes(p.fontes))} · ${p.cortes_por_dia} por dia · layout ${esc(p.layout)}</small>
      ${Object.keys(p.contas).length ? `<small>Contas: ${Object.entries(p.contas).map(([r, c]) => `${esc(REDES[r] || r)} ${esc(c)}`).join(", ")}</small>` : ""}
      <div class="acoes">
        <label class="interruptor ${p.ativo ? "ligado" : ""}"><input type="checkbox" class="p-ativo" ${p.ativo ? "checked" : ""}><span>${p.ativo ? "ligado" : "desligado"}</span></label>
        <label class="interruptor ${p.auto_publish ? "" : "ligado"}" title="ligado: os cortes desse preset esperam você aprovar"><input type="checkbox" class="p-revisao" ${p.auto_publish ? "" : "checked"}><span>aprovar antes de postar</span></label>
        <span class="espaco"></span><button class="mini editar">Editar</button>
      </div></div>`).join("") || `<p class="vazio">Nenhum preset em ${esc(r.pasta)}. Crie um acima.</p>`;
}
$("#lista-presets").addEventListener("change", async (e) => {
  const card = e.target.closest(".preset");
  const corpo = e.target.classList.contains("p-ativo") ? { ativo: e.target.checked }
    : e.target.classList.contains("p-revisao") ? { auto_publish: !e.target.checked } : null;
  if (!card || !corpo) return;
  try { await api("PATCH", `/api/presets/${encodeURIComponent(card.dataset.arquivo)}`, corpo); aviso("Preset salvo."); }
  catch (err) { aviso(err.message, true); }
  carregarPresets();
  carregarEstado();
});
let editando = "";
$("#lista-presets").addEventListener("click", async (e) => {
  const b = e.target.closest("button.editar");
  if (!b) return;
  editando = b.closest(".preset").dataset.arquivo;
  try {
    const p = await api("GET", `/api/presets/${encodeURIComponent(editando)}`);
    $("#dlg-preset-titulo").textContent = p.arquivo;
    $("#preset-texto").value = p.texto;
    $("#preset-erro").textContent = "";
    $("#dlg-preset").showModal();
  } catch (err) { aviso(err.message, true); }
});
$("#preset-salvar").addEventListener("click", async (e) => {
  e.preventDefault();       // só fecha se salvou: com erro o texto fica pra você corrigir
  try {
    await api("PUT", `/api/presets/${encodeURIComponent(editando)}`, { texto: $("#preset-texto").value });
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
    aviso(`Criado (desligado) em presets\\${r.arquivo}. Ponha as fontes e ligue.`);
    await carregarPresets();
    $(`.preset[data-arquivo="${CSS.escape(r.arquivo)}"] .editar`)?.click();
  } catch (err) { aviso(err.message, true); }
});

async function mudarModo(novo, msg) {
  try { await api("PUT", "/api/automatico", novo); aviso(msg); } catch (e) { aviso(e.message, true); }
  carregarModo();
  carregarEstado();
}
$("#modo").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-modo]");
  if (!b || b.classList.contains("ativa")) return;
  if (b.dataset.modo === "automatico" && !$("#aprovacao").checked
    && !confirm("A aprovação está desligada: os próximos cortes vão pras redes sem você assistir.\n\nTrocar pro automático assim mesmo?")) return;
  mudarModo({ modo: b.dataset.modo }, `Modo ${b.textContent.toLowerCase()}.`);
});
$("#aprovacao").addEventListener("change", (e) => {
  const ligar = e.target.checked;
  if (!ligar && !confirm("Desligar a aprovação?\n\nOs próximos cortes automáticos já saem liberados: no modo Automático, vão pras redes sem você assistir.")) {
    e.target.checked = true;
    return;
  }
  mudarModo({ modo_aprovacao: ligar }, ligar ? "Aprovação ligada." : "Aprovação desligada. Os que já estavam esperando continuam esperando.");
});
$("#rodar-agora").addEventListener("click", async () => {
  if (!confirm("Rodar agora? Leva uns 20 minutos ou mais e usa bastante o PC. Só completa o que falta de hoje. "
    + (ESTADO.modo !== "automatico" ? "Nada é postado."
      : $("#aprovacao").checked ? "No fim, os cortes que você já aprovou são agendados." : "No fim, os cortes são agendados sem passar por você."))) return;
  try { await api("POST", "/api/automatico/rodar"); aviso("Rodando. Acompanhe em Tarefas →"); atualizarTarefas(); carregarModo({ cartoes: false }); }
  catch (e) { aviso(e.message, true); }
});

// ------------------------------------------------------------------ postagem automática
async function carregarAuto() {
  let a;
  try { a = await api("GET", "/api/auto"); } catch (e) { $("#auto-estado").textContent = e.message; return; }
  const r = a.regras;
  $("#auto-ligado").checked = r.automatico;
  $("#auto-rotulo").textContent = r.automatico ? "ligada" : "desligada";
  $("#auto-ligado").closest("label").classList.toggle("ligado", r.automatico);
  $("#auto-horarios").value = r.horarios;
  $("#auto-max").value = r.max_por_dia;
  $("#auto-intervalo").value = r.intervalo_h;
  $("#auto-variacao").value = r.variacao_min;
  $("#auto-carencia").value = r.carencia_min;
  document.querySelectorAll(".auto-rede").forEach((c) => (c.checked = r.redes.includes(c.value)));

  const e = a.estado;
  const hora = (iso) => (iso ? iso.slice(11, 16) : "");
  $("#auto-estado").innerHTML = (a.aviso ? `<div class="aviso-auto">⚠ ${esc(a.aviso)}</div>` : "") + (e.erro
    ? `<span class="aviso-auto">⚠ ${esc(e.erro)}</span>${e.pausado_ate ? ` · tenta de novo às ${hora(e.pausado_ate)}` : ""}`
    : e.ultima ? `Última rodada às ${hora(e.ultima)}: ${esc(e.resultado)}.` : "");

  const nome = (x) => esc(x.arquivo.replace(/\.mp4$/, ""));
  $("#auto-plano").innerHTML = (a.plano.length ? a.plano.map((p) => `
      <div class="fila-item"><b>${nome(p)}</b><small class="vazio">${esc(p.dia.split("-").reverse().join("/"))}</small>
        <span class="espaco"></span>
        <div class="redes">${Object.entries(p.quando).map(([rede, q]) => `<span class="selo">${REDES[rede]} ${esc(q)}</span>`).join("")}</div>
      </div>`).join("")
    : `<p class="vazio">Nada esperando. Corte pronto há menos de ${r.carencia_min} min, ou com mais de ${r.validade_dias} dias, não aparece aqui.</p>`) +
    (a.sem_vaga.length ? `<p class="vazio">${a.sem_vaga.length} corte(s) sem vaga até ${r.dias_a_frente ? "amanhã" : "o fim do dia"}: entram quando abrir horário.</p>` : "");
}

const num = (s) => ($(s).value.trim() === "" ? undefined : +$(s).value);   // campo vazio: mantém o que estava
const regrasDaTela = () => ({
  horarios: $("#auto-horarios").value, max_por_dia: num("#auto-max"), intervalo_h: num("#auto-intervalo"),
  variacao_min: num("#auto-variacao"), carencia_min: num("#auto-carencia"),
  redes: [...document.querySelectorAll(".auto-rede:checked")].map((c) => c.value),
});

$("#auto-ligado").addEventListener("change", async (e) => {
  const ligar = e.target.checked;
  if (ligar && !confirm("Ligar a postagem automática?\n\nCom o app aberto, os cortes prontos vão sozinhos pro Buffer nos próximos horários livres, inclusive os que você monta à mão.")) {
    e.target.checked = false;
    return;
  }
  try {
    await api("PUT", "/api/auto", { automatico: ligar });
    aviso(ligar ? "Postagem automática ligada. Deixe o app aberto." : "Postagem automática desligada.");
  } catch (err) { aviso(err.message, true); }
  carregarAuto();
  carregarEstado();
});
$("#auto-salvar").addEventListener("click", async () => {
  try { await api("PUT", "/api/auto", regrasDaTela()); aviso("Regras salvas."); } catch (err) { aviso(err.message, true); }
  carregarAuto();
  carregarEstado();
});
$("#auto-agora").addEventListener("click", async () => {
  if (!confirm("Mandar agora pro Buffer os cortes da fila, nos horários mostrados?")) return;
  try { await api("POST", "/api/auto/agora"); aviso("Agendando a fila no Buffer…"); atualizarTarefas(); }
  catch (err) { aviso(err.message, true); }
});

// ------------------------------------------------------------------ postagens
async function carregarPostagens() {
  const caixa = $("#lista-postagens");
  caixa.innerHTML = `<p class="vazio">Consultando o Buffer…</p>`;
  try {
    const lista = (await api("GET", "/api/postagens")).reverse();
    caixa.innerHTML = lista.length ? lista.map((p) => `
      <div class="post"><b>${esc(p.video.replace(/\.mp4$/, ""))}</b>
        <div class="redes">${Object.entries(p.redes).map(([r, s]) => {
          const rot = `${REDES[r] || r}: ${STATUS[s.status] || s.status} · ${esc((s.quando || "").replace("T", " ").slice(0, 16))}`;
          return s.link ? `<a class="selo ${esc(s.status)}" href="${esc(s.link)}" target="_blank" rel="noopener">${rot} ↗</a>`
                        : `<span class="selo ${esc(s.status)}" title="${esc(s.erro || "")}">${rot}</span>`;
        }).join("")}</div></div>`).join("") : `<p class="vazio">Nada postado ainda.</p>`;
  } catch (e) { caixa.innerHTML = ""; aviso(e.message, true); }
}
$("#atualizar-postagens").addEventListener("click", carregarPostagens);

// ------------------------------------------------------------------ histórico
async function carregarHistorico() {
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
      <td>${esc(l.data.split("-").reverse().join("/"))}</td>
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

// ------------------------------------------------------------------ início
carregarEstado().catch((e) => aviso("Não consegui falar com o app: " + e.message, true));
atualizarTarefas();
setInterval(atualizarTarefas, 2000);
