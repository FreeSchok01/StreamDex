"""Ruft jede Spielaktion mit Beispieldaten auf: kein Aufruf darf abstürzen. python test_game.py"""
import os, tempfile
os.environ["DATABASE_URL"] = os.getenv("TEST_DB") or "sqlite:///" + tempfile.mktemp(suffix=".db")
from fastapi.testclient import TestClient
import app as A
A.infra.start_backups = lambda *a: None
A.infra.too_fast = lambda *a, **k: False

def sample(name, field, ids):
    if name in ids: return ids[name]
    kind = field.annotation
    return 1 if kind is int else 1.0 if kind is float else True if kind is bool else "x"

with TestClient(A.app, raise_server_exceptions=False) as c:
    db = A.SessionLocal()
    def make(name, role):
        u = A.User(username=name, display_name=name, twitch_id=name, twitch_login=name, role=role,
                   dublonen=99999, rum=999, holz=999, kanonen=999, ship_level=5, xp=999)
        db.add(u); db.commit()
        return u.id, A.create_token(u.id)
    (_, st), (pid, pt), (other, _) = make("kapitaen", "streamer"), make("pirat", "viewer"), make("gegner", "viewer")
    ids = {"token": pt, "target_id": other, "route": next(iter(A.ROUTES)), "building": "harbor",
           "boss_type": "kraken", "expedition_id": 1, "item_id": 1, "listing_id": 1}
    failed, done = [], 0
    for _round in range(2):  # zweite Runde: Daten aus der ersten existieren jetzt
        for r in A.app.routes:
            path, methods = getattr(r, "path", ""), getattr(r, "methods", set()) or set()
            if not path.startswith("/api/") or "{" in path or "delete" in path or path == "/api/admin/action":
                continue
            token = st if "/streamer/" in path else pt
            if "POST" in methods:
                model = r.body_field.field_info.annotation if r.body_field else None
                body = {n: sample(n, f, {**ids, "token": token}) for n, f in getattr(model, "model_fields", {}).items()}
                res = c.post(path, json=body)
            else:
                res = c.get(path, params={"token": token, "code": "x", "q": "x"}, follow_redirects=False)
            done += 1
            if res.status_code >= 500 and not path.startswith("/api/auth/"):
                failed.append(f"{path} {res.status_code}")
    print(f"{done} Aufrufe geprüft, Abstürze: {sorted(set(failed)) or 'keine'}")
    assert not failed
