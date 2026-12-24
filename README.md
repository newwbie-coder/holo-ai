# Holo AI voice lab

Browser laboratory for a spoken lead-qualification assistant. The assistant identifies itself as an AI, then distinguishes a business enquiry from a small personal order.

Phone calls are a separate service. For handover, start with `HANDOVER.md`.

## Run

From `D:\HOLO_AI`:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000 . Choose a provider and voice, allow the microphone, and speak.

The browser lab binds to localhost only. Phone calls use a separate server (below). Do not expose port 8000 on a network. A reachable lab would let someone spend the API keys.

## Phone calls

Plivo Audio Streaming sends the call audio to this PC over a WebSocket, and the app passes it to Gemini Live. No static IP or router change is needed.

Double-click `Start phone.cmd`, or run:

```powershell
.\.venv\Scripts\python scripts\start_phone.py
```

Wait for `READY`, then call the Plivo number. The script starts the phone server on port 8100, opens a temporary Cloudflare link (`tools\cloudflared.exe`) and points the Plivo application `audio-stream-holo-1` at it. The number answers only while that window is open and this PC is online. It is meant for testing.

- `python scripts\call_me.py +91XXXXXXXXXX` makes the agent ring a phone. Plivo bills the call.
- `python scripts\simulate_call.py` checks the link and Gemini without a phone call.
- `python scripts\recent_calls.py` shows what was said on recent calls.

### SIP (not in use)

`SIP_ENABLED=true` starts a SIP/RTP listener on TCP/UDP 5060 and RTP 10000-10100. It needs a server in India with a public IP address. A home connection behind carrier-grade NAT cannot receive these calls.

## Configuration

`.env` is already local and is ignored by git. The app reads these names:

- `API URL` and `TOKEN` for Sangam
- `GeminiApiKey`
- `ChatgptApiKey`

Optional: `COMPANY_NAME`, `GEMINI_LIVE_MODEL`, `OPENAI_REALTIME_MODEL`, `DATABASE_URL`.

To load real leads into the lab, also add `SANGAM_USERNAME` and `SANGAM_PASSWORD`. Put them in `.env` yourself. The API token cannot list leads.

PostgreSQL is preferred. Start it with `docker compose up -d`. If it is not running, session records are stored in `data/lab.sqlite`. Audio is not recorded.

## Tests

```powershell
.\.venv\Scripts\python -m pytest
```

A passing test does not mean a spoken call has been heard. That check is done in the browser with a microphone.

## Current call

The working questions map to existing Lead fields: buyer type, quantity, expected order value, city, and organisation name. The model is instructed not to quote prices or invent a minimum quantity. After a phone call, the result is written to Sangam: a new lead if the number is unknown, otherwise a note on the existing lead.
