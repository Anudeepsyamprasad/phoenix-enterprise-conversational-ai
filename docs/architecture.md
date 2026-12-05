# FieldVoice architecture

One page on how FieldVoice works and why it is built this way. For setup, see
[`fieldvoice/GCP_SETUP.md`](../fieldvoice/GCP_SETUP.md).

## How a turn flows

```mermaid
sequenceDiagram
  participant T as Technician phone
  participant R as FastAPI relay (Cloud Run)
  participant G as Gemini Live (Agent Platform)
  participant D as Database
  participant S as Supervisor desk
  T->>R: mic audio, 16 kHz PCM, every 40 ms
  R->>G: send_realtime_input(audio)
  G-->>R: tool_call prepare_closure(...)
  R->>D: check job, van stock, discount limit
  R-->>G: draft + needs_supervisor_approval
  G-->>R: spoken read-back, 24 kHz PCM
  R-->>T: audio + captions
  Note over T,G: technician talks over it → interrupted → phone clears audio
  G-->>R: tool_call request_discount_approval
  R->>S: pending approval
  S->>R: Approve
  R->>G: "[SUPERVISOR] approved" (send_client_content)
  G-->>T: "Supervisor approve chesaru, close cheyyamantara?"
  T->>G: "Avunu"
  G-->>R: tool_call close_job(technician_confirmed=true)
  R->>D: deduct stock, record payment, receipt, log
```

## Components

| Part | File | Job |
|---|---|---|
| Relay | `fieldvoice/app/main.py` | One Gemini Live session per phone; streams audio both ways; runs tool calls; pushes supervisor decisions into the session |
| Gemini setup | `fieldvoice/app/gemini.py` | Gemini Enterprise Agent Platform with Google Cloud credentials; API key only for local tests |
| Agent tools and rules | `fieldvoice/app/tools.py` | 7 tools; every business rule checked here, not in the prompt |
| Prompt | `fieldvoice/app/prompts.py` | Telugu-first, short turns, ignore background noise, closing procedure |
| Data | `fieldvoice/app/db.py` | SQLite: jobs, van stock, drafts, approvals, closures, action log, metrics |
| Phone screen | `fieldvoice/static/technician.*` | Mic capture and playback worklets, barge-in, latency meter, noise test |
| Supervisor desk | `fieldvoice/static/supervisor.*` | Approvals, jobs, stock, action log, latency, cost per closure |

## Guardrails (in code)

- `close_job` refuses without `technician_confirmed=true` and a current draft.
- A discount above `TECH_DISCOUNT_LIMIT` needs an **approved** request for that amount.
- Parts must exist in the van in that quantity; stock is re-checked at close, all writes in one transaction.
- `undo_last_action` reverses the last closure (stock back, job reopened, receipt voided) or cancels a pending request.
- Fault-code answers come only from the manuals; "not found" is returned instead of a guess.

## Decisions

These continue the numbering of the earlier Project Phoenix records in
[`archive/project-phoenix/docs/adr`](../archive/project-phoenix/docs/adr).

### ADR-006 Gemini Live instead of Dialogflow CX (supersedes ADR-004)
Technicians speak Telugu-English on noisy sites and correct themselves mid-sentence. Intent-and-page flows can't
handle free code-switched speech or barge-in well, and the hackathon requires real-time voice-to-voice on Gemini Live.
Gemini Live native audio does speech, understanding and speech back in one stream, and calls our tools.
**Trade-off:** less deterministic than flows, so every rule lives in code (see Guardrails).

### ADR-007 Python relay instead of Spring Boot for the prototype (supersedes ADR-002 for FieldVoice)
The Google Gen AI SDK's Live API is most mature in Python, the team is learning Python, and the deadline is 6 Dec.
FastAPI gives WebSockets and a REST API in one small file. **Trade-off:** the idea deck described Spring Boot; the
tool API maps one to one and can move to Java later.

### ADR-008 Gemini Enterprise Agent Platform with Google Cloud credentials
The challenge asks for prototypes built on Gemini Enterprise. Calls go through the Agent Platform (formerly Vertex AI)
in our own project, billed to our credits, signed in with Application Default Credentials locally and a service
account on Cloud Run. **Trade-off:** more setup than an API key, documented in `GCP_SETUP.md`.

### ADR-009 Vertex AI Search for fault-code grounding
Answers must come from real service manuals and cite the page. A Vertex AI Search data store over the manual PDFs,
used as grounding for a Gemini call inside `lookup_fault_code`, returns the answer with document and page.
**Trade-off:** adds about a second on fault-code turns only; falls back to local notes if unavailable.

### ADR-010 SQLite on one Cloud Run instance for the demo (supersedes ADR-003 for now)
The demo needs one technician, a few jobs and a live supervisor desk. SQLite keeps setup to zero; `--max-instances 1`
keeps all phones and the desk on the same data. **Trade-off:** data resets when the container restarts. Cloud SQL
(PostgreSQL) is the path for a pilot.

## Next after the hackathon

- Cloud SQL, multiple technicians and vans, real SMS / WhatsApp receipts.
- Custom transcription vocabulary for parts and brands; session resumption for dropped rooftop connections.
- A scripted accuracy test of Telugu-English closures to track task success rate.
