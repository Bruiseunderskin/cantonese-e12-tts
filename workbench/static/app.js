const MAX_CHARS = 35;
const NOTE_KEY_PREFIX = "cantonese-sound-lab-note:";

const PRESETS = {
  greeting: "今日天氣好好，我哋一齊去海邊睇日落啦。",
  numbers: "而家三點九，我約咗阿明去旺角食飯。",
  switch: "我哋今晚去Causeway Bay睇戲，之後食個happy hour。",
  home: "唔該幫我熄晒客廳啲燈，再開埋睡房部冷氣。",
};

const state = {
  voices: [],
  selectedVoiceId: null,
  activeJob: null,
  currentTake: null,
  takes: [],
  pollTimer: null,
};

const elements = {
  voiceList: document.querySelector("#voice-list"),
  form: document.querySelector("#synthesis-form"),
  text: document.querySelector("#text-input"),
  charCount: document.querySelector("#char-count"),
  clearText: document.querySelector("#clear-text"),
  seed: document.querySelector("#seed-input"),
  rerollSeed: document.querySelector("#reroll-seed"),
  generate: document.querySelector("#generate-button"),
  cancel: document.querySelector("#cancel-button"),
  hint: document.querySelector("#form-hint"),
  runtimeStatus: document.querySelector("#runtime-status"),
  statusPill: document.querySelector("#job-status-pill"),
  emptyPlayer: document.querySelector("#empty-player"),
  activePlayer: document.querySelector("#active-player"),
  progressPanel: document.querySelector("#progress-panel"),
  progressTitle: document.querySelector("#progress-title"),
  progressDetail: document.querySelector("#progress-detail"),
  activeText: document.querySelector("#active-text"),
  audio: document.querySelector("#audio-player"),
  metadata: document.querySelector("#take-metadata"),
  download: document.querySelector("#download-link"),
  replay: document.querySelector("#replay-button"),
  note: document.querySelector("#listening-note-input"),
  flagRow: document.querySelector("#flag-row"),
  history: document.querySelector("#history-list"),
  toast: document.querySelector("#toast"),
};

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function characterCount(value) {
  return Array.from(value).length;
}

function selectedVoice() {
  return state.voices.find((voice) => voice.id === state.selectedVoiceId) ?? null;
}

function showToast(message, type = "info") {
  elements.toast.textContent = message;
  elements.toast.classList.toggle("error", type === "error");
  elements.toast.classList.add("show");
  window.clearTimeout(showToast.timer);
  showToast.timer = window.setTimeout(() => {
    elements.toast.classList.remove("show");
  }, 3600);
}

function updateTextState() {
  const count = characterCount(elements.text.value);
  elements.charCount.textContent = `${count} / ${MAX_CHARS}`;
  elements.charCount.classList.toggle("near-limit", count >= 30);
  const preset = Object.entries(PRESETS).find(([, text]) => text === elements.text.value);
  document.querySelectorAll(".phrase-chip").forEach((button) => {
    button.classList.toggle("active", button.dataset.preset === preset?.[0]);
  });
}

function renderVoices() {
  elements.voiceList.innerHTML = state.voices
    .map((voice) => {
      const selected = voice.id === state.selectedVoiceId;
      const roleLabel = voice.role === "teacher" ? "Teacher" : "Student";
      const symbol = voice.role === "teacher" ? "T" : "S";
      const badge = voice.available ? "Ready" : "Soon";
      const detail = voice.available ? voice.description : voice.reason || voice.description;
      return `
        <button
          class="voice-card ${escapeHtml(voice.role)}"
          type="button"
          role="radio"
          aria-checked="${selected}"
          data-voice="${escapeHtml(voice.id)}"
          ${voice.available ? "" : "disabled"}
          title="${escapeHtml(detail)}"
        >
          <span class="voice-symbol" aria-hidden="true">${symbol}</span>
          <span class="voice-main">
            <strong>${escapeHtml(voice.label)}</strong>
            <small>${escapeHtml(voice.model_label)} · ${escapeHtml(roleLabel)}</small>
            <p>${escapeHtml(detail)}</p>
          </span>
          <span class="voice-badge">${badge}</span>
        </button>
      `;
    })
    .join("");

  elements.voiceList.querySelectorAll(".voice-card:not(:disabled)").forEach((button) => {
    button.addEventListener("click", () => {
      state.selectedVoiceId = button.dataset.voice;
      renderVoices();
      updateGenerateState();
    });
  });
}

function updateGenerateState() {
  const voice = selectedVoice();
  const textLength = characterCount(elements.text.value.trim());
  const unavailable = !voice || !voice.available;
  const busy = Boolean(
    state.activeJob && ["queued", "running"].includes(state.activeJob.status),
  );
  elements.generate.disabled = unavailable || textLength === 0 || textLength > MAX_CHARS || busy;
  if (!voice) {
    elements.hint.textContent = "未找到可用 voice。";
  } else if (!voice.available) {
    elements.hint.textContent = voice.reason || "Voice 尚未可用。";
  } else if (!textLength) {
    elements.hint.textContent = "輸入文字後就可以生成。";
  } else if (textLength > MAX_CHARS) {
    elements.hint.textContent = `超出 ${MAX_CHARS} 字，請喺標點位置分句。`;
  } else {
    elements.hint.textContent =
      voice.role === "teacher"
        ? "第一次生成會載入模型，大約需要 7–15 秒。"
        : "Student 會用同一個 playback interface 試聽。";
  }
}

function setStatus(status, label) {
  elements.statusPill.className = `status-pill ${status}`;
  elements.statusPill.textContent = label;
}

function showProgress(job) {
  elements.emptyPlayer.hidden = true;
  elements.activePlayer.hidden = true;
  elements.progressPanel.hidden = false;
  elements.generate.disabled = true;
  elements.cancel.hidden = false;
  setStatus("running", job.status === "queued" ? "排隊中" : "生成中");
  const elapsed = Math.max(0, (job.elapsed_ms || 0) / 1000).toFixed(1);
  elements.progressTitle.textContent =
    job.status === "queued" ? "等候上一位 take" : "模型生成中";
  elements.progressDetail.textContent = `已用 ${elapsed} 秒 · 所有運算都留喺本機。`;
}

function showEmpty() {
  elements.progressPanel.hidden = true;
  elements.activePlayer.hidden = true;
  elements.emptyPlayer.hidden = false;
  elements.cancel.hidden = true;
  setStatus("idle", "待命");
  updateGenerateState();
}

function saveNote(takeId, patch = {}) {
  const current = loadNote(takeId);
  const next = { ...current, ...patch };
  localStorage.setItem(NOTE_KEY_PREFIX + takeId, JSON.stringify(next));
  return next;
}

function loadNote(takeId) {
  try {
    const value = JSON.parse(localStorage.getItem(NOTE_KEY_PREFIX + takeId) || "{}");
    return {
      note: typeof value.note === "string" ? value.note : "",
      flags: Array.isArray(value.flags) ? value.flags : [],
    };
  } catch {
    return { note: "", flags: [] };
  }
}

function applyNote(takeId) {
  const note = loadNote(takeId);
  elements.note.value = note.note;
  elements.flagRow.querySelectorAll("button").forEach((button) => {
    button.classList.toggle("active", note.flags.includes(button.dataset.flag));
  });
}

function formatNumber(value, digits = 1) {
  return Number.isFinite(Number(value)) ? Number(value).toFixed(digits) : "—";
}

function showTake(job) {
  if (!job?.audio_url) return;
  state.currentTake = job;
  elements.progressPanel.hidden = true;
  elements.emptyPlayer.hidden = true;
  elements.activePlayer.hidden = false;
  elements.cancel.hidden = true;
  elements.activeText.textContent = job.text;
  elements.audio.src = `${job.audio_url}?take=${encodeURIComponent(job.id)}`;
  elements.audio.load();
  elements.download.href = job.audio_url;
  elements.download.download = job.download_name || `cantonese-${job.id}.flac`;

  const voice = state.voices.find((item) => item.id === job.voice_id);
  const result = job.result || {};
  const chips = [
    voice?.model_label || job.voice_id,
    result.audio_seconds != null ? `${formatNumber(result.audio_seconds, 2)} s audio` : null,
    result.compute_ms != null ? `${formatNumber(result.compute_ms / 1000, 2)} s compute` : null,
    result.rtf != null ? `RTF ${formatNumber(result.rtf, 2)}` : null,
    `seed ${job.seed}`,
    result.engine || null,
  ].filter(Boolean);
  elements.metadata.innerHTML = chips
    .map((chip) => `<span class="meta-chip">${escapeHtml(chip)}</span>`)
    .join("");
  applyNote(job.id);
  setStatus("done", "已生成");
  renderHistory();
  updateGenerateState();
}

function renderHistory() {
  if (!state.takes.length) {
    elements.history.innerHTML = `
      <div class="history-empty">
        <span>未有任何 take</span>
        <p>生成第一句之後，可以喺度重播、下載同記低問題。</p>
      </div>
    `;
    return;
  }
  elements.history.innerHTML = state.takes
    .map((job) => {
      const selected = state.currentTake?.id === job.id;
      const result = job.result || {};
      const voice = state.voices.find((item) => item.id === job.voice_id);
      const selectedLabel = voice?.role === "teacher" ? "Teacher" : voice?.role === "student" ? "Student" : job.voice_id;
      const detail = [
        selectedLabel,
        result.audio_seconds != null ? `${formatNumber(result.audio_seconds, 2)} s` : null,
        result.rtf != null ? `RTF ${formatNumber(result.rtf, 2)}` : null,
      ]
        .filter(Boolean)
        .join(" · ");
      return `
        <article class="history-item ${selected ? "selected" : ""}" data-job="${escapeHtml(job.id)}">
          <div>
            <h3>${escapeHtml(job.text)}</h3>
            <p>${escapeHtml(detail)}</p>
          </div>
          <button type="button" data-play="${escapeHtml(job.id)}">重播</button>
        </article>
      `;
    })
    .join("");
  elements.history.querySelectorAll(".history-item").forEach((item) => {
    item.addEventListener("click", () => {
      const job = state.takes.find((take) => take.id === item.dataset.job);
      if (!job) return;
      showTake(job);
      elements.audio.play().catch(() => {});
    });
  });
}

function rememberTake(job) {
  state.takes = [job, ...state.takes.filter((take) => take.id !== job.id)];
  renderHistory();
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  let payload;
  try {
    payload = await response.json();
  } catch {
    payload = {};
  }
  if (!response.ok) {
    throw new Error(payload.error || `Request failed (${response.status})`);
  }
  return payload;
}

function stopPolling() {
  window.clearTimeout(state.pollTimer);
  state.pollTimer = null;
}

async function pollJob(jobId) {
  try {
    const job = await api(`/api/jobs/${encodeURIComponent(jobId)}`);
    state.activeJob = job;
    if (job.status === "done") {
      stopPolling();
      elements.cancel.hidden = true;
      state.activeJob = null;
      rememberTake(job);
      showTake(job);
      elements.audio.play().catch(() => {});
      return;
    }
    if (job.status === "error") {
      stopPolling();
      elements.cancel.hidden = true;
      state.activeJob = null;
      setStatus("error", "失敗");
      showToast(job.error || "生成失敗", "error");
      elements.progressPanel.hidden = true;
      if (state.currentTake) {
        showTake(state.currentTake);
      } else {
        showEmpty();
      }
      return;
    }
    if (job.status === "cancelled") {
      stopPolling();
      elements.cancel.hidden = true;
      state.activeJob = null;
      showToast("已取消生成");
      if (state.currentTake) {
        showTake(state.currentTake);
      } else {
        showEmpty();
      }
      return;
    }
    showProgress(job);
    state.pollTimer = window.setTimeout(() => pollJob(jobId), 700);
  } catch (error) {
    stopPolling();
    state.activeJob = null;
    setStatus("error", "連線失敗");
    showToast(error.message || String(error), "error");
    elements.progressPanel.hidden = true;
    elements.cancel.hidden = true;
    updateGenerateState();
  }
}

async function submitSynthesis(event) {
  event.preventDefault();
  const voice = selectedVoice();
  const text = elements.text.value.trim();
  if (!voice?.available || !text || characterCount(text) > MAX_CHARS) return;

  const seed = Number.parseInt(elements.seed.value, 10);
  if (!Number.isSafeInteger(seed) || seed < 0) {
    showToast("Seed 必須係非負整數", "error");
    return;
  }
  elements.generate.disabled = true;
  elements.cancel.hidden = false;
  setStatus("running", "送出中");
  showProgress({ status: "queued", elapsed_ms: 0 });
  try {
    const job = await api("/api/synthesize", {
      method: "POST",
      body: JSON.stringify({ voice_id: voice.id, text, seed }),
    });
    state.activeJob = job;
    showProgress(job);
    stopPolling();
    state.pollTimer = window.setTimeout(() => pollJob(job.id), 450);
  } catch (error) {
    state.activeJob = null;
    elements.cancel.hidden = true;
    setStatus("error", "失敗");
    showToast(error.message || String(error), "error");
    elements.progressPanel.hidden = true;
    if (state.currentTake) showTake(state.currentTake);
    else showEmpty();
  }
}

async function cancelSynthesis() {
  if (!state.activeJob?.id) return;
  elements.cancel.disabled = true;
  try {
    await api(`/api/cancel/${encodeURIComponent(state.activeJob.id)}`, {
      method: "POST",
      body: "{}",
    });
  } catch (error) {
    showToast(error.message || String(error), "error");
  } finally {
    elements.cancel.disabled = false;
  }
}

function randomSeed() {
  const buffer = new Uint32Array(1);
  crypto.getRandomValues(buffer);
  return buffer[0] & 0x7fffffff;
}

function wireEvents() {
  elements.text.addEventListener("input", () => {
    updateTextState();
    updateGenerateState();
  });
  elements.clearText.addEventListener("click", () => {
    elements.text.value = "";
    elements.text.focus();
    updateTextState();
    updateGenerateState();
  });
  elements.form.addEventListener("submit", submitSynthesis);
  elements.cancel.addEventListener("click", cancelSynthesis);
  elements.rerollSeed.addEventListener("click", () => {
    elements.seed.value = String(randomSeed());
  });
  elements.replay.addEventListener("click", () => {
    elements.audio.currentTime = 0;
    elements.audio.play().catch(() => {});
  });
  document.querySelectorAll(".phrase-chip").forEach((button) => {
    button.addEventListener("click", () => {
      elements.text.value = PRESETS[button.dataset.preset] || "";
      updateTextState();
      updateGenerateState();
      elements.text.focus();
    });
  });
  elements.note.addEventListener("input", () => {
    if (state.currentTake) saveNote(state.currentTake.id, { note: elements.note.value });
  });
  elements.flagRow.querySelectorAll("button").forEach((button) => {
    button.addEventListener("click", () => {
      if (!state.currentTake) return;
      const current = loadNote(state.currentTake.id);
      const flags = new Set(current.flags);
      if (flags.has(button.dataset.flag)) flags.delete(button.dataset.flag);
      else flags.add(button.dataset.flag);
      saveNote(state.currentTake.id, { flags: [...flags] });
      applyNote(state.currentTake.id);
    });
  });
}

async function initialize() {
  wireEvents();
  updateTextState();
  updateGenerateState();
  try {
    const [models, jobs] = await Promise.all([api("/api/models"), api("/api/jobs")]);
    state.voices = models.voices || [];
    const preferred = state.voices.find((voice) => voice.available);
    state.selectedVoiceId = preferred?.id || null;
    const available = state.voices.some((voice) => voice.available);
    elements.runtimeStatus.innerHTML = available
      ? "<i></i> Ready"
      : "<i></i> Unavailable";
    elements.runtimeStatus.style.color = available ? "" : "#ffb1a0";
    renderVoices();
    state.takes = (jobs.jobs || []).filter((job) => job.status === "done");
    renderHistory();
    if (state.takes[0]) showTake(state.takes[0]);
    else showEmpty();
  } catch (error) {
    elements.runtimeStatus.textContent = "Offline";
    showToast(`Cannot reach local server: ${error.message || error}`, "error");
  }
}

initialize();
