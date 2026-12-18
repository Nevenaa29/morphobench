"use strict";

// Ovaj fajl je glavna skripta dashboard-a.
// Učitava podatke sa API-ja i crta tabele, kartice i grafikone za sve tabove.

const MODEL_LABELS = {
  pystemmer: "PyStemmer (Snowball)",
  milosevic: "Milošević",
  ljubesic_pandzic: "Ljubešić–Pandžić",
  classla: "CLASSLA",
  stanza: "Stanza",
};
const FALLBACK_COLORS = ["#7fe0ff", "#ffb86b", "#d28bff", "#ff8fa8", "#8f9bff", "#9be37a", "#f7fdc6", "#b3aed2"];
const MODEL_COLORS = new Proxy(
  { pystemmer: "#c4ffe6", milosevic: "#ff5b42", ljubesic_pandzic: "#c1ff72", classla: "#ff3483", stanza: "#bea1f7" },
  {
    get(target, key) {
      if (typeof key !== "string" || key in target) return target[key];
      let sum = 0;
      for (const ch of key) sum += ch.codePointAt(0);
      return FALLBACK_COLORS[sum % FALLBACK_COLORS.length];
    },
  },
);
const POS_LABELS = { N: "Imenice", V: "Glagoli", A: "Pridevi", P: "Zamenice" };
const STATUS_LABELS = { pending: "u redu", running: "u toku", completed: "završen", failed: "neuspeo" };
const CATEGORY_LABELS = {
  unchanged_word: "reč nije menjana",
  over_stemming: "preterano skraćivanje",
  under_stemming: "ostao sufiks",
  divergent_ending: "pogrešan završetak",
  unrelated: "nepovezan stem",
  unchanged_form: "lema = oblik reči",
  wrong_paradigm: "pogrešna paradigma / homonim",
  unrelated_lemma: "druga reč",
};

const MIN_SECONDS_FOR_CPU = 2;

const state = {
  experiments: [],
  metrics: {},
  selected: new Set(),
  models: [],
  datasets: [],
  currentId: null,
  charts: {},
  loadTests: [],
  loadTestModel: "all",
  refreshTimer: null,
  expFilter: { category: "all" },
  colFilters: {},   // izabrani filteri po kolonama, za svaku tabelu posebno
};

// skraćenica za document.getElementById
const $ = (id) => document.getElementById(id);

// pravi HTML element sa atributima i decom
function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2).toLowerCase(), value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child);
  }
  return node;
}

// šalje zahtev serveru i vraća JSON, ili baca grešku ako zahtev ne uspe
async function api(path, options) {
  const response = await fetch(path, options);
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const body = await response.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch (_) {}
    throw new Error(detail);
  }
  return response.status === 204 ? null : response.json();
}

// pravi formatiranje brojeva sa zadatim brojem decimala
const numberFormat = (digits) => new Intl.NumberFormat("sr-Latn-RS", { minimumFractionDigits: digits, maximumFractionDigits: digits });
// formatira broj sa decimalama, a prazna vrednost postaje crtica
function fmt(value, digits = 1) {
  return value === null || value === undefined || Number.isNaN(value) ? "—" : numberFormat(digits).format(value);
}
// formatira broj kao ceo broj
function fmtInt(value) {
  return value === null || value === undefined ? "—" : new Intl.NumberFormat("sr-Latn-RS").format(Math.round(value));
}
// skraćuje velike brojeve za oznake na osama: hiljade sa K, milioni sa M
function fmtShort(value) {
  const abs = Math.abs(value);
  const trim = (n) => String(Math.round(n * 10) / 10).replace(".", ",");
  if (abs >= 1e6) return `${trim(value / 1e6)}M`;
  if (abs >= 1e3) return `${trim(value / 1e3)}K`;
  return String(value);
}
// oznaka za logaritamsku osu: prikazuje samo vrednosti 1, 2 i 5 (po dekadi) da se oznake ne preklapaju
function fmtLogTick(value) {
  const lead = Math.round(value / 10 ** Math.floor(Math.log10(value) + 1e-9));
  return [1, 2, 5].includes(lead) ? fmtShort(value) : "";
}
// formatira kašnjenje u milisekundama
function fmtLatency(ms) {
  if (ms === null || ms === undefined) return { value: "—", unit: "" };
  if (ms < 0.1) return { value: fmt(ms * 1000, 1), unit: "µs" };
  if (ms < 1000) return { value: fmt(ms, ms < 10 ? 2 : 0), unit: "ms" };
  return { value: fmt(ms / 1000, 2), unit: "s" };
}
// formatira memoriju u megabajtima
function fmtMb(mb) {
  if (mb === null || mb === undefined) return "—";
  return mb < 1 ? "< 1" : fmtInt(mb);
}
// formatira trajanje iz sekundi u čitljiv tekst
function fmtDuration(seconds) {
  if (seconds === null || seconds === undefined) return "—";
  if (seconds < 1) return `${fmt(seconds * 1000, 0)} ms`;
  if (seconds < 60) return `${fmt(seconds, 1)} s`;
  const minutes = Math.floor(seconds / 60);
  return `${minutes} min ${Math.round(seconds - minutes * 60)} s`;
}
// formatira vreme iz ISO zapisa u lokalni datum i sat
function fmtTime(iso) {
  return iso ? new Date(iso + (iso.endsWith("Z") ? "" : "Z")).toLocaleString("sr-Latn-RS") : "—";
}

// pravi oznaku modela sa njegovom bojom
function modelTag(name) {
  return h("span", { class: "model-tag" }, h("i", { style: `color:${MODEL_COLORS[name] || "#888"}` }), MODEL_LABELS[name] || name);
}
// pravi oznaku statusa eksperimenta, sa trakom napretka ako se izvršava
function statusPill(experiment) {
  const pill = h("span", { class: `pill ${experiment.status}`, text: STATUS_LABELS[experiment.status] || experiment.status });
  if (experiment.status !== "running") return pill;
  return h("span", {}, pill, h("span", { class: "progress" }, h("span", { style: `width:${experiment.progress || 0}%` })), ` ${fmt(experiment.progress || 0, 0)}%`);
}

// crta grafikon i pre toga uništava stari sa istim ključem
function drawChart(key, canvas, config) {
  if (state.charts[key]) state.charts[key].destroy();
  state.charts[key] = new Chart(canvas, config);
}
// uništava sve grafikone čiji ključ počinje zadatim prefiksom
function destroyCharts(prefix) {
  for (const key of Object.keys(state.charts)) {
    if (key.startsWith(prefix)) {
      state.charts[key].destroy();
      delete state.charts[key];
    }
  }
}

Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
Chart.defaults.font.size = 12;   // veličina "tekst", kao u ostatku stranice
Chart.defaults.color = "#c3bfdf";
Chart.defaults.borderColor = "rgba(255, 255, 255, 0.1)";
Chart.defaults.maintainAspectRatio = false;
Chart.defaults.layout.padding = { top: 6, right: 14, bottom: 6, left: 6 };   // razmak od ivice platna
Chart.defaults.plugins.legend.labels.padding = 18;   // razmak između stavki legende
Chart.defaults.plugins.legend.labels.boxWidth = 14;
Chart.defaults.scale.title.padding = 12;   // razmak naziva ose od oznaka
Chart.defaults.scale.ticks.padding = 8;

// pravi okvir sa canvas elementom za grafikon
const chartBox = (canvasId, tall) => h("div", { class: `chart-box${tall ? " tall" : ""}` }, h("canvas", { id: canvasId }));

// prikazuje izabrani tab i crta njegov sadržaj
function showTab(name) {
  for (const tab of document.querySelectorAll(".tab")) tab.classList.toggle("active", tab.dataset.tab === name);
  for (const view of document.querySelectorAll(".view")) view.classList.toggle("active", view.id === `view-${name}`);
  if (name === "detail" && state.currentId) renderDetail(state.currentId);
  if (name === "compare") renderCompare();
  if (name === "loadtests") renderLoadTests();
  if (name === "models") renderModels();
}
$("tabs").addEventListener("click", (event) => {
  const tab = event.target.closest(".tab");
  if (tab) showTab(tab.dataset.tab);
});

// proverava stanje servera i ispisuje ga u zaglavlju
async function pollHealth() {
  const box = $("health");
  try {
    const health = await api("/api/health");
    box.className = "health up";
    $("health-text").textContent = `${health.app} ${health.version}`;
  } catch (_) {
    box.className = "health down";
    $("health-text").textContent = "server nedostupan";
  }
}

// učitava liste modela i dataseta sa servera
async function loadReferenceData() {
  const [models, datasets] = await Promise.all([api("/api/models/details"), api("/api/datasets")]);
  state.models = models;
  state.datasets = datasets;
  for (const m of models) {
    if (m.label) MODEL_LABELS[m.name] = m.label;
    if (m.color) MODEL_COLORS[m.name] = m.color;
  }

  const modelSelect = $("new-model");
  modelSelect.replaceChildren(...models.map((m) => h("option", { value: m.name, text: `${MODEL_LABELS[m.name] || m.name} (${m.tasks.join(", ")})` })));
  const datasetSelect = $("new-dataset");
  datasetSelect.replaceChildren(...datasets.map((d) => h("option", { value: d.name, text: d.name })));
  updateNewHint();
}

// ispisuje napomenu uz formu za novi eksperiment
function updateNewHint() {
  const dataset = state.datasets.find((d) => d.name === $("new-dataset").value);
  const model = state.models.find((m) => m.name === $("new-model").value);
  if (!dataset || !model) return;
  const parts = [];
  parts.push(dataset.has_gold_standard ? "Dataset ima gold standard: biće izračunata tačnost i beležene greške." : "Dataset nema gold standard: biće izmerene samo brzina i potrošnja resursa.");
  parts.push(`Veličina fajla: ${fmt(dataset.bytes / 1024, dataset.bytes > 1e6 ? 0 : 1)} KB.`);
  if (model.load_memory_mb !== null) parts.push(`Model zauzima ~${fmtInt(model.load_memory_mb)} MB.`);
  $("new-hint").textContent = parts.join(" ");
  $("new-hint").classList.remove("error");
}

$("new-model").addEventListener("change", updateNewHint);
$("new-dataset").addEventListener("change", updateNewHint);

$("new-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const model = $("new-model").value;
  const dataset = $("new-dataset").value;
  const name = $("new-name").value.trim() || `${MODEL_LABELS[model] || model} / ${dataset}`;
  try {
    const experiment = await api("/api/experiments", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, model_name: model, dataset_name: dataset }),
    });
    await api(`/api/experiments/${experiment.id}/run`, { method: "POST" });
    $("new-name").value = "";
    await loadExperiments();
  } catch (error) {
    $("new-hint").textContent = error.message;
    $("new-hint").style.color = "var(--bad)";
  }
});

// učitava eksperimente i metrike završenih i osvežava tabelu
async function loadExperiments() {
  state.experiments = await api("/api/experiments?sort=created_at&order=desc");
  const missing = state.experiments.filter((e) => e.status === "completed" && !state.metrics[e.id]);
  await Promise.all(missing.map(async (e) => { state.metrics[e.id] = await api(`/api/experiments/${e.id}/metrics`); }));
  for (const id of [...state.selected]) if (!state.experiments.some((e) => e.id === id)) state.selected.delete(id);
  renderExperimentTable();
  scheduleRefresh();
}

const CATEGORY_LABELS_EXP = {
  accuracy: "Tačnost (gold standard)",
  speed: "Brzina i resursi",
  repeat: "Ponovljena merenja brzine",
};

// određuje kategoriju eksperimenta: tačnost, brzina ili ponovljeno merenje brzine
function experimentCategory(e) {
  if (e.name.startsWith("speed repeat")) return "repeat";
  const dataset = state.datasets.find((d) => d.name === e.dataset_name);
  return dataset && dataset.has_gold_standard ? "accuracy" : "speed";
}

// proverava da li eksperiment prolazi filter kategorije; ponovljena merenja brzine se u tabeli ne prikazuju
function matchesCategory(e, category) {
  const own = experimentCategory(e);
  if (own === "repeat") return false;
  return category === "all" || own === category;
}

// crta dugmad za filter iznad tabele: kategorije sa brojevima
function renderExperimentFilters() {
  const f = state.expFilter;
  const categories = [
    ["all", "Sva merenja"],
    ["accuracy", "Tačnost"],
    ["speed", "Brzina i resursi"],
  ];
  $("exp-filters").replaceChildren(
    h("div", { class: "seg-row" }, categories.map(([key, label]) => h("button", {
      class: `seg${f.category === key ? " on" : ""}`,
      text: `${label} (${state.experiments.filter((e) => matchesCategory(e, key)).length})`,
      onclick: () => { f.category = key; renderExperimentTable(); },
    }))),
  );
}

// crta tabelu eksperimenata po izabranom filteru, grupisanu po kategoriji i datasetu
function renderExperimentTable() {
  const f = state.expFilter;
  renderExperimentFilters();
  const order = ["accuracy", "speed", "repeat"];
  const modelOrder = Object.keys(MODEL_LABELS);
  const shown = state.experiments
    .filter((e) => matchesCategory(e, f.category))
    .sort((a, b) => order.indexOf(experimentCategory(a)) - order.indexOf(experimentCategory(b))
      || a.dataset_name.localeCompare(b.dataset_name)
      || modelOrder.indexOf(a.model_name) - modelOrder.indexOf(b.model_name)
      || a.name.localeCompare(b.name, "sr", { numeric: true }));
  $("exp-empty").hidden = state.experiments.length > 0;
  $("exp-none").hidden = state.experiments.length === 0 || shown.length > 0;
  const rows = [];
  let lastGroup = null;
  for (const e of shown) {
    const group = `${experimentCategory(e)}|${e.dataset_name}`;
    if (group !== lastGroup) {
      lastGroup = group;
      const count = shown.filter((x) => `${experimentCategory(x)}|${x.dataset_name}` === group).length;
      rows.push(h("tr", { class: "group-row" }, h("td", { colspan: 10, text: `(${count})  ${CATEGORY_LABELS_EXP[experimentCategory(e)]} · ${e.dataset_name}` })));
    }
    rows.push(experimentRow(e));
  }
  $("exp-body").replaceChildren(...rows);
  updateSelectionUi();
}

// pravi jedan red tabele za dati eksperiment
function experimentRow(e) {
  const m = state.metrics[e.id];
  const busy = e.status === "running" || e.status === "pending";
  return h(
    "tr",
    {},
    h("td", { class: "check" }, h("input", {
      type: "checkbox",
      checked: state.selected.has(e.id),
      disabled: e.status !== "completed",
      "aria-label": "Izaberi za poređenje",
      onchange: (event) => {
        event.target.checked ? state.selected.add(e.id) : state.selected.delete(e.id);
        updateSelectionUi();
      },
    })),
    h("td", {}, h("button", { class: "link", text: e.name, onclick: () => openDetail(e.id) })),
    h("td", {}, modelTag(e.model_name)),
    h("td", { class: "mono", text: e.dataset_name }),
    h("td", {}, statusPill(e)),
    h("td", { class: "num", "data-v": m ? m.accuracy.overall : null, text: m && m.accuracy.overall !== null ? `${fmt(m.accuracy.overall, 1)}%` : "—" }),
    h("td", { class: "num", "data-v": m ? m.throughput.tokens_per_second : null, text: m ? fmtInt(m.throughput.tokens_per_second) : "—" }),
    h("td", { class: "num", "data-v": e.tokens_processed || e.dataset_size, text: fmtInt(e.tokens_processed || e.dataset_size) }),
    h("td", { class: "num", "data-v": e.duration_seconds, text: fmtDuration(e.duration_seconds) }),
    h("td", {}, h("div", { class: "actions" },
      h("button", { class: "link", text: "Detalji", onclick: () => openDetail(e.id) }),
      h("button", { class: "link", text: "Ponovi", disabled: busy, onclick: () => rerun(e.id) }),
      h("button", { class: "link danger", text: "Obriši", disabled: busy, onclick: () => remove(e) }),
    )),
  );
}

// uključuje ili isključuje dugme za poređenje prema broju izabranih
function updateSelectionUi() {
  const count = state.selected.size;
  $("compare-btn").disabled = count < 2;
  $("selection-hint").textContent = count < 2 ? "Označi dva ili više završenih za poređenje." : `Izabrano: ${count}`;
}
$("compare-btn").addEventListener("click", () => showTab("compare"));

// ponovo pokreće eksperiment
async function rerun(id) {
  try {
    delete state.metrics[id];
    await api(`/api/experiments/${id}/run`, { method: "POST" });
    await loadExperiments();
  } catch (error) { alert(error.message); }
}

// briše eksperiment nakon potvrde
async function remove(experiment) {
  if (!confirm(`Obrisati eksperiment „${experiment.name}“ i sve njegove rezultate?`)) return;
  try {
    await api(`/api/experiments/${experiment.id}`, { method: "DELETE" });
    delete state.metrics[experiment.id];
    state.selected.delete(experiment.id);
    if (state.currentId === experiment.id) { state.currentId = null; $("tab-detail").hidden = true; }
    await loadExperiments();
  } catch (error) { alert(error.message); }
}

// zakazuje osvežavanje dok neki eksperiment još radi
function scheduleRefresh() {
  clearTimeout(state.refreshTimer);
  const busy = state.experiments.some((e) => e.status === "running" || e.status === "pending");
  if (!busy) return;
  state.refreshTimer = setTimeout(async () => {
    await loadExperiments();
    if (document.getElementById("view-detail").classList.contains("active") && state.currentId) renderDetail(state.currentId);
  }, 1500);
}

// otvara tab sa detaljima izabranog eksperimenta
function openDetail(id) {
  state.currentId = id;
  $("tab-detail").hidden = false;
  showTab("detail");
}

// formatira Paice indeks, a male vrednosti piše u naučnom zapisu
function fmtIndex(value) {
  if (value === null || value === undefined) return "—";
  if (value === 0) return "0";
  if (value >= 0.01) return fmt(value, 3);
  const [mantissa, exponent] = value.toExponential(1).split("e-");
  return `${mantissa.replace(".", ",")}·10⁻${[...exponent].map((d) => "⁰¹²³⁴⁵⁶⁷⁸⁹"[d]).join("")}`;
}

// pravi podnaslov kartice tačnosti sa intervalom poverenja
function accuracySub(accuracy) {
  const ci = accuracy.overall_ci;
  return ci ? `prema gold standardu; 95% interval ${fmt(ci[0], 1)}–${fmt(ci[1], 1)}` : "prema gold standardu";
}

// pravi karticu sa naslovom, vrednošću i jedinicom
function card(label, value, unit, sub) {
  return h("div", { class: "card" },
    h("div", { class: "label", text: label }),
    h("div", { class: "value" }, value, unit ? h("small", { text: unit }) : null),
    sub ? h("div", { class: "sub", text: sub }) : null);
}

// crta ceo tab sa detaljima eksperimenta
async function renderDetail(id) {
  const root = $("detail-root");
  let experiment, metrics;
  try {
    [experiment, metrics] = await Promise.all([api(`/api/experiments/${id}`), api(`/api/experiments/${id}/metrics`)]);
  } catch (error) {
    root.replaceChildren(h("div", { class: "banner bad", text: error.message }));
    return;
  }
  destroyCharts("detail-");

  const latency = fmtLatency(metrics.latency.per_token_avg_ms);
  const batch = fmtLatency(metrics.latency.p95_ms);
  const done = experiment.status === "completed";
  const cpuReliable = (experiment.duration_seconds || 0) >= MIN_SECONDS_FOR_CPU;

  const header = h("div", {},
    h("button", { class: "link back", text: "← Svi eksperimenti", onclick: () => showTab("experiments") }),
    h("div", { class: "detail-head" },
      h("div", {},
        h("h1", { text: experiment.name }),
        h("div", { class: "detail-meta" },
          modelTag(experiment.model_name),
          h("span", { text: `verzija ${experiment.model_version || "—"}` }),
          h("span", {}, "dataset ", h("code", { text: experiment.dataset_name })),
          h("span", { text: `pokrenut ${fmtTime(experiment.started_at)}` }),
          h("span", { class: "mono", text: experiment.id }),
        ),
      ),
      statusPill(experiment),
    ),
  );

  const banners = [];
  if (experiment.status === "failed") banners.push(h("div", { class: "banner bad", text: `Eksperiment nije uspeo: ${experiment.notes}` }));
  if (experiment.status === "running" || experiment.status === "pending") {
    banners.push(h("div", { class: "banner info", text: experiment.status === "pending" ? "Eksperiment čeka u redu." : `U toku: ${fmt(experiment.progress || 0, 1)}% dataseta, ${fmtInt(experiment.tokens_processed)} tokena obrađeno.` }));
  }

  const cards = h("div", { class: "cards" },
    card("Tačnost", metrics.accuracy.overall !== null ? fmt(metrics.accuracy.overall, 1) : "—", metrics.accuracy.overall !== null ? "%" : "", metrics.accuracy.overall === null ? "nema gold standarda" : accuracySub(metrics.accuracy)),
    metrics.conflation.under_stemming_index !== null ? card("Under-stemming (UI)", fmtIndex(metrics.conflation.under_stemming_index), "", "razdvojeni oblici iste reči (0 = savršeno)") : null,
    metrics.conflation.over_stemming_index !== null ? card("Over-stemming (OI)", fmtIndex(metrics.conflation.over_stemming_index), "", "spojene različite reči (0 = savršeno)") : null,
    card("Propusnost", fmtInt(metrics.throughput.tokens_per_second), "tokena/s"),
    card("Latencija po tokenu", latency.value, latency.unit, "prosek, samo vreme modela"),
    card("Latencija paketa (p95)", batch.value, batch.unit, metrics.latency.batch_tokens_avg ? `~${fmtInt(metrics.latency.batch_tokens_avg)} tokena po paketu` : ""),
    cpuReliable
      ? card("CPU", fmt(metrics.resources.cpu_avg_percent, 0), "%", "sistemski prosek tokom rada")
      : card("CPU", "—", "", "prekratko za merenje (< 2 s)"),
    card("Memorija modela", fmtMb(metrics.resources.model_memory_mb), "MB", `proces: ${fmtInt(metrics.resources.memory_avg_mb)} MB`),
  );

  root.replaceChildren(header, ...banners, cards);
  if (!done) return;

  const [analysis, errors, system, parameters] = await Promise.all([
    api(`/api/experiments/${id}/errors/analysis`),
    api(`/api/experiments/${id}/errors`),
    api(`/api/experiments/${id}/system-metrics`),
    api(`/api/experiments/${id}/parameters`),
  ]);
  if (state.currentId !== id) return;

  const posPanel = h("div", { class: "panel" }, h("h2", { text: "Tačnost po vrstama reči" }));
  const byPos = metrics.accuracy.by_pos;
  if (Object.keys(byPos).length) {
    posPanel.append(chartBox("detail-pos"), h("p", { class: "chart-note", text: `Ocenjeno ${analysis.scored_words} reči iz gold standarda.` }));
  } else {
    posPanel.append(h("p", { class: "empty", text: "Za ovaj dataset ne postoji gold standard, pa se tačnost ne računa." }));
  }

  const resourcePanel = h("div", { class: "panel" }, h("h2", { text: "Resursi tokom eksperimenta" }));
  if (system.length >= 2) resourcePanel.append(chartBox("detail-res"), h("p", { class: "chart-note", text: `${system.length} uzoraka, jedan u sekundi.` }));
  else resourcePanel.append(h("p", { class: "empty", text: "Eksperiment je trajao kraće od jedne sekunde — za grafik nema dovoljno uzoraka (CPU vrednost jednog uzorka nije pouzdana)." }));

  root.append(h("div", { class: "grid-2" }, posPanel, resourcePanel), renderErrorPanel(analysis, errors), renderParameters(parameters, experiment.id));

  if (Object.keys(byPos).length) {
    const labels = ["N", "V", "A", "P"].filter((p) => p in byPos);
    drawChart("detail-pos", $("detail-pos"), {
      type: "bar",
      data: { labels: labels.map((p) => POS_LABELS[p] || p), datasets: [{ data: labels.map((p) => byPos[p]), backgroundColor: MODEL_COLORS[experiment.model_name] || "#f7fdc6", borderRadius: 3 }] },
      options: { scales: { x: { title: { display: true, text: "Vrsta reči" } }, y: { min: 0, max: 100, ticks: { callback: (v) => `${v}%` }, title: { display: true, text: "Tačnost (%)" } } }, plugins: { legend: { display: false } } },
    });
  }
  if (system.length >= 2) {
    const t0 = new Date(system[0].timestamp).getTime();
    drawChart("detail-res", $("detail-res"), {
      type: "line",
      data: {
        labels: system.map((s) => `${Math.round((new Date(s.timestamp).getTime() - t0) / 1000)} s`),
        datasets: [
          { label: "CPU (%)", data: system.map((s) => s.cpu_percent), borderColor: "#f7fdc6", backgroundColor: "#f7fdc622", fill: true, tension: 0.25, pointRadius: 0, yAxisID: "cpu" },
          { label: "RAM procesa (MB)", data: system.map((s) => s.memory_mb), borderColor: "#8f9bff", tension: 0.25, pointRadius: 0, yAxisID: "ram" },
        ],
      },
      options: {
        interaction: { mode: "index", intersect: false },
        scales: {
          cpu: { position: "left", min: 0, max: 100, title: { display: true, text: "CPU %" } },
          ram: { position: "right", beginAtZero: false, grid: { drawOnChartArea: false }, title: { display: true, text: "MB" } },
          x: { ticks: { maxTicksLimit: 10 }, title: { display: true, text: "Proteklo vreme" } },
        },
      },
    });
  }
}

// crta panel sa analizom grešaka i tabelom sa pretragom
function renderErrorPanel(analysis, errors) {
  const panel = h("div", { class: "panel error-block" }, h("h2", { text: "Analiza grešaka" }));
  if (!analysis.scored_words) {
    panel.append(h("p", { class: "empty", text: "Nema gold standarda za ovaj dataset, pa nema ni analize grešaka." }));
    return panel;
  }
  if (!errors.length) {
    panel.append(h("p", { class: "empty", text: `Nema grešaka na ${analysis.scored_words} ocenjenih reči.` }));
    return panel;
  }

  const total = errors.length;
  const cats = Object.entries(analysis.categories);
  const max = Math.max(...cats.map(([, n]) => n));
  panel.append(
    h("p", { class: "hint", text: `${total} grešaka na ${analysis.scored_words} ocenjenih reči. Kategorija se određuje poređenjem predviđenog i očekivanog oblika.` }),
    h("ul", { class: "cat-list" }, cats.map(([category, count]) =>
      h("li", {}, h("span", { text: CATEGORY_LABELS[category] || category }), h("span", { class: "cat-bar" }, h("span", { style: `width:${(100 * count) / max}%` })), h("span", { class: "mono", text: count })))),
  );

  // pravi red sa listom sufiksa i njihovim brojem
  const suffixLine = (title, map) => Object.keys(map).length
    ? h("p", {}, `${title} `, ...Object.entries(map).map(([suffix, n]) => h("code", { text: `-${suffix || "∅"} ×${n}` })))
    : null;
  panel.append(h("div", { class: "suffixes" },
    suffixLine("Sufiksi koje je stemer ostavio:", analysis.leftover_suffixes),
    suffixLine("Sufiksi koje je stemer odsekao previše:", analysis.removed_suffixes)));

  const tbody = h("tbody");
  // filtrira greške po upisanom tekstu i ponovo crta redove tabele
  const draw = (filter) => {
    const needle = filter.trim().toLowerCase();
    tbody.replaceChildren(...errors
      .filter((e) => !needle || [e.word, e.predicted, e.expected, e.pos, CATEGORY_LABELS[e.category]].some((v) => (v || "").toLowerCase().includes(needle)))
      .map((e) => h("tr", {},
        h("td", { text: e.word }),
        h("td", {}, h("span", { class: "tag", text: e.pos })),
        h("td", { class: "mono", text: e.predicted ?? "—" }),
        h("td", { class: "mono", text: e.expected ?? "—" }),
        h("td", { text: e.error_type === "stem_error" ? "stem" : "lema" }),
        h("td", { text: CATEGORY_LABELS[e.category] || e.category }))));
  };
  draw("");
  panel.append(
    h("div", { class: "search" }, h("input", { type: "text", placeholder: "Pretraži greške…", "aria-label": "Pretraži greške", oninput: (event) => draw(event.target.value) })),
    h("div", { class: "table-scroll" }, h("table", {}, h("thead", {}, h("tr", {}, ["Reč", "POS", "Predviđeno", "Očekivano", "Zadatak", "Kategorija"].map((t) => h("th", { text: t })))), tbody)),
  );
  return panel;
}

// crta panel sa parametrima za ponovljivost eksperimenta
function renderParameters(parameters, experimentId) {
  const dataset = parameters.dataset || {};
  return h("div", { class: "panel" },
    h("h2", { text: "Reproduktibilnost" }),
    h("p", { class: "hint", text: `SHA-256 dataseta: ${(dataset.run_sha256 || dataset.sha256 || "—").slice(0, 16)}… · fragmenti od ${fmtInt(parameters.chunk_chars)} karaktera · Python ${parameters.environment?.python_version || "—"} · ${parameters.environment?.os || ""}` }),
    h("p", { class: "hint", text: `Isti eksperiment se proverava komandom: python scripts/run_experiment.py --reproduce ${experimentId}` }),
    h("details", {}, h("summary", { text: "Kompletan otisak okruženja (JSON)" }), h("pre", { text: JSON.stringify(parameters, null, 2) })),
  );
}

// računa ose i vrednosti za radar grafikon poređenja
function radarAxes(rows, includeCpu) {
  const maxSpeed = Math.max(...rows.map((r) => r.throughput_tokens_per_second || 1), 2);
  const maxModelMemory = Math.max(...rows.map((r) => r.model_memory_mb || 0), 1);
  const axes = [
    ["Tačnost", (r) => (r.accuracy_overall ?? 0) / 100],
    ["Brzina (log)", (r) => Math.log10(Math.max(r.throughput_tokens_per_second || 1, 1)) / Math.log10(maxSpeed)],
  ];
  if (includeCpu) axes.push(["Štednja CPU-a", (r) => 1 - Math.min((r.cpu_avg_percent || 0) / 100, 1)]);
  axes.push(["Štednja memorije", (r) => 1 - (r.model_memory_mb || 0) / maxModelMemory]);
  return { labels: axes.map(([label]) => label), values: rows.map((r) => axes.map(([, fn]) => fn(r))) };
}

// crta tab za poređenje izabranih eksperimenata
async function renderCompare() {
  const root = $("compare-root");
  destroyCharts("cmp-");
  const ids = [...state.selected].filter((id) => state.experiments.some((e) => e.id === id && e.status === "completed"));
  const nodes = [];

  if (ids.length >= 2) {
    let comparison, metricsList;
    try {
      [comparison, ...metricsList] = await Promise.all([
        api("/api/compare", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ experiment_ids: ids }) }),
        ...ids.map((id) => api(`/api/experiments/${id}/metrics`)),
      ]);
    } catch (error) {
      root.replaceChildren(h("div", { class: "banner bad", text: error.message }));
      return;
    }
    const rows = comparison.comparison;
    const experimentById = Object.fromEntries(state.experiments.map((e) => [e.id, e]));
    // pravi oznake za najtačniji i najbrži eksperiment
    const winnerTag = (row) => [
      row.experiment_id === comparison.winner_accuracy ? h("span", { class: "tag", text: " najtačniji" }) : null,
      row.experiment_id === comparison.winner_speed ? h("span", { class: "tag", text: " najbrži" }) : null,
    ];
    const cpuReliable = rows.every((r) => (experimentById[r.experiment_id]?.duration_seconds || 0) >= MIN_SECONDS_FOR_CPU);
    const sameGold = new Set(rows.map((r) => experimentById[r.experiment_id]?.dataset_name)).size === 1;

    nodes.push(h("div", { class: "panel" },
      h("h2", { text: "Poređenje izabranih eksperimenata" }),
      sameGold ? null : h("p", { class: "hint", text: "Eksperimenti su rađeni na različitim datasetovima — poređenje tačnosti nije potpuno pošteno." }),
      h("div", { class: "table-scroll" }, h("table", {},
        h("thead", {}, h("tr", {}, ["Eksperiment", "Model", "Dataset", "Tačnost", "UI", "OI", "Tokena/s", "Latencija/token", "CPU", "Memorija modela"].map((t, i) => h("th", { class: i > 2 ? "num" : "", text: t })))),
        h("tbody", {}, rows.map((r) => {
          const lat = fmtLatency(r.latency_per_token_ms);
          return h("tr", {},
            h("td", {}, r.name, ...winnerTag(r)),
            h("td", {}, modelTag(r.model)),
            h("td", { class: "mono", text: experimentById[r.experiment_id]?.dataset_name || "" }),
            h("td", { class: "num", "data-v": r.accuracy_overall, text: r.accuracy_overall !== null ? `${fmt(r.accuracy_overall, 1)}%` : "—" }),
            h("td", { class: "num", "data-v": r.under_stemming_index, text: fmtIndex(r.under_stemming_index) }),
            h("td", { class: "num", "data-v": r.over_stemming_index, text: fmtIndex(r.over_stemming_index) }),
            h("td", { class: "num", "data-v": r.throughput_tokens_per_second, text: fmtInt(r.throughput_tokens_per_second) }),
            h("td", { class: "num", "data-v": r.latency_per_token_ms, text: `${lat.value} ${lat.unit}` }),
            h("td", { class: "num", "data-v": (experimentById[r.experiment_id]?.duration_seconds || 0) >= MIN_SECONDS_FOR_CPU ? r.cpu_avg_percent : null, text: r.cpu_avg_percent !== null && (experimentById[r.experiment_id]?.duration_seconds || 0) >= MIN_SECONDS_FOR_CPU ? `${fmt(r.cpu_avg_percent, 0)}%` : "—" }),
            h("td", { class: "num", "data-v": r.model_memory_mb, text: r.model_memory_mb !== null ? `${fmtMb(r.model_memory_mb)} MB` : "—" }));
        })))),
    ));

    nodes.push(h("div", { class: "grid-2" },
      h("div", { class: "panel" }, h("h2", { text: "Tačnost po vrstama reči" }), chartBox("cmp-pos")),
      h("div", { class: "panel" }, h("h2", { text: "Propusnost" }), chartBox("cmp-speed"))));
    nodes.push(h("div", { class: "panel" },
      h("h2", { text: "Profil modela" }),
      h("p", { class: "hint", text: cpuReliable
        ? "Ilustrativna normalizacija na 0–1 unutar izabranih eksperimenata: brzina je logaritamska, štednja CPU-a i memorije je obrnuta vrednost potrošnje."
        : "Ilustrativna normalizacija na 0–1 unutar izabranih eksperimenata (brzina je logaritamska, štednja memorije je obrnuta vrednost potrošnje). Osa CPU-a je izostavljena jer je bar jedan eksperiment trajao kraće od 2 s, pa CPU nije pouzdano izmeren." }),
      chartBox("cmp-radar", true)));
    root.replaceChildren(...nodes, scalingPanel());

    // pravi naziv serije za grafikon od modela i dataseta
    const label = (r) => `${MODEL_LABELS[r.model] || r.model} · ${experimentById[r.experiment_id]?.dataset_name}`;
    const posKeys = ["N", "V", "A", "P"].filter((p) => metricsList.some((m) => p in m.accuracy.by_pos));
    if (posKeys.length) {
      drawChart("cmp-pos", $("cmp-pos"), {
        type: "bar",
        data: { labels: posKeys.map((p) => POS_LABELS[p]), datasets: rows.map((r, i) => ({ label: label(r), data: posKeys.map((p) => metricsList[i].accuracy.by_pos[p] ?? null), backgroundColor: MODEL_COLORS[r.model], borderRadius: 3 })) },
        options: { scales: { x: { title: { display: true, text: "Vrsta reči" } }, y: { min: 0, max: 100, ticks: { callback: (v) => `${v}%` }, title: { display: true, text: "Tačnost (%)" } } } },
      });
    }
    drawChart("cmp-speed", $("cmp-speed"), {
      type: "bar",
      data: { labels: rows.map(label), datasets: [{ data: rows.map((r) => r.throughput_tokens_per_second), backgroundColor: rows.map((r) => MODEL_COLORS[r.model]), borderRadius: 3 }] },
      options: { indexAxis: "y", scales: { x: { type: "logarithmic", min: 1, ticks: { callback: fmtLogTick }, title: { display: true, text: "Tokena u sekundi (log)" } }, y: { title: { display: true, text: "Eksperiment" } } }, plugins: { legend: { display: false } } },
    });
    const radar = radarAxes(rows, cpuReliable);
    drawChart("cmp-radar", $("cmp-radar"), {
      type: "radar",
      data: { labels: radar.labels, datasets: rows.map((r, i) => ({ label: label(r), data: radar.values[i], borderColor: MODEL_COLORS[r.model], backgroundColor: `${MODEL_COLORS[r.model]}22`, pointBackgroundColor: MODEL_COLORS[r.model] })) },
      options: { scales: { r: { min: 0, max: 1, ticks: { display: false } } } },
    });
  } else {
    root.replaceChildren(scalingPanel());
  }
  drawScalingChart();
}

// skuplja tačke za grafikon skaliranja po modelu
function scalingPoints() {
  const byModel = {};
  for (const e of state.experiments) {
    const m = state.metrics[e.id];
    if (e.status !== "completed" || !m || !m.throughput.tokens_per_second || (e.dataset_size || 0) < 1000) continue;
    (byModel[e.model_name] ||= []).push({ x: e.dataset_size, y: m.throughput.tokens_per_second });
  }
  for (const points of Object.values(byModel)) points.sort((a, b) => a.x - b.x);
  return byModel;
}

// pravi panel za grafikon skaliranja
function scalingPanel() {
  const points = scalingPoints();
  const panel = h("div", { class: "panel" }, h("h2", { text: "Skaliranje: propusnost prema veličini dataseta" }));
  if (!Object.keys(points).length) {
    panel.append(h("p", { class: "empty", text: "Nema završenih eksperimenata na većim datasetovima (≥ 1.000 tokena). Pokreni npr. synthetic_100k ili synthetic_1m." }));
    return panel;
  }
  panel.append(chartBox("cmp-scale", true));
  return panel;
}

// crta grafikon propusnosti u odnosu na veličinu dataseta
function drawScalingChart() {
  const canvas = $("cmp-scale");
  if (!canvas) return;
  const points = scalingPoints();
  drawChart("cmp-scale", canvas, {
    type: "scatter",
    data: { datasets: Object.entries(points).map(([model, data]) => ({ label: MODEL_LABELS[model] || model, data, showLine: true, borderColor: MODEL_COLORS[model], backgroundColor: MODEL_COLORS[model], pointRadius: 5, tension: 0 })) },
    options: {
      scales: {
        x: { type: "logarithmic", ticks: { callback: fmtLogTick }, title: { display: true, text: "Tokena u datasetu" } },
        y: { type: "logarithmic", ticks: { callback: fmtLogTick }, title: { display: true, text: "Tokena u sekundi" } },
      },
    },
  });
}

// crta tab sa rezultatima testova opterećenja
async function renderLoadTests() {
  const root = $("loadtests-root");
  destroyCharts("lt-");
  try { state.loadTests = await api("/api/loadtests"); } catch (error) { root.replaceChildren(h("div", { class: "banner bad", text: error.message })); return; }

  if (!state.loadTests.length) {
    root.replaceChildren(h("div", { class: "panel" }, h("h2", { text: "Load testovi" }),
      h("p", { class: "empty", text: "Još nema rezultata. Pokreni: python scripts/run_load_tests.py" })));
    return;
  }

  const models = [...new Set(state.loadTests.map((r) => r.model_name))];
  const shown = state.loadTestModel === "all" ? models : models.filter((m) => m === state.loadTestModel);
  const users = [...new Set(state.loadTests.map((r) => r.users))].sort((a, b) => a - b);
  const sample = state.loadTests[0];

  const filter = h("div", { class: "seg-row" }, ["all", ...models].map((m) =>
    h("button", { class: `seg${state.loadTestModel === m ? " on" : ""}`, text: m === "all" ? "Svi modeli" : MODEL_LABELS[m] || m, onclick: () => { state.loadTestModel = m; renderLoadTests(); } })));

  root.replaceChildren(
    h("div", { class: "panel" }, h("div", { class: "panel-head" }, h("h2", { text: "Load testovi" }), filter),
      h("p", { class: "hint", text: `Jedan uvicorn proces, zahtev od ~${sample.payload_tokens} tokena, ${sample.duration_seconds} s po merenju, simulirani korisnici čekaju 0,1–0,5 s između zahteva.` })),
    h("div", { class: "grid-2" },
      h("div", { class: "panel" }, h("h2", { text: "Medijana vremena odgovora" }), chartBox("lt-median")),
      h("div", { class: "panel" }, h("h2", { text: "p95 vreme odgovora" }), chartBox("lt-p95"))),
    h("div", { class: "grid-2" },
      h("div", { class: "panel" }, h("h2", { text: "Propusnost servera" }), chartBox("lt-rps")),
      h("div", { class: "panel" }, h("h2", { text: "Stopa grešaka" }), chartBox("lt-fail"))),
    h("div", { class: "panel" }, h("h2", { text: "Sva merenja" }),
      h("div", { class: "table-scroll" }, h("table", {},
        h("thead", {}, h("tr", {}, ["Model", "Korisnika", "Zahteva", "RPS", "Medijana", "p95", "p99", "Greške", "CPU", "RAM"].map((t, i) => h("th", { class: i ? "num" : "", text: t })))),
        h("tbody", {}, state.loadTests.filter((r) => shown.includes(r.model_name)).map((r) => h("tr", {},
          h("td", {}, modelTag(r.model_name)),
          h("td", { class: "num", "data-v": r.users, text: r.users }),
          h("td", { class: "num", "data-v": r.requests, text: fmtInt(r.requests) }),
          h("td", { class: "num", "data-v": r.rps, text: fmt(r.rps, 1) }),
          h("td", { class: "num", "data-v": r.median_ms, text: `${fmtInt(r.median_ms)} ms` }),
          h("td", { class: "num", "data-v": r.p95_ms, text: `${fmtInt(r.p95_ms)} ms` }),
          h("td", { class: "num", "data-v": r.p99_ms, text: `${fmtInt(r.p99_ms)} ms` }),
          h("td", { class: "num", "data-v": r.failure_rate, text: `${fmt(r.failure_rate, 1)}%` }),
          h("td", { class: "num", "data-v": r.cpu_avg_percent, text: r.cpu_avg_percent !== null ? `${fmt(r.cpu_avg_percent, 0)}%` : "—" }),
          h("td", { class: "num", "data-v": r.memory_avg_mb, text: r.memory_avg_mb !== null ? `${fmtInt(r.memory_avg_mb)} MB` : "—" }))))))));

  // pravi nizove podataka za linijski grafikon po modelima
  const series = (field, floor = 0) => shown.map((model) => ({
    label: MODEL_LABELS[model] || model,
    data: users.map((u) => { const row = state.loadTests.find((r) => r.model_name === model && r.users === u); return row ? Math.max(row[field], floor) : null; }),
    borderColor: MODEL_COLORS[model], backgroundColor: MODEL_COLORS[model], tension: 0.2, pointRadius: 4, spanGaps: true,
  }));
  // pravi podešavanja za linijski grafikon
  const lineOptions = (yTitle, extra = {}) => ({
    scales: { x: { title: { display: true, text: "Broj istovremenih korisnika" } }, y: { ...extra, title: { display: true, text: yTitle } } },
    interaction: { mode: "index", intersect: false },
  });
  const labels = users.map(String);
  drawChart("lt-median", $("lt-median"), { type: "line", data: { labels, datasets: series("median_ms", 0.5) }, options: lineOptions("Medijana vremena odgovora (ms, log)", { type: "logarithmic", ticks: { callback: fmtLogTick } }) });
  drawChart("lt-p95", $("lt-p95"), { type: "line", data: { labels, datasets: series("p95_ms", 0.5) }, options: lineOptions("P95 vreme odgovora (ms, log)", { type: "logarithmic", ticks: { callback: fmtLogTick } }) });
  drawChart("lt-rps", $("lt-rps"), { type: "line", data: { labels, datasets: series("rps") }, options: lineOptions("Zahteva u sekundi", { beginAtZero: true }) });
  drawChart("lt-fail", $("lt-fail"), { type: "line", data: { labels, datasets: series("failure_rate") }, options: lineOptions("Stopa grešaka (%)", { beginAtZero: true, suggestedMax: 5 }) });
}

// piše veličinu modela: memorija koju zauzima kad je učitan
function sizeLabel(name) {
  const model = state.models.find((x) => x.name === name);
  return model && model.load_memory_mb !== null && model.load_memory_mb !== undefined ? `${fmtMb(model.load_memory_mb)} MB` : "—";
}
const UPLOAD_HEADER = { "X-Morphobench-Upload": "1" };

// crta tab sa modelima i formom za dodavanje novog
async function renderModels(message) {
  const root = $("models-root");
  let data;
  try { data = await api("/api/models/admin"); } catch (error) { root.replaceChildren(h("div", { class: "banner bad", text: error.message })); return; }

  const allowed = data.upload_enabled && data.allowed_here;
  const add = h("div", { class: "panel" }, h("h2", { text: "Dodaj model" }));
  add.append(h("p", { class: "hint" }, "Preuzmi šablon, napiši jednu metodu i otpremi fajl: ",
    h("a", { href: "/api/models/templates/stemmer", text: "šablon za stemer" }), " · ",
    h("a", { href: "/api/models/templates/lemmatizer", text: "šablon za lematizator" })));
  if (allowed) {
    const file = h("input", { type: "file", id: "model-file", accept: ".py", required: true, "aria-label": "Python fajl sa modelom" });
    // prikazuje ime izabranog fajla pored dugmeta
    const fileName = h("span", { class: "file-name", text: "Nije izabran fajl" });
    // dugme za poništavanje izbora, vidljivo samo kad je fajl izabran
    const cancel = h("button", { type: "button", class: "primary", text: "Poništi", hidden: true });
    file.addEventListener("change", () => {
      fileName.textContent = file.files[0] ? file.files[0].name : "Nije izabran fajl";
      cancel.hidden = !file.files[0];
    });
    cancel.addEventListener("click", () => { file.value = ""; fileName.textContent = "Nije izabran fajl"; cancel.hidden = true; });
    const picker = h("div", { class: "file-picker" }, h("span", { class: "file-btn", text: "Izaberi fajl" }), fileName, file);
    const form = h("form", { class: "new-form", onsubmit: (event) => uploadModel(event, file) },
      h("label", { class: "grow" }, "Python fajl sa modelom", picker),
      cancel,
      h("button", { type: "submit", class: "primary", text: "Proveri i dodaj" }));
    add.append(form, h("p", { class: "hint", text: "Pažnja: otpremljeni kod izvršava se na serveru. Dodaj samo fajlove kojima veruješ." }));
  } else {
    add.append(h("div", { class: "banner info", text: data.upload_enabled
      ? "Modeli se mogu dodavati samo sa računara na kome server radi."
      : "Dodavanje kroz interfejs je isključeno (MORPHOBENCH_ALLOW_UPLOAD=0). Ukloni tu promenljivu ili je postavi na 1 i ponovo pokreni server." }));
  }
  if (message) add.append(h("div", { class: `banner${message.ok ? " good" : " bad"}`, role: "status", text: message.text }));

  const rows = data.models.map((m) => h("tr", {},
    h("td", {}, modelTag(m.name)),
    h("td", { class: "mono", text: m.name }),
    h("td", { text: m.tasks.join(", ") }),
    h("td", { text: m.version }),
    h("td", { text: sizeLabel(m.name) }),
    h("td", {}, m.origin === "uploaded" && allowed ? h("button", { class: "link danger", text: "Ukloni", onclick: () => removeModel(m.name) }) : null)));
  const list = h("div", { class: "panel" }, h("h2", { text: "Učitani modeli" }),
    h("div", { class: "table-scroll" }, h("table", { "data-nofilter": "" },
      h("thead", {}, h("tr", {}, ["Naziv", "Ključ", "Zadatak", "Verzija", "Veličina", ""].map((t) => h("th", { text: t })))),
      h("tbody", {}, rows))));

  const failed = Object.entries(data.failed);
  const problems = failed.length ? h("div", { class: "panel" }, h("h2", { text: "Nisu učitani" }),
    failed.map(([name, reason]) => h("p", {}, h("span", { class: "mono", text: name }), `: ${reason}`))) : null;
  root.replaceChildren(...[add, list, problems].filter(Boolean));
}

// šalje fajl novog modela serveru i javlja rezultat
async function uploadModel(event, input) {
  event.preventDefault();
  const file = input.files[0];
  if (!file) return;
  try {
    const result = await api("/api/models/upload", {
      method: "POST", headers: { "Content-Type": "application/json", ...UPLOAD_HEADER },
      body: JSON.stringify({ filename: file.name, source: await file.text() }),
    });
    await loadReferenceData();
    await renderModels({ ok: true, text: `Model je prošao proveru i dodat je: ${result.models.join(", ")}. Možeš ga izabrati u novom eksperimentu.` });
  } catch (error) {
    await renderModels({ ok: false, text: error.message });
  }
}

// uklanja model nakon potvrde
async function removeModel(name) {
  if (!confirm(`Ukloniti model "${name}" i njegov fajl? Završeni eksperimenti ostaju u bazi.`)) return;
  try {
    await api(`/api/models/${name}`, { method: "DELETE", headers: UPLOAD_HEADER });
    await loadReferenceData();
    await renderModels({ ok: true, text: `Model "${name}" je uklonjen.` });
  } catch (error) {
    await renderModels({ ok: false, text: error.message });
  }
}

// ---------- filteri iznad kolona tabela ----------

// jedinice koje se pišu uz vrednost klizača, prema nazivu kolone
const COLUMN_UNITS = { "Tačnost": "%", "CPU": "%", "Greške": "%", "Memorija modela": " MB", "RAM": " MB", "Trajanje": " s", "Medijana": " ms", "p95": " ms", "p99": " ms", "Latencija/token": " ms" };

// pretvara tekst ćelije u broj, ili vraća null ako to nije broj
function parseCellNumber(text) {
  const t = text.trim();
  if (!/^-?\d{1,3}(\.\d{3})*(,\d+)?\s?%?$|^-?\d+(,\d+)?\s?%?$/.test(t)) return null;
  return Number(t.replace("%", "").replace(/\./g, "").replace(",", "."));
}

// vraća broj iz ćelije: prvo iz data-v atributa, a ako ga nema iz teksta
function cellNumber(cell) {
  if (cell.dataset.v !== undefined && cell.dataset.v !== "") return Number(cell.dataset.v);
  return parseCellNumber(cell.textContent);
}

// zaokružuje broj naviše na okruglu vrednost (1, 2 ili 5 puta stepen desetke)
function niceCeil(x) {
  if (x <= 0) return 1;
  const exp = 10 ** Math.floor(Math.log10(x));
  const f = x / exp;
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * exp;
}

// piše vrednost klizača kratko (K za hiljade, M za milione)
function fmtSlider(v) {
  if (v >= 1000) return fmtShort(v);
  return String(Math.round(v * 100) / 100).replace(".", ",");
}

// dodaje red sa filterima ispod zaglavlja tabele i prati promene redova
function attachTableFilters(table) {
  if (table.dataset.filtered || table.hasAttribute("data-nofilter") || !table.tHead || !table.tBodies[0]) return;
  table.dataset.filtered = "1";
  const thead = table.tHead;
  const tbody = table.tBodies[0];
  const headers = [...thead.rows[0].cells].map((c) => c.textContent.trim());
  const key = headers.join("|");
  const saved = (state.colFilters[key] ||= {});
  let active = [];

  // prikazuje samo redove koji prolaze sve izabrane filtere
  const apply = () => {
    const rows = [...tbody.rows];
    let group = null;
    let groupVisible = false;
    const closeGroup = () => { if (group) group.hidden = !groupVisible; };
    for (const row of rows) {
      if (row.classList.contains("group-row")) { closeGroup(); group = row; groupVisible = false; continue; }
      const ok = active.every((f) => f.test(row.cells[f.index]));
      row.hidden = !ok;
      if (ok) groupVisible = true;
    }
    closeGroup();
  };

  // gradi kontrole za svaku kolonu prema vrstama vrednosti u njoj
  const build = () => {
    thead.querySelector(".filter-row")?.remove();
    const rows = [...tbody.rows].filter((r) => !r.classList.contains("group-row"));
    active = [];
    const tr = h("tr", { class: "filter-row" });
    headers.forEach((name, i) => {
      const th = h("th");
      tr.append(th);
      const cells = rows.map((r) => r.cells[i]).filter(Boolean);
      if (!name || !cells.length) return;
      const numbers = cells.map(cellNumber);
      const present = cells.filter((c, k) => numbers[k] !== null && !Number.isNaN(numbers[k]));
      const isNumeric = present.length > 0 && cells.every((c, k) => (numbers[k] !== null && !Number.isNaN(numbers[k])) || c.textContent.trim() === "—");
      if (isNumeric) {
        const values = numbers.filter((n) => n !== null && !Number.isNaN(n));
        const distinct = [...new Set(values)].sort((a, b) => a - b);
        if (distinct.length < 2) return;
        if (distinct.length <= 6 && distinct.every(Number.isInteger) && distinct[distinct.length - 1] <= 1000) {
          th.append(makeSelect(distinct.map(String), i, (cell) => String(cellNumber(cell))));
        } else {
          const max = niceCeil(Math.max(...values));
          const unit = COLUMN_UNITS[name] || "";
          const start = Math.min(Number(saved[i]) || 0, max);
          const label = h("span", { class: "filter-val" });
          const input = h("input", { type: "range", min: 0, max, step: max / 100, value: start, "aria-label": `Filter: ${name}` });
          const show = () => { label.textContent = Number(input.value) > 0 ? `≥ ${fmtSlider(Number(input.value))}${unit}` : "sve"; };
          input.addEventListener("input", () => { saved[i] = input.value; show(); apply(); });
          show();
          th.append(label, input);
          active.push({ index: i, test: (cell) => { const v = Number(saved[i]) || 0; if (v <= 0) return true; const n = cellNumber(cell); return n !== null && !Number.isNaN(n) && n >= v; } });
        }
      } else {
        const texts = cells.map((c) => c.textContent.trim());
        const distinct = [...new Set(texts)].sort((a, b) => a.localeCompare(b, "sr"));
        if (distinct.length < 2) return;
        if (distinct.length <= 8) {
          th.append(makeSelect(distinct, i, (cell) => cell.textContent.trim()));
        } else {
          const input = h("input", { type: "text", placeholder: "Traži…", "aria-label": `Filter: ${name}`, value: saved[i] || "" });
          input.addEventListener("input", () => { saved[i] = input.value; apply(); });
          th.append(input);
          active.push({ index: i, test: (cell) => { const q = (saved[i] || "").trim().toLowerCase(); return !q || cell.textContent.toLowerCase().includes(q); } });
        }
      }
    });
    thead.append(tr);
    apply();
  };

  // pravi padajuću listu sa svim vrednostima kolone
  const makeSelect = (options, i, read) => {
    if (saved[i] && !options.includes(saved[i])) saved[i] = "";
    const select = h("select", { "aria-label": `Filter: ${headers[i]}` },
      h("option", { value: "", text: "Svi" }),
      ...options.map((o) => h("option", { value: o, text: o, selected: saved[i] === o })));
    select.addEventListener("change", () => { saved[i] = select.value; apply(); });
    active.push({ index: i, test: (cell) => !saved[i] || read(cell) === saved[i] });
    return select;
  };

  build();
  let pending = false;
  // kad se redovi tabele promene, filteri se ponovo prave (jedan put po promeni)
  new MutationObserver(() => {
    if (pending) return;
    pending = true;
    queueMicrotask(() => { pending = false; build(); });
  }).observe(tbody, { childList: true });
}

// svakoj tabeli koja se pojavi na stranici dodaje filtere
new MutationObserver(() => document.querySelectorAll("table:not([data-filtered]):not([data-nofilter])").forEach(attachTableFilters))
  .observe(document.body, { childList: true, subtree: true });
document.querySelectorAll("table").forEach(attachTableFilters);

// dugme za povratak na vrh: pojavi se kad se stranica skroluje niže
const toTop = $("to-top");
window.addEventListener("scroll", () => { toTop.hidden = window.scrollY < 600; }, { passive: true });
toTop.addEventListener("click", () => window.scrollTo({ top: 0, behavior: "smooth" }));

// pokreće dashboard: učitava podatke i proverava stanje servera
(async function init() {
  pollHealth();
  setInterval(pollHealth, 10000);
  try {
    await loadReferenceData();
    await loadExperiments();
    if (location.hash === "#models") showTab("models");
  } catch (error) {
    $("new-hint").textContent = error.message;
  }
})();
