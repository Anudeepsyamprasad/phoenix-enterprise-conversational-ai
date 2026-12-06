"""The agent's tools: what Gemini can ask the backend to do.

Gemini decides *when* to call a tool. The rules (stock must exist,
discount limits, a spoken "yes" before closing) are enforced here in
plain Python, so the model cannot skip them.
"""

import json
import os
import re

from . import db

FAULT_CODES = json.load(open(os.path.join(os.path.dirname(__file__), "data", "fault_codes.json"), encoding="utf-8"))
PAYMENT_MODES = {"cash", "upi", "card"}


# ---------------------------------------------------------------- helpers

def _norm(text: str) -> str:
    return re.sub(r"[^\w\s.+]", " ", (text or "").lower()).strip()


def find_stock(van_id: str, item: str) -> list[dict]:
    """Match a spoken item name ('35 capacitor', 'గ్యాస్', 'R32') to van stock rows."""
    q = _norm(item)
    rows = db.query("SELECT * FROM van_stock WHERE van_id = ?", (van_id,))
    exact = [r for r in rows if r["sku"].lower() == q]
    if exact:
        return exact
    scored = []
    for r in rows:
        words = [_norm(r["name"])] + [_norm(a) for a in r["aliases"].split(",")]
        score = 0
        for w in words:
            if not w:
                continue
            if w == q:                      # said exactly an alias: "gas", "capacitor"
                score = max(score, 1000)
            elif w in q:                    # alias inside what was said: "r32 gas 1.5"
                score = max(score, 100 + len(w))
            elif q in w:                    # what was said is part of a longer name (weakest)
                score = max(score, len(q))
        if score:
            scored.append((score, r))
    scored.sort(key=lambda s: -s[0])
    if not scored:
        return []
    best = scored[0][0]
    return [r for s, r in scored if s == best]


def _job(job_id: str) -> dict | None:
    job_id = (job_id or "").upper().replace(" ", "")
    if job_id.isdigit():
        job_id = f"JOB-{job_id}"
    if job_id.startswith("JOB") and "-" not in job_id:
        job_id = "JOB-" + job_id[3:]
    return db.one("SELECT * FROM jobs WHERE id = ?", (job_id,))


def receipt_url(closure_id: int) -> str:
    base = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
    return f"{base}/receipt/{closure_id}"


# ---------------------------------------------------------------- tools

def get_job(job_id: str) -> dict:
    job = _job(job_id)
    if not job:
        open_jobs = db.query("SELECT id, customer, appliance FROM jobs WHERE status = 'open'")
        return {"error": f"No job {job_id}.", "open_jobs": open_jobs}
    return {"job": job, "technician_discount_limit_rupees": db.TECH_DISCOUNT_LIMIT}


def check_van_stock(item: str, van_id: str = "VAN-07") -> dict:
    matches = find_stock(van_id, item)
    if not matches:
        return {"found": False, "item": item, "message": "Not in this van."}
    return {"found": True, "matches": [
        {"sku": m["sku"], "name": m["name"], "qty_in_van": m["qty"], "unit": m["unit"], "unit_price_rupees": m["unit_price"]}
        for m in matches]}


def lookup_fault_code(code: str, brand: str = "") -> dict:
    """Grounded answer from the real service manuals.

    If FAULT_CODE_DATASTORE is set, ask Gemini with Vertex AI Search grounding over the manual PDFs you
    uploaded, and return the answer with the manual name and page it came from. Otherwise (or if that
    fails) use the small local file app/data/fault_codes.json.
    """
    if os.environ.get("FAULT_CODE_DATASTORE"):
        try:
            return _grounded_fault_code(code, brand)
        except Exception as e:  # keep the voice flow alive; say which source was used
            local = _local_fault_code(code, brand)
            local["note"] = f"Manual search unavailable ({type(e).__name__}); used local notes."
            return local
    return _local_fault_code(code, brand)


def _local_fault_code(code: str, brand: str = "") -> dict:
    c = _norm(code).replace(" ", "").upper()
    b = _norm(brand)
    hits = [e for e in FAULT_CODES["entries"]
            if e["code"].upper() == c and (not b or e["brand"].lower() in b or b in e["brand"].lower())]
    if not hits:
        return {"found": False, "message": "This code is not in the loaded manuals. Do not guess; tell the technician."}
    return {"found": True, "grounding": "local notes", "results": hits,
            "instruction": "Answer only from these steps and say the source manual and page."}


GROUNDED_MODEL = os.environ.get("GROUNDED_MODEL", "gemini-3.8-flash")


def _grounded_fault_code(code: str, brand: str = "") -> dict:
    from google.genai import types

    from .gemini import client

    question = (f"{brand} appliance error code {code}: what does it mean and what are the repair steps? "
                "Answer only from the provided service manuals, in at most 4 short steps. "
                "If the manuals do not cover this code, say exactly NOT_FOUND.")
    resp = client().models.generate_content(
        model=GROUNDED_MODEL,
        contents=question,
        config=types.GenerateContentConfig(
            temperature=0.1,
            tools=[types.Tool(retrieval=types.Retrieval(
                vertex_ai_search=types.VertexAISearch(datastore=os.environ["FAULT_CODE_DATASTORE"])))]),
    )
    answer = (resp.text or "").strip()
    sources = []
    gm = resp.candidates[0].grounding_metadata if resp.candidates else None
    for ch in (gm.grounding_chunks or []) if gm else []:
        rc = ch.retrieved_context
        if rc:
            src = {"manual": rc.title or rc.document_name or rc.uri, "page": rc.page_number}
            if src not in sources:
                sources.append(src)
    if not answer or "NOT_FOUND" in answer or not sources:
        return {"found": False, "grounding": "Vertex AI Search",
                "message": "Not found in the uploaded manuals. Do not guess; tell the technician."}
    return {"found": True, "grounding": "Vertex AI Search", "answer": answer, "sources": sources[:3],
            "instruction": "Say these steps briefly in the technician's language and name the manual and page."}


def prepare_closure(job_id: str, work_done: str, parts: list | None = None, labour_charge: int = 0,
                    discount: int = 0, payment_mode: str = "cash") -> dict:
    job = _job(job_id)
    if not job:
        return {"error": f"No job {job_id}."}
    if job["status"] != "open":
        return {"error": f"{job['id']} is already {job['status']}."}
    payment_mode = (payment_mode or "").lower().strip()
    if payment_mode not in PAYMENT_MODES:
        return {"error": f"Payment mode must be one of {sorted(PAYMENT_MODES)}. Ask the technician."}
    lines, problems = [], []
    for p in parts or []:
        name, qty = str(p.get("item", "")), float(p.get("qty", 1) or 1)
        matches = find_stock(job["van_id"], name)
        if not matches:
            problems.append(f"'{name}' is not in {job['van_id']}.")
            continue
        if len(matches) > 1:
            problems.append(f"'{name}' is ambiguous: " + ", ".join(m["name"] for m in matches) + ". Ask which one.")
            continue
        m = matches[0]
        if m["qty"] < qty:
            problems.append(f"Only {m['qty']} {m['unit']} of {m['name']} in the van, but {qty} was said.")
            continue
        lines.append({"sku": m["sku"], "name": m["name"], "qty": qty, "unit": m["unit"],
                      "unit_price": m["unit_price"], "amount": round(m["unit_price"] * qty)})
    if problems:
        return {"ok": False, "problems": problems, "instruction": "Tell the technician the problem and ask again."}
    labour_charge, discount = int(labour_charge or 0), int(discount or 0)
    subtotal = job["visit_charge"] + labour_charge + sum(l["amount"] for l in lines)
    if discount < 0 or discount > subtotal:
        return {"error": "Discount must be between 0 and the bill amount."}
    needs_approval = discount > db.TECH_DISCOUNT_LIMIT
    draft = {"job_id": job["id"], "customer": job["customer"], "phone": job["phone"], "appliance": job["appliance"],
             "work_done": work_done, "parts": lines, "visit_charge": job["visit_charge"],
             "labour_charge": labour_charge, "discount": discount, "subtotal": subtotal,
             "total": subtotal - discount, "payment_mode": payment_mode}
    db.execute("INSERT OR REPLACE INTO drafts (job_id, data, needs_approval, created_at) VALUES (?,?,?,?)",
               (job["id"], json.dumps(draft, ensure_ascii=False), int(needs_approval), db.now_iso()))
    db.log_action("draft", job["id"], f"Draft for {job['id']}: Rs {draft['total']} by {payment_mode}"
                  + (f", discount Rs {discount}" if discount else ""), draft)
    return {"ok": True, "draft": draft, "needs_supervisor_approval": needs_approval,
            "instruction": ("Read this back briefly in the technician's language. "
                            + ("The discount is above the limit: call request_discount_approval first. "
                               if needs_approval else "")
                            + "Close only after the technician clearly says yes.")}


def request_discount_approval(job_id: str, reason: str) -> dict:
    job = _job(job_id)
    if not job:
        return {"error": f"No job {job_id}."}
    draft_row = db.one("SELECT * FROM drafts WHERE job_id = ?", (job["id"],))
    if not draft_row:
        return {"error": "Prepare the closure first."}
    draft = json.loads(draft_row["data"])
    pending = db.one("SELECT * FROM approvals WHERE job_id = ? AND status = 'pending'", (job["id"],))
    if pending:
        return {"status": "pending", "approval_id": pending["id"], "message": "Already waiting for the supervisor."}
    aid = db.execute("INSERT INTO approvals (job_id, discount, reason, created_at) VALUES (?,?,?,?)",
                     (job["id"], draft["discount"], reason, db.now_iso()))
    db.log_action("approval_request", job["id"], f"Asked supervisor: Rs {draft['discount']} off on {job['id']} ({reason})",
                  {"approval_id": aid})
    return {"status": "pending", "approval_id": aid,
            "instruction": "Tell the technician it went to the supervisor and you will tell them as soon as they decide."}


def decide_approval(approval_id: int, approve: bool, note: str = "") -> dict:
    """Called by the supervisor dashboard, not by Gemini."""
    a = db.one("SELECT * FROM approvals WHERE id = ?", (approval_id,))
    if not a or a["status"] != "pending":
        return {"error": "Not pending."}
    status = "approved" if approve else "rejected"
    db.execute("UPDATE approvals SET status = ?, decided_at = ?, note = ? WHERE id = ?",
               (status, db.now_iso(), note, approval_id))
    db.log_action("approval_" + status, a["job_id"], f"Supervisor {status} Rs {a['discount']} off on {a['job_id']}"
                  + (f": {note}" if note else ""), {"approval_id": approval_id})
    return {"approval_id": approval_id, "job_id": a["job_id"], "status": status, "discount": a["discount"], "note": note}


def close_job(job_id: str, technician_confirmed: bool) -> dict:
    job = _job(job_id)
    if not job:
        return {"error": f"No job {job_id}."}
    if not technician_confirmed:
        return {"error": "Read the closure back and get a clear yes first."}
    draft_row = db.one("SELECT * FROM drafts WHERE job_id = ?", (job["id"],))
    if not draft_row:
        return {"error": "Prepare the closure first."}
    draft = json.loads(draft_row["data"])
    if draft_row["needs_approval"]:
        a = db.one("SELECT * FROM approvals WHERE job_id = ? AND discount = ? ORDER BY id DESC LIMIT 1",
                   (job["id"], draft["discount"]))
        if not a:
            return {"error": "Discount needs supervisor approval. Call request_discount_approval."}
        if a["status"] != "approved":
            return {"error": f"Supervisor approval is {a['status']}. Cannot close with this discount.",
                    "instruction": "If rejected, ask the technician for a discount within the limit."}
    for line in draft["parts"]:
        row = db.one("SELECT qty FROM van_stock WHERE van_id = ? AND sku = ?", (job["van_id"], line["sku"]))
        if row["qty"] < line["qty"]:
            return {"error": f"Stock changed: only {row['qty']} {line['unit']} of {line['name']} left."}
    stmts = [("UPDATE van_stock SET qty = qty - ? WHERE van_id = ? AND sku = ?", (l["qty"], job["van_id"], l["sku"]))
             for l in draft["parts"]]
    stmts += [("UPDATE jobs SET status = 'closed' WHERE id = ?", (job["id"],)),
              ("DELETE FROM drafts WHERE job_id = ?", (job["id"],)),
              ("INSERT INTO closures (job_id, data, total, payment_mode, created_at) VALUES (?,?,?,?,?)",
               (job["id"], json.dumps(draft, ensure_ascii=False), draft["total"], draft["payment_mode"], db.now_iso()))]
    db.transaction(stmts)
    closure = db.one("SELECT id FROM closures WHERE job_id = ? ORDER BY id DESC LIMIT 1", (job["id"],))
    url = receipt_url(closure["id"])
    db.log_action("close_job", job["id"], f"Closed {job['id']}: Rs {draft['total']} {draft['payment_mode']}, "
                  f"stock deducted, receipt sent to {job['phone']} (demo SMS)",
                  {"closure_id": closure["id"], "van_id": job["van_id"], "draft": draft, "receipt_url": url})
    return {"ok": True, "closure_id": closure["id"], "total_rupees": draft["total"], "receipt_url": url,
            "receipt_sent_to": job["phone"],
            "instruction": "Confirm in one short sentence that the job is closed and the receipt was sent."}


def undo_last_action() -> dict:
    last = db.one("SELECT * FROM actions WHERE undone = 0 AND kind IN ('close_job', 'approval_request') "
                  "ORDER BY id DESC LIMIT 1")
    if not last:
        return {"error": "Nothing to undo."}
    data = json.loads(last["data"])
    if last["kind"] == "close_job":
        d = data["draft"]
        stmts = [("UPDATE van_stock SET qty = qty + ? WHERE van_id = ? AND sku = ?", (l["qty"], data["van_id"], l["sku"]))
                 for l in d["parts"]]
        stmts += [("UPDATE jobs SET status = 'open' WHERE id = ?", (last["job_id"],)),
                  ("UPDATE closures SET voided = 1 WHERE id = ?", (data["closure_id"],)),
                  ("INSERT OR REPLACE INTO drafts (job_id, data, needs_approval, created_at) VALUES (?,?,?,?)",
                   (last["job_id"], json.dumps(d, ensure_ascii=False), int(d["discount"] > db.TECH_DISCOUNT_LIMIT),
                    db.now_iso())),
                  ("UPDATE actions SET undone = 1 WHERE id = ?", (last["id"],))]
        db.transaction(stmts)
        summary = f"Undid closure of {last['job_id']}: job reopened, stock returned, receipt voided"
    else:
        db.transaction([("UPDATE approvals SET status = 'cancelled' WHERE id = ? AND status = 'pending'",
                         (data["approval_id"],)),
                        ("UPDATE actions SET undone = 1 WHERE id = ?", (last["id"],))])
        summary = f"Cancelled supervisor request on {last['job_id']}"
    db.log_action("undo", last["job_id"], summary, {"undid_action": last["id"]})
    return {"ok": True, "undone": summary,
            "instruction": "Say what was undone and ask what to change."}


TOOLS = {f.__name__: f for f in [get_job, check_van_stock, lookup_fault_code, prepare_closure,
                                 request_discount_approval, close_job, undo_last_action]}


def run_tool(name: str, args: dict) -> dict:
    fn = TOOLS.get(name)
    if not fn:
        return {"error": f"Unknown tool {name}"}
    try:
        return fn(**(args or {}))
    except TypeError as e:
        return {"error": f"Bad arguments: {e}"}


# ---------------------------------------------------------------- declarations sent to Gemini

def _s(t, desc=None, **kw):
    d = {"type": t, **kw}
    if desc:
        d["description"] = desc
    return d


FUNCTION_DECLARATIONS = [
    {"name": "get_job", "description": "Get a job's customer, appliance, complaint, visit charge and status.",
     "parameters": _s("OBJECT", properties={"job_id": _s("STRING", "Job id like JOB-1042 or just 1042")},
                      required=["job_id"])},
    {"name": "check_van_stock", "description": "Check if a part or gas is in the technician's van and how much.",
     "parameters": _s("OBJECT", properties={"item": _s("STRING", "Part name as spoken, e.g. '35 capacitor', 'R32 gas'")},
                      required=["item"])},
    {"name": "lookup_fault_code", "description": "Look up an appliance error code in the loaded service manuals. "
                                                 "Use for any question about an error code.",
     "parameters": _s("OBJECT", properties={"code": _s("STRING", "Error code, e.g. CH38, E4"),
                                            "brand": _s("STRING", "Brand, e.g. LG, Voltas")},
                      required=["code"])},
    {"name": "prepare_closure",
     "description": "Validate and draft a job closure from what the technician said. Call again with the full "
                    "corrected details whenever the technician changes anything.",
     "parameters": _s("OBJECT", properties={
         "job_id": _s("STRING"),
         "work_done": _s("STRING", "Short English summary of the work"),
         "parts": _s("ARRAY", "Parts and gas used", items=_s("OBJECT", properties={
             "item": _s("STRING", "Part name as spoken"), "qty": _s("NUMBER", "Quantity; kg for gas")},
             required=["item", "qty"])),
         "labour_charge": _s("INTEGER", "Extra labour in rupees, 0 if none"),
         "discount": _s("INTEGER", "Discount in rupees, 0 if none"),
         "payment_mode": _s("STRING", "cash, upi or card", enum=["cash", "upi", "card"])},
         required=["job_id", "work_done", "payment_mode"])},
    {"name": "request_discount_approval", "description": "Send the drafted discount to the supervisor for approval.",
     "parameters": _s("OBJECT", properties={"job_id": _s("STRING"),
                                            "reason": _s("STRING", "Why the discount, in English")},
                      required=["job_id", "reason"])},
    {"name": "close_job", "description": "Close the job: deduct stock, record payment, send receipt. Only after the "
                                         "technician clearly said yes to the read-back.",
     "parameters": _s("OBJECT", properties={"job_id": _s("STRING"),
                                            "technician_confirmed": _s("BOOLEAN", "True only if they said yes")},
                      required=["job_id", "technician_confirmed"])},
    {"name": "undo_last_action", "description": "Undo the last closure or approval request when the technician says "
                                                "undo, cancel that, or that was wrong.",
     "parameters": _s("OBJECT", properties={})},
]
