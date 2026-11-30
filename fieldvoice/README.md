# FieldVoice (team Phoenix)

A Telugu-first voice agent that lets AC and appliance technicians close a job by speaking, built on the **Gemini Live API**.
Entry for *Build with Google Gemini: Voice & Conversational AI Challenge*, PS02 (voice-driven workflow automation).

```
Phone browser (mic, 16 kHz PCM) ──WebSocket──▶ FastAPI relay ──Live API──▶ Gemini Live
Phone speaker (24 kHz PCM)      ◀──WebSocket── FastAPI relay ◀──────────── voice + tool calls
                                                   │
                                                   ▼  tool calls checked in Python
                                     SQLite: jobs · van stock · approvals · closures · action log
                                                   ▲
Supervisor desk (/supervisor) ── approve / reject ─┘  → decision is spoken to the technician
```

## What it does

| Feature | Where |
|---|---|
| Real-time voice-to-voice in Telugu, English and Telugu-English mix | `app/prompts.py`, Gemini Live native audio |
| Barge-in: speak over the agent and it stops at once | `interrupted` event clears the playback queue in `static/technician.js` |
| Noise test: mix compressor noise, or your own rooftop recording, into what Gemini hears | "Noise test" panel on the phone screen |
| Turn-taking tuned for noise (low start sensitivity, fast end of speech) | `.env` → `START_SENSITIVITY`, `SILENCE_DURATION_MS` |
| Job closure with read-back and a spoken "yes" before anything is saved | `prepare_closure` → `close_job` in `app/tools.py` |
| Van stock check, stock deducted on close | `check_van_stock`, `close_job` |
| Discount over ₹200 goes to the supervisor live; the decision is spoken back | `request_discount_approval`, `/supervisor` |
| Receipt generated and "sent" (demo SMS) | `/receipt/<id>` |
| Voice undo: "undo cheyyi" reopens the job, returns stock, voids the receipt | `undo_last_action` |
| Fault-code answers only from the loaded manuals, with manual and page | `lookup_fault_code`, `app/data/fault_codes.json` |
| Visible latency (per turn, p50, p90, % under 1 s), barge-in count, cost per closure | phone screen + `/supervisor` |

The business rules live in plain Python, not in the prompt, so the model cannot close a job without a yes,
give a discount over the limit without approval, or use stock the van doesn't have. `tests/` checks these.

## Run it on your laptop (about 10 minutes)

You need Python 3.11 or newer and Chrome.

1. **Get a Gemini API key.** Go to <https://aistudio.google.com/apikey>, pick your Google Cloud project that has the
   hackathon credit, and create a key.
2. **Open a terminal in this folder** (`fieldvoice/`) and set up Python:
   ```bash
   python -m venv .venv
   source .venv/bin/activate          # Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   ```
3. **Add your key.** Copy `.env.example` to `.env` and paste the key after `GEMINI_API_KEY=`.
   `.env` is ignored by git, so the key never gets committed.
4. **Start the server:**
   ```bash
   uvicorn app.main:app --reload
   ```
5. Open **<http://localhost:8000>** (technician phone) and **<http://localhost:8000/supervisor>** (supervisor desk) side by side.
   Tap the mic and speak. Use headphones for the first try so the agent doesn't hear itself.
6. **Run the tests** any time: `python -m pytest -q`

If the phone screen shows an error, it is the real error from Gemini. The most common one is the model name:
check the current Live model id on <https://ai.google.dev/gemini-api/docs/live-api> and set `GEMINI_MODEL` in `.env`.

To try it on your phone, deploy to Cloud Run (below): browsers only allow the mic on `https` or `localhost`.

## Demo script (Telugu-English, about 90 seconds)

1. "Hi, JOB 1042 close cheyyali. Gas 1.5 kg fill chesanu, oka 35 capacitor marchanu, customer UPI lo pay chesaru."
2. While it reads back, interrupt: "Kaadu kaadu, discount 300 ivvali, repeat customer." (barge-in + correction)
3. Agent says it needs the supervisor. On `/supervisor`, press **Approve**. The agent tells the technician right away.
4. "Avunu, close cheyyi." The job closes, stock drops on the supervisor desk, receipt link appears.
5. "Undo cheyyi, wrong job." Job reopens, stock comes back. Then close it again.
6. Turn on **Noise test** (or load a real compressor recording) and ask: "LG AC lo CH38 error vasthundi, em cheyyali?"
   The answer cites the manual page.
7. End on the supervisor desk: p50 latency, % under 1 second, barge-ins, cost per closure.

Record real rooftop/compressor noise on your phone (30 seconds is enough) and load it in the Noise test panel;
judges asked for real noise.

## Deploy to Cloud Run (gives you an https link for the phone)

```bash
gcloud run deploy fieldvoice --source . --region asia-south1 --allow-unauthenticated \
  --set-env-vars GEMINI_MODEL=gemini-3.8-live --set-secrets GEMINI_API_KEY=gemini-api-key:latest \
  --timeout 3600 --session-affinity
```

Create the secret first with `gcloud secrets create gemini-api-key --data-file=-` and paste the key.
`asia-south1` is Mumbai, closest to AP/Telangana. The SQLite file resets when the container restarts; that is fine for a demo.

## Known limits (be honest about these in the video)

- Fault-code entries in `app/data/fault_codes.json` are sample text. Replace them with text from real manuals you have.
- Receipt "SMS" is logged, not sent.
- One technician (VAN-07) and three seeded jobs.
- Latency is measured in the browser from the end of your speech to the first reply audio, so it includes
  Gemini's end-of-speech wait (`SILENCE_DURATION_MS`) and any tool call in that turn.
- Gemini Live audio sessions last up to 15 minutes; tap the mic again to reconnect.
