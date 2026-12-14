/* partscribe app. Plain JavaScript, no build step, works offline. */
"use strict";

const STEP_LABELS = {
  separate: "Isolating the part you picked",
  transcribe: "Listening for notes",
  beats: "Finding the beat",
  notation: "Writing the sheet music",
  render: "Drawing the pages",
  preview: "Preparing the playback",
};
const STEMS = [
  ["vocals", "The sung melody", "Vocals, isolated from the band"],
  ["other", "Lead instruments", "Strings, horns, synths and other melody lines"],
  ["bass", "The bass line", "Bass guitar or double bass"],
  ["guitar", "Guitar", "Isolated with the six-part model"],
  ["piano", "Piano", "Isolated with the six-part model"],
];
const KEYS = [
  ["auto", "Detect automatically"],
  ["C", "C major"], ["G", "G major"], ["D", "D major"], ["A", "A major"], ["E", "E major"],
  ["B", "B major"], ["F#", "F♯ major"], ["F", "F major"], ["Bb", "B♭ major"],
  ["Eb", "E♭ major"], ["Ab", "A♭ major"], ["Db", "D♭ major"],
  ["Am", "A minor"], ["Em", "E minor"], ["Bm", "B minor"], ["F#m", "F♯ minor"],
  ["C#m", "C♯ minor"], ["Dm", "D minor"], ["Gm", "G minor"], ["Cm", "C minor"],
  ["Fm", "F minor"], ["Bbm", "B♭ minor"],
];
const TIME_SIGS = ["4/4", "3/4", "2/4", "6/8", "2/2", "5/4", "9/8", "12/8"];
const PICKUPS = [["0", "None"], ["0.5", "Half a beat"], ["1", "1 beat"], ["1.5", "1½ beats"], ["2", "2 beats"], ["3", "3 beats"]];
const GRIDS = [["8", "Eighth notes"], ["16", "Sixteenth notes"], ["32", "Thirty-second notes"]];
const DEFAULTS = {
  instrument: "violin", stem: null, chords: false, bpm: null, time_signature: "4/4",
  pickup: null, subdivision: 16, key: "auto", sensitivity: 0.5, title: "", composer: "",
};

const state = {
  info: null, jobs: [], known: {}, libTimer: null, jobTimer: null, newFile: null,
  libBusy: false, libAgain: false, objectUrl: null, closeMenus: null,
};

/* ---------- helpers ---------- */
const $ = (sel, el = document) => el.querySelector(sel);

function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "style") el.style.cssText = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "html") el.innerHTML = v; // only used with trusted, static markup
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}
const icon = (name) => {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("aria-hidden", "true");
  const u = document.createElementNS("http://www.w3.org/2000/svg", "use");
  u.setAttribute("href", "#" + name);
  s.append(u);
  return s;
};
function clefSvg() {
  const NS = "http://www.w3.org/2000/svg";
  const s = document.createElementNS(NS, "svg");
  s.setAttribute("viewBox", "-1 -1083 647 1738");
  s.setAttribute("class", "clef");
  s.setAttribute("aria-hidden", "true");
  const u = document.createElementNS(NS, "use");
  for (const [k, v] of Object.entries({ href: "#clef", x: -1, y: -1083, width: 647, height: 1738 })) u.setAttribute(k, v);
  s.append(u);
  return s;
}
const staff = (extra = []) => h("div", { class: "staff" }, h("div", { class: "lines" }), ...extra, clefSvg());

async function api(path, opts = {}) {
  const res = await fetch(path, opts);
  let body = null;
  try { body = await res.json(); } catch (_) { /* not JSON */ }
  if (!res.ok) throw new Error((body && body.error) || `Something went wrong (error ${res.status}).`);
  return body;
}

function fmtDuration(sec) {
  if (sec == null) return "";
  sec = Math.round(sec);
  const m = Math.floor(sec / 60), s = sec % 60;
  return `${m}:${String(s).padStart(2, "0")}`;
}
function fmtSize(bytes) {
  return bytes > 1e6 ? `${(bytes / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1e3))} KB`;
}
function ago(iso) {
  const t = new Date(iso).getTime();
  const d = (Date.now() - t) / 1000;
  if (d < 45) return "just now";
  if (d < 3600) return `${Math.round(d / 60)} min ago`;
  if (d < 86400) return `${Math.round(d / 3600)} h ago`;
  if (d < 172800) return "yesterday";
  return new Date(t).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}
function niceNote(n) { return (n || "").replace("#", "♯").replace(/^([A-G])b/, "$1♭"); }
function niceKey(k) { return (k || "").replace(/^([A-G])b /, "$1♭ ").replace(/^([A-G])# /, "$1♯ "); }

function toast(text, link) {
  const t = h("div", { class: "toast" }, h("span", {}, text), link ? h("a", { href: link[1] }, link[0]) : null);
  $("#toasts").append(t);
  setTimeout(() => t.remove(), 6000);
}

/* ---------- preferences & local library ids ---------- */
function loadPrefs() {
  try { return { ...DEFAULTS, ...JSON.parse(localStorage.getItem("partscribe.prefs") || "{}") }; }
  catch (_) { return { ...DEFAULTS }; }
}
function savePrefs(o) {
  const { title, composer, ...rest } = o;
  try { localStorage.setItem("partscribe.prefs", JSON.stringify(rest)); } catch (_) { /* private mode */ }
}
function myIds() { try { return JSON.parse(localStorage.getItem("partscribe.jobs") || "[]"); } catch (_) { return []; } }
function rememberId(id) {
  const ids = [id, ...myIds().filter((x) => x !== id)].slice(0, 100);
  try { localStorage.setItem("partscribe.jobs", JSON.stringify(ids)); } catch (_) { /* ignore */ }
}
function forgetId(id) {
  try { localStorage.setItem("partscribe.jobs", JSON.stringify(myIds().filter((x) => x !== id))); } catch (_) { /* ignore */ }
}

/* ---------- library rail ---------- */
async function refreshLibrary() {
  // Only one refresh at a time. Overlapping calls used to start extra polling
  // loops that piled up the longer the app stayed open.
  if (state.libBusy) { state.libAgain = true; return; }
  state.libBusy = true;
  clearTimeout(state.libTimer);
  try { await loadLibrary(); } finally {
    state.libBusy = false;
    if (state.libAgain) { state.libAgain = false; refreshLibrary(); }
  }
}

async function loadLibrary() {
  let jobs = [];
  try {
    const ids = myIds();
    jobs = state.info.public
      ? (ids.length ? await api(`/api/jobs?ids=${ids.join(",")}`) : [])
      : await api("/api/jobs");
  } catch (_) { /* server busy; try again later */ }
  for (const j of jobs) {
    const prev = state.known[j.id];
    if (prev && prev !== "done" && j.state === "done" && currentJobId() !== j.id) {
      toast(`Sheet music ready: ${j.title}`, ["Open", `#/job/${j.id}`]);
    }
    state.known[j.id] = j.state;
  }
  state.jobs = jobs;
  renderLibrary();
  if (jobs.some((j) => j.state === "queued" || j.state === "running")) {
    state.libTimer = setTimeout(refreshLibrary, 2500);
  }
}

function renderLibrary() {
  const ul = $("#library");
  ul.replaceChildren();
  const current = currentJobId();
  for (const j of state.jobs) {
    let badge = null;
    if (j.state === "running" || j.state === "queued") badge = h("span", { class: "state spinner", title: "Working on it" });
    else if (j.state === "error") badge = h("span", { class: "state badge-error", title: "Didn't finish" });
    ul.append(h("li", {}, h("a", { href: `#/job/${j.id}`, "aria-current": j.id === current ? "page" : null },
      h("span", { class: "t" }, j.title),
      badge,
      h("span", { class: "m" }, `${j.instrument_name}, ${ago(j.created)}`))));
  }
  $("#library-empty").hidden = state.jobs.length > 0;
}

/* ---------- routing ---------- */
function currentJobId() {
  const m = location.hash.match(/^#\/job\/([0-9a-f]{32})/);
  return m ? m[1] : null;
}
function route() {
  clearTimeout(state.jobTimer);
  state.closeMenus = null;
  closeRail();
  const id = currentJobId();
  renderLibrary();
  if (id) renderJob(id); else renderNew();
  $("#main").focus({ preventScroll: true });
  window.scrollTo(0, 0);
}

/* ---------- options form (used for new transcriptions and for redo) ---------- */
function optionsForm(initial, { prefix, showTitle }) {
  const o = { ...DEFAULTS, ...initial };
  const instruments = state.info.instruments;
  const families = [...new Set(instruments.map((i) => i.family))];
  let chosen = instruments.find((i) => i.key === o.instrument) || instruments[0];
  let family = chosen.family;
  const root = h("div", {});

  // Instrument
  const tabs = h("div", { class: "tabs", role: "tablist", "aria-label": "Instrument family" });
  const grid = h("div", { class: "instruments", role: "radiogroup", "aria-label": "Instrument" });
  const chordWrap = h("div", { class: "field" });
  function drawTabs() {
    tabs.replaceChildren(...families.map((f) => h("button", {
      type: "button", class: "tab", role: "tab", "aria-selected": String(f === family),
      onclick: () => { family = f; drawTabs(); drawGrid(); },
    }, f)));
  }
  function drawGrid() {
    grid.replaceChildren(...instruments.filter((i) => i.family === family).map((i) => h("button", {
      type: "button", class: "inst", role: "radio", "aria-checked": String(i.key === chosen.key),
      onclick: () => { chosen = i; drawGrid(); drawChords(); },
    }, h("b", {}, i.name), h("small", {}, `Range ${i.range.replace(/([A-G])b(\d)/g, "$1♭$2").replace(/#/g, "♯")}`))));
  }
  let chordsBox = null;
  function drawChords() {
    chordWrap.replaceChildren();
    chordsBox = null;
    if (!chosen.chords) return;
    const strings = ["violin", "viola", "cello"].includes(chosen.key);
    chordsBox = h("input", { type: "checkbox", id: `${prefix}-chords` });
    chordsBox.checked = !!o.chords;
    chordWrap.append(h("label", { class: "check", for: `${prefix}-chords` }, chordsBox,
      h("span", {}, strings ? "Allow double stops" : "Allow chords",
        h("span", { class: "help", style: "display:block" },
          `Off writes a single melody line. On keeps up to ${chosen.max_voices} notes at once.`))));
  }
  drawTabs(); drawGrid(); drawChords();
  root.append(h("section", { class: "section" },
    h("h2", {}, "Who's going to play it?"),
    h("p", { class: "hint" }, "partscribe writes the part in that instrument's range and key, so a clarinet or trumpet part comes out ready to read."),
    tabs, grid));

  // Content type
  const stemsOk = state.info.stems_available;
  const solo = h("input", { type: "radio", name: `${prefix}-mode`, value: "solo" });
  const full = h("input", { type: "radio", name: `${prefix}-mode`, value: "full", disabled: !stemsOk });
  (o.stem && stemsOk ? full : solo).checked = true;
  const stemSel = h("select", { class: "input", id: `${prefix}-stem` },
    ...STEMS.map(([v, label, desc]) => h("option", { value: v }, `${label}: ${desc}`)));
  stemSel.value = o.stem || "vocals";
  const stemField = h("div", { class: "field", style: "margin-top:14px" },
    h("label", { for: `${prefix}-stem` }, "Which part should become sheet music?"), stemSel);
  const syncStem = () => { stemField.hidden = !full.checked; };
  solo.addEventListener("change", syncStem); full.addEventListener("change", syncStem); syncStem();
  root.append(h("section", { class: "section" },
    h("h2", {}, "What's in the recording?"),
    h("div", { class: "choices", role: "radiogroup" },
      h("label", { class: "choice" }, solo, h("b", {}, "One instrument or voice"),
        h("span", {}, "A solo, a practice recording, or someone singing or humming.")),
      h("label", { class: "choice" }, full, h("b", {}, "A full song"),
        h("span", {}, stemsOk ? "Several instruments together. partscribe pulls out one part first."
          : "Not installed here. Use the Start file to install partscribe with full-song support."))),
    stemField));

  // More options
  const bpmAuto = h("input", { type: "radio", name: `${prefix}-tempo`, value: "auto" });
  const bpmSet = h("input", { type: "radio", name: `${prefix}-tempo`, value: "set" });
  const bpmVal = h("input", { class: "input", type: "number", min: "30", max: "300", step: "1", inputmode: "numeric", placeholder: "e.g. 96", "aria-label": "Beats per minute" });
  if (o.bpm) { bpmSet.checked = true; bpmVal.value = o.bpm; } else bpmAuto.checked = true;
  bpmVal.addEventListener("input", () => { bpmSet.checked = true; });
  const sel = (id, opts, value) => {
    const s = h("select", { class: "input", id }, ...opts.map(([v, l]) => h("option", { value: v }, l)));
    s.value = value; return s;
  };
  const tsSel = sel(`${prefix}-ts`, TIME_SIGS.map((t) => [t, t]), o.time_signature || "4/4");
  const pickupSel = sel(`${prefix}-pickup`, PICKUPS, String(o.pickup || 0));
  const keySel = sel(`${prefix}-key`, KEYS, o.key || "auto");
  const gridSel = sel(`${prefix}-grid`, GRIDS, String(o.subdivision || 16));
  const sens = h("input", { type: "range", min: "0", max: "1", step: "0.05", id: `${prefix}-sens`, "aria-describedby": `${prefix}-sens-help` });
  sens.value = o.sensitivity ?? 0.5;
  const title = h("input", { class: "input", id: `${prefix}-title`, maxlength: "120", placeholder: "Uses the file name if left empty" });
  title.value = o.title || "";
  const composer = h("input", { class: "input", id: `${prefix}-composer`, maxlength: "120" });
  composer.value = o.composer || "";

  const more = h("details", { class: "more" },
    h("summary", {}, icon("i-chevron"), "More options", h("span", { class: "muted" }, "Title, tempo, key, rhythm detail")),
    h("div", { class: "body grid-2" },
      showTitle ? h("div", { class: "field" }, h("label", { for: title.id }, "Title"), title) : null,
      showTitle ? h("div", { class: "field" }, h("label", { for: composer.id }, "Composer"), composer) : null,
      h("div", { class: "field", role: "radiogroup", "aria-labelledby": `${prefix}-tempo-l` },
        h("span", { class: "label", id: `${prefix}-tempo-l` }, "Tempo"),
        h("label", { class: "check" }, bpmAuto, h("span", {}, "Follow the recording")),
        h("div", { class: "inline" }, h("label", { class: "check" }, bpmSet, h("span", {}, "Steady at")), bpmVal, h("span", { class: "muted" }, "BPM"))),
      h("div", { class: "field" }, h("label", { for: keySel.id }, "Key signature"), keySel),
      h("div", { class: "field" }, h("label", { for: tsSel.id }, "Time signature"), tsSel),
      h("div", { class: "field" }, h("label", { for: pickupSel.id }, "Pickup before the first bar"), pickupSel,
        h("span", { class: "help" }, "Set this if the bar lines come out a beat or two early.")),
      h("div", { class: "field" }, h("label", { for: gridSel.id }, "Shortest note"), gridSel,
        h("span", { class: "help" }, "Sixteenths suit most music. Eighths give simpler rhythms.")),
      h("div", { class: "field" }, h("label", { for: sens.id }, "Note sensitivity"),
        h("div", { class: "range-row" }, h("span", {}, "Fewer notes"), sens, h("span", {}, "More notes")),
        h("span", { class: "help", id: `${prefix}-sens-help` }, "Move left if you see stray notes, right if notes are missing.")),
      chordWrap));
  root.append(more);

  return {
    el: root,
    get() {
      const bpm = bpmSet.checked && bpmVal.value ? Number(bpmVal.value) : null;
      return {
        instrument: chosen.key,
        stem: full.checked ? stemSel.value : null,
        chords: chordsBox ? chordsBox.checked : false,
        bpm,
        time_signature: tsSel.value,
        pickup: Number(pickupSel.value) || null,
        subdivision: Number(gridSel.value),
        key: keySel.value,
        sensitivity: Number(sens.value),
        title: showTitle ? title.value.trim() : undefined,
        composer: showTitle ? composer.value.trim() : undefined,
      };
    },
    validate() {
      if (bpmSet.checked) {
        const v = Number(bpmVal.value);
        if (!v || v < 30 || v > 300) { more.open = true; bpmVal.focus(); return "Enter a tempo between 30 and 300 BPM, or choose Follow the recording."; }
      }
      return null;
    },
  };
}

/* ---------- new transcription ---------- */
function renderNew() {
  document.title = "partscribe";
  const info = state.info;
  const main = $("#main");
  const page = h("div", { class: "page" });
  page.append(
    h("h1", { class: "headline" }, "Turn a recording into sheet music"),
    h("p", { class: "lede" }, info.public
      ? "Add a recording, choose the instrument, and partscribe writes the part. Uploads are deleted after a day."
      : "Add a recording, choose the instrument, and partscribe writes the part. Everything stays on this computer."));

  // Recording
  const recSection = h("section", { class: "section", "aria-labelledby": "rec-h" },
    h("h2", { id: "rec-h" }, "Recording"));
  const recBody = h("div", {});
  recSection.append(recBody);
  const limits = `MP3, WAV, FLAC, OGG or M4A, up to ${info.max_upload_mb} MB` + (info.max_minutes ? ` and ${info.max_minutes} minutes` : "");

  function drawDrop() {
    const input = h("input", { type: "file", accept: "audio/*,.mp3,.wav,.flac,.ogg,.m4a,.aac,.aiff,.opus", "aria-label": "Choose a recording" });
    const drop = h("label", { class: "drop" }, staff(),
      h("div", { class: "call" }, h("strong", {}, "Drop a recording here")),
      h("div", { class: "sub" }, "or ", h("u", {}, "choose a file"), `. ${limits}.`),
      input);
    input.addEventListener("change", () => input.files[0] && pick(input.files[0]));
    ["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("dragging"); }));
    ["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, () => drop.classList.remove("dragging")));
    drop.addEventListener("drop", (e) => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) pick(f); });
    recBody.replaceChildren(drop);
  }
  function drawChosen(file) {
    if (state.objectUrl) URL.revokeObjectURL(state.objectUrl); // free the previous preview
    const url = URL.createObjectURL(file);
    state.objectUrl = url;
    const audio = h("audio", { controls: true, preload: "metadata", src: url });
    const meta = h("span", { class: "size" }, fmtSize(file.size));
    audio.addEventListener("loadedmetadata", () => { if (isFinite(audio.duration)) meta.textContent = `${fmtDuration(audio.duration)} long, ${fmtSize(file.size)}`; });
    recBody.replaceChildren(h("div", { class: "chosen" },
      h("div", { class: "file" }, icon("i-note"), h("div", { style: "min-width:0" }, h("div", { class: "name" }, file.name), meta)),
      audio,
      h("button", { type: "button", class: "btn", onclick: () => { state.newFile = null; drawDrop(); sync(); } }, "Choose a different file")));
  }
  function pick(file) {
    if (file.size > info.max_upload_mb * 1024 * 1024) {
      toast(`That file is over ${info.max_upload_mb} MB. Trim it or use a compressed format like MP3.`);
      return;
    }
    state.newFile = file;
    drawChosen(file);
    sync();
  }
  if (state.newFile) drawChosen(state.newFile); else drawDrop();
  page.append(recSection);

  const form = optionsForm(loadPrefs(), { prefix: "new", showTitle: true });
  page.append(form.el);

  const go = h("button", { type: "button", class: "btn btn-primary btn-large" }, "Make sheet music");
  const hint = h("span", { class: "hint", "aria-live": "polite" });
  const err = h("div", { class: "notice error", role: "alert", hidden: true, style: "margin-top:16px" });
  function sync() {
    go.disabled = !state.newFile;
    hint.textContent = state.newFile ? "Usually takes under a minute." : "Add a recording first.";
  }
  go.addEventListener("click", async () => {
    err.hidden = true;
    const problem = form.validate();
    if (problem) { err.textContent = problem; err.hidden = false; return; }
    const opts = form.get();
    savePrefs(opts);
    go.disabled = true;
    try {
      const job = await upload(state.newFile, opts, (pct) => { hint.textContent = `Uploading ${pct}%`; });
      state.newFile = null;
      rememberId(job.id);
      state.known[job.id] = job.state;
      location.hash = `#/job/${job.id}`;
      refreshLibrary();
    } catch (e) {
      err.textContent = e.message; err.hidden = false; go.disabled = false; sync();
    }
  });
  page.append(h("div", { class: "submit-row" }, go, hint), err);
  sync();
  main.replaceChildren(page);
}

function upload(file, options, onProgress) {
  return new Promise((resolve, reject) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("options", JSON.stringify(options));
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/jobs");
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) onProgress(Math.round((e.loaded / e.total) * 100)); };
    xhr.onload = () => {
      let body = null;
      try { body = JSON.parse(xhr.responseText); } catch (_) { /* ignore */ }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body);
      else reject(new Error((body && body.error) || `Upload failed (error ${xhr.status}).`));
    };
    xhr.onerror = () => reject(new Error("Couldn't reach partscribe. Check that its window is still open."));
    xhr.send(fd);
  });
}

/* ---------- a transcription ---------- */
async function renderJob(id) {
  const main = $("#main");
  let job;
  try { job = await api(`/api/jobs/${id}`); }
  catch (e) {
    forgetId(id);
    main.replaceChildren(h("div", { class: "page" },
      h("h1", { class: "headline" }, "Not in the library"),
      h("p", { class: "lede" }, e.message),
      h("a", { class: "btn btn-primary", href: "#/" }, "Start a new transcription")));
    return;
  }
  if (currentJobId() !== id) return; // user moved on while loading
  if (state.info.public) rememberId(id);
  document.title = `${job.title} | partscribe`;
  state.known[id] = job.state;

  const page = h("div", { class: "page" });
  const head = h("div", { class: "job-head" },
    h("div", { style: "min-width:0" },
      h("h1", { class: "job-title" }, job.title),
      h("p", { class: "job-sub" }, `${job.instrument_name} part from ${job.source_name}`)));
  page.append(head);

  if (job.state === "queued" || job.state === "running") {
    page.append(progressPanel(job));
    main.replaceChildren(page);
    state.jobTimer = setTimeout(() => { if (currentJobId() === id) pollJob(id); }, 1000);
    return;
  }

  if (job.state === "error") {
    page.append(h("div", { class: "notice error", role: "alert", style: "margin-top:24px" },
      h("b", {}, "This transcription didn't finish. "), job.error || "Something went wrong."));
    page.append(h("div", { class: "actions", style: "margin-top:16px" },
      h("button", { class: "btn btn-primary", onclick: async () => { await api(`/api/jobs/${id}/retry`, { method: "POST" }); state.known[id] = "queued"; refreshLibrary(); route(); } }, "Try again")));
    page.append(adjustPanel(job, true), deleteRow(job));
    main.replaceChildren(page);
    return;
  }

  // Done
  const r = job.result;
  head.append(resultActions(job));
  page.append(h("dl", { class: "facts" },
    h("div", {}, h("dt", {}, "Key"), h("dd", {}, niceKey(r.key))),
    h("div", {}, h("dt", {}, "Tempo"), h("dd", {}, `${r.bpm} BPM`)),
    h("div", {}, h("dt", {}, "Notes"), h("dd", {}, String(r.note_count))),
    h("div", {}, h("dt", {}, "Range"), h("dd", {}, `${niceNote(r.lowest)} to ${niceNote(r.highest)}`)),
    h("div", {}, h("dt", {}, "Length"), h("dd", {}, fmtDuration(job.duration)))));
  if (r.warnings && r.warnings.length) {
    page.append(h("ul", { class: "warnings" }, ...r.warnings.map((w) => h("li", { class: "notice" }, w))));
  }
  page.append(h("div", { class: "listen" },
    h("div", { class: "player" }, h("b", {}, "Your recording"), h("small", {}, "The original audio"),
      h("audio", { controls: true, preload: "metadata", src: `/api/jobs/${id}/audio` })),
    r.preview ? h("div", { class: "player" }, h("b", {}, "The sheet music, played back"),
      h("small", {}, "Play both to check notes and rhythm by ear"),
      h("audio", { controls: true, preload: "metadata", src: `/api/jobs/${id}/preview` })) : null));
  page.append(viewer(job));
  page.append(adjustPanel(job, false), deleteRow(job));
  main.replaceChildren(page);
}

async function pollJob(id) {
  let job;
  try { job = await api(`/api/jobs/${id}`); } catch (_) { job = null; }
  if (currentJobId() !== id) return;
  if (!job) { state.jobTimer = setTimeout(() => pollJob(id), 3000); return; }
  if (job.state === "queued" || job.state === "running") {
    const panel = $("#progress");
    if (panel) panel.replaceWith(progressPanel(job)); else return route();
    state.jobTimer = setTimeout(() => pollJob(id), 1000);
  } else {
    state.known[id] = job.state;
    refreshLibrary();
    route();
    if (job.state === "done") toast("Sheet music ready");
  }
}

function progressPanel(job) {
  const steps = job.steps || [];
  const idx = job.state === "queued" ? -1 : Math.max(0, steps.indexOf(job.step));
  const done = job.state === "queued" ? 2 : Math.round(((idx + 0.5) / steps.length) * 100);
  const elapsed = h("span", {});
  const tick = () => { elapsed.textContent = job.state === "queued" ? "Waiting for the transcription ahead of it to finish." : `Working for ${fmtDuration((Date.now() - new Date(job.created).getTime()) / 1000)}`; };
  tick();
  const timer = setInterval(() => { if (!elapsed.isConnected) clearInterval(timer); else tick(); }, 1000);
  const panel = h("div", { class: "progress-panel", id: "progress" },
    h("div", { class: job.state === "running" ? "running" : "", style: `--done:${done}%` },
      staff([h("div", { class: "played" }), h("div", { class: "playhead" })])),
    h("ol", { class: "steps", "aria-live": "polite" }, ...steps.map((s, i) => h("li", {
      class: i < idx ? "done" : i === idx ? "now" : "",
      "aria-current": i === idx ? "step" : null,
    }, h("span", { class: "dot" }), h("span", {}, STEP_LABELS[s] || s), i === idx ? h("span", { class: "spinner" }) : null))),
    h("div", { class: "progress-foot" }, elapsed,
      h("span", {}, "You can start another transcription while you wait.")));
  return panel;
}

function resultActions(job) {
  const id = job.id, r = job.result, files = r.files || {};
  const items = [
    ["musicxml", "Sheet music for MuseScore", ".musicxml file to edit in MuseScore, Sibelius, Finale or Dorico"],
    ["midi", "MIDI of the part", ".mid file for any music app"],
    ["zip", "All files as a .zip", "Sheet music, MIDI, page images and playback audio"],
    ["raw_midi", "Raw transcription", "Every note the model heard, unedited (.mid)"],
  ].filter(([k]) => k === "zip" || files[k]);
  const list = h("ul", { class: "menu-list", role: "menu", hidden: true },
    ...items.map(([k, label, desc]) => h("li", { role: "none" },
      h("a", { role: "menuitem", href: `/api/jobs/${id}/download/${k}`, download: "" }, h("b", {}, label), h("small", {}, desc)))));
  const btn = h("button", { class: "btn", "aria-haspopup": "menu", "aria-expanded": "false" }, icon("i-download"), "Download", icon("i-down"));
  const close = () => { list.hidden = true; btn.setAttribute("aria-expanded", "false"); };
  state.closeMenus = (e) => { if (!list.contains(e.target)) close(); };
  btn.addEventListener("click", (e) => {
    e.stopPropagation();
    const open = list.hidden;
    list.hidden = !open; btn.setAttribute("aria-expanded", String(open));
    if (open) list.querySelector("a").focus();
  });
  list.addEventListener("click", close);
  list.addEventListener("keydown", (e) => {
    const links = [...list.querySelectorAll("a")];
    const i = links.indexOf(document.activeElement);
    if (e.key === "Escape") { close(); btn.focus(); }
    if (e.key === "ArrowDown") { e.preventDefault(); links[(i + 1) % links.length].focus(); }
    if (e.key === "ArrowUp") { e.preventDefault(); links[(i - 1 + links.length) % links.length].focus(); }
  });
  return h("div", { class: "actions" },
    h("a", { class: "btn btn-primary", href: `/api/jobs/${id}/print`, target: "_blank", rel: "noopener" }, icon("i-print"), "Print or save as PDF"),
    h("div", { class: "menu" }, btn, list),
    state.info.public ? null : h("button", {
      class: "btn btn-quiet", onclick: () => api(`/api/jobs/${id}/reveal`, { method: "POST" }).catch((e) => toast(e.message)),
    }, icon("i-folder"), "Show in folder"));
}

function viewer(job) {
  const pages = job.result.pages || [];
  if (!pages.length) return h("p", { class: "notice", style: "margin-top:24px" }, "No page preview was drawn. Download the sheet music for MuseScore to see the score.");
  const levels = [0.6, 0.75, 0.9, 1, 1.25, 1.5, 2];
  let zoom = 1; // 1 = fit
  const sheets = h("div", { class: "sheets" }, ...pages.map((_, i) => h("a", {
    class: "sheet", href: `/api/jobs/${job.id}/pages/${i + 1}`, target: "_blank", rel: "noopener",
    title: "Open this page full size",
  }, h("img", { src: `/api/jobs/${job.id}/pages/${i + 1}`, alt: `Page ${i + 1} of ${pages.length}`, loading: i ? "lazy" : "eager" }))));
  const out = h("button", { type: "button", class: "level", title: "Fit to width", onclick: () => { zoom = 1; apply(); } }, "Fit width");
  function apply() {
    sheets.style.width = zoom === 1 ? "" : `${Math.round(880 * zoom)}px`;
    sheets.style.maxWidth = zoom === 1 ? "880px" : "none";
    out.textContent = zoom === 1 ? "Fit width" : `${Math.round(zoom * 100)}%`;
  }
  const step = (d) => { const i = levels.indexOf(zoom); zoom = levels[Math.min(levels.length - 1, Math.max(0, (i < 0 ? 3 : i) + d))]; apply(); };
  apply();
  return h("section", { class: "viewer", "aria-labelledby": "score-h" },
    h("div", { class: "viewer-bar" },
      h("h2", { id: "score-h" }, pages.length === 1 ? "Sheet music, 1 page" : `Sheet music, ${pages.length} pages`),
      h("div", { class: "zoom", role: "group", "aria-label": "Zoom" },
        h("button", { type: "button", onclick: () => step(-1), "aria-label": "Zoom out" }, "−"),
        out,
        h("button", { type: "button", onclick: () => step(1), "aria-label": "Zoom in" }, "+"))),
    h("div", { class: "desk" }, sheets),
    h("p", { class: "tap-hint" }, "Select a page to open it full size."));
}

function adjustPanel(job, open) {
  const form = optionsForm({ ...job.options, title: job.title }, { prefix: `adj`, showTitle: true });
  const err = h("div", { class: "notice error", role: "alert", hidden: true, style: "margin-top:14px" });
  const go = h("button", { type: "button", class: "btn btn-primary" }, "Redo with these settings");
  go.addEventListener("click", async () => {
    const problem = form.validate();
    if (problem) { err.textContent = problem; err.hidden = false; return; }
    go.disabled = true;
    const fd = new FormData();
    fd.append("from_job", job.id);
    fd.append("options", JSON.stringify(form.get()));
    try {
      const nj = await api("/api/jobs", { method: "POST", body: fd });
      rememberId(nj.id);
      state.known[nj.id] = nj.state;
      location.hash = `#/job/${nj.id}`;
      refreshLibrary();
    } catch (e) { err.textContent = e.message; err.hidden = false; go.disabled = false; }
  });
  const d = h("details", { class: "more adjust", open: open || null },
    h("summary", {}, icon("i-chevron"), open ? "Change the settings" : "Not quite right? Change the settings and redo it"),
    h("p", { class: "hint muted", style: "margin:0" }, "Uses the same recording. This version stays in your library."),
    form.el,
    h("div", { class: "submit-row", style: "border-top:0;margin-top:20px;padding-bottom:22px" }, go),
    err);
  return d;
}

function deleteRow(job) {
  return h("div", { class: "danger-zone" }, h("button", {
    class: "btn btn-quiet btn-danger",
    onclick: async () => {
      if (!(await confirmDialog())) return;
      try {
        await api(`/api/jobs/${job.id}`, { method: "DELETE" });
        forgetId(job.id);
        delete state.known[job.id];
        toast(`Deleted ${job.title}`);
        location.hash = "#/";
        refreshLibrary();
      } catch (e) { toast(e.message); }
    },
  }, "Delete from library"));
}

function confirmDialog() {
  const dlg = $("#confirm");
  return new Promise((resolve) => {
    const ok = $("#confirm-ok");
    const done = (v) => { ok.removeEventListener("click", yes); dlg.removeEventListener("close", no); if (dlg.open) dlg.close(); resolve(v); };
    const yes = () => done(true);
    const no = () => done(false);
    ok.addEventListener("click", yes);
    dlg.addEventListener("close", no);
    dlg.showModal();
  });
}

/* ---------- chrome ---------- */
function closeRail() {
  document.body.classList.remove("rail-open");
  $("#scrim").hidden = true;
  $("#menu-toggle").setAttribute("aria-expanded", "false");
}
function setupChrome() {
  // One document-wide handler closes whichever menu is open (adding one per page
  // view leaked a listener every time a result was opened).
  document.addEventListener("click", (e) => { if (state.closeMenus) state.closeMenus(e); });
  $("#menu-toggle").addEventListener("click", () => {
    const open = !document.body.classList.contains("rail-open");
    document.body.classList.toggle("rail-open", open);
    $("#scrim").hidden = !open;
    $("#menu-toggle").setAttribute("aria-expanded", String(open));
  });
  $("#scrim").addEventListener("click", closeRail);
  $("#help-btn").addEventListener("click", () => $("#help").showModal());
  document.querySelectorAll("dialog [data-close]").forEach((b) => b.addEventListener("click", () => b.closest("dialog").close()));
  $("#help-limit").textContent = `${state.info.max_upload_mb} MB` + (state.info.max_minutes ? ` and ${state.info.max_minutes} minutes` : "");
  if (state.info.public) {
    $("#help-where").textContent = "This is the online version. Your recordings and sheet music are deleted after a day, and only this browser can see them. Download anything you want to keep.";
    $("#rail-foot").textContent = "Only this browser can see your library. Files are deleted after a day.";
  } else {
    $("#help-where").textContent = `Everything stays on this computer, in ${state.info.library}. Each transcription has its own folder there.`;
    $("#rail-foot").textContent = `Saved in ${state.info.library}`;
    const quit = $("#quit-btn");
    quit.hidden = false;
    quit.addEventListener("click", async () => {
      try { await api("/api/shutdown", { method: "POST" }); } catch (_) { /* already gone */ }
      clearTimeout(state.libTimer); clearTimeout(state.jobTimer);
      document.body.replaceChildren(h("main", { class: "main" }, h("div", { class: "page" },
        h("h1", { class: "headline" }, "partscribe has closed"),
        h("p", { class: "lede" }, "You can close this tab. Your sheet music is saved. To open partscribe again, double-click the Start file."))));
    });
  }
}

async function boot() {
  try { state.info = await api("/api/info"); }
  catch (e) {
    $("#main").replaceChildren(h("div", { class: "page" }, h("h1", { class: "headline" }, "partscribe isn't running"),
      h("p", { class: "lede" }, "Start it again with the Start file, then reload this page.")));
    return;
  }
  setupChrome();
  window.addEventListener("hashchange", route);
  await refreshLibrary();
  route();
}

boot();
