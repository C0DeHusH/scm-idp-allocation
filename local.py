"""Local-only launcher. Never expose the development server to the network."""

import os, secrets, getpass, threading, webbrowser
from pathlib import Path

os.chdir(Path(__file__).parent)
os.environ["SECRET_KEY"] = secrets.token_hex(32)
os.environ["DATABASE_URL"] = "sqlite:///tower.db"
from app import app, init, db, text

with db.connect() as c:
    first = (
        not c.execute(
            text("select name from sqlite_master where type='table' and name='users'")
        ).first()
        or not c.execute(text("select name from users")).first()
    )
if first:
    while True:
        pw = getpass.getpass("Choose admin password (12+ characters): ")
        if len(pw) >= 12 and pw == getpass.getpass("Confirm password: "):
            os.environ["ADMIN_PASSWORD"] = pw
            break
init()
print("Open http://127.0.0.1:5050 and sign in as admin.")
threading.Timer(1.5, lambda: webbrowser.open("http://127.0.0.1:5050")).start()
app.run(host="127.0.0.1", port=5050, debug=False)
