const state = {
  sid: null,
  recording: false,
  mediaRecorder: null,
  chunks: [],
  busy: false,
  ended: false,
  settings: null,
};

const JOURS = ["dimanche", "lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi"];
const dateFmt = new Intl.DateTimeFormat("fr-FR", { weekday: "long", day: "numeric", month: "long", year: "numeric" });

const ISSUE_LABELS = {
  rdv: ["Rendez-vous", "tag-ok"],
  message: ["Message", "tag-ok"],
  question: ["Question", "tag-info"],
  transfert: ["Transfert", "tag-info"],
  termine: ["Terminé", "tag-info"],
  en_cours: ["En cours", "tag-warn"],
  inconnu: ["Inconnu", "tag-info"],
};

function $(id) { return document.getElementById(id); }

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

function toast(msg, ms = 3200) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => el.classList.add("hidden"), ms);
}

async function api(path, opts = {}) {
  const headers = new Headers(opts.headers || {});
  const apiKey = sessionStorage.getItem("adminApiKey");
  if (apiKey) headers.set("X-API-Key", apiKey);
  const res = await fetch(path, { ...opts, headers });
  if (res.status === 401) {
    const key = window.prompt("Clé d'administration");
    if (key) {
      sessionStorage.setItem("adminApiKey", key);
      headers.set("X-API-Key", key);
      const retried = await fetch(path, { ...opts, headers });
      if (!retried.ok) throw new Error(retried.statusText);
      return retried.json();
    }
  }
  if (!res.ok) {
    let detail = res.statusText;
    try { const j = await res.json(); detail = j.detail || detail; } catch (e) { /* ignore */ }
    throw new Error(detail);
  }
  return res.json();
}

async function downloadCsv(path, filename) {
  const headers = new Headers();
  let apiKey = sessionStorage.getItem("adminApiKey");
  let res;
  if (apiKey) headers.set("X-API-Key", apiKey);
  res = await fetch(path, { headers });
  if (res.status === 401) {
    const key = window.prompt("Clé d'administration");
    if (!key) throw new Error("Export annulé");
    sessionStorage.setItem("adminApiKey", key);
    headers.set("X-API-Key", key);
    res = await fetch(path, { headers });
  }
  if (!res.ok) throw new Error("Export impossible");
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

function frDate(iso) {
  try { return dateFmt.format(new Date(iso + "T12:00:00")); } catch (e) { return iso; }
}

function setBadge(id, n) {
  const el = $(id);
  if (n > 0) { el.textContent = n; el.classList.remove("hidden"); }
  else el.classList.add("hidden");
}

function switchTab(name) {
  document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  document.querySelectorAll(".tab").forEach((s) => s.classList.toggle("active", s.id === "tab-" + name));
  if (name === "appointments") loadAppointments();
  if (name === "messages") loadMessages();
  if (name === "calls") loadCalls();
  if (name === "settings") loadSettingsForm();
}

/* ---------- Appel de test ---------- */

function clearChat() { $("chat").innerHTML = ""; }

function playAudio(src) {
  const list = Array.isArray(src) ? src.filter(Boolean) : (src ? [src] : []);
  if (!list.length) return;
  let i = 0;
  const next = () => {
    if (i >= list.length) return;
    const a = new Audio(list[i++]);
    a.onended = next;
    try { a.play().catch(() => {}); } catch (e) { /* ignore */ }
  };
  next();
}

function addBubble(role, text, opts = {}) {
  const chat = $("chat");
  const div = document.createElement("div");
  div.className = "bubble " + role + (opts.pending ? " pending" : "");
  if (opts.id) div.id = opts.id;
  div.textContent = text;
  if (opts.audio) {
    const b = document.createElement("button");
    b.className = "replay";
    b.textContent = "🔊 Réécouter";
    b.addEventListener("click", () => playAudio(opts.audio));
    div.appendChild(b);
  }
  chat.appendChild(div);
  chat.scrollTop = chat.scrollHeight;
  if (opts.audio) playAudio(opts.audio);
  return div;
}

function showTyping(label) {
  removeTyping();
  addBubble("assistant", label, { pending: true, id: "typing" });
}

function removeTyping() {
  const t = $("typing");
  if (t) t.remove();
}

function syncComposer() {
  const off = state.busy || !state.sid || state.ended;
  $("btn-talk").disabled = off;
  $("txt-input").disabled = off;
  $("btn-send").disabled = off;
}

function setBusy(v) {
  state.busy = v;
  syncComposer();
}

function updateMicButton() {
  const b = $("btn-talk");
  b.classList.toggle("recording", state.recording);
  b.textContent = state.recording ? "⏹️ Arrêter et envoyer" : "🎤 Parler";
}

function handleAgentResponse(data) {
  const parts = (data.audio_parts && data.audio_parts.length) ? data.audio_parts : data.audio;
  if (data.reply) addBubble("assistant", data.reply, { audio: parts });
  if (data.ended) {
    state.ended = true;
    $("btn-hangup").textContent = "Fermer l'appel";
    toast("Appel terminé. Conversation enregistrée.");
    syncComposer();
    loadCalls();
  }
  loadAppointments();
  loadMessages();
}

async function startCall(exampleText) {
  try {
    $("btn-start").disabled = true;
    const res = await api("/api/session", { method: "POST" });
    state.sid = res.session_id;
    state.ended = false;
    state.recording = false;
    updateMicButton();
    clearChat();
    $("start-panel").classList.add("hidden");
    $("call-panel").classList.remove("hidden");
    $("btn-hangup").textContent = "Raccrocher";
    addBubble("assistant", res.greeting, { audio: (res.audio_parts && res.audio_parts.length) ? res.audio_parts : res.audio });
    syncComposer();
    $("txt-input").focus();
    if (exampleText) {
      setTimeout(() => sendText(exampleText), 600);
    }
  } catch (e) {
    toast("Impossible de démarrer : " + e.message, 5000);
  } finally {
    $("btn-start").disabled = false;
  }
}

async function hangup() {
  if (!state.sid) return;
  if (state.recording && state.mediaRecorder && state.mediaRecorder.state !== "inactive") {
    try { state.mediaRecorder.stop(); } catch (e) { /* ignore */ }
  }
  try {
    await api("/api/end", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: state.sid }),
    });
  } catch (e) { /* ignore */ }
  state.sid = null;
  state.ended = false;
  state.recording = false;
  state.busy = false;
  removeTyping();
  clearChat();
  $("call-panel").classList.add("hidden");
  $("start-panel").classList.remove("hidden");
  $("btn-hangup").textContent = "Raccrocher";
  updateMicButton();
  syncComposer();
  loadCalls();
  loadAppointments();
  loadMessages();
}

async function sendText(text) {
  text = (text || "").trim();
  if (!text || !state.sid || state.busy || state.ended) return;
  setBusy(true);
  addBubble("user", text);
  showTyping("L'assistante réfléchit…");
  try {
    const data = await api("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: state.sid, text }),
    });
    removeTyping();
    handleAgentResponse(data);
  } catch (e) {
    removeTyping();
    toast("Erreur : " + e.message, 5000);
  } finally {
    setBusy(false);
  }
}

async function sendAudio(blob) {
  if (!state.sid || state.busy) return;
  setBusy(true);
  showTyping("Transcription de votre message…");
  try {
    const fd = new FormData();
    fd.append("session_id", state.sid);
    const type = blob.type || "";
    const ext = type.includes("mp4") ? "m4a" : type.includes("ogg") ? "ogg" : "webm";
    fd.append("file", blob, "audio." + ext);
    const res = await fetch("/api/voice", { method: "POST", body: fd });
    if (!res.ok) {
      let detail = res.statusText;
      try { detail = (await res.json()).detail || detail; } catch (e) { /* ignore */ }
      throw new Error(detail);
    }
    const data = await res.json();
    removeTyping();
    addBubble("user", data.transcript || "(je n'ai pas compris l'audio)");
    handleAgentResponse(data);
  } catch (e) {
    removeTyping();
    toast("Erreur : " + e.message, 5000);
  } finally {
    setBusy(false);
    updateMicButton();
  }
}

async function toggleTalk() {
  if (state.busy || !state.sid || state.ended) return;
  if (state.recording) {
    if (state.mediaRecorder && state.mediaRecorder.state !== "inactive") state.mediaRecorder.stop();
    return;
  }
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
  } catch (e) {
    toast("Impossible d'accéder au micro. Vérifiez l'autorisation du navigateur.", 4500);
    return;
  }
  const types = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"];
  const mime = (window.MediaRecorder && types.find((t) => MediaRecorder.isTypeSupported(t))) || "";
  let rec;
  try {
    rec = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
  } catch (e) {
    stream.getTracks().forEach((t) => t.stop());
    toast("L'enregistrement audio n'est pas supporté par ce navigateur.", 4500);
    return;
  }
  state.chunks = [];
  state.mediaRecorder = rec;
  rec.ondataavailable = (e) => { if (e.data && e.data.size > 0) state.chunks.push(e.data); };
  rec.onstop = () => {
    stream.getTracks().forEach((t) => t.stop());
    state.recording = false;
    updateMicButton();
    const blob = new Blob(state.chunks, { type: rec.mimeType || mime || "audio/webm" });
    if (blob.size < 1200) {
      toast("Enregistrement trop court, réessayez.");
      return;
    }
    sendAudio(blob);
  };
  rec.start();
  state.recording = true;
  updateMicButton();
}

/* ---------- Rendez-vous ---------- */

async function loadAppointments() {
  try {
    const list = await api("/api/appointments");
    const tbody = document.querySelector("#appt-table tbody");
    tbody.innerHTML = "";
    $("appt-empty").classList.toggle("hidden", list.length > 0);
    $("appt-table").classList.toggle("hidden", list.length === 0);
    for (const a of list) {
      const tr = document.createElement("tr");
      tr.innerHTML =
        `<td>${esc(frDate(a.date))}</td>` +
        `<td>${esc(a.heure)}</td>` +
        `<td>${esc(a.nom)}</td>` +
        `<td>${esc(a.telephone || "—")}</td>` +
        `<td>${esc(a.service)}</td>` +
        `<td><button class="btn btn-danger" data-id="${a.id}">Annuler</button></td>`;
      tbody.appendChild(tr);
    }
    tbody.querySelectorAll("button[data-id]").forEach((b) => {
      b.addEventListener("click", async () => {
        if (!confirm("Annuler ce rendez-vous ?")) return;
        try {
          await api("/api/appointments/" + b.dataset.id, { method: "DELETE" });
          toast("Rendez-vous annulé.");
          loadAppointments();
        } catch (e) { toast("Erreur : " + e.message, 4500); }
      });
    });
    setBadge("badge-appt", list.length);
  } catch (e) { /* ignore */ }
}

/* ---------- Messages ---------- */

async function loadMessages() {
  try {
    const list = await api("/api/messages");
    const wrap = $("msg-list");
    wrap.innerHTML = "";
    $("msg-empty").classList.toggle("hidden", list.length > 0);
    for (const m of list) {
      const div = document.createElement("div");
      div.className = "msg-item" + (m.traite ? " done" : "");
      const when = (m.created_at || "").replace("T", " ").slice(0, 16);
      div.innerHTML =
        `<div class="body"><div class="head">${esc(m.nom || "Anonyme")} ` +
        (m.traite ? `<span class="tag tag-ok">Traité</span>` : `<span class="tag tag-warn">Nouveau</span>`) +
        `</div><div class="muted small">${esc(m.telephone || "Sans numéro")} · ${esc(when)}</div>` +
        `<div class="contenu">${esc(m.contenu)}</div></div>` +
        `<div>${m.traite ? "" : `<button class="btn" data-id="${m.id}">Marquer traité</button>`}</div>`;
      wrap.appendChild(div);
    }
    wrap.querySelectorAll("button[data-id]").forEach((b) => {
      b.addEventListener("click", async () => {
        try {
          await api("/api/messages/" + b.dataset.id + "/done", { method: "POST" });
          loadMessages();
        } catch (e) { toast("Erreur : " + e.message, 4500); }
      });
    });
    setBadge("badge-msg", list.filter((m) => !m.traite).length);
  } catch (e) { /* ignore */ }
}

/* ---------- Historique des appels ---------- */

async function loadCalls() {
  try {
    const list = await api("/api/calls");
    const wrap = $("calls-list");
    wrap.innerHTML = "";
    $("calls-empty").classList.toggle("hidden", list.length > 0);
    for (const c of list) {
      const lab = ISSUE_LABELS[c.issue] || [c.issue || "—", "tag-info"];
      const lines = (c.transcript || [])
        .map((t) => `<div class="tline"><b>${t.role === "user" ? "Client" : "Assistante"}</b>${esc(t.text)}</div>`)
        .join("");
      const div = document.createElement("div");
      div.className = "call-item";
      div.innerHTML =
        `<div class="top"><div><strong>Appel n°${c.id}</strong> ` +
        `<span class="muted small">${esc(c.debut || "")}${c.fin ? " → " + esc(c.fin) : ""}</span></div>` +
        `<span class="tag ${lab[1]}">${esc(lab[0])}</span></div>` +
        `<div class="resume">${esc(c.resume || "—")}</div>` +
        `<details><summary>Voir la conversation (${(c.transcript || []).length} messages)</summary>` +
        `<div class="transcript">${lines || '<span class="muted">Aucun échange.</span>'}</div></details>`;
      wrap.appendChild(div);
    }
  } catch (e) { /* ignore */ }
}

/* ---------- Paramètres ---------- */

async function loadSettings() {
  const s = await api("/api/settings");
  state.settings = s;
  $("business-name").textContent = s.nom || "Assistante Vocale";
  $("business-sub").textContent = (s.activite || "Standard IA") + " · 100 % local et gratuit";
  return s;
}

async function loadSettingsForm() {
  const s = await loadSettings();
  const f = $("settings-form");
  for (const k of ["nom", "activite", "adresse", "telephone", "services", "informations", "duree_rdv"]) {
    f.elements[k].value = s[k] ?? "";
  }
  const grid = $("hours-grid");
  grid.innerHTML = "";
  for (const key of ["1", "2", "3", "4", "5", "6", "0"]) {
    const lab = document.createElement("label");
    lab.textContent = JOURS[Number(key)];
    const inp = document.createElement("input");
    inp.type = "text";
    inp.dataset.day = key;
    inp.placeholder = "09:00-12:00, 14:00-18:00";
    inp.value = (s.horaires[key] || []).join(", ");
    grid.appendChild(lab);
    grid.appendChild(inp);
  }
}

async function saveSettings(ev) {
  ev.preventDefault();
  const f = $("settings-form");
  const horaires = {};
  f.querySelectorAll("#hours-grid input").forEach((inp) => {
    horaires[inp.dataset.day] = inp.value.split(",").map((x) => x.trim()).filter(Boolean);
  });
  const payload = {
    nom: f.elements.nom.value.trim(),
    activite: f.elements.activite.value.trim(),
    adresse: f.elements.adresse.value.trim(),
    telephone: f.elements.telephone.value.trim(),
    services: f.elements.services.value.trim(),
    informations: f.elements.informations.value,
    duree_rdv: parseInt(f.elements.duree_rdv.value || "30", 10) || 30,
    horaires,
  };
  try {
    const s = await api("/api/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    state.settings = s;
    $("business-name").textContent = s.nom || "Assistante Vocale";
    $("business-sub").textContent = (s.activite || "Standard IA") + " · 100 % local et gratuit";
    $("settings-saved").textContent = "Enregistré ✓";
    toast("Paramètres enregistrés.");
    setTimeout(() => { $("settings-saved").textContent = ""; }, 2500);
  } catch (e) {
    toast("Erreur : " + e.message, 5000);
  }
}

/* ---------- Santé et démarrage ---------- */

async function refreshHealth() {
  const pill = $("status");
  try {
    const h = await api("/api/health");
    if (h.llm_ready) {
      pill.textContent = "● IA prête";
      pill.className = "pill pill-ok";
    } else {
      pill.textContent = "● Modèle IA en cours de préparation…";
      pill.className = "pill pill-wait";
    }
    pill.title = "Modèle : " + h.model + " · Reconnaissance vocale : " + h.stt_model +
      (h.stt_ready ? " (prête)" : " (chargement…)");
  } catch (e) {
    pill.textContent = "● Serveur hors ligne";
    pill.className = "pill pill-err";
    pill.title = "";
  }
}

document.addEventListener("DOMContentLoaded", () => {
  const savedTheme = localStorage.getItem("theme");
  const prefersDark = window.matchMedia("(prefers-color-scheme: dark)").matches;
  const theme = savedTheme || (prefersDark ? "dark" : "light");
  document.documentElement.dataset.theme = theme;
  const themeToggle = $("theme-toggle");
  themeToggle.textContent = theme === "dark" ? "☀️" : "🌙";
  themeToggle.addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("theme", next);
    themeToggle.textContent = next === "dark" ? "☀️" : "🌙";
  });
  document.querySelectorAll(".tabs button").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });
  $("btn-start").addEventListener("click", () => startCall());
  $("btn-hangup").addEventListener("click", hangup);
  $("btn-talk").addEventListener("click", toggleTalk);
  $("btn-send").addEventListener("click", () => {
    const v = $("txt-input").value;
    $("txt-input").value = "";
    sendText(v);
  });
  $("txt-input").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      const v = $("txt-input").value;
      $("txt-input").value = "";
      sendText(v);
    }
  });
  document.querySelectorAll(".chip").forEach((c) => {
    c.addEventListener("click", () => startCall(c.dataset.example));
  });
  $("settings-form").addEventListener("submit", saveSettings);
  loadSettings().catch(() => {});
  refreshHealth();
  setInterval(refreshHealth, 7000);
  loadAppointments();
  loadMessages();
  syncComposer();
});
