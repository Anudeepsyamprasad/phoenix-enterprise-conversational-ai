// Supervisor desk: polls the backend every second and lets you approve discounts.
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const ms = (v) => (v == null ? "–" : v + " ms");
let lastApprovalsKey = "";

async function decide(id, approve) {
  const note = approve ? "" : (prompt("Reason for rejecting (optional)") || "");
  const r = await fetch(`/api/approvals/${id}`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ approve, note }),
  });
  if (!r.ok) alert((await r.json()).detail);
  lastApprovalsKey = "";
  refresh();
}
window.decide = decide;

function renderApprovals(list) {
  const key = JSON.stringify(list.map((a) => [a.id, a.status]));
  if (key === lastApprovalsKey) return;
  lastApprovalsKey = key;
  const pending = list.some((a) => a.status === "pending");
  $("approvalsPanel").classList.toggle("alert", pending);
  $("approvals").innerHTML = list.length ? list.map((a) => `
    <div class="approval ${a.status}">
      <div><b>₹${a.discount} off · ${esc(a.job_id)}</b><br><span class="muted">${esc(a.reason)} · ${esc(a.created_at.slice(11, 19))} UTC</span></div>
      ${a.status === "pending"
        ? `<div class="actions"><button class="ok" onclick="decide(${a.id}, true)">Approve</button>
           <button class="no" onclick="decide(${a.id}, false)">Reject</button></div>`
        : `<span class="pill ${a.status === "approved" ? "good" : "bad"}">${a.status}</span>`}
    </div>`).join("") : '<p class="muted">No requests yet.</p>';
}

function renderBars(values) {
  const max = Math.max(1500, ...values);
  $("bars").innerHTML = `<i class="line" style="bottom:${(1000 / max) * 100}%"></i>` + values.map((v) =>
    `<b style="height:${(v / max) * 100}%" class="${v < 1000 ? "good" : v < 1500 ? "warn" : "bad"}" title="${v} ms"></b>`).join("");
}

async function refresh() {
  let s;
  try { s = await (await fetch("/api/state")).json(); } catch (e) { return; }
  $("live").textContent = `${s.live_sessions} live · ${s.model}`;
  $("platform").textContent = `${s.platform} · manuals: ${s.manual_grounding}`;
  $("live").className = "pill " + (s.live_sessions ? "good" : "");
  renderApprovals(s.approvals);
  $("p50").textContent = ms(s.latency.p50);
  $("p90").textContent = ms(s.latency.p90);
  $("u1").textContent = s.latency.count ? Math.round((100 * s.latency.under_1s) / s.latency.count) + "%" : "–";
  $("toolms").textContent = ms(s.tool_ms_p50);
  renderBars(s.latency.recent);
  const e = s.economics;
  $("cpc").textContent = e.cost_per_closure_inr == null ? "–" : "₹" + e.cost_per_closure_inr;
  $("ncl").textContent = e.closures;
  $("barge").textContent = s.barge_ins;
  $("econ").textContent = `Audio so far: ${e.audio_in_min} min in, ${e.audio_out_min} min out = ₹${e.cost_inr}. Prices: ${e.price_note}.`;
  $("jobs").innerHTML = s.jobs.map((j) => `<tr><td><b>${esc(j.id)}</b><br><span class="muted small">${esc(j.customer)} · ${esc(j.appliance)}</span></td>
    <td><span class="pill ${j.status === "closed" ? "good" : ""}">${j.status}</span>
    ${(s.closures.find((c) => c.job_id === j.id && !c.voided) || null) ? `<a href="/receipt/${s.closures.find((c) => c.job_id === j.id && !c.voided).id}" target="_blank">receipt</a>` : ""}</td></tr>`).join("");
  $("stock").innerHTML = s.stock.map((x) => `<tr><td>${esc(x.name)}</td><td class="num">${x.qty} ${esc(x.unit)}</td></tr>`).join("");
  $("actions").innerHTML = s.actions.map((a) => `<li class="${a.undone ? "undone" : ""} k-${esc(a.kind)}">
    <span class="muted small">${esc(a.ts.slice(11, 19))}</span> ${esc(a.summary)}</li>`).join("");
}

$("reset").onclick = async () => {
  if (!confirm("Reset jobs, stock and logs to the starting demo data?")) return;
  await fetch("/api/reset", { method: "POST" });
  lastApprovalsKey = "";
  refresh();
};

refresh();
setInterval(refresh, 1000);
