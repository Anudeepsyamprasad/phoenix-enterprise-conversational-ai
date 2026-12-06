"""Checks the WebSocket relay with a fake Gemini session (no API key or network needed)."""
import asyncio
import json
import os
import tempfile

os.environ.setdefault("FIELDVOICE_DB", os.path.join(tempfile.mkdtemp(), "relay.db"))
os.environ["GEMINI_API_KEY"] = "fake"

from fastapi.testclient import TestClient  # noqa: E402
from google.genai import types  # noqa: E402

from app import db, main  # noqa: E402


class FakeSession:
    def __init__(self):
        self.sent_audio, self.tool_responses, self.client_content = 0, [], []
        self.queue = asyncio.Queue()

    async def send_realtime_input(self, audio=None, text=None, audio_stream_end=None):
        if audio:
            self.sent_audio += 1
            if self.sent_audio == 1:  # pretend the technician asked for job 1042 and Gemini calls a tool
                await self.queue.put(types.LiveServerMessage(tool_call=types.LiveServerToolCall(function_calls=[
                    types.FunctionCall(id="1", name="get_job", args={"job_id": "1042"})])))

    async def send_tool_response(self, function_responses):
        self.tool_responses += function_responses
        await self.queue.put(types.LiveServerMessage(server_content=types.LiveServerContent(
            model_turn=types.Content(parts=[types.Part(inline_data=types.Blob(data=b"\x00\x01" * 240, mime_type="audio/pcm"))]),
            output_transcription=types.Transcription(text="JOB-1042 Lakshmi garu"), turn_complete=True)))

    async def send_client_content(self, turns, turn_complete):
        self.client_content.append(turns.parts[0].text)

    async def receive(self):
        yield await self.queue.get()


class FakeConnect:
    def __init__(self, session):
        self.session = session

    async def __aenter__(self):
        return self.session

    async def __aexit__(self, *a):
        return False


def test_relay_runs_tools_and_streams_audio(monkeypatch):
    db.init(reset=True)
    fake = FakeSession()

    class FakeClient:
        class aio:
            class live:
                @staticmethod
                def connect(model, config):
                    return FakeConnect(fake)

    monkeypatch.setattr(main.gemini, "client", lambda: FakeClient)
    with TestClient(main.app) as c, c.websocket_connect("/ws/live") as ws:
        assert json.loads(ws.receive_text())["type"] == "ready"
        ws.send_bytes(b"\x00\x00" * 640)
        events = []
        audio = None
        while audio is None:
            m = ws.receive()
            if m.get("bytes"):
                audio = m["bytes"]
            else:
                events.append(json.loads(m["text"]))
        assert [e["type"] for e in events][:2] == ["tool_call", "tool_result"]
        assert events[1]["result"]["job"]["customer"] == "Lakshmi Prasanna"
        assert fake.tool_responses[0].name == "get_job"
        assert len(audio) == 480
        assert json.loads(ws.receive_text())["type"] == "agent"

        # supervisor decision is pushed to the phone and spoken to the model
        from app import tools
        assert tools.prepare_closure("JOB-1042", "gas", [{"item": "gas", "qty": 1}], 0, 500, "cash")["ok"]
        aid = tools.request_discount_approval("JOB-1042", "old customer")["approval_id"]
        r = c.post(f"/api/approvals/{aid}", json={"approve": True})
        assert r.status_code == 200
        assert fake.client_content and fake.client_content[0].startswith("[SUPERVISOR]")
        state = c.get("/api/state").json()
        assert state["approvals"][0]["status"] == "approved"


def test_falls_back_to_next_live_model(monkeypatch):
    db.init(reset=True)
    fake = FakeSession()
    tried = []

    class Missing:
        async def __aenter__(self):
            raise Exception("1008 None. models/gemini-3.8-live is not found for API version v1")

        async def __aexit__(self, *a):
            return False

    class FakeClient:
        class aio:
            class live:
                @staticmethod
                def connect(model, config):
                    tried.append(model)
                    return Missing() if model == "gemini-3.8-live" else FakeConnect(fake)

    monkeypatch.setattr(main, "MODELS", ["gemini-3.8-live", "gemini-live-2.5-flash-native-audio"])
    monkeypatch.setattr(main, "MODEL", "gemini-3.8-live")
    monkeypatch.setattr(main.gemini, "client", lambda: FakeClient)
    with TestClient(main.app) as c, c.websocket_connect("/ws/live") as ws:
        ready = json.loads(ws.receive_text())
        assert ready["type"] == "ready" and ready["model"] == "gemini-live-2.5-flash-native-audio"
    assert tried == ["gemini-3.8-live", "gemini-live-2.5-flash-native-audio"]
