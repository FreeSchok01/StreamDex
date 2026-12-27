"""Fundament: Datenbank, dauerhafte Logins, Klick-Bremse, Backups."""
import hashlib, os, sqlite3, threading, time
from collections import defaultdict, deque
from pathlib import Path
from sqlalchemy import create_engine, event, text

URL = os.getenv("DATABASE_URL", "sqlite:///./corsairdex.db")
SESSION_DAYS = 90

def make_engine():
    sqlite = URL.startswith("sqlite")
    engine = create_engine(URL, pool_size=20, max_overflow=40, pool_pre_ping=True,
                           connect_args={"check_same_thread": False, "timeout": 30} if sqlite else {})
    if sqlite:
        @event.listens_for(engine, "connect")
        def pragmas(conn, _):
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
    return engine

_hash = lambda t: hashlib.sha256(t.encode()).hexdigest()  # nie den Token selbst speichern

def init_sessions(engine):
    with engine.begin() as c:
        c.execute(text("CREATE TABLE IF NOT EXISTS sessions (hash VARCHAR(64) PRIMARY KEY, uid INTEGER, created FLOAT)"))
        c.execute(text("DELETE FROM sessions WHERE created < :t"), {"t": time.time() - SESSION_DAYS * 86400})

def save_session(engine, token, uid):
    with engine.begin() as c:
        c.execute(text("INSERT INTO sessions VALUES (:h, :u, :t)"), {"h": _hash(token), "u": uid, "t": time.time()})

def session_uid(db, token):
    row = db.execute(text("SELECT uid FROM sessions WHERE hash = :h AND created > :t"),
                     {"h": _hash(token or ""), "t": time.time() - SESSION_DAYS * 86400}).first()
    return row[0] if row else None

_hits = defaultdict(deque)

def too_fast(uid, limit=80, window=10):
    q, now = _hits[uid], time.time()
    while q and q[0] < now - window:
        q.popleft()
    q.append(now)
    return len(q) > limit

def backup(folder="backups", keep=28):
    if not URL.startswith("sqlite:///"):
        return None  # PostgreSQL: pg_dump per Cronjob
    Path(folder).mkdir(exist_ok=True)
    target = Path(folder) / time.strftime("corsairdex-%Y%m%d-%H%M%S.db")
    src, dst = sqlite3.connect(URL[10:]), sqlite3.connect(target)
    with dst:
        src.backup(dst)
    src.close(); dst.close()
    for old in sorted(Path(folder).glob("corsairdex-*.db"))[:-keep]:
        old.unlink()
    return target

def start_backups(hours=6):
    def loop():
        while True:
            try:
                backup()
            except Exception as e:
                print("[BACKUP] Fehler:", e)
            time.sleep(hours * 3600)
    threading.Thread(target=loop, daemon=True).start()
