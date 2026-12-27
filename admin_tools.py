"""Admin-Werkzeuge (suchen, sperren, gutschreiben, zurücksetzen, Protokoll) und Kontolöschung."""
import time
from typing import Optional
from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import text

RES = ("dublonen", "rum", "holz", "kanonen")
KEEP = {"id", "username", "display_name", "role", "twitch_id", "twitch_login", "avatar_url", "is_admin", "empire_id"}
START = {"dublonen": 250, "rum": 20, "holz": 40, "kanonen": 15, "ship_level": 1, "xp": 0}

class Action(BaseModel):
    token: str
    player_id: int
    action: str                      # ban | unban | give | reset | delete
    resource: str = "dublonen"
    amount: int = 0
    reason: str = ""

class DeleteMe(BaseModel):
    token: str
    confirm: str

def init(engine):
    with engine.begin() as c:
        c.execute(text("CREATE TABLE IF NOT EXISTS bans (twitch_id VARCHAR(64) PRIMARY KEY, reason VARCHAR(200))"))
        c.execute(text("CREATE TABLE IF NOT EXISTS admin_log (at FLOAT, admin VARCHAR(80), entry VARCHAR(400))"))

def ban_reason(db, user):
    row = db.execute(text("SELECT reason FROM bans WHERE twitch_id = :t"), {"t": user.twitch_id or ""}).first()
    return None if row is None else (row[0] or "ohne Angabe")

def register(A):
    model = {m.class_.__tablename__: m.class_ for m in A.Base.registry.mappers}

    def purge(db, user):
        """Löscht alles, was an diesem Spieler hängt."""
        for table, column in (("expeditions", "user_id"), ("inventory", "user_id"), ("islands", "user_id"),
                              ("streamer_applications", "user_id"), ("market", "seller_id"),
                              ("streamer_codes", "streamer_id")):
            M = model[table]
            db.query(M).filter(getattr(M, column) == user.id).delete(synchronize_session=False)
        C = model["streamer_codes"]
        db.query(C).filter(C.redeemed_by == user.id).update({"redeemed_by": None}, synchronize_session=False)

    def erase(db, user):
        purge(db, user)
        Empire, User, Log = model["empires"], model["users"], model["activity"]
        for emp in db.query(Empire).filter(Empire.owner_id == user.id).all():
            db.query(User).filter(User.empire_id == emp.id).update({"empire_id": None}, synchronize_session="fetch")
            db.delete(emp)
        db.query(Log).filter(Log.text.contains(user.display_name, autoescape=True)).delete(synchronize_session=False)
        db.execute(text("DELETE FROM sessions WHERE uid = :u"), {"u": user.id})
        db.delete(user)

    def require_admin(token, db):
        admin = A.get_user_from_token(token, db)
        if not admin or not admin.is_admin:
            raise HTTPException(403, "Nur Admin")
        return admin

    def note(db, admin, entry):
        db.execute(text("INSERT INTO admin_log VALUES (:a, :n, :e)"),
                   {"a": time.time(), "n": admin.display_name, "e": entry[:400]})

    @A.app.get("/api/admin/search")
    def search(token: str = Query(...), q: str = "", db=Depends(A.get_db)):
        require_admin(token, db)
        U = model["users"]
        found = db.query(U).filter(U.display_name.ilike(f"%{q}%") | U.username.ilike(f"%{q}%")).limit(25).all()
        return [{"id": u.id, "name": u.display_name, "username": u.username, "banned": ban_reason(db, u),
                 **{r: getattr(u, r) for r in RES}} for u in found]

    @A.app.get("/api/admin/log")
    def log(token: str = Query(...), db=Depends(A.get_db)):
        require_admin(token, db)
        rows = db.execute(text("SELECT at, admin, entry FROM admin_log ORDER BY at DESC LIMIT 100"))
        return [{"at": r[0], "admin": r[1], "entry": r[2]} for r in rows]

    @A.app.post("/api/admin/action")
    def action(req: Action, db=Depends(A.get_db)):
        admin = require_admin(req.token, db)
        u = db.get(model["users"], req.player_id)
        if not u:
            raise HTTPException(404, "Spieler nicht gefunden")
        if u.is_admin and req.action != "give":
            raise HTTPException(400, "Das geht nicht beim Admin-Konto")
        entry = f"{req.action}: {u.username} {req.reason}"
        if req.action in ("ban", "unban"):
            if not u.twitch_id:
                raise HTTPException(400, "Kein Twitch-Konto")
            db.execute(text("DELETE FROM bans WHERE twitch_id = :t"), {"t": u.twitch_id})
            if req.action == "ban":
                db.execute(text("INSERT INTO bans VALUES (:t, :r)"), {"t": u.twitch_id, "r": req.reason[:200]})
        elif req.action == "give":
            if req.resource not in RES or not -1_000_000 <= req.amount <= 1_000_000 or not req.amount:
                raise HTTPException(400, "Ungültige Menge oder Ressource")
            setattr(u, req.resource, max(0, (getattr(u, req.resource) or 0) + req.amount))
            entry = f"give: {u.username} {req.amount:+} {req.resource} {req.reason}"
        elif req.action == "reset":
            purge(db, u)
            for c in model["users"].__table__.columns:
                if c.name not in KEEP:
                    d = c.default
                    setattr(u, c.name, START.get(c.name, d.arg if d is not None and d.is_scalar else None))
        elif req.action == "delete":
            entry = f"delete: Konto #{u.id} {req.reason}"  # kein Name: gelöscht ist gelöscht
            erase(db, u)
        else:
            raise HTTPException(400, "Unbekannte Aktion")
        note(db, admin, entry)
        db.commit()
        return {"ok": True}

    @A.app.post("/api/account/delete")
    def delete_me(req: DeleteMe, db=Depends(A.get_db)):
        user = A.get_user_from_token(req.token, db)
        if not user:
            raise HTTPException(401, "Ungültiger Token")
        if user.is_admin:
            raise HTTPException(400, "Das Admin-Konto kann nicht gelöscht werden")
        if req.confirm.strip().lower() != user.username.lower():
            raise HTTPException(400, "Benutzername stimmt nicht")
        erase(db, user)
        db.commit()
        return {"ok": True}
