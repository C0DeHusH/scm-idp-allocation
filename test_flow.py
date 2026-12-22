import os, tempfile, secrets, io
from pathlib import Path

tmp = tempfile.TemporaryDirectory()
os.environ.update(
    SECRET_KEY=secrets.token_hex(),
    ADMIN_PASSWORD=secrets.token_hex(),
    DATABASE_URL=os.getenv("TEST_DATABASE_URL", "sqlite:///" + tmp.name + "/test.db"),
)
from app import app, init, load_workbook

app.testing = True
init()
c = app.test_client()
pw = os.environ["ADMIN_PASSWORD"]


def post(op, ok=200, file=None, **p):
    t = c.get("/api/session").json["token"]
    r = c.post(
        "/api/" + op,
        headers={"X-CSRF": t},
        **(
            dict(json=p)
            if file is None
            else dict(data={"file": (io.BytesIO(file), "test.xlsx")})
        )
    )
    assert r.status_code == ok, (op, r.status_code, r.data[:250])
    return r.json if r.is_json else r.data


def data():
    return c.get("/api/data").json


def login(n):
    post("login", name=n, password=pw)


login("admin")
assert c.post("/api/week", json={}).status_code == 403
for i in [1, 2]:
    post("week", name="W" + str(i), start_date="2026-12-0" + str(1 + 7 * (i - 1)))
post("master", table="areas", name="South")
post("master", table="colors", name="Blue")
wb = load_workbook(io.BytesIO(c.get("/api/template").data))
for b, m, n in [
    ("Koronadal", "NMAX", 20),
    ("General Santos", "Mio Gear", 15),
    ("Tacurong", "Sniper 155", 10),
]:
    post("master", table="branches", name=b, area="South")
    post("master", table="models", name=m, code=m)
    wb.active.append(["W1", b, "South", m, m, "Blue", n, ""])
buf = io.BytesIO()
wb.save(buf)
file = buf.getvalue()
assert len(post("preview", file=file)["records"]) == 3
post("import", file=file)
assert len(post("import", file=file)["errors"]) == 3
for role in ["Warehouse", "Branch"]:
    post("user", role=role, name=role, branch="Koronadal", password=pw, active=1)
for a in data()["allocations"]:
    post("approve", id=a["id"], updated=a["updated"])
login("Warehouse")
post("forward", 403)
for a in data()["allocations"]:
    n = {20: 15, 15: 10, 10: 8}[a["qty"]]
    p = dict(
        id=a["id"],
        updated=a["updated"],
        dispatch=n,
        delivered=n,
        dr="D1",
        provider="Fleet",
        dispatch_date="2026-12-01",
        actual="2026-12-02",
        status="Delivered",
    )
    post("delivery", 400, **dict(p, dispatch=30))
    post("delivery", **p)
    post("delivery", 400, **p)
login("Branch")
assert len(data()["allocations"]) == len(data()["deliveries"]) == 1
post("delivery", 403)
login("admin")
a = data()["allocations"]
assert sum(x["remaining"] for x in a) == 12
for fmt in ["pdf", "xlsx", "csv"]:
    assert post(
        "export",
        format=fmt,
        source="allocations",
        fields=["branch", "total"],
        ids=[x["id"] for x in a],
    )
p = dict(
    source="W1",
    destination="W2",
    lines={x["id"]: dict(updated=x["updated"], amount=x["remaining"]) for x in a},
)
post("forward", **p)
post("forward", 400, **p)
for x in data()["allocations"]:
    if x["week"] == "W2":
        post(
            "edit",
            id=x["id"],
            updated=x["updated"],
            qty={"NMAX": 10, "Mio Gear": 5, "Sniper 155": 8}[x["code"]],
        )
assert sum(x["total"] for x in data()["allocations"] if x["week"] == "W2") == 35
print("Workflow passed")
