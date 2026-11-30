// Technician screen: mic -> server -> Gemini Live, and Gemini's voice back.
const $ = (id) => document.getElementById(id);
let ws = null, capCtx = null, playCtx = null, player = null, micStream = null;
let noiseGain = null, noiseSrc = null, analyser = null;
let lastVoiceAt = 0, awaitingReply = false, agentPlaying = false, noiseFloor = 0.01, barge = 0;
let agentLine = null, youLine = null;

function setStatus(text, cls) { $("status").textContent = text; $("status").className = "pill " + (cls || ""); }

function addLine(who, text) {
  const div = document.createElement("div");
  div.className = "line " + who;
  div.textContent = text;
  $("feed").prepend(div);
  return div;
}

function addCard(html, cls) {
  const div = document.createElement("div");
  div.className = "card " + (cls || "");
  div.innerHTML = html;
  $("feed").prepend(div);
}

function esc(s) { return String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])); }

// ---------------------------------------------------------------- noise generator
function makeCompressorNoise(ctx, seconds = 4) {
  const len = ctx.sampleRate * seconds, buf = ctx.createBuffer(1, len, ctx.sampleRate), d = buf.getChannelData(0);
  let brown = 0;
  for (let i = 0; i < len; i++) {
    const t = i / ctx.sampleRate;
    brown = (brown + 0.02 * (Math.random() * 2 - 1)) / 1.02;           // rumble
    const hum = 0.5 * Math.sin(2 * Math.PI * 100 * t) + 0.25 * Math.sin(2 * Math.PI * 200 * t) + 0.12 * Math.sin(2 * Math.PI * 300 * t);
    const wobble = 0.8 + 0.2 * Math.sin(2 * Math.PI * 7 * t);           // motor beat
    const hiss = 0.15 * (Math.random() * 2 - 1);                         // fan air
    d[i] = (3.5 * brown + 0.35 * hum * wobble + hiss) * 0.5;
  }
  return buf;
}

function startNoise(buffer) {
  if (!capCtx) return;
  if (noiseSrc) { try { noiseSrc.stop(); } catch (e) {} }
  noiseSrc = capCtx.createBufferSource();
  noiseSrc.buffer = buffer || makeCompressorNoise(capCtx);
  noiseSrc.loop = true;
  noiseSrc.connect(noiseGain);
  noiseSrc.start();
}

function applyNoise() {
  if (!noiseGain) return;
  const on = $("noiseOn").checked, level = parseFloat($("noiseLevel").value);
  noiseGain.gain.value = on ? level : 0;
  $("noiseVal").textContent = level.toFixed(2);
}
$("noiseOn").onchange = applyNoise;
$("noiseLevel").oninput = applyNoise;
$("noiseFile").onchange = async (e) => {
  const f = e.target.files[0];
  if (!f || !capCtx) { alert("Start the mic first, then pick the file."); return; }
  const buf = await capCtx.decodeAudioData(await f.arrayBuffer());
  startNoise(buf);
  $("noiseOn").checked = true; applyNoise();
};

// ---------------------------------------------------------------- start / stop
async function start() {
  setStatus("connecting…");
  micStream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
  });
  capCtx = new AudioContext();
  playCtx = new AudioContext({ sampleRate: 24000 });
  await capCtx.audioWorklet.addModule("/static/audio-worklets.js");
  await playCtx.audioWorklet.addModule("/static/audio-worklets.js");

  const mic = capCtx.createMediaStreamSource(micStream);
  const capture = new AudioWorkletNode(capCtx, "capture-processor");
  noiseGain = capCtx.createGain();
  noiseGain.gain.value = 0;
  analyser = capCtx.createAnalyser();
  analyser.fftSize = 1024;
  mic.connect(capture);
  mic.connect(analyser);           // latency timing uses the clean mic only
  noiseGain.connect(capture);      // test noise goes to Gemini, not to your speakers
  startNoise();
  applyNoise();

  player = new AudioWorkletNode(playCtx, "playback-processor");
  player.connect(playCtx.destination);
  player.port.onmessage = (e) => { agentPlaying = e.data.playing; };

  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/ws/live`);
  ws.binaryType = "arraybuffer";
  ws.onmessage = onServer;
  ws.onclose = () => { setStatus("offline"); stop(false); };
  capture.port.onmessage = (e) => { if (ws && ws.readyState === 1) ws.send(e.data); };
  requestAnimationFrame(watchMic);
  $("mic").classList.add("on");
}

function stop(closeWs = true) {
  if (closeWs && ws) ws.close();
  ws = null;
  if (micStream) micStream.getTracks().forEach((t) => t.stop());
  if (capCtx) capCtx.close();
  if (playCtx) playCtx.close();
  capCtx = playCtx = player = micStream = analyser = noiseGain = noiseSrc = null;
  $("mic").classList.remove("on");
}

$("mic").onclick = () => (ws ? stop() : start().catch((e) => { setStatus("mic error", "bad"); alert(e.message); }));

// ---------------------------------------------------------------- latency: end of your speech -> first reply audio
function watchMic() {
  if (!analyser) return;
  const a = new Float32Array(analyser.fftSize);
  analyser.getFloatTimeDomainData(a);
  let sum = 0; for (const v of a) sum += v * v;
  const rms = Math.sqrt(sum / a.length);
  noiseFloor = rms < noiseFloor ? rms : noiseFloor * 1.003;  // falls fast, rises slowly
  const speaking = rms > Math.max(0.015, noiseFloor * 3);
  if (speaking) { lastVoiceAt = performance.now(); if (!agentPlaying) awaitingReply = true; }
  $("vu").style.width = Math.min(100, rms * 400) + "%";
  $("vu").className = speaking ? "speaking" : "";
  requestAnimationFrame(watchMic);
}

function showLatency(ms) {
  $("lat").textContent = Math.round(ms) + " ms";
  $("lat").className = "big " + (ms < 1000 ? "good" : ms < 1500 ? "warn" : "bad");
}

// ---------------------------------------------------------------- server events
function onServer(e) {
  if (e.data instanceof ArrayBuffer) {
    if (awaitingReply && lastVoiceAt) {
      const ms = performance.now() - lastVoiceAt;
      awaitingReply = false;
      showLatency(ms);
      ws.send(JSON.stringify({ type: "latency", ms, note: $("noiseOn").checked ? "noise" : "" }));
    }
    const pcm = new Int16Array(e.data), f = new Float32Array(pcm.length);
    for (let i = 0; i < pcm.length; i++) f[i] = pcm[i] / 32768;
    if (player) player.port.postMessage(f);
    return;
  }
  const m = JSON.parse(e.data);
  switch (m.type) {
    case "ready": setStatus("live", "good"); $("hint").textContent = "Listening… మాట్లాడండి · " + (m.platform || ""); break;
    case "error": setStatus("error", "bad"); addCard(esc(m.message), "bad"); break;
    case "interrupted":
      if (player) player.port.postMessage("clear");       // stop talking at once
      barge++; $("barge").textContent = barge; agentLine = null; awaitingReply = true; break;
    case "you":
      if (!youLine) youLine = addLine("you", "");
      youLine.textContent += m.text; agentLine = null; break;
    case "agent":
      if (!agentLine) agentLine = addLine("agent", "");
      agentLine.textContent += m.text; youLine = null; break;
    case "turn_complete": agentLine = null; youLine = null; break;
    case "tool_call": addCard(`<b>⚙ ${esc(m.name)}</b> <code>${esc(JSON.stringify(m.args))}</code>`, "tool"); break;
    case "tool_result": onToolResult(m); break;
    case "approval": showBanner(m); break;
  }
}

function onToolResult(m) {
  const r = m.result || {};
  if (m.name === "close_job" && r.ok) {
    addCard(`✅ <b>Job closed · ₹${r.total_rupees}</b><br>Receipt sent to ${esc(r.receipt_sent_to)} ·
      <a href="${esc(r.receipt_url)}" target="_blank">open receipt</a>`, "good");
  } else if (m.name === "request_discount_approval" && r.status === "pending") {
    $("banner").className = "banner wait"; $("banner").textContent = "⏳ Waiting for supervisor approval…";
  } else if (r.error || r.ok === false) {
    addCard(`⚠ ${esc(r.error || (r.problems || []).join(" "))}`, "warn");
  } else if (m.name === "undo_last_action" && r.ok) {
    addCard(`↩ ${esc(r.undone)}`, "warn");
  } else if (m.name === "lookup_fault_code" && r.found) {
    if (r.answer) {
      const src = (r.sources || []).map((x) => esc(x.manual) + (x.page ? `, page ${esc(x.page)}` : "")).join(" · ");
      addCard(`📖 <b>From the manuals (${esc(r.grounding)})</b><br>${esc(r.answer)}<br><span class="muted">${src}</span>`, "tool");
    } else {
      const x = r.results[0];
      addCard(`📖 <b>${esc(x.brand)} ${esc(x.code)}</b>: ${esc(x.meaning)}<br><span class="muted">${esc(x.source)} (${esc(r.grounding)})</span>`, "tool");
    }
  }
  const tm = document.createElement("span"); tm.className = "muted small"; tm.textContent = ` ${m.name} ${m.ms} ms`;
  $("feed").firstChild && $("feed").firstChild.appendChild(tm);
}

function showBanner(a) {
  const ok = a.status === "approved";
  $("banner").className = "banner " + (ok ? "good" : "bad");
  $("banner").textContent = `${ok ? "✅ Supervisor approved" : "❌ Supervisor rejected"} ₹${a.discount} off on ${a.job_id}` + (a.note ? ` · ${a.note}` : "");
  setTimeout(() => { $("banner").className = "banner hidden"; }, 12000);
}

$("typed").onsubmit = (e) => {
  e.preventDefault();
  const t = $("typedText").value.trim();
  if (!t || !ws) return;
  ws.send(JSON.stringify({ type: "text", text: t }));
  addLine("you", "⌨ " + t);
  $("typedText").value = "";
};
