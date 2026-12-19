const state = {
  theme: "light",
  version: "3.0.2",
  macro: { name: "Untitled Macro", path: "", events: [] },
  presets: [],
  opRunning: false,
  rowSelectMode: false,
  selectedRows: new Set(),
  dataset: { name: "No dataset loaded", total: 0, done: 0, pending: 0, headers: [], rows: [] },
  profiles: [],
  logs: [],
  recording: false,
  playing: false,
  filterText: "",
  libSearch: "",
  pendingUpdate: null,
  updateDownloading: false,
};

const api = () => window.pywebview && window.pywebview.api;

const ICON_MACRO = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"></polygon></svg>`;
const ICON_CSV = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><line x1="8" y1="13" x2="16" y2="13"></line><line x1="8" y1="17" x2="16" y2="17"></line></svg>`;
const ICON_GOOGLE = `<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M21.35 11.1h-9.17v2.73h6.51c-.33 3.81-3.5 5.44-6.5 5.44C8.36 19.27 5 16.25 5 12c0-4.1 3.2-7.27 7.2-7.27 3.09 0 4.9 1.97 4.9 1.97L19 4.72S16.56 2 12.1 2C6.42 2 2.03 6.8 2.03 12c0 5.05 4.13 10 10.22 10 5.35 0 9.25-3.67 9.25-9.09 0-1.15-.15-1.81-.15-1.81z"></path></svg>`;

function triggerLoadedCircleAnim(el) {
  if (!el) return;
  el.classList.remove("loaded-animate");
  void el.offsetWidth;
  el.classList.add("loaded-animate");
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(window.__toastTimer);
  window.__toastTimer = setTimeout(() => el.classList.remove("show"), 2400);
}

function showCopyPopup(value) {
  const popup = document.getElementById("copyPopup");
  const textEl = document.getElementById("copyPopupText");
  if (!popup || !textEl) return;
  const preview = value.length > 48 ? `${value.slice(0, 45)}...` : value;
  textEl.textContent = `Copied: ${preview}`;
  popup.classList.add("show");
  clearTimeout(window.__copyPopupTimer);
  window.__copyPopupTimer = setTimeout(() => popup.classList.remove("show"), 1800);
}

async function copyTextToClipboard(text) {
  if (!text) return false;
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch (e) {}
  try {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(ta);
    return ok;
  } catch (e) {
    return false;
  }
}

function setStartBtnRunning(running) {
  const btn = document.getElementById("btnStartOp");
  if (!btn) return;
  const lbl = btn.querySelector(".btn-label");
  btn.classList.toggle("is-running", !!running);
  if (lbl) lbl.textContent = running ? "Running..." : "Start";
}

function setTheme(mode) {
  state.theme = mode === "dark" ? "dark" : "light";
  document.documentElement.setAttribute("data-theme", state.theme);
  document.getElementById("themeIconSun").classList.toggle("hidden", state.theme === "dark");
  document.getElementById("themeIconMoon").classList.toggle("hidden", state.theme !== "dark");
}

async function animateThemeChange(mode, originEl) {
  const next = mode === "dark" ? "dark" : "light";
  if (state.theme === next) return;

  const rect = originEl?.getBoundingClientRect?.();
  const x = rect ? rect.left + rect.width / 2 : window.innerWidth - 36;
  const y = rect ? rect.top + rect.height / 2 : 28;
  const endRadius = Math.hypot(
    Math.max(x, window.innerWidth - x),
    Math.max(y, window.innerHeight - y)
  );

  if (typeof document.startViewTransition === "function") {
    try {
      const transition = document.startViewTransition(() => {
        setTheme(next);
      });
      await transition.ready;
      document.documentElement.animate(
        {
          clipPath: [
            `circle(0px at ${x}px ${y}px)`,
            `circle(${endRadius}px at ${x}px ${y}px)`,
          ],
        },
        {
          duration: 520,
          easing: "cubic-bezier(0.22, 1, 0.36, 1)",
          pseudoElement: "::view-transition-new(root)",
        }
      );
      await transition.finished;
      return;
    } catch (_) {
      // Fall through to ripple fallback if view transition is interrupted
    }
  }

  const ripple = document.createElement("div");
  ripple.className = "theme-ripple-fallback";
  ripple.style.left = `${x}px`;
  ripple.style.top = `${y}px`;
  ripple.style.width = `${endRadius * 2}px`;
  ripple.style.height = `${endRadius * 2}px`;
  ripple.style.background = next === "dark" ? "#0D0F14" : "#ECEEF2";
  document.body.appendChild(ripple);
  void ripple.offsetWidth;
  ripple.style.transform = "translate(-50%, -50%) scale(1)";
  setTimeout(() => setTheme(next), 220);
  setTimeout(() => {
    ripple.style.opacity = "0";
    setTimeout(() => ripple.remove(), 260);
  }, 480);
}

function switchView(viewId, titleText) {
  document.querySelectorAll(".rail-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.view === viewId);
  });
  document.querySelectorAll(".view").forEach((v) => {
    v.classList.toggle("active", v.id === `view-${viewId}`);
  });
  const titleEl = document.getElementById("pageTitle");
  titleEl.style.animation = "none";
  void titleEl.offsetWidth;
  titleEl.textContent = titleText;
  titleEl.style.animation = "";
}

function renderWorkloadChart() {
  const days = ["M", "T", "W", "T", "F", "S", "S"];
  const vals = [36, 62, 48, 86, 54, 70, 44];
  const container = document.getElementById("workloadChart");
  container.innerHTML = "";
  const todayIdx = (new Date().getDay() + 6) % 7;

  days.forEach((d, idx) => {
    const col = document.createElement("div");
    col.className = `dot-col ${idx === todayIdx ? "peak" : ""}`;
    col.innerHTML = `
      <div class="dot-track" style="height: ${vals[idx]}%">
        <span class="dot-cap"></span>
      </div>
      <span class="dot-day">${d}</span>
    `;
    container.appendChild(col);
  });
}

function animateCountText(el, targetVal, bumpClass = "rc-bump") {
  if (!el) return false;
  const next = Number(targetVal) || 0;
  if (el.dataset.val === undefined) {
    el.dataset.val = String(next);
    el.textContent = String(next);
    return false;
  }
  const prev = Number(el.dataset.val);
  if (prev === next) return false;
  el.dataset.val = String(next);

  el.classList.remove(bumpClass);
  void el.offsetWidth;
  el.classList.add(bumpClass);

  if (el._countRaf) cancelAnimationFrame(el._countRaf);
  const diff = Math.abs(next - prev);
  if (diff <= 1) {
    el.textContent = String(next);
    return true;
  }
  const duration = Math.min(420, 180 + diff * 18);
  const start = performance.now();
  const step = (now) => {
    const t = Math.min(1, (now - start) / duration);
    const eased = 1 - Math.pow(1 - t, 3);
    el.textContent = String(Math.round(prev + (next - prev) * eased));
    if (t < 1) {
      el._countRaf = requestAnimationFrame(step);
    } else {
      el.textContent = String(next);
      el._countRaf = null;
    }
  };
  el._countRaf = requestAnimationFrame(step);
  return true;
}

function renderGauges() {
  const { total, done, pending, name } = state.dataset;
  const pct = total > 0 ? Math.round((done / total) * 100) : 0;
  const pendPct = total > 0 ? Math.round((pending / total) * 100) : 0;
  const circ = 251.2;

  document.getElementById("studioDatasetName").textContent = name || "No dataset loaded";
  document.getElementById("datasetPillText").textContent =
    total > 0 ? `${done}/${total} rows` : "No dataset";

  document.getElementById("gaugeDoneArc").style.strokeDashoffset = circ - (circ * pct) / 100;
  document.getElementById("gaugePendArc").style.strokeDashoffset = circ - (circ * pendPct) / 100;
  document.getElementById("gaugeDonePct").textContent = `${pct}%`;
  document.getElementById("gaugeDoneSub").textContent = `${done} / ${total} rows`;
  document.getElementById("gaugePendVal").textContent = String(pending);

  const railDone = document.getElementById("railDoneCount");
  const railLeft = document.getElementById("railLeftCount");
  const railCard = document.getElementById("railCountCard");
  const doneChanged = animateCountText(railDone, done);
  const leftChanged = animateCountText(railLeft, pending);
  if (railCard) {
    railCard.setAttribute("data-tip", `Completed: ${done} • Left: ${pending}`);
    if (doneChanged || leftChanged) {
      railCard.classList.remove("rc-pulse");
      void railCard.offsetWidth;
      railCard.classList.add("rc-pulse");
    }
  }
}

function renderStudio() {
  document.getElementById("todayLabel").textContent =
    "Today • " + new Date().toLocaleDateString(undefined, { month: "short", day: "numeric" });
  document.getElementById("studioMacroName").textContent = state.macro.name || "Untitled Macro";
  document.getElementById("studioStepCount").textContent = String(state.macro.events.length);
  const opsMacroBtn = document.getElementById("btnOpsLoadMacro");
  if (opsMacroBtn) {
    const macroField = opsMacroBtn.closest(".ops-field");
    if (state.macro.path) {
      const mName = state.macro.name || "Macro";
      const steps = Number(state.macro.steps || 1);
      const enabledCount = Array.isArray(state.macro.enabled_steps) && state.macro.enabled_steps.length
        ? state.macro.enabled_steps.length
        : steps;
      const stepLabel = steps > 1 && enabledCount < steps
        ? ` (${enabledCount}/${steps} Steps)`
        : (steps > 1 ? ` (${steps} Steps)` : "");
      opsMacroBtn.classList.add("is-loaded-circle");
      macroField?.classList.add("is-loaded");
      opsMacroBtn.innerHTML = ICON_MACRO;
      opsMacroBtn.title = `${mName}${stepLabel}`;
      opsMacroBtn.setAttribute("aria-label", `${mName}${stepLabel}`);
    } else {
      opsMacroBtn.classList.remove("is-loaded-circle", "loaded-animate");
      macroField?.classList.remove("is-loaded");
      opsMacroBtn.textContent = "Import .shj";
      opsMacroBtn.title = "Import a .shj macro file or configure steps";
      opsMacroBtn.removeAttribute("aria-label");
    }
  }
  const opsCsvBtn = document.getElementById("btnLoadDataset");
  const isGSheet = state.dataset?.source_type === "gsheets";
  if (opsCsvBtn) {
    const dsField = opsCsvBtn.closest(".ops-field");
    if (state.dataset.path) {
      opsCsvBtn.classList.add("is-loaded-circle");
      dsField?.classList.add("is-loaded");
      opsCsvBtn.innerHTML = isGSheet ? ICON_GOOGLE : ICON_CSV;
      const dsTip = `${state.dataset.name} (${state.dataset.total || 0} rows)`;
      opsCsvBtn.title = dsTip;
      opsCsvBtn.setAttribute("aria-label", dsTip);
    } else {
      opsCsvBtn.classList.remove("is-loaded-circle", "loaded-animate");
      dsField?.classList.remove("is-loaded");
      opsCsvBtn.textContent = "Import CSV";
      opsCsvBtn.title = "Import CSV or Excel dataset";
      opsCsvBtn.removeAttribute("aria-label");
    }
  }
  const btnRefreshGS = document.getElementById("btnOpsRefreshGSheet");
  if (btnRefreshGS) btnRefreshGS.style.display = isGSheet ? "inline-flex" : "none";
  const gsBadge = document.getElementById("gsStatusBadge");
  if (gsBadge) gsBadge.textContent = isGSheet ? "Synced" : "Not Connected";

  const grid = document.getElementById("profilesGrid");
  const countEl = document.getElementById("profilesCount");
  countEl.textContent = `${state.profiles.length} profiles`;
  grid.innerHTML = "";

  if (!state.profiles.length) {
    grid.innerHTML = `<div style="grid-column:1/-1;color:var(--text-muted);font-size:12px;">No .shj profiles found in Ballot Config/</div>`;
    return;
  }

  state.profiles.forEach((p) => {
    const item = document.createElement("div");
    item.className = "profile-item";
    item.innerHTML = `
      <span class="profile-name" title="${p.name}">${p.name}</span>
      <button class="mini-btn">Load</button>
    `;
    item.querySelector("button").addEventListener("click", async () => {
      const res = await api().load_macro_path(p.path);
      if (res?.ok) {
        state.macro = res.macro;
        if (Array.isArray(res.presets)) state.presets = res.presets;
        renderAll();
        showToast(res.live_switched ? `Switched live preset: ${res.macro.name}` : `Loaded ${res.macro.name}`);
      }
    });
    grid.appendChild(item);
  });
}

function renderPresets() {
  const countEl = document.getElementById("opsPresetCount");
  const listEl = document.getElementById("opsPresetChips");
  const hintEl = document.getElementById("shjPresetsLiveHint");
  if (!listEl || !countEl) return;
  const presets = Array.isArray(state.presets) ? state.presets : [];
  countEl.textContent = String(presets.length);
  if (hintEl) {
    hintEl.textContent = state.opRunning
      ? "Live switching active — click a preset to apply immediately"
      : "Select a preset to activate in workspace";
  }

  if (!presets.length) {
    listEl.innerHTML = `<div class="shj-steps-empty"><p>No presets imported yet. Import one or more <code>.shj</code> files.</p></div>`;
    return;
  }

  listEl.innerHTML = "";
  presets.forEach((p) => {
    const row = document.createElement("div");
    row.className = `shj-preset-row${p.active ? " active" : ""}`;
    const steps = Number(p.steps || 1);
    const enabledCount = Array.isArray(p.enabled_steps) && p.enabled_steps.length ? p.enabled_steps.length : steps;
    const stepText = steps > 1 ? `${enabledCount}/${steps} steps` : "1 step";
    const actionText = `${p.action_count || 0} action${p.action_count === 1 ? "" : "s"}`;
    const activeBadge = p.active
      ? `<span class="soft-badge shj-preset-active-badge">${state.opRunning ? '<span class="preset-live-dot"></span>LIVE' : "ACTIVE"}</span>`
      : "";
    row.innerHTML = `
      <button type="button" class="shj-preset-select" title="${escapeHtml(p.filename || p.name)}">
        <div class="shj-preset-body">
          <div class="shj-step-top">
            <span class="shj-step-title">${escapeHtml(p.name)}</span>
            <div class="shj-step-badges">
              ${activeBadge}
              <span class="soft-badge">${stepText}</span>
              <span class="soft-badge">${actionText}</span>
            </div>
          </div>
          <div class="shj-step-summary">${escapeHtml(p.filename || p.path)}</div>
        </div>
      </button>
      <button type="button" class="shj-preset-remove" title="Remove preset from workspace" aria-label="Remove ${escapeHtml(p.name)}">×</button>
    `;
    row.querySelector(".shj-preset-select").addEventListener("click", async () => {
      if (p.active) return;
      const res = await api().select_preset(p.path);
      if (res?.ok) {
        state.macro = res.macro;
        if (Array.isArray(res.presets)) state.presets = res.presets;
        renderAll();
        if (typeof window.__refreshShjStepsPanel === "function") {
          await window.__refreshShjStepsPanel();
        }
        triggerLoadedCircleAnim(document.getElementById("btnOpsLoadMacro"));
        showToast(res.live_switched ? `Switched live preset: ${res.macro.name}` : `Preset selected: ${res.macro.name}`);
      } else {
        showToast(res?.error || "Failed to switch preset");
      }
    });
    row.querySelector(".shj-preset-remove").addEventListener("click", async (e) => {
      e.stopPropagation();
      const res = await api().remove_preset(p.path);
      if (res?.ok) {
        if (Array.isArray(res.presets)) state.presets = res.presets;
        if (res.macro) state.macro = res.macro;
        renderAll();
        if (typeof window.__refreshShjStepsPanel === "function") {
          await window.__refreshShjStepsPanel();
        }
        showToast(`Removed preset: ${p.name}`);
      } else {
        showToast(res?.error || "Failed to remove preset");
      }
    });
    listEl.appendChild(row);
  });
}

function renderBuilder() {
  const filter = state.filterText.toLowerCase();
  const filtered = state.macro.events.filter(
    (ev) =>
      !filter ||
      ev.summary.toLowerCase().includes(filter) ||
      ev.type.toLowerCase().includes(filter)
  );
  document.getElementById("timelineCount").textContent = `${state.macro.events.length} actions`;

  const grid = document.getElementById("timelineGrid");
  grid.innerHTML = "";

  filtered.forEach((ev) => {
    const card = document.createElement("div");
    card.className = `step-card ${ev.enabled ? "" : "disabled"}`;
    card.innerHTML = `
      <div class="step-top">
        <span class="step-idx">#${ev.index + 1} • ${ev.type}</span>
        <span class="pill-tag ${ev.enabled ? "pill-success" : ""}">${ev.enabled ? "ON" : "OFF"}</span>
      </div>
      <div class="step-summary">${ev.summary}</div>
      <div class="step-foot">
        <span class="step-idx">${ev.delay_ms}ms</span>
        <div>
          <button class="mini-btn" data-act="toggle">${ev.enabled ? "Mute" : "Enable"}</button>
          <button class="mini-btn" data-act="up">↑</button>
          <button class="mini-btn" data-act="down">↓</button>
          <button class="mini-btn" data-act="del">✕</button>
        </div>
      </div>
    `;
    card.querySelectorAll("[data-act]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const act = btn.dataset.act;
        let res;
        if (act === "toggle") res = await api().toggle_event(ev.index);
        else if (act === "up") res = await api().move_event(ev.index, -1);
        else if (act === "down") res = await api().move_event(ev.index, 1);
        else if (act === "del") res = await api().delete_event(ev.index);
        if (res?.events) {
          state.macro.events = res.events;
          renderBuilder();
          renderStudio();
        }
      });
    });
    grid.appendChild(card);
  });

  const libList = document.getElementById("libraryList");
  libList.innerHTML = "";
  const libQ = state.libSearch.toLowerCase();
  state.profiles
    .filter((p) => !libQ || p.name.toLowerCase().includes(libQ))
    .forEach((p) => {
      const el = document.createElement("div");
      el.className = "lib-item";
      el.textContent = p.name;
      el.addEventListener("click", async () => {
        const res = await api().load_macro_path(p.path);
        if (res?.ok) {
          state.macro = res.macro;
          renderAll();
          showToast(`Loaded ${res.macro.name}`);
        }
      });
      libList.appendChild(el);
    });
}

function updateRowSelectionBar() {
  const wrap = document.getElementById("datasetSelectActions");
  const hint = document.getElementById("datasetSelectHint");
  const doneBtn = document.getElementById("btnMarkRowsDone");
  const clearBtn = document.getElementById("btnClearRowSelection");
  const count = state.selectedRows ? state.selectedRows.size : 0;
  const active = Boolean(state.rowSelectMode || count > 0);
  if (wrap) wrap.classList.toggle("hidden", !active);
  if (hint) hint.classList.toggle("hidden", !(state.rowSelectMode && count === 0));
  if (doneBtn) {
    doneBtn.classList.toggle("hidden", count === 0);
    doneBtn.textContent = `Mark Done (${count})`;
  }
  if (clearBtn) clearBtn.classList.toggle("hidden", !active);
}

function renderDatasetTable() {
  const thead = document.getElementById("datasetThead");
  const tbody = document.getElementById("datasetTbody");
  const { headers, rows } = state.dataset;
  const showSelect = Boolean(state.rowSelectMode || (state.selectedRows && state.selectedRows.size > 0));

  updateRowSelectionBar();

  if (!rows.length) {
    thead.innerHTML = "";
    tbody.innerHTML = `<tr><td style="color:var(--text-muted);padding:20px;">Load a CSV or Excel dataset to trace rows here.</td></tr>`;
    return;
  }

  const cols = headers.filter((h) => {
    const k = String(h || "").trim().toLowerCase();
    return k && k !== "status" && !k.startsWith("_");
  });
  const doneStatuses = new Set(["COMPLETE", "COMPLETED", "DONE", "CONFIRMED", "POLASH", "SUCCESS"]);
  const allSelected = rows.length > 0 && rows.every((r) => state.selectedRows.has(r.row));
  const selectTh = showSelect
    ? `<th class="col-select"><input type="checkbox" class="row-select-cb" id="cbSelectAllRows" title="Select all rows" ${allSelected ? "checked" : ""} /></th>`
    : "";
  thead.innerHTML = `<tr>${selectTh}<th>#</th><th>Status</th>${cols.map((c) => `<th>${c}</th>`).join("")}</tr>`;
  tbody.innerHTML = rows
    .map((r) => {
      const st = (r.status || "").trim().toUpperCase();
      const isDone = doneStatuses.has(st);
      const isFilling = !isDone && (Boolean(r.profile) || st === "IN PROGRESS");
      const isSelected = state.selectedRows.has(r.row);
      const rowClass = [
        isDone ? "row-done" : isFilling ? "row-filling" : "",
        showSelect ? "row-selectable" : "",
        isSelected ? "row-selected" : "",
      ].filter(Boolean).join(" ");
      const profileBadge = r.profile
        ? `<span class="pill-tag pill-filling" style="margin-left:6px;">● ${r.profile}</span>`
        : "";
      const statusClass = isDone ? "pill-success" : isFilling ? "pill-filling" : "";
      const selectTd = showSelect
        ? `<td class="col-select"><input type="checkbox" class="row-select-cb row-cb" data-row="${r.row}" ${isSelected ? "checked" : ""} /></td>`
        : "";
      return `
    <tr class="${rowClass}" data-row="${r.row}">
      ${selectTd}
      <td class="csv-cell" title="Double-click to copy">${r.row}</td>
      <td><span class="pill-tag ${statusClass}">${r.status}</span>${profileBadge}</td>
      ${cols.map((c) => `<td class="csv-cell" title="Double-click to copy">${r.data[c] ?? ""}</td>`).join("")}
    </tr>`;
    })
    .join("");
}

function renderLogs() {
  const el = document.getElementById("logConsole");
  el.innerHTML = state.logs
    .map((l) => `<div class="log-line log-${l.level}">[${l.time}] ${l.msg}</div>`)
    .join("");
  el.scrollTop = el.scrollHeight;
}

function syncDatasetRowRange(force = false, prevTotal = null) {
  const endEl = document.getElementById("opsEndRow");
  const startEl = document.getElementById("opsStartRow");
  if (!endEl) return;
  const total = Number(state.dataset?.total ?? state.dataset?.rows?.length ?? 0);
  if (total > 0) {
    if (force || endEl.value === "9999" || !endEl.value || (prevTotal !== null && prevTotal !== total)) {
      endEl.value = String(total);
    }
    if (startEl && Number(startEl.value) > total) {
      startEl.value = "1";
    }
  } else if (force) {
    endEl.value = "1";
  }
}

function renderAll() {
  renderWorkloadChart();
  renderGauges();
  renderStudio();
  renderPresets();
  renderBuilder();
  renderDatasetTable();
  renderLogs();
}

window.__shohojEmit = (eventName, payload) => {
  if (eventName === "log") {
    state.logs.push(payload);
    if (state.logs.length > 200) state.logs.shift();
    renderLogs();
  } else if (eventName === "eventRecorded") {
    state.macro.events.push(payload);
    renderBuilder();
    renderStudio();
  } else if (eventName === "playbackFinished") {
    state.playing = false;
    showToast(payload.success ? "Playback finished" : `Stopped: ${payload.error}`);
  } else if (eventName === "browserStatus") {
    document.getElementById("browserDot").classList.toggle("dot-muted", !payload.connected);
  } else if (eventName === "opState") {
    const st = (payload.state || "IDLE").toUpperCase();
    document.getElementById("opStateBadge").textContent = st;
    state.opRunning = st === "RUNNING" || st === "WAITING_MANUAL" || st === "WAITING_STAGE";
    setStartBtnRunning(st === "RUNNING");
    renderPresets();
    const resumeBtn = document.getElementById("btnResumeStep");
    if (resumeBtn) {
      resumeBtn.classList.toggle("is-waiting", st === "WAITING_MANUAL" || st === "WAITING_STAGE");
    }
  } else if (eventName === "presetsUpdated") {
    if (Array.isArray(payload?.presets)) {
      state.presets = payload.presets;
      renderPresets();
    }
  } else if (eventName === "macroUpdated") {
    if (payload && typeof payload === "object") {
      state.macro = payload;
      renderStudio();
      renderBuilder();
    }
  } else if (eventName === "datasetUpdated") {
    const prevTotal = Number(state.dataset?.total ?? state.dataset?.rows?.length ?? 0);
    state.dataset = payload;
    syncDatasetRowRange(false, prevTotal);
    renderGauges();
    renderDatasetTable();
  } else if (eventName === "hotkeyRecord") {
    document.getElementById("btnBldRecord").click();
  } else if (eventName === "hotkeyPlay") {
    document.getElementById("btnBldPlay").click();
  } else if (eventName === "updateAvailable") {
    showUpdateModal(payload);
  } else if (eventName === "updateProgress") {
    setUpdateProgress(payload);
  } else if (eventName === "updateComplete") {
    setUpdateComplete(payload);
  } else if (eventName === "updateError") {
    setUpdateError(payload);
  }
};

function showUpdateModal(info) {
  if (!info) return;
  state.pendingUpdate = info;
  state.updateDownloading = false;

  const modal = document.getElementById("updateModal");
  if (!modal) return;

  document.getElementById("updateBadge").textContent = "UPDATE AVAILABLE";
  document.getElementById("updateModalTitle").textContent = info.title || `Shohoj Macro v${info.version}`;
  document.getElementById("updateCurrentVer").textContent = `v${state.version}`;
  document.getElementById("updateLatestVer").textContent = `v${info.version}`;
  document.getElementById("updateChangelog").textContent =
    (info.changelog || "").trim() || `Shohoj Macro v${info.version} is ready to install.`;

  document.getElementById("updateProgressWrap").classList.add("hidden");
  document.getElementById("updateProgressFill").style.width = "0%";
  document.getElementById("updateProgressText").textContent = "Connecting to GitHub...";
  document.getElementById("updateErrorBox").classList.add("hidden");
  document.getElementById("updateErrorBox").textContent = "";

  const btnNow = document.getElementById("btnUpdateNow");
  const btnLater = document.getElementById("btnUpdateLater");
  btnNow.disabled = false;
  btnNow.textContent = "Update Now";
  btnLater.textContent = "Later";

  modal.classList.remove("hidden");
}

function hideUpdateModal() {
  const modal = document.getElementById("updateModal");
  if (modal) modal.classList.add("hidden");
}

function setUpdateProgress(data) {
  const wrap = document.getElementById("updateProgressWrap");
  const fill = document.getElementById("updateProgressFill");
  const text = document.getElementById("updateProgressText");
  if (!wrap || !fill || !text) return;

  wrap.classList.remove("hidden");
  const pct = Math.max(0, Math.min(100, Number(data?.percent || 0)));
  const dlMb = ((data?.downloaded || 0) / (1024 * 1024)).toFixed(1);
  const totMb = ((data?.total || 0) / (1024 * 1024)).toFixed(1);
  const spdMb = ((data?.speed || 0) / (1024 * 1024)).toFixed(2);

  fill.style.width = `${pct}%`;
  text.textContent = data?.total
    ? `${dlMb} MB / ${totMb} MB (${pct.toFixed(1)}%) • ${spdMb} MB/s`
    : `${dlMb} MB downloaded • ${spdMb} MB/s`;
}

function setUpdateComplete(data) {
  state.updateDownloading = false;
  const fill = document.getElementById("updateProgressFill");
  const text = document.getElementById("updateProgressText");
  const badge = document.getElementById("updateBadge");
  if (fill) fill.style.width = "100%";
  if (badge) badge.textContent = "INSTALLING";
  if (text) text.textContent = `v${data?.version || ""} downloaded! Restarting Shohoj Macro...`;
  const btnNow = document.getElementById("btnUpdateNow");
  const btnLater = document.getElementById("btnUpdateLater");
  if (btnNow) btnNow.disabled = true;
  if (btnLater) btnLater.disabled = true;
}

function setUpdateError(data) {
  state.updateDownloading = false;
  const btnNow = document.getElementById("btnUpdateNow");
  const btnLater = document.getElementById("btnUpdateLater");
  if (btnNow) {
    btnNow.disabled = false;
    btnNow.textContent = "Retry Update";
  }
  if (btnLater) {
    btnLater.disabled = false;
    btnLater.textContent = "Close";
  }
  if (data?.cancelled) {
    hideUpdateModal();
    showToast("Update cancelled");
    return;
  }
  const errBox = document.getElementById("updateErrorBox");
  if (errBox) {
    errBox.textContent = `Update failed: ${data?.error || "Unknown error"}. You can try again or download in browser.`;
    errBox.classList.remove("hidden");
  }
}

window.addEventListener("pywebviewready", async () => {
  const init = await api().get_initial_state();
  setTheme(init.theme);
  state.macro = init.macro;
  state.presets = Array.isArray(init.presets) ? init.presets : [];
  state.dataset = init.dataset;
  state.profiles = init.profiles;
  state.logs = init.logs || [];
  document.getElementById("browserDot").classList.toggle("dot-muted", !init.browser_connected);
  if (init.ai?.model) document.getElementById("aiModel").value = init.ai.model;
  document.getElementById("aiKeyBadge").textContent = init.ai?.has_key ? "Configured" : "Not Configured";
  if (init.gsheets) {
    if (init.gsheets.credentials_path) document.getElementById("gsCredsPath").value = init.gsheets.credentials_path;
    if (init.gsheets.sheet_url) document.getElementById("gsSheetUrl").value = init.gsheets.sheet_url;
    if (init.gsheets.worksheet_name) document.getElementById("gsWorksheetName").value = init.gsheets.worksheet_name;
  }

  syncDatasetRowRange(true);
  renderAll();

  // Navigation
  document.querySelectorAll(".rail-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view, btn.dataset.title));
  });
  document.getElementById("btnGoBuilder").addEventListener("click", () => switchView("builder", "Builder"));
  document.getElementById("btnGoOps").addEventListener("click", () => switchView("ops", "Operations"));
  document.getElementById("railCountCard").addEventListener("click", () => switchView("ops", "Operations"));
  if (init.version) {
    state.version = init.version;
    document.getElementById("settingsVersion").textContent = `v${init.version}`;
  }
  if (init.pending_update) {
    showUpdateModal(init.pending_update);
  }
  document.getElementById("btnSetLight").addEventListener("click", async (e) => {
    await animateThemeChange("light", e.currentTarget);
    await api().set_theme("light");
  });
  document.getElementById("btnSetDark").addEventListener("click", async (e) => {
    await animateThemeChange("dark", e.currentTarget);
    await api().set_theme("dark");
  });

  // Theme
  document.getElementById("btnTheme").addEventListener("click", async (e) => {
    const next = state.theme === "light" ? "dark" : "light";
    await animateThemeChange(next, e.currentTarget);
    await api().set_theme(next);
  });

  // File Actions
  const handleOpen = async () => {
    const res = await api().import_presets_dialog();
    if (res?.ok) {
      state.macro = res.macro;
      if (Array.isArray(res.presets)) state.presets = res.presets;
      renderAll();
      if (typeof window.__refreshShjStepsPanel === "function") {
        await window.__refreshShjStepsPanel();
      }
      triggerLoadedCircleAnim(document.getElementById("btnOpsLoadMacro"));
      showToast(res.live_switched ? `Switched live preset: ${res.macro.name}` : `Loaded ${res.macro.name}`);
    }
  };
  document.getElementById("btnOpen").addEventListener("click", handleOpen);
  document.getElementById("btnStudioOpen").addEventListener("click", handleOpen);
  document.getElementById("btnAddPresets")?.addEventListener("click", handleOpen);

  // Operations Dropdown Helpers
  const closeAllOpsDropdowns = () => {
    document.querySelectorAll(".ops-dropdown-menu").forEach((m) => m.classList.add("hidden"));
    document.querySelectorAll(".ops-dropdown-trigger").forEach((t) => t.setAttribute("aria-expanded", "false"));
  };
  const toggleOpsDropdown = (menuId, triggerId) => {
    const menu = document.getElementById(menuId);
    const trigger = document.getElementById(triggerId);
    if (!menu || !trigger) return;
    const willOpen = menu.classList.contains("hidden");
    closeAllOpsDropdowns();
    if (willOpen) {
      menu.classList.remove("hidden");
      trigger.setAttribute("aria-expanded", "true");
    }
  };
  document.addEventListener("click", (e) => {
    if (!e.target.closest(".ops-dropdown")) closeAllOpsDropdowns();
  });
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "d") {
      e.preventDefault();
      if (!document.getElementById("view-ops")?.classList.contains("active")) {
        switchView("ops", "Operations");
      }
      state.rowSelectMode = !state.rowSelectMode;
      if (!state.rowSelectMode) {
        state.selectedRows.clear();
      }
      renderDatasetTable();
      showToast(
        state.rowSelectMode
          ? "Row select mode ON — click rows to mark done (Ctrl+D or Esc to exit)"
          : "Row select mode OFF"
      );
      return;
    }
    if (e.key === "Escape") {
      if (state.rowSelectMode || state.selectedRows.size > 0) {
        state.rowSelectMode = false;
        state.selectedRows.clear();
        renderDatasetTable();
      }
      closeAllOpsDropdowns();
      document.getElementById("shjSettingsModal")?.classList.add("hidden");
      document.getElementById("pasteGSheetModal")?.classList.add("hidden");
    }
  });

  // Dataset Row Selection & Mark Done
  document.getElementById("datasetThead")?.addEventListener("change", (e) => {
    if (e.target?.id === "cbSelectAllRows") {
      const checked = e.target.checked;
      state.selectedRows.clear();
      if (checked) {
        (state.dataset?.rows || []).forEach((r) => state.selectedRows.add(r.row));
      }
      renderDatasetTable();
    }
  });
  document.getElementById("datasetTbody")?.addEventListener("click", (e) => {
    const showSelect = Boolean(state.rowSelectMode || state.selectedRows.size > 0);
    if (!showSelect) return;
    const tr = e.target.closest("tr[data-row]");
    if (!tr) return;
    const rowNum = parseInt(tr.dataset.row, 10);
    if (Number.isNaN(rowNum)) return;
    const isCb = e.target.classList.contains("row-cb");
    if (isCb) {
      if (e.target.checked) state.selectedRows.add(rowNum);
      else state.selectedRows.delete(rowNum);
    } else {
      if (state.selectedRows.has(rowNum)) state.selectedRows.delete(rowNum);
      else state.selectedRows.add(rowNum);
    }
    renderDatasetTable();
  });
  document.getElementById("btnClearRowSelection")?.addEventListener("click", () => {
    state.rowSelectMode = false;
    state.selectedRows.clear();
    renderDatasetTable();
  });
  document.getElementById("btnMarkRowsDone")?.addEventListener("click", async () => {
    const rows = Array.from(state.selectedRows);
    if (!rows.length) return;
    const res = await api().mark_rows_done(rows);
    if (res?.ok) {
      if (res.dataset) state.dataset = res.dataset;
      state.rowSelectMode = false;
      state.selectedRows.clear();
      renderGauges();
      renderDatasetTable();
      showToast(`Marked ${res.marked.length} row(s) as Complete`);
    } else {
      showToast(res?.error || "Failed to mark rows as Complete");
    }
  });

  // Macro (.shj) Dropdown & Step Manager Modal
  const updateShjCountBadge = () => {
    const cbs = Array.from(document.querySelectorAll("#shjStepsList .shj-step-cb"));
    const checked = cbs.filter((cb) => cb.checked).length;
    const badge = document.getElementById("shjSettingsCount");
    if (badge) badge.textContent = `${checked} / ${cbs.length} enabled`;
    cbs.forEach((cb) => {
      const row = cb.closest(".shj-step-row");
      const isFrozen = !cb.checked;
      row?.classList.toggle("disabled", isFrozen);
      row?.classList.toggle("is-frozen", isFrozen);
      const frozenBadge = row?.querySelector(".shj-frozen-badge");
      if (frozenBadge) frozenBadge.classList.toggle("hidden", !isFrozen);
    });
  };
  let shjActiveTab = "steps";
  let shjHasSteps = false;

  const refreshShjStepsPanel = async () => {
    const cfg = await api().get_macro_steps_config();
    const listEl = document.getElementById("shjStepsList");
    const emptyEl = document.getElementById("shjStepsEmpty");
    const quickEl = document.getElementById("shjQuickActions");
    const nameEl = document.getElementById("shjSettingsMacroName");
    if (!cfg?.has_macro || !(cfg.steps_info || []).length) {
      shjHasSteps = false;
      if (nameEl) nameEl.textContent = "No macro loaded";
      document.getElementById("shjSettingsCount").textContent = "0 / 0 enabled";
      if (listEl) listEl.innerHTML = "";
      emptyEl?.classList.remove("hidden");
      quickEl?.classList.add("hidden");
    } else {
      shjHasSteps = true;
      if (nameEl) nameEl.textContent = cfg.name || state.macro.name;
      emptyEl?.classList.add("hidden");
      quickEl?.classList.remove("hidden");
      listEl.innerHTML = cfg.steps_info
        .map(
          (s) => `
          <label class="shj-step-row ${s.enabled ? "" : "disabled is-frozen"}">
            <input type="checkbox" class="shj-step-cb" value="${s.step}" ${s.enabled ? "checked" : ""} />
            <div class="shj-step-body">
              <div class="shj-step-top">
                <span class="shj-step-title">${escapeHtml(s.label)}</span>
                <div class="shj-step-badges">
                  <span class="soft-badge shj-frozen-badge ${s.enabled ? "hidden" : ""}">FROZEN</span>
                  <span class="soft-badge">${s.action_count} action${s.action_count === 1 ? "" : "s"}</span>
                </div>
              </div>
              <div class="shj-step-summary" title="${escapeHtml(s.summary)}">${escapeHtml(s.summary)}</div>
            </div>
          </label>`
        )
        .join("");
      listEl.querySelectorAll(".shj-step-cb").forEach((cb) => cb.addEventListener("change", updateShjCountBadge));
      updateShjCountBadge();
    }
    const saveBtn = document.getElementById("btnShjSettingsSave");
    if (saveBtn) saveBtn.classList.toggle("hidden", shjActiveTab !== "steps" || !shjHasSteps);
  };
  window.__refreshShjStepsPanel = refreshShjStepsPanel;

  const switchShjModalTab = (tab) => {
    shjActiveTab = tab === "presets" ? "presets" : "steps";
    const isPresets = shjActiveTab === "presets";
    const tabSteps = document.getElementById("tabShjSteps");
    const tabPresets = document.getElementById("tabShjPresets");
    const panelSteps = document.getElementById("panelShjSteps");
    const panelPresets = document.getElementById("panelShjPresets");
    const titleEl = document.getElementById("shjSettingsTitle");
    const saveBtn = document.getElementById("btnShjSettingsSave");
    const cancelBtn = document.getElementById("btnShjSettingsCancel");

    tabSteps?.classList.toggle("active", !isPresets);
    tabSteps?.setAttribute("aria-selected", String(!isPresets));
    tabPresets?.classList.toggle("active", isPresets);
    tabPresets?.setAttribute("aria-selected", String(isPresets));
    panelSteps?.classList.toggle("hidden", isPresets);
    panelPresets?.classList.toggle("hidden", !isPresets);
    if (titleEl) titleEl.textContent = isPresets ? "Preset Manager" : "Step Manager";
    if (saveBtn) saveBtn.classList.toggle("hidden", isPresets || !shjHasSteps);
    if (cancelBtn) cancelBtn.textContent = isPresets ? "Close" : "Cancel";
    if (isPresets) renderPresets();
  };

  document.getElementById("tabShjSteps")?.addEventListener("click", () => switchShjModalTab("steps"));
  document.getElementById("tabShjPresets")?.addEventListener("click", () => switchShjModalTab("presets"));

  const openShjSettingsModal = async (defaultTab = "steps") => {
    const modal = document.getElementById("shjSettingsModal");
    const errEl = document.getElementById("shjSettingsError");
    if (errEl) { errEl.textContent = ""; errEl.classList.add("hidden"); }
    await refreshShjStepsPanel();
    renderPresets();
    switchShjModalTab(defaultTab);
    modal?.classList.remove("hidden");
  };
  const closeShjSettingsModal = () => document.getElementById("shjSettingsModal")?.classList.add("hidden");

  document.getElementById("btnOpsLoadMacro").addEventListener("click", (e) => {
    e.stopPropagation();
    toggleOpsDropdown("macroDropdownMenu", "btnOpsLoadMacro");
  });
  document.getElementById("btnMacroImportDevice").addEventListener("click", async () => {
    closeAllOpsDropdowns();
    await handleOpen();
  });
  document.getElementById("btnMacroSettings").addEventListener("click", async () => {
    closeAllOpsDropdowns();
    await openShjSettingsModal();
  });
  document.getElementById("btnShjEmptyImport").addEventListener("click", async () => {
    closeShjSettingsModal();
    await handleOpen();
  });
  document.getElementById("btnShjSettingsClose").addEventListener("click", closeShjSettingsModal);
  document.getElementById("btnShjSettingsCancel").addEventListener("click", closeShjSettingsModal);
  document.getElementById("shjSettingsModal").addEventListener("click", (e) => {
    if (e.target.id === "shjSettingsModal") closeShjSettingsModal();
  });
  document.getElementById("btnShjSelectAll").addEventListener("click", () => {
    document.querySelectorAll("#shjStepsList .shj-step-cb").forEach((cb) => { cb.checked = true; });
    updateShjCountBadge();
  });
  document.getElementById("btnShjOnlyStep1").addEventListener("click", () => {
    document.querySelectorAll("#shjStepsList .shj-step-cb").forEach((cb) => { cb.checked = cb.value === "1"; });
    updateShjCountBadge();
  });
  document.getElementById("btnShjSettingsSave").addEventListener("click", async () => {
    const errEl = document.getElementById("shjSettingsError");
    const selected = Array.from(document.querySelectorAll("#shjStepsList .shj-step-cb:checked")).map((cb) => parseInt(cb.value, 10));
    if (!selected.length) {
      if (errEl) { errEl.textContent = "Select at least 1 step to run."; errEl.classList.remove("hidden"); }
      return;
    }
    const res = await api().set_macro_steps_config(selected);
    if (res?.ok) {
      state.macro.enabled_steps = res.enabled_steps;
      state.macro.steps_info = res.steps_info;
      renderStudio();
      closeShjSettingsModal();
      showToast(`Saved step config (${selected.length}/${res.steps} enabled)`);
    } else if (errEl) {
      errEl.textContent = res?.error || "Failed to save step configuration.";
      errEl.classList.remove("hidden");
    }
  });
  document.getElementById("btnSave").addEventListener("click", async () => {
    const res = await api().save_macro_dialog();
    if (res?.ok) {
      state.macro.name = res.name;
      renderStudio();
      showToast(`Saved ${res.name}`);
    }
  });
  document.getElementById("btnExport").addEventListener("click", async () => {
    const res = await api().export_macro_dialog("playwright");
    if (res?.ok) showToast("Exported Playwright script");
  });

  // Record & Play
  const handleRecord = async () => {
    const res = await api().toggle_record("ALL");
    state.recording = res.recording;
    state.macro.events = res.events || state.macro.events;
    renderBuilder();
    renderStudio();
    showToast(state.recording ? "Recording started..." : "Recording stopped");
  };
  const handlePlay = async () => {
    const loops = parseInt(document.getElementById("inpLoops").value || "1", 10);
    const speed = parseFloat(document.getElementById("inpSpeed").value || "1.0");
    const res = await api().toggle_play(loops, speed);
    state.playing = res.playing;
    showToast(res.error || (state.playing ? "Playback started" : "Playback stopped"));
  };

  document.getElementById("btnStudioRecord").addEventListener("click", handleRecord);
  document.getElementById("btnBldRecord").addEventListener("click", handleRecord);
  document.getElementById("btnStudioPlay").addEventListener("click", handlePlay);
  document.getElementById("btnBldPlay").addEventListener("click", handlePlay);
  document.getElementById("btnBldStop").addEventListener("click", async () => {
    await api().stop_all();
    state.recording = false;
    state.playing = false;
    showToast("Stopped");
  });

  // Builder filters
  document.getElementById("inpSpeed").addEventListener("input", (e) => {
    document.getElementById("lblSpeed").textContent = `${parseFloat(e.target.value).toFixed(1)}x`;
  });
  document.getElementById("inpFilterSteps").addEventListener("input", (e) => {
    state.filterText = e.target.value;
    renderBuilder();
  });
  document.getElementById("inpSearchLib").addEventListener("input", (e) => {
    state.libSearch = e.target.value;
    renderBuilder();
  });
  document.getElementById("btnClearSteps").addEventListener("click", async () => {
    const res = await api().clear_events();
    state.macro.events = res.events || [];
    renderBuilder();
    renderStudio();
  });

  // Operations: CSV / Excel Dropdown & Paste Google Sheet Modal
  const openPasteGSheetModal = () => {
    const errEl = document.getElementById("pasteGsError");
    if (errEl) { errEl.textContent = ""; errEl.classList.add("hidden"); }
    const urlInput = document.getElementById("pasteGsUrl");
    const wsInput = document.getElementById("pasteGsWorksheet");
    const credsInput = document.getElementById("pasteGsCreds");
    if (urlInput) urlInput.value = document.getElementById("gsSheetUrl")?.value || "";
    if (wsInput) wsInput.value = document.getElementById("gsWorksheetName")?.value || "";
    if (credsInput) credsInput.value = document.getElementById("gsCredsPath")?.value || "";
    document.getElementById("pasteGSheetModal")?.classList.remove("hidden");
    setTimeout(() => {
      urlInput?.focus();
      urlInput?.select();
    }, 30);
  };
  const closePasteGSheetModal = () => document.getElementById("pasteGSheetModal")?.classList.add("hidden");

  document.getElementById("btnLoadDataset").addEventListener("click", (e) => {
    e.stopPropagation();
    toggleOpsDropdown("datasetDropdownMenu", "btnLoadDataset");
  });
  document.getElementById("btnDatasetImportCsv").addEventListener("click", async () => {
    closeAllOpsDropdowns();
    const res = await api().open_dataset_dialog();
    if (res?.ok) {
      state.dataset = res.dataset;
      syncDatasetRowRange(true);
      renderAll();
      triggerLoadedCircleAnim(document.getElementById("btnLoadDataset"));
      showToast(`Loaded ${res.dataset.total} rows`);
    }
  });
  document.getElementById("btnDatasetPasteGSheet").addEventListener("click", () => {
    closeAllOpsDropdowns();
    openPasteGSheetModal();
  });
  document.getElementById("btnPasteGsClose").addEventListener("click", closePasteGSheetModal);
  document.getElementById("btnPasteGsCancel").addEventListener("click", closePasteGSheetModal);
  document.getElementById("pasteGSheetModal").addEventListener("click", (e) => {
    if (e.target.id === "pasteGSheetModal") closePasteGSheetModal();
  });
  document.getElementById("btnPasteGsBrowse").addEventListener("click", async () => {
    const res = await api().browse_gsheets_credentials();
    if (res?.ok && res.path) {
      document.getElementById("pasteGsCreds").value = res.path;
      const settingsCreds = document.getElementById("gsCredsPath");
      if (settingsCreds) settingsCreds.value = res.path;
    }
  });
  document.getElementById("btnPasteGsConnect").addEventListener("click", async () => {
    const errEl = document.getElementById("pasteGsError");
    const url = document.getElementById("pasteGsUrl").value.trim();
    const ws = document.getElementById("pasteGsWorksheet").value.trim();
    const creds = document.getElementById("pasteGsCreds").value.trim();
    if (!url) {
      if (errEl) { errEl.textContent = "Please paste a Google Sheet link."; errEl.classList.remove("hidden"); }
      return;
    }
    if (!creds) {
      if (errEl) { errEl.textContent = "Please select your Service Account JSON key."; errEl.classList.remove("hidden"); }
      return;
    }
    if (errEl) errEl.classList.add("hidden");
    showToast("Connecting to Google Sheet...");
    const res = await api().connect_google_sheet(url, creds, ws);
    if (res?.ok) {
      if (document.getElementById("gsSheetUrl")) document.getElementById("gsSheetUrl").value = url;
      if (document.getElementById("gsWorksheetName")) document.getElementById("gsWorksheetName").value = ws;
      if (document.getElementById("gsCredsPath")) document.getElementById("gsCredsPath").value = creds;
      state.dataset = res.dataset;
      syncDatasetRowRange(true);
      renderAll();
      triggerLoadedCircleAnim(document.getElementById("btnLoadDataset"));
      closePasteGSheetModal();
      showToast(`Synced ${res.dataset.total} rows from Google Sheets`);
    } else if (errEl) {
      errEl.textContent = res?.error || "Failed to connect Google Sheet.";
      errEl.classList.remove("hidden");
    }
  });
  document.getElementById("btnOpsRefreshGSheet").addEventListener("click", async () => {
    showToast("Refreshing Google Sheet...");
    const res = await api().refresh_google_sheet();
    if (res?.ok) {
      state.dataset = res.dataset;
      syncDatasetRowRange(true);
      renderAll();
      triggerLoadedCircleAnim(document.getElementById("btnLoadDataset"));
      showToast(`Refreshed ${res.dataset.total} rows`);
    } else {
      showToast(res?.error || "Failed to refresh Google Sheet");
    }
  });
  document.getElementById("btnGsBrowse").addEventListener("click", async () => {
    const res = await api().browse_gsheets_credentials();
    if (res?.ok && res.path) {
      document.getElementById("gsCredsPath").value = res.path;
      showToast("Selected Service Account JSON");
    }
  });
  document.getElementById("btnGsConnect").addEventListener("click", async () => {
    const url = document.getElementById("gsSheetUrl").value.trim();
    const creds = document.getElementById("gsCredsPath").value.trim();
    const ws = document.getElementById("gsWorksheetName").value.trim();
    showToast("Connecting to Google Sheet...");
    const res = await api().connect_google_sheet(url, creds, ws);
    if (res?.ok) {
      state.dataset = res.dataset;
      syncDatasetRowRange(true);
      renderAll();
      triggerLoadedCircleAnim(document.getElementById("btnLoadDataset"));
      showToast(res.message || `Loaded ${res.dataset.total} rows`);
    } else {
      showToast(res?.error || "Failed to connect Google Sheet");
    }
  });
  document.getElementById("datasetTbody").addEventListener("dblclick", async (e) => {
    const td = e.target.closest("td.csv-cell");
    if (!td) return;
    const val = (td.textContent || "").trim();
    if (!val) return;
    const copied = await copyTextToClipboard(val);
    if (copied) {
      td.classList.add("copied-flash");
      setTimeout(() => td.classList.remove("copied-flash"), 450);
      showCopyPopup(val);
    }
  });
  document.getElementById("btnStartOp").addEventListener("click", async () => {
    setStartBtnRunning(true);
    const res = await api().start_operation({
      start_row: document.getElementById("opsStartRow").value,
      end_row: document.getElementById("opsEndRow").value,
      concurrency: document.getElementById("opsProfile").value || 1,
      target_url: document.getElementById("opsUrl").value,
      speed: document.getElementById("opsFillTime").value,
    });
    if (!res?.ok) {
      setStartBtnRunning(false);
      showToast(res?.error || "Failed to start");
    }
  });
  document.getElementById("btnStopOp").addEventListener("click", () => api().stop_operation());
  document.getElementById("btnResumeStep").addEventListener("click", () => api().resume_manual_step());

  // AI
  document.getElementById("btnSaveAi").addEventListener("click", async () => {
    await api().save_ai_settings(
      document.getElementById("aiApiKey").value,
      document.getElementById("aiModel").value
    );
    document.getElementById("aiKeyBadge").textContent = "Configured";
    showToast("AI Settings Saved");
  });

  // Auto-Updater
  document.getElementById("btnCheckUpdates").addEventListener("click", async () => {
    const btn = document.getElementById("btnCheckUpdates");
    btn.disabled = true;
    btn.textContent = "Checking...";
    try {
      const res = await api().check_for_updates();
      if (res?.ok && res.update) {
        showUpdateModal(res.update);
      } else if (res?.ok) {
        showToast(`You are on the latest version (v${res.current_version || state.version})`);
      } else {
        showToast(res?.error || "Failed to check for updates");
      }
    } finally {
      btn.disabled = false;
      btn.textContent = "Check for Updates";
    }
  });

  document.getElementById("btnUpdateNow").addEventListener("click", async () => {
    if (state.updateDownloading) return;
    state.updateDownloading = true;
    document.getElementById("updateErrorBox").classList.add("hidden");
    document.getElementById("updateProgressWrap").classList.remove("hidden");
    document.getElementById("updateProgressText").textContent = "Starting download...";
    const btnNow = document.getElementById("btnUpdateNow");
    const btnLater = document.getElementById("btnUpdateLater");
    btnNow.disabled = true;
    btnNow.textContent = "Downloading...";
    btnLater.textContent = "Cancel";

    const res = await api().start_auto_update();
    if (!res?.ok) {
      setUpdateError({ error: res?.error || "Failed to start update" });
    }
  });

  const handleCloseOrCancelUpdate = async () => {
    if (state.updateDownloading) {
      await api().cancel_auto_update();
      state.updateDownloading = false;
    }
    hideUpdateModal();
  };
  document.getElementById("btnUpdateLater").addEventListener("click", handleCloseOrCancelUpdate);
  document.getElementById("btnUpdateClose").addEventListener("click", handleCloseOrCancelUpdate);
  document.getElementById("btnUpdateBrowser").addEventListener("click", async () => {
    await api().open_release_page(state.pendingUpdate?.html_url || "");
  });
});

