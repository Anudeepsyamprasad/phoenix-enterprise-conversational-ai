"""FieldVoice server.

Browser mic --(16 kHz PCM over WebSocket)--> this server --(Gemini Live API)--> Gemini
Gemini voice  <--(24 kHz PCM over WebSocket)-- this server <-- Gemini
When Gemini asks for a tool, this server runs it against the database and sends the result back.

Run:  uvicorn app.main:app --reload   (from the fieldvoice/ folder)
"""

import asyncio
import html
import json
import os
import statistics
import time

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

from google.genai import types  # noqa: E402

from . import db, gemini, tools  # noqa: E402
from .prompts import SYSTEM_INSTRUCTION  # noqa: E402

# One or more Live model ids, comma separated; the first one that connects is used and remembered.
MODELS = [m.strip() for m in os.environ.get(
    "GEMINI_MODEL", "gemini-3.8-live,gemini-live-2.5-flash-native-audio").split(",") if m.strip()]
MODEL = MODELS[0]


def _model_missing(e: Exception) -> bool:
    t = str(e).lower()
    return any(k in t for k in ("not found", "404", "not supported", "unsupported", "invalid model", "1008"))


async def open_live_session():
    """Connect to the first Live model that exists in this project/region."""
    global MODEL
    last = None
    for m in [MODEL] + [x for x in MODELS if x != MODEL]:
        cm = gemini.client().aio.live.connect(model=m, config=live_config())
        try:
            session = await cm.__aenter__()
        except Exception as e:
            if _model_missing(e):
                last = e
                continue
            raise
        MODEL = m
        return cm, session
    raise RuntimeError(f"None of the Live models {MODELS} are available here. Last error: {last}")
VOICE = os.environ.get("GEMINI_VOICE", "")
# Prices per minute of audio, in USD. Check https://ai.google.dev/pricing for your model and update .env.
PRICE_IN = float(os.environ.get("PRICE_AUDIO_IN_PER_MIN", "0.005"))
PRICE_OUT = float(os.environ.get("PRICE_AUDIO_OUT_PER_MIN", "0.018"))
USD_INR = float(os.environ.get("USD_INR", "88"))
START_SENS = os.environ.get("START_SENSITIVITY", "low").lower()
END_SENS = os.environ.get("END_SENSITIVITY", "high").lower()
SILENCE_MS = int(os.environ.get("SILENCE_DURATION_MS", "400"))

STATIC = os.path.join(os.path.dirname(__file__), "..", "static")
app = FastAPI(title="FieldVoice")
app.mount("/static", StaticFiles(directory=STATIC), name="static")

db.init()

# Audio counters for the unit-economics panel (seconds of audio).
STATS = {"audio_in_s": 0.0, "audio_out_s": 0.0, "sessions": 0}
# Open technician connections, so a supervisor decision can be spoken to them.
LIVE: set["LiveLink"] = set()


def live_config() -> types.LiveConnectConfig:
    aad = types.AutomaticActivityDetection(
        start_of_speech_sensitivity=(types.StartSensitivity.START_SENSITIVITY_LOW if START_SENS == "low"
                                     else types.StartSensitivity.START_SENSITIVITY_HIGH),
        end_of_speech_sensitivity=(types.EndSensitivity.END_SENSITIVITY_HIGH if END_SENS == "high"
                                   else types.EndSensitivity.END_SENSITIVITY_LOW),
        silence_duration_ms=SILENCE_MS,
        prefix_padding_ms=200,
    )
    cfg = dict(
        response_modalities=["AUDIO"],
        system_instruction=SYSTEM_INSTRUCTION,
        tools=[types.Tool(function_declarations=[types.FunctionDeclaration(**d) for d in tools.FUNCTION_DECLARATIONS])],
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        realtime_input_config=types.RealtimeInputConfig(automatic_activity_detection=aad),
        context_window_compression=types.ContextWindowCompressionConfig(sliding_window=types.SlidingWindow()),
    )
    if VOICE:
        cfg["speech_config"] = types.SpeechConfig(
            voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=VOICE)))
    return types.LiveConnectConfig(**cfg)


class LiveLink:
    def __init__(self, ws: WebSocket, session):
        self.ws, self.session = ws, session

    async def event(self, kind: str, **data):
        try:
            await self.ws.send_text(json.dumps({"type": kind, **data}, ensure_ascii=False))
        except Exception:
            pass

    async def tell_model(self, text: str):
        await self.session.send_client_content(
            turns=types.Content(role="user", parts=[types.Part(text=text)]), turn_complete=True)


@app.websocket("/ws/live")
async def live(ws: WebSocket):
    await ws.accept()
    problem = gemini.configured()
    if problem:
        await ws.send_text(json.dumps({"type": "error", "message": problem}))
        await ws.close()
        return
    try:
        cm, session = await open_live_session()
        try:
            link = LiveLink(ws, session)
            LIVE.add(link)
            STATS["sessions"] += 1
            await link.event("ready", model=MODEL, platform=gemini.describe())
            try:
                await asyncio.gather(browser_to_gemini(ws, session, link), gemini_to_browser(ws, session, link))
            finally:
                LIVE.discard(link)
        finally:
            await cm.__aexit__(None, None, None)
    except WebSocketDisconnect:
        pass
    except Exception as e:  # show the real error on the phone screen; it saves a lot of guessing
        try:
            msg = f"{type(e).__name__}: {e}"
            if "DefaultCredentials" in msg:
                msg = "Not signed in to Google Cloud. Run: gcloud auth application-default login (GCP_SETUP.md step 2)"
            await ws.send_text(json.dumps({"type": "error", "message": msg}))
            await ws.close()
        except Exception:
            pass


async def browser_to_gemini(ws: WebSocket, session, link: LiveLink):
    while True:
        msg = await ws.receive()
        if msg["type"] == "websocket.disconnect":
            raise WebSocketDisconnect()
        if msg.get("bytes"):
            pcm = msg["bytes"]
            STATS["audio_in_s"] += len(pcm) / 2 / 16000
            await session.send_realtime_input(audio=types.Blob(data=pcm, mime_type="audio/pcm;rate=16000"))
        elif msg.get("text"):
            data = json.loads(msg["text"])
            if data.get("type") == "latency":
                db.record_metric("latency_ms", float(data["ms"]), data.get("note", ""))
            elif data.get("type") == "text":  # typed fallback, handy for testing without a mic
                await session.send_realtime_input(text=data["text"])
            elif data.get("type") == "mic_off":
                await session.send_realtime_input(audio_stream_end=True)


async def gemini_to_browser(ws: WebSocket, session, link: LiveLink):
    while True:
        async for msg in session.receive():
            sc = msg.server_content
            if sc:
                if sc.interrupted:
                    db.record_metric("barge_in", 1)
                    await link.event("interrupted")
                if sc.model_turn:
                    for part in sc.model_turn.parts or []:
                        if part.inline_data and part.inline_data.data:
                            STATS["audio_out_s"] += len(part.inline_data.data) / 2 / 24000
                            await ws.send_bytes(part.inline_data.data)
                if sc.input_transcription and sc.input_transcription.text:
                    await link.event("you", text=sc.input_transcription.text)
                if sc.output_transcription and sc.output_transcription.text:
                    await link.event("agent", text=sc.output_transcription.text)
                if sc.turn_complete:
                    await link.event("turn_complete")
            if msg.tool_call:
                responses = []
                for fc in msg.tool_call.function_calls:
                    t0 = time.perf_counter()
                    args = dict(fc.args or {})
                    await link.event("tool_call", name=fc.name, args=args)
                    result = await asyncio.to_thread(tools.run_tool, fc.name, args)
                    ms = (time.perf_counter() - t0) * 1000
                    db.record_metric("tool_ms", ms, fc.name)
                    await link.event("tool_result", name=fc.name, result=result, ms=round(ms, 1))
                    responses.append(types.FunctionResponse(id=fc.id, name=fc.name, response=result))
                await session.send_tool_response(function_responses=responses)
            if msg.go_away:
                await link.event("error", message="Gemini will end this session soon (time limit). Tap the mic to reconnect.")


# ------------------------------------------------------------------ supervisor API

class Decision(BaseModel):
    approve: bool
    note: str = ""


@app.post("/api/approvals/{approval_id}")
async def decide(approval_id: int, d: Decision):
    result = tools.decide_approval(approval_id, d.approve, d.note)
    if "error" in result:
        raise HTTPException(400, result["error"])
    words = "APPROVED" if d.approve else "REJECTED"
    text = (f"[SUPERVISOR] The discount of Rs {result['discount']} on {result['job_id']} was {words}"
            + (f" with note: {d.note}" if d.note else "") + ". Tell the technician now"
            + (" and ask them to confirm closing." if d.approve else " and ask for a discount within the limit."))
    for link in list(LIVE):
        await link.event("approval", **result)
        try:
            await link.tell_model(text)
        except Exception:
            pass
    return result


def pct(values, p):
    if not values:
        return None
    v = sorted(values)
    return round(v[min(len(v) - 1, int(round(p / 100 * (len(v) - 1))))])


@app.get("/api/state")
def state():
    lat = [m["value"] for m in db.query("SELECT value FROM metrics WHERE kind = 'latency_ms' ORDER BY id")]
    tool_ms = [m["value"] for m in db.query("SELECT value FROM metrics WHERE kind = 'tool_ms'")]
    closures = db.one("SELECT COUNT(*) AS n FROM closures WHERE voided = 0")["n"]
    cost_usd = STATS["audio_in_s"] / 60 * PRICE_IN + STATS["audio_out_s"] / 60 * PRICE_OUT
    return {
        "jobs": db.query("SELECT * FROM jobs ORDER BY id"),
        "stock": db.query("SELECT sku, name, qty, unit FROM van_stock WHERE van_id = 'VAN-07' ORDER BY sku"),
        "approvals": db.query("SELECT * FROM approvals ORDER BY id DESC LIMIT 20"),
        "actions": db.query("SELECT id, ts, kind, job_id, summary, undone FROM actions ORDER BY id DESC LIMIT 40"),
        "closures": db.query("SELECT id, job_id, total, payment_mode, created_at, voided FROM closures ORDER BY id DESC"),
        "latency": {"last": round(lat[-1]) if lat else None, "p50": pct(lat, 50), "p90": pct(lat, 90),
                    "count": len(lat), "under_1s": sum(1 for x in lat if x < 1000), "recent": [round(x) for x in lat[-30:]]},
        "tool_ms_p50": pct(tool_ms, 50),
        "barge_ins": db.one("SELECT COUNT(*) AS n FROM metrics WHERE kind = 'barge_in'")["n"],
        "economics": {"audio_in_min": round(STATS["audio_in_s"] / 60, 2), "audio_out_min": round(STATS["audio_out_s"] / 60, 2),
                      "cost_inr": round(cost_usd * USD_INR, 2), "closures": closures,
                      "cost_per_closure_inr": round(cost_usd * USD_INR / closures, 2) if closures else None,
                      "price_note": f"${PRICE_IN}/min in, ${PRICE_OUT}/min out, Rs {USD_INR}/USD"},
        "live_sessions": len(LIVE),
        "model": MODEL,
        "platform": gemini.describe(),
        "manual_grounding": "Vertex AI Search" if os.environ.get("FAULT_CODE_DATASTORE") else "local notes",
    }


@app.post("/api/reset")
def reset():
    db.init(reset=True)
    STATS.update({"audio_in_s": 0.0, "audio_out_s": 0.0})
    return {"ok": True}


# ------------------------------------------------------------------ pages

@app.get("/")
def technician_page():
    return FileResponse(os.path.join(STATIC, "technician.html"))


@app.get("/supervisor")
def supervisor_page():
    return FileResponse(os.path.join(STATIC, "supervisor.html"))


@app.get("/receipt/{closure_id}", response_class=HTMLResponse)
def receipt(closure_id: int):
    c = db.one("SELECT * FROM closures WHERE id = ?", (closure_id,))
    if not c:
        raise HTTPException(404, "No such receipt")
    d = json.loads(c["data"])
    e = html.escape
    rows = "".join(f"<tr><td>{e(p['name'])} × {p['qty']:g} {e(p['unit'])}</td><td>₹{p['amount']}</td></tr>" for p in d["parts"])
    void = '<p class="void">VOIDED / రద్దు చేయబడింది</p>' if c["voided"] else ""
    return f"""<!doctype html><html lang="te"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Receipt {e(d['job_id'])}</title>
<link rel="stylesheet" href="/static/style.css"></head><body class="receipt-page"><main class="receipt">
<h1>FieldVoice రసీదు / Receipt</h1>{void}
<p><b>{e(d['job_id'])}</b> · {e(c['created_at'][:16].replace('T', ' '))} UTC</p>
<p>{e(d['customer'])} · {e(d['phone'])}<br>{e(d['appliance'])}</p>
<p>పని / Work: {e(d['work_done'])}</p>
<table><tr><td>Visit charge</td><td>₹{d['visit_charge']}</td></tr>{rows}
<tr><td>Labour</td><td>₹{d['labour_charge']}</td></tr>
<tr><td>Discount / తగ్గింపు</td><td>−₹{d['discount']}</td></tr>
<tr class="total"><td>మొత్తం / Total ({e(d['payment_mode'].upper())})</td><td>₹{d['total']}</td></tr></table>
<p class="muted">Demo receipt generated by voice. Technician: Ravi Kumar, VAN-07.</p></main></body></html>"""
