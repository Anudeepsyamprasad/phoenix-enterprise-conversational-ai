# FieldVoice (team Phoenix)

A Telugu-first voice agent that lets AC and appliance technicians close a job by speaking, built on the **Gemini Live API**.
Entry for *Build with Google Gemini: Voice & Conversational AI Challenge*, PS02 (voice-driven workflow automation).
Runs on Google Cloud: Gemini Live on the Gemini Enterprise Agent Platform, Vertex AI Search grounding, Cloud Run.

```
                                  ┌──────────── Cloud Run (asia-south1) ────────────┐
Phone browser (mic, 16 kHz PCM) ──WebSocket──▶ FastAPI relay ──Live API──▶ Gemini Live
Phone speaker (24 kHz PCM)      ◀──WebSocket── FastAPI relay ◀──────────── (Gemini Enterprise Agent Platform)
                                                   │
                                                   ├─▶ tool calls checked in Python
                                                   │   SQLite: jobs · van stock · approvals · closures · action log
                                                   └─▶ lookup_fault_code ─▶ Gemini + Vertex AI Search over manual PDFs
                                                                            (Cloud Storage), answer cites manual + page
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
| Fault-code answers grounded in manual PDFs with Vertex AI Search, citing manual and page (the live demo uses sample notes until the data store is loaded) | `lookup_fault_code` in `app/tools.py` |
| Visible latency (per turn, p50, p90, % under 1 s), barge-in count, cost per closure | phone screen + `/supervisor` |

The business rules live in plain Python, not in the prompt, so the model cannot close a job without a yes,
give a discount over the limit without approval, or use stock the van doesn't have. `tests/` checks these.

## Run it

FieldVoice runs on **Google Cloud**: Gemini Live on the Gemini Enterprise Agent Platform (formerly Vertex AI),
Vertex AI Search over the service manuals, and Cloud Run hosting, all billed to your project. No API key.

**Fastest path:** open Google Cloud Shell (nothing to install) and run:

```bash
git clone https://github.com/Anudeepsyamprasad/phoenix-enterprise-conversational-ai.git
cd phoenix-enterprise-conversational-ai/fieldvoice
./setup_gcp.sh YOUR_PROJECT_ID   # enables APIs, creates service accounts
./deploy.sh                      # prints the phone link and the supervisor link
```

Full details: [GCP_SETUP.md](GCP_SETUP.md). The short version once set up:

```bash
source .venv/bin/activate
uvicorn app.main:app --reload       # laptop: http://localhost:8000 and /supervisor
./deploy.sh                         # Cloud Run: prints the phone link and the supervisor link
python -m pytest -q                 # tests, no cloud needed
```

Use headphones for the first try so the agent doesn't hear itself. If the phone screen shows an error,
it is the real error from Google Cloud; GCP_SETUP.md step 4 lists the common ones.

## Demo script (Telugu-English, about 90 seconds)

1. "Hi, JOB 1042 close cheyyali. Gas 1.5 kg fill chesanu, oka 35 capacitor marchanu, customer UPI lo pay chesaru."
2. While it reads back, interrupt: "Kaadu kaadu, discount 300 ivvali, repeat customer." (barge-in + correction)
3. Agent says it needs the supervisor. On `/supervisor`, press **Approve**. The agent tells the technician right away.
4. "Avunu, close cheyyi." The job closes, stock drops on the supervisor desk, receipt link appears.
5. "Undo cheyyi, wrong job." Job reopens, stock comes back. Then close it again.
6. Turn on **Noise test** (or load a real compressor recording) and ask: "LG AC lo CH38 error vasthundi, em cheyyali?"
   The answer cites the manual page.
7. End on the supervisor desk: p50 latency, % under 1 second, barge-ins, cost per closure.

The Noise test panel accepts a real rooftop or compressor recording (30 seconds is enough), so noise resilience
can be shown with real noise rather than a synthetic hum.

## Known limits

- Without a Vertex AI Search data store, fault codes fall back to sample notes in `app/data/fault_codes.json`.
- Receipt "SMS" is logged, not sent.
- One technician (VAN-07) and three seeded jobs.
- Latency is measured in the browser from the end of your speech to the first reply audio, so it includes
  Gemini's end-of-speech wait (`SILENCE_DURATION_MS`) and any tool call in that turn.
- Gemini Live audio sessions last up to 15 minutes; tap the mic again to reconnect.
