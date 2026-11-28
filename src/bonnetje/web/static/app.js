// bonnetje web UI: plain ES module, no build step.

const $ = (sel) => document.querySelector(sel);

// ------------------------------------------------------------------ API

async function api(method, url, body, { raw = false } = {}) {
  const res = await fetch(url, {
    method,
    headers: body !== undefined ? { "Content-Type": "application/json" } : {},
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw await failure(res);
  if (raw) return res.blob();
  return res.status === 204 ? null : res.json();
}

async function failure(res) {
  let info = { detail: `${res.status} ${res.statusText}` };
  try { info = await res.json(); } catch { /* not JSON */ }
  const err = new Error(formatDetail(info.detail));
  err.block = info.block;
  err.status = res.status;
  return err;
}

async function uploadImage(file) {
  const res = await fetch("/api/images", {
    method: "POST",
    headers: { "Content-Type": file.type || "application/octet-stream" },
    body: file,
  });
  if (!res.ok) throw await failure(res);
  return (await res.json()).id;
}

function formatDetail(detail) {
  if (Array.isArray(detail)) {
    return detail.map((d) => `${(d.loc || []).slice(1).join(".")}: ${d.msg}`).join("; ");
  }
  return String(detail);
}

// ------------------------------------------------------------------ block types

const BLOCKS = {
  text: { label: "Text", make: () => ({ type: "text", text: "", align: "left", bold: false, underline: false, invert: false, font: "a", width: 1, height: 1 }) },
  text_image: { label: "Text as image", make: () => ({ type: "text_image", text: "", align: "center", bold: false, italic: false, underline: false, invert: false, family: "sans", size: 32 }) },
  image: { label: "Picture", make: () => ({ type: "image", image: "", align: "center", width: 0, mode: "dither", threshold: 128 }) },
  table: { label: "Table", make: () => ({ type: "table", rows: [["Item", "Qty", "Price"], ["", "", ""]], header: true, separator: true, columns_align: ["left", "right", "right"], columns_weight: [], font: "a" }) },
  barcode: { label: "Barcode", make: () => ({ type: "barcode", data: "", symbology: "code128", module_width: 2, height: 80, show_text: true, align: "center" }) },
  qr: { label: "QR code", make: () => ({ type: "qr", data: "", module_size: 6, error_correction: "M", align: "center" }) },
  divider: { label: "Divider", make: () => ({ type: "divider", char: "-" }) },
  feed: { label: "Blank lines", make: () => ({ type: "feed", lines: 1 }) },
};

const emptyDoc = () => ({ id: null, name: "Untitled", cut: true, blocks: [BLOCKS.text.make()] });

// ------------------------------------------------------------------ state

const state = {
  doc: emptyDoc(),
  docs: [],
  dirty: false,
  errorBlock: null,
  warnBlocks: new Set(),
};

function markDirty() {
  state.dirty = true;
  $("#dirty").hidden = false;
  schedulePreview();
}

function setClean() {
  state.dirty = false;
  $("#dirty").hidden = true;
}

// ------------------------------------------------------------------ DOM helpers

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (k === "value") node.value = v;
    else if (k in node && typeof v !== "string") node[k] = v;
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) if (c !== null && c !== undefined && c !== false) node.append(c);
  return node;
}

// Controls bound to a property of a block. They mutate state and never re-render
// the list, so typing keeps focus.
const ctl = {
  textarea(b, key, placeholder) {
    return el("textarea", {
      rows: Math.min(8, Math.max(2, (b[key] || "").split("\n").length)),
      placeholder, value: b[key] ?? "",
      oninput: (e) => { b[key] = e.target.value; markDirty(); },
    });
  },
  input(b, key, attrs = {}) {
    return el("input", {
      type: "text", value: b[key] ?? "", ...attrs,
      oninput: (e) => { b[key] = e.target.value; markDirty(); },
    });
  },
  number(b, key, label, min, max) {
    return el("label", {}, label, el("input", {
      type: "number", min, max, value: b[key],
      oninput: (e) => {
        const v = parseInt(e.target.value, 10);
        if (!Number.isNaN(v)) { b[key] = Math.min(max, Math.max(min, v)); markDirty(); }
      },
    }));
  },
  select(b, key, label, options) {
    const sel = el("select", { onchange: (e) => { b[key] = coerce(e.target.value, b[key]); markDirty(); } },
      options.map(([v, text]) => el("option", { value: String(v), selected: String(b[key]) === String(v) }, text)));
    return label ? el("label", {}, label, sel) : sel;
  },
  check(b, key, label) {
    return el("label", {}, el("input", {
      type: "checkbox", checked: !!b[key],
      onchange: (e) => { b[key] = e.target.checked; markDirty(); },
    }), label);
  },
  toggles(b, items) {
    return el("div", { class: "seg" }, items.map(([key, text, cls, title]) => {
      const btn = el("button", {
        type: "button", class: `${cls} ${b[key] ? "on" : ""}`, title,
        onclick: () => { b[key] = !b[key]; btn.classList.toggle("on", b[key]); markDirty(); },
      }, text);
      return btn;
    }));
  },
  align(b, key = "align") {
    const opts = [["left", "⇤", "Align left"], ["center", "↔", "Center"], ["right", "⇥", "Align right"]];
    const wrap = el("div", { class: "seg", title: "Alignment" });
    for (const [v, text, title] of opts) {
      const btn = el("button", {
        type: "button", class: b[key] === v ? "on" : "", title,
        onclick: () => {
          b[key] = v;
          wrap.querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === btn));
          markDirty();
        },
      }, text);
      wrap.append(btn);
    }
    return wrap;
  },
};

function coerce(value, previous) {
  return typeof previous === "number" ? Number(value) : value;
}

const invChip = () => el("span", { class: "chip" }, "A");

const SIZES = [1, 2, 3, 4, 5, 6, 7, 8].map((n) => [n, `${n}×`]);

// ------------------------------------------------------------------ block editors

const editors = {
  text: (b) => [
    ctl.textarea(b, "text", "Text printed with the printer's own font…"),
    el("div", { class: "row" },
      ctl.toggles(b, [["bold", "B", "fmt-b", "Bold"], ["underline", "U", "fmt-u", "Underline"], ["invert", invChip(), "", "White on black"]]),
      ctl.align(b),
      ctl.select(b, "font", "Font", [["a", "A (normal)"], ["b", "B (small)"]]),
      ctl.select(b, "width", "Width", SIZES),
      ctl.select(b, "height", "Height", SIZES),
    ),
  ],
  text_image: (b) => [
    ctl.textarea(b, "text", "Text rendered as an image — any size, italics, any characters…"),
    el("div", { class: "row" },
      ctl.toggles(b, [["bold", "B", "fmt-b", "Bold"], ["italic", "I", "fmt-i", "Italic"], ["underline", "U", "fmt-u", "Underline"], ["invert", invChip(), "", "White on black"]]),
      ctl.align(b),
      ctl.select(b, "family", "Font", [["sans", "Sans"], ["serif", "Serif"], ["mono", "Mono"]]),
      ctl.number(b, "size", "Size", 8, 300),
    ),
  ],
  image: (b) => imageEditor(b),
  barcode: (b) => [
    ctl.input(b, "data", { class: "data-input mono", placeholder: "Barcode data, e.g. 4006381333931" }),
    el("div", { class: "row" },
      ctl.select(b, "symbology", "Type", [["code128", "Code 128"], ["ean13", "EAN-13"], ["ean8", "EAN-8"], ["upca", "UPC-A"], ["code39", "Code 39"], ["itf", "ITF"], ["codabar", "Codabar"]]),
      ctl.select(b, "module_width", "Bar width", [1, 2, 3, 4, 5, 6].map((n) => [n, `${n} dot${n > 1 ? "s" : ""}`])),
      ctl.number(b, "height", "Height", 10, 400),
      ctl.check(b, "show_text", "Show text"),
      ctl.align(b),
    ),
  ],
  qr: (b) => [
    ctl.textarea(b, "data", "QR content: URL, text, WiFi config…"),
    el("div", { class: "row" },
      ctl.number(b, "module_size", "Module size", 1, 20),
      ctl.select(b, "error_correction", "Error correction", [["L", "L (7%)"], ["M", "M (15%)"], ["Q", "Q (25%)"], ["H", "H (30%)"]]),
      ctl.align(b),
    ),
  ],
  table: (b) => [tableEditor(b),
    el("div", { class: "row" },
      el("button", { type: "button", onclick: () => { b.rows.push(Array(ncols(b)).fill("")); markDirty(); renderBlocks(); } }, "+ Row"),
      el("button", { type: "button", onclick: () => { b.rows.forEach((r) => r.push("")); b.columns_align.push("right"); markDirty(); renderBlocks(); } }, "+ Column"),
      ctl.check(b, "header", "First row is header"),
      ctl.check(b, "separator", "Line under header"),
      ctl.select(b, "font", "Font", [["a", "A (normal)"], ["b", "B (small)"]]),
    ),
  ],
  divider: (b) => [
    el("div", { class: "row" },
      el("label", {}, "Character", ctl.input(b, "char", { maxlength: 1, size: 2, class: "mono", style: "width:44px;text-align:center" })),
      el("span", { class: "hint" }, "repeated across the full width"),
    ),
  ],
  feed: (b) => [el("div", { class: "row" }, ctl.number(b, "lines", "Lines", 1, 20))],
};

// ------------------------------------------------------------------ pictures

function imageFromTransfer(dt) {
  if (!dt) return null;
  const files = [...(dt.files || [])].filter((f) => f.type.startsWith("image/"));
  if (files.length) return files[0];
  const item = [...(dt.items || [])].find((i) => i.kind === "file" && i.type.startsWith("image/"));
  return item ? item.getAsFile() : null;
}

async function uploadInto(b, file) {
  toast("Uploading image…");
  try {
    b.image = await uploadImage(file);
    markDirty();
    renderBlocks();
    toast("Image added");
  } catch (err) {
    toast(err.message, true);
  }
}

function addImageBlock(file) {
  const b = BLOCKS.image.make();
  state.doc.blocks.push(b);
  renderBlocks();
  $("#blocks").lastElementChild?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  uploadInto(b, file);
}

function imageEditor(b) {
  const picker = el("input", {
    type: "file", accept: "image/*", hidden: true,
    onchange: (e) => { if (e.target.files[0]) uploadInto(b, e.target.files[0]); },
  });
  const missing = () => el("div", { class: "missing" },
    "⚠ The image file is missing, so a placeholder will be printed. Choose, drop or paste a new image.");
  const zone = el("div", {
    class: "dropzone", tabindex: "0", title: "Click to choose an image",
    onclick: () => picker.click(),
    onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); picker.click(); } },
    ondragover: (e) => { e.preventDefault(); e.stopPropagation(); zone.classList.add("over"); },
    ondragleave: () => zone.classList.remove("over"),
    ondrop: (e) => {
      e.preventDefault(); e.stopPropagation(); zone.classList.remove("over");
      const file = imageFromTransfer(e.dataTransfer);
      if (file) uploadInto(b, file); else toast("That is not an image", true);
    },
  },
    b.image
      ? el("img", { class: "thumb", alt: "", src: `/api/images/${b.image}`, onerror: (e) => e.target.replaceWith(missing()) })
      : el("div", { class: "drop-hint" }, el("strong", {}, "Choose an image"), " — or drop one here, or click here and paste with Ctrl/⌘+V"),
    picker,
  );

  const threshold = el("input", {
    type: "range", min: 1, max: 254, value: b.threshold, disabled: b.mode !== "threshold",
    title: "Lighter ← → darker",
    oninput: (e) => { b.threshold = Number(e.target.value); markDirty(); },
  });
  const mode = el("select", {
    onchange: (e) => { b.mode = e.target.value; threshold.disabled = b.mode !== "threshold"; markDirty(); },
  }, [["dither", "Dither (photos)"], ["threshold", "Threshold (logos, text)"]]
    .map(([v, t]) => el("option", { value: v, selected: b.mode === v }, t)));

  return [zone, el("div", { class: "row" },
    el("label", {}, "Width", el("input", {
      type: "number", min: 0, max: 4096, placeholder: "auto", value: b.width ? String(b.width) : "",
      title: "Printed width in dots. Empty = original size, shrunk to fit the paper.",
      oninput: (e) => { const v = parseInt(e.target.value, 10); b.width = Number.isNaN(v) ? 0 : Math.max(0, Math.min(4096, v)); markDirty(); },
    }), el("span", { class: "hint" }, "dots")),
    el("label", {}, "Style", mode),
    el("label", {}, "Level", threshold),
    ctl.align(b),
  )];
}

const ncols = (b) => Math.max(1, ...b.rows.map((r) => r.length));

function tableEditor(b) {
  const n = ncols(b);
  b.rows.forEach((r) => { while (r.length < n) r.push(""); });
  while (b.columns_align.length < n) b.columns_align.push(b.columns_align.length === 0 ? "left" : "right");

  const head = el("tr", {}, Array.from({ length: n }, (_, c) => el("td", {},
    el("div", { class: "colhead" },
      ctl.select(b.columns_align, c, null, [["left", "⇤ left"], ["center", "↔ center"], ["right", "⇥ right"]]),
      n > 1 && el("button", {
        type: "button", class: "x", title: "Remove column",
        onclick: () => { b.rows.forEach((r) => r.splice(c, 1)); b.columns_align.splice(c, 1); b.columns_weight = []; markDirty(); renderBlocks(); },
      }, "×"),
    ))), el("td"));

  const body = b.rows.map((row, r) => el("tr", { class: b.header && r === 0 ? "header-row" : "" },
    row.map((_, c) => el("td", {}, ctl.input(row, c))),
    el("td", {}, b.rows.length > 1 && el("button", {
      type: "button", class: "x", title: "Remove row",
      onclick: () => { b.rows.splice(r, 1); markDirty(); renderBlocks(); },
    }, "×")),
  ));
  return el("table", { class: "table-edit" }, el("tbody", {}, head, body));
}

function renderBlocks() {
  const root = $("#blocks");
  root.replaceChildren();
  const blocks = state.doc.blocks;
  if (!blocks.length) {
    root.append(el("div", { class: "placeholder" }, "Empty receipt — add a block below."));
    return;
  }
  blocks.forEach((b, i) => {
    const move = (d) => { const j = i + d; [blocks[i], blocks[j]] = [blocks[j], blocks[i]]; markDirty(); renderBlocks(); };
    const cls = ["block", state.errorBlock === i && "error", state.warnBlocks.has(i) && "warn"].filter(Boolean).join(" ");
    root.append(el("div", { class: cls, "data-index": i, "data-type": b.type },
      el("div", { class: "block-head" },
        el("span", { class: "block-type" }, BLOCKS[b.type]?.label ?? b.type),
        el("button", { type: "button", title: "Move up", disabled: i === 0, onclick: () => move(-1) }, "↑"),
        el("button", { type: "button", title: "Move down", disabled: i === blocks.length - 1, onclick: () => move(1) }, "↓"),
        el("button", { type: "button", title: "Duplicate", onclick: () => { blocks.splice(i + 1, 0, structuredClone(b)); markDirty(); renderBlocks(); } }, "⧉"),
        el("button", { type: "button", title: "Remove", onclick: () => { blocks.splice(i, 1); markDirty(); renderBlocks(); } }, "✕"),
      ),
      (editors[b.type] ?? (() => []))(b),
    ));
  });
}

// ------------------------------------------------------------------ preview

let previewTimer = null;
let previewSeq = 0;
let previewUrl = null;

function schedulePreview(delay = 300) {
  clearTimeout(previewTimer);
  previewTimer = setTimeout(updatePreview, delay);
}

async function updatePreview() {
  const seq = ++previewSeq;
  $("#paper").classList.add("loading");
  try {
    const res = await fetch("/api/preview", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(state.doc),
    });
    if (!res.ok) throw await failure(res);
    const warnings = JSON.parse(res.headers.get("X-Bonnetje-Warnings") || "[]");
    const blob = await res.blob();
    if (seq !== previewSeq) return;
    showWarnings(warnings);
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = URL.createObjectURL(blob);
    $("#preview").src = previewUrl;
    showBlockError(null);
  } catch (err) {
    if (seq !== previewSeq) return;
    showBlockError(err);
  } finally {
    if (seq === previewSeq) $("#paper").classList.remove("loading");
  }
}

function showWarnings(warnings) {
  const box = $("#preview-warn");
  box.hidden = !warnings.length;
  box.replaceChildren(...warnings.map((w) => el("div", {}, `⚠ Block ${w.block + 1}: ${w.message}`)));
  state.warnBlocks = new Set(warnings.map((w) => w.block));
  document.querySelectorAll(".block").forEach((n) => n.classList.toggle("warn", state.warnBlocks.has(Number(n.dataset.index))));
}

function showBlockError(err) {
  const box = $("#preview-error");
  box.hidden = !err;
  box.textContent = err ? (err.block !== undefined ? `Block ${err.block + 1}: ${err.message}` : err.message) : "";
  const idx = err?.block ?? null;
  if (idx !== state.errorBlock) {
    state.errorBlock = idx;
    document.querySelectorAll(".block").forEach((n) => n.classList.toggle("error", Number(n.dataset.index) === idx));
  }
}

// ------------------------------------------------------------------ documents

async function refreshList() {
  state.docs = await api("GET", "/api/documents");
  const list = $("#doc-list");
  list.replaceChildren();
  if (!state.docs.length) list.append(el("li", { class: "empty" }, "Nothing saved yet"));
  for (const d of state.docs) {
    list.append(el("li", {
      class: d.id === state.doc.id ? "active" : "", title: d.name,
      onclick: () => openDoc(d.id),
    }, d.name || "Untitled"));
  }
}

function loadIntoEditor(doc) {
  state.doc = doc;
  state.errorBlock = null;
  $("#doc-name").value = doc.name;
  $("#doc-cut").checked = !!doc.cut;
  if (doc.id) localStorage.setItem("bonnetje:last", doc.id); else localStorage.removeItem("bonnetje:last");
  history.replaceState(null, "", doc.id ? `#${doc.id}` : location.pathname);
  setClean();
  renderBlocks();
  updatePreview();
  refreshList();
}

function confirmDiscard() {
  return !state.dirty || confirm("Discard unsaved changes?");
}

async function openDoc(id) {
  if (id === state.doc.id || !confirmDiscard()) return;
  try {
    loadIntoEditor(await api("GET", `/api/documents/${id}`));
  } catch (err) {
    toast(err.message, true);
  }
}

async function save({ copy = false } = {}) {
  try {
    const doc = state.doc;
    const saved = doc.id && !copy
      ? await api("PUT", `/api/documents/${doc.id}`, doc)
      : await api("POST", "/api/documents", { ...doc, name: copy ? `${doc.name} (copy)` : doc.name });
    loadIntoEditor(saved);
    toast(copy ? "Saved as a copy" : "Saved");
  } catch (err) {
    toast(err.message, true);
  }
}

async function remove() {
  const { id, name } = state.doc;
  if (!id) { loadIntoEditor(emptyDoc()); return; }
  if (!confirm(`Delete “${name}”?`)) return;
  try {
    await api("DELETE", `/api/documents/${id}`);
    loadIntoEditor(emptyDoc());
    toast("Deleted");
  } catch (err) {
    toast(err.message, true);
  }
}

async function printDoc() {
  const btn = $("#btn-print");
  btn.disabled = true;
  btn.textContent = "Printing…";
  try {
    const res = await api("POST", "/api/print", state.doc);
    if (res.warnings?.length) toast(`Printed with ${res.warnings.length} warning(s): ${res.warnings[0].message}`, true);
    else toast("Sent to printer");
  } catch (err) {
    if (err.block !== undefined) showBlockError(err);
    toast(err.message, true);
  } finally {
    btn.disabled = false;
    btn.textContent = "Print";
  }
}

async function downloadBin(e) {
  e.preventDefault();
  try {
    const blob = await api("POST", "/api/escpos", state.doc, { raw: true });
    const a = el("a", { href: URL.createObjectURL(blob), download: `${state.doc.name || "bonnetje"}.bin` });
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  } catch (err) {
    toast(err.message, true);
  }
}

// ------------------------------------------------------------------ settings

let settingsData = null;

const getPath = (obj, path) => path.split(".").reduce((o, k) => o?.[k], obj);
function setPath(obj, path, value) {
  const keys = path.split(".");
  const last = keys.pop();
  keys.reduce((o, k) => (o[k] ??= {}), obj)[last] = value;
}

async function openSettings() {
  const data = await api("GET", "/api/settings");
  settingsData = data.settings;
  const form = $("#settings-form");
  for (const input of form.querySelectorAll("[name]")) input.value = getPath(settingsData, input.name) ?? "";
  $("#font-report").replaceChildren(...Object.entries(data.fonts).map(([k, v]) => el("li", {}, `${k}: ${v}`)));
  $("#settings-msg").textContent = `Settings file: ${data.home}/config.toml`;
  $("#settings").showModal();
}

function readSettingsForm() {
  const out = structuredClone(settingsData);
  for (const input of $("#settings-form").querySelectorAll("[name]")) {
    setPath(out, input.name, input.type === "number" ? Number(input.value) : input.value.trim());
  }
  return out;
}

async function saveSettings({ close = true } = {}) {
  const msg = $("#settings-msg");
  try {
    const data = await api("PUT", "/api/settings", readSettingsForm());
    settingsData = data.settings;
    $("#font-report").replaceChildren(...Object.entries(data.fonts).map(([k, v]) => el("li", {}, `${k}: ${v}`)));
    if (close) { $("#settings").close(); toast("Settings saved"); }
    updatePreview();
    return true;
  } catch (err) {
    msg.textContent = err.message;
    return false;
  }
}

async function settingsAction(url, okText) {
  const msg = $("#settings-msg");
  if (!(await saveSettings({ close: false }))) return;
  msg.textContent = "Working…";
  try {
    const res = await api("POST", url);
    msg.textContent = res.message || okText;
  } catch (err) {
    msg.textContent = err.message;
  }
}

// ------------------------------------------------------------------ misc

let toastTimer = null;
function toast(text, isError = false) {
  const t = $("#toast");
  t.textContent = text;
  t.classList.toggle("err", isError);
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, isError ? 6000 : 2200);
}

function bind() {
  $("#doc-name").addEventListener("input", (e) => { state.doc.name = e.target.value; markDirty(); });
  $("#doc-cut").addEventListener("change", (e) => { state.doc.cut = e.target.checked; markDirty(); });
  $("#btn-new").addEventListener("click", () => { if (confirmDiscard()) loadIntoEditor(emptyDoc()); });
  $("#btn-save").addEventListener("click", () => save());
  $("#btn-copy").addEventListener("click", () => save({ copy: true }));
  $("#btn-delete").addEventListener("click", remove);
  $("#btn-print").addEventListener("click", printDoc);
  $("#btn-bin").addEventListener("click", downloadBin);
  $("#btn-settings").addEventListener("click", openSettings);
  $("#btn-settings-save").addEventListener("click", () => saveSettings());
  $("#btn-check").addEventListener("click", () => settingsAction("/api/printer/check"));
  $("#btn-testpage").addEventListener("click", () => settingsAction("/api/printer/test-page", "Test page sent"));
  $("#btn-cptest").addEventListener("click", () => settingsAction("/api/printer/codepage-test",
    "Sent. Find the line that reads correctly, then set the init sequence's last byte (ESC t n, e.g. \\x11 for 17) and the encoding to match."));

  document.querySelectorAll("[data-add]").forEach((btn) => btn.addEventListener("click", () => {
    state.doc.blocks.push(BLOCKS[btn.dataset.add].make());
    markDirty();
    renderBlocks();
    const last = $("#blocks").lastElementChild;
    last?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    last?.querySelector("textarea, input")?.focus();
  }));

  window.addEventListener("paste", (e) => {
    const file = imageFromTransfer(e.clipboardData);
    if (!file) return;
    const active = document.activeElement;
    // Pasting into a text field with text on the clipboard: let the text paste happen.
    if (active?.matches?.("input, textarea") && e.clipboardData.types.includes("text/plain")) return;
    e.preventDefault();
    const card = active?.closest?.('.block[data-type="image"]');
    const target = card ? state.doc.blocks[Number(card.dataset.index)] : null;
    if (target) uploadInto(target, file); else addImageBlock(file);
  });
  const editor = $(".editor");
  editor.addEventListener("dragover", (e) => { if ([...e.dataTransfer.types].includes("Files")) e.preventDefault(); });
  editor.addEventListener("drop", (e) => {
    const file = imageFromTransfer(e.dataTransfer);
    if (!file) return;
    e.preventDefault();
    addImageBlock(file);
  });

  window.addEventListener("keydown", (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key === "s") { e.preventDefault(); save(); }
  });
  window.addEventListener("beforeunload", (e) => { if (state.dirty) e.preventDefault(); });
}

async function init() {
  bind();
  const last = location.hash.slice(1) || localStorage.getItem("bonnetje:last");
  if (last) {
    try { loadIntoEditor(await api("GET", `/api/documents/${last}`)); return; } catch { /* gone */ }
  }
  loadIntoEditor(emptyDoc());
}

init();
