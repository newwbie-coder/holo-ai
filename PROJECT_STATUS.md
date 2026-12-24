# Project status

Updated 28 Nov 2026.

## Completed

- Workspace is `D:\HOLO_AI`. The existing `.env` was left in place.
- Sangam read-only check succeeded against `https://hst.sangamcrm.com/api/v1`. The token can see the Lead module and its field list. No lead was read or changed.
- Gemini and OpenAI keys were accepted. Available voice models include `gemini-3.8-live` and `gpt-realtime-2.1`.
- Browser voice lab scaffold: provider and voice selection, Gemini Live websocket session, OpenAI Realtime WebRTC session, transcript, evaluation form, and session storage.
- Gemini ephemeral token request shape was accepted by `POST /v1beta/auth_tokens`.
- A live Gemini socket accepted the session setup and returned `setupComplete`. The browser receives that message as binary, so the page now decodes it before reading the setup result.

## Not done

- Voice tuning waits for real call feedback. Gemini, Sulafat, and Achird remain the working choice.
- The lab can attach a Sangam lead once a CRM username and password are in `.env`. The existing API token can read fields, but Sangam refuses the lead list with it.
- Call results are written to the attached Sangam lead when a lab call ends. A personal order is marked Lost Opportunity. A business enquiry is marked Qualified. The person's name is not overwritten.
- Real phone dialing is still later, and those lines need the TRAI A2P declaration to the operator.
- Hindi, Tamil, Telugu, Marathi, and Bengali are selectable for evaluation. None is marked production-ready.

## API configuration

| Name in `.env` | Use |
| --- | --- |
| `API URL` | Sangam base URL. Confirmed host `hst.sangamcrm.com`, path `/api/v1/`. |
| `TOKEN` | Sangam bearer token. Present. Not printed. |
| `GeminiApiKey` | Gemini Live. Present and accepted. |
| `ChatgptApiKey` | OpenAI Realtime. Present and accepted. |

Models in use: `gemini-3.8-live` for the working calls, `gpt-realtime-2.1` kept for comparison. Preferred Gemini voices: Sulafat and Achird.

## Sangam notes for the later write-back

Lead source values: IndiaMART, Justdial, Web Site, Direct, Walk in.

Useful fields: `phone`, `quantity_c`, `expected_order_value_c`, `query_message_c`, `city`, `name`, `remarks_c`, `comment`, `status`, `lost_reason`, `next_followup_date`.

Update shape from the public Postman collection: `POST /api/v1/save-data` with `field_name_list.attach.id`. The lead list uses a different envelope, `rest_data`, on `POST /api/v1/getentry-list-new`. Enjay forum replies have also shown `rest_data` for saves. Confirm the save body on this account before writing records.

The API module list currently returns only Lead.

## Architectural decisions

- Browser audio goes directly to the provider after the server mints a Gemini ephemeral token or exchanges an OpenAI SDP offer. Permanent keys stay in `.env`.
- PostgreSQL is the intended store. SQLite is the local fallback so the lab still records sessions when Docker is not running.
- The spoken script qualifies business versus small personal use. It does not sell.

## Testing

- Provider model lists were fetched. Secret values were not recorded.
- Automated tests cover configuration parsing, session setup, and evaluation storage.
- Spoken latency, interruption, and language quality are not measured yet.
