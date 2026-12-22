import os, tempfile, secrets, io
from openpyxl import Workbook, load_workbook

tmp = tempfile.TemporaryDirectory()
os.environ["DATABASE_URL"] = os.getenv(
    "EMPTY_TEST_DATABASE_URL", "sqlite:///" + tmp.name + "/test.db"
)
from app import app, init, headers

pwd = secrets.token_urlsafe(18)
app.testing = True
init(pwd)


class Client:
    def __init__(self, name):
        self.c = app.test_client()
        self.h = {"X-Tower": "1"}
        self.d = self.post("login", name=name, password=pwd)
        self.h["X-CSRF"] = self.d["csrf"]

    def post(self, op, expected=200, **p):
        if hasattr(self, "d"):
            p.setdefault("rev", self.d["rev"])
        r = self.c.post(
            "/api/" + op,
            headers=self.h,
            **({"data": p} if "file" in p else {"json": p})
        )
        assert r.status_code == expected, (op, p.keys(), r.status_code, r.json)
        if op == "xlsx":
            return r.data
        if expected == 200 and op not in ["login", "view", "preview"]:
            self.refresh()
        return r.json

    def refresh(self):
        self.d = self.post("view")


a = Client("admin")
assert not a.d["area"], "Use a disposable empty database"
for op, n in [
    ("area", "South"),
    ("supplier", "Yamaha"),
    ("color", "Black"),
    ("warehouse", "Greatwall"),
    ("week", "2026-12-14"),
    ("week", "2026-12-21"),
]:
    a.post(op, name=n)
rows = []
for i, (b, m, n) in enumerate(
    zip(
        ["Koronadal", "General Santos", "Tacurong"],
        ["NMAX", "Mio Gear", "Sniper 155"],
        [20, 15, 10],
    ),
    1,
):
    a.post("branch", name=b, area=1)
    a.post("bike", name=m, supplier=1, code="M" + str(i))
    rows.append(["2026-12-14", b, "South", m, "M" + str(i), "Black", n, ""])


def file():
    wb = Workbook()
    s = wb.active
    s.append(headers)
    for r in rows:
        s.append(r)
    f = io.BytesIO()
    wb.save(f)
    f.seek(0)
    return (f, "plan.xlsx")


assert len(a.post("preview", file=file(), warehouse=1)["preview"]) == 3
a.post("import", file=file(), warehouse=1)
a.post("import", 400, file=file(), warehouse=1)
for i, n in [(2, "wh"), (3, "branch")]:
    a.post("user", name=n, password=pwd, role=i, active=1, branch=1)
w = Client("wh")
b = Client("branch")
assert not w.d["rows"] and not b.d["rows"]
for i in (1, 2, 3):
    a.post("approve", id=i)
w.refresh()
b.refresh()
assert len(b.d["rows"]) == 1 and "logs" not in b.d and len(w.d["rows"]) == 3
b.post("delivery", 403, id=2)
w.post("forward", 403)
w.post("save", 403, id=1)
assert a.c.post("/api/view").status_code == 400


def move(i, s, r, status, dr, expected=200):
    w.post(
        "delivery",
        expected,
        id=i,
        sent=s,
        received=r,
        status=status,
        dr=dr,
        dispatch="2026-12-15" if s else "",
        actual="2026-12-16" if r else "",
        provider="Fleet",
    )


move(1, 21, 0, "Dispatched", "1", 400)
move(1, 10, 0, "Dispatched", "1")
f = dict(
    week=1,
    destination=2,
    items={str(i): dict(qty=q) for i, q in enumerate([5, 5, 2], 1)},
)
a.post("forward", 400, **f)
a.refresh()
a.post("forward", 400, **f)
move(1, 0, 10, "Partially Delivered", "1")
for i, n in enumerate([5, 10, 8], 1):
    move(i, n, n, "Partially Delivered", "DR" + str(i))
a.refresh()
assert [r["remaining"] for r in a.d["rows"]] == [5, 5, 2]
f["items"]["3"]["qty"] = 1
a.post("forward", 400, **f)
a.refresh()
assert not a.d["carry"]
f["items"]["3"]["qty"] = 2
a.post("forward", **f)
a.post("forward", 400, **f)
for i, n in enumerate([10, 5, 8], 4):
    a.post(
        "save", id=next(r["id"] for r in a.d["rows"] if r["origin"] == i - 3), fresh=n
    )
assert [r["total"] for r in sorted(a.d["rows"][3:], key=lambda x: x["origin"])] == [
    15,
    10,
    10,
]
w.refresh()
move(1, 1, 1, "Partially Delivered", "late", 400)
b.refresh()
assert len(b.d["rows"]) == 1 and len(b.d["rows"][0]["history"]) == 3
assert (
    load_workbook(io.BytesIO(b.post("xlsx", rows=[headers]))).active["A1"].value
    == "Week"
)
print("PASS", os.environ["DATABASE_URL"].split(":")[0])
a.post("week", name="2026-12-28")
for r in a.d["rows"][3:]:
    a.post("approve", id=r["id"])
targets = {
    str(r["id"]): dict(qty=1, reason="Revised branch demand") for r in a.d["rows"][3:]
}
a.post("forward", week=2, destination=3, items=targets)
assert sum(r["previous"] for r in a.d["rows"] if r["week"] == 3) == 3
a.post("save", 400, id=1, fresh=100, reason="Closed")
assert len(a.d["carry"]) == 6
print("PASS partial forward and closed lock")
