"""Test mit Wegwerf-Datenbank: python test_admin.py"""
import os, tempfile
os.environ["DATABASE_URL"] = os.getenv("TEST_DB") or "sqlite:///" + tempfile.mktemp(suffix=".db")
from fastapi.testclient import TestClient
import app as A
A.infra.start_backups = lambda *a: None

with TestClient(A.app) as c:
    db = A.SessionLocal()
    def make(name, admin=False):
        u = A.User(username=name, display_name=name, twitch_id=name, twitch_login=name, role="viewer",
                   is_admin=admin, dublonen=250, rum=20, holz=40, kanonen=15, ship_level=1, xp=0)
        db.add(u); db.commit()
        return u.id, A.create_token(u.id)
    boss, bt = make("boss", True)
    pid, pt = make("pirat")
    act = lambda a, t=bt, **k: c.post("/api/admin/action", json={"token": t, "player_id": pid, "action": a, **k}).status_code
    me = lambda: c.get("/api/me", params={"token": pt})
    assert act("give", pt, amount=5) == 403
    assert act("give", amount=100) == 200 and me().json()["dublonen"] == 350
    assert act("ban", reason="Test") == 200 and me().status_code == 403
    assert act("unban") == 200 and me().status_code == 200
    assert c.get("/api/island", params={"token": pt}).status_code == 200
    assert act("reset") == 200 and me().json()["dublonen"] == 250
    wipe = lambda name: c.post("/api/account/delete", json={"token": pt, "confirm": name}).status_code
    assert wipe("falsch") == 400 and wipe("pirat") == 200 and me().status_code == 401
    assert len(c.get("/api/admin/log", params={"token": bt}).json()) == 4
    print("Alle Admin-Tests bestanden")
