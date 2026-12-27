"""Test für Datenbank-Update und Fehlerberichte: python test_ops.py"""
import os, tempfile
os.environ["DATABASE_URL"] = os.getenv("TEST_DB") or "sqlite:///" + tempfile.mktemp(suffix=".db")
from fastapi.testclient import TestClient
from sqlalchemy import Column, Integer, MetaData, String, Table, text
import infra, ops
infra.backup = lambda *a, **k: None

eng = infra.make_engine()
old = MetaData(); t = Table("x", old, Column("id", Integer, primary_key=True), Column("name", String)); old.create_all(eng)
with eng.begin() as c: c.execute(t.insert().values(id=1, name="alt"))
new = MetaData(); Table("x", new, Column("id", Integer, primary_key=True), Column("name", String), Column("gold", Integer, default=7))
ops.migrate(eng, new); ops.migrate(eng, new)
with eng.connect() as c: assert tuple(c.execute(text("SELECT id, name, gold FROM x")).one()) == (1, "alt", 7)

import app as A
A.infra.start_backups = lambda *a: None
@A.app.get("/api/boom")
def boom(): raise ValueError("kaputt")
A.app.router.routes.insert(0, A.app.router.routes.pop())
with TestClient(A.app, raise_server_exceptions=False) as c:
    assert c.get("/api/boom").status_code == 500
    assert c.post("/api/client-error", json={"message": "Testfehler"}).status_code == 200
    with A.engine.connect() as con: assert con.execute(text("SELECT COUNT(*) FROM errors")).scalar() >= 2
print("Update und Fehlerberichte bestanden")
