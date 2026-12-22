let db = {},
  page = 0,
  filters = {},
  offset = 0,
  order = "id",
  direction = -1,
  report = 0,
  master = "area",
  output = [],
  hidden = new Set([
    "created",
    "updated",
    "createdBy",
    "origin",
    "end",
    "depot",
    "remarks",
  ]),
  widgets = JSON.parse(localStorage.widgets || "{}");
const $ = (id) => document.getElementById(id),
  esc = (v) =>
    String(v ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;"),
  icon = (i) => (i ? `<i data-lucide="${i}"></i>` : ""),
  btn = (t, fn, i = "", c = "") =>
    `<button type=button class="${c}" onclick="${fn}">${icon(i)}${esc(t)}</button>`,
  icons = () => lucide.createIcons(),
  admin = () => db.role == "Admin",
  branch = () => db.role == "Branch",
  find = (id) => db.rows.find((r) => r.id == id),
  sum = (r, k) => r.reduce((s, x) => s + x[k], 0),
  percent = (a, b) => (b ? ((100 * a) / b).toFixed(1) + "%" : "—");
const pages = [
    "Dashboard",
    "Weekly allocation",
    "Allocation management",
    "Carry-forward",
    "Delivery monitoring",
    "Branch portal",
    "Reports",
    "Master data",
    "User management",
    "Audit trail",
    "System settings",
  ],
  symbols =
    "layout-dashboard calendar-days layers arrow-right-left truck store chart-column database users history settings".split(
      " ",
    ),
  reports = [
    "Weekly allocation",
    "Branch allocation",
    "Motorcycle model allocation",
    "Weekly delivery",
    "Pending delivery",
    "Delayed delivery",
    "Allocation balance",
    "Carry-forward history",
    "Branch delivery performance",
    "Allocation vs. delivery",
  ],
  charts = [
    "Weekly allocation vs. delivery",
    "Allocation by branch",
    "Allocation by model",
    "Delivery status",
    "Weekly carry-forward",
    "Branch delivery performance",
  ];
const labels = {
  id: "ID",
  start: "Week",
  end: "End",
  location: "Branch",
  area: "Area",
  model: "Motorcycle model",
  code: "Model code",
  paint: "Color",
  depot: "Warehouse",
  previous: "Previous",
  fresh: "New allocation",
  total: "Available",
  sent: "Dispatched",
  delivered: "Delivered",
  remaining: "Remaining",
  state: "Allocation status",
  status: "Delivery status",
  origin: "Source ID",
  remarks: "Remarks",
  createdBy: "Created by",
  created: "Created UTC",
  updated: "Updated UTC",
  bike: "Motorcycle model",
  week: "Week",
  received: "Delivered now",
  dr: "DR number",
  provider: "Transport provider",
  dispatch: "Dispatch date",
  expected: "Expected date",
  actual: "Actual date",
  reference: "Shipment reference",
  destination: "Destination week",
  role: "Role",
  active: "Account status",
};
const title = (k) => labels[k] || k[0].toUpperCase() + k.slice(1),
  headers = [
    "Week",
    "Branch",
    "Area",
    "Motorcycle Model",
    "Model Code",
    "Color",
    "New Allocation",
    "Remarks",
  ];
async function api(op, p = {}) {
  let file = p instanceof FormData;
  if (file) p.set("rev", db.rev);
  let res = await fetch("/api/" + op, {
    method: "POST",
    headers: {
      "X-Tower": "1",
      "X-CSRF": db.csrf || sessionStorage.csrf || "",
      ...(file ? {} : { "Content-Type": "application/json" }),
    },
    body: file ? p : JSON.stringify({ ...p, rev: db.rev }),
  });
  if (res.status == 401) login();
  if (op == "xlsx" && res.ok) return res.blob();
  let j = await res.json();
  if (!res.ok) throw Error(j.error);
  return j;
}
window.onunhandledrejection = (e) => alert(e.reason.message);
function field(k, type = "text", val = "", required = true, label = title(k)) {
  let a = `name="${k}" ${required ? "required" : ""}`;
  return `<label>${esc(label)}${
    Array.isArray(type)
      ? `<select ${a}><option value="">Choose…</option>${type
          .map((x) => {
            let v = x.id ?? x;
            return `<option value="${esc(v)}" ${v == val ? "selected" : ""}>${esc(x.name ?? x)}</option>`;
          })
          .join("")}</select>`
      : `<input ${a} type="${type}" value="${esc(val)}" ${type == "number" ? "min=0" : ""}>`
  }</label>`;
}
const form = (body, action = "Save") =>
  `<form id=entry><div class=fields>${body}</div><button class=primary>${action}</button></form>`;
function bind(fn) {
  $("entry").onsubmit = async (e) => {
    e.preventDefault();
    let f = new FormData(e.target);
    await fn(Object.fromEntries(f), f);
  };
}
function pop(t, body, fn, action) {
  modal.innerHTML =
    `<div class=flex><h2 class=grow>${esc(t)}</h2>${btn("Close", "modal.close()", "x")}</div>` +
    (fn ? form(body, action) : body);
  if (fn) bind(fn);
  modal.showModal();
  icons();
}
function login() {
  modal.close();
  db = {};
  sessionStorage.clear();
  root.innerHTML = `<div class="card login"><div class=brand>${icon("layers")}<b>SCM Control Tower</b></div><h1>Sign in</h1><p>Motorcycle allocation & delivery</p>${form(field("name", "text", "", "required", "Username") + field("password", "password"), "Sign in")}</div>`;
  bind(async (p) => {
    db = await api("login", p);
    sessionStorage.csrf = db.csrf;
    go(branch() ? 5 : 0);
  });
  icons();
}
async function refresh() {
  db = await api("view");
  render();
}
async function save(op, p) {
  await api(op, p);
  modal.close();
  await refresh();
  toast.hidden = false;
  toast.textContent = "Changes saved";
  setTimeout(() => (toast.hidden = true), 2300);
}
function go(i) {
  page = i;
  filters = {};
  offset = 0;
  report = 0;
  order = "id";
  if (innerWidth <= 800) document.body.classList.remove("fold");
  render();
}
function render() {
  root.innerHTML = `<aside><div class=brand>${icon("layers")}<b>Control Tower</b></div>${pages.map((n, i) => (admin() || (branch() ? [0, 5, 6, 10] : [0, 4, 6, 10]).includes(i) ? ({ 0: "<small>OPERATIONS</small>", 6: "<small>INSIGHTS</small>", 7: "<small>ADMINISTRATION</small>" }[i] || "") + btn(n, "go(" + i + ")", symbols[i], page == i ? "active" : "") : "")).join("")}${btn("Hide menu", "document.body.classList.toggle('fold')", "panel-left-close")}</aside>
 <main><header>${btn("Menu", "document.body.classList.toggle('fold')", "menu")}<b class=grow>SCM &nbsp; / &nbsp; ${esc(branch() ? db.branch : "Motorcycle operations")}</b>${btn("", "refresh()", "refresh-cw")}${btn(db.rows.filter((r) => r.status == db.statuses[8] && !r.closed).length, "alerts()", "bell")}${btn(db.name, "profile()", "circle-user")}</header>
 <section><div class=flex><h1 class=grow>${pages[page]}</h1>${admin() && [0, 1, 2].includes(page) ? btn("New allocation", "edit()", "plus", "primary") : ""}</div><div id=controls></div><div id=content></div></section></main>`;
  if ([0, 2, 4, 5, 6].includes(page)) filterUI();
  else special();
  icons();
}
function profile() {
  pop(
    db.name + " • " + db.role,
    btn("Sign out", "api('logout').then(login)", "log-out"),
  );
}
function alerts() {
  pop(
    "Delayed deliveries",
    table(
      db.rows.filter((r) => !r.closed && r.status == db.statuses[8]),
      ["start", "location", "model", "remaining"],
    ),
  );
}
function table(rows, keys = Object.keys(rows[0] || {}), actions, sort = false) {
  if (!rows.length) return "<p>No records in this view.</p>";
  return `<div class=scroll><table><thead><tr>${actions ? "<th>Actions</th>" : ""}${keys.map((k) => `<th ${sort ? `onclick="sortBy('${k}')"` : ""}>${esc(title(k))} ${sort && order == k ? (direction == 1 ? "↑" : "↓") : ""}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => "<tr>" + (actions ? "<td>" + actions(r) + "</td>" : "") + keys.map((k) => "<td>" + (["state", "status"].includes(k) ? `<span class="pill c${r.closed ? 10 : k == "state" ? 11 : db.statuses.indexOf(r[k])}">${esc(r[k])}</span>` : esc(r[k])) + "</td>").join("") + "</tr>").join("")}</tbody></table></div>`;
}
function filterUI() {
  let rows = db.rows.filter((r) => page != 4 || r.approved);
  controls.innerHTML = `<div class="card flex filters">${page == 6 ? `<select onchange="report=+this.value;offset=0;draw()">${reports.map((t, i) => (i != 7 || admin() ? `<option value=${i} ${report == i ? "selected" : ""}>${t}</option>` : "")).join("")}</select>` : ""}
 ${["start", "area", "location", "model", "code", "paint", "status", "state"]
   .map(
     (k) =>
       `<select aria-label="${title(k)}" onchange="filter('${k}',this.value)"><option value="">${title(k)}</option>${[
         ...new Set(rows.map((r) => r[k])),
       ]
         .sort()
         .map(
           (v) =>
             `<option ${filters[k] == v ? "selected" : ""}>${esc(v)}</option>`,
         )
         .join("")}</select>`,
   )
   .join("")}
 ${["from", "to"].map((k) => `<label>${title(k)}<input type=date value="${filters[k] || ""}" onchange="filter('${k}',this.value)"></label>`).join("")}
 <input placeholder="Search allocations" value="${esc(filters.q)}" oninput="filter('q',this.value)">${btn("Reset", "go(page)", "rotate-ccw")}</div>`;
  draw();
}
function filter(k, v) {
  filters[k] = v;
  offset = 0;
  draw();
}
function sortBy(k) {
  direction = order == k ? -direction : 1;
  order = k;
  draw();
}
function groups(rows, k) {
  return Object.entries(Object.groupBy(rows, (r) => r[k])).sort(([a], [b]) =>
    a.localeCompare(b),
  );
}
function summary(rows, k) {
  return groups(rows, k).map(([v, g]) => ({
    [k]: v,
    previous: sum(g, "previous"),
    fresh: sum(g, "fresh"),
    total: sum(g, "total"),
    delivered: sum(g, "delivered"),
    remaining: sum(g, "remaining"),
    completion: percent(sum(g, "delivered"), sum(g, "total")),
  }));
}
function chart(rows, i) {
  let k = ["start", "location", "model", "status", "start", "location"][i],
    g = groups(rows, k),
    a = g.map(([v, r]) => [
      v,
      i == 3 ? r.length : i == 4 ? sum(r, "previous") : sum(r, "total"),
      sum(r, "delivered"),
    ]),
    max = Math.max(1, ...a.map((x) => x[1]));
  return `<div class=card><h2>${charts[i]}</h2><div class=chart>${a.map(([v, n, d]) => `<div class=flex><span class=grow>${esc(v)}</span><b>${i == 5 ? percent(d, n) : i == 0 ? n + " available · " + d + " delivered" : n}</b></div><div class=bar><i style="width:${i == 5 ? (100 * d) / (n || 1) : (100 * n) / max}%"></i></div>${i == 0 ? `<div class=bar><i class=alt style="width:${(100 * d) / max}%"></i></div>` : ""}`).join("") || "<p>No allocations</p>"}</div></div>`;
}
function draw() {
  let rows = db.rows.filter(
    (r) =>
      (page != 4 || r.approved) &&
      Object.entries(filters).every(
        ([k, v]) =>
          !v ||
          (k == "from"
            ? r.end >= v
            : k == "to"
              ? r.start <= v
              : k == "q"
                ? Object.values(r)
                    .join(" ")
                    .toLowerCase()
                    .includes(v.toLowerCase())
                : r[k] == v),
      ),
  );
  let total = sum(rows, "total"),
    done = sum(rows, "delivered"),
    pending = rows.filter((r) => !r.closed && r.remaining > 0),
    late = pending.filter((r) => r.status == db.statuses[8]);
  let html = [0, 5].includes(page)
    ? `<p>${rows.length} allocations · ${new Set(rows.map((r) => r.start)).size} weeks · ${admin() ? "Includes drafts unless filtered. " : ""}Totals across weeks include carried units each week.</p><div class=grid>${["Weekly available", "Previous balance", "New allocation", "Delivered units", "Remaining units", "Completion rate", "Pending lines", "Delayed lines"].map((t, i) => `<div class="card metric">${icon(["boxes", "arrow-right-left", "plus-circle", "package-check", "package", "gauge", "clock", "alarm-clock"][i])}<small>${t}</small><strong>${[total, sum(rows, "previous"), sum(rows, "fresh"), done, total - done, percent(done, total), pending.length, late.length][i]}</strong></div>`).join("")}</div>`
    : "";
  if (page == 0)
    html +=
      "<div class=charts>" +
      charts
        .map((_, i) => (widgets[i] === false ? "" : chart(rows, i)))
        .join("") +
      "</div>";
  let keys = [
      "id",
      "start",
      "location",
      "model",
      "paint",
      "previous",
      "fresh",
      "total",
      "delivered",
      "remaining",
      "status",
      "state",
      "area",
      "code",
      "sent",
      "origin",
      "end",
      "depot",
      "remarks",
      "createdBy",
      "created",
      "updated",
    ],
    detail = true;
  if (page == 6) {
    if ([0, 1, 2, 8, 9].includes(report)) {
      rows = summary(
        rows,
        report == 1 || report == 8
          ? "location"
          : report == 2
            ? "model"
            : "start",
      );
      detail = false;
    }
    if (report == 3) {
      rows = rows.flatMap((r) =>
        r.history.map((h) => ({
          start: r.start,
          location: r.location,
          model: r.model,
          paint: r.paint,
          ...h,
        })),
      );
      detail = false;
    }
    if (report == 4) rows = pending;
    if (report == 5) rows = late;
    if (report == 6) rows = rows.filter((r) => r.remaining);
    if (report == 7) {
      rows = db.carry
        .filter((c) => rows.some((r) => r.id == c.source))
        .map((c) => ({
          ...c,
          start: find(c.source).start,
          location: find(c.source).location,
          model: find(c.source).model,
          paint: find(c.source).paint,
          destination: db.week.find((w) => w.id == c.destination).name,
        }));
      detail = false;
    }
  }
  if (!detail) keys = Object.keys(rows[0] || {});
  rows.sort(
    (a, b) =>
      direction *
      String(a[order] ?? "").localeCompare(String(b[order] ?? ""), undefined, {
        numeric: true,
      }),
  );
  let visible = keys.filter((k) => !detail || !hidden.has(k));
  output = [
    visible.map(title),
    ...rows.map((r) => visible.map((k) => r[k] ?? "")),
  ];
  if (offset >= rows.length) offset = 0;
  content.innerHTML =
    html +
    `<div class=card><div class=flex><b class=grow>${page == 6 ? reports[report] : "Allocations"} · ${rows.length}</b>${["Excel", "CSV", "PDF", "Print"].map((t, i) => btn(t, "download(" + i + ")")).join("")}</div>${detail ? `<details><summary>Columns</summary><div class=flex>${keys.map((k) => `<label><input type=checkbox ${hidden.has(k) ? "" : "checked"} onchange="this.checked?hidden.delete('${k}'):hidden.add('${k}');draw()"> ${title(k)}</label>`).join("")}</div></details>` : ""}${table(rows.slice(offset, offset + 15), visible, detail ? actions : null, true)}
 <div class=flex>${offset ? btn("Previous", "offset-=15;draw()") : ""}${rows.length ? offset + 1 + "–" + Math.min(rows.length, offset + 15) : ""}${offset + 15 < rows.length ? btn("Next", "offset+=15;draw()") : ""}</div></div>`;
  icons();
}
async function download(
  i,
  a = output,
  name = page == 6 ? reports[report] : "Allocations",
) {
  if (!a[0].length) return alert("Select at least one column");
  if (i == 3) {
    let w = window.open();
    w.document.write(
      "<title>" +
        esc(name) +
        "</title><style>table{border-collapse:collapse;font:10px Arial}td{border:1px solid #ccc;padding:4px}</style><h2>" +
        esc(name) +
        "</h2><table>" +
        a
          .map(
            (r) =>
              "<tr>" +
              r.map((v) => "<td>" + esc(v) + "</td>").join("") +
              "</tr>",
          )
          .join("") +
        "</table>",
    );
    w.document.close();
    w.print();
    return;
  }
  if (i == 2) {
    let pdf = new jspdf.jsPDF("l", "pt", "a3");
    pdf.text(name, 40, 30);
    pdf.autoTable({
      head: [a[0]],
      body: a.slice(1),
      styles: { fontSize: 8 },
      horizontalPageBreak: true,
      horizontalPageBreakRepeat: 0,
    });
    pdf.save(name + ".pdf");
    return;
  }
  let blob =
    i == 0
      ? await api("xlsx", { rows: a })
      : new Blob([
          "\ufeff" +
            a
              .map((r) =>
                r
                  .map(
                    (v) =>
                      '"' +
                      (/^[=+@\-\t\r]/.test(v) ? "'" : "") +
                      String(v).replaceAll('"', '""') +
                      '"',
                  )
                  .join(","),
              )
              .join("\r\n"),
        ]);
  let link = document.createElement("a");
  link.download = name + (i ? ".csv" : ".xlsx");
  link.href = URL.createObjectURL(blob);
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 5000);
}
function actions(r) {
  let b = btn("History", "historyOf(" + r.id + ")");
  if (r.closed || branch()) return b;
  if (admin())
    b +=
      btn(r.approved ? "Adjust" : "Edit", "edit(" + r.id + ")") +
      (!r.approved
        ? btn("Approve", "approve(" + r.id + ")") +
          (!r.origin ? btn("Delete", "removeDraft(" + r.id + ")") : "")
        : "");
  if (r.approved && r.remaining)
    b += btn("Update", "delivery(" + r.id + ")", "", "primary");
  return b;
}
function approve(id) {
  if (confirm("Approve " + find(id).total + " available units?"))
    save("approve", { id });
}
function removeDraft(id) {
  let reason = prompt("Reason for removing draft");
  if (reason) save("delete", { id, reason });
}
function historyOf(id) {
  let r = find(id);
  pop(
    "#" + id + " · " + r.location + " / " + r.model + " / " + r.paint,
    table(r.history, [
      "stamp",
      "updatedBy",
      "status",
      "available",
      "sent",
      "received",
      "dr",
      "reference",
      "provider",
      "dispatch",
      "expected",
      "actual",
      "remarks",
    ]),
  );
}
const openWeeks = () =>
  db.week.filter((w) => !w.closed).sort((a, b) => a.name.localeCompare(b.name));
function edit(id) {
  let r = find(id) || {};
  pop(
    id ? "Allocation #" + id : "New draft allocation",
    (id
      ? ""
      : field("week", openWeeks()) +
        ["branch", "bike", "color", "warehouse"]
          .map((k) => field(k, db[k]))
          .join("")) +
      field("fresh", "number", r.fresh) +
      field("remarks", "text", r.remarks, false) +
      (r.approved ? field("reason") : ""),
    (p) => save("save", { ...p, id }),
  );
}
function delivery(id) {
  let r = find(id);
  pop(
    "#" +
      id +
      " · " +
      r.location +
      " / " +
      r.model +
      " · " +
      r.remaining +
      " left, " +
      (r.sent - r.delivered) +
      " in transit",
    field("status", db.statuses, r.status) +
      field("sent", "number", 0, true, "Dispatched now (additional)") +
      field("received", "number", 0) +
      [
        "dr",
        "reference",
        "provider",
        "dispatch",
        "expected",
        "actual",
        "remarks",
      ]
        .map((k, i) => field(k, i >= 3 && i <= 5 ? "date" : "text", "", false))
        .join(""),
    (p) => save("delivery", { id, ...p }),
    "Record update",
  );
}
function special() {
  let html = "";
  if (page == 1)
    html =
      btn("Create week", "manage('week')", "calendar-plus", "primary") +
      btn(
        "Excel template",
        "download(0,[headers],'Weekly_Template')",
        "file-down",
      ) +
      btn("Import Excel", "uploadFile()", "upload") +
      "<h2>Seven-day allocation periods</h2>" +
      table(
        db.week.map((w) => ({ ...w, state: w.closed ? "Closed" : "Open" })),
        ["id", "name", "state"],
        (w) =>
          btn(
            "View",
            "go(2);filters.start=db.week.find(x=>x.id==" +
              w.id +
              ").name;filterUI()",
          ),
      ) +
      "<h2>Import history</h2>" +
      table(db.imports);
  if (page == 3)
    html =
      "<h2>Forward remaining allocation to next week</h2><p>Choose consecutive periods. Resolve drafts and dispatches first. Forwarded balances enter a draft.</p>" +
      form(
        field("week", openWeeks()) + field("destination", openWeeks()),
        "Review balances",
      ) +
      "<div id=review></div>";
  if (page == 7 || page == 8) {
    let k = page == 8 ? "user" : master;
    html =
      (page == 7
        ? "<div class=flex>" +
          ["area", "branch", "supplier", "bike", "color", "warehouse"]
            .map((x) =>
              btn(
                title(x),
                "master='" + x + "';special()",
                "",
                x == k ? "primary" : "",
              ),
            )
            .join("") +
          "</div>"
        : "") +
      "<p>" +
      btn("Add " + title(k), "manage('" + k + "')", "plus", "primary") +
      "</p>" +
      table(
        db[k].map((r) => {
          let x = { ...r };
          for (let key of ["area", "supplier", "branch", "role"])
            if (x[key])
              x[key] = db[key == "role" ? "roles" : key].find(
                (o) => o.id == x[key],
              ).name;
          delete x.version;
          return x;
        }),
        undefined,
        (r) => btn("Edit", "manage('" + k + "'," + r.id + ")"),
      );
  }
  if (page == 9) html = table([...db.logs].reverse());
  if (page == 10)
    html =
      btn(
        "Switch light / dark theme",
        "document.body.classList.toggle('dark');localStorage.theme=document.body.classList.contains('dark')?'dark':''",
        "moon",
      ) +
      "<h2>Dashboard charts on this device</h2>" +
      charts
        .map(
          (t, i) =>
            `<label><input type=checkbox ${widgets[i] === false ? "" : "checked"} onchange="widgets[${i}]=this.checked;localStorage.widgets=JSON.stringify(widgets)"> ${t}</label>`,
        )
        .join("");
  content.innerHTML = "<div class=card>" + html + "</div>";
  if (page == 3) bind(forward);
  icons();
}
function manage(k, id) {
  let r = db[k].find((x) => x.id == id) || {};
  let body = field(
    "name",
    k == "week" ? "date" : "text",
    r.name,
    true,
    k == "week" ? "Start date" : "Name",
  );
  if (k == "branch") body += field("area", db.area, r.area);
  if (k == "bike")
    body +=
      field("code", "text", r.code) +
      field("supplier", db.supplier, r.supplier);
  if (k == "user")
    body +=
      field("role", db.roles, r.role) +
      field(
        "branch",
        db.branch,
        r.branch,
        false,
        "Assigned branch (branch users only)",
      ) +
      field(
        "active",
        [
          { id: 1, name: "Active" },
          { id: 0, name: "Disabled" },
        ],
        r.active ?? 1,
      ) +
      field(
        "password",
        "password",
        "",
        !id,
        "Password · minimum 12 characters" +
          (id ? " (blank keeps existing)" : ""),
      );
  pop(title(k), body, (p) => save(k, { id, ...p }));
}
function forward(p) {
  let rows = db.rows.filter((r) => r.week == p.week);
  if (!rows.length || rows.some((r) => !r.approved || r.sent != r.delivered))
    return alert("Select a populated week with no drafts or in-transit units.");
  let list = rows.filter((r) => r.remaining);
  pop(
    "Close " +
      db.week.find((w) => w.id == p.week).name +
      " → " +
      db.week.find((w) => w.id == p.destination).name +
      " · " +
      sum(list, "remaining") +
      " remaining",
    list
      .map(
        (r) =>
          field(
            "q" + r.id,
            "number",
            r.remaining,
            true,
            r.location +
              " / " +
              r.model +
              " / " +
              r.paint +
              " · max " +
              r.remaining,
          ) + field("r" + r.id, "text", "", false, "Reason if reduced"),
      )
      .join("") || "All units delivered.",
    (v) => {
      let items = {};
      for (let r of list)
        items[r.id] = { qty: v["q" + r.id], reason: v["r" + r.id] };
      if (confirm("Close permanently and post these balances?"))
        return save("forward", { ...p, items });
    },
    "Confirm and close week",
  );
}
function uploadFile() {
  pop(
    "Import weekly allocations",
    field("warehouse", db.warehouse) + field("file", "file"),
    async (p, f) => {
      let { preview } = await api("preview", f);
      pop(
        "Review " + preview.length + " draft allocations",
        table(
          preview.map((r) =>
            Object.fromEntries(headers.map((h, i) => [h, r[i]])),
          ),
        ),
        () => save("import", f),
        "Confirm import",
      );
    },
    "Preview",
  );
}
document.body.className = localStorage.theme || "";
if (sessionStorage.csrf)
  api("view")
    .then((d) => {
      db = d;
      go(branch() ? 5 : 0);
    })
    .catch(login);
else login();
