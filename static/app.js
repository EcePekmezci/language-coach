const state = {
  config: null, choice: { language: "", level: "" }, pc: null, dc: null, stream: null, turns: [],
  isRecording: false, liveStarted: false,
  liveTurnState: { user: { index: null, lastEnd: -Infinity }, coach: { index: null, lastEnd: -Infinity } },
  mascot: { state: "idle", mood: "intermediate", frameKey: "", timer: null },
};

const $ = (id) => document.getElementById(id);
const MASCOT_STATES = { idle: { frames: 48, fps: 24 }, listening: { frames: 36, fps: 24 }, wave: { frames: 30, fps: 24 } };
const MASCOT_MOODS = {
  beginner: { rate: 0.76, label: "Calm coaching mode" },
  intermediate: { rate: 0.92, label: "Focused coaching mode" },
  advanced: { rate: 1.12, label: "High-energy coaching mode" },
};

function showError(message) { const box = $("errorBanner"); box.textContent = message; box.hidden = false; }
function clearError() { $("errorBanner").hidden = true; }
function setStatus(message, kind = "") { const el = $("connectionStatus"); el.textContent = message; el.className = "status " + kind; el.hidden = !message; }
function escapeHtml(value) { const d = document.createElement("div"); d.textContent = value; return d.innerHTML; }
function wait(milliseconds) { return new Promise((resolve) => window.setTimeout(resolve, milliseconds)); }
function mascotFramePath(mascotState, frame) { return "/assets/mascot-states/" + mascotState + "/frame-" + String(frame).padStart(2, "0") + ".png"; }

function updateMascotLabels() {
  const labels = { idle: MASCOT_MOODS[state.mascot.mood].label, listening: "Listening closely…", wave: "Hello from your coach!" };
  document.body.dataset.mascotMood = state.mascot.mood;
  document.querySelectorAll("[data-mascot-state-label]").forEach((label) => { label.textContent = labels[state.mascot.state]; });
}

function renderMascotFrame(frame = 0) {
  const key = state.mascot.state + ":" + frame;
  if (state.mascot.frameKey === key) return;
  const path = mascotFramePath(state.mascot.state, frame);
  document.querySelectorAll("[data-mascot-animation]").forEach((mascot) => { mascot.src = path; });
  state.mascot.frameKey = key;
}

function setMascotState(nextState, duration = 0) {
  if (!MASCOT_STATES[nextState]) return;
  window.clearTimeout(state.mascot.timer);
  state.mascot.state = nextState;
  state.mascot.frameKey = "";
  renderMascotFrame();
  updateMascotLabels();
  if (duration) state.mascot.timer = window.setTimeout(() => setMascotState("idle"), duration);
}

function setMascotMood(level) {
  state.mascot.mood = MASCOT_MOODS[level] ? level : "intermediate";
  updateMascotLabels();
}

function preloadImage(path) {
  return new Promise((resolve, reject) => { const image = new Image(); image.onload = resolve; image.onerror = reject; image.src = path; });
}

function startMascotAnimation() {
  if (!document.querySelector("[data-mascot-animation]") || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const paths = Object.entries(MASCOT_STATES).flatMap(([mascotState, spec]) =>
    Array.from({ length: spec.frames }, (_, frame) => mascotFramePath(mascotState, frame)));
  Promise.all(paths.map(preloadImage)).then(() => {
    const render = (timestamp) => {
      const spec = MASCOT_STATES[state.mascot.state];
      const frame = Math.floor(timestamp / (1000 / (spec.fps * MASCOT_MOODS[state.mascot.mood].rate))) % spec.frames;
      if (!document.hidden) renderMascotFrame(frame);
      requestAnimationFrame(render);
    };
    requestAnimationFrame(render);
  }).catch(() => {});
}

function applyMascotTheme(theme) {
  const selected = ["aurora", "sky", "sunset", "midnight"].includes(theme) ? theme : "aurora";
  document.body.dataset.mascotTheme = selected;
  try { localStorage.setItem("languageCoachMascotTheme", selected); } catch (_) {}
  document.querySelectorAll("input[name=mascotTheme]").forEach((input) => { input.checked = input.value === selected; });
}

function loadMascotTheme() {
  let stored = "aurora";
  try { stored = localStorage.getItem("languageCoachMascotTheme") || stored; } catch (_) {}
  applyMascotTheme(stored);
}

async function api(url, options = {}) {
  const response = await fetch(url, { headers: { "Content-Type": "application/json", ...(options.headers || {}) }, ...options });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail || "Something went wrong. Please try again.");
  return body;
}

function addOptions(select, values, labelForValue) {
  Object.entries(values).forEach(([value, data]) => select.add(new Option(labelForValue(value, data), value)));
}

function renderChoices() {
  addOptions($("languageSelect"), state.config.languages, (_, language) => language);
  addOptions($("challengeLanguage"), state.config.languages, (_, language) => language);
  const levels = $("levelSelector");
  Object.entries(state.config.levels).forEach(([key, info]) => {
    const label = document.createElement("label");
    label.className = "level-option";
    label.innerHTML = '<input type="radio" name="level" value="' + key + '"><span><strong>' + escapeHtml(info.label) + "</strong><small>" + escapeHtml(info.description) + "</small></span>";
    levels.append(label);
  });
  addOptions($("challengeLevel"), state.config.levels, (_, info) => info.label);
  [$("flashLanguage"), $("flashLevel")].forEach((select, index) => addOptions(select, index ? state.config.levels : state.config.languages, (_, data) => index ? data.label : data));
  $("challengeLanguage").value = "English";
  $("challengeLevel").value = "beginner";
}

function updateStartEnabled() { $("startButton").disabled = !(state.choice.language && state.choice.level); }

function addTurn(speaker, text, draft = false, draftId = "") {
  if (!text) return;
  const transcript = $("transcript");
  transcript.querySelector(".empty-state")?.remove();
  let node = draftId && transcript.querySelector('[data-draft-id="' + draftId + '"]');
  if (!node) { node = document.createElement("article"); node.className = "turn " + speaker; if (draftId) node.dataset.draftId = draftId; transcript.append(node); }
  node.innerHTML = '<div class="turn-bubble"><strong>' + (speaker === "user" ? "You" : "Coach") + "</strong><p>" + escapeHtml(text) + "</p></div>";
  transcript.scrollTop = transcript.scrollHeight;
  if (!draft) state.turns.push({ speaker, text });
}

function appendLiveTranscript(speaker, event) {
  if (!event.delta) return;
  const channel = state.liveTurnState[speaker];
  const start = Number(event.start_ms ?? Date.now());
  const end = Number(event.end_ms ?? start);
  if (channel.index === null || start - channel.lastEnd > 1200) { state.turns.push({ speaker, text: event.delta }); channel.index = state.turns.length - 1; }
  else channel.index !== null && (state.turns[channel.index].text += event.delta);
  channel.lastEnd = end;
  addTurn(speaker, state.turns[channel.index].text, true, "live-" + speaker + "-" + channel.index);
}

function handleLiveEvent(event) {
  if (event.type === "session.started") { state.liveStarted = true; enableRecordingControl(); return; }
  if (event.type === "session.input_transcript.delta") appendLiveTranscript("user", event);
  if (event.type === "session.output_transcript.delta") appendLiveTranscript("coach", event);
  if (event.type === "error") showError(event.error?.message || "The voice connection reported an error.");
}

function sendLiveEvent(event) { if (state.dc?.readyState === "open") state.dc.send(JSON.stringify(event)); }

async function setCoachVoice(enabled) {
  const audio = $("remoteAudio"), button = $("coachVoiceButton");
  audio.muted = !enabled;
  button.textContent = enabled ? "🔊 Coach voice on" : "🔇 Coach voice off";
  button.classList.toggle("muted", !enabled);
  button.setAttribute("aria-pressed", String(enabled));
  if (enabled && audio.srcObject) { try { await audio.play(); } catch (_) { showError("Browser audio playback was blocked. Click Coach voice on again to play the coach."); } }
}

function enableRecordingControl() {
  if (!state.stream || !state.pc || !state.liveStarted) return;
  $("recordButton").disabled = false;
  if (!state.isRecording) setStatus("");
}

function setRecording(active) {
  if (!state.stream || !state.pc) return;
  state.isRecording = active;
  state.stream.getAudioTracks().forEach((track) => { track.enabled = active; });
  const button = $("recordButton");
  button.textContent = active ? "Stop recording" : "Start recording";
  button.classList.toggle("recording", active);
  setMascotState(active ? "listening" : "idle");
  if (active) { sendLiveEvent({ type: "session.input_audio.unmute" }); setStatus("Recording… press Stop recording when you have finished speaking.", "recording"); }
  else { sendLiveEvent({ type: "session.input_audio.mute" }); setStatus("Your recording was sent. Your coach is preparing a reply…"); }
}

function waitForIceGatheringComplete(pc) {
  if (pc.iceGatheringState === "complete") return Promise.resolve();
  return new Promise((resolve) => {
    const check = () => { if (pc.iceGatheringState === "complete") { pc.removeEventListener("icegatheringstatechange", check); resolve(); } };
    pc.addEventListener("icegatheringstatechange", check);
  });
}

async function startSession() {
  clearError(); $("startButton").disabled = true;
  try {
    state.stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    state.stream.getAudioTracks().forEach((track) => { track.enabled = false; });
    state.pc = new RTCPeerConnection();
    state.pc.ontrack = (event) => { const audio = $("remoteAudio"); audio.srcObject = event.streams[0]; if (!audio.muted) audio.play().catch(() => {}); };
    state.pc.onconnectionstatechange = () => {
      const current = state.pc?.connectionState;
      if (current === "connected") enableRecordingControl();
      if (["failed", "disconnected", "closed"].includes(current)) { $("recordButton").disabled = true; setStatus("Connection dropped.", "error"); if (current !== "closed") showError("The voice connection dropped. Start a new session to reconnect."); }
    };
    state.stream.getTracks().forEach((track) => state.pc.addTrack(track, state.stream));
    state.dc = state.pc.createDataChannel("oai-events");
    state.dc.onopen = () => setStatus("Starting your coach…");
    state.dc.onmessage = ({ data }) => { try { handleLiveEvent(JSON.parse(data)); } catch (_) {} };
    const offer = await state.pc.createOffer(); await state.pc.setLocalDescription(offer); await waitForIceGatheringComplete(state.pc);
    const session = await api("/session", { method: "POST", body: JSON.stringify({ ...state.choice, sdp: state.pc.localDescription.sdp }) });
    await state.pc.setRemoteDescription({ type: "answer", sdp: session.sdp });
    $("startView").hidden = true; $("summaryView").hidden = true; $("sessionView").hidden = false;
    $("activeBadge").textContent = state.choice.language + " · " + state.config.levels[state.choice.level].label;
    setMascotMood(state.choice.level); setMascotState("wave", 1250); setStatus("Connecting to your coach…");
    if (state.dc.readyState === "open") enableRecordingControl();
  } catch (error) {
    if (error.name === "NotAllowedError") showError("Microphone permission was denied. Allow microphone access in Chrome, then try again.");
    else if (error.name === "NotFoundError") showError("No microphone was found. Connect one and try again.");
    else showError(error.message || "Unable to start the session.");
    closeLive(); setMascotState("idle"); $("startButton").disabled = false;
  }
}

function closeLive() {
  state.stream?.getTracks().forEach((track) => track.stop());
  state.stream = null; state.dc?.close(); state.dc = null; state.pc?.close(); state.pc = null;
  state.isRecording = false; state.liveStarted = false; state.liveTurnState = { user: { index: null, lastEnd: -Infinity }, coach: { index: null, lastEnd: -Infinity } };
  $("recordButton").disabled = true; $("recordButton").textContent = "Start recording"; $("recordButton").classList.remove("recording"); $("remoteAudio").srcObject = null;
}

function renderSummary(data) {
  $("mistakesList").innerHTML = data.mistakes.length ? data.mistakes.map((m) => '<div class="note"><p><s>' + escapeHtml(m.original) + "</s></p><p><b>" + escapeHtml(m.corrected) + "</b></p><small>" + escapeHtml(m.explanation) + "</small></div>").join("") : '<p class="empty-state">No clear mistakes were found—well done.</p>';
  $("sessionCards").innerHTML = data.flashcards.length ? data.flashcards.map(cardHtml).join("") : '<p class="empty-state">No flashcards were needed this time.</p>';
}

function cardHtml(card) {
  const tag = card.language ? "<em>" + escapeHtml(card.language) + " · " + escapeHtml(card.level) + "</em>" : "";
  return '<article class="flashcard"><h4>' + escapeHtml(card.word) + "</h4><p>" + escapeHtml(card.meaning) + "</p><small>" + escapeHtml(card.example_sentence) + "</small>" + tag + "</article>";
}

async function stopSession() {
  $("stopButton").disabled = true; closeLive(); setMascotState("wave", 850); setStatus("Creating your learning summary…");
  try {
    const [data] = await Promise.all([api("/summary", { method: "POST", body: JSON.stringify({ ...state.choice, transcript: state.turns }) }), wait(760)]);
    renderSummary(data); showPostSessionStart();
  } catch (error) { showError(error.message); }
  finally { $("stopButton").disabled = false; }
}

function resetToStart() {
  closeLive(); setMascotState("idle"); state.choice = { language: "", level: "" }; state.turns = [];
  $("languageSelect").value = ""; document.querySelectorAll("input[name=level]").forEach((el) => { el.checked = false; });
  $("transcript").innerHTML = '<p class="empty-state">Your conversation will appear here.</p>';
  $("sessionView").hidden = true; $("summaryView").hidden = true; $("startView").hidden = false; clearError(); updateStartEnabled();
}

function showPostSessionStart() {
  state.choice = { language: "", level: "" }; $("languageSelect").value = "";
  document.querySelectorAll("input[name=level]").forEach((el) => { el.checked = false; });
  $("sessionView").hidden = true; $("summaryView").hidden = false; $("startView").hidden = false; updateStartEnabled();
}

async function loadFlashcards() {
  const params = new URLSearchParams();
  if ($("flashLanguage").value) params.set("language", $("flashLanguage").value);
  if ($("flashLevel").value) params.set("level", $("flashLevel").value);
  try {
    const data = await api("/flashcards-data?" + params);
    $("savedCards").innerHTML = data.flashcards.length ? data.flashcards.map(cardHtml).join("") : '<p class="empty-state">No saved flashcards match these filters yet.</p>';
  } catch (error) { showError(error.message); }
}

function formatShortDate(day) { return new Intl.DateTimeFormat(undefined, { weekday: "short" }).format(new Date(day + "T12:00:00")); }

function renderProgress(data) {
  $("progressStreak").textContent = data.streak;
  $("progressGoal").textContent = data.weekly_progress.completed + "/" + data.weekly_progress.goal;
  $("progressWords").textContent = data.words_learned;
  $("progressSessions").textContent = data.total_sessions;
  $("progressGoalDetail").textContent = data.weekly_progress.remaining + " more practice day" + (data.weekly_progress.remaining === 1 ? "" : "s") + " to reach this week’s goal.";
  $("progressGraph").innerHTML = data.activity.map((day) => {
    const height = day.count ? Math.max(18, Math.min(100, day.count * 34)) : 8;
    return '<div class="graph-day ' + (day.count ? "active" : "") + '" title="' + day.count + ' practice days"><span class="graph-value">' + (day.count || "") + '</span><i style="height:' + height + '%"></i><small>' + escapeHtml(formatShortDate(day.day)) + "</small></div>";
  }).join("");
  $("progressRecent").innerHTML = data.recent.length ? data.recent.map((item) => "<li><strong>" + escapeHtml(item.label) + "</strong><span>" + escapeHtml(item.detail) + "</span></li>").join("") : "<li><strong>Your first session will appear here.</strong><span>Choose a language and start practising.</span></li>";
}

async function loadProgress() { try { renderProgress(await api("/progress-data")); } catch (error) { showError(error.message); } }

function renderChallenge(data) {
  $("challengeDate").textContent = data.date_label; $("challengeTitle").textContent = data.title; $("challengeIntro").textContent = data.intro;
  $("challengeTasks").innerHTML = data.tasks.map((task, index) => "<li><span>" + (index + 1) + "</span><div><strong>" + escapeHtml(task.title) + "</strong><p>" + escapeHtml(task.prompt) + "</p></div></li>").join("");
  const button = $("completeChallengeButton"); button.disabled = data.completed; button.textContent = data.completed ? "✓ Challenge complete today" : "Mark today’s challenge complete";
}

async function loadDailyChallenge() {
  const language = $("challengeLanguage").value, level = $("challengeLevel").value;
  if (!language || !level) return;
  try { renderChallenge(await api("/daily-challenge?" + new URLSearchParams({ language, level }))); } catch (error) { showError(error.message); }
}

async function completeDailyChallenge() {
  const button = $("completeChallengeButton"); button.disabled = true;
  try {
    await api("/daily-challenge/complete", { method: "POST", body: JSON.stringify({ language: $("challengeLanguage").value, level: $("challengeLevel").value }) });
    await loadDailyChallenge();
  } catch (error) { button.disabled = false; showError(error.message); }
}

function activateRoute() {
  if (location.pathname === "/flashcards") { $("startView").hidden = true; $("flashcardsView").hidden = false; loadFlashcards(); }
  else if (location.pathname === "/progress") { $("startView").hidden = true; $("progressView").hidden = false; loadProgress(); }
  else if (location.pathname === "/challenge") { $("startView").hidden = true; $("challengeView").hidden = false; loadDailyChallenge(); }
}

async function init() {
  try { state.config = await api("/config"); renderChoices(); } catch (error) { showError("Could not load the app: " + error.message); return; }
  loadMascotTheme(); setMascotMood("intermediate");
  $("languageSelect").addEventListener("change", (event) => { state.choice.language = event.target.value; updateStartEnabled(); });
  $("levelSelector").addEventListener("change", (event) => { state.choice.level = event.target.value; setMascotMood(event.target.value); updateStartEnabled(); });
  document.querySelectorAll("input[name=mascotTheme]").forEach((input) => input.addEventListener("change", (event) => applyMascotTheme(event.target.value)));
  $("startButton").addEventListener("click", startSession); $("coachVoiceButton").addEventListener("click", () => setCoachVoice($("remoteAudio").muted));
  $("coachVolume").addEventListener("input", (event) => { $("remoteAudio").volume = Number(event.target.value); });
  $("recordButton").addEventListener("click", () => setRecording(!state.isRecording)); $("stopButton").addEventListener("click", stopSession); $("newSessionButton").addEventListener("click", resetToStart);
  $("flashLanguage").addEventListener("change", loadFlashcards); $("flashLevel").addEventListener("change", loadFlashcards);
  $("challengeLanguage").addEventListener("change", loadDailyChallenge); $("challengeLevel").addEventListener("change", loadDailyChallenge); $("completeChallengeButton").addEventListener("click", completeDailyChallenge);
  activateRoute(); startMascotAnimation();
}

init();
