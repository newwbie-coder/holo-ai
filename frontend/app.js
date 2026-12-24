const SCORES = [
  ["naturalness_score", "Naturalness"],
  ["accent_score", "Accent quality"],
  ["pronunciation_score", "Pronunciation"],
  ["rhythm_score", "Speaking rhythm"],
  ["timing_score", "Response timing"],
  ["interruption_score", "Interruption handling"],
  ["listening_comfort_score", "Listening comfort"],
  ["overall_score", "Overall impression"],
];

const state = {
  lab: null,
  provider: null,
  stream: null,
  muted: false,
  startedAt: 0,
  timer: 0,
  sessionId: null,
  lines: [],
  partial: { caller: "", assistant: "" },
  latencies: [],
  interruptions: { attempts: 0, successes: 0 },
  errors: [],
  gemini: null,
  openai: null,
};

const $ = (id) => document.getElementById(id);

function showError(message) {
  const box = $("error");
  box.hidden = !message;
  box.textContent = message || "";
  if (message) state.errors.push(message);
}

function setState(name) {
  const node = $("state");
  node.textContent = name;
  node.className = `state ${name.toLowerCase()}`;
}

function renderTranscript() {
  const list = $("transcript");
  list.replaceChildren();
  for (const line of state.lines) addLineElement(list, line.speaker, line.content);
  if (state.partial.caller) addLineElement(list, "caller", state.partial.caller, true);
  if (state.partial.assistant) addLineElement(list, "assistant", state.partial.assistant, true);
  list.scrollTop = list.scrollHeight;
}

function addLineElement(list, speaker, content, partial = false) {
  const item = document.createElement("li");
  item.className = speaker;
  const who = document.createElement("span");
  who.className = "who";
  who.textContent = `${speaker === "assistant" ? "Assistant" : "Caller"}${partial ? " · live" : ""}`;
  const text = document.createElement("span");
  text.textContent = content;
  item.append(who, text);
  list.append(item);
}

function commit(speaker, content) {
  const clean = content.trim();
  if (!clean) return;
  state.lines.push({
    speaker,
    content: clean,
    language: $("language").value,
    timestamp: new Date().toISOString(),
  });
  state.partial[speaker] = "";
  renderTranscript();
}

function absorb(current, chunk) {
  if (!chunk) return current;
  if (!current) return chunk;
  if (chunk.startsWith(current)) return chunk;
  if (current.endsWith(chunk)) return current;
  return current + chunk;
}

function selectedProvider() {
  return state.lab.providers.find((item) => item.id === $("provider").value);
}

function fillVoices() {
  const provider = selectedProvider();
  const voice = $("voice");
  voice.replaceChildren();
  for (const item of provider.voices) {
    const option = document.createElement("option");
    option.value = item.id;
    option.textContent = item.recommended ? `${item.label} · recommended` : item.label;
    if (item.recommended && !voice.value) option.selected = true;
    voice.append(option);
  }
  const preferred = provider.id === "gemini" ? "Sulafat" : "marin";
  if ([...voice.options].some((option) => option.value === preferred)) voice.value = preferred;
  $("provider-note").textContent = provider.configured
    ? `${provider.label} · ${provider.model} · ${provider.transport}. Language support is under evaluation.`
    : `${provider.label} key is missing from .env.`;
  $("start").disabled = !provider.configured;
}

async function fillSetup() {
  const provider = $("provider");
  provider.replaceChildren();
  for (const item of state.lab.providers) {
    const option = document.createElement("option");
    option.value = item.id;
    option.textContent = item.label;
    provider.append(option);
  }
  const language = $("language");
  for (const item of state.lab.languages) {
    const option = document.createElement("option");
    option.value = item.id;
    option.textContent = item.label;
    language.append(option);
  }
  fillVoices();
  await fillLeads();
  $("storage").textContent = `Records: ${state.lab.database}. Audio is not recorded.`;
}

async function fillLeads() {
  const select = $("lead");
  select.replaceChildren();
  const practice = document.createElement("option");
  practice.value = "";
  practice.textContent = "Practice call, no lead";
  select.append(practice);
  const response = await fetch("/api/leads");
  const payload = await response.json().catch(() => ({}));
  $("lead-note").textContent = payload.detail || "";
  for (const lead of payload.leads || []) {
    const option = document.createElement("option");
    option.value = lead.id;
    const place = [lead.source, lead.city, lead.phone_hint].filter(Boolean).join(" · ");
    option.textContent = place ? `${lead.name} · ${place}` : lead.name;
    select.append(option);
  }
}

function buildScores() {
  const root = $("scores");
  for (const [name, label] of SCORES) {
    const field = document.createElement("label");
    field.textContent = label;
    const select = document.createElement("select");
    select.name = name;
    select.required = true;
    for (let score = 1; score <= 5; score += 1) {
      const option = document.createElement("option");
      option.value = String(score);
      option.textContent = String(score);
      if (score === 3) option.selected = true;
      select.append(option);
    }
    field.append(select);
    root.append(field);
  }
}

async function readJson(response) {
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = payload.detail || `Request failed (${response.status})`;
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return payload;
}

function stopTimer() {
  clearInterval(state.timer);
}

function startTimer() {
  state.startedAt = Date.now();
  state.timer = setInterval(() => {
    const seconds = Math.floor((Date.now() - state.startedAt) / 1000);
    $("timer").textContent = `${String(Math.floor(seconds / 60)).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}`;
  }, 250);
}

function releaseMic() {
  for (const track of state.stream?.getTracks() || []) track.stop();
  state.stream = null;
}

function createPlaybackContext() {
  try {
    return new AudioContext({ sampleRate: 24000 });
  } catch {
    return new AudioContext();
  }
}

async function startCall() {
  showError("");
  setState("Connecting");
  $("start").disabled = true;
  state.playback = createPlaybackContext();
  const playbackReady = state.playback.resume();
  state.speaker = new Audio();
  state.speaker.autoplay = true;
  try {
    await playbackReady;
    state.stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 },
    });
    const provider = $("provider").value;
    if (provider === "gemini") await startGemini();
    else await startOpenAI();
    $("live-panel").hidden = false;
    $("setup-panel").hidden = true;
    $("call-meta").textContent = `${selectedProvider().label} · ${$("voice").selectedOptions[0].textContent} · ${$("language").selectedOptions[0].textContent}`;
    startTimer();
    if ($("state").textContent === "Connecting") setState("Listening");
  } catch (error) {
    releaseMic();
    await state.playback?.close().catch(() => {});
    state.playback = null;
    $("start").disabled = false;
    setState("Idle");
    showError(error.message || "The call could not start.");
  }
}

async function startGemini() {
  const payload = await readJson(await fetch("/api/gemini/session", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      voice: $("voice").value,
      language: $("language").value,
      lead_id: $("lead").value,
    }),
  }));
  state.sessionId = payload.session_id;
  const player = new PcmPlayer(state.playback);
  const socket = new WebSocket(payload.websocket_url);
  socket.binaryType = "arraybuffer";
  state.gemini = { socket, player, ready: false, generationDone: true, capture: null };
  socket.onmessage = (event) => {
    void handleGeminiMessage(event.data, player);
  };
  socket.onerror = () => {
    if (!state.gemini?.ready) {
      state.gemini?.readyFail?.(new Error("Gemini connection failed."));
    }
  };
  socket.onclose = (event) => {
    const reason = `Gemini closed the call (${event.code}${event.reason ? `: ${event.reason}` : ""}).`;
    if (!state.gemini?.ready) {
      state.gemini?.readyFail?.(new Error(reason));
      return;
    }
    if (event.code !== 1000) showError(reason);
  };
  await waitForOpen(socket);
  const ready = waitForGeminiReady();
  socket.send(JSON.stringify({ setup: payload.setup }));
  await ready;
  await startGeminiCapture(socket);
  socket.send(JSON.stringify({
    clientContent: {
      turns: [{
        role: "user",
        parts: [{ text: payload.opening_instruction }],
      }],
      turnComplete: true,
    },
  }));
}

async function answerGeminiTools(socket, calls) {
  if (!state.sessionId) return;
  const response = await fetch(`/api/sessions/${state.sessionId}/tools`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      calls: calls.map((call) => ({
        id: call.id,
        name: call.name,
        args: call.args || {},
      })),
    }),
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok || socket.readyState !== WebSocket.OPEN) {
    showError(payload.detail || "The qualification step could not be saved.");
    return;
  }
  socket.send(JSON.stringify({
    toolResponse: { functionResponses: payload.responses },
  }));
}

function waitForOpen(socket) {
  return new Promise((resolve, reject) => {
    socket.addEventListener("open", resolve, { once: true });
    socket.addEventListener("error", () => reject(new Error("WebSocket failed to open.")), { once: true });
  });
}

function waitForGeminiReady() {
  if (state.gemini.ready) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("Gemini setup did not complete.")), 15000);
    state.gemini.readyWait = () => {
      clearTimeout(timer);
      resolve();
    };
    state.gemini.readyFail = (error) => {
      clearTimeout(timer);
      reject(error);
    };
  });
}

async function decodeSocketData(data) {
  if (typeof data === "string") return data;
  if (data instanceof ArrayBuffer) return new TextDecoder().decode(data);
  if (data instanceof Blob) return data.text();
  return String(data);
}

async function handleGeminiMessage(data, player) {
  let message;
  try {
    message = JSON.parse(await decodeSocketData(data));
  } catch (error) {
    state.gemini?.readyFail?.(new Error("Gemini sent a message the page could not read."));
    return;
  }
  if (message.toolCall?.functionCalls) {
    await answerGeminiTools(state.gemini.socket, message.toolCall.functionCalls);
  }
  if (message.setupComplete) {
    state.gemini.ready = true;
    state.gemini.readyWait?.();
    return;
  }
  if (message.error) {
    const failure = new Error(message.error.message || "Gemini returned an error.");
    showError(failure.message);
    state.gemini?.readyFail?.(failure);
    return;
  }
  if (message.goAway) {
    showError("Gemini is ending this session.");
  }
  const content = message.serverContent;
  if (!content) return;
  if (content.inputTranscription?.text) {
    state.partial.caller = absorb(state.partial.caller, content.inputTranscription.text);
    state.gemini.lastCallerAt = performance.now();
    renderTranscript();
  }
  if (content.outputTranscription?.text) {
    state.partial.assistant = absorb(state.partial.assistant, content.outputTranscription.text);
    setState("Speaking");
    renderTranscript();
  }
  const parts = content.modelTurn?.parts || [];
  for (const part of parts) {
    const inline = part.inlineData || part.inline_data;
    if (!inline?.data) continue;
    noteLatency(state.gemini.lastCallerAt);
    player.enqueue(base64ToPcm16(inline.data), sampleRateFrom(inline.mimeType));
    state.gemini.generationDone = false;
    setState("Speaking");
  }
  if (content.interrupted) {
    player.interrupt();
    state.interruptions.attempts += 1;
    state.interruptions.successes += 1;
    state.gemini.generationDone = true;
    setState("Listening");
  }
  if (content.generationComplete) state.gemini.generationDone = true;
  if (content.turnComplete) {
    commit("caller", state.partial.caller);
    commit("assistant", state.partial.assistant);
    if (player.idle && state.gemini.generationDone) setState("Listening");
  }
}

function sampleRateFrom(mimeType) {
  const match = /rate=(\d+)/.exec(mimeType || "");
  return match ? Number(match[1]) : 24000;
}

async function startGeminiCapture(socket) {
  const context = new AudioContext();
  await context.resume();
  await context.audioWorklet.addModule("/static/pcm-worklet.js");
  const source = context.createMediaStreamSource(state.stream);
  const node = new AudioWorkletNode(context, "pcm-capture");
  const pending = [];
  node.port.onmessage = (event) => {
    if (state.muted || socket.readyState !== WebSocket.OPEN) return;
    const samples = downsample(event.data, context.sampleRate, 16000);
    pending.push(...samples);
    while (pending.length >= 1600) {
      const frame = new Float32Array(pending.splice(0, 1600));
      socket.send(JSON.stringify({
        realtimeInput: {
          audio: { data: pcm16ToBase64(floatToPcm16(frame)), mimeType: "audio/pcm;rate=16000" },
        },
      }));
    }
  };
  source.connect(node);
  state.gemini.capture = { context, source, node };
}

async function startOpenAI() {
  const pc = new RTCPeerConnection();
  const audio = state.speaker;
  const analyserState = { speaking: false, speechEndedAt: 0, responseOpen: false };
  pc.ontrack = (event) => {
    audio.srcObject = event.streams[0];
    const playing = audio.play();
    if (playing) {
      playing.catch(() => showError("The browser blocked speaker playback. Click Start conversation again."));
    }
    watchAudible(event.streams[0], analyserState);
  };
  for (const track of state.stream.getTracks()) pc.addTrack(track, state.stream);
  const channel = pc.createDataChannel("oai-events");
  channel.onmessage = (event) => handleOpenAIEvent(JSON.parse(event.data), analyserState);
  state.openai = { pc, audio, channel, analyserState };
  const offer = await pc.createOffer();
  await pc.setLocalDescription(offer);
  await waitForIce(pc);
  const payload = await readJson(await fetch("/api/openai/session", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      voice: $("voice").value,
      language: $("language").value,
      lead_id: $("lead").value,
      sdp: pc.localDescription.sdp,
    }),
  }));
  state.sessionId = payload.session_id;
  await pc.setRemoteDescription({ type: "answer", sdp: payload.sdp });
  channel.onopen = () => {
    channel.send(JSON.stringify({ type: "response.create" }));
  };
}

function waitForIce(pc) {
  if (pc.iceGatheringState === "complete") return Promise.resolve();
  return new Promise((resolve) => {
    const done = () => {
      if (pc.iceGatheringState === "complete") {
        pc.removeEventListener("icegatheringstatechange", done);
        resolve();
      }
    };
    pc.addEventListener("icegatheringstatechange", done);
    setTimeout(resolve, 2500);
  });
}

function handleOpenAIEvent(event, analyserState) {
  if (event.type === "input_audio_buffer.speech_started") {
    if (analyserState.responseOpen) state.interruptions.attempts += 1;
    analyserState.speaking = true;
    setState("Listening");
  }
  if (event.type === "input_audio_buffer.speech_stopped") {
    analyserState.speaking = false;
    analyserState.speechEndedAt = performance.now();
    setState("Processing");
  }
  if (event.type === "response.created") {
    analyserState.responseOpen = true;
    setState("Speaking");
  }
  if (event.type === "conversation.item.input_audio_transcription.delta") {
    state.partial.caller = absorb(state.partial.caller, event.delta || event.transcript || "");
    renderTranscript();
  }
  if (event.type === "conversation.item.input_audio_transcription.completed") {
    commit("caller", event.transcript || state.partial.caller);
  }
  if (event.type === "response.output_audio_transcript.delta") {
    state.partial.assistant = absorb(state.partial.assistant, event.delta || "");
    setState("Speaking");
    renderTranscript();
  }
  if (event.type === "response.output_audio_transcript.done") {
    commit("assistant", event.transcript || state.partial.assistant);
  }
  if (event.type === "response.done") {
    analyserState.responseOpen = false;
    if (event.response?.status === "cancelled") state.interruptions.successes += 1;
    commit("assistant", state.partial.assistant);
    setState("Listening");
  }
  if (event.type === "error") {
    showError(event.error?.message || "OpenAI returned an error.");
  }
}

function watchAudible(stream, analyserState) {
  const context = new AudioContext();
  const analyser = context.createAnalyser();
  analyser.fftSize = 512;
  context.createMediaStreamSource(stream).connect(analyser);
  const samples = new Uint8Array(analyser.fftSize);
  const tick = () => {
    if (!state.openai) return;
    analyser.getByteTimeDomainData(samples);
    let energy = 0;
    for (const sample of samples) energy += Math.abs(sample - 128);
    if (energy / samples.length > 4 && analyserState.speechEndedAt) {
      noteLatency(analyserState.speechEndedAt);
      analyserState.speechEndedAt = 0;
    }
    requestAnimationFrame(tick);
  };
  tick();
  state.openai.meter = context;
}

function noteLatency(from) {
  if (!from) return;
  const latency = Math.round(performance.now() - from);
  if (latency >= 0 && latency < 15000) state.latencies.push(latency);
}

class PcmPlayer {
  constructor(context) {
    this.context = context;
    this.gain = context.createGain();
    this.gain.connect(context.destination);
    this.nextTime = 0;
    this.sources = new Set();
  }

  get idle() {
    return this.sources.size === 0;
  }

  enqueue(pcm, sampleRate) {
    if (this.context.state === "suspended") {
      void this.context.resume();
    }
    if (!pcm.length) return;
    const floats = new Float32Array(pcm.length);
    for (let index = 0; index < pcm.length; index += 1) floats[index] = pcm[index] / 32768;
    const buffer = this.context.createBuffer(1, floats.length, sampleRate);
    buffer.copyToChannel(floats, 0);
    const source = this.context.createBufferSource();
    source.buffer = buffer;
    source.connect(this.gain);
    const now = this.context.currentTime;
    if (this.nextTime < now) this.nextTime = now;
    source.start(this.nextTime);
    this.nextTime += buffer.duration;
    this.sources.add(source);
    source.onended = () => {
      this.sources.delete(source);
      if (this.idle && state.gemini?.generationDone) setState("Listening");
    };
  }

  interrupt() {
    for (const source of this.sources) {
      try { source.stop(); } catch { /* already stopped */ }
    }
    this.sources.clear();
    this.nextTime = 0;
  }

  async close() {
    this.interrupt();
    await this.context.close();
  }
}

function downsample(input, inputRate, outputRate) {
  if (inputRate === outputRate) return input;
  const ratio = inputRate / outputRate;
  const length = Math.floor(input.length / ratio);
  const output = new Float32Array(length);
  for (let index = 0; index < length; index += 1) {
    const position = index * ratio;
    const left = Math.floor(position);
    const right = Math.min(left + 1, input.length - 1);
    const fraction = position - left;
    output[index] = input[left] * (1 - fraction) + input[right] * fraction;
  }
  return output;
}

function floatToPcm16(samples) {
  const pcm = new Int16Array(samples.length);
  for (let index = 0; index < samples.length; index += 1) {
    const sample = Math.max(-1, Math.min(1, samples[index]));
    pcm[index] = sample < 0 ? sample * 0x8000 : sample * 0x7fff;
  }
  return pcm;
}

function pcm16ToBase64(pcm) {
  const bytes = new Uint8Array(pcm.buffer, pcm.byteOffset, pcm.byteLength);
  let binary = "";
  for (let index = 0; index < bytes.length; index += 1) binary += String.fromCharCode(bytes[index]);
  return btoa(binary);
}

function base64ToPcm16(value) {
  const binary = atob(value);
  const bytes = new Uint8Array(binary.length);
  for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index);
  const copy = new Uint8Array(bytes.byteLength - (bytes.byteLength % 2));
  copy.set(bytes.subarray(0, copy.length));
  return new Int16Array(copy.buffer);
}

async function toggleMute() {
  state.muted = !state.muted;
  for (const track of state.stream?.getTracks() || []) track.enabled = !state.muted;
  $("mute").textContent = state.muted ? "Unmute microphone" : "Mute microphone";
  const socket = state.gemini?.socket;
  if (state.muted && socket?.readyState === WebSocket.OPEN) {
    socket.send(JSON.stringify({ realtimeInput: { audioStreamEnd: true } }));
  }
}

async function endCall() {
  stopTimer();
  commit("caller", state.partial.caller);
  commit("assistant", state.partial.assistant);
  const socket = state.gemini?.socket;
  if (socket?.readyState === WebSocket.OPEN) {
    socket.close(1000, "call ended");
  }
  await state.gemini?.capture?.context.close().catch(() => {});
  await state.gemini?.player?.close().catch(() => {});
  state.openai?.channel?.close();
  state.openai?.pc?.close();
  await state.openai?.meter?.close().catch(() => {});
  if (state.openai?.audio) state.openai.audio.srcObject = null;
  releaseMic();
  setState("Ended");
  await persistCall("completed");
  $("review-panel").hidden = false;
  state.gemini = null;
  state.openai = null;
}

async function persistCall(completionStatus) {
  if (!state.sessionId) return;
  const average = state.latencies.length
    ? Math.round(state.latencies.reduce((sum, value) => sum + value, 0) / state.latencies.length)
    : null;
  await fetch(`/api/sessions/${state.sessionId}/messages`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ messages: state.lines }),
  }).catch(() => {});
  const ended = await fetch(`/api/sessions/${state.sessionId}/end`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      completion_status: completionStatus,
      duration_seconds: Math.floor((Date.now() - state.startedAt) / 1000),
      first_response_latency_ms: state.latencies[0] ?? null,
      average_response_latency_ms: average,
      interruption_success: state.interruptions.attempts
        ? Math.round((state.interruptions.successes / state.interruptions.attempts) * 100)
        : null,
      errors: state.errors,
    }),
  });
  const payload = await ended.json().catch(() => ({}));
  if (payload.sangam) {
    $("eval-status").textContent = payload.sangam.updated
      ? "Saved to the Sangam lead."
      : payload.sangam.detail;
  }
}

async function saveEvaluation(event) {
  event.preventDefault();
  if (!state.sessionId) {
    $("eval-status").textContent = "There is no saved session to attach this evaluation to.";
    return;
  }
  const payload = { observations: $("observations").value };
  for (const [name] of SCORES) payload[name] = Number(new FormData(event.target).get(name));
  try {
    await readJson(await fetch(`/api/sessions/${state.sessionId}/evaluation`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }));
    $("eval-status").textContent = "Evaluation saved.";
  } catch (error) {
    $("eval-status").textContent = error.message;
  }
}

async function init() {
  buildScores();
  state.lab = await readJson(await fetch("/api/lab"));
  await fillSetup();
  $("provider").addEventListener("change", fillVoices);
  $("start").addEventListener("click", startCall);
  $("end").addEventListener("click", endCall);
  $("mute").addEventListener("click", toggleMute);
  $("evaluation").addEventListener("submit", saveEvaluation);
}

init().catch((error) => showError(error.message));
