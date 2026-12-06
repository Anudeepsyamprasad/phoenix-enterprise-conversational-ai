"""Tests for the backend rules. Run from fieldvoice/:  python -m pytest -q"""
import os
import tempfile

os.environ["FIELDVOICE_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")

import pytest  # noqa: E402

from app import db, tools  # noqa: E402


@pytest.fixture(autouse=True)
def fresh():
    db.init(reset=True)


def stock(sku):
    return db.one("SELECT qty FROM van_stock WHERE sku = ?", (sku,))["qty"]


def test_spoken_names_match_stock():
    assert tools.find_stock("VAN-07", "35 capacitor")[0]["sku"] == "CAP-35"
    assert tools.find_stock("VAN-07", "గ్యాస్")[0]["sku"] == "GAS-R32"


def test_job_id_forms():
    assert tools.get_job("1042")["job"]["id"] == "JOB-1042"
    assert tools.get_job("job 1042")["job"]["id"] == "JOB-1042"
    assert "error" in tools.get_job("9999")


def test_close_flow_deducts_stock_and_undo_restores():
    d = tools.prepare_closure("JOB-1042", "Gas refill and capacitor", [{"item": "R32 gas", "qty": 1.5},
                              {"item": "35 capacitor", "qty": 1}], 0, 100, "upi")
    assert d["ok"] and not d["needs_supervisor_approval"]
    assert d["draft"]["total"] == 399 + 1350 + 350 - 100
    assert "error" in tools.close_job("JOB-1042", False)  # no yes, no close
    r = tools.close_job("JOB-1042", True)
    assert r["ok"] and r["receipt_url"].endswith(f"/receipt/{r['closure_id']}")
    assert stock("GAS-R32") == 1.5 and stock("CAP-35") == 3
    assert db.one("SELECT status FROM jobs WHERE id='JOB-1042'")["status"] == "closed"
    u = tools.undo_last_action()
    assert u["ok"]
    assert stock("GAS-R32") == 3.0 and stock("CAP-35") == 4
    assert db.one("SELECT status FROM jobs WHERE id='JOB-1042'")["status"] == "open"
    assert db.one("SELECT voided FROM closures")["voided"] == 1


def test_big_discount_needs_supervisor():
    d = tools.prepare_closure("JOB-1043", "Leak fix", [{"item": "gas", "qty": 1}], 200, 500, "cash")
    assert d["needs_supervisor_approval"]
    assert "error" in tools.close_job("JOB-1043", True)
    a = tools.request_discount_approval("JOB-1043", "Repeat customer")
    assert a["status"] == "pending"
    assert "error" in tools.close_job("JOB-1043", True)
    tools.decide_approval(a["approval_id"], approve=True)
    assert tools.close_job("JOB-1043", True)["ok"]


def test_rejected_discount_blocks_close():
    tools.prepare_closure("JOB-1043", "Leak fix", [], 0, 350, "cash")
    a = tools.request_discount_approval("JOB-1043", "Customer asked")
    tools.decide_approval(a["approval_id"], approve=False, note="Max 200")
    assert "rejected" in tools.close_job("JOB-1043", True)["error"]
    # technician lowers the discount to the limit: no approval needed
    assert not tools.prepare_closure("JOB-1043", "Leak fix", [], 0, 200, "cash")["needs_supervisor_approval"]
    assert tools.close_job("JOB-1043", True)["ok"]


def test_not_enough_stock_and_bad_payment():
    r = tools.prepare_closure("JOB-1042", "x", [{"item": "R32 gas", "qty": 10}], 0, 0, "cash")
    assert r["ok"] is False and "Only 3.0" in r["problems"][0]
    assert "error" in tools.prepare_closure("JOB-1042", "x", [], 0, 0, "cheque")


def test_fault_code_is_cited_and_unknown_is_not_guessed():
    r = tools.lookup_fault_code("ch 38", "LG")
    assert r["found"] and "page" in r["results"][0]["source"]
    assert tools.lookup_fault_code("ZZ9")["found"] is False


def test_declarations_are_valid_for_gemini():
    from google.genai import types
    for d in tools.FUNCTION_DECLARATIONS:
        types.FunctionDeclaration(**d)
        assert d["name"] in tools.TOOLS


def test_fault_code_uses_vertex_ai_search_when_configured(monkeypatch):
    from types import SimpleNamespace as NS

    from app import gemini
    calls = {}

    class Models:
        def generate_content(self, model, contents, config):
            calls["tool"] = config.tools[0].retrieval.vertex_ai_search.datastore
            ctx = NS(title="LG Inverter AC Service Manual.pdf", document_name=None, uri=None, page_number=42)
            return NS(text="CH38 means low gas. Check flare joints for leaks.",
                      candidates=[NS(grounding_metadata=NS(grounding_chunks=[NS(retrieved_context=ctx)]))])

    monkeypatch.setenv("FAULT_CODE_DATASTORE", "projects/p/locations/global/collections/default_collection/dataStores/manuals")
    monkeypatch.setattr(gemini, "client", lambda: NS(models=Models()))
    r = tools.lookup_fault_code("CH38", "LG")
    assert r["found"] and r["grounding"] == "Vertex AI Search"
    assert r["sources"] == [{"manual": "LG Inverter AC Service Manual.pdf", "page": 42}]
    assert calls["tool"].endswith("dataStores/manuals")


def test_fault_code_falls_back_to_local_notes_if_search_fails(monkeypatch):
    from app import gemini

    def boom():
        raise RuntimeError("no credentials")
    monkeypatch.setenv("FAULT_CODE_DATASTORE", "x")
    monkeypatch.setattr(gemini, "client", boom)
    r = tools.lookup_fault_code("CH38", "LG")
    assert r["found"] and r["grounding"] == "local notes" and "unavailable" in r["note"]


def test_plain_gas_means_r32_not_r410a():
    # found in the first live demo: "gas" matched "R410A refrigerant gas" because the longer name won
    assert [r["sku"] for r in tools.find_stock("VAN-07", "gas")] == ["GAS-R32"]
    assert [r["sku"] for r in tools.find_stock("VAN-07", "R410 gas")] == ["GAS-R410"]
    assert [r["sku"] for r in tools.find_stock("VAN-07", "35 capacitor")] == ["CAP-35"]
