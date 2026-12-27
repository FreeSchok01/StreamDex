# CorsairDex ☠️

Piraten-Browsergame für Twitch-Streamer & Zuschauer (Playtest-Build).

**Zwei Modi:**

| Modus | Wo | Backend |
|-------|-----|---------|
| **Vollserver** | Lokal / VPS | Python FastAPI + SQLite + WebSockets |

---

## 🖥️ Voller Server (lokal)

```bash
pip install -r requirements.txt
# bei Schema-Wechsel: corsairdex.db löschen
python app.py
```

- Crew: http://localhost:8000  
- Streamer: http://localhost:8000/streamer  
- OBS Overlay: http://localhost:8000/overlay  
- Admin: http://localhost:8000/admin  

---

## Admin

Nur der Twitch-Account `freeschok`.

## Struktur

```
static/         → Assets für FastAPI
app.py          → Backend
game_data.py    → Content-Pack
requirements.txt
```

## Lizenz / Hinweis

Playtest-MVP. Kein proprietärer Font – Google Fonts (Cinzel/Montserrat o.ä. in CSS).


## Twitch Login

1. App erstellen: https://dev.twitch.tv/console/apps  
2. **OAuth Redirect URL** z. B. `http://localhost:8000/auth/twitch/callback`  
   (Produktion: `https://deine-domain.de/auth/twitch/callback`)  
3. Umgebungsvariablen setzen:

```bash
export TWITCH_CLIENT_ID="deine_client_id"
export TWITCH_CLIENT_SECRET="dein_secret"
export PUBLIC_BASE_URL="http://localhost:8000"
# optional:
# export TWITCH_REDIRECT_URI="http://localhost:8000/auth/twitch/callback"
python app.py
```

4. Im Browser nur noch **„Mit Twitch anmelden“**.

