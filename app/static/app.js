// Front end: reads the inputs, calls the JSON API and draws tiles, a chart and two tables.
const eur = v => v === null ? "-" : new Intl.NumberFormat("de-DE", { maximumFractionDigits: 0 }).format(v) + " €";
const day = iso => new Date(iso + "T00:00:00").toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit" });
const INPUTS = ["opening_balance", "credit_line", "min_cash", "fx_shock_pct", "commodity_shock_pct", "delay_days"];
let chart;

function cell(tag, text, className) {
  const el = document.createElement(tag);
  el.textContent = text;
  if (className) el.className = className;
  return el;
}

function tile(label, value, sub, bad) {
  const box = cell("div", "", bad ? "tile bad" : "tile");
  box.append(cell("div", label, "label"), cell("div", value, "value"));
  if (sub) box.append(cell("div", sub, "label"));
  return box;
}

function query() {
  return new URLSearchParams(INPUTS.map(id => [id, document.getElementById(id).value])).toString();
}

async function api(path, options) {
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail));
  return data;
}

function renderLiquidity(data) {
  const l = data.liquidity;
  const minCash = Number(document.getElementById("min_cash").value);
  document.getElementById("liquidity-tiles").replaceChildren(
    tile("Lowest balance", eur(l.min_balance), "week of " + day(l.min_week), l.min_balance < minCash),
    tile("Balance after 13 weeks", eur(l.closing_balance)),
    tile("Headroom incl. credit line", eur(l.headroom), null, l.headroom < 0),
    tile("Weeks below minimum cash", String(l.weeks_below_min_cash), null, l.weeks_below_min_cash > 0),
  );
  let warning = "";
  if (l.headroom < 0) warning = "Cash runs out even with the full credit line. Funding is needed.";
  else if (l.needs_credit_line) warning = "The balance goes negative: the credit line will be used.";
  else if (l.first_week_below_min_cash) warning = `Below minimum cash from the week of ${day(l.first_week_below_min_cash)}`;
  document.getElementById("warning").textContent = warning;
}

function renderChart(data) {
  const labels = [...data.history.weeks, ...data.weeks].map(day);
  const pad = data.history.weeks.map(() => null);
  const actual = [...data.history.closing, ...data.weeks.map(() => null)];
  const lastActual = data.history.closing.at(-1);
  // Each forecast line starts at the last actual point, so the lines connect.
  const forecastLine = values => [...pad.slice(1), lastActual, ...values];
  const minCash = Number(document.getElementById("min_cash").value);
  const scenarioIsOn = data.balances.closing.some((v, i) => v !== data.baseline_closing[i]);

  const datasets = [
    { label: "Actual", data: actual, borderColor: "#1c2430", borderWidth: 2, pointRadius: 0 },
    { label: "Forecast", data: forecastLine(data.baseline_closing), borderColor: "#0f7b6c", borderWidth: 2, pointRadius: 2 },
  ];
  if (scenarioIsOn) {
    datasets.push({ label: "Scenario", data: forecastLine(data.balances.closing), borderColor: "#e8710a",
      borderDash: [6, 4], borderWidth: 2, pointRadius: 2 });
  }
  datasets.push({ label: "Minimum cash", data: labels.map(() => minCash), borderColor: "#b3261e",
    borderDash: [2, 3], borderWidth: 1, pointRadius: 0 });

  chart?.destroy();
  chart = new Chart(document.getElementById("balance-chart"), {
    type: "line",
    data: { labels, datasets },
    options: {
      interaction: { mode: "index", intersect: false },
      plugins: { tooltip: { callbacks: { label: c => `${c.dataset.label}: ${eur(c.parsed.y)}` } } },
      scales: { y: { ticks: { callback: v => eur(v) } } },
    },
  });
}

function renderForecastTable(data) {
  const table = document.getElementById("forecast-table");
  const head = document.createElement("tr");
  head.append(cell("th", "Week starting"), ...data.weeks.map(w => cell("th", day(w))));
  const row = (label, values, className, cellClass) => {
    const tr = document.createElement("tr");
    if (className) tr.className = className;
    tr.append(cell("td", label), ...values.map((v, i) => cell("td", eur(v), cellClass?.(v, i) ?? (v < 0 ? "neg" : ""))));
    return tr;
  };
  const b = data.balances;
  const minCash = Number(document.getElementById("min_cash").value);
  table.replaceChildren(
    head,
    row("Opening balance", b.opening, "total"),
    ...data.categories.map(c => row(c.category, c.values)),
    row("Total inflows", b.inflows, "total"),
    row("Total outflows", b.outflows, "total"),
    row("Net cash flow", b.net, "total"),
    row("Closing balance", b.closing, "closing", v => v < minCash ? "low" : ""),
  );
}

function renderWorkingCapital(data) {
  const w = data.working_capital;
  const days = v => v === null ? "-" : v.toFixed(1) + " days";
  document.getElementById("wc-tiles").replaceChildren(
    tile("DSO", days(w.dso_days), "invoice to customer payment"),
    tile("DPO", days(w.dpo_days), "invoice to our payment"),
    tile("DSO - DPO", days(w.cash_gap_days), "days we finance customers"),
    tile("Customer delay", days(w.avg_customer_delay_days), "after due date, on average"),
    tile("Open receivables", eur(w.open_receivables), "of which overdue " + eur(w.overdue_receivables)),
    tile("Open payables", eur(w.open_payables)),
  );
  const table = document.getElementById("aging-table");
  const head = document.createElement("tr");
  head.append(cell("th", "Customer"), ...data.aging.columns.map(c => cell("th", c)));
  table.replaceChildren(head, ...data.aging.rows.map(r => {
    const tr = document.createElement("tr");
    tr.append(cell("td", r.counterparty), ...r.values.map(v => cell("td", eur(v))));
    return tr;
  }));
}

async function refresh() {
  for (const id of ["fx_shock_pct", "commodity_shock_pct", "delay_days"]) {
    document.getElementById(id + "-out").textContent = document.getElementById(id).value;
  }
  const status = document.getElementById("data-status");
  try {
    const data = await api("/api/forecast?" + query());
    status.className = "note";
    status.textContent = `${data.rows_in_data} rows loaded. The forecast starts on ${day(data.as_of)}${data.as_of.slice(0, 4)}.`;
    renderLiquidity(data);
    renderChart(data);
    renderForecastTable(data);
    renderWorkingCapital(data);
  } catch (error) {
    status.className = "error";
    status.textContent = error.message;
  }
}

async function upload(event) {
  event.preventDefault();
  const status = document.getElementById("data-status");
  const body = new FormData();
  body.append("file", document.getElementById("file").files[0]);
  try {
    const result = await api("/api/upload", { method: "POST", body });
    status.textContent = `Uploaded ${result.rows_saved} rows (${result.open_items} open items).`;
    await refresh();
  } catch (error) {
    status.className = "error";
    status.textContent = error.message;
  }
}

let timer;
function refreshSoon() {
  clearTimeout(timer);
  timer = setTimeout(refresh, 200); // wait until the slider stops moving
}

INPUTS.forEach(id => document.getElementById(id).addEventListener("input", refreshSoon));
document.getElementById("upload-form").addEventListener("submit", upload);
document.getElementById("reset-btn").addEventListener("click", async () => {
  await api("/api/reset", { method: "POST" });
  refresh();
});
document.getElementById("excel-btn").addEventListener("click", () => { window.location = "/api/report.xlsx?" + query(); });
refresh();
