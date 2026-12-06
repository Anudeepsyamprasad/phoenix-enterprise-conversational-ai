# FieldVoice · Team Phoenix

**A Telugu-first, real-time voice agent that lets AC and appliance technicians close a job by speaking, built on Gemini Live on the Gemini Enterprise Agent Platform.**

Entry for **Build with Google Gemini: Voice & Conversational AI Challenge** (Hack2skill, India).
Track: **PS02, Voice-Driven Agentic Workflow Automation**.

[![FieldVoice demo video](docs/screenshots/demo-video-thumbnail.png)](https://youtu.be/qlqZNZIwL9c)

| | |
|---|---|
| Demo video (1–2 min) | <https://youtu.be/qlqZNZIwL9c> |
| Live prototype (Cloud Run) | <https://fieldvoice-he5yi46rcq-el.a.run.app> · supervisor desk at [`/supervisor`](https://fieldvoice-he5yi46rcq-el.a.run.app/supervisor) |
| Code | [`fieldvoice/`](fieldvoice/) · setup in [`fieldvoice/GCP_SETUP.md`](fieldvoice/GCP_SETUP.md) |
| Team | Phoenix · Rotta Anudeep Syamprasad |

---

## The problem

Field technicians finish jobs on rooftops, balconies and in kitchens, with tools in hand and a compressor running.
Closing a job today means typing the job id, parts, quantities, amount and payment mode into an English app.
Many technicians in Andhra Pradesh and Telangana are more comfortable in Telugu, so they put it off until evening or skip fields.

The service company pays for it: van stock that doesn't match, payments that don't reconcile, discounts given without approval,
and customers waiting for receipts.

The need is growing. India's room AC fleet is projected to rise from about 66 million (2022–23) to about 345 million (2036–37),
and the skilled AC technicians needed from 0.37 million to about 2 million (CEEW, Nov 2025).

## What FieldVoice does

The technician talks, in Telugu, English or a mix of both, the way they actually speak on site:

> "JOB 1042 close cheyyali. Gas 1.5 kg fill chesanu, oka 35 capacitor marchanu, customer UPI lo pay chesaru."

1. **Gemini Live** listens in real time and turns the speech into tool calls.
2. The backend **checks the job, the van's stock and the discount rules** (in code, not in the prompt).
3. The agent **reads the closure back** in Telugu-English and waits for a spoken *"avunu"*.
4. A discount over the technician's limit goes to the **supervisor desk** for live approval; the decision is spoken back.
5. On *yes*, it **closes the job, deducts van stock, records the payment and generates a receipt**.
6. *"Undo cheyyi"* reverses the last action. Every action is logged.
7. Ask about an error code (*"LG AC lo CH38 vasthundi"*) and it answers from the service manuals, naming the manual and page.

## Answering the judges' shortlist feedback

| Feedback | How the prototype shows it | Measured |
|---|---|---|
| Prove **sub-second latency** | Per-turn voice-to-voice latency on the phone; p50, p90 and % of turns under 1 s on the supervisor desk. Turn-taking is tuned (`SILENCE_DURATION_MS`, end-of-speech sensitivity). | p50 ≈ 936 ms · ≈ 55% of turns under 1 s (supervisor desk in the demo video) |
| **Barge-in** under **real rooftop / compressor noise** | Talking over the agent clears its audio at once (counter on screen). A noise-test panel mixes compressor noise, or a real recording from a rooftop, into exactly what Gemini hears. Low start-of-speech sensitivity keeps hum from counting as speech. | shown in demo video (count pending) |
| **Live supervisor discount approval** | Over-limit discount → request appears on `/supervisor` → Approve / Reject → agent tells the technician immediately and only then can the job close. | shown in demo video |
| **Receipt generation end to end** | Close → stock deducted, payment recorded, bilingual receipt at `/receipt/<id>`, link on the phone and the desk. | shown in demo video |

Latency figures are read from the supervisor desk in the recorded demo; nothing here is estimated. Items marked pending are shown live on the supervisor desk but have not yet been recorded from a repeatable test run, so no number is quoted.

## How it meets the challenge requirements

| Requirement | FieldVoice |
|---|---|
| Real-time voice-to-voice on Gemini Live | Browser mic (16 kHz PCM) ↔ FastAPI relay ↔ Gemini Live native audio (24 kHz back), with live captions |
| Indic / code-switched speech | Telugu, English and Telugu-English; agent replies in the technician's own mix, never switches to another language |
| Interruptions | Barge-in clears playback instantly; corrections ("kaadu, UPI") re-draft the closure |
| Noise resilience | Noise-test panel with compressor noise or a real recording; turn-taking tuned for noise |
| Grounded answers | Fault codes answered only from a cited source (manual and page) via **Vertex AI Search** grounding; says so when a code isn't found. The live demo uses sample manual notes until the manual data store is loaded |
| Real backend action | Jobs, van stock, approvals, payments, receipts and action log in a database; rules enforced in Python |
| Visible latency | On every turn, on both screens |
| ROI / unit economics | Supervisor desk computes rupees per closure from actual audio minutes |

## Built on Gemini Enterprise

| Piece | Google Cloud |
|---|---|
| Voice agent | **Gemini Live** on the **Gemini Enterprise Agent Platform** (formerly Vertex AI), in our own project, signed in with Google Cloud credentials (no API key) |
| Agent tools | Gemini function calling: `get_job`, `check_van_stock`, `prepare_closure`, `request_discount_approval`, `close_job`, `undo_last_action`, `lookup_fault_code` |
| Grounding | **Vertex AI Search** data store over service-manual PDFs in **Cloud Storage** |
| Hosting | **Cloud Run**, `asia-south1` (Mumbai), with a service account |

### Agentic design

```mermaid
flowchart LR
  T[Technician phone<br>Telugu / English voice] <-->|WebSocket audio| R[FastAPI relay<br>Cloud Run]
  R <-->|Live API| G[Gemini Live<br>Gemini Enterprise Agent Platform]
  G -->|tool calls| R
  R --> DB[(Jobs · van stock · approvals<br>payments · receipts · action log)]
  R -->|lookup_fault_code| S[Gemini + Vertex AI Search<br>manual PDFs]
  S2[Supervisor desk] -->|approve / reject| R
  R -->|decision spoken back| G
```

Gemini decides **what** to do; plain Python decides **whether it is allowed**:

- no closure without a read-back and a spoken yes (`technician_confirmed`)
- no discount above the limit without an approved request
- no part the van doesn't have, and stock is re-checked at close
- every write is logged and can be undone

## Unit economics (estimates)

- **Cost per closure:** about ₹4–10, from Gemini Live audio prices ($0.005/min in, $0.018/min out, read 26 Nov 2026),
  about 2 minutes per job, 3–5× for context and tool turns. The supervisor desk shows the live figure.
- **Measured in the live demo:** closure time and ₹ per closure are shown on the supervisor desk; exact figures pending, to compare against the ₹4–10 estimate.
- **Payback:** one blocked unapproved ₹300 discount covers roughly 30–75 closures.
- **Pilot metrics:** closure time vs. the typed form, share of jobs closed on site, stock mismatches caught,
  unapproved discounts blocked, task success rate, p50 latency.

## Run it

```bash
cd fieldvoice
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env        # set GOOGLE_CLOUD_PROJECT; full steps in GCP_SETUP.md
gcloud auth application-default login
uvicorn app.main:app --reload
```

Open `http://localhost:8000` (technician) and `http://localhost:8000/supervisor`.
To deploy, run `./setup_gcp.sh YOUR_PROJECT_ID` once in Cloud Shell (APIs and service accounts), then `./deploy.sh`. Tests: `python -m pytest -q` (no cloud needed).

## Demo script (≈ 90 s)

1. Close JOB-1042 by voice in Telugu-English.
2. Interrupt the read-back: *"Kaadu kaadu, discount 300 ivvali."*
3. Approve the discount on the supervisor desk; the agent says so.
4. *"Avunu, close cheyyi"* → stock drops, receipt appears.
5. *"Undo cheyyi"* → job reopens, stock returns.
6. Noise on: ask about LG error CH38 → answer cites the manual page.
7. End on the desk: p50 latency, % under 1 s, barge-ins, ₹ per closure.

## Known limits

- Demo data: one technician (VAN-07), three seeded jobs, SQLite on a single Cloud Run instance.
- Receipt "SMS" is logged, not sent.
- Latency is measured in the browser from the end of speech to the first reply audio, so it includes Gemini's end-of-speech wait and any tool call in that turn.
- **Stack change from the idea deck:** the deck named Spring Boot, React and PostgreSQL. The prototype uses Python FastAPI,
  plain HTML/JS and SQLite so it could ship in a week. The production plan is Spring Boot on Cloud Run with **Cloud SQL
  (PostgreSQL)**; the seven tool calls map one to one, so the Gemini side does not change.
- Fault-code answers in the live demo come from sample manual notes (`fieldvoice/app/data/fault_codes.json`, marked
  "sample"). Vertex AI Search grounding is built and tested; it switches on when `FAULT_CODE_DATASTORE` points at a
  data store of real manual PDFs.

## Repository layout

```
fieldvoice/                 The hackathon prototype (start here)
  app/                      FastAPI relay, Gemini setup, agent tools, prompt
  static/                   Technician phone screen and supervisor desk
  tests/                    Business-rule and relay tests
  GCP_SETUP.md, deploy.sh   Google Cloud setup and Cloud Run deploy
docs/                       FieldVoice architecture and decisions, demo video thumbnail
archive/project-phoenix/    Earlier Spring Boot skeleton and design docs (history)
.github/workflows/          Tests run on every push
```

This repo started as *Project Phoenix*, a learning project on enterprise conversational AI built around Dialogflow CX.
That work is kept in `archive/` for history; FieldVoice replaced it (see [docs/architecture.md](docs/architecture.md)).

## Security

No secrets are stored in the current code. Google Cloud access uses Application Default Credentials locally and a service account
on Cloud Run. `.env` is git-ignored. The archived Spring Boot datasource reads `DB_USERNAME` / `DB_PASSWORD` from the environment.

## Licence

For the hackathon and portfolio use.
