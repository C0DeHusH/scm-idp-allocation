import os, secrets, json, io, zipfile, sys, getpass
from datetime import date, datetime, timezone, timedelta
from flask import Flask, request, session, jsonify, send_file
from werkzeug.security import generate_password_hash, check_password_hash
from sqlalchemy import (
    Column,
    Integer,
    String,
    ForeignKey,
    UniqueConstraint,
    create_engine,
    update,
    select,
)
from sqlalchemy.orm import declarative_base, Session
from sqlalchemy.pool import NullPool
from sqlalchemy.exc import IntegrityError
from openpyxl import load_workbook

app = Flask(__name__, static_folder="public/static")
url = os.getenv("DATABASE_URL", "sqlite:///local.db").replace(
    "postgresql://", "postgresql+psycopg://", 1
)
prod = bool(os.getenv("VERCEL") or os.getenv("PRODUCTION"))
app.secret_key = os.getenv("SECRET_KEY") or secrets.token_hex(32)
if prod and (
    not url.startswith("postgresql+psycopg://") or len(os.getenv("SECRET_KEY", "")) < 32
):
    raise RuntimeError("Set PostgreSQL and SECRET_KEY")
app.config.update(
    SESSION_COOKIE_SECURE=prod,
    SESSION_COOKIE_SAMESITE="Strict",
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
    MAX_CONTENT_LENGTH=3500000,
)
engine = create_engine(url, poolclass=NullPool)
Base = declarative_base()


def fk(t, optional=False):
    return Column(Integer, ForeignKey(t + ".id"), nullable=optional, index=True)


def num():
    return Column(Integer, default=0, nullable=False)


def txt():
    return Column(String, default="", nullable=False)


def model(table, unique=(), **fields):
    return type(
        table,
        (Base,),
        dict(
            __tablename__=table,
            id=Column(Integer, primary_key=True),
            __table_args__=(UniqueConstraint(*unique),) if unique else (),
            **fields,
        ),
    )


def master(name, **fields):
    return model(name, ("name",), name=txt(), **fields)


Role = master("roles")
Area = master("areas")
Branch = master("branches", area=fk("areas"))
Supplier = master("suppliers")
Bike = master(
    "motorcycle_models", code=Column(String, unique=True), supplier=fk("suppliers")
)
Color = master("motorcycle_colors")
Warehouse = master("warehouses")
Week = master("allocation_weeks", closed=num())
User = master(
    "users",
    role=fk("roles"),
    branch=fk("branches", True),
    password=txt(),
    active=num(),
    version=num(),
)
A = model(
    "weekly_allocations",
    ("week", "branch", "bike", "color"),
    week=fk("allocation_weeks"),
    branch=fk("branches"),
    bike=fk("motorcycle_models"),
    color=fk("motorcycle_colors"),
    warehouse=fk("warehouses"),
    fresh=num(),
    approved=num(),
    remarks=txt(),
    creator=fk("users"),
    created=txt(),
    updated=txt(),
)
Carry = model(
    "allocation_carry_forward",
    ("source",),
    source=fk("weekly_allocations"),
    target=Column(Integer, ForeignKey("weekly_allocations.id"), unique=True),
    qty=num(),
    reason=txt(),
    destination=fk("allocation_weeks"),
)
D = model(
    "delivery_transactions",
    allocation=fk("weekly_allocations"),
    sent=num(),
    received=num(),
    dr=txt(),
    provider=txt(),
    dispatch=txt(),
    expected=txt(),
    actual=txt(),
    reference=txt(),
)
H = model(
    "delivery_status_history",
    ("transaction_id",),
    transaction_id=fk("delivery_transactions"),
    status=txt(),
    remarks=txt(),
    actor=fk("users"),
    stamp=txt(),
    available=num(),
)
Log = model(
    "audit_logs",
    actor=txt(),
    role=txt(),
    activity=txt(),
    before=txt(),
    after=txt(),
    allocation=fk("weekly_allocations", True),
    remarks=txt(),
    stamp=txt(),
)
Import = model("import_history", actor=txt(), stamp=txt(), filename=txt(), rows=num())
Rev = model("revision", value=num())
masters = dict(
    area=Area,
    branch=Branch,
    supplier=Supplier,
    bike=Bike,
    color=Color,
    warehouse=Warehouse,
    week=Week,
    user=User,
)
statuses = "Pending Allocation|For Picking|Preparing for Dispatch|Ready for Dispatch|Dispatched|In Transit|Delivered|Partially Delivered|Delivery Delayed|Delivery Cancelled".split(
    "|"
)
headers = (
    "Week|Branch|Area|Motorcycle Model|Model Code|Color|New Allocation|Remarks".split(
        "|"
    )
)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def check(ok, msg="Invalid input"):
    if not ok:
        raise ValueError(msg)


def clean(v, required=True):
    s = str(v if v != None else "").strip()
    check((s or not required) and len(s) <= 500, "Missing or long field")
    return s


def qty(v):
    check(
        str(v).isdigit() and 0 <= int(v) <= 1000000,
        "Use whole units from 0 to 1,000,000",
    )
    return int(v)


def data(o):
    return {k: getattr(o, k) for k in o.__table__.columns.keys() if k != "password"}


def add(db, t, **kw):
    o = t(**kw)
    db.add(o)
    db.flush()
    return o


def get(db, t, i):
    o = db.get(t, qty(i))
    check(o, "Unknown record")
    return o


def init(password):
    Base.metadata.create_all(engine)
    with Session(engine) as db, db.begin():
        if db.get(Rev, 1):
            return
        check(len(password) >= 12, "Minimum 12 characters")
        add(db, Rev, id=1)
        for n in ["Admin", "Warehouse", "Branch"]:
            add(db, Role, name=n)
        add(
            db,
            User,
            name="admin",
            role=1,
            active=1,
            password=generate_password_hash(password),
        )
        add(db, Log, actor="setup", activity="Initialize admin", stamp=now())


@app.after_request
def secure(r):
    r.headers.update(
        {
            "Cache-Control": "no-store",
            "X-Frame-Options": "DENY",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
        }
    )
    return r


@app.get("/")
def home():
    return send_file("index.html")


@app.post("/api/<op>")
def api(op):
    try:
        check(request.headers.get("X-Tower") == "1", "Missing request header")
        p = request.get_json() if request.is_json else request.form
        with Session(engine) as db, db.begin():
            if op == "logout":
                session.clear()
                return {}
            if op == "login":
                u = db.scalar(select(User).where(User.name == p["name"]))
                if (
                    not u
                    or not u.active
                    or not check_password_hash(u.password, p["password"])
                ):
                    return {"error": "Invalid login"}, 401
                session.clear()
                session.permanent = True
                session.update(uid=u.id, v=u.version, csrf=secrets.token_hex(24))
            else:
                if (
                    not session.get("csrf")
                    or request.headers.get("X-CSRF") != session["csrf"]
                ):
                    return {"error": "Sign in again"}, 401
            if op not in ["login", "view", "preview", "xlsx"]:
                check(
                    db.execute(
                        update(Rev)
                        .where(Rev.id == 1, Rev.value == qty(p["rev"]))
                        .values(value=Rev.value + 1)
                    ).rowcount
                    == 1,
                    "Data changed. Refresh and review before saving.",
                )
            u = db.get(User, session.get("uid"))
            if not u or not u.active or u.version != session["v"]:
                db.rollback()
                return {"error": "Sign in again"}, 401
            admin = u.role == 1
            role = db.get(Role, u.role).name

            def audit(action, old, new, aid=None, note=""):
                add(
                    db,
                    Log,
                    actor=u.name,
                    role=role,
                    activity=action,
                    before=json.dumps(old, ensure_ascii=False),
                    after=json.dumps(new, ensure_ascii=False),
                    allocation=aid,
                    remarks=note,
                    stamp=now(),
                )

            def allof(t):
                return db.scalars(select(t).order_by(t.id)).all()

            cached = False

            def line(a):
                c = (
                    balances.get(a.id)
                    if cached
                    else db.scalar(select(Carry).where(Carry.target == a.id))
                )
                prev = c.qty if c else 0
                total = prev + a.fresh
                history = [
                    dict(
                        data(d),
                        **{k: v for k, v in data(h).items() if k != "id"},
                        updatedBy=db.get(User, h.actor).name,
                    )
                    for d, h in (
                        events.get(a.id, [])
                        if cached
                        else db.execute(
                            select(D, H)
                            .join(H)
                            .where(D.allocation == a.id)
                            .order_by(D.id)
                        )
                    )
                ]
                delivered = sum(x["received"] for x in history)
                sent = sum(x["sent"] for x in history)
                w = db.get(Week, a.week)
                b = db.get(Branch, a.branch)
                m = db.get(Bike, a.bike)
                return dict(
                    data(a),
                    start=w.name,
                    end=str(date.fromisoformat(w.name) + timedelta(days=6)),
                    closed=w.closed,
                    location=b.name,
                    area=db.get(Area, b.area).name,
                    model=m.name,
                    code=m.code,
                    paint=db.get(Color, a.color).name,
                    depot=db.get(Warehouse, a.warehouse).name,
                    createdBy=db.get(User, a.creator).name,
                    previous=prev,
                    total=total,
                    delivered=delivered,
                    sent=sent,
                    remaining=total - delivered,
                    status=(
                        statuses[6]
                        if total and delivered == total
                        else (
                            statuses[7]
                            if history and history[-1]["status"] == statuses[6]
                            else history[-1]["status"] if history else statuses[0]
                        )
                    ),
                    state=(
                        "Closed" if w.closed else "Approved" if a.approved else "Draft"
                    ),
                    history=history,
                    origin=c.source if c else "",
                )

            if op in ["view", "login"]:
                rev = db.get(Rev, 1).value
                q = select(A).order_by(A.id)
                if not admin:
                    q = q.where(A.approved == 1)
                if u.role == 3:
                    q = q.where(A.branch == u.branch)
                scope = q.with_only_columns(A.id).order_by(None)
                balances = {
                    c.target: c
                    for c in db.scalars(select(Carry).where(Carry.target.in_(scope)))
                }
                events = {}
                for d, h in db.execute(
                    select(D, H).join(H).where(D.allocation.in_(scope)).order_by(D.id)
                ):
                    events.setdefault(d.allocation, []).append((d, h))
                allocations = db.scalars(q).all()
                # Keep referenced objects in the session identity map for the whole snapshot.
                refs = []
                for t, k in [
                    (Week, A.week),
                    (Branch, A.branch),
                    (Bike, A.bike),
                    (Color, A.color),
                    (Warehouse, A.warehouse),
                    (User, A.creator),
                ]:
                    refs.extend(
                        db.scalars(
                            select(t).where(
                                t.id.in_(q.with_only_columns(k).order_by(None))
                            )
                        )
                    )
                refs.extend(
                    db.scalars(
                        select(Area).where(
                            Area.id.in_([x.area for x in refs if isinstance(x, Branch)])
                        )
                    )
                )
                cached = True
                out = dict(
                    rev=rev,
                    csrf=session["csrf"],
                    name=u.name,
                    role=role,
                    rows=[line(a) for a in allocations],
                    statuses=statuses,
                    branch=db.get(Branch, u.branch).name if u.role == 3 else "",
                )
                if admin:
                    for k, t in dict(
                        masters, carry=Carry, logs=Log, imports=Import, roles=Role
                    ).items():
                        out[k] = [data(x) for x in allof(t)]
                return out
            if op == "xlsx":
                from openpyxl import Workbook
                from openpyxl.styles import PatternFill, Font

                wb = Workbook()
                sheet = wb.active
                for row in p["rows"]:
                    sheet.append([str(v) if isinstance(v, str) else v for v in row])
                    for c in sheet[sheet.max_row]:
                        if c.data_type == "f":
                            c.data_type = "s"
                for c in sheet[1]:
                    c.fill = PatternFill("solid", fgColor="123252")
                    c.font = Font(color="FFFFFF", bold=True)
                    sheet.column_dimensions[c.column_letter].width = 24
                sheet.freeze_panes = "A2"
                sheet.auto_filter.ref = sheet.dimensions
                out = io.BytesIO()
                wb.save(out)
                out.seek(0)
                return send_file(out, download_name="Report.xlsx")
            if not admin and not (op == "delivery" and u.role == 2):
                db.rollback()
                return {"error": "Access denied"}, 403
            if op in masters:
                t = masters[op]
                name = clean(p["name"])
                kw = dict(name=name)
                if op == "week":
                    d = date.fromisoformat(name)
                    check(
                        str(d) == name
                        and all(
                            abs((d - date.fromisoformat(w.name)).days) >= 7
                            for w in allof(Week)
                        ),
                        "Overlapping week",
                    )
                if op == "branch":
                    kw.update(area=get(db, Area, p["area"]).id)
                if op == "bike":
                    kw.update(
                        supplier=get(db, Supplier, p["supplier"]).id,
                        code=clean(p["code"]),
                    )
                if op == "user":
                    r = get(db, Role, p["role"]).id
                    kw.update(
                        role=r,
                        branch=get(db, Branch, p["branch"]).id if r == 3 else None,
                        active=int(str(p["active"]) == "1"),
                    )
                    if p.get("password") or not p.get("id"):
                        check(12 <= len(p["password"]) <= 128, "Use 12–128 characters")
                        kw.update(password=generate_password_hash(p["password"]))
                old = {}
                if p.get("id"):
                    check(op != "week")
                    o = get(db, t, p["id"])
                    old = data(o)
                    if op in ("branch", "bike", "color", "warehouse"):
                        check(
                            not db.scalar(select(A.id).where(getattr(A, op) == o.id)),
                            "Referenced master data is locked. Create a new entry.",
                        )
                    if op == "area":
                        check(
                            not db.scalar(
                                select(A.id).join(Branch).where(Branch.area == o.id)
                            ),
                            "Area already in use",
                        )
                    if op == "user":
                        check(
                            o.name == name, "Usernames are permanent for audit history"
                        )
                    if op == "user":
                        check(u.id != o.id or (r == 1 and kw["active"]))
                        o.version += 1
                    for k, v in kw.items():
                        setattr(o, k, v)
                else:
                    o = add(db, t, **kw)
                audit(op, old, data(o), note="Password set" if "password" in kw else "")
            elif op in ["save", "approve", "delete", "delivery"]:
                a = get(db, A, p["id"]) if p.get("id") else None
                if a:
                    check(not db.get(Week, a.week).closed, "Closed week")
                    old = data(a)
                    l = line(a)
                    a.updated = now()
                    if op == "approve":
                        check(not a.approved and l["total"] > 0)
                        a.approved = 1
                    elif op == "delete":
                        check(
                            not a.approved and not l["origin"],
                            "Only independent drafts can be removed",
                        )
                        audit("Delete draft", old, {}, note=clean(p["reason"]))
                        db.delete(a)
                        return {}
                    elif op == "save":
                        a.fresh = qty(p["fresh"])
                        a.remarks = clean(p.get("remarks"), False)
                        check(
                            a.fresh + l["previous"] >= max(l["sent"], a.approved),
                            "Below committed units",
                        )
                        if a.approved:
                            clean(p.get("reason"))
                    else:
                        check(a.approved)
                        s = qty(p["sent"])
                        r = qty(p["received"])
                        status = p["status"]
                        sent = l["sent"] + s
                        done = l["delivered"] + r
                        check(
                            done <= sent <= l["total"],
                            "Check dispatched and delivered totals",
                        )
                        check(status in statuses)
                        allowed = (
                            [6]
                            if done == l["total"]
                            else ([4, 5, 8] if sent > done else [0, 1, 2, 3, 8, 9])
                            + ([7] if done else [])
                        )
                        check(
                            status in [statuses[i] for i in allowed],
                            "Status conflicts with cumulative quantities",
                        )
                        kw = {
                            k: clean(p.get(k), False)
                            for k in [
                                "dr",
                                "reference",
                                "provider",
                                "dispatch",
                                "expected",
                                "actual",
                            ]
                        }
                        for k in ["dispatch", "expected", "actual"]:
                            if kw[k]:
                                date.fromisoformat(kw[k])
                        check(
                            not s or (kw["dispatch"] and kw["provider"] and kw["dr"]),
                            "Dispatch needs date, DR and provider",
                        )
                        check(
                            not r or (kw["actual"] and kw["dr"]),
                            "Receipt needs date and DR",
                        )
                        if s or r:
                            prior = [x for x in l["history"] if x["dr"] == kw["dr"]]
                            check(
                                sum(x["sent"] - x["received"] for x in prior) + s >= r,
                                "Insufficient dispatch on this DR",
                            )
                            check(
                                not s or not any(x["sent"] for x in prior),
                                "DR already dispatched",
                            )
                            if r:
                                check(
                                    kw["actual"]
                                    >= (
                                        kw["dispatch"]
                                        if s
                                        else next(
                                            x["dispatch"] for x in prior if x["sent"]
                                        )
                                    ),
                                    "Receipt before dispatch",
                                )
                        tr = add(db, D, allocation=a.id, sent=s, received=r, **kw)
                        h = add(
                            db,
                            H,
                            transaction_id=tr.id,
                            status=status,
                            remarks=clean(p.get("remarks"), False),
                            actor=u.id,
                            stamp=now(),
                            available=l["total"],
                        )
                        audit(
                            op,
                            {k: l[k] for k in ["status", "sent", "delivered"]},
                            [data(tr), data(h)],
                            a.id,
                            h.remarks,
                        )
                        return {}
                else:
                    check(op == "save")
                    old = {}
                    ids = {
                        k: get(db, masters[k], p[k]).id
                        for k in ["week", "branch", "bike", "color", "warehouse"]
                    }
                    check(not db.get(Week, ids["week"]).closed)
                    a = add(
                        db,
                        A,
                        **ids,
                        fresh=qty(p["fresh"]),
                        remarks=clean(p.get("remarks"), False),
                        creator=u.id,
                        created=now(),
                        updated=now(),
                    )
                audit(op, old, data(a), a.id, clean(p.get("reason"), False))
            elif op == "forward":
                w = get(db, Week, p["week"])
                dest = get(db, Week, p["destination"])
                check(
                    not w.closed
                    and not dest.closed
                    and date.fromisoformat(dest.name) - date.fromisoformat(w.name)
                    == timedelta(days=7),
                    "Select next open week",
                )
                src = db.scalars(select(A).where(A.week == w.id)).all()
                check(
                    src
                    and not any(
                        x.name < w.name
                        and not x.closed
                        and db.scalar(select(A.id).where(A.week == x.id))
                        for x in allof(Week)
                    ),
                    "Close oldest populated week first. Check empty earlier periods.",
                )
                for a in src:
                    l = line(a)
                    check(
                        a.approved and l["sent"] == l["delivered"],
                        "Resolve drafts and in-transit units first",
                    )
                    if not l["remaining"]:
                        continue
                    item = p["items"][str(a.id)]
                    n = qty(item["qty"])
                    check(n <= l["remaining"])
                    reason = clean(item.get("reason"), n != l["remaining"])
                    key = dict(
                        week=dest.id, branch=a.branch, bike=a.bike, color=a.color
                    )
                    target = db.scalar(select(A).filter_by(**key))
                    if n:
                        if not target:
                            target = add(
                                db,
                                A,
                                **key,
                                warehouse=a.warehouse,
                                creator=u.id,
                                created=now(),
                                updated=now(),
                            )
                        check(not target.approved, "Destination must still be draft")
                        target.updated = now()
                    c = add(
                        db,
                        Carry,
                        source=a.id,
                        target=target.id if n else None,
                        qty=n,
                        reason=reason,
                        destination=dest.id,
                    )
                    audit(
                        "Forward", {"remaining": l["remaining"]}, data(c), a.id, reason
                    )
                audit("Close", data(w), dict(data(w), closed=1))
                w.closed = 1
            elif op in ["preview", "import"]:
                f = request.files["file"]
                check(f.filename.lower().endswith(".xlsx"))
                warehouse = get(db, Warehouse, p["warehouse"])
                try:
                    buf = io.BytesIO(f.read())
                    with zipfile.ZipFile(buf) as z:
                        check(sum(i.file_size for i in z.infolist()) < 12000000)
                    book = load_workbook(buf, read_only=True)
                    sheet = book.active
                    check(sheet.max_row <= 1001 and sheet.max_column == 8)
                    rows = list(sheet.values)
                    check(list(rows[0]) == headers and len(rows) > 1)
                except Exception:
                    raise ValueError("Use the eight-column XLSX template, 1–1000 rows")
                seen = set()
                errors = []
                preview = []
                for i, row in enumerate(rows[1:], 2):
                    try:
                        week, b, area, m, code, col, n, note = row
                        if isinstance(week, datetime):
                            week = week.date()

                        def lookup(t, name):
                            x = db.scalar(select(t).where(t.name == clean(name)))
                            check(x, "Unknown " + t.__tablename__)
                            return x

                        w = lookup(Week, week)
                        branch = lookup(Branch, b)
                        bike = lookup(Bike, m)
                        color = lookup(Color, col)
                        check(
                            not w.closed
                            and db.get(Area, branch.area).name == clean(area)
                            and bike.code == clean(code),
                            "Closed week or area/code mismatch",
                        )
                        key = dict(
                            week=w.id, branch=branch.id, bike=bike.id, color=color.id
                        )
                        check(
                            str(key) not in seen
                            and not db.scalar(select(A.id).filter_by(**key)),
                            "Duplicate allocation",
                        )
                        seen.add(str(key))
                        check(qty(n) > 0)
                        remarks = clean(note, False)
                        preview.append([str(week), b, area, m, code, col, n, remarks])
                        if op == "import":
                            a = add(
                                db,
                                A,
                                **key,
                                fresh=qty(n),
                                remarks=remarks,
                                warehouse=warehouse.id,
                                creator=u.id,
                                created=now(),
                                updated=now(),
                            )
                            audit("Import", {}, data(a), a.id)
                    except ValueError as ex:
                        errors.append(f"Row {i}: {ex}")
                check(not errors, " | ".join(errors[:25]))
                if op == "preview":
                    return dict(preview=preview)
                add(
                    db,
                    Import,
                    actor=u.name,
                    stamp=now(),
                    filename=clean(f.filename),
                    rows=len(rows) - 1,
                )
            else:
                raise ValueError("Unknown operation")
            return {}
    except IntegrityError:
        return {"error": "Duplicate or invalid reference"}, 409
    except (ValueError, KeyError, TypeError, OverflowError) as e:
        return {
            "error": str(e) if isinstance(e, ValueError) else "Check input fields"
        }, 400


if __name__ == "__main__":
    if "init" in sys.argv:
        init(os.getenv("ADMIN_PASSWORD") or getpass.getpass("Initial admin password: "))
    else:
        app.run()
