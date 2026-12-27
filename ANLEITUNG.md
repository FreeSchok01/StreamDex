# CorsairDex online stellen (GitHub + Render)

GitHub speichert nur den Code, Render führt ihn aus.

1. GitHub: neues **privates** Repository anlegen, „uploading an existing file“, alle Dateien hochladen.
2. Render: **New > Postgres** anlegen (bezahlter Plan; die Gratis-Datenbank läuft nach 30 Tagen ab). „Internal Database URL“ kopieren.
3. Render: **New > Web Service**, das GitHub-Repository wählen (bezahlter Plan, sonst schläft der Server ein).
   - Build Command: `pip install -r requirements.txt`
   - Start Command: `uvicorn app:app --host 0.0.0.0 --port $PORT --no-access-log`
4. Unter **Environment**: `DATABASE_URL` (aus Schritt 2), `TWITCH_CLIENT_ID`, `TWITCH_CLIENT_SECRET`, `TWITCH_REDIRECT_URI` = `https://DEIN-NAME.onrender.com/auth/twitch/callback`
5. In der Twitch Developer Console dieselbe Redirect-URL eintragen.
6. Backups: bei PostgreSQL macht das Spiel keine eigenen. Die Sicherungen bei Render prüfen.
