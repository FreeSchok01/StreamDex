"""90-Tage-Reise und Abgrund. Zustand liegt in stats_json["voyage"] (keine DB-Migration)."""
import json, random, time, datetime
from pathlib import Path

C = json.loads((Path(__file__).parent / "voyage.json").read_text(encoding="utf-8"))

TIERS = [(150, 200), (500, 500), (1200, 1200)]  # (Taten der ganzen Crew, Gold)

def week_id():
    return "%d-%d" % tuple(datetime.date.today().isocalendar())[:2]

def add_week(stats, n=1):
    w = stats.get("week") or {}
    if w.get("id") != week_id():
        w = {"id": week_id(), "points": 0, "claimed": []}
    w["points"] += n
    stats["week"] = w

def run(user, stats, action, others=()):
    v = stats.setdefault("voyage", {"start": time.time(), "chapter": 0, "ruhm": 0, "record": 0})
    today = datetime.date.today().isoformat()
    count = lambda k: int(stats.get(k, 0))

    def pay(gold, rum=0, ruhm=0):
        user.dublonen += gold
        user.rum += rum
        before = v["ruhm"] // 100
        v["ruhm"] += ruhm
        for rank in range(before + 1, v["ruhm"] // 100 + 1):
            user.dublonen += 100 + rank * 20

    if v.get("day") != today:
        # nur Aufgaben, deren System der Spieler schon kennt
        pool = [d for d in C["daily"] if d[0] in ("expeditions", "chests", "dives") or count(d[0])]
        rng = random.Random(f"{today}-{user.id}")
        rng.shuffle(pool)
        picks = rng.sample(list(dict(pool).items()), 3)
        v.update(day=today, dives_left=3, dive=None,
                 tasks=[{"key": k, "goal": g, "base": count(k), "done": False} for k, g in picks])

    def chapter():
        n = v["chapter"]
        season, i = divmod(n, len(C["chapters"]))
        name, story, goals = C["chapters"][i]
        goals = {k: int(g * (1 + season * .5)) for k, g in goals.items()}
        if v.get("base_for") != n:
            v["base_for"], v["base"] = n, {k: count(k) for k in goals}
        return name, story, goals, season

    msg = ""
    name, story, goals, season = chapter()
    opens_in = max(0, int((v["start"] + v["chapter"] * 7 * 86400 - time.time()) / 86400 + .999))
    kind, _, arg = action.partition(":")
    if kind == "task" and arg.isdigit() and int(arg) < 3:
        t = v["tasks"][int(arg)]
        if not t["done"] and count(t["key"]) - t["base"] >= t["goal"]:
            t["done"] = True
            pay(60, 2, 40)
            msg = "Tagesauftrag erfüllt: +60 Dublonen, +2 Rum, +40 Ruhm"
    elif kind == "chapter" and not opens_in and all(count(k) - v["base"][k] >= g for k, g in goals.items()):
        gold = 300 + v["chapter"] * 100
        pay(gold, 10, 200)
        v["chapter"] += 1
        msg = f"Kapitel „{name}“ geschafft: +{gold} Dublonen"
        name, story, goals, season = chapter()
        opens_in = max(0, int((v["start"] + v["chapter"] * 7 * 86400 - time.time()) / 86400 + .999))
    elif kind == "crew" and arg in ("0", "1", "2"):
        add_week(stats, 0)
        w, i = stats["week"], int(arg)
        total = sum(s.get("week", {}).get("points", 0) for s in (stats, *others) if s.get("week", {}).get("id") == w["id"])
        if w["points"] >= 5 and i not in w["claimed"] and total >= TIERS[i][0]:
            w["claimed"].append(i)
            pay(TIERS[i][1], 5, 50)
            msg = f"Crew-Truhe geöffnet: +{TIERS[i][1]} Dublonen"
    elif kind == "dive":
        d = v["dive"]
        if arg == "start" and not d and v["dives_left"] > 0:
            v["dives_left"] -= 1
            v["dive"] = {"depth": 0, "loot": 0}
        elif arg == "deeper" and d:
            if random.random() < min(.6, .04 + d["depth"] * .045):
                msg = f"Der Kraken! {d['loot']} Dublonen sind verloren."
                v["dive"] = None
                stats["dives"] = count("dives") + 1
                add_week(stats)
            else:
                d["depth"] += 1
                d["loot"] += 8 + d["depth"] * 6
        elif arg == "up" and d and d["depth"]:
            pay(d["loot"], 0, d["depth"] * 3)
            v["record"] = max(v["record"], d["depth"])
            msg = f"Aufgetaucht mit {d['loot']} Dublonen aus {d['depth'] * 10} Faden Tiefe"
            v["dive"] = None
            stats["dives"] = count("dives") + 1
            add_week(stats)

    prog = lambda k, base, goal: {"label": C["labels"][k], "have": min(goal, count(k) - base), "goal": goal}
    add_week(stats, 0)
    w = stats["week"]
    active = [s["week"]["points"] for s in (stats, *others) if s.get("week", {}).get("id") == w["id"] and s["week"]["points"]]
    crew = {"total": sum(active), "mine": w["points"], "sailors": len(active),
            "tiers": [{"goal": g, "gold": gold, "claimed": i in w["claimed"]} for i, (g, gold) in enumerate(TIERS)]}
    return {
        "crew": crew,
        "msg": msg,
        "day": int((time.time() - v["start"]) // 86400) + 1,
        "chapter": {"no": v["chapter"] + 1, "name": name, "story": story, "season": season + 1, "opens_in": opens_in,
                    "goals": [prog(k, v["base"][k], g) for k, g in goals.items()]},
        "tasks": [{**prog(t["key"], t["base"], t["goal"]), "done": t["done"]} for t in v["tasks"]],
        "ruhm": v["ruhm"], "rank": C["ranks"][min(len(C["ranks"]) - 1, v["ruhm"] // 300)],
        "dive": v["dive"], "dives_left": v["dives_left"], "record": v["record"],
    }
