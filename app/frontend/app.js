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
const carregar = { cortes: carregarCortes, postagens: () => { carregarAuto(); carregarPostagens(); }, historico: carregarHistorico };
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
    (ESTADO.auto ? `<span class="chip ok" title="postagem automática ligada (aba Postagens)">✓ Postagem auto</span>` : "");
  $("#agendar-dia").textContent = "Agendar os pendentes do dia";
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
  const padrao = `${dia}T${(ESTADO.horarios || "12:00").split(",")[0]}`;
  caixa.innerHTML = lista.map((c, i) => {
    const postado = Object.keys(c.postado).length > 0;
    return `<div class="corte" data-i="${i}">
      <video src="/midia/${encodeURIComponent(c.dia)}/${encodeURIComponent(c.arquivo)}" controls preload="metadata"></video>
      <div class="campos">
        <div class="nome">${esc(c.arquivo.replace(/\.mp4$/, ""))} <small class="vazio">· ${c.mb} MB</small></div>
        <div class="redes">${selosRedes(c.postado)}</div>
        <label>Título do YouTube Shorts</label><input class="f-titulo" value="${esc(c.titulo)}" maxlength="100">
        <label>Legenda (TikTok e Reels)</label><textarea class="f-legenda" rows="2">${esc(c.legenda)}</textarea>
        <label>Hashtags</label><input class="f-hashtags" value="${esc(c.hashtags)}">
        <label>Pergunta pra fixar nos comentários</label><input class="f-pergunta" value="${esc(c.pergunta)}">
        <div class="acoes">
          <button class="salvar mini" ${postado ? "disabled" : ""}>Salvar textos</button>
          <button class="primario mini agora" ${postado ? "disabled" : ""}>Postar agora</button>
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
    $(".salvar", el).onclick = async () => { try { await salvar(); aviso("Textos salvos."); } catch (e) { aviso(e.message, true); } };
    const postar = async (quando) => {
      try {
        await salvar();
        await api("POST", "/api/postar", { dia: c.dia, arquivo: c.arquivo, quando });
        aviso(quando ? "Agendando no Buffer…" : "Enviando pro Buffer (sai em ~2 min)…");
        el.querySelectorAll("button, input, textarea").forEach((x) => (x.disabled = true));
        atualizarTarefas();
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
      try { await api("POST", `/api/cortes/${c.dia}/${encodeURIComponent(c.arquivo)}/descartar`); el.remove(); aviso("Descartado."); }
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
  if (ligar && !confirm("Ligar a postagem automática?\n\nCom o app aberto, os cortes prontos vão sozinhos pro Buffer nos próximos horários livres.")) {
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
