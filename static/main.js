const $ = (id) => document.getElementById(id),
  root = $("root"),
  modal = $("modal"),
  esc = (x) =>
    String(x ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
let token,
  D,
  A,
  page = "Dashboard",
  filters = {},
  shown = [],
  fields = [],
  source,
  sort = "",
  dir = 1,
  pg = 0,
  hidden = [],
  report = "Weekly Allocation",
  group = "",
  admin,
  branch;
const names = {
  qty: "New allocation",
  previous: "Previous balance",
  sent: "Dispatched",
  received: "Delivered",
  code: "Model code",
  dispatch: "Dispatch increment",
  delivered: "Receipt increment",
  dr: "DR number",
  actual: "Receipt date",
  expected: "Expected date",
  state: "Allocation status",
};
const title = (k) =>
  names[k] || k.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());
async function api(op, p) {
  let r = await fetch(
    "/api/" + op,
    p
      ? {
          method: "POST",
          headers: {
            "X-CSRF": token,
            ...(p instanceof FormData
              ? {}
              : { "Content-Type": "application/json" }),
          },
          body: p instanceof FormData ? p : JSON.stringify(p),
        }
      : {},
  );
  if (!r.ok) {
    if (r.status === 401 && op != "login") location.reload();
    throw Error(
      (await r.json().catch(() => ({}))).error || "Request failed " + r.status,
    );
  }
  if (op == "export") {
    let a = document.createElement("a");
    a.href = URL.createObjectURL(await r.blob());
    a.download = "Allocation." + p.format;
    a.click();
    return;
  }
  return r.json();
}
window.onunhandledrejection = (e) => alert(e.reason.message);
function btn(t, fn, primary = false) {
  return `<button class="${primary ? "primary" : ""}" onclick="${esc(fn)}">${esc(t)}</button>`;
}
function opts(list, v) {
  return list
    .map(
      (x) =>
        `<option ${x === v ? "selected" : ""} value="${esc(x)}">${esc(x)}</option>`,
    )
    .join("");
}
function input(k, values, v = "", optional = false) {
  return `<label>${title(k)}${Array.isArray(values) ? `<select name="${k}" ${optional ? "" : "required"}><option value="">—</option>${opts(values, v)}</select>` : `<input name="${k}" type="${values || "text"}" value="${esc(v)}" ${optional ? "" : "required"} ${values == "number" ? "min=0 step=1" : ""}>`}</label>`;
}
function form(name, html, submit, action = "Save") {
  modal.innerHTML = `<h2>${esc(name)}</h2><form>${html}<section class=row><button class=primary>${action}</button><button type=button onclick="modal.close()">Cancel</button></section></form>`;
  modal.querySelector("form").onsubmit = async (e) => {
    e.preventDefault();
    let b = e.submitter;
    b.disabled = true;
    try {
      await submit(Object.fromEntries(new FormData(e.target)));
    } finally {
      b.disabled = false;
    }
  };
  modal.showModal();
}
async function save(op, p) {
  await api(op, p);
  modal.close();
  await load();
}
async function start() {
  document.body.classList.toggle("dark", localStorage.theme == "dark");
  let s = await api("session");
  token = s.token;
  if (s.name) return load();
  root.innerHTML = `<form id=login class=box><img src="/static/logo.png"><small>SUPPLY CHAIN MANAGEMENT</small><h1>Allocation & delivery</h1>${input("name") + input("password", "password")}<button class=primary>Sign in</button></form>`;
  $("login").onsubmit = async (e) => {
    e.preventDefault();
    await api("login", Object.fromEntries(new FormData(e.target)));
    location.reload();
  };
}
async function load() {
  D = await api("data");
  admin = D.user.role == "Admin";
  branch = D.user.role == "Branch";
  A = D.allocations.map((x) => ({
    ...x,
    state: x.closed
      ? "Closed"
      : !x.approved
        ? "Draft"
        : !x.remaining
          ? "Fully delivered"
          : x.received
            ? "Partial delivery"
            : "Approved",
  }));
  if (filters.week && !D.weeks.some((x) => x.name == filters.week))
    delete filters.week;
  if (!("week" in filters))
    filters.week = A.find((x) => !x.closed)?.week || A[0]?.week || "";
  let nav = [
    "Dashboard",
    branch ? "Branch portal" : "Weekly allocation",
    "Delivery monitoring",
    "Reports",
    ...(admin
      ? ["Carry-forward", "Excel import", "Master data", "Users", "Audit trail"]
      : []),
    "Settings",
  ];
  root.innerHTML = `<aside><img src="/static/logo.png"><small>SCM CONTROL TOWER</small>${nav.map((t) => btn(t, "go('" + t + "')", t == page)).join("")}</aside><main><header><div class=row>${btn("☰", "document.body.classList.toggle('hide')")}<b>${esc(D.user.branch || "SCM")} / ${esc(page)}</b></div><div class=row><small>${esc(D.user.name)} · ${D.user.role}</small>${btn("Alerts (" + alerts().length + ")", "showAlerts()") + btn("Refresh", "load()") + btn("Sign out", "api('logout',{}).then(()=>location.reload())")}</div></header><div id=view></div></main>`;
  render();
}
function alerts() {
  return A.filter(
    (x) =>
      !x.closed &&
      (!x.approved || x.status == "Delivery Delayed" || x.transit > 0),
  );
}
function showAlerts() {
  modal.innerHTML =
    "<h2>Open weeks</h2><p>Awaiting approval, delayed or in transit</p>" +
    table(alerts(), [
      "week",
      "branch",
      "model",
      "color",
      "state",
      "status",
      "transit",
    ]) +
    btn("Close", "modal.close()");
  modal.showModal();
}
function go(t) {
  page = t;
  pg = 0;
  sort = "";
  hidden = [];
  load();
}
const sum = (a, k) => a.reduce((s, x) => s + x[k], 0),
  unique = (a, k) => [...new Set(a.map((x) => x[k]))].sort();
function filter(k, v) {
  filters[k] = v;
  pg = 0;
  render();
}
function barChart(label, key, a, mode) {
  let data = unique(a, key)
    .map((n) => {
      let r = a.filter((x) => x[key] == n),
        t = sum(r, "total"),
        d = sum(r, "received");
      return [
        n,
        mode == "rate"
          ? Math.round((100 * d) / (t || 1))
          : mode == "carry"
            ? sum(r, "previous")
            : mode == "count"
              ? r.length
              : t,
        d,
      ];
    })
    .sort((a, b) => (key == "week" ? 0 : b[1] - a[1]));
  let max = mode == "rate" ? 100 : Math.max(1, ...data.map((x) => x[1]));
  return `<section class=box><h3>${label}</h3><div class=plot>${data.map(([n, v, d]) => `<div style="float:right">${mode == "pair" ? d + " / " : ""}${v}${mode == "rate" ? "%" : ""}</div>${esc(n)}<div class=bar><i style="background:#4688ee;width:${(100 * v) / max}%"><i style="background:#17b897;width:${mode == "pair" ? (100 * d) / (v || 1) : 0}%"></i></i></div>`).join("") || "No matching allocations"}</div></section>`;
}
const charts = [
  ["Weekly delivery / allocation", "week", "pair"],
  ["Allocation by branch", "branch"],
  ["Allocation by model", "model"],
  ["Delivery status • records", "status", "count"],
  ["Carry-forward by week", "week", "carry"],
  ["Branch completion", "branch", "rate"],
];
const reports = [
  "Weekly Allocation",
  "Branch Allocation",
  "Motorcycle Model Allocation",
  "Weekly Delivery",
  "Pending Delivery",
  "Delayed Delivery",
  "Allocation Balance",
  "Carry-Forward History",
  "Branch Delivery Performance",
  "Allocation vs. Delivery Analysis",
];
function render() {
  let v = $("view");
  if (
    [
      "Master data",
      "Users",
      "Carry-forward",
      "Excel import",
      "Settings",
      "Audit trail",
    ].includes(page)
  )
    return manage(v);
  let keys = [
    "week",
    "area",
    "branch",
    "model",
    "code",
    "color",
    "status",
    "state",
  ];
  let a = A.filter(
    (x) =>
      keys.every((k) => !filters[k] || filters[k] == x[k]) &&
      (!filters.from || x.end_date >= filters.from) &&
      (!filters.to || x.start_date <= filters.to) &&
      Object.values(x)
        .join(" ")
        .toLowerCase()
        .includes((filters.q || "").toLowerCase()),
  );
  let html = `<h1>${esc(page == "Dashboard" ? "Allocation & delivery" : page)}</h1><section class="box tools row">${keys.map((k) => `<select aria-label="${title(k)}" onchange="filter('${k}',this.value)"><option value="">All · ${title(k)}</option>${opts(k == "week" ? D.weeks.map((x) => x.name) : unique(A, k), filters[k])}</select>`).join("")}${["from", "to"].map((k) => `<label>${title(k)}<input type=date value="${filters[k] || ""}" onchange="filter('${k}',this.value)"></label>`).join("")}<input placeholder="Search and press Enter" value="${esc(filters.q)}" onchange="filter('q',this.value)">${btn("Clear", "filters={week:''};pg=0;render()")}</section>`;
  if (page == "Reports")
    html += `<select onchange="report=this.value;pg=0;hidden=[];render()">${opts(
      reports.filter((_, i) => admin || i != 7),
      report,
    )}</select><p></p>`;
  let idx = page == "Reports" ? reports.indexOf(report) : -1;
  if (idx == 4) a = a.filter((x) => x.remaining && !x.closed);
  if (idx == 5) a = a.filter((x) => x.status == "Delivery Delayed");
  let t = sum(a, "total"),
    d = sum(a, "received");
  let cards = {
    "Total available": t,
    "Previous balance": sum(a, "previous"),
    "New allocation": sum(a, "qty"),
    "Delivered units": d,
    "Remaining units": t - d,
    Completion: t ? ((100 * d) / t).toFixed(1) + "%" : "—",
    "Pending records": a.filter((x) => x.remaining && !x.closed).length,
    "Delayed records": a.filter((x) => x.status == "Delivery Delayed").length,
  };
  if (!filters.week)
    html +=
      "<p>All weeks include historical balances. Carried units may appear in more than one week.</p>";
  html += `<div class=cards>${Object.entries(cards)
    .map(([k, v]) => `<div class=box><small>${k}</small><b>${v}</b></div>`)
    .join("")}</div>`;
  if (page == "Dashboard" || idx >= 0)
    html +=
      "<div class=grid>" +
      charts
        .map(([l, k, m], i) =>
          (
            idx < 0
              ? !localStorage["off" + i]
              : [0, 1, 2, 0, 3, 3, 4, 4, 5, 0][idx] == i
          )
            ? barChart(l, k, a, m)
            : "",
        )
        .join("") +
      "</div>";
  if (admin && page == "Weekly allocation")
    html +=
      '<div class="row tools">' +
      btn("New week", "week()") +
      btn("New allocation", "allocation()", true) +
      btn("Import Excel", "go('Excel import')") +
      "</div>";
  source = idx == 7 ? "carry" : idx == 3 ? "deliveries" : "allocations";
  let related = (x) => a.some((y) => y.id == x.id);
  shown = source == "allocations" ? a : D[source].filter(related);
  if (sort)
    shown.sort(
      (a, b) =>
        dir *
        String(a[sort]).localeCompare(String(b[sort]), undefined, {
          numeric: true,
        }),
    );
  let all =
    source == "allocations"
      ? "week branch model code color previous qty total sent received remaining transit status state area warehouse supplier remarks id creator created updated".split(
          " ",
        )
      : Object.keys(shown[0] || {});
  fields = all.filter((k) => !hidden.includes(k));
  pg = Math.min(pg, Math.max(0, Math.ceil(shown.length / 25) - 1));
  html += `<section class=box style="margin-top:14px"><div class="row tools"><b>${shown.length} records</b>${["xlsx", "csv", "pdf"].map((f) => btn(f.toUpperCase(), "download('" + f + "')")).join("")}${btn("Print page", "print()")}</div><details class=tools><summary>Columns</summary>${all.map((k) => `<label><input type=checkbox ${hidden.includes(k) ? "" : "checked"} onchange="toggle('${k}')">${title(k)} </label>`).join("")}</details>${table(shown.slice(pg * 25, pg * 25 + 25), fields, true)}<p></p>${btn("Previous", "pg=Math.max(0,pg-1);render()")} Page ${pg + 1} ${btn("Next", "pg++;render()")}</section>`;
  if (page == "Delivery monitoring" || branch)
    html += "<h3>Delivery history</h3>" + table(D.deliveries.filter(related));
  v.innerHTML = html;
}
function toggle(k) {
  hidden = hidden.includes(k) ? hidden.filter((x) => x != k) : [...hidden, k];
  render();
}
function download(format) {
  return api("export", {
    source,
    fields,
    format,
    ids: shown.map((x) => x.event || x.id),
  });
}
function table(a, keys = Object.keys(a[0] || {}), live = false) {
  if (!a.length) return "<p>No records in this view.</p>";
  return `<div class=scroll><table><thead><tr><th></th>${keys.map((k) => `<th ${live ? `onclick="dir=sort=='${k}'?-dir:1;sort='${k}';render()"` : ""}>${title(k)}</th>`).join("")}</tr></thead><tbody>${a.map((x) => `<tr><td>${live && source == "allocations" ? actions(x) : ""}</td>${keys.map((k) => `<td>${["state", "status"].includes(k) ? pill(x[k]) : esc(x[k])}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}
function pill(v) {
  let c = /Closed|Cancelled/.test(v)
    ? "#657285"
    : /Delayed/.test(v)
      ? "#bb273c"
      : /Partial/.test(v)
        ? "#997400"
        : /delivered|Delivered/.test(v)
          ? "#08795b"
          : /Pending/.test(v)
            ? "#ba550a"
            : "#1964cf";
  return `<span class=pill style="background:${c}19;color:${document.body.classList.contains("dark") ? "white" : c};border-left:4px solid ${c}">${esc(v)}</span>`;
}
function actions(x) {
  if (x.closed || branch) return "";
  const id = "'" + x.id + "'";
  return (
    (admin
      ? btn("Edit", "allocation(" + id + ")") +
        (!x.approved
          ? btn("Approve", 'change("approve",' + id + ")") +
            (!x.previous ? btn("Delete", 'change("delete",' + id + ")") : "")
          : "")
      : "") +
    (x.approved && x.remaining
      ? btn("Delivery", "delivery(" + id + ")", true)
      : "")
  );
}
const list = (t) => D[t].map((x) => x.name),
  openWeeks = () => D.weeks.filter((x) => !x.closed).map((x) => x.name),
  get = (id) => A.find((x) => x.id == id);
function week() {
  form(
    "Create seven-day period",
    input("name") + input("start_date", "date"),
    (p) => save("week", p),
  );
}
function change(op, id) {
  if (confirm(title(op) + " this allocation?"))
    save(op, { id, updated: get(id).updated });
}
function allocation(id) {
  let x = get(id) || {};
  form(
    id ? "Edit " + x.branch + " / " + x.model : "New weekly allocation",
    (id
      ? `<p>${esc(x.week)} • ${esc(x.color)} • Previous balance ${x.previous}</p>`
      : input("week", openWeeks(), filters.week) +
        input("branch", list("branches")) +
        input(
          "code",
          D.models.map((x) => x.code),
        ) +
        input("color", list("colors"))) +
      input("qty", "number", x.qty) +
      input("warehouse", list("warehouses"), x.warehouse, true) +
      input("supplier", list("suppliers"), x.supplier, true) +
      input("remarks", "text", x.remarks, true) +
      (x.approved ? input("reason") : ""),
    (p) => save(id ? "edit" : "create", { ...p, id, updated: x.updated }),
  );
}
function delivery(id) {
  let x = get(id);
  form(
    x.branch + " / " + x.model + " / " + x.color,
    `<p>Remaining ${x.remaining} · In transit ${x.transit}. Enter only additional units for this DR. Use zero for status updates.</p><div class=grid>${input("status", D.statuses, x.status) + input("dispatch", "number", 0) + input("delivered", "number", 0) + ["dr", "shipment", "provider", "dispatch_date", "expected", "actual", "remarks"].map((k, i) => input(k, i >= 3 && i <= 5 ? "date" : "text", "", true)).join("")}</div>` +
      table(D.deliveries.filter((y) => y.id == id)),
    (p) => save("delivery", { ...p, id, updated: x.updated }),
  );
}
function master(t) {
  form(
    title(t),
    input("name") +
      (t == "branches"
        ? input("area", list("areas"))
        : t == "models"
          ? input("code")
          : ""),
    (p) => save("master", { ...p, table: t }),
  );
}
function user(i) {
  let x = D.users[i] || {};
  form(
    "User access",
    (x.name ? esc(x.name) : input("name")) +
      input("role", ["Admin", "Warehouse", "Branch"], x.role) +
      input("branch", list("branches"), x.branch, true) +
      input("active", ["1", "0"], String(x.active ?? 1)) +
      input("password", "password", "", !!x.name) +
      "<small>1 enables access. 0 disables it. Branch users require an assigned branch. Leave password empty to keep it.</small>",
    (p) => save("user", { ...p, name: x.name || p.name }),
  );
}
function forward() {
  let source = $("src").value,
    destination = $("dest").value,
    a = A.filter((x) => x.week == source);
  if (!a.length) return alert("Select a populated source week");
  form(
    "Forward remaining allocation to next week",
    `<p>${esc(source)} → ${esc(destination)} · ${sum(a, "remaining")} units remaining. Closing locks every source record. Give a reason for each reduction.</p>` +
      a
        .map(
          (x) =>
            `<b>${esc([x.branch, x.code, x.color].join(" / "))} · ${x.remaining} left</b><div class=grid><input aria-label="Forward quantity" type=number min=0 max="${x.remaining}" required value="${x.remaining}" name="${x.id}"><input placeholder="Adjustment reason" name="r${x.id}"></div>`,
        )
        .join(""),
    (p) => {
      let lines = {};
      for (let x of a)
        lines[x.id] = {
          amount: p[x.id],
          reason: p["r" + x.id],
          updated: x.updated,
        };
      if (confirm("Close this week and forward selected amounts?"))
        return save("forward", { source, destination, lines });
    },
    "Confirm and close",
  );
}
async function preview() {
  let f = new FormData();
  if (!$("file").files.length) return alert("Select an XLSX file");
  f.append("file", $("file").files[0]);
  let r = await api("preview", f);
  $("review").innerHTML =
    `<h3>${r.records.length} valid · ${r.errors.length} errors</h3>${r.errors.map(esc).join("<br>")}${table(r.records)}`;
  if (r.records.length && !r.errors.length) {
    let b = document.createElement("button");
    b.textContent = "Confirm import";
    b.onclick = async () => {
      b.disabled = true;
      let x = await api("import", f);
      if (x.errors) return alert(x.errors.join("\n"));
      await load();
    };
    $("review").append(b);
  }
}
function manage(v) {
  let h = "";
  if (page == "Settings")
    h =
      btn(
        "Switch light / dark",
        "localStorage.theme=document.body.classList.toggle('dark')?'dark':'light';render()",
      ) +
      "<h3>Dashboard charts</h3>" +
      charts
        .map(
          ([l], i) =>
            `<p><label><input type=checkbox ${localStorage["off" + i] ? "" : "checked"} onchange="localStorage['off${i}']=this.checked?'':'1'">${l}</label></p>`,
        )
        .join("");
  if (page == "Master data")
    h =
      btn("Create week", "week()") +
      table(D.weeks) +
      ["areas", "branches", "models", "colors", "warehouses", "suppliers"]
        .map(
          (t) =>
            `<h3>${title(t)} ${btn("Add", "master('" + t + "')")}</h3>${table(D[t])}`,
        )
        .join("");
  if (page == "Users")
    h =
      btn("New user", "user()", true) +
      D.users
        .map(
          (x, i) =>
            `<p>${btn("Manage", "user(" + i + ")")} ${esc(x.name)} · ${x.role} · ${esc(x.branch)} · ${x.active ? "Enabled" : "Disabled"}</p>`,
        )
        .join("");
  if (page == "Audit trail") h = table(D.audit);
  if (page == "Excel import")
    h = `<p>Create weeks, areas, branches, model codes and colors first. Existing allocations are protected. Enter only new units.</p><a href="/api/template">Excel template</a> <input id=file type=file accept=".xlsx" onchange="document.getElementById('review').innerHTML=''">${btn("Preview", "preview()", true)}<div id=review></div><h3>Import history</h3>${table(D.imports)}`;
  if (page == "Carry-forward")
    h = `<div class=row>From <select id=src>${opts(openWeeks(), filters.week)}</select> To <select id=dest>${opts(openWeeks())}</select>${btn("Review balances", "forward()", true)}</div>${table(D.weeks)}<h3>Transfer history</h3>${table(D.carry)}`;
  v.innerHTML = `<h1>${page}</h1><section class=box>${h}</section>`;
}
start();
