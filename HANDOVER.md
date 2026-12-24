# Handover: Holo AI phone assistant

This is the working prototype for the hologram company. It answers the Plivo number, qualifies the caller, and writes the result to Sangam. After this handover, the company runs and finishes it.

The code lives in this folder. Secrets live only in `.env`, which is not part of the code and must not be emailed or committed.

## What it does today

- Incoming calls to `+91 80310 06264` are answered by an AI assistant. It says it is an AI, then asks whether the enquiry is for a business or personal use, the quantity, the order value, the city, and the organisation.
- It does not quote prices or give product specifications.
- After the call, Sangam is updated:
  - unknown number: a new lead is created, status New, source Direct;
  - known number: a note is added, and quantity is filled only if the lead had none. Status is left for the team.
- Outgoing calls work as a manual test (`scripts/call_me.py`). There is no automatic dialler.
- The browser page at http://127.0.0.1:8000 is a voice lab. It is separate from phone calls.

This was tested with calls from one phone. It has not been run for real customers.

## What the company must own

Create these in the company's name, then put the new values in `.env` on the server. Do not keep using a personal account.

| Account | Used for |
| --- | --- |
| Plivo, India data region, business KYC | The phone number and the calls |
| Google Gemini API, with billing | Listening and deciding what to say |
| Sangam CRM | Finding and saving leads |
| A server in India, plus a domain with HTTPS | Keeping the phone service online |

The current Plivo KYC is individual. A company should complete business KYC before real customer traffic. Individual KYC is limited to about ₹5,000 of usage a month and 5 calls at once.

Plivo credit on the account was low at handover. Add credit before launch.

## How it runs now, on one PC

This is only for testing. The number answers only while this PC is on and the phone window is open.

1. Install Python 3.11 and create the environment:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
```

2. Copy `.env.example` to `.env` and fill in the company's values. `PHONE_WEBHOOK_TOKEN` can be left blank; the start script creates one.
3. Download Cloudflare's tunnel tool to `tools\cloudflared.exe` from https://github.com/cloudflare/cloudflared/releases (file `cloudflared-windows-amd64.exe`).
4. Double-click `Start phone.cmd`. Wait for `READY`, then call the number.
5. Useful checks:

```powershell
.\.venv\Scripts\python scripts\recent_calls.py
.\.venv\Scripts\python scripts\plivo_calls.py
.\.venv\Scripts\python -m pytest
```

## What to build next, before real customers

Do these in order.

1. **Server in India.** A small machine in DigitalOcean Bangalore or AWS Mumbai. Render and Railway have no India region. A normal website-hosting plan is not enough: the service must stay running and hold a live audio connection for each call.
2. **A fixed address.** Point a domain at that server, with HTTPS, and set the Plivo application's answer URL to it. The temporary Cloudflare link used on the PC changes every restart and is not suitable for customers.
3. **Run only the phone service** (`backend/app/phone_app.py`) on the server. Do not publish the browser lab on port 8000.
4. **Fallback.** If the server is down, Plivo should send the caller to a person. Set a fallback answer URL on the Plivo application.
5. **Voice.** The current voice is Gemini Sulafat. Plivo voice samples are in `voice_samples/`. Using a Plivo voice, or an OpenAI voice, is a code change that has not been done.
6. **Confirm with Plivo** that sending the call audio from the India server to Gemini is allowed for this Indian number.
7. **Outgoing calls** only after incoming calls have been stable, and only to people who already enquired. Cold calling is not allowed. The company must keep consent records.

## If something breaks

| What you see | What to check |
| --- | --- |
| The number does not answer | The phone window is closed, the PC is off, or the temporary link changed. Start `Start phone.cmd` again and wait for `READY`. |
| The caller hears "not allowed to call this number" | Dial `080 3100 6264` from an Indian phone. If it still fails, check Plivo: the number must be active, KYC accepted, and linked to the application `audio-stream-holo-1`. |
| The call connects but nobody speaks | Read the phone window. A Gemini or Plivo error is printed there. |
| The call ends but Sangam is unchanged | The phone window prints `Sangam was not updated`. Check the Sangam login in `.env`. A call with no answers is not saved. |
| Plivo log shows 7011 | Plivo could not reach the answer URL. The server or the link is down. |

Rollback for the number: it previously pointed at the ElevenLabs SIP trunk. Do not switch it back unless you intend to use ElevenLabs again.

## Files worth knowing

| Path | Purpose |
| --- | --- |
| `backend/app/phone_app.py` | Answers Plivo and passes audio to Gemini |
| `backend/app/gemini_phone.py` | The Gemini conversation |
| `backend/app/prompts.py` | What the assistant is told to say |
| `backend/app/crm.py` | Saving a call to Sangam |
| `scripts/start_phone.py` | Starts the test setup on this PC |
| `.env` | Keys and passwords. Never commit or email this file |

## Secrets

Before or at handover, change every key and password that was used during development: Gemini, OpenAI, Sangam, and the Plivo auth token. Put the new values only in `.env` on the machine that will run the service.
