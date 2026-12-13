const state = {
  theme: "light",
  version: "3.0.1",
  macro: { name: "Untitled Macro", path: "", events: [] },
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
    const mName = state.macro.path ? state.macro.name : "Import .shj";
    const steps = Number(state.macro.steps || 1);
    opsMacroBtn.textContent = state.macro.path && steps > 1 ? `${mName} (${steps} Steps)` : mName;
    opsMacroBtn.title = state.macro.path || "Import a .shj macro file";
  }
  const opsCsvBtn = document.getElementById("btnLoadDataset");
  if (opsCsvBtn) {
    opsCsvBtn.textContent = state.dataset.path ? state.dataset.name : "Import CSV";
    opsCsvBtn.title = state.dataset.path || "Import CSV or Excel dataset";
  }
  const isGSheet = state.dataset?.source_type === "gsheets";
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
        renderAll();
        showToast(`Loaded ${res.macro.name}`);
      }
    });
    grid.appendChild(item);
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

function renderDatasetTable() {
  const thead = document.getElementById("datasetThead");
  const tbody = document.getElementById("datasetTbody");
  const { headers, rows } = state.dataset;

  if (!rows.length) {
    thead.innerHTML = "";
    tbody.innerHTML = `<tr><td style="color:var(--text-muted);padding:20px;">Load a CSV or Excel dataset to trace rows here.</td></tr>`;
    return;
  }

  const cols = headers.slice(0, 5);
  const doneStatuses = new Set(["COMPLETE", "COMPLETED", "DONE", "CONFIRMED", "POLASH", "SUCCESS"]);
  thead.innerHTML = `<tr><th>#</th><th>Status</th>${cols.map((c) => `<th>${c}</th>`).join("")}</tr>`;
  tbody.innerHTML = rows
    .map((r) => {
      const st = (r.status || "").trim().toUpperCase();
      const isDone = doneStatuses.has(st);
      const isFilling = !isDone && (Boolean(r.profile) || st === "IN PROGRESS");
      const rowClass = isDone ? "row-done" : isFilling ? "row-filling" : "";
      const profileBadge = r.profile
        ? `<span class="pill-tag pill-filling" style="margin-left:6px;">● ${r.profile}</span>`
        : "";
      const statusClass = isDone ? "pill-success" : isFilling ? "pill-filling" : "";
      return `
    <tr class="${rowClass}">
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
    setStartBtnRunning(st === "RUNNING");
    const resumeBtn = document.getElementById("btnResumeStep");
    if (resumeBtn) {
      resumeBtn.classList.toggle("is-waiting", st === "WAITING_MANUAL" || st === "WAITING_STAGE");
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
    const res = await api().open_macro_dialog();
    if (res?.ok) {
      state.macro = res.macro;
      renderAll();
      showToast(`Loaded ${res.macro.name}`);
    }
  };
  document.getElementById("btnOpen").addEventListener("click", handleOpen);
  document.getElementById("btnStudioOpen").addEventListener("click", handleOpen);
  document.getElementById("btnOpsLoadMacro").addEventListener("click", handleOpen);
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

  // Operations
  document.getElementById("btnLoadDataset").addEventListener("click", async () => {
    const res = await api().open_dataset_dialog();
    if (res?.ok) {
      state.dataset = res.dataset;
      syncDatasetRowRange(true);
      renderAll();
      showToast(`Loaded ${res.dataset.total} rows`);
    }
  });
  document.getElementById("btnOpsGSheet").addEventListener("click", async () => {
    const url = document.getElementById("gsSheetUrl").value.trim();
    const creds = document.getElementById("gsCredsPath").value.trim();
    const ws = document.getElementById("gsWorksheetName").value.trim();
    if (!url || !creds) {
      switchView("settings", "Settings");
      showToast("Enter Service Account JSON and Google Sheet URL in Settings");
      return;
    }
    showToast("Connecting to Google Sheet...");
    const res = await api().connect_google_sheet(url, creds, ws);
    if (res?.ok) {
      state.dataset = res.dataset;
      syncDatasetRowRange(true);
      renderAll();
      showToast(`Synced ${res.dataset.total} rows from Google Sheets`);
    } else {
      showToast(res?.error || "Failed to connect Google Sheet");
    }
  });
  document.getElementById("btnOpsRefreshGSheet").addEventListener("click", async () => {
    showToast("Refreshing Google Sheet...");
    const res = await api().refresh_google_sheet();
    if (res?.ok) {
      state.dataset = res.dataset;
      syncDatasetRowRange(true);
      renderAll();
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

