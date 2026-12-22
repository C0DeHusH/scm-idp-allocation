import os, secrets, json, time, io, zipfile, csv
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from flask import Flask, session, request, g, abort, send_file, jsonify
from sqlalchemy import create_engine, text, event
from sqlalchemy.pool import NullPool
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash, check_password_hash
from openpyxl import Workbook, load_workbook

app = Flask(__name__)
prod = bool(os.getenv("VERCEL") or os.getenv("PRODUCTION"))
url = (
    os.getenv("DATABASE_URL", "sqlite:///tower.db")
    .replace("postgres://", "postgresql://")
    .replace("postgresql://", "postgresql+psycopg://")
)
if prod and not url.startswith("postgresql+psycopg://"):
    raise RuntimeError("Set DATABASE_URL")
app.config.update(
    SECRET_KEY=os.environ["SECRET_KEY"],
    SESSION_COOKIE_SECURE=prod,
    SESSION_COOKIE_SAMESITE="Strict",
    MAX_CONTENT_LENGTH=4000000,
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
)
db = create_engine(url, poolclass=NullPool)
if url.startswith("sqlite"):

    @event.listens_for(db, "connect")
    def fk(c, _):
        c.execute("PRAGMA foreign_keys=ON")


def run(sql, **kw):
    return g.c.execute(text(sql), kw)


def rows(sql, **kw):
    return [dict(x) for x in run(sql, **kw).mappings()]


def one(sql, **kw):
    r = rows(sql, **kw)
    return r[0] if r else {}


def put(table, **kw):
    run(
        "insert into "
        + table
        + " ("
        + ",".join(kw)
        + ") values ("
        + ",".join(":" + k for k in kw)
        + ")",
        **kw,
    )


def check(ok, msg="Invalid or missing input"):
    if not ok:
        raise ValueError(msg)


def val(x):
    v = str(x if x is not None else "").strip()
    check(v and len(v) <= 500)
    return v


def num(x):
    v = val(x)
    check(
        v.isdecimal() and int(v) <= 100000000,
        "Enter a nonnegative whole quantity up to 100 million",
    )
    return int(v)


def uid():
    return secrets.token_hex(12)


def now():
    return datetime.now(timezone.utc).isoformat()


def audit(action, id="", old=None, new=None, reason=""):
    put(
        "audit",
        actor=g.u["name"],
        role=g.u["role"],
        activity=action,
        id=id,
        old_value=json.dumps(old),
        new_value=json.dumps(new),
        remarks=reason,
        stamp=now(),
    )


def init():
    with app.app_context(), db.begin() as g.c:
        for sql in Path(__file__).with_name("schema.sql").read_text().split(";"):
            if sql.strip():
                run(sql)
        if not one("select name from users"):
            pw = os.environ["ADMIN_PASSWORD"]
            check(len(pw) >= 12)
            put(
                "users", name="admin", password=generate_password_hash(pw), role="Admin"
            )


if __name__ == "__main__":
    init()


@app.get("/")
def home():
    return app.send_static_file("index.html")


@app.after_request
def headers(r):
    r.headers.update(
        {
            "Cache-Control": "no-store",
            "X-Frame-Options": "DENY",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'",
        }
    )
    return r


statuses = "Pending Allocation|For Picking|Preparing for Dispatch|Ready for Dispatch|Dispatched|In Transit|Delivered|Partially Delivered|Delivery Delayed|Delivery Cancelled".split(
    "|"
)
cols = (
    "Week|Branch|Area|Motorcycle Model|Model Code|Color|New Allocation|Remarks".split(
        "|"
    )
)
master = ["areas", "branches", "models", "colors", "warehouses", "suppliers"]
query = """select a.*,b.area,m.name as model,w.start_date,w.end_date,w.closed,a.qty+a.previous as total,a.qty+a.previous-a.received as remaining,a.sent-a.received as transit from allocations a join branches b on b.name=a.branch join models m on m.code=a.code join weeks w on w.name=a.week """


def visible():
    role = g.u["role"]
    return (
        ""
        if role == "Admin"
        else " where a.approved=1"
        + (" and a.branch=:branch" if role == "Branch" else "")
    )


def data():
    kw = {"branch": g.u["branch"]}
    out = dict(
        user=g.u,
        statuses=statuses,
        weeks=rows("select * from weeks order by start_date desc"),
        allocations=rows(
            query + visible() + " order by start_date desc,a.branch,a.code", **kw
        ),
        deliveries=rows(
            "select d.*,a.branch,a.week,a.code,a.color,a.qty+a.previous as allocated,m.name as model from deliveries d join allocations a on a.id=d.id join models m on a.code=m.code"
            + visible()
            + " order by d.stamp desc",
            **kw,
        ),
    )
    if g.u["role"] == "Admin":
        for t in master + ["carry", "imports", "audit"]:
            out[t] = rows(
                "select * from "
                + t
                + (
                    " order by stamp desc"
                    if t in ["carry", "imports", "audit"]
                    else " order by 1"
                )
            )
        out["users"] = rows("select name,role,branch,active from users")
    return out


@app.route("/api/<op>", methods=["GET", "POST"])
def api(op):
    try:
        with db.begin() as g.c:
            if op == "session":
                return dict(
                    token=session.setdefault("token", uid()), name=session.get("name")
                )
            if request.method == "POST":
                if (
                    not session.get("token")
                    or request.headers.get("X-CSRF") != session["token"]
                ):
                    abort(403)
                if op == "logout":
                    session.clear()
                    return {}
                if op == "login":
                    p = request.json
                    name = val(p["name"])
                    run("delete from attempts where stamp<:s", s=int(time.time()) - 300)
                    if (
                        one("select count(*) as n from attempts where name=:n", n=name)[
                            "n"
                        ]
                        >= 10
                    ):
                        return {"error": "Retry in five minutes"}, 429
                    u = one("select * from users where active=1 and name=:n", n=name)
                    if not u or not check_password_hash(u["password"], p["password"]):
                        put("attempts", name=name, stamp=int(time.time()))
                        return {"error": "Invalid login"}, 401
                    session.clear()
                    session.update(name=name, version=u["version"], token=uid())
                    session.permanent = True
                    return {}
                # Serialize business writes and re-read state inside the transaction.
                run("update mutex set id=1 where id=1")
            g.u = one(
                "select name,role,branch,version from users where active=1 and name=:n and version=:v",
                n=session.get("name"),
                v=session.get("version"),
            )
            if not g.u:
                abort(401)
            if op == "data":
                return data()
            if op == "template" and g.u["role"] == "Admin":
                return download([cols], "xlsx")
            if request.method != "POST":
                abort(405)
            if op == "export":
                return export(request.json)
            if op == "delivery" and g.u["role"] in ["Admin", "Warehouse"]:
                return delivery(request.json)
            if g.u["role"] != "Admin":
                abort(403)
            if op in ["preview", "import"]:
                return upload(op)
            return admin(op, request.json)
    except IntegrityError:
        return {
            "error": "Duplicate, unknown reference or invalid balance. No changes saved."
        }, 409
    except (ValueError, KeyError, TypeError, OverflowError) as e:
        return {"error": str(e) or "Invalid input"}, 400


def key(p):
    return {k: val(p[k]) for k in ["week", "branch", "code", "color"]}


def find(k):
    return one(
        "select * from allocations where week=:week and branch=:branch and code=:code and color=:color",
        **k,
    )


def create(p, prev=0):
    k = key(p)
    check(
        one("select name from weeks where name=:week and closed=0", **k),
        "Select an open week",
    )
    id = uid()
    put(
        "allocations",
        **k,
        id=id,
        previous=prev,
        qty=num(p["qty"]),
        remarks=p.get("remarks", ""),
        warehouse=p.get("warehouse") or None,
        supplier=p.get("supplier") or None,
        creator=g.u["name"],
        created=now(),
        updated=now(),
    )
    audit("Create", id, new=p)
    return id


def get(id):
    a = one(query + " where a.id=:id", id=id)
    check(a and not a["closed"], "Allocation unavailable or closed")
    return a


def admin(op, p):
    if op == "create":
        return dict(id=create(p))
    if op == "week":
        start = date.fromisoformat(p["start_date"])
        end = start + timedelta(days=6)
        check(
            not one(
                "select name from weeks where start_date<=:e and end_date>=:s",
                s=str(start),
                e=str(end),
            ),
            "Overlapping week",
        )
        put("weeks", name=val(p["name"]), start_date=str(start), end_date=str(end))
    elif op == "master":
        t = p["table"]
        check(t in master)
        extra = {"branches": ["area"], "models": ["code"]}.get(t, [])
        put(t, name=val(p["name"]), **{k: val(p[k]) for k in extra})
    elif op == "user":
        name = val(p["name"])
        check(name != g.u["name"], "Use a second admin to change your account")
        old = one("select name,role,branch,active from users where name=:n", n=name)
        pw = p.pop("password", "")
        check((old and not pw) or len(pw) >= 12, "Use at least 12 characters")
        args = dict(
            name=name,
            role=p["role"],
            branch=p.get("branch") if p["role"] == "Branch" else None,
            active=int(p["active"]),
        )
        check(args["active"] in [0, 1])
        if pw:
            args["password"] = generate_password_hash(pw)
        if old:
            run(
                "update users set active=:active,role=:role,branch=:branch,version=version+1"
                + (",password=:password" if pw else "")
                + " where name=:name",
                **args,
            )
        else:
            put("users", **args)
        audit(op, name, old, dict(p, password_changed=bool(pw)))
        return {}
    elif op == "forward":
        return forward(p)
    else:
        id = p["id"]
        a = get(id)
        check(a["updated"] == p["updated"], "Record changed. Refresh first.")
        if op == "approve":
            check(not a["approved"] and a["total"] > 0)
            run(
                "update allocations set approved=1,updated=:t where id=:id",
                t=now(),
                id=id,
            )
        elif op == "edit":
            if a["approved"]:
                val(p["reason"])
            q = num(p["qty"])
            check(q + a["previous"] >= a["sent"], "Below dispatch total")
            status = a["status"]
            if a["received"]:
                status = (
                    "Delivered"
                    if q + a["previous"] == a["received"]
                    else "Partially Delivered"
                )
            run(
                "update allocations set qty=:q,warehouse=:w,supplier=:s,remarks=:r,status=:st,updated=:t where id=:id",
                q=q,
                w=p.get("warehouse") or None,
                s=p.get("supplier") or None,
                r=p.get("remarks", ""),
                st=status,
                t=now(),
                id=id,
            )
        elif op == "delete":
            check(not a["approved"] and not a["previous"])
            run("delete from allocations where id=:id", id=id)
        else:
            abort(404)
        audit(op, id, a, p, p.get("reason", ""))
        return {}
    audit(op, new=p)
    return {}


def forward(p):
    src = one("select * from weeks where name=:n and closed=0", n=p["source"])
    check(
        src
        and one(
            "select name from weeks where name=:n and closed=0 and start_date=:d",
            n=p["destination"],
            d=str(date.fromisoformat(src["end_date"]) + timedelta(days=1)),
        ),
        "Choose an open source and the immediately following week",
    )
    items = rows(query + " where a.week=:w", w=src["name"])
    check(
        items and set(p["lines"]) == {a["id"] for a in items}, "Review all rows again"
    )
    for a in items:
        id = a["id"]
        line = p["lines"][id]
        check(
            a["approved"] and not a["transit"] and line["updated"] == a["updated"],
            "Approve drafts, reconcile shipments and reload the review",
        )
        n = num(line["amount"])
        r = a["remaining"]
        reason = line.get("reason", "")
        check(n <= r, "Cannot exceed remaining units")
        if n != r:
            val(reason)
        k = dict(key(a), week=p["destination"])
        target = None
        if n:
            b = find(k)
            if b:
                check(
                    not b["previous"] and not b["approved"],
                    "Destination must be a draft without previous balance",
                )
                target = b["id"]
                run(
                    "update allocations set previous=:n,updated=:t where id=:id",
                    n=n,
                    t=now(),
                    id=target,
                )
            else:
                target = create(
                    dict(k, qty=0, warehouse=a["warehouse"], supplier=a["supplier"]), n
                )
        put(
            "carry",
            id=id,
            target=target,
            destination=k["week"],
            balance=r,
            amount=n,
            reason=reason,
            actor=g.u["name"],
            stamp=now(),
        )
        audit("Forward", id, r, dict(target=target, amount=n, week=k["week"]), reason)
    run("update weeks set closed=1 where name=:n", n=src["name"])
    audit("Close", src["name"], 0, 1)
    return {}


def delivery(p):
    a = get(p["id"])
    check(a["approved"] and p["updated"] == a["updated"], "Refresh allocation first")
    d = num(p["dispatch"])
    r = num(p["delivered"])
    st = p["status"]
    check(
        st in statuses and a["sent"] + d <= a["total"] and r <= a["transit"] + d,
        "Invalid dispatch or receipt balance",
    )
    fields = {
        k: p.get(k, "").strip()
        for k in [
            "dispatch_date",
            "expected",
            "actual",
            "dr",
            "shipment",
            "provider",
            "remarks",
        ]
    }
    for k in ["dispatch_date", "expected", "actual"]:
        if fields[k]:
            fields[k] = date.fromisoformat(fields[k]).isoformat()
    if d or r:
        for k in ["dr", "provider", "dispatch_date"]:
            val(fields[k])
    if r:
        check(
            fields["actual"] >= fields["dispatch_date"],
            "Enter receipt date on or after dispatch",
        )
    if d or r:
        history = one(
            "select coalesce(sum(dispatch-delivered),0) as n from deliveries where id=:id and dr=:dr",
            id=a["id"],
            dr=fields["dr"],
        )
        check(history["n"] + d >= r, "Receipt exceeds dispatch for this DR")
    left = a["remaining"] - r
    moving = a["transit"] + d - r
    if not left:
        st = "Delivered"
    elif r:
        st = "Partially Delivered"
    else:
        check(
            st != "Delivered"
            and (st != "Partially Delivered" or a["received"])
            and (st not in ["Dispatched", "In Transit"] or moving)
            and (st not in statuses[:4] + ["Delivery Cancelled"] or not moving),
            "Status conflicts with shipment",
        )
    check(a["remaining"] > 0, "Already delivered")
    put(
        "deliveries",
        event=uid(),
        id=a["id"],
        dispatch=d,
        delivered=r,
        status=st,
        **fields,
        actor=g.u["name"],
        stamp=now(),
    )
    run(
        "update allocations set sent=sent+:d,received=received+:r,status=:s,updated=:t where id=:id",
        d=d,
        r=r,
        s=st,
        t=now(),
        id=a["id"],
    )
    audit("Delivery", a["id"], a, dict(p, status=st), fields["remarks"])
    return {}


def upload(op):
    f = request.files["file"]
    try:
        with zipfile.ZipFile(f) as z:
            check(sum(i.file_size for i in z.infolist()) < 24000000)
        f.seek(0)
        ws = load_workbook(f, read_only=True).active
        check(ws.max_column == 8 and ws.max_row <= 5001)
        it = ws.values
        check(list(next(it)) == cols)
    except Exception:
        raise ValueError(
            "Use the unchanged eight-column XLSX template with up to 5,000 rows"
        )
    seen = set()
    valid = []
    errors = []
    branches = {x["name"]: x["area"] for x in rows("select * from branches")}
    models = {x["code"]: x["name"] for x in rows("select * from models")}
    colors = {x["name"] for x in rows("select * from colors")}
    weeks = {x["name"] for x in rows("select name from weeks where closed=0")}
    for i, line in enumerate(it, 2):
        if all(x is None for x in line):
            continue
        try:
            w, b, area, m, c, color, q = map(val, line[:7])
            check(w in weeks, "Unknown or closed week")
            check(branches.get(b) == area, "Check branch and area")
            check(models.get(c) == m and color in colors, "Check model, code and color")
            p = dict(
                week=w,
                branch=b,
                code=c,
                color=color,
                qty=num(q),
                remarks=str(line[7] or ""),
            )
            k = (w, b, c, color)
            check(
                k not in seen and not find(key(p)),
                "Duplicate allocation. Edit existing drafts separately.",
            )
            seen.add(k)
            valid.append(p)
        except ValueError as e:
            errors.append(f"Row {i}: {e}")
    if op == "preview" or errors:
        return dict(records=valid, errors=errors)
    check(valid, "Empty workbook")
    for p in valid:
        create(p)
    put(
        "imports",
        filename=f.filename,
        actor=g.u["name"],
        records=len(valid),
        stamp=now(),
    )
    audit("Import", new=[f.filename, len(valid)])
    return {}


def export(p):
    # Export only data visible to the signed-in user, selected by row IDs.
    source = p["source"]
    check(source in ["allocations", "deliveries", "carry"])
    available = data().get(source, [])
    ids = set(p["ids"])
    keyfield = "event" if source == "deliveries" else "id"
    selected = [a for a in available if a[keyfield] in ids]
    check(selected, "No matching rows")
    fields = [k for k in p["fields"] if k in selected[0]]
    check(fields, "Select columns")
    return download([fields] + [[x[k] for k in fields] for x in selected], p["format"])


def download(lines, fmt):
    out = io.BytesIO()
    if fmt == "pdf":
        from reportlab.pdfgen.canvas import Canvas
        from reportlab.lib.utils import simpleSplit

        pdf = Canvas(out, pagesize=(842, 595))
        for i, row in enumerate(lines[1:], 1):
            if i == 1 or y < 145:
                if i > 1:
                    pdf.showPage()
                pdf.setFont("Helvetica-Bold", 16)
                pdf.drawString(30, 555, "SCM   /   Weekly allocation and delivery")
                y = 525
            pdf.setFont("Helvetica", 10)
            for line in simpleSplit(
                str(i)
                + ".   "
                + "    |    ".join(
                    f"{k}: {v}" for k, v in zip(lines[0], row) if v != None
                ),
                "Helvetica",
                10,
                775,
            ):
                if y < 30:
                    pdf.showPage()
                    pdf.setFont("Helvetica", 10)
                    y = 550
                pdf.drawString(30, y, line)
                y -= 14
            y -= 14
        pdf.save()
    else:
        clean = [
            [
                (
                    "'" + v
                    if isinstance(v, str)
                    and v.lstrip().startswith(("=", "+", "-", "@"))
                    else v
                )
                for v in row
            ]
            for row in lines
        ]
        if fmt == "xlsx":
            wb = Workbook()
            ws = wb.active
            for row in clean:
                ws.append(row)
            ws.freeze_panes = "A2"
            from openpyxl.utils import get_column_letter

            for i in range(len(lines[0])):
                ws.column_dimensions[get_column_letter(i + 1)].width = 24
            wb.save(out)
        else:
            check(fmt == "csv")
            buf = io.StringIO()
            csv.writer(buf).writerows(clean)
            out.write(buf.getvalue().encode("utf-8-sig"))
    out.seek(0)
    return send_file(out, download_name="Weekly_Allocation." + fmt, as_attachment=True)
