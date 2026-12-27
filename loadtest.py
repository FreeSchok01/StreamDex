"""Lasttest mit Wegwerf-Datenbank: python loadtest.py [gleichzeitig]"""
import asyncio, os, random, sys, tempfile, threading, time
os.environ["DATABASE_URL"] = "sqlite:///" + tempfile.mktemp(suffix=".db")
import httpx, uvicorn
import app as A

N, BUSY, ROUNDS = 3000, int(sys.argv[1]) if len(sys.argv) > 1 else 300, 6
A.infra.start_backups = lambda *a: None
threading.Thread(target=lambda: uvicorn.run(A.app, port=8099, log_level="critical"), daemon=True).start()
time.sleep(3)
db = A.SessionLocal()
users = [A.User(username=f"u{i}", display_name=f"U{i}", role="viewer", dublonen=500, rum=20, holz=100,
                kanonen=20, ship_level=1, xp=0) for i in range(N)]
db.add_all(users); db.commit()
tokens = [A.create_token(u.id) for u in random.sample(users, BUSY)]
times, errors = [], {}

async def player(client, token):
    calls = [("GET", "/api/me"), ("GET", "/api/routes"), ("GET", "/api/leaderboard"), ("GET", "/api/targets"),
             ("POST", "/api/voyage"), ("POST", "/api/daily")]
    for method, path in random.sample(calls, ROUNDS):
        await asyncio.sleep(random.random() * 3)
        start = time.time()
        try:
            r = await client.request(method, path, **({"json": {"token": token}} if method == "POST" else {"params": {"token": token}}))
            code = r.status_code
        except Exception as e:
            code = type(e).__name__
        times.append(time.time() - start)
        if code != 200 and not (path == "/api/daily" and code == 400):
            errors[f"{path} {code}"] = errors.get(f"{path} {code}", 0) + 1

async def main():
    limits = httpx.Limits(max_connections=BUSY)
    async with httpx.AsyncClient(base_url="http://127.0.0.1:8099", timeout=30, limits=limits) as c:
        start = time.time()
        await asyncio.gather(*(player(c, t) for t in tokens))
    times.sort()
    print(f"{N} Konten, {BUSY} gleichzeitig: {len(times)} Anfragen in {time.time() - start:.0f}s")
    print(f"Median {times[len(times)//2]*1000:.0f} ms, 95% unter {times[int(len(times)*.95)]*1000:.0f} ms, Fehler: {errors or 'keine'}")

asyncio.run(main())
