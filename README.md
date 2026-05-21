# localAgent

Personal local agent (Gemini + Gmail + calendar + news).

## Gmail: last 24 hours

1. [Google Cloud Console](https://console.cloud.google.com/) → create project → enable **Gmail API** and **Google Calendar API**
2. **Credentials** → **Create credentials** → **OAuth client ID** → **Desktop app**
3. Download JSON → save as `credentials.json` in this folder
4. **OAuth consent screen** → add your Gmail as a test user (if app is in Testing)
5. Open your OAuth client → **Authorized redirect URIs** → add both:
   - `http://localhost:8080/`
   - `http://127.0.0.1:8080/`
6. Run:

```powershell
pip install -r requirements.txt
python fetch_emails_24h.py
```

First run opens a browser to sign in. Results print to the terminal and save to `emails_24h.json`.

## Web UI (phone + desktop)

```powershell
pip install -r requirements.txt
python run_ui.py
```

- On your PC: http://127.0.0.1:8000
- On your phone (same Wi‑Fi): open the URL shown in the terminal (e.g. `http://192.168.x.x:8000`)

Tabs: **Home** (headlines + AI briefing), **Mail** (24h inbox + **draft replies**), **Chat** (Gemini), **More** (roadmap).

**News** uses public RSS feeds (Google News, BBC) — no extra API key. **AI briefing** combines inbox + calendar + headlines when you tap it on Home.

## Google Calendar

Uses **OAuth** (`credentials.json` + `token.json`) — **not** the “API key” from Credentials.

| In Cloud Console | Used by this app? |
|------------------|-------------------|
| **API key** (e.g. “GCal API”) | No — ignore for calendar |
| **OAuth Desktop app** JSON → `credentials.json` | Yes |
| **OAuth Web client** | No — create a **Desktop app** instead |

1. **APIs & Services → Library** → enable **Google Calendar API** (and Gmail API).
2. **Credentials → Create credentials → OAuth client ID → Desktop app** → Download JSON → save as `credentials.json` in this project folder.
3. OAuth client → **Authorized redirect URIs**: `http://localhost:8080/` and `http://127.0.0.1:8080/`
4. If you signed in before Calendar was added, **delete `token.json`**, then on your PC:

```powershell
python fetch_emails_24h.py
```

4. Open the UI — **Today** on Home shows calendar events; Profile shows Calendar status.

Calendar scope is read-only (`calendar.readonly`). To create/edit events later, add `calendar.events` scope in `tools/google_auth.py` and re-auth again.

### Reply assistant (Mail tab)

1. Tap **Find & draft replies** — Gemini picks emails needing a response (skips promos).
2. Edit the draft if needed → **Review & send** → confirm in the modal.
3. First time sending: delete `token.json` and refresh emails on your PC to grant **send** permission in Gmail.

**Note:** Gmail OAuth must be completed once on your PC (`python fetch_emails_24h.py` or first refresh in the UI). Allow Windows Firewall for port 8000 if your phone cannot connect.
