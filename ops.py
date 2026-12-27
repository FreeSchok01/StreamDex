"""Datenbank-Updates ohne Datenverlust und gesammelte Fehlerberichte."""
import time, traceback
from fastapi import Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import inspect, text
import infra

def migrate(engine, metadata):
    """Ergänzt neue Tabellen und Spalten, vorhandene Daten bleiben. Löschen/Umbenennen macht es nicht."""
    existing = inspect(engine)
    missing = [(t, c) for t in metadata.tables.values() if existing.has_table(t.name)
               for c in t.columns if c.name not in {x["name"] for x in existing.get_columns(t.name)}]
    if missing:
        infra.backup()  # erst sichern, dann ändern
    q = engine.dialect.identifier_preparer.quote
    with engine.begin() as con:
        for table, col in missing:
            con.execute(text(f"ALTER TABLE {q(table.name)} ADD COLUMN {q(col.name)} {col.type.compile(engine.dialect)}"))
            if col.default is not None and col.default.is_scalar:
                con.execute(table.update().values({col.name: col.default.arg}))
            print(f"[MIGRATION] {table.name}.{col.name} ergänzt")
    metadata.create_all(engine)
    with engine.begin() as con:
        con.execute(text("CREATE TABLE IF NOT EXISTS errors (msg VARCHAR(600) PRIMARY KEY, hits INTEGER, last FLOAT)"))

def record(engine, msg):
    msg = msg[:600]
    try:
        with engine.begin() as con:
            p = {"m": msg, "t": time.time()}
            if not con.execute(text("UPDATE errors SET hits = hits + 1, last = :t WHERE msg = :m"), p).rowcount:
                if con.execute(text("SELECT COUNT(*) FROM errors")).scalar() < 500:  # Schutz vor Zumüllen
                    con.execute(text("INSERT INTO errors VALUES (:m, 1, :t)"), p)
    except Exception as e:
        print("[FEHLERLOG]", e)

class ClientError(BaseModel):
    message: str
    page: str = ""

def register(A):
    @A.app.exception_handler(Exception)
    async def crashed(request: Request, exc: Exception):
        last = traceback.extract_tb(exc.__traceback__)[-1]
        record(A.engine, f"Server {request.method} {request.url.path}: {type(exc).__name__} in {last.name}, Zeile {last.lineno}")
        return JSONResponse({"detail": "Da ist etwas schiefgelaufen. Der Fehler wurde gemeldet."}, 500)

    @A.app.post("/api/client-error")
    def client_error(req: ClientError, request: Request):
        ip = request.client.host if request.client else "?"
        if not infra.too_fast("err:" + ip, limit=5, window=60):
            record(A.engine, f"Browser {req.page[:60]}: {req.message[:400]}")
        return {"ok": True}

    @A.app.get("/api/admin/errors")
    def errors(token: str = Query(...), db=Depends(A.get_db)):
        admin = A.get_user_from_token(token, db)
        if not admin or not admin.is_admin:
            raise HTTPException(403, "Nur Admin")
        rows = db.execute(text("SELECT msg, hits, last FROM errors ORDER BY last DESC LIMIT 50"))
        return [{"msg": r[0], "hits": r[1], "last": r[2]} for r in rows]
