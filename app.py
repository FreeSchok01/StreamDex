"""
CorsairDex v0.3 – Week-Long Pirate Companion Game
Daily quests, login calendar, collection, reputation, weekly ranks
"""
from __future__ import annotations
import json, random, secrets, time, os, urllib.parse
from contextlib import asynccontextmanager
from datetime import datetime, date, timedelta
from typing import Dict, List, Optional, Set
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import func, create_engine, Column, Integer, String, Float, Boolean, DateTime, ForeignKey, Text
from sqlalchemy.orm import sessionmaker, declarative_base, Session, relationship
import game_data
from game_data import (
    ROUTES as GD_ROUTES, ITEM_POOL as GD_ITEM_POOL, BUILDINGS as GD_BUILDINGS,
    CREW_ROSTER, CRAFT_RECIPES, RESEARCH_TREE, ACHIEVEMENTS as GD_ACHIEVEMENTS,
    WORLD_EVENTS, CHEST_NAMES as GD_CHEST_NAMES, RARITY_WEIGHTS as GD_RARITY_WEIGHTS,
    REGIONS, REP_RANKS as GD_REP_RANKS, FISH_TABLE, FACTIONS, NAVAL_BATTLES, SHIP_TYPES,
)

import asyncio
from pathlib import Path
from urllib.parse import urlencode
import infra
import admin_tools
import ops
engine = infra.make_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# ── Models ──────────────────────────────────────────────
class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50), unique=True, index=True)
    display_name = Column(String(80))
    role = Column(String(20), default="viewer")
    twitch_id = Column(String(40), unique=True, index=True, nullable=True)
    twitch_login = Column(String(80), nullable=True)
    avatar_url = Column(String(300), default="")
    dublonen = Column(Integer, default=150)
    rum = Column(Integer, default=20)
    holz = Column(Integer, default=40)
    kanonen = Column(Integer, default=15)
    ship_level = Column(Integer, default=1)
    xp = Column(Integer, default=0)
    reputation = Column(Integer, default=0)
    is_live = Column(Boolean, default=False)
    zone = Column(String(30), default="goldkueste")
    raid_protection = Column(Boolean, default=False)
    raid_wins = Column(Integer, default=0)
    raid_losses = Column(Integer, default=0)
    last_raid_ts = Column(Float, default=0)
    login_streak = Column(Integer, default=0)
    last_login_date = Column(String(20), default="")
    daily_claimed = Column(Boolean, default=False)
    calendar_day = Column(Integer, default=0)  # 0-7 progress in current cycle
    calendar_claimed_today = Column(Boolean, default=False)
    achievements = Column(Text, default="[]")
    collection = Column(Text, default="[]")  # unique item names found
    quests_json = Column(Text, default="[]")
    quests_date = Column(String(20), default="")
    weekly_score = Column(Integer, default=0)
    weekly_week = Column(String(10), default="")  # ISO week
    map_pieces = Column(Integer, default=0)
    treasure_ready = Column(Boolean, default=False)
    active_boosts = Column(Text, default="{}")  # {"loot": until_ts, "raid": until_ts}
    title = Column(String(60), default="")
    flag_color = Column(String(20), default="gold")
    total_expeditions = Column(Integer, default=0)
    total_chests_opened = Column(Integer, default=0)
    is_admin = Column(Boolean, default=False)
    crew_json = Column(Text, default="[]")
    research_json = Column(Text, default="[]")
    craft_count = Column(Integer, default=0)
    fish_count = Column(Integer, default=0)
    naval_wins = Column(Integer, default=0)
    faction_id = Column(String(40), default="")
    faction_rep = Column(Integer, default=0)
    prestige = Column(Integer, default=0)
    research_job = Column(Text, default="")  # JSON {id, ends_at, name}
    ship_job = Column(Text, default="")      # JSON {type, ends_at, name}
    build_job = Column(Text, default="")     # JSON {building, ends_at, name, to_level}
    challenge_json = Column(Text, default="")  # daily challenge
    challenge_date = Column(String(20), default="")
    stats_json = Column(Text, default="{}")    # lifetime counters
    salvage_count = Column(Integer, default=0)
    owned_ships = Column(Text, default="[]")  # list of ship type ids
    active_ship = Column(String(40), default="sloop")
    last_fish_ts = Column(Float, default=0)
    event_id = Column(String(40), default="")
    event_until = Column(Float, default=0)
    empire_id = Column(Integer, ForeignKey("empires.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    inventory = relationship("InventoryItem", back_populates="owner", cascade="all, delete-orphan")
    expeditions = relationship("Expedition", back_populates="user", cascade="all, delete-orphan")

class InventoryItem(Base):
    __tablename__ = "inventory"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    name = Column(String(80))
    rarity = Column(String(20))
    signature = Column(String(120), default="")
    quantity = Column(Integer, default=1)
    is_chest = Column(Boolean, default=False)
    opened = Column(Boolean, default=False)
    item_type = Column(String(30), default="relic")
    created_at = Column(DateTime, default=datetime.utcnow)
    owner = relationship("User", back_populates="inventory")

class Expedition(Base):
    __tablename__ = "expeditions"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    route = Column(String(40))
    start_ts = Column(Float)
    duration = Column(Integer)
    claimed = Column(Boolean, default=False)
    loot_json = Column(Text, default="")
    user = relationship("User", back_populates="expeditions")

class MarketListing(Base):
    __tablename__ = "market"
    id = Column(Integer, primary_key=True, index=True)
    seller_id = Column(Integer, ForeignKey("users.id"))
    item_name = Column(String(80))
    rarity = Column(String(20))
    signature = Column(String(120))
    price = Column(Integer)
    quantity = Column(Integer, default=1)
    created_at = Column(DateTime, default=datetime.utcnow)

class BossState(Base):
    __tablename__ = "boss"
    id = Column(Integer, primary_key=True)
    active = Column(Boolean, default=False)
    boss_type = Column(String(30), default="")
    hp = Column(Integer, default=0)
    max_hp = Column(Integer, default=0)
    started_at = Column(Float, default=0)
    participants = Column(Text, default="[]")

class Activity(Base):
    __tablename__ = "activity"
    id = Column(Integer, primary_key=True, index=True)
    text = Column(String(300))
    severity = Column(String(30), default="")
    created_at = Column(Float, default=0)

class GlobalState(Base):
    __tablename__ = "global_state"
    id = Column(Integer, primary_key=True)
    weather = Column(String(30), default="klar")
    weather_until = Column(Float, default=0)
    event_name = Column(String(80), default="")
    event_until = Column(Float, default=0)
    streamer_goal = Column(Integer, default=100)
    streamer_goal_progress = Column(Integer, default=0)
    streamer_goal_label = Column(String(80), default="Crew-Beute diese Woche")

class Empire(Base):
    __tablename__ = "empires"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(80))
    owner_id = Column(Integer, ForeignKey("users.id"))
    invite_code = Column(String(24), unique=True, index=True)
    level = Column(Integer, default=1)
    treasury = Column(Integer, default=0)  # shared dublonen pool optional
    member_count = Column(Integer, default=1)
    motto = Column(String(120), default="Auf zu Ruhm und Plunder!")
    created_at = Column(DateTime, default=datetime.utcnow)

class StreamerApplication(Base):
    __tablename__ = "streamer_applications"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    message = Column(Text, default="")
    status = Column(String(20), default="pending")  # pending | approved | rejected
    admin_note = Column(String(200), default="")
    invite_code = Column(String(24), default="")  # set on approve
    created_at = Column(Float, default=0)
    resolved_at = Column(Float, default=0)


class StreamerCode(Base):
    __tablename__ = "streamer_codes"
    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(24), unique=True, index=True)
    streamer_id = Column(Integer, ForeignKey("users.id"))
    effect = Column(String(40), default="speed_all")  # speed_research, speed_ship, speed_all, finish_timers
    week_key = Column(String(16), index=True)  # e.g. 2026-W01 (ISO week starting Monday)
    created_at = Column(Float, default=0)
    redeemed_by = Column(Integer, nullable=True)  # user id
    redeemed_at = Column(Float, default=0)
    active = Column(Boolean, default=True)

class Island(Base):
    __tablename__ = "islands"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), unique=True)
    name = Column(String(80), default="Meine Insel")
    # buildings levels
    harbor = Column(Integer, default=1)       # more expedition slots / speed later
    shipyard = Column(Integer, default=0)     # ship upgrade discount / level cap
    tavern = Column(Integer, default=0)       # daily bonus boost
    warehouse = Column(Integer, default=0)    # storage / loot bonus
    lookout = Column(Integer, default=0)      # raid defense / warning
    market_stall = Column(Integer, default=0)
    vault = Column(Integer, default=0)
    fort = Column(Integer, default=0)
    portal = Column(Integer, default=0)
    museum = Column(Integer, default=0)
    stable = Column(Integer, default=0)
    garden = Column(Integer, default=0)
    cannonyard = Column(Integer, default=0)
    fishery = Column(Integer, default=0)
    lighthouse = Column(Integer, default=0)
    arena = Column(Integer, default=0)
    archive = Column(Integer, default=0)
    dockyard = Column(Integer, default=0)
    farm = Column(Integer, default=0)
    foundry = Column(Integer, default=0)
    chapel = Column(Integer, default=0)
    barracks = Column(Integer, default=0) # market fee reduction flavor
    population = Column(Integer, default=5)   # grows with buildings
    prosperity = Column(Integer, default=0)   # score
    last_collect_ts = Column(Float, default=0)


# ── Config ──────────────────────────────────────────────
ROUTES = {
    "ruhige_bucht": {"name": "Ruhige Bucht", "duration": 12, "risk": 0.04, "loot_mult": 1.0, "rare_chance": 0.14, "xp": 8, "rep": 2, "min_level": 1, "desc": "Sicherer Einstieg"},
    "nebelbank": {"name": "Nebelbank", "duration": 20, "risk": 0.18, "loot_mult": 1.45, "rare_chance": 0.26, "xp": 16, "rep": 4, "min_level": 1, "desc": "Mehr Relikte"},
    "spanische_galeone": {"name": "Spanische Galeone", "duration": 32, "risk": 0.30, "loot_mult": 2.1, "rare_chance": 0.40, "xp": 32, "rep": 8, "min_level": 2, "desc": "Hohe Drop-Chance"},
    "korallenriff": {"name": "Korallenriff", "duration": 28, "risk": 0.22, "loot_mult": 1.8, "rare_chance": 0.35, "xp": 28, "rep": 6, "min_level": 2, "desc": "Kartenfragmente häufen sich"},
    "totenkopf_riff": {"name": "Totenkopf-Riff", "duration": 42, "risk": 0.42, "loot_mult": 2.9, "rare_chance": 0.52, "xp": 50, "rep": 12, "min_level": 3, "desc": "Legendäre Chancen"},
    "smugglers_bucht": {"name": "Schmugglerbucht", "duration": 25, "risk": 0.15, "loot_mult": 1.6, "rare_chance": 0.30, "xp": 22, "rep": 5, "min_level": 3, "desc": "Gute Marktware"},
    "davy_jones_grab": {"name": "Davy Jones' Grab", "duration": 55, "risk": 0.52, "loot_mult": 3.8, "rare_chance": 0.68, "xp": 85, "rep": 20, "min_level": 5, "desc": "Verfluchte Schätze"},
    "schatteninsel": {"name": "Schatteninsel", "duration": 48, "risk": 0.38, "loot_mult": 3.2, "rare_chance": 0.58, "xp": 70, "rep": 15, "min_level": 4, "desc": "Seltene Sammlungsteile"},
    "schatzfahrt": {"name": "Große Schatzfahrt", "duration": 30, "risk": 0.10, "loot_mult": 5.0, "rare_chance": 0.85, "xp": 100, "rep": 25, "min_level": 1, "desc": "Nur mit kompletter Karte!", "special": True},
}

RARITY_WEIGHTS = [("gewöhnlich", 0.50), ("selten", 0.28), ("episch", 0.14), ("legendär", 0.055), ("verflucht", 0.025)]

ITEM_POOL = {
    "gewöhnlich": ["Rostiger Nagel", "Alte Münze", "Holzsplitter", "Seilfetzen", "Muschel", "Flaschenkorken", "Tangbüschel", "Sanduhr-Scherbe"],
    "selten": ["Silberner Kompass", "Perlmutt-Anhänger", "Kanonenpulver-Beutel", "Navigationskarte", "Korallenring", "Messingfernrohr", "Rumfass-Zapfhahn"],
    "episch": ["Goldener Sextant", "Piratenflagge", "Kraken-Zahn", "Schatzkarte", "Kapitänshut", "Elfenbeinpfeife", "Runenstein"],
    "legendär": ["Fluch des Davy Jones", "Schwert des Schwarzen Barts", "Kronjuwel der Königin", "Herz der See", "Anker der Verdammten"],
    "verflucht": ["Verfluchte Dublone", "Stimme aus dem Nichts", "Schwarzer Spiegel", "Seelenanker", "Leere Flaschenpost"],
}

CHEST_NAMES = {"gewöhnlich": "Holz-Kiste", "selten": "Eisenbeschlagene Truhe", "episch": "Vergoldete Schatztruhe", "legendär": "Legendäre Reliktkiste", "verflucht": "Verfluchte Seelenkiste"}

ACHIEVEMENTS = {
    "first_sail": {"name": "Erster Törn", "desc": "Erste Kaperfahrt", "icon": "⛵"},
    "chest_opener": {"name": "Kistenknacker", "desc": "10 Kisten geöffnet", "icon": "📦"},
    "raider": {"name": "Plünderer", "desc": "5 erfolgreiche Raids", "icon": "⚔️"},
    "rich": {"name": "Goldrausch", "desc": "2000 Dublonen besitzen", "icon": "🪙"},
    "captain": {"name": "Alter Seebär", "desc": "Schiff Level 5", "icon": "⚓"},
    "admiral": {"name": "Admiral", "desc": "Schiff Level 8", "icon": "🚢"},
    "boss_slayer": {"name": "Bossjäger", "desc": "Boss besiegt", "icon": "🦑"},
    "trader": {"name": "Händler", "desc": "Markt-Verkauf", "icon": "🏪"},
    "streak3": {"name": "Treuer Matrose", "desc": "3 Tage Streak", "icon": "🔥"},
    "streak7": {"name": "Wochenkrieger", "desc": "7 Tage Streak", "icon": "📅"},
    "legendary_find": {"name": "Legendensucher", "desc": "Legendäres Relikt", "icon": "💎"},
    "cursed": {"name": "Verflucht", "desc": "Verfluchtes Item", "icon": "💀"},
    "collector": {"name": "Sammler", "desc": "15 einzigartige Items", "icon": "📚"},
    "cartographer": {"name": "Kartograph", "desc": "Schatzkarte vervollständigt", "icon": "🗺️"},
    "quest_master": {"name": "Auftragsjäger", "desc": "20 Quests erledigt", "icon": "📜"},
    "rep_captain": {"name": "Ehrenhafter Kapitän", "desc": "Ruf 200", "icon": "🏅"},
}

REP_RANKS = [
    (0, "Landratte"), (25, "Schiffsjunge"), (60, "Matrose"), (120, "Bootsmann"),
    (200, "Steuermann"), (320, "Erster Maat"), (500, "Kapitän"), (750, "Flottenkapitän"),
    (1100, "Legende der See"),
]

CALENDAR_REWARDS = [
    {"dublonen": 30, "rum": 5, "label": "Tag 1"},
    {"dublonen": 40, "kanonen": 5, "label": "Tag 2"},
    {"dublonen": 50, "holz": 20, "label": "Tag 3"},
    {"dublonen": 60, "rum": 10, "kanonen": 5, "label": "Tag 4"},
    {"dublonen": 80, "chest": "selten", "label": "Tag 5"},
    {"dublonen": 100, "holz": 30, "rum": 15, "label": "Tag 6"},
    {"dublonen": 150, "chest": "episch", "xp": 50, "label": "Tag 7 – Jackpot"},
]

QUEST_TEMPLATES = [
    {"id": "sail_2", "desc": "2 Kaperfahrten abschließen", "type": "expeditions", "target": 2, "reward_d": 40, "reward_xp": 20, "reward_rep": 5},
    {"id": "sail_3", "desc": "3 Kaperfahrten abschließen", "type": "expeditions", "target": 3, "reward_d": 60, "reward_xp": 30, "reward_rep": 8},
    {"id": "open_2", "desc": "2 Kisten öffnen", "type": "chests", "target": 2, "reward_d": 35, "reward_xp": 15, "reward_rep": 4},
    {"id": "raid_1", "desc": "1 Raid versuchen", "type": "raids", "target": 1, "reward_d": 30, "reward_xp": 15, "reward_rep": 5},
    {"id": "earn_100", "desc": "100 Dublonen verdienen", "type": "gold_earn", "target": 100, "reward_d": 25, "reward_xp": 20, "reward_rep": 5},
    {"id": "market_1", "desc": "1 Markt-Aktion (Kauf/Verkauf)", "type": "market", "target": 1, "reward_d": 40, "reward_xp": 10, "reward_rep": 3},
    {"id": "boss_hit", "desc": "1× auf einen Boss feuern", "type": "boss_fire", "target": 1, "reward_d": 50, "reward_xp": 25, "reward_rep": 8},
    {"id": "collect_1", "desc": "1 neues Sammlungsstück finden", "type": "collect", "target": 1, "reward_d": 45, "reward_xp": 20, "reward_rep": 6},
]


BUILDINGS = {
    "harbor": {"name": "Hafen", "icon": "⚓", "desc": "Anlegestellen für Beiboote. +Loot-Bonus.", "base_cost": 80, "holz": 40, "max": 5, "pop": 3},
    "shipyard": {"name": "Werft", "icon": "🔨", "desc": "Schiffsreparatur & Bau. Upgrade-Rabatt.", "base_cost": 120, "holz": 60, "max": 5, "pop": 4},
    "tavern": {"name": "Taverne", "icon": "🍺", "desc": "Rum und Moral. Besserer Tagesbonus.", "base_cost": 70, "holz": 25, "max": 5, "pop": 5},
    "warehouse": {"name": "Lagerhaus", "icon": "📦", "desc": "Vorräte sichern. +Lager & Beute.", "base_cost": 90, "holz": 50, "max": 5, "pop": 2},
    "lookout": {"name": "Wachtturm", "icon": "🔭", "desc": "Sicht auf Raider. Leichter Raid-Schutz.", "base_cost": 100, "holz": 35, "max": 5, "pop": 2},
    "market_stall": {"name": "Marktstand", "icon": "🏪", "desc": "Handel auf der Insel. Kleinere Markt-Vorteile.", "base_cost": 60, "holz": 20, "max": 5, "pop": 3},
}


# ── v0.5 mega content override from game_data ──
# Echtzeit-Tempo: 10 s -> ca. 4 min, 55 s -> ca. 4 h. Längere Fahrten bringen mehr.
ROUTES = {k: dict(r) for k, r in GD_ROUTES.items()}
for _r in ROUTES.values():
    _r["duration"] = int(_r["duration"] ** 2.4)
    _f = 3 * (_r["duration"] / 250) ** 0.45
    _r["loot_mult"] = round(_r["loot_mult"] * _f, 2)
    _r["xp"] = int(_r["xp"] * _f)
ITEM_POOL = GD_ITEM_POOL
BUILDINGS = GD_BUILDINGS
ACHIEVEMENTS = GD_ACHIEVEMENTS
CHEST_NAMES = GD_CHEST_NAMES
RARITY_WEIGHTS = GD_RARITY_WEIGHTS
REP_RANKS = GD_REP_RANKS

RAID_COOLDOWN = 40
MAP_PIECES_NEEDED = 5
BUILD_FACTOR = 40  # Bauen, Forschung, Werft
last_shot: dict = {}
session_tokens: Dict[str, int] = {}
active_ws: Set[WebSocket] = set()
overlay_ws: Set[WebSocket] = set()
online_users: Set[int] = set()

def ship_stats(level: int, ship_type: str = "sloop") -> dict:
    st = SHIP_TYPES.get(ship_type) or SHIP_TYPES.get("sloop") or {}
    return {
        "cargo": 10 + level * 5 + int(st.get("cargo", 0) * 0.3),
        "firepower": 5 + level * 3 + int(st.get("firepower", 0) * 0.5),
        "speed_pct": min(55, level * 4 + int(st.get("speed_bonus", 0))),
        "raid_bonus": level * 0.03 + (0.02 if st.get("class") == "krieg" else 0),
        "loot_bonus": 1.0 + (level - 1) * 0.11 + float(st.get("loot_bonus", 0)),
        "risk_mod": float(st.get("risk_mod", 0)),
        "ship_name": st.get("name", "Sloop"),
        "ship_icon": st.get("icon", "⛵"),
        "ship_class": st.get("class", "schnell"),
    }

def rep_rank(rep: int) -> str:
    name = REP_RANKS[0][1]
    for threshold, n in REP_RANKS:
        if rep >= threshold:
            name = n
    return name

def iso_week() -> str:
    d = date.today()
    return f"{d.isocalendar()[0]}-W{d.isocalendar()[1]:02d}"

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def ensure_island(user, db):
    isl = db.query(Island).filter(Island.user_id == user.id).first()
    if not isl:
        isl = Island(user_id=user.id, name=f"Insel von {user.display_name}")
        db.add(isl); db.commit(); db.refresh(isl)
    return isl

def island_to_dict(isl):
    buildings = {}
    for key, cfg in BUILDINGS.items():
        if not hasattr(isl, key):
            continue
        lvl = getattr(isl, key) or 0
        buildings[key] = {"name": cfg["name"], "icon": cfg.get("icon", ""), "desc": cfg.get("desc", ""),
            "level": lvl, "max": cfg["max"], "maxed": lvl >= cfg["max"],
            "next_cost_dublonen": cfg["base_cost"] * (lvl + 1), "next_cost_holz": cfg["holz"] * (lvl + 1)}
    return {"name": isl.name, "population": isl.population or 0, "prosperity": isl.prosperity or 0, "buildings": buildings}

def empire_to_dict(emp, db):
    if not emp:
        return None
    members = db.query(User).filter(User.empire_id == emp.id).all()
    owner = db.query(User).filter(User.id == emp.owner_id).first()
    return {"id": emp.id, "name": emp.name, "owner": owner.display_name if owner else "?", "owner_id": emp.owner_id,
        "invite_code": emp.invite_code, "invite_url": f"/join?code={emp.invite_code}", "level": emp.level,
        "treasury": emp.treasury, "member_count": len(members), "motto": emp.motto or "",
        "members": [{"display_name": m.display_name, "role": m.role, "ship_level": m.ship_level} for m in members]}

ADMIN_LOGIN = "freeschok"

def seed_db():
    db = SessionLocal()
    try:
        # Admin ist ausschließlich der Twitch-Account ADMIN_LOGIN
        for u in db.query(User).all():
            u.is_admin = bool(u.twitch_id) and (u.twitch_login or "") == ADMIN_LOGIN
        db.commit()
        if db.query(GlobalState).first():
            return
        db.add(BossState(id=1, active=False, participants="[]"))
        db.add(GlobalState(id=1, weather="klar", streamer_goal=500, streamer_goal_progress=0,
            streamer_goal_label="Crew-Beute diese Woche"))
        db.commit()
    finally:
        db.close()

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    ops.migrate(engine, Base.metadata)
    infra.init_sessions(engine)
    admin_tools.init(engine)
    seed_db()
    infra.start_backups()
    yield


# ── Twitch OAuth ───────────────────────────────────────
TWITCH_CLIENT_ID = os.getenv("TWITCH_CLIENT_ID", "").strip()
TWITCH_CLIENT_SECRET = os.getenv("TWITCH_CLIENT_SECRET", "").strip()
# Must match the Redirect URL in Twitch Developer Console exactly
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "http://localhost:8000").rstrip("/")
TWITCH_REDIRECT_URI = os.getenv("TWITCH_REDIRECT_URI", PUBLIC_BASE_URL + "/auth/twitch/callback")
TWITCH_SCOPES = ""  # keine E-Mail nötig
# in-memory state for CSRF (demo-scale; use Redis in prod)
_oauth_states: dict = {}

import voyage

app = FastAPI(title="CorsairDex", version="0.4.0", lifespan=lifespan)
@app.middleware("http")
async def token_from_header(request, call_next):
    # Token kommt im Header, damit er nicht in Zugriffs-Logs landet
    auth = request.headers.get("authorization", "")
    if request.method == "GET" and auth.startswith("Bearer "):
        q = request.scope["query_string"]
        extra = urlencode({"token": auth[7:]}).encode()
        request.scope["query_string"] = q + b"&" + extra if q else extra
    return await call_next(request)

write_lock = asyncio.Lock()

@app.middleware("http")
async def one_write_at_a_time(request, call_next):
    if request.method != "POST":
        return await call_next(request)
    async with write_lock:
        return await call_next(request)

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

def create_token(uid: int) -> str:
    t = secrets.token_urlsafe(24)
    infra.save_session(engine, t, uid)
    return t

def get_user_from_token(token: str, db: Session) -> Optional[User]:
    uid = infra.session_uid(db, token)
    if uid and infra.too_fast(uid):
        raise HTTPException(429, "Langsam, Kapitän! Warte ein paar Sekunden.")
    user = db.query(User).filter(User.id == uid).first() if uid else None
    if user and (reason := admin_tools.ban_reason(db, user)) is not None:
        raise HTTPException(403, f"Du bist gesperrt: {reason}")
    return user

def effective_duration(base: int, level: int = 1, ship: str = "sloop") -> int:
    reduced = base * (1 - ship_stats(level, ship)["speed_pct"] / 100)
    return max(3, int(reduced))

def roll_rarity(boost: float = 0.0) -> str:
    r = random.random() - boost
    cum = 0.0
    for name, w in RARITY_WEIGHTS:
        cum += w
        if r <= cum:
            return name
    return "gewöhnlich"


def week_key_now(ts: float = None) -> str:
    """ISO-like week key; week starts Monday 00:00:01 local server time."""
    import datetime as _dt
    t = ts if ts is not None else time.time()
    # shift by 1 second so Monday 00:00:00 still previous week, 00:00:01 is new
    t2 = t - 1
    d = _dt.datetime.fromtimestamp(t2)
    # ISO week
    iso = d.isocalendar()
    return f"{iso[0]}-W{iso[1]:02d}"

def purge_old_streamer_codes(db: Session):
    """Delete codes not from current week (unused and used from past weeks)."""
    wk = week_key_now()
    db.query(StreamerCode).filter(StreamerCode.week_key != wk).delete(synchronize_session=False)
    db.commit()

def count_streamer_codes(streamer_id: int, db: Session) -> int:
    purge_old_streamer_codes(db)
    wk = week_key_now()
    return db.query(StreamerCode).filter(
        StreamerCode.streamer_id == streamer_id,
        StreamerCode.week_key == wk,
    ).count()

def gen_boost_code() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "CX-" + "".join(random.choice(alphabet) for _ in range(8))


def parse_job(raw: str):
    try:
        return json.loads(raw) if raw else None
    except Exception:
        return None

def get_json_list(raw) -> list:
    try:
        return json.loads(raw or "[]")
    except Exception:
        return []

def get_boosts(user: User) -> dict:
    try:
        b = json.loads(user.active_boosts or "{}")
    except Exception:
        b = {}
    now = time.time()
    return {k: v for k, v in b.items() if v > now}

def set_boosts(user: User, boosts: dict):
    user.active_boosts = json.dumps(boosts)

def grant_achievement(user: User, ach_id: str, db: Session) -> Optional[dict]:
    owned = get_json_list(user.achievements)
    if ach_id in owned or ach_id not in ACHIEVEMENTS:
        return None
    owned.append(ach_id)
    user.achievements = json.dumps(owned)
    db.commit()
    return ACHIEVEMENTS[ach_id]

def add_to_collection(user: User, name: str) -> bool:
    col = get_json_list(user.collection)
    if name in col:
        return False
    col.append(name)
    user.collection = json.dumps(col)
    return True

def check_auto_achievements(user: User, db: Session) -> List[dict]:
    newly = []
    owned = get_json_list(user.achievements)
    checks = []
    if user.ship_level >= 5: checks.append("captain")
    if user.ship_level >= 8: checks.append("admiral")
    if user.dublonen >= 2000: checks.append("rich")
    if user.raid_wins >= 5: checks.append("raider")
    if user.login_streak >= 3: checks.append("streak3")
    if user.login_streak >= 7: checks.append("streak7")
    if user.total_chests_opened >= 10: checks.append("chest_opener")
    if len(get_json_list(user.collection)) >= 15: checks.append("collector")
    if user.reputation >= 200: checks.append("rep_captain")
    for c in checks:
        if c not in owned:
            a = grant_achievement(user, c, db)
            if a: newly.append({"id": c, **a})
    return newly

def ensure_week(user: User):
    w = iso_week()
    if user.weekly_week != w:
        user.weekly_week = w
        user.weekly_score = 0


CHALLENGE_POOL = [
    {"id": "sail_5", "desc": "5 Kaperfahrten heute", "type": "expeditions", "target": 5, "reward_d": 120, "reward_xp": 80},
    {"id": "open_3", "desc": "3 Kisten öffnen", "type": "chests", "target": 3, "reward_d": 90, "reward_xp": 50},
    {"id": "raid_2", "desc": "2 erfolgreiche Raids", "type": "raids", "target": 2, "reward_d": 100, "reward_xp": 60},
    {"id": "fish_8", "desc": "8x angeln", "type": "fish", "target": 8, "reward_d": 70, "reward_xp": 40},
    {"id": "craft_3", "desc": "3x Handwerk", "type": "craft", "target": 3, "reward_d": 80, "reward_xp": 45},
    {"id": "build_1", "desc": "1 Gebäude fertigstellen", "type": "build", "target": 1, "reward_d": 110, "reward_xp": 55},
    {"id": "naval_1", "desc": "1 Seeschlacht gewinnen", "type": "naval", "target": 1, "reward_d": 130, "reward_xp": 70},
]

SHOP_ITEMS = [
    {"id": "wood_pack", "name": "Holzbündel", "cost": 40, "gain": {"holz": 25}},
    {"id": "rum_crate", "name": "Rumkiste", "cost": 50, "gain": {"rum": 12}},
    {"id": "shot_bag", "name": "Kugelbeutel", "cost": 60, "gain": {"kanonen": 10}},
    {"id": "repair", "name": "Schnelle Planke", "cost": 80, "gain": {"xp": 15}},
    {"id": "lucky_charm", "name": "Hafen-Amulett", "cost": 150, "gain": {"item": "Hafen-Amulett"}},
    {"id": "map_scrap", "name": "Kartenfetzen", "cost": 100, "gain": {"map_piece": 1}},
    {"id": "crew_snack", "name": "Crew-Snack", "cost": 35, "gain": {"rum": 5, "xp": 8}},
    {"id": "iron_nails", "name": "Eisennägel", "cost": 45, "gain": {"holz": 10, "kanonen": 3}},
]

SALVAGE_VALUES = {
    "gewöhnlich": {"dublonen": 8, "holz": 2},
    "selten": {"dublonen": 25, "holz": 4},
    "episch": {"dublonen": 60, "holz": 8, "rum": 2},
    "legendär": {"dublonen": 150, "holz": 15, "rum": 5},
    "verflucht": {"dublonen": 40, "rum": 8},
}

def get_stats(user: User) -> dict:
    try:
        return json.loads(user.stats_json or "{}")
    except Exception:
        return {}

def bump_stat(user: User, key: str, n: int = 1):
    s = get_stats(user)
    voyage.add_week(s, n)
    s[key] = int(s.get(key, 0)) + n
    user.stats_json = json.dumps(s)

def ensure_challenge(user: User):
    today = datetime.now().strftime("%Y-%m-%d")
    if user.challenge_date == today and user.challenge_json:
        return
    ch = random.choice(CHALLENGE_POOL)
    user.challenge_json = json.dumps({**ch, "progress": 0, "done": False, "claimed": False}, ensure_ascii=False)
    user.challenge_date = today

def bump_challenge(user: User, ctype: str, amount: int = 1):
    ensure_challenge(user)
    try:
        ch = json.loads(user.challenge_json or "{}")
    except Exception:
        return
    if ch.get("claimed") or ch.get("type") != ctype:
        return
    ch["progress"] = min(ch.get("target", 1), int(ch.get("progress", 0)) + amount)
    if ch["progress"] >= ch.get("target", 1):
        ch["done"] = True
    user.challenge_json = json.dumps(ch, ensure_ascii=False)


def ensure_quests(user: User):
    today = date.today().isoformat()
    if user.quests_date == today and user.quests_json:
        return
    picks = random.sample(QUEST_TEMPLATES, min(3, len(QUEST_TEMPLATES)))
    quests = []
    for p in picks:
        quests.append({**p, "progress": 0, "done": False, "claimed": False})
    user.quests_json = json.dumps(quests, ensure_ascii=False)
    user.quests_date = today

def bump_quest(user: User, qtype: str, amount: int = 1):
    quests = get_json_list(user.quests_json)
    changed = False
    for q in quests:
        if q.get("done") or q.get("type") != qtype:
            continue
        q["progress"] = min(q["target"], q.get("progress", 0) + amount)
        if q["progress"] >= q["target"]:
            q["done"] = True
        changed = True
    if changed:
        user.quests_json = json.dumps(quests, ensure_ascii=False)

def log_activity(text: str, severity: str = "", db: Session = None):
    close = False
    if db is None:
        db = SessionLocal(); close = True
    try:
        db.add(Activity(text=text, severity=severity, created_at=time.time()))
        for o in db.query(Activity).order_by(Activity.id.desc()).offset(120).all():
            db.delete(o)
        db.commit()
    finally:
        if close: db.close()

async def broadcast(msg: dict, to_overlay: bool = False, to_all: bool = True):
    data = json.dumps(msg, ensure_ascii=False)
    dead = []
    targets = set()
    if to_all: targets |= active_ws
    if to_overlay: targets |= overlay_ws
    async def send(ws):
        try: await asyncio.wait_for(ws.send_text(data), 1)
        except Exception:
            active_ws.discard(ws); overlay_ws.discard(ws)
    # nicht auf langsame Verbindungen warten
    for ws in targets:
        task = asyncio.create_task(send(ws))
        pending.add(task); task.add_done_callback(pending.discard)

pending: set = set()

def user_to_dict(u: User) -> dict:
    ensure_week(u)
    ensure_quests(u)
    stats = ship_stats(u.ship_level, u.active_ship or "sloop")
    col = get_json_list(u.collection)
    total_collectibles = sum(len(v) for v in ITEM_POOL.values())
    return {
        "id": u.id, "username": u.username, "display_name": u.display_name, "role": u.role, "avatar_url": getattr(u, "avatar_url", "") or "",
        "twitch_login": getattr(u, "twitch_login", "") or "",
        "dublonen": u.dublonen, "rum": u.rum, "holz": u.holz, "kanonen": u.kanonen,
        "ship_level": u.ship_level, "xp": u.xp, "reputation": u.reputation,
        "rep_rank": rep_rank(u.reputation or 0),
        "is_live": u.is_live, "zone": u.zone, "raid_protection": u.raid_protection,
        "raid_wins": u.raid_wins, "raid_losses": u.raid_losses,
        "login_streak": u.login_streak, "daily_claimed": u.daily_claimed,
        "calendar_day": u.calendar_day or 0, "calendar_claimed_today": u.calendar_claimed_today,
        "title": u.title or "", "flag_color": u.flag_color or "gold",
        "achievements": get_json_list(u.achievements),
        "collection_count": len(col), "collection_total": total_collectibles,
        "map_pieces": u.map_pieces or 0, "map_needed": MAP_PIECES_NEEDED,
        "treasure_ready": bool(u.treasure_ready),
        "weekly_score": u.weekly_score or 0, "weekly_week": u.weekly_week or iso_week(),
        "total_expeditions": u.total_expeditions or 0, "total_chests_opened": u.total_chests_opened or 0,
        "ship_stats": stats, "boosts": get_boosts(u),
        "next_upgrade_cost": {"dublonen": 80 + u.ship_level * 45, "holz": 25 + u.ship_level * 18, "rum": 10 + u.ship_level * 6},
        "quests": get_json_list(u.quests_json),
        "is_admin": bool(u.is_admin),
        "empire_id": u.empire_id,
        "crew": get_json_list(u.crew_json),
        "research": get_json_list(u.research_json),
        "craft_count": u.craft_count or 0,
        "event_id": u.event_id or "",
        "event_until": u.event_until or 0,
        "fish_count": u.fish_count or 0,
        "naval_wins": u.naval_wins or 0,
        "faction_id": u.faction_id or "",
        "faction_rep": u.faction_rep or 0,
        "prestige": u.prestige or 0,
        "active_ship": u.active_ship or "sloop",
        "owned_ships": get_json_list(u.owned_ships) or ["sloop"],
        "research_job": parse_job(u.research_job),
        "ship_job": parse_job(u.ship_job),
        "build_job": parse_job(u.build_job),
        "challenge": json.loads(u.challenge_json) if u.challenge_json else None,
        "stats": get_stats(u),
        "salvage_count": u.salvage_count or 0,
        "now": time.time(),
    }

def generate_loot(user: User, route_key: str, streamer: Optional[User], weather: str) -> dict:
    route = ROUTES[route_key]
    mult = route["loot_mult"] * ship_stats(user.ship_level)["loot_bonus"]
    rare_boost = 0.0
    gold_mult = 1.0
    boosts = get_boosts(user)
    if "loot" in boosts:
        mult *= 1.35
        rare_boost += 0.08
    if streamer and streamer.is_live:
        mult *= 1.25; rare_boost += 0.05
    if streamer and streamer.zone == "sturmsee":
        rare_boost += 0.08
    if streamer and streamer.zone == "goldkueste":
        gold_mult = 1.3
    if weather == "sturm":
        rare_boost += 0.10; mult *= 1.15
    elif weather == "blutmond":
        rare_boost += 0.18; mult *= 1.3
    elif weather == "nebel":
        rare_boost += 0.05
    dublonen = int(random.randint(10, 28) * mult * gold_mult)
    rum = int(random.randint(1, 6) * mult)
    holz = int(random.randint(2, 10) * mult)
    kanonen = int(random.randint(0, 5) * mult)
    items = []
    map_gain = 0
    if random.random() < route["rare_chance"] + rare_boost:
        rar = roll_rarity(boost=rare_boost)
        sig = f"Erbeutet auf der Route von {streamer.display_name}" if streamer else "Freie See"
        items.append({"name": CHEST_NAMES[rar], "rarity": rar, "signature": sig, "is_chest": True, "item_type": "chest"})
    if random.random() < 0.22:
        rar = roll_rarity(boost=rare_boost * 0.5)
        name = random.choice(ITEM_POOL[rar])
        sig = f"Erbeutet auf der Route von {streamer.display_name}" if streamer else "Freie See"
        items.append({"name": name, "rarity": rar, "signature": sig, "is_chest": False, "item_type": "relic"})
    # map pieces more on korallenriff / special
    map_chance = 0.18 if route_key in ("korallenriff", "schatteninsel", "schatzfahrt") else 0.10
    if random.random() < map_chance:
        map_gain = 1
        if route_key == "schatzfahrt":
            map_gain = 0  # treasure route gives big loot instead
    # consumable chance
    if random.random() < 0.08:
        items.append({"name": "Rum der Gier", "rarity": "selten", "signature": "Consumable: +35% Beute 10 Min", "is_chest": False, "item_type": "consumable_loot"})
    if random.random() < 0.06:
        items.append({"name": "Schwarzpulver-Ladung", "rarity": "selten", "signature": "Consumable: +Raid-Chance 10 Min", "is_chest": False, "item_type": "consumable_raid"})
    risk = route["risk"]
    if weather == "sturm":
        risk += 0.08
    if "raid" in boosts:  # misnamed but ok – no effect on fail here
        pass
    failed = random.random() < risk * (0.6 if user.ship_level > 4 else 1.0)
    return {"dublonen": dublonen, "rum": rum, "holz": holz, "kanonen": kanonen, "items": items,
            "failed": failed, "xp": route["xp"], "rep": route.get("rep", 3), "map_gain": map_gain}

def handle_login_streak(user: User, db: Session):
    today = date.today().isoformat()
    if user.last_login_date == today:
        return
    yesterday = date.fromordinal(date.today().toordinal() - 1).isoformat()
    if user.last_login_date == yesterday:
        user.login_streak = (user.login_streak or 0) + 1
    else:
        user.login_streak = 1
    user.last_login_date = today
    user.daily_claimed = False
    user.calendar_claimed_today = False
    db.commit()

# ── Pydantic ────────────────────────────────────────────
class LoginRequest(BaseModel):
    username: str
class TokenReq(BaseModel):
    token: str
class ExpeditionStart(BaseModel):
    token: str
    route: str
class ClaimRequest(BaseModel):
    token: str
    expedition_id: int
class OpenChestRequest(BaseModel):
    token: str
    item_id: int
class RaidRequest(BaseModel):
    token: str
    target_id: int
    action: str
class MarketSell(BaseModel):
    token: str
    item_id: int
    price: int
class MarketBuy(BaseModel):
    token: str
    listing_id: int
class StreamerToggle(BaseModel):
    token: str
    value: Optional[bool] = None
class BossStart(BaseModel):
    token: str
    boss_type: str
class FireBoss(BaseModel):
    token: str
class DemoSpeed(BaseModel):
    token: str
    scale: float
class TitleSet(BaseModel):
    token: str
    title: str
class DropChestReq(BaseModel):
    token: str
    rarity: str = "selten"
class WeatherSet(BaseModel):
    token: str
    weather: str
class UseItemReq(BaseModel):
    token: str
    item_id: int
class QuestClaim(BaseModel):
    token: str
    quest_id: str
class GoalSet(BaseModel):
    token: str
    goal: int
    label: str = "Crew-Beute diese Woche"

class ApplyStreamer(BaseModel):
    token: str
    message: str = ""

class AdminResolve(BaseModel):
    token: str
    application_id: int
    action: str  # approve | reject
    note: str = ""

class JoinEmpire(BaseModel):
    token: str
    code: str

class CreateEmpire(BaseModel):
    token: str
    name: str

class BuildReq(BaseModel):
    token: str
    building: str

class IslandNameReq(BaseModel):
    token: str
    name: str

class EmpireKick(BaseModel):
    token: str
    user_id: int

class HireCrew(BaseModel):
    token: str
    crew_id: str

class CraftReq(BaseModel):
    token: str
    recipe_id: str

class ResearchReq(BaseModel):
    token: str
    research_id: str

class FishReq(BaseModel):
    token: str

class NavalReq(BaseModel):
    token: str
    battle_id: str

class FactionJoin(BaseModel):
    token: str
    faction_id: str

class PrestigeReq(BaseModel):
    token: str

class ShipBuild(BaseModel):
    token: str
    ship_id: str

class ShipSelect(BaseModel):
    token: str
    ship_id: str

class CreateBoostCode(BaseModel):
    token: str
    effect: str = "speed_all"  # speed_research | speed_ship | speed_all | finish_timers

class RedeemBoostCode(BaseModel):
    token: str
    code: str


# ── Pages ───────────────────────────────────────────────
@app.get("/")
async def root():
    return FileResponse("index.html")
@app.get("/streamer")
async def streamer_page():
    return FileResponse("streamer.html")
@app.get("/overlay")
async def overlay_page():
    return FileResponse("overlay.html")

@app.get("/admin")
async def admin_page():
    return FileResponse("admin.html")

@app.get("/join")
async def join_page():
    return FileResponse("join.html")


# ── Auth ────────────────────────────────────────────────
_crew = {"at": 0.0, "data": {}}

def crew_weeks(db):
    # Nur einmal pro Minute alle Spieler lesen
    if time.time() - _crew["at"] > 60:
        rows = db.query(User.id, User.stats_json).all()
        _crew.update(at=time.time(), data={i: w for i, j in rows if (w := json.loads(j or "{}").get("week"))})
    return _crew["data"]

class VoyageReq(BaseModel):
    token: str
    action: str = ""

@app.post("/api/voyage")
def do_voyage(req: VoyageReq, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    stats = get_stats(user)
    others = [{"week": w} for uid, w in crew_weeks(db).items() if uid != user.id]
    data = voyage.run(user, stats, req.action, others)
    user.stats_json = json.dumps(stats)
    db.commit()
    return {**data, "user": user_to_dict(user)}

@app.get("/api/me")
def me(token: str = Query(...), db: Session = Depends(get_db)):
    user = get_user_from_token(token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    ensure_week(user); ensure_quests(user); ensure_challenge(user); db.commit()
    return user_to_dict(user)


@app.get("/api/achievements")
def list_achievements(token: str = Query(...), db: Session = Depends(get_db)):
    user = get_user_from_token(token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    owned = get_json_list(user.achievements)
    return [{"id": aid, **info, "unlocked": aid in owned} for aid, info in ACHIEVEMENTS.items()]

@app.get("/api/collection")
def get_collection(token: str = Query(...), db: Session = Depends(get_db)):
    user = get_user_from_token(token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    owned = set(get_json_list(user.collection))
    codex = []
    for rar, names in ITEM_POOL.items():
        for n in names:
            codex.append({"name": n, "rarity": rar, "found": n in owned})
    return {"items": codex, "found": len(owned), "total": len(codex)}

@app.get("/api/calendar")
def get_calendar(token: str = Query(...), db: Session = Depends(get_db)):
    user = get_user_from_token(token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    day = user.calendar_day or 0
    return {
        "day": day, "claimed_today": user.calendar_claimed_today,
        "rewards": CALENDAR_REWARDS,
        "can_claim": (not user.calendar_claimed_today) and day < 7,
    }

@app.post("/api/calendar/claim")
def claim_calendar(req: TokenReq, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    if user.calendar_claimed_today:
        raise HTTPException(400, "Heute schon abgeholt")
    day = user.calendar_day or 0
    if day >= 7:
        # reset cycle
        day = 0
    reward = CALENDAR_REWARDS[day]
    user.dublonen += reward.get("dublonen", 0)
    user.rum += reward.get("rum", 0)
    user.holz += reward.get("holz", 0)
    user.kanonen += reward.get("kanonen", 0)
    user.xp += reward.get("xp", 0)
    if "chest" in reward:
        rar = reward["chest"]
        db.add(InventoryItem(user_id=user.id, name=CHEST_NAMES[rar], rarity=rar,
            signature="Login-Kalender", is_chest=True, opened=False, item_type="chest"))
    user.calendar_day = day + 1
    user.calendar_claimed_today = True
    db.commit()
    return {"ok": True, "reward": reward, "day": user.calendar_day, "user": user_to_dict(user)}

@app.post("/api/title")
def set_title(req: TitleSet, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    owned = get_json_list(user.achievements)
    if req.title == "":
        user.title = ""
    else:
        match = next((ACHIEVEMENTS[a]["name"] for a in owned if ACHIEVEMENTS[a]["name"] == req.title), None)
        if not match: raise HTTPException(400, "Titel nicht freigeschaltet")
        user.title = match
    db.commit()
    return {"ok": True, "user": user_to_dict(user)}

@app.post("/api/daily")
def claim_daily(req: TokenReq, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    if user.daily_claimed: raise HTTPException(400, "Tagesbonus bereits abgeholt")
    streak = max(1, user.login_streak or 1)
    bonus_d = 25 + streak * 12
    bonus_r = 4 + streak
    bonus_k = 2 + streak // 2
    user.dublonen += bonus_d; user.rum += bonus_r; user.kanonen += bonus_k
    user.daily_claimed = True; user.xp += 8 + streak; user.reputation += 2
    ensure_week(user); user.weekly_score = (user.weekly_score or 0) + 5
    db.commit()
    return {"ok": True, "bonus": {"dublonen": bonus_d, "rum": bonus_r, "kanonen": bonus_k, "streak": streak},
            "user": user_to_dict(user), "new_achievements": check_auto_achievements(user, db)}

@app.post("/api/quest/claim")
def claim_quest(req: QuestClaim, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    ensure_quests(user)
    quests = get_json_list(user.quests_json)
    found = None
    for q in quests:
        if q["id"] == req.quest_id:
            found = q; break
    if not found: raise HTTPException(404, "Quest nicht gefunden")
    if not found.get("done"): raise HTTPException(400, "Quest noch nicht fertig")
    if found.get("claimed"): raise HTTPException(400, "Bereits abgeholt")
    found["claimed"] = True
    user.dublonen += found.get("reward_d", 0)
    user.xp += found.get("reward_xp", 0)
    user.reputation += found.get("reward_rep", 0)
    ensure_week(user); user.weekly_score = (user.weekly_score or 0) + 15
    user.quests_json = json.dumps(quests, ensure_ascii=False)
    db.commit()
    # quest master check via counting claimed historically is soft – grant if all 3 claimed today
    if all(q.get("claimed") for q in quests):
        a = grant_achievement(user, "quest_master", db)
        newly = [{"id": "quest_master", **a}] if a else []
    else:
        newly = []
    return {"ok": True, "user": user_to_dict(user), "new_achievements": newly}

@app.post("/api/upgrade")
def upgrade_ship(req: TokenReq, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    cost_d = 80 + user.ship_level * 45
    cost_h = 25 + user.ship_level * 18
    cost_r = 10 + user.ship_level * 6
    if user.dublonen < cost_d or user.holz < cost_h or user.rum < cost_r:
        raise HTTPException(400, f"Nicht genug Ressourcen ({cost_d}🪙 {cost_h}🪵 {cost_r}🍾)")
    user.dublonen -= cost_d; user.holz -= cost_h; user.rum -= cost_r
    user.ship_level += 1; user.xp += 20; user.reputation += 5
    ensure_week(user); user.weekly_score = (user.weekly_score or 0) + 10
    db.commit()
    return {"ok": True, "user": user_to_dict(user), "msg": f"Schiff Level {user.ship_level}!",
            "new_achievements": check_auto_achievements(user, db)}

@app.post("/api/map/assemble")
def assemble_map(req: TokenReq, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    if (user.map_pieces or 0) < MAP_PIECES_NEEDED:
        raise HTTPException(400, f"Brauchst {MAP_PIECES_NEEDED} Fragmente (hast {user.map_pieces or 0})")
    user.map_pieces -= MAP_PIECES_NEEDED
    user.treasure_ready = True
    a = grant_achievement(user, "cartographer", db)
    db.commit()
    newly = [{"id": "cartographer", **a}] if a else []
    return {"ok": True, "msg": "Schatzkarte komplett! Route „Große Schatzfahrt“ freigeschaltet.",
            "user": user_to_dict(user), "new_achievements": newly}

@app.post("/api/item/use")
def use_item(req: UseItemReq, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    item = db.query(InventoryItem).filter(InventoryItem.id == req.item_id, InventoryItem.user_id == user.id).first()
    if not item: raise HTTPException(404, "Item nicht gefunden")
    if not (item.item_type or "").startswith("consumable"):
        raise HTTPException(400, "Kein verbrauchbares Item")
    boosts = get_boosts(user)
    until = time.time() + 600
    if "loot" in (item.item_type or ""):
        boosts["loot"] = until
        msg = "Beute-Boost 10 Min aktiv!"
    else:
        boosts["raid"] = until
        msg = "Raid-Boost 10 Min aktiv!"
    set_boosts(user, boosts)
    db.delete(item)
    db.commit()
    return {"ok": True, "msg": msg, "user": user_to_dict(user)}

# inventory / expeditions / claim – continued in part 2 due to size
@app.get("/api/inventory")
def get_inventory(token: str = Query(...), db: Session = Depends(get_db)):
    user = get_user_from_token(token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    items = db.query(InventoryItem).filter(InventoryItem.user_id == user.id).order_by(InventoryItem.id.desc()).all()
    return [{"id": i.id, "name": i.name, "rarity": i.rarity, "signature": i.signature, "quantity": i.quantity,
             "is_chest": i.is_chest, "opened": i.opened, "item_type": i.item_type or "relic"} for i in items]

@app.get("/api/expeditions")
def get_expeditions(token: str = Query(...), db: Session = Depends(get_db)):
    user = get_user_from_token(token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    exps = db.query(Expedition).filter(Expedition.user_id == user.id, Expedition.claimed == False).all()
    now = time.time()
    return [{"id": e.id, "route": e.route, "route_name": ROUTES.get(e.route, {}).get("name", e.route),
             "remaining": max(0, (e.start_ts + e.duration) - now), "duration": e.duration,
             "ready": max(0, (e.start_ts + e.duration) - now) <= 0} for e in exps]

@app.post("/api/expedition/start")
def start_expedition(req: ExpeditionStart, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    if req.route not in ROUTES: raise HTTPException(400, "Unbekannte Route")
    route = ROUTES[req.route]
    if route.get("special"):
        if not user.treasure_ready:
            raise HTTPException(400, "Schatzkarte noch nicht komplett")
    elif user.ship_level < route["min_level"]:
        raise HTTPException(400, f"Schiff Level {route['min_level']} benötigt")
    active = db.query(Expedition).filter(Expedition.user_id == user.id, Expedition.claimed == False).first()
    if active: raise HTTPException(400, "Bereits eine laufende Kaperfahrt")
    dur = effective_duration(route["duration"], user.ship_level, user.active_ship or "sloop")
    exp = Expedition(user_id=user.id, route=req.route, start_ts=time.time(), duration=dur)
    db.add(exp); db.commit(); db.refresh(exp)
    return {"ok": True, "expedition": {"id": exp.id, "route": exp.route, "route_name": route["name"], "duration": dur, "remaining": dur}}

@app.post("/api/expedition/claim")
async def claim_expedition(req: ClaimRequest, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    exp = db.query(Expedition).filter(Expedition.id == req.expedition_id, Expedition.user_id == user.id).first()
    if not exp: raise HTTPException(404, "Expedition nicht gefunden")
    if exp.claimed: raise HTTPException(400, "Bereits geclaimt")
    if time.time() < exp.start_ts + exp.duration: raise HTTPException(400, "Noch unterwegs!")
    streamer = db.query(User).filter(User.role == "streamer").first()
    gs = db.query(GlobalState).filter(GlobalState.id == 1).first()
    weather = gs.weather if gs and (gs.weather_until == 0 or gs.weather_until > time.time()) else "klar"
    loot = generate_loot(user, exp.route, streamer, weather)
    exp.claimed = True
    exp.loot_json = json.dumps(loot, ensure_ascii=False)
    newly = []
    if loot["failed"]:
        loss = min(user.dublonen, random.randint(8, 28))
        user.dublonen -= loss
        db.commit()
        msg = f"☠️ {user.display_name} scheiterte auf {ROUTES[exp.route]['name']} (−{loss}🪙)"
        log_activity(msg, "fail", db)
        await broadcast({"type": "alert", "text": msg, "severity": "fail"}, to_overlay=True)
        return {"ok": True, "failed": True, "loss": loss, "user": user_to_dict(user), "new_achievements": []}
    user.dublonen += loot["dublonen"]; user.rum += loot["rum"]; user.holz += loot["holz"]; user.kanonen += loot["kanonen"]
    user.xp += loot["xp"]; user.reputation = (user.reputation or 0) + loot.get("rep", 3)
    user.total_expeditions = (user.total_expeditions or 0) + 1
    ensure_week(user); user.weekly_score = (user.weekly_score or 0) + loot["xp"] // 2 + 5
    bump_challenge(user, "expeditions"); bump_stat(user, "expeditions"); bump_quest(user, "expeditions", 1)
    bump_quest(user, "gold_earn", loot["dublonen"])
    if loot.get("map_gain"):
        user.map_pieces = (user.map_pieces or 0) + loot["map_gain"]
    if exp.route == "schatzfahrt":
        user.treasure_ready = False
    new_items = []
    for it in loot["items"]:
        db.add(InventoryItem(user_id=user.id, name=it["name"], rarity=it["rarity"], signature=it["signature"],
            is_chest=it["is_chest"], opened=False if it["is_chest"] else True, item_type=it.get("item_type", "relic")))
        new_items.append(it)
        if not it["is_chest"] and it.get("item_type") == "relic":
            if add_to_collection(user, it["name"]):
                bump_quest(user, "collect", 1)
        if it["rarity"] == "legendär":
            a = grant_achievement(user, "legendary_find", db)
            if a: newly.append({"id": "legendary_find", **a})
        if it["rarity"] == "verflucht":
            a = grant_achievement(user, "cursed", db)
            if a: newly.append({"id": "cursed", **a})
        if it["rarity"] in ("legendär", "verflucht"):
            msg = f"💎 {user.display_name} fand {it['name']} ({it['rarity']})!"
            log_activity(msg, "legendary", db)
            await broadcast({"type": "alert", "text": msg, "severity": "legendary"}, to_overlay=True)
    a = grant_achievement(user, "first_sail", db)
    if a: newly.append({"id": "first_sail", **a})
    # streamer goal
    if gs:
        gs.streamer_goal_progress = (gs.streamer_goal_progress or 0) + loot["dublonen"]
    db.commit()
    newly += check_auto_achievements(user, db)
    return {"ok": True, "failed": False, "loot": loot, "user": user_to_dict(user), "new_items": new_items, "new_achievements": newly}

@app.post("/api/chest/open")
async def open_chest(req: OpenChestRequest, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    item = db.query(InventoryItem).filter(InventoryItem.id == req.item_id, InventoryItem.user_id == user.id).first()
    if not item: raise HTTPException(404, "Item nicht gefunden")
    if not item.is_chest or item.opened: raise HTTPException(400, "Keine ungeöffnete Kiste")
    rar = item.rarity
    content_rar = rar
    order = ["gewöhnlich", "selten", "episch", "legendär", "verflucht"]
    if random.random() < 0.16:
        idx = order.index(rar) if rar in order else 0
        if idx < len(order) - 1: content_rar = order[idx + 1]
    name = random.choice(ITEM_POOL[content_rar])
    item.opened = True; item.is_chest = False; item.name = name; item.rarity = content_rar; item.item_type = "relic"
    bonus_d = random.randint(8, 35) * (1 + order.index(content_rar))
    user.dublonen += bonus_d
    user.xp += 6 + order.index(content_rar) * 4
    user.total_chests_opened = (user.total_chests_opened or 0) + 1
    bump_challenge(user, "chests"); bump_stat(user, "chests")
    bump_quest(user, "chests", 1)
    if add_to_collection(user, name):
        bump_quest(user, "collect", 1)
    ensure_week(user); user.weekly_score = (user.weekly_score or 0) + 8
    db.commit()
    newly = []
    if content_rar == "legendär":
        a = grant_achievement(user, "legendary_find", db)
        if a: newly.append({"id": "legendary_find", **a})
    if content_rar == "verflucht":
        a = grant_achievement(user, "cursed", db)
        if a: newly.append({"id": "cursed", **a})
    newly += check_auto_achievements(user, db)
    if content_rar in ("legendär", "verflucht"):
        msg = f"🏆 {user.display_name} öffnete: {name} ({content_rar})!"
        log_activity(msg, "legendary", db)
        await broadcast({"type": "alert", "text": msg, "severity": "legendary"}, to_overlay=True)
    return {"ok": True, "revealed": {"name": name, "rarity": content_rar, "bonus_dublonen": bonus_d},
            "user": user_to_dict(user), "new_achievements": newly}

@app.get("/api/targets")
def list_targets(token: str = Query(...), db: Session = Depends(get_db)):
    user = get_user_from_token(token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    others = db.query(User).filter(User.id != user.id).order_by(func.random()).limit(30).all()
    cd_left = max(0, RAID_COOLDOWN - (time.time() - (user.last_raid_ts or 0)))
    return {"cooldown": cd_left, "targets": [
        {"id": o.id, "display_name": o.display_name, "role": o.role, "ship_level": o.ship_level,
         "dublonen": o.dublonen, "raid_protection": o.raid_protection, "is_live": o.is_live,
         "title": o.title or "", "rep_rank": rep_rank(o.reputation or 0)} for o in others]}

@app.post("/api/raid")
async def do_raid(req: RaidRequest, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    target = db.query(User).filter(User.id == req.target_id).first()
    if not target: raise HTTPException(404, "Ziel nicht gefunden")
    if target.raid_protection: raise HTTPException(400, "Ziel hat Raid-Schutz!")
    if req.action not in ("tor", "schleich", "fliehen"): raise HTTPException(400, "Ungültige Aktion")
    cd_left = RAID_COOLDOWN - (time.time() - (user.last_raid_ts or 0))
    if req.action != "fliehen" and cd_left > 0:
        raise HTTPException(400, f"Raid-Cooldown: noch {int(cd_left)}s")
    cost = 5 if req.action == "schleich" else (8 if req.action == "tor" else 0)
    if user.kanonen < cost: raise HTTPException(400, "Nicht genug Kanonenkugeln")
    if req.action == "fliehen":
        return {"ok": True, "result": "fled", "msg": "Geflohen."}
    user.kanonen -= cost
    user.last_raid_ts = time.time()
    bump_quest(user, "raids", 1)
    base = 0.55 if req.action == "schleich" else 0.40
    base += (user.ship_level - target.ship_level) * 0.06
    base += ship_stats(user.ship_level)["raid_bonus"]
    if "raid" in get_boosts(user):
        base += 0.12
    base = max(0.12, min(0.90, base))
    success = random.random() < base
    if success:
        stolen = min(target.dublonen, random.randint(18, 50) + user.ship_level * 6)
        target.dublonen -= stolen; user.dublonen += stolen
        user.raid_wins += 1; user.xp += 15; user.reputation = (user.reputation or 0) + 6
        ensure_week(user); user.weekly_score = (user.weekly_score or 0) + 12
        bump_stat(user, "raids")
        db.commit()
        newly = check_auto_achievements(user, db)
        msg = f"⚔️ {user.display_name} plünderte {target.display_name} (+{stolen}🪙)"
        log_activity(msg, "raid_success", db)
        await broadcast({"type": "alert", "text": msg, "severity": "raid_success"}, to_overlay=True)
        if target.role == "streamer":
            await broadcast({"type": "alert", "text": f"🚨 @{user.display_name} plünderte deine Truhe (+{stolen}🪙)!", "severity": "raid_on_streamer"}, to_overlay=True)
        return {"ok": True, "result": "success", "stolen": stolen, "user": user_to_dict(user), "msg": msg, "new_achievements": newly}
    else:
        fine = min(user.dublonen, random.randint(12, 35))
        user.dublonen -= fine; user.raid_losses += 1
        db.commit()
        msg = f"💀 {user.display_name} scheiterte bei {target.display_name} (−{fine}🪙)"
        log_activity(msg, "raid_fail", db)
        await broadcast({"type": "alert", "text": msg, "severity": "raid_fail"}, to_overlay=True)
        return {"ok": True, "result": "fail", "fine": fine, "user": user_to_dict(user), "msg": msg, "new_achievements": []}

@app.get("/api/market")
def get_market(db: Session = Depends(get_db)):
    listings = db.query(MarketListing).order_by(MarketListing.id.desc()).limit(50).all()
    result = []
    for l in listings:
        seller = db.query(User).filter(User.id == l.seller_id).first()
        result.append({"id": l.id, "item_name": l.item_name, "rarity": l.rarity, "signature": l.signature,
                       "price": l.price, "seller": seller.display_name if seller else "?"})
    return result

@app.post("/api/market/sell")
def market_sell(req: MarketSell, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    item = db.query(InventoryItem).filter(InventoryItem.id == req.item_id, InventoryItem.user_id == user.id).first()
    if not item: raise HTTPException(404, "Item nicht gefunden")
    if item.is_chest and not item.opened: raise HTTPException(400, "Ungeöffnete Kisten nicht verkaufen")
    if req.price < 1: raise HTTPException(400, "Preis positiv")
    db.add(MarketListing(seller_id=user.id, item_name=item.name, rarity=item.rarity, signature=item.signature, price=req.price))
    db.delete(item)
    bump_quest(user, "market", 1)
    db.commit()
    a = grant_achievement(user, "trader", db)
    newly = [{"id": "trader", **a}] if a else []
    return {"ok": True, "msg": f"{item.name} für {req.price}🪙", "new_achievements": newly}

@app.post("/api/market/buy")
async def market_buy(req: MarketBuy, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    listing = db.query(MarketListing).filter(MarketListing.id == req.listing_id).first()
    if not listing: raise HTTPException(404, "Nicht gefunden")
    if listing.seller_id == user.id: raise HTTPException(400, "Eigenes Angebot")
    if user.dublonen < listing.price: raise HTTPException(400, "Zu wenig Dublonen")
    seller = db.query(User).filter(User.id == listing.seller_id).first()
    user.dublonen -= listing.price
    if seller: seller.dublonen += listing.price
    db.add(InventoryItem(user_id=user.id, name=listing.item_name, rarity=listing.rarity, signature=listing.signature, opened=True, is_chest=False, item_type="relic"))
    add_to_collection(user, listing.item_name)
    bump_quest(user, "market", 1)
    db.delete(listing); db.commit()
    msg = f"🏪 {user.display_name} kaufte {listing.item_name} ({listing.price}🪙)"
    log_activity(msg, "market", db)
    await broadcast({"type": "alert", "text": msg, "severity": "market"}, to_overlay=True)
    return {"ok": True, "user": user_to_dict(user), "msg": f"Gekauft: {listing.item_name}"}

@app.get("/api/leaderboard")
def leaderboard(db: Session = Depends(get_db)):
    def row(u, stat):
        return {"id": u.id, "display_name": u.display_name, "title": u.title or "", "role": u.role,
                "ship_level": u.ship_level, "stat": stat, "rep_rank": rep_rank(u.reputation or 0)}
    # ensure weeks
    w = iso_week()
    db.query(User).filter((User.weekly_week != w) | (User.weekly_week.is_(None))).update(
        {"weekly_week": w, "weekly_score": 0}, synchronize_session=False)
    db.commit()
    return {
        "gold": [row(u, u.dublonen) for u in db.query(User).order_by(User.dublonen.desc()).limit(10)],
        "level": [row(u, u.ship_level) for u in db.query(User).order_by(User.ship_level.desc(), User.xp.desc()).limit(10)],
        "raids": [row(u, u.raid_wins) for u in db.query(User).order_by(User.raid_wins.desc()).limit(10)],
        "xp": [row(u, u.xp) for u in db.query(User).order_by(User.xp.desc()).limit(10)],
        "weekly": [row(u, u.weekly_score or 0) for u in db.query(User).order_by(User.weekly_score.desc()).limit(10)],
        "rep": [row(u, u.reputation or 0) for u in db.query(User).order_by(User.reputation.desc()).limit(10)],
    }

@app.get("/api/activity")
def get_activity(db: Session = Depends(get_db)):
    return [{"text": a.text, "severity": a.severity, "ts": a.created_at}
            for a in db.query(Activity).order_by(Activity.id.desc()).limit(40)]

@app.get("/api/world")
def get_world(db: Session = Depends(get_db)):
    gs = db.query(GlobalState).filter(GlobalState.id == 1).first()
    boss = db.query(BossState).filter(BossState.id == 1).first()
    weather = "klar"
    if gs:
        if gs.weather_until == 0 or gs.weather_until > time.time():
            weather = gs.weather
        else:
            gs.weather = "klar"; db.commit(); weather = "klar"
    return {
        "weather": weather,
        "weather_label": {"klar": "☀️ Klare See", "nebel": "🌫 Nebel", "sturm": "⛈ Sturm", "blutmond": "🩸 Blutmond"}.get(weather, weather),
        "boss": {"active": bool(boss and boss.active), "boss_type": boss.boss_type if boss else "", "hp": boss.hp if boss else 0, "max_hp": boss.max_hp if boss else 0},
        "online": len(online_users),
        "goal_label": gs.streamer_goal_label if gs else "",
        "goal": gs.streamer_goal if gs else 0,
        "goal_progress": gs.streamer_goal_progress if gs else 0,
    }

@app.post("/api/streamer/live")
def toggle_live(req: StreamerToggle, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user or user.role != "streamer": raise HTTPException(403, "Nur Streamer")
    user.is_live = req.value if req.value is not None else (not user.is_live)
    db.commit()
    return {"ok": True, "is_live": user.is_live, "user": user_to_dict(user)}

@app.post("/api/streamer/zone")
def set_zone(req: StreamerToggle, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user or user.role != "streamer": raise HTTPException(403, "Nur Streamer")
    user.zone = "sturmsee" if user.zone == "goldkueste" else "goldkueste"
    db.commit()
    return {"ok": True, "zone": user.zone, "user": user_to_dict(user)}

@app.post("/api/streamer/protection")
def toggle_protection(req: StreamerToggle, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user or user.role != "streamer": raise HTTPException(403, "Nur Streamer")
    user.raid_protection = not user.raid_protection
    db.commit()
    return {"ok": True, "raid_protection": user.raid_protection}

@app.post("/api/streamer/boss")
async def start_boss(req: BossStart, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user or user.role != "streamer": raise HTTPException(403, "Nur Streamer")
    boss = db.query(BossState).filter(BossState.id == 1).first() or BossState(id=1)
    if boss.id is None: db.add(boss)
    if req.boss_type not in ("kraken", "geisterschiff", "leviathan"): raise HTTPException(400, "Unbekannter Boss")
    hp = {"kraken": 800, "geisterschiff": 550, "leviathan": 1200}[req.boss_type]
    boss.active = True; boss.boss_type = req.boss_type; boss.hp = hp; boss.max_hp = hp
    boss.started_at = time.time(); boss.participants = "[]"
    db.commit()
    name = {"kraken": "Kraken", "geisterschiff": "Geisterschiff", "leviathan": "Leviathan"}[req.boss_type]
    await broadcast({"type": "boss_start", "boss_type": req.boss_type, "name": name, "hp": hp, "max_hp": hp}, to_overlay=True, to_all=True)
    msg = f"🦑 Der {name} ist erschienen!"
    log_activity(msg, "boss", db)
    await broadcast({"type": "alert", "text": msg, "severity": "boss"}, to_overlay=True)
    return {"ok": True, "boss": {"type": boss.boss_type, "hp": boss.hp, "max_hp": boss.max_hp}}

@app.post("/api/boss/fire")
async def fire_boss(req: FireBoss, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    boss = db.query(BossState).filter(BossState.id == 1).first()
    if not boss or not boss.active: raise HTTPException(400, "Kein aktiver Boss")
    try: parts = json.loads(boss.participants or "[]")
    except Exception: parts = []
    if user.id not in parts:
        parts.append(user.id); boss.participants = json.dumps(parts)
    wait = 3 - (time.time() - last_shot.get(user.id, 0))
    if wait > 0: raise HTTPException(400, "Kanonen laden noch nach")
    last_shot[user.id] = time.time()
    bump_quest(user, "boss_fire", 1)
    dmg = random.randint(10, 26) + ship_stats(user.ship_level)["firepower"] // 2
    boss.hp = max(0, boss.hp - dmg)
    bump_stat(user, "boss_hits")
    db.commit()
    await broadcast({"type": "boss_damage", "hp": boss.hp, "max_hp": boss.max_hp, "damage": dmg, "by": user.display_name}, to_overlay=True, to_all=True)
    if boss.hp <= 0:
        boss.active = False
        rar = roll_rarity(boost=0.18)
        db.add(InventoryItem(user_id=user.id, name=CHEST_NAMES[rar], rarity=rar, signature=f"Boss-Beute: {boss.boss_type}", is_chest=True, opened=False, item_type="chest"))
        user.dublonen += 60; user.xp += 50; user.reputation = (user.reputation or 0) + 15
        ensure_week(user); user.weekly_score = (user.weekly_score or 0) + 40
        a = grant_achievement(user, "boss_slayer", db)
        for pid in parts:
            if pid == user.id: continue
            puser = db.query(User).filter(User.id == pid).first()
            if puser:
                pr = roll_rarity(boost=0.06)
                db.add(InventoryItem(user_id=pid, name=CHEST_NAMES[pr], rarity=pr, signature=f"Boss-Teilnahme", is_chest=True, opened=False, item_type="chest"))
                puser.dublonen += 25; puser.xp += 20; puser.reputation = (puser.reputation or 0) + 5
        db.commit()
        await broadcast({"type": "boss_dead", "boss_type": boss.boss_type, "killer": user.display_name}, to_overlay=True, to_all=True)
        msg = f"🏆 {user.display_name} besiegte den Boss!"
        log_activity(msg, "boss_kill", db)
        await broadcast({"type": "alert", "text": msg, "severity": "boss_kill"}, to_overlay=True)
        newly = [{"id": "boss_slayer", **a}] if a else []
        return {"ok": True, "killed": True, "damage": dmg, "user": user_to_dict(user), "new_achievements": newly}
    return {"ok": True, "killed": False, "damage": dmg, "hp": boss.hp}

@app.get("/api/boss")
def get_boss(db: Session = Depends(get_db)):
    boss = db.query(BossState).filter(BossState.id == 1).first()
    if not boss: return {"active": False}
    return {"active": boss.active, "boss_type": boss.boss_type, "hp": boss.hp, "max_hp": boss.max_hp}

@app.post("/api/streamer/drop")
async def drop_chests(req: DropChestReq, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user or user.role != "streamer": raise HTTPException(403, "Nur Streamer")
    rar = req.rarity if req.rarity in CHEST_NAMES else "selten"
    viewers = db.query(User).filter(User.role == "viewer").all()
    for v in viewers:
        db.add(InventoryItem(user_id=v.id, name=CHEST_NAMES[rar], rarity=rar, signature=f"Geschenk von {user.display_name}", is_chest=True, opened=False, item_type="chest"))
    db.commit()
    msg = f"🎁 {user.display_name} verteilte {len(viewers)}× {CHEST_NAMES[rar]}!"
    log_activity(msg, "drop", db)
    await broadcast({"type": "alert", "text": msg, "severity": "legendary"}, to_overlay=True)
    return {"ok": True, "dropped": len(viewers), "rarity": rar}

@app.post("/api/streamer/weather")
async def set_weather(req: WeatherSet, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user or user.role != "streamer": raise HTTPException(403, "Nur Streamer")
    if req.weather not in ("klar", "nebel", "sturm", "blutmond"): raise HTTPException(400, "Ungültig")
    gs = db.query(GlobalState).filter(GlobalState.id == 1).first() or GlobalState(id=1)
    if not gs.weather: db.add(gs)
    gs.weather = req.weather; gs.weather_until = time.time() + 600
    db.commit()
    labels = {"klar": "Klare See", "nebel": "Nebel", "sturm": "Sturm", "blutmond": "Blutmond"}
    msg = f"🌊 Wetter: {labels[req.weather]}!"
    log_activity(msg, "weather", db)
    await broadcast({"type": "weather", "weather": req.weather, "label": labels[req.weather]}, to_all=True)
    await broadcast({"type": "alert", "text": msg, "severity": "boss"}, to_overlay=True)
    return {"ok": True, "weather": req.weather}

@app.post("/api/streamer/goal")
def set_goal(req: GoalSet, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user or user.role != "streamer": raise HTTPException(403, "Nur Streamer")
    gs = db.query(GlobalState).filter(GlobalState.id == 1).first()
    if not gs:
        gs = GlobalState(id=1); db.add(gs)
    gs.streamer_goal = max(50, req.goal)
    gs.streamer_goal_progress = 0
    gs.streamer_goal_label = req.label or "Crew-Beute diese Woche"
    db.commit()
    return {"ok": True, "goal": gs.streamer_goal, "label": gs.streamer_goal_label}

@app.post("/api/streamer/apply")
def apply_streamer(req: ApplyStreamer, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    if user.role == "streamer": raise HTTPException(400, "Du bist bereits Streamer")
    existing = db.query(StreamerApplication).filter(
        StreamerApplication.user_id == user.id, StreamerApplication.status == "pending").first()
    if existing: raise HTTPException(400, "Bewerbung läuft bereits")
    app_row = StreamerApplication(user_id=user.id, message=(req.message or "")[:400],
        status="pending", created_at=time.time())
    db.add(app_row); db.commit(); db.refresh(app_row)
    log_activity(f"📝 {user.display_name} hat sich als Streamer beworben.", "admin", db)
    return {"ok": True, "application_id": app_row.id, "msg": "Bewerbung eingereicht. Ein Admin prüft sie."}

@app.get("/api/streamer/my-application")
def my_application(token: str = Query(...), db: Session = Depends(get_db)):
    user = get_user_from_token(token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    apps = db.query(StreamerApplication).filter(StreamerApplication.user_id == user.id).order_by(StreamerApplication.id.desc()).all()
    return [{"id": a.id, "status": a.status, "message": a.message, "admin_note": a.admin_note,
             "invite_code": a.invite_code, "created_at": a.created_at} for a in apps]

@app.get("/api/admin/applications")
def admin_applications(token: str = Query(...), db: Session = Depends(get_db)):
    user = get_user_from_token(token, db)
    if not user or not user.is_admin: raise HTTPException(403, "Nur Admin")
    apps = db.query(StreamerApplication).order_by(StreamerApplication.id.desc()).limit(100).all()
    out = []
    for a in apps:
        u = db.query(User).filter(User.id == a.user_id).first()
        out.append({
            "id": a.id, "status": a.status, "message": a.message, "admin_note": a.admin_note,
            "invite_code": a.invite_code, "created_at": a.created_at,
            "user": {"id": u.id, "display_name": u.display_name, "username": u.username,
                     "ship_level": u.ship_level, "dublonen": u.dublonen, "reputation": u.reputation,
                     "rep_rank": rep_rank(u.reputation or 0)} if u else None,
        })
    return out

@app.get("/api/admin/players")
def admin_players(token: str = Query(...), db: Session = Depends(get_db)):
    user = get_user_from_token(token, db)
    if not user or not user.is_admin: raise HTTPException(403, "Nur Admin")
    players = db.query(User).order_by(User.id).all()
    out = []
    for u in players:
        emp = db.query(Empire).filter(Empire.id == u.empire_id).first() if u.empire_id else None
        isl = db.query(Island).filter(Island.user_id == u.id).first()
        out.append({
            **user_to_dict(u),
            "empire_name": emp.name if emp else None,
            "island_name": isl.name if isl else None,
            "island_pop": isl.population if isl else 0,
            "island_prosperity": isl.prosperity if isl else 0,
        })
    return out

@app.get("/api/admin/player/{player_id}")
def admin_player_profile(player_id: int, token: str = Query(...), db: Session = Depends(get_db)):
    admin = get_user_from_token(token, db)
    if not admin or not admin.is_admin: raise HTTPException(403, "Nur Admin")
    u = db.query(User).filter(User.id == player_id).first()
    if not u: raise HTTPException(404, "Spieler nicht gefunden")
    inv = db.query(InventoryItem).filter(InventoryItem.user_id == u.id).all()
    isl = ensure_island(u, db)
    emp = db.query(Empire).filter(Empire.id == u.empire_id).first() if u.empire_id else None
    apps = db.query(StreamerApplication).filter(StreamerApplication.user_id == u.id).all()
    return {
        "user": user_to_dict(u),
        "inventory": [{"name": i.name, "rarity": i.rarity, "is_chest": i.is_chest} for i in inv[:50]],
        "island": island_to_dict(isl),
        "empire": empire_to_dict(emp, db) if emp else None,
        "applications": [{"id": a.id, "status": a.status, "message": a.message} for a in apps],
    }

@app.post("/api/admin/resolve")
async def admin_resolve(req: AdminResolve, db: Session = Depends(get_db)):
    admin = get_user_from_token(req.token, db)
    if not admin or not admin.is_admin: raise HTTPException(403, "Nur Admin")
    app_row = db.query(StreamerApplication).filter(StreamerApplication.id == req.application_id).first()
    if not app_row: raise HTTPException(404, "Bewerbung nicht gefunden")
    if app_row.status != "pending": raise HTTPException(400, "Bereits bearbeitet")
    user = db.query(User).filter(User.id == app_row.user_id).first()
    if not user: raise HTTPException(404, "User fehlt")
    if req.action == "reject":
        app_row.status = "rejected"
        app_row.admin_note = req.note or "Abgelehnt"
        app_row.resolved_at = time.time()
        db.commit()
        log_activity(f"❌ Streamer-Bewerbung von {user.display_name} abgelehnt.", "admin", db)
        return {"ok": True, "status": "rejected"}
    if req.action != "approve":
        raise HTTPException(400, "action = approve|reject")
    # Approve: role streamer, starter resources, create empire + invite
    user.role = "streamer"
    user.dublonen += 500
    user.rum += 40
    user.holz += 80
    user.kanonen += 30
    user.ship_level = max(user.ship_level, 3)
    user.reputation = (user.reputation or 0) + 50
    code = secrets.token_urlsafe(10)[:12]
    emp = Empire(name=f"Flotte {user.display_name}", owner_id=user.id, invite_code=code,
                 level=1, treasury=200, member_count=1, motto="Neue Segel, neuer Ruhm!")
    db.add(emp); db.commit(); db.refresh(emp)
    user.empire_id = emp.id
    app_row.status = "approved"
    app_row.invite_code = code
    app_row.admin_note = req.note or "Willkommen an Bord, Kapitän!"
    app_row.resolved_at = time.time()
    ensure_island(user, db)
    db.commit()
    msg = f"✅ {user.display_name} ist jetzt Streamer-Kapitän! Empire gegründet."
    log_activity(msg, "admin", db)
    await broadcast({"type": "alert", "text": msg, "severity": "legendary"}, to_overlay=True)
    return {
        "ok": True, "status": "approved",
        "invite_code": code,
        "invite_url": f"/join?code={code}",
        "user": user_to_dict(user),
        "empire": empire_to_dict(emp, db),
        "starter_bonus": {"dublonen": 500, "rum": 40, "holz": 80, "kanonen": 30},
    }

@app.get("/api/empire")
def get_my_empire(token: str = Query(...), db: Session = Depends(get_db)):
    user = get_user_from_token(token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    if not user.empire_id:
        return {"empire": None}
    emp = db.query(Empire).filter(Empire.id == user.empire_id).first()
    if not emp: return {"empire": None}
    return {"empire": empire_to_dict(emp, db), "is_owner": emp.owner_id == user.id}

@app.post("/api/empire/create")
def create_empire(req: CreateEmpire, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    if user.role != "streamer": raise HTTPException(403, "Nur Streamer gründen Flotten")
    if user.empire_id:
        raise HTTPException(400, "Du hast bereits ein Empire")
    name = (req.name or f"Flotte {user.display_name}").strip()[:60]
    code = secrets.token_urlsafe(10)[:12]
    emp = Empire(name=name, owner_id=user.id, invite_code=code, level=1, treasury=100, member_count=1)
    db.add(emp); db.commit(); db.refresh(emp)
    user.empire_id = emp.id
    db.commit()
    return {"ok": True, "empire": empire_to_dict(emp, db)}

@app.post("/api/empire/join")
def join_empire(req: JoinEmpire, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    code = (req.code or "").strip()
    emp = db.query(Empire).filter(Empire.invite_code == code).first()
    if not emp: raise HTTPException(404, "Ungültiger Einladungslink / Code")
    if user.empire_id == emp.id:
        return {"ok": True, "msg": "Bereits Mitglied", "empire": empire_to_dict(emp, db)}
    if user.empire_id:
        raise HTTPException(400, "Du bist schon in einer Flotte – erst verlassen")
    user.empire_id = emp.id
    # welcome gift
    user.dublonen += 50
    user.rum += 5
    emp.member_count = db.query(User).filter(User.empire_id == emp.id).count()
    # empire levels up every 3 members
    emp.level = 1 + emp.member_count // 3
    db.commit()
    log_activity(f"🏴 {user.display_name} trat der Flotte „{emp.name}“ bei!", "empire", db)
    return {"ok": True, "msg": f"Willkommen in {emp.name}! (+50🪙)", "empire": empire_to_dict(emp, db), "user": user_to_dict(user)}

@app.post("/api/empire/leave")
def leave_empire(req: TokenReq, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    if not user.empire_id: raise HTTPException(400, "In keiner Flotte")
    emp = db.query(Empire).filter(Empire.id == user.empire_id).first()
    if emp and emp.owner_id == user.id:
        raise HTTPException(400, "Kapitän kann die Flotte nicht verlassen (nur auflösen)")
    user.empire_id = None
    if emp:
        emp.member_count = max(1, (emp.member_count or 1) - 1)
    db.commit()
    return {"ok": True, "user": user_to_dict(user)}

@app.get("/api/empire/by-code")
def empire_by_code(code: str = Query(...), db: Session = Depends(get_db)):
    emp = db.query(Empire).filter(Empire.invite_code == code).first()
    if not emp: raise HTTPException(404, "Code ungültig")
    return {"empire": {"name": emp.name, "level": emp.level, "member_count": emp.member_count,
                       "motto": emp.motto, "owner": (db.query(User).filter(User.id == emp.owner_id).first() or User()).display_name}}

@app.get("/api/island")
def get_island(token: str = Query(...), db: Session = Depends(get_db)):
    user = get_user_from_token(token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    isl = ensure_island(user, db)
    data = island_to_dict(isl)
    # ship / harbor visual state from active expedition
    exp = db.query(Expedition).filter(Expedition.user_id == user.id, Expedition.claimed == False).first()
    now = time.time()
    ships = []
    # docked ships scale with harbor level
    harbor_lvl = isl.harbor or 1
    docked = min(5, 1 + harbor_lvl)
    at_sea = False
    remaining = 0
    route_name = None
    if exp:
        remaining = max(0, (exp.start_ts + exp.duration) - now)
        at_sea = True
        route_name = ROUTES.get(exp.route, {}).get("name", exp.route)
        docked = max(0, docked - 1)
    for i in range(docked):
        ships.append({"id": i, "state": "docked", "slot": i})
    if at_sea:
        ships.append({"id": 99, "state": "sailing", "route": route_name, "remaining": remaining,
                      "progress": 1.0 - (remaining / max(1, exp.duration)) if exp else 0})
    data["ships"] = ships
    data["at_sea"] = at_sea
    data["sailing_route"] = route_name
    data["sailing_remaining"] = remaining
    data["ship_level"] = user.ship_level
    return data

@app.post("/api/island/build")
def build_on_island(req: BuildReq, db: Session = Depends(get_db)):
    """Start timed construction – building finishes after countdown."""
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    if req.building not in BUILDINGS: raise HTTPException(400, "Unbekanntes Gebäude")
    cfg = BUILDINGS[req.building]
    isl = ensure_island(user, db)
    lvl = getattr(isl, req.building, 0) or 0
    if lvl >= cfg["max"]: raise HTTPException(400, "Maximalstufe erreicht")
    job = parse_job(user.build_job)
    if job and job.get("ends_at", 0) > time.time():
        raise HTTPException(400, "Baustelle belegt: " + job.get("name", "?"))
    if job and job.get("ends_at", 0) <= time.time() and not job.get("claimed"):
        raise HTTPException(400, "Fertiges Gebäude zuerst abholen")
    cost_d = cfg["base_cost"] * (lvl + 1)
    cost_h = cfg["holz"] * (lvl + 1)
    if user.dublonen < cost_d or user.holz < cost_h:
        raise HTTPException(400, f"Braucht {cost_d}🪙 und {cost_h}🪵")
    user.dublonen -= cost_d
    user.holz -= cost_h
    # build time: 20s + 12s per target level, dockyard/portal slower
    base = 20 + (lvl + 1) * 12
    if req.building in ("fort", "portal", "manowar", "dockyard", "vault"):
        base = int(base * 1.4)
    # carpenter crew bonus
    owned = set(get_json_list(user.crew_json))
    for c in CREW_ROSTER:
        if c["id"] in owned and c.get("bonus") == "build":
            base = int(base * (1 - min(0.25, c["value"] / 100)))
    dur = max(8, int(base * BUILD_FACTOR))
    user.build_job = json.dumps({
        "building": req.building, "name": cfg["name"], "icon": cfg.get("icon", "🏗️"),
        "to_level": lvl + 1, "ends_at": time.time() + dur, "duration": dur, "claimed": False,
    }, ensure_ascii=False)
    db.commit()
    return {"ok": True, "msg": f"Bau gestartet: {cfg['name']} → L{lvl+1} ({dur}s)",
            "job": parse_job(user.build_job), "user": user_to_dict(user)}

@app.post("/api/island/build/claim")
def claim_building(req: TokenReq, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    job = parse_job(user.build_job)
    if not job: raise HTTPException(400, "Kein Bauauftrag")
    if job.get("ends_at", 0) > time.time():
        raise HTTPException(400, f"Noch {int(job['ends_at'] - time.time())}s Bauzeit")
    key = job.get("building")
    if key not in BUILDINGS:
        user.build_job = ""
        db.commit()
        raise HTTPException(400, "Ungültiger Bauauftrag")
    cfg = BUILDINGS[key]
    isl = ensure_island(user, db)
    lvl = getattr(isl, key, 0) or 0
    to_lvl = job.get("to_level") or (lvl + 1)
    setattr(isl, key, to_lvl)
    isl.population = (isl.population or 5) + cfg.get("pop", 1)
    isl.prosperity = (isl.prosperity or 0) + 10 + lvl * 5
    user.xp += 10
    user.reputation = (user.reputation or 0) + 3
    if key == "shipyard" and to_lvl >= 3:
        user.xp += 25
    user.build_job = ""
    bump_challenge(user, "build"); bump_stat(user, "builds")
    db.commit()
    return {"ok": True, "msg": f"{cfg['name']} Stufe {to_lvl} fertig!",
            "island": island_to_dict(isl), "user": user_to_dict(user)}

@app.post("/api/island/collect")
def collect_island(req: TokenReq, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    isl = ensure_island(user, db)
    now = time.time()
    # cooldown 60s for demo (would be hours in prod)
    if isl.last_collect_ts and now - isl.last_collect_ts < 60:
        left = int(60 - (now - isl.last_collect_ts))
        raise HTTPException(400, f"Insel-Ertrag erst in {left}s wieder bereit")
    harbor = isl.harbor or 1
    tavern = isl.tavern or 0
    warehouse = isl.warehouse or 0
    pop = isl.population or 5
    dublonen = 15 + harbor * 8 + warehouse * 5 + pop // 2
    rum = 2 + tavern * 2
    holz = 5 + warehouse * 3
    user.dublonen += dublonen
    user.rum += rum
    user.holz += holz
    isl.last_collect_ts = now
    # empire treasury share
    if user.empire_id:
        emp = db.query(Empire).filter(Empire.id == user.empire_id).first()
        if emp:
            share = max(1, dublonen // 10)
            emp.treasury = (emp.treasury or 0) + share
    db.commit()
    return {"ok": True, "gain": {"dublonen": dublonen, "rum": rum, "holz": holz},
            "user": user_to_dict(user), "island": island_to_dict(isl)}

@app.post("/api/island/rename")
def rename_island(req: IslandNameReq, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    isl = ensure_island(user, db)
    isl.name = (req.name or isl.name).strip()[:60]
    db.commit()
    return {"ok": True, "island": island_to_dict(isl)}




# ── v0.5 Crew / Craft / Research / Events / Codex meta ──


@app.get("/api/timers")
def get_timers(token: str = Query(...), db: Session = Depends(get_db)):
    """All active/claimable timers for HUD notifications."""
    user = get_user_from_token(token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    now = time.time()
    out = []
    for field, kind in (("research_job", "research"), ("ship_job", "ship"), ("build_job", "build")):
        job = parse_job(getattr(user, field, "") or "")
        if not job: continue
        left = max(0, (job.get("ends_at") or 0) - now)
        out.append({
            "kind": kind, "name": job.get("name") or kind,
            "icon": job.get("icon") or ("🔬" if kind=="research" else "🚢" if kind=="ship" else "🏗️"),
            "ends_at": job.get("ends_at"), "remaining": left,
            "ready": left <= 0, "duration": job.get("duration"),
        })
    exp = db.query(Expedition).filter(Expedition.user_id == user.id, Expedition.claimed == False).first()
    if exp:
        left = max(0, (exp.start_ts + exp.duration) - now)
        out.append({
            "kind": "expedition", "name": ROUTES.get(exp.route, {}).get("name", exp.route),
            "icon": "⛵", "ends_at": exp.start_ts + exp.duration, "remaining": left,
            "ready": left <= 0, "duration": exp.duration,
        })
    return {"timers": out, "now": now, "ready_count": sum(1 for t in out if t["ready"])}

@app.post("/api/empire/gift")
def empire_gift(req: dict, db: Session = Depends(get_db)):
    token = req.get("token")
    amount = int(req.get("amount") or 0)
    user = get_user_from_token(token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    if user.role != "streamer":
        raise HTTPException(403, "Nur Flotten-Kapitän / Streamer")
    if not user.empire_id:
        raise HTTPException(400, "Keine Flotte")
    if amount < 10 or amount > 500:
        raise HTTPException(400, "Betrag 10–500")
    if user.dublonen < amount:
        raise HTTPException(400, "Nicht genug Dublonen")
    emp = db.query(Empire).filter(Empire.id == user.empire_id).first()
    if not emp or emp.owner_id != user.id:
        raise HTTPException(403, "Nur der Kapitän kann aus der eigenen Tasche schenken")
    user.dublonen -= amount
    emp.treasury = (emp.treasury or 0) + amount
    members = db.query(User).filter(User.empire_id == emp.id, User.id != user.id).all()
    share = amount // max(1, len(members)) if members else 0
    for m in members:
        m.dublonen += max(1, share // 2)  # half to members, rest stays treasury
    db.commit()
    log_activity(f"🎁 {user.display_name} spendet {amount}🪙 an die Flotte!", "empire", db)
    return {"ok": True, "msg": f"{amount}🪙 an Flotte & Crew verteilt", "user": user_to_dict(user)}




@app.get("/api/shop")
def harbor_shop():
    return {"items": SHOP_ITEMS, "flavor": "Hafenmarkt – frische Ware bei Flut."}

@app.post("/api/shop/buy")
def shop_buy(req: dict, db: Session = Depends(get_db)):
    token = req.get("token"); item_id = req.get("item_id")
    user = get_user_from_token(token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    item = next((i for i in SHOP_ITEMS if i["id"] == item_id), None)
    if not item: raise HTTPException(404, "Ware nicht gefunden")
    if user.dublonen < item["cost"]:
        raise HTTPException(400, f"Brauchst {item['cost']}🪙")
    user.dublonen -= item["cost"]
    g = item["gain"]
    if "holz" in g: user.holz += g["holz"]
    if "rum" in g: user.rum += g["rum"]
    if "kanonen" in g: user.kanonen += g["kanonen"]
    if "xp" in g: user.xp += g["xp"]
    if "map_piece" in g: user.map_pieces = (user.map_pieces or 0) + g["map_piece"]
    if "item" in g:
        db.add(InventoryItem(user_id=user.id, name=g["item"], rarity="selten",
            signature="Hafenmarkt", opened=True, is_chest=False, item_type="shop"))
    bump_stat(user, "shop_buys")
    db.commit()
    return {"ok": True, "msg": f"Gekauft: {item['name']}", "user": user_to_dict(user)}

@app.post("/api/item/salvage")
def salvage_item(req: dict, db: Session = Depends(get_db)):
    token = req.get("token"); item_id = req.get("item_id")
    user = get_user_from_token(token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    it = db.query(InventoryItem).filter(InventoryItem.id == item_id, InventoryItem.user_id == user.id).first()
    if not it: raise HTTPException(404, "Item nicht gefunden")
    if it.is_chest and not it.opened:
        raise HTTPException(400, "Kiste zuerst öffnen")
    vals = SALVAGE_VALUES.get(it.rarity, {"dublonen": 5})
    gain = {}
    for k, v in vals.items():
        if k == "dublonen": user.dublonen += v
        elif k == "holz": user.holz += v
        elif k == "rum": user.rum += v
        gain[k] = v
    db.delete(it)
    user.salvage_count = (user.salvage_count or 0) + 1
    bump_stat(user, "salvaged")
    db.commit()
    return {"ok": True, "msg": f"Verwertet: {it.name}", "gain": gain, "user": user_to_dict(user)}

@app.post("/api/challenge/claim")
def claim_challenge(req: TokenReq, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    ensure_challenge(user)
    ch = json.loads(user.challenge_json or "{}")
    if not ch.get("done"):
        raise HTTPException(400, "Challenge noch nicht erfüllt")
    if ch.get("claimed"):
        raise HTTPException(400, "Bereits abgeholt")
    user.dublonen += ch.get("reward_d", 0)
    user.xp += ch.get("reward_xp", 0)
    user.reputation = (user.reputation or 0) + 8
    ch["claimed"] = True
    user.challenge_json = json.dumps(ch, ensure_ascii=False)
    bump_stat(user, "challenges")
    db.commit()
    return {"ok": True, "msg": f"Challenge belohnt: +{ch.get('reward_d')}🪙", "user": user_to_dict(user)}

@app.get("/api/profile")
def get_profile(token: str = Query(...), db: Session = Depends(get_db)):
    user = get_user_from_token(token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    ensure_challenge(user)
    isl = ensure_island(user, db)
    inv_count = db.query(InventoryItem).filter(InventoryItem.user_id == user.id).count()
    return {
        "user": user_to_dict(user),
        "island": {"name": isl.name, "population": isl.population, "prosperity": isl.prosperity},
        "inventory_count": inv_count,
        "owned_ships": get_json_list(user.owned_ships) or ["sloop"],
        "crew_count": len(get_json_list(user.crew_json)),
        "research_count": len(get_json_list(user.research_json)),
        "challenge": json.loads(user.challenge_json) if user.challenge_json else None,
        "stats": get_stats(user),
    }


@app.get("/api/content/meta")
def content_meta():
    return {
        "routes": len(ROUTES),
        "items": sum(len(v) for v in ITEM_POOL.values()),
        "buildings": len(BUILDINGS),
        "crew": len(CREW_ROSTER),
        "recipes": len(CRAFT_RECIPES),
        "research": len(RESEARCH_TREE),
        "achievements": len(ACHIEVEMENTS),
        "regions": REGIONS,
        "fish": len(FISH_TABLE),
        "factions": len(FACTIONS),
        "naval": len(NAVAL_BATTLES),
        "version": "0.8.0",
    }

@app.get("/api/routes")
def get_routes_v5(region: str = Query(None)):
    out = []
    for k, v in ROUTES.items():
        if region and v.get("region") != region:
            continue
        out.append({"key": k, **{kk: vv for kk, vv in v.items() if kk != "loot_mult"}})
    return out

@app.get("/api/crew/roster")
def crew_roster(token: str = Query(...), db: Session = Depends(get_db)):
    user = get_user_from_token(token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    owned = set(get_json_list(user.crew_json))
    return [{**c, "hired": c["id"] in owned} for c in CREW_ROSTER]

@app.post("/api/crew/hire")
def hire_crew(req: HireCrew, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    crew = next((c for c in CREW_ROSTER if c["id"] == req.crew_id), None)
    if not crew: raise HTTPException(404, "Crew nicht gefunden")
    owned = get_json_list(user.crew_json)
    if crew["id"] in owned: raise HTTPException(400, "Bereits angeheuert")
    # capacity: 2 + barracks level
    isl = ensure_island(user, db)
    cap = 2 + (isl.barracks or 0)
    if len(owned) >= cap:
        raise HTTPException(400, f"Crew voll (Kapazität {cap}). Baue Kasematten!")
    if user.dublonen < crew["cost"]:
        raise HTTPException(400, f"Brauchst {crew['cost']} Dublonen")
    user.dublonen -= crew["cost"]
    owned.append(crew["id"])
    user.crew_json = json.dumps(owned)
    user.reputation = (user.reputation or 0) + 5
    a = grant_achievement(user, "crew_leader", db) if len(owned) >= 3 else None
    db.commit()
    newly = [{"id": "crew_leader", **a}] if a else []
    return {"ok": True, "user": user_to_dict(user), "hired": crew, "new_achievements": newly}

@app.get("/api/craft/recipes")
def craft_recipes():
    return CRAFT_RECIPES

@app.post("/api/craft")
def do_craft(req: CraftReq, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    rec = next((r for r in CRAFT_RECIPES if r["id"] == req.recipe_id), None)
    if not rec: raise HTTPException(404, "Rezept unbekannt")
    cost_d = rec.get("cost_d", 0)
    cost_h = rec.get("cost_h", 0)
    cost_r = rec.get("cost_r", 0)
    if user.dublonen < cost_d or user.holz < cost_h or user.rum < cost_r:
        raise HTTPException(400, "Nicht genug Ressourcen")
    user.dublonen -= cost_d
    user.holz -= cost_h
    user.rum -= cost_r
    gain = rec.get("gain", {})
    if "kanonen" in gain: user.kanonen += gain["kanonen"]
    if "rum" in gain: user.rum += gain["rum"]
    if "xp" in gain: user.xp += gain["xp"]
    if "map_piece" in gain: user.map_pieces = (user.map_pieces or 0) + gain["map_piece"]
    if "item" in gain:
        db.add(InventoryItem(user_id=user.id, name=gain["item"], rarity="selten",
            signature="Hergestellt", opened=True, is_chest=False, item_type="crafted"))
    user.craft_count = (user.craft_count or 0) + 1
    bump_challenge(user, "craft"); bump_stat(user, "craft")
    a = grant_achievement(user, "crafter", db) if user.craft_count >= 5 else None
    db.commit()
    newly = [{"id": "crafter", **a}] if a else []
    return {"ok": True, "msg": f"Hergestellt: {rec['name']}", "user": user_to_dict(user), "new_achievements": newly}

@app.get("/api/research")
def get_research(token: str = Query(...), db: Session = Depends(get_db)):
    user = get_user_from_token(token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    done = set(get_json_list(user.research_json))
    out = []
    for r in RESEARCH_TREE:
        locked = bool(r.get("req") and r["req"] not in done)
        out.append({**r, "done": r["id"] in done, "locked": locked})
    return out

@app.post("/api/research")
def do_research(req: ResearchReq, db: Session = Depends(get_db)):
    """Start timed research – does not complete instantly."""
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    node = next((r for r in RESEARCH_TREE if r["id"] == req.research_id), None)
    if not node: raise HTTPException(404, "Forschung unbekannt")
    done = get_json_list(user.research_json)
    if node["id"] in done: raise HTTPException(400, "Bereits erforscht")
    if node.get("req") and node["req"] not in done:
        raise HTTPException(400, "Voraussetzung fehlt")
    job = parse_job(user.research_job)
    if job and job.get("ends_at", 0) > time.time():
        raise HTTPException(400, "Forschung läuft bereits: " + job.get("name", "?"))
    # if previous job finished but unclaimed, block
    if job and job.get("ends_at", 0) <= time.time() and not job.get("claimed"):
        raise HTTPException(400, "Hole zuerst die fertige Forschung ab")
    if user.xp < node["cost_xp"] or user.dublonen < node["cost_d"]:
        raise HTTPException(400, f"Brauchst {node['cost_xp']} XP und {node['cost_d']}🪙")
    user.xp -= node["cost_xp"]
    user.dublonen -= node["cost_d"]
    # duration: demo 30–180s based on cost; archive building speeds up
    isl = ensure_island(user, db)
    base = max(30, min(180, 25 + node["cost_xp"] // 2))
    speed = 1.0 - min(0.4, (isl.archive or 0) * 0.05)
    dur = max(8, int(base * speed * BUILD_FACTOR))
    user.research_job = json.dumps({
        "id": node["id"], "name": node["name"], "ends_at": time.time() + dur,
        "duration": dur, "claimed": False,
    }, ensure_ascii=False)
    db.commit()
    return {"ok": True, "msg": f"Forschung gestartet: {node['name']} ({dur}s)", "job": parse_job(user.research_job), "user": user_to_dict(user)}

@app.post("/api/research/claim")
def claim_research(req: TokenReq, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    job = parse_job(user.research_job)
    if not job: raise HTTPException(400, "Keine Forschung aktiv")
    if job.get("ends_at", 0) > time.time():
        raise HTTPException(400, f"Noch {int(job['ends_at'] - time.time())}s")
    if job.get("claimed"): raise HTTPException(400, "Bereits abgeholt")
    done = get_json_list(user.research_json)
    if job["id"] not in done:
        done.append(job["id"])
    user.research_json = json.dumps(done)
    user.research_job = ""
    a = grant_achievement(user, "scholar", db) if len(done) >= 3 else None
    db.commit()
    newly = [{"id": "scholar", **a}] if a else []
    return {"ok": True, "msg": f"Erforscht: {job.get('name')}", "user": user_to_dict(user), "new_achievements": newly}

@app.post("/api/event/roll")
def roll_event(req: TokenReq, db: Session = Depends(get_db)):
    """Daily-ish random world event for the player."""
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    if user.event_until and user.event_until > time.time():
        ev = next((e for e in WORLD_EVENTS if e["id"] == user.event_id), None)
        return {"ok": True, "event": ev, "until": user.event_until, "cached": True}
    weights = [e["weight"] for e in WORLD_EVENTS]
    ev = random.choices(WORLD_EVENTS, weights=weights, k=1)[0]
    user.event_id = ev["id"]
    user.event_until = time.time() + 300  # 5 min demo
    db.commit()
    return {"ok": True, "event": ev, "until": user.event_until, "cached": False}

@app.get("/api/regions")
def get_regions():
    counts = {}
    for v in ROUTES.values():
        r = v.get("region", "?")
        counts[r] = counts.get(r, 0) + 1
    return [{"id": k, "name": REGIONS.get(k, k), "routes": counts.get(k, 0)} for k in REGIONS]




# ── v0.6 Fishing / Naval / Factions / Prestige ──
@app.get("/api/fish/table")
def fish_table():
    return FISH_TABLE

@app.post("/api/fish")
def do_fish(req: FishReq, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    isl = ensure_island(user, db)
    if (isl.fishery or 0) < 1:
        raise HTTPException(400, "Baue zuerst eine Fischerei auf der Insel!")
    now = time.time()
    cd = max(8, 20 - (isl.fishery or 0))
    if user.last_fish_ts and now - user.last_fish_ts < cd:
        raise HTTPException(400, f"Netz noch nass – {int(cd - (now - user.last_fish_ts))}s")
    weights = [f["weight"] + (isl.fishery or 0) for f in FISH_TABLE]
    catch = random.choices(FISH_TABLE, weights=weights, k=1)[0]
    user.last_fish_ts = now
    user.fish_count = (user.fish_count or 0) + 1
    bump_challenge(user, "fish"); bump_stat(user, "fish")
    user.dublonen += catch["value"]
    user.xp += 2 + catch["value"] // 20
    # rare fish as inventory trophy
    if catch["rarity"] in ("episch", "legendär", "verflucht"):
        db.add(InventoryItem(user_id=user.id, name=catch["name"], rarity=catch["rarity"],
            signature="Geangelt", opened=True, is_chest=False, item_type="fish"))
        add_to_collection(user, catch["name"])
    if user.fish_count >= 10:
        grant_achievement(user, "fisher", db)
    db.commit()
    return {"ok": True, "catch": catch, "user": user_to_dict(user)}

@app.get("/api/naval")
def list_naval():
    return NAVAL_BATTLES

@app.post("/api/naval/fight")
def naval_fight(req: NavalReq, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    battle = next((b for b in NAVAL_BATTLES if b["id"] == req.battle_id), None)
    if not battle: raise HTTPException(404, "Gefecht unbekannt")
    if user.ship_level < battle["diff"]:
        raise HTTPException(400, f"Schiff Level {battle['diff']} benötigt")
    if user.kanonen < 3:
        raise HTTPException(400, "Mindestens 3 Kanonenkugeln")
    user.kanonen -= 3
    # simple combat: player power vs hp
    power = ship_stats(user.ship_level)["firepower"] + random.randint(10, 40)
    # crew bonus
    owned = set(get_json_list(user.crew_json))
    for c in CREW_ROSTER:
        if c["id"] in owned and c["bonus"] == "firepower":
            power += c["value"]
    success = power >= battle["hp"] * random.uniform(0.35, 0.55)
    log = []
    hp = battle["hp"]
    rounds = 0
    while hp > 0 and rounds < 8:
        dmg = random.randint(power // 4, power // 2)
        hp -= dmg
        rounds += 1
        log.append(f"Salve {rounds}: −{dmg} (Rest {max(0,hp)})")
        if hp <= 0:
            break
        # enemy return fire
        edmg = random.randint(5, 15 + battle["diff"] * 3)
        if random.random() < 0.3:
            user.dublonen = max(0, user.dublonen - edmg)
            log.append(f"Gegentreffer: −{edmg}🪙")
    if hp <= 0:
        user.dublonen += battle["reward_d"]
        user.xp += battle["xp"]
        user.reputation = (user.reputation or 0) + battle["diff"] * 3
        user.naval_wins = (user.naval_wins or 0) + 1
        bump_challenge(user, "naval"); bump_stat(user, "naval_wins")
        user.weekly_score = (user.weekly_score or 0) + battle["xp"]
        db.add(InventoryItem(user_id=user.id, name=CHEST_NAMES["selten" if battle["diff"] < 3 else "episch"],
            rarity="selten" if battle["diff"] < 3 else "episch", signature=f"Seeschlacht: {battle['name']}",
            is_chest=True, opened=False, item_type="chest"))
        db.commit()
        return {"ok": True, "won": True, "log": log, "reward": battle["reward_d"], "xp": battle["xp"], "user": user_to_dict(user)}
    db.commit()
    return {"ok": True, "won": False, "log": log, "user": user_to_dict(user)}

@app.get("/api/factions")
def list_factions(token: str = Query(...), db: Session = Depends(get_db)):
    user = get_user_from_token(token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    return [{**f, "joined": user.faction_id == f["id"]} for f in FACTIONS]

@app.post("/api/factions/join")
def join_faction(req: FactionJoin, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    if not any(f["id"] == req.faction_id for f in FACTIONS):
        raise HTTPException(404, "Fraktion unbekannt")
    user.faction_id = req.faction_id
    user.faction_rep = max(user.faction_rep or 0, 10)
    user.reputation = (user.reputation or 0) + 10
    db.commit()
    name = next(f["name"] for f in FACTIONS if f["id"] == req.faction_id)
    return {"ok": True, "msg": f"Beigetreten: {name}", "user": user_to_dict(user)}

@app.post("/api/prestige")
def do_prestige(req: PrestigeReq, db: Session = Depends(get_db)):
    """Prestige reset: requires high ship level, grants permanent bonus."""
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    if user.ship_level < 8:
        raise HTTPException(400, "Schiff Level 8 für Prestige nötig")
    if user.xp < 500:
        raise HTTPException(400, "Mindestens 500 XP")
    user.prestige = (user.prestige or 0) + 1
    user.ship_level = max(3, user.ship_level - 4)
    user.xp = user.xp // 4
    user.dublonen += 300 * user.prestige
    user.reputation = (user.reputation or 0) + 100
    db.commit()
    return {"ok": True, "msg": f"Prestige {user.prestige}! Permanenter Ruhm.", "user": user_to_dict(user)}




@app.get("/api/ships")
def list_ships(token: str = Query(...), db: Session = Depends(get_db)):
    user = get_user_from_token(token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    isl = ensure_island(user, db)
    owned = get_json_list(user.owned_ships) or ["sloop"]
    if "sloop" not in owned:
        owned = ["sloop"] + [x for x in owned if x != "sloop"]
        user.owned_ships = json.dumps(owned)
        db.commit()
    job = parse_job(user.ship_job)
    out = []
    for sid, st in SHIP_TYPES.items():
        dur = max(8, int(st["build_time"] * (1 - min(0.35, (isl.shipyard or 0) * 0.05)) * BUILD_FACTOR))
        out.append({
            "id": sid, "name": st["name"], "icon": st["icon"], "class": st["class"], "desc": st["desc"],
            "cost_d": st["cost_d"], "cost_h": st["cost_h"], "cost_r": st["cost_r"],
            "min_shipyard": st["min_shipyard"], "build_time": st["build_time"],
            "build_time_effective": dur,
            "speed_bonus": st["speed_bonus"], "loot_bonus": st["loot_bonus"],
            "firepower": st["firepower"], "cargo": st["cargo"],
            "owned": sid in owned, "active": (user.active_ship or "sloop") == sid,
            "locked": (isl.shipyard or 0) < st["min_shipyard"],
        })
    return {"ships": out, "job": job, "now": time.time(), "shipyard": isl.shipyard or 0}

@app.post("/api/ships/build")
def start_ship_build(req: ShipBuild, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    st = SHIP_TYPES.get(req.ship_id)
    if not st: raise HTTPException(404, "Schiffstyp unbekannt")
    isl = ensure_island(user, db)
    if (isl.shipyard or 0) < st["min_shipyard"]:
        raise HTTPException(400, f"Werft Stufe {st['min_shipyard']} nötig")
    owned = get_json_list(user.owned_ships) or ["sloop"]
    if req.ship_id in owned:
        raise HTTPException(400, "Schiff bereits im Besitz")
    job = parse_job(user.ship_job)
    if job and job.get("ends_at", 0) > time.time():
        raise HTTPException(400, "Werft belegt: " + job.get("name", "?"))
    if job and job.get("ends_at", 0) <= time.time() and not job.get("claimed"):
        raise HTTPException(400, "Fertiges Schiff zuerst abholen")
    if user.dublonen < st["cost_d"] or user.holz < st["cost_h"] or user.rum < st["cost_r"]:
        raise HTTPException(400, f"Brauchst {st['cost_d']}🪙 {st['cost_h']}🪵 {st['cost_r']}🍾")
    user.dublonen -= st["cost_d"]
    user.holz -= st["cost_h"]
    user.rum -= st["cost_r"]
    dur = max(8, int(st["build_time"] * (1 - min(0.35, (isl.shipyard or 0) * 0.05)) * BUILD_FACTOR))
    user.ship_job = json.dumps({
        "type": req.ship_id, "name": st["name"], "icon": st["icon"],
        "ends_at": time.time() + dur, "duration": dur, "claimed": False,
    }, ensure_ascii=False)
    db.commit()
    return {"ok": True, "msg": f"Kiellegung: {st['name']} – fertig in {dur}s", "job": parse_job(user.ship_job), "user": user_to_dict(user)}

@app.post("/api/ships/claim")
def claim_ship(req: TokenReq, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    job = parse_job(user.ship_job)
    if not job: raise HTTPException(400, "Kein Bauauftrag")
    if job.get("ends_at", 0) > time.time():
        raise HTTPException(400, f"Noch {int(job['ends_at'] - time.time())}s in der Werft")
    owned = get_json_list(user.owned_ships) or ["sloop"]
    sid = job.get("type")
    if sid and sid not in owned:
        owned.append(sid)
    user.owned_ships = json.dumps(owned)
    user.ship_job = ""
    user.xp += 25
    db.commit()
    return {"ok": True, "msg": f"{job.get('name')} ist stapellauf-fertig!", "user": user_to_dict(user), "owned_ships": owned}

@app.post("/api/ships/select")
def select_ship(req: ShipSelect, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    owned = get_json_list(user.owned_ships) or ["sloop"]
    if req.ship_id not in owned and req.ship_id != "sloop":
        raise HTTPException(400, "Schiff nicht im Besitz")
    if req.ship_id not in SHIP_TYPES:
        raise HTTPException(404, "Unbekannt")
    user.active_ship = req.ship_id
    db.commit()
    return {"ok": True, "user": user_to_dict(user), "msg": f"Aktives Schiff: {SHIP_TYPES[req.ship_id]['name']}"}




# ── Streamer Boost Codes (max 14 / week, reset Monday 00:00:01) ──
MAX_WEEKLY_CODES = 14

@app.get("/api/streamer/codes")
def list_boost_codes(token: str = Query(...), db: Session = Depends(get_db)):
    user = get_user_from_token(token, db)
    if not user or user.role != "streamer":
        raise HTTPException(403, "Nur Streamer")
    purge_old_streamer_codes(db)
    wk = week_key_now()
    rows = db.query(StreamerCode).filter(
        StreamerCode.streamer_id == user.id,
        StreamerCode.week_key == wk,
    ).order_by(StreamerCode.created_at.desc()).all()
    used = sum(1 for r in rows if r.redeemed_by)
    out = []
    for r in rows:
        redeemer = None
        if r.redeemed_by:
            u = db.query(User).filter(User.id == r.redeemed_by).first()
            redeemer = u.display_name if u else str(r.redeemed_by)
        out.append({
            "code": r.code, "effect": r.effect, "week_key": r.week_key,
            "created_at": r.created_at, "redeemed": bool(r.redeemed_by),
            "redeemer": redeemer, "redeemed_at": r.redeemed_at, "active": r.active,
        })
    return {
        "week_key": wk,
        "used_quota": len(rows),
        "max_quota": MAX_WEEKLY_CODES,
        "remaining": max(0, MAX_WEEKLY_CODES - len(rows)),
        "redeemed_count": used,
        "codes": out,
        "reset_hint": "Kontingent und ungenutzte Codes werden Montag 00:00:01 zurückgesetzt/gelöscht.",
    }

@app.post("/api/streamer/codes")
def create_boost_code(req: CreateBoostCode, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user or user.role != "streamer":
        raise HTTPException(403, "Nur Streamer können Codes erstellen")
    purge_old_streamer_codes(db)
    if count_streamer_codes(user.id, db) >= MAX_WEEKLY_CODES:
        raise HTTPException(400, f"Wochenkontingent erschöpft ({MAX_WEEKLY_CODES}). Neu ab Montag 00:00:01.")
    effect = req.effect if req.effect in ("speed_research", "speed_ship", "speed_all", "finish_timers") else "speed_all"
    for _ in range(20):
        code = gen_boost_code()
        if not db.query(StreamerCode).filter(StreamerCode.code == code).first():
            break
    else:
        raise HTTPException(500, "Code-Generierung fehlgeschlagen")
    row = StreamerCode(
        code=code, streamer_id=user.id, effect=effect,
        week_key=week_key_now(), created_at=time.time(), active=True,
    )
    db.add(row)
    db.commit()
    return {
        "ok": True,
        "code": code,
        "effect": effect,
        "week_key": row.week_key,
        "remaining": MAX_WEEKLY_CODES - count_streamer_codes(user.id, db),
        "msg": f"Code {code} erstellt. Ungenutzte Codes verfallen Montag 00:00:01.",
    }

def _apply_code_effect(user: User, effect: str) -> str:
    """Mutates user research_job / ship_job / expedition timers. Returns description."""
    notes = []
    now = time.time()

    def finish_job_field(field: str, label: str):
        raw = getattr(user, field, "") or ""
        job = parse_job(raw)
        if job and job.get("ends_at", 0) > now:
            job["ends_at"] = now - 1
            job["boosted"] = True
            setattr(user, field, json.dumps(job, ensure_ascii=False))
            notes.append(f"{label} fertig")
            return True
        return False

    def speed_job_field(field: str, label: str, factor: float = 0.5):
        raw = getattr(user, field, "") or ""
        job = parse_job(raw)
        if job and job.get("ends_at", 0) > now:
            left = job["ends_at"] - now
            job["ends_at"] = now + left * factor
            job["boosted"] = True
            setattr(user, field, json.dumps(job, ensure_ascii=False))
            notes.append(f"{label} −{int((1-factor)*100)}% Zeit")
            return True
        return False

    if effect == "finish_timers":
        finish_job_field("research_job", "Forschung")
        finish_job_field("ship_job", "Schiffsbau")
        finish_job_field("build_job", "Gebäudebau")
        # active expedition
        # handled by caller with db if needed
    elif effect == "speed_research":
        if not speed_job_field("research_job", "Forschung", 0.35):
            notes.append("Keine laufende Forschung")
    elif effect == "speed_ship":
        if not speed_job_field("ship_job", "Schiffsbau", 0.35):
            notes.append("Kein laufender Schiffsbau")
    else:  # speed_all
        speed_job_field("research_job", "Forschung", 0.4)
        speed_job_field("ship_job", "Schiffsbau", 0.4)
        speed_job_field("build_job", "Gebäudebau", 0.4)
        if not notes:
            notes.append("Keine aktiven Timer – Code trotzdem eingelöst")
    return "; ".join(notes) if notes else "Boost angewendet"

@app.post("/api/codes/redeem")
def redeem_boost_code(req: RedeemBoostCode, db: Session = Depends(get_db)):
    user = get_user_from_token(req.token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    purge_old_streamer_codes(db)
    code = (req.code or "").strip().upper()
    row = db.query(StreamerCode).filter(StreamerCode.code == code, StreamerCode.active == True).first()
    if not row:
        raise HTTPException(404, "Code ungültig oder abgelaufen (Wochen-Reset Montag 00:00:01)")
    if row.week_key != week_key_now():
        row.active = False
        db.commit()
        raise HTTPException(400, "Code aus alter Woche – verfallen")
    if row.redeemed_by:
        raise HTTPException(400, "Code bereits eingelöst")
    # apply
    msg = _apply_code_effect(user, row.effect)
    # also speed active expedition by 50% for speed_all / finish
    if row.effect in ("speed_all", "finish_timers"):
        exp = db.query(Expedition).filter(Expedition.user_id == user.id, Expedition.claimed == False).first()
        if exp:
            now = time.time()
            end = exp.start_ts + exp.duration
            if end > now:
                if row.effect == "finish_timers":
                    exp.duration = max(1, now - exp.start_ts - 1)
                else:
                    left = end - now
                    exp.duration = max(1, (now - exp.start_ts) + left * 0.4)
                msg += "; Kaperfahrt beschleunigt"
    row.redeemed_by = user.id
    row.redeemed_at = time.time()
    db.commit()
    st = db.query(User).filter(User.id == row.streamer_id).first()
    return {
        "ok": True,
        "msg": f"Code eingelöst! {msg}",
        "effect": row.effect,
        "from_streamer": st.display_name if st else "Streamer",
        "user": user_to_dict(user),
    }




# ── Twitch Login ───────────────────────────────────────
@app.get("/api/auth/config")
def auth_config():
    return {
        "twitch_enabled": bool(TWITCH_CLIENT_ID and TWITCH_CLIENT_SECRET),
        "demo_fallback": not bool(TWITCH_CLIENT_ID and TWITCH_CLIENT_SECRET),
        "redirect_uri": TWITCH_REDIRECT_URI,
        "public_base_url": PUBLIC_BASE_URL,
        "hint": "In der Twitch Developer Console unter OAuth Redirect URLs GENAU diese redirect_uri eintragen (Zeichen für Zeichen).",
    }

@app.get("/auth/twitch")
def twitch_login_start():
    """Redirect browser to Twitch authorize."""
    if not TWITCH_CLIENT_ID or not TWITCH_CLIENT_SECRET:
        raise HTTPException(503, "Twitch Login nicht konfiguriert. Setze TWITCH_CLIENT_ID und TWITCH_CLIENT_SECRET.")
    state = secrets.token_urlsafe(24)
    _oauth_states[state] = time.time()
    # drop old states
    cutoff = time.time() - 600
    for k in list(_oauth_states.keys()):
        if _oauth_states[k] < cutoff:
            _oauth_states.pop(k, None)
    params = {
        "client_id": TWITCH_CLIENT_ID,
        "redirect_uri": TWITCH_REDIRECT_URI,
        "response_type": "code",
        "scope": TWITCH_SCOPES,
        "state": state,
        "force_verify": "false",
    }
    print("[Twitch] Using redirect_uri=", TWITCH_REDIRECT_URI)
    url = "https://id.twitch.tv/oauth2/authorize?" + urllib.parse.urlencode(params)
    from fastapi.responses import RedirectResponse
    return RedirectResponse(url)

@app.get("/auth/twitch/callback")
async def twitch_callback(code: str = None, state: str = None, error: str = None, db: Session = Depends(get_db)):
    from fastapi.responses import RedirectResponse, HTMLResponse
    if error:
        return HTMLResponse(f"<h2>Twitch Login abgebrochen</h2><p>{error}</p><a href='/'>Zurück</a>", status_code=400)
    if not code or not state or state not in _oauth_states:
        return HTMLResponse("<h2>Ungültiger OAuth-State</h2><a href='/'>Zurück</a>", status_code=400)
    _oauth_states.pop(state, None)
    if not TWITCH_CLIENT_ID or not TWITCH_CLIENT_SECRET:
        return HTMLResponse("<h2>Twitch nicht konfiguriert</h2>", status_code=503)

    import httpx
    async with httpx.AsyncClient(timeout=20) as client:
        token_res = await client.post(
            "https://id.twitch.tv/oauth2/token",
            data={
                "client_id": TWITCH_CLIENT_ID,
                "client_secret": TWITCH_CLIENT_SECRET,
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": TWITCH_REDIRECT_URI,
            },
        )
        if token_res.status_code != 200:
            return HTMLResponse(f"<h2>Token-Fehler</h2><pre>{token_res.text}</pre><a href='/'>Zurück</a>", status_code=400)
        tokens = token_res.json()
        access = tokens.get("access_token")
        user_res = await client.get(
            "https://api.twitch.tv/helix/users",
            headers={
                "Authorization": f"Bearer {access}",
                "Client-Id": TWITCH_CLIENT_ID,
            },
        )
        if user_res.status_code != 200:
            return HTMLResponse(f"<h2>User-Info Fehler</h2><pre>{user_res.text}</pre>", status_code=400)
        data = user_res.json().get("data") or []
        if not data:
            return HTMLResponse("<h2>Kein Twitch-User</h2>", status_code=400)
        tw = data[0]

    twitch_id = str(tw.get("id"))
    login = (tw.get("login") or "").lower()
    display = tw.get("display_name") or login
    avatar = tw.get("profile_image_url") or ""

    user = db.query(User).filter(User.twitch_id == twitch_id).first()
    if not user:
        # username unique: prefer twitch login
        base = login or f"twitch_{twitch_id}"
        uname = base
        n = 1
        while db.query(User).filter(User.username == uname).first():
            uname = f"{base}_{n}"; n += 1
        user = User(
            username=uname,
            display_name=display,
            role="viewer",
            twitch_id=twitch_id,
            twitch_login=login,
            avatar_url=avatar,
            dublonen=250, rum=20, holz=40, kanonen=15, ship_level=1, xp=0,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        ensure_island(user, db)
        log_activity(f"🆕 {display} ist über Twitch an Bord!", "auth", db)
    else:
        user.display_name = display
        user.twitch_login = login
        user.avatar_url = avatar
        db.commit()

    user.is_admin = login == ADMIN_LOGIN
    db.commit()
    token = create_token(user.id)
    # hand token to frontend via hash/query then redirect home
    # Use fragment-less query for simplicity; frontend stores token
    return RedirectResponse(f"/#twitch_token={urllib.parse.quote(token)}")

@app.get("/api/auth/me-from-token")
def me_from_token(token: str = Query(...), db: Session = Depends(get_db)):
    user = get_user_from_token(token, db)
    if not user: raise HTTPException(401, "Ungültiger Token")
    ensure_week(user); ensure_quests(user); ensure_challenge(user); db.commit()
    return {"token": token, "user": user_to_dict(user)}


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept(); active_ws.add(websocket)
    try:
        db = SessionLocal()
        try:
            boss = db.query(BossState).filter(BossState.id == 1).first()
            if boss and boss.active:
                await websocket.send_text(json.dumps({"type": "boss_start", "boss_type": boss.boss_type,
                    "name": {"kraken": "Kraken", "geisterschiff": "Geisterschiff", "leviathan": "Leviathan"}.get(boss.boss_type, "Boss"),
                    "hp": boss.hp, "max_hp": boss.max_hp}))
        finally: db.close()
        while True:
            data = await websocket.receive_text()
            if data == "ping": await websocket.send_text(json.dumps({"type": "pong"}))
    except WebSocketDisconnect: pass
    finally: active_ws.discard(websocket)

@app.websocket("/ws/overlay")
async def overlay_websocket(websocket: WebSocket):
    await websocket.accept(); overlay_ws.add(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            if data == "ping": await websocket.send_text(json.dumps({"type": "pong"}))
    except WebSocketDisconnect: pass
    finally: overlay_ws.discard(websocket)

# Ohne Ordner: nur diese Dateiarten ausliefern (nie .py, .env oder die Datenbank)
PUBLIC = {p.name: p for p in Path(__file__).parent.iterdir() if p.suffix in (".css", ".js", ".woff2")}

@app.get("/static/{path:path}")
def static_file(path: str):
    file = PUBLIC.get(path.rsplit("/", 1)[-1])
    if not file:
        raise HTTPException(404)
    return FileResponse(file)

import sys
admin_tools.register(sys.modules[__name__])
ops.register(sys.modules[__name__])

@app.get("/impressum")
def impressum():
    return FileResponse("impressum.html")

@app.get("/datenschutz")
def datenschutz():
    return FileResponse("datenschutz.html")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=True, access_log=False)
