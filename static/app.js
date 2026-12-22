"use strict";
const $ = (id) => document.getElementById(id);
const form = $("settings");
const radio = (name) => form.elements.namedItem(name).value;
const gridFields = {
  rows: "Rows",
  columns: "Columns",
  left: "Left (pt)",
  top: "Top (pt)",
  item_width: "Item width (pt)",
  item_height: "Item height (pt)",
  page_width: "Page width (pt)",
  page_height: "Page height (pt)",
  start_count: "First page number",
};
let config,
  clip,
  page = 1,
  zoom = 1,
  busy = false,
  request = 0,
  transfer,
  timer,
  jobId,
  pollTimer;
const count = (n) => n.toLocaleString();
function message(text = "") {
  $("error").hidden = !text;
  $("error").textContent = text;
}
async function api(route, data, signal) {
  const headers = { "X-Reprint": "1", "Content-Type": "application/json" };
  const response = await fetch("/api/" + route, {
    headers,
    signal,
    method: data ? "POST" : "GET",
    body: data && JSON.stringify(data),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "The request failed.");
  return result;
}

function resetGrid() {
  const preset = config.layouts[$("preset").value];
  for (const key in gridFields) $("grid-" + key).value = preset[key];
}
function initGrid() {
  for (const name of config.presets) {
    const [paper, grid] = name.split("-");
    $("preset").add(
      new Option(paper.replace("x", " × ") + " in   ·   " + grid.replace("x", " × "), name),
    );
  }
  $("preset").value = config.default;
  for (const [key, title] of Object.entries(gridFields)) {
    const label = document.createElement("label"),
      field = document.createElement("input");
    label.textContent = title;
    field.type = "number";
    field.required = true;
    field.id = "grid-" + key;
    const dimension = key.includes("width") || key.includes("height");
    const offset = key === "left" || key === "top";
    field.step = dimension || offset ? "any" : "1";
    field.min = dimension ? "0.1" : offset ? "-1440" : key === "start_count" ? "0" : "1";
    field.max = dimension || offset ? "1440" : key === "start_count" ? "999999" : "100";
    label.append(field);
    $("overrides").append(label);
  }
  resetGrid();
}
function settings() {
  const data = {
    mode: radio("mode"),
    path: $("path").value.trim(),
    first: Number($("firstFrame").value) || 1,
    optimize: $("optimize").checked,
    step: Number($("step").value),
    output: $("output").value.trim(),
    keep: $("keep").checked,
    printer: $("printer").checked,
    format: radio("format"),
    dpi: radio("format") === "tiff" ? Number($("dpi").value) : 600,
  };
  if ($("lastFrame").value) data.last = Number($("lastFrame").value);
  if (data.optimize) data.dpi = 600;
  if (clip?.drop_id) data.drop_id = clip.drop_id;
  if (data.mode !== "grid") data.fit = radio("fit");
  if (data.mode === "16mm") {
    Object.assign(data, { rows: Number($("rows").value), film: $("film").value });
  } else if (data.mode === "35mm") {
    data.perf = Number(radio("perf"));
  } else {
    data.preset = $("preset").value;
    for (const key in gridFields) data[key] = Number($("grid-" + key).value);
  }
  return data;
}
function layout(data) {
  const preset = config.layouts[data.film || data.perf || data.preset];
  const sheet = { ...preset };
  for (const key in gridFields) {
    if (
      key in data &&
      $("inputs").querySelector("#" + (data.preset ? "grid-" : "") + key).validity.valid
    )
      sheet[key] = data[key];
  }
  return sheet;
}
function showGroup(id, visible) {
  $(id).hidden = !visible;
  for (const input of $(id).querySelectorAll("input,select")) input.disabled = !visible;
}
function refresh() {
  if (!config) return;
  const data = settings();
  showGroup("small", data.mode === "16mm");
  showGroup("large", data.mode === "35mm");
  showGroup("frameFit", data.mode !== "grid");
  showGroup("grid", data.mode === "grid");
  showGroup("resolution", data.format === "tiff" && !data.optimize);
  $("sizeHint").hidden = !data.optimize;
  $("lastFrame").min = data.first;
  $("start").querySelector("span").textContent = data.format === "pdf" ? "Export PDF" : "Export TIFFs";
  $("start").disabled = !clip || busy;
  $("output").placeholder =
    clip?.drop_id || clip?.path === config.sample
      ? "New folder in " + $("defaultFolder").textContent
      : "New folder beside video";
  draw(true);
}
function frameFit(fit, sheet) {
  const ratio = clip.display_aspect;
  const cell = sheet.item_width / sheet.item_height;
  return {
    fx: fit === "crop" ? Math.min(1, cell / ratio) : 1,
    fy: fit === "crop" ? Math.min(1, ratio / cell) : 1,
    pad: fit === "pad" ? cell / ratio : 1,
  };
}
function draw(anchor = false) {
  if (!config || !clip) return;
  const data = settings(),
    s = layout(data);
  const { page_width: pw, page_height: ph, item_width: w, item_height: h } = s;
  const capacity = s.rows * s.columns;
  const { total, pages, step, first, images } = preparePage(data, s, anchor === true);
  const start = (page - 1) * capacity;
  const estimated = clip.estimated || !clip.frames;
  // Source fractions keep the crop centered even when thumbnail dimensions are rounded.
  const { fx, fy, pad } = frameFit(data.fit, s);
  const height = h * pad;
  const margin = parseFloat(getComputedStyle($("surface")).paddingLeft) * 2;
  const scale =
    Math.min(($("stage").clientWidth - margin) / pw, ($("stage").clientHeight - margin) / ph) * zoom;
  if (scale <= 0) return;
  const canvas = $("paper");
  const density = Math.min(scale * Math.max(2, devicePixelRatio), 4096 / Math.max(pw, ph));
  canvas.width = Math.max(1, Math.round(pw * density));
  canvas.height = Math.max(1, Math.round(ph * density));
  canvas.style.width = pw * scale + "px";
  canvas.style.height = ph * scale + "px";
  const ctx = canvas.getContext("2d");
  ctx.scale(canvas.width / pw, canvas.height / ph);
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, pw, ph);
  if (!s.film) {
    ctx.fillStyle = "#111";
    ctx.font = "24px Helvetica, sans-serif";
    ctx.fillText(String(s.start_count + page - 1), 20, 47.23);
  }
  let clearance = Infinity;
  cells = [];
  for (let i = 0; i < Math.min(capacity, total - start); i++) {
    const col = s.film ? Math.floor(i / s.rows) : i % s.columns;
    const row = s.film ? i % s.rows : Math.floor(i / s.columns);
    const x = s.left + col * (w + s.gap),
      y = s.top + row * h + (h - height) / 2;
    const index = s.film ? total - start - i - 1 : start + i;
    const number = first + index * step;
    const image = images.get(number);
    cells.push({ number, x, y, w, height });
    clearance = Math.min(clearance, x, y, pw - x - w, ph - y - height);
    ctx.save();
    ctx.translate(x, s.film ? y + height : y);
    if (s.film) ctx.scale(1, -1);
    if (image) {
      const { naturalWidth: iw, naturalHeight: ih } = image;
      const sw = iw * fx,
        sh = ih * fy;
      ctx.drawImage(image, (iw - sw) / 2, (ih - sh) / 2, sw, sh, 0, 0, w, height);
    } else {
      ctx.fillStyle = "#e7e6e2";
      ctx.fillRect(0, 0, w, height);
    }
    ctx.restore();
  }
  if ($("guides").getAttribute("aria-pressed") === "true") {
    ctx.strokeStyle = "#db4917";
    ctx.lineWidth = 1 / scale;
    ctx.setLineDash([4, 3]);
    ctx.strokeRect(12.246, 12.246, pw - 24.492, ph - 24.492);
  }
  const selected = cells.find((cell) => cell.number === sheetFrame);
  if (selected && showCursor) {
    ctx.lineWidth = 2 / scale;
    ctx.setLineDash([]);
    ctx.strokeStyle = "#ff601c";
    ctx.strokeRect(selected.x, selected.y, w, height);
  }
  const alerts = [];
  if (clearance < 0) alerts.push("Layout runs off the page.");
  else if (data.printer && clearance < 12.246) alerts.push("Layout enters the printer margin.");
  if (height > h) alerts.push("Tall frames overlap in Pad mode.");
  $("description").classList.toggle("warn", alerts.length > 0);
  $("description").textContent =
    alerts.join(" ") ||
    (s.film
      ? "Reverse order · Vertical flip · Down columns"
      : "Forward order · Across rows · Numbered pages");
  $("jump").value = page;
  $("jump").max = pages;
  $("pages").textContent = "of " + (estimated ? "≈" : "") + count(pages);
  $("firstPage").disabled = $("prev").disabled = page <= 1;
  $("lastPage").disabled = $("next").disabled = page >= pages;
  $("paperSize").textContent = +(pw / 72).toFixed(3) + " × " + +(ph / 72).toFixed(3) + " in";
  $("capacity").textContent = count(capacity) + " frames / sheet";
  $("zoom").textContent = zoom === 1 ? "Fit" : Math.round(zoom * 100) + "%";
  $("minus").disabled = zoom <= 0.5;
  $("plus").disabled = zoom >= 4;
  $("stats").textContent = clip.frames
    ? (estimated ? "≈" : "") +
      count(total) +
      " frames · " +
      count(pages) +
      (pages === 1 ? " sheet" : " sheets")
    : "Frame count unknown";
  preflight(data, s, total, pages, height, fx, fy);
}
function setMedia(media) {
  clip = media;
  page = 1;
  resetPreview();
  $("clipName").textContent = clip?.path.split(config.platform === "win32" ? "\\" : "/").pop() || "";
  $("sample").textContent = transfer ? "Cancel" : clip ? "Clear" : "Use sample";
  if (clip) $("path").scrollLeft = $("path").scrollWidth;
  refresh();
}
function copyVideo(file) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    transfer = xhr;
    $("sample").textContent = "Cancel";
    xhr.open("POST", "/api/drop");
    xhr.setRequestHeader("X-Reprint", "1");
    xhr.setRequestHeader("X-Filename", encodeURIComponent(file.name));
    xhr.setRequestHeader("Content-Type", "application/octet-stream");
    xhr.responseType = "json";
    xhr.upload.onprogress = ({ loaded }) => {
      $("info").textContent =
        loaded < file.size
          ? "Copying locally · " + Math.floor((100 * loaded) / file.size) + "%"
          : "Reading video…";
    };
    xhr.onload = () => {
      if (xhr.status === 200 && xhr.response) resolve(xhr.response);
      else reject(new Error(xhr.response?.error || "Could not load the video."));
    };
    xhr.onabort = () => reject(new Error("Copy cancelled."));
    xhr.onerror = () =>
      reject(
        new Error(
          "Could not copy the video. Try choosing it with the folder button or pasting its path.",
        ),
      );
    xhr.send(file);
  });
}
function discard(media) {
  if (media?.drop_id) api("discard", { drop_id: media.drop_id }).catch(() => {});
}
async function readVideo(path, file) {
  const media = await (file ? copyVideo(file) : api("inspect", { path }));
  media.images = await decodeImages(media.thumbs);
  return media;
}
function inspect(delay = 0, file = null) {
  clearTimeout(timer);
  transfer?.abort();
  transfer = null;
  discard(clip);
  const id = ++request,
    path = $("path").value.trim();
  message();
  setMedia(null);
  $("info").classList.remove("invalid");
  $("info").textContent = path ? "Reading video…" : "MOV, MP4, MKV, WebM and more";
  if (!path) return;
  timer = setTimeout(async () => {
    try {
      const media = await readVideo(path, file);
      if (request !== id) return discard(media);
      transfer = null;
      setMedia(media);
      const time = Math.round(media.duration);
      const duration = Math.floor(time / 60) + ":" + String(time % 60).padStart(2, "0");
      $("info").textContent = [
        media.width + " × " + media.height,
        media.fps ? +media.fps.toFixed(3) + " fps" : "",
        time ? duration : "",
        media.codec.toUpperCase(),
      ]
        .filter(Boolean)
        .join(" · ");
    } catch (err) {
      if (request !== id) return;
      transfer = null;
      $("sample").textContent = "Use sample";
      $("info").textContent = err.message;
      $("info").classList.add("invalid");
    }
  }, delay);
}
function canDrop() {
  return config && !config.missing.length && !busy && !document.querySelector("dialog[open]");
}
function dragVideo(event) {
  if (!event.dataTransfer.types.includes("Files")) return;
  event.preventDefault();
  $("drop").hidden = !canDrop();
  event.dataTransfer.dropEffect = $("drop").hidden ? "none" : "copy";
}
window.addEventListener("dragenter", dragVideo);
window.addEventListener("dragover", dragVideo);
window.addEventListener("dragleave", (event) => {
  if (!event.relatedTarget) $("drop").hidden = true;
});
window.addEventListener("dragend", () => ($("drop").hidden = true));
window.addEventListener("drop", (event) => {
  $("drop").hidden = true;
  if (!event.dataTransfer.types.includes("Files")) return;
  event.preventDefault();
  if (!canDrop()) return;
  const files = event.dataTransfer.files;
  if (files.length !== 1) return message("Drop one video at a time.");
  if (!files[0].size) return message("Drop a nonempty video file.");
  $("path").value = files[0].name;
  inspect(0, files[0]);
});
async function pick(kind) {
  const button = kind === "video" ? $("browse") : $("destination");
  button.disabled = true;
  try {
    const { path } = await api("pick", { kind });
    if (path && !busy) {
      $(kind === "video" ? "path" : "output").value = path;
      if (kind === "video") inspect();
    }
  } catch (err) {
    message(err.message);
  } finally {
    button.disabled = false;
  }
}
function updateJob(status, initial = false) {
  clearTimeout(pollTimer);
  jobId = status.job_id;
  busy = ["reading", "extracting", "rendering"].includes(status.phase);
  $("inputs").disabled = busy;
  $("recipes").disabled = busy;
  $("preflight").hidden = busy || !clip;
  for (const id of ["markIn", "markOut", "fullLength"]) $(id).disabled = busy;
  $("progress").hidden = !busy;
  $("start").hidden = busy;
  $("start").disabled = busy || !clip;
  if (busy) {
    const verb = { reading: "Reading video", extracting: "Extracting", rendering: "Placing" }[
      status.phase
    ];
    $("phase").textContent =
      verb +
      (status.total ? " · " + count(status.count) + " / " + count(status.total) : "…") +
      (status.seconds_left > 1 ? " · ~" + durationLabel(status.seconds_left) + " this stage" : "");
    $("workingName").textContent = status.name;
    const meter = document.querySelector("progress");
    if (status.total) meter.value = Math.min(1, status.count / status.total);
    else meter.removeAttribute("value");
    pollTimer = setTimeout(poll, 400);
  } else if (status.phase === "error") {
    message(status.error);
  } else if (status.phase === "cancelled" && !initial) {
    message("Export cancelled. Temporary files removed.");
  } else if (status.phase === "done") {
    $("location").textContent = status.folder;
    $("report").textContent = status.report;
    $("summary").textContent =
      status.name +
      " · " +
      count(status.total) +
      " frames · " +
      status.pages +
      (status.pages === 1 ? " sheet" : " sheets") +
      " · " +
      status.format.toUpperCase();
    $("revealError").textContent = "";
    $("recent").hidden = false;
    if (!initial) $("result").showModal();
  }
}
async function poll(initial = false) {
  const expectedJob = jobId;
  try {
    const status = await api("status");
    if (expectedJob !== jobId) return;
    document.querySelector(".local").classList.remove("off");
    message();
    // A delayed poll may miss the end of one export and see another tab's job.
    if (!initial && status.job_id !== expectedJob) {
      updateJob({
        phase: "error",
        error: "This export is no longer current. Reload to see the latest export.",
      });
      return;
    }
    updateJob(status, initial);
  } catch (err) {
    if (expectedJob !== jobId) return;
    document.querySelector(".local").classList.add("off");
    message("Connection lost. Checking the local server again…");
    pollTimer = setTimeout(poll, 2000, initial);
  }
}
form.addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!clip || busy) return;
  const data = settings();
  clearTimeout(pollTimer);
  jobId = null;
  message();
  $("cancel").disabled = false;
  $("cancel").textContent = "Cancel";
  $("recent").hidden = true;
  busy = true;
  $("inputs").disabled = true;
  $("start").disabled = true;
  try {
    updateJob(await api("start", data));
  } catch (err) {
    message(err.message);
    await poll(true);
    message(err.message);
  }
});
$("cancel").onclick = async () => {
  const target = jobId;
  $("cancel").disabled = true;
  $("cancel").textContent = "Stopping…";
  try {
    await api("cancel", { job_id: target });
  } catch (err) {
    if (target !== jobId || !busy) return;
    message(err.message);
    $("cancel").disabled = false;
    $("cancel").textContent = "Cancel";
  }
};
$("guide").onclick = () => $("help").showModal();
$("recent").onclick = () => $("result").showModal();
$("reveal").onclick = async () => {
  const target = jobId;
  try {
    await api("reveal", { job_id: target });
  } catch (err) {
    if (target === jobId) $("revealError").textContent = err.message;
  }
};
$("browse").onclick = () => pick("video");
$("destination").onclick = () => pick("folder");
$("sample").onclick = () => {
  $("path").value = clip || transfer ? "" : config.sample;
  inspect();
};
$("path").addEventListener("keydown", (e) => {
  if (e.key === "Enter") {
    e.preventDefault();
    if (!clip?.drop_id && !transfer) inspect();
  }
});
$("reset").onclick = () => {
  resetGrid();
  refresh();
};
form.addEventListener("input", (e) => {
  if (e.target.id === "path") return inspect(e.inputType === "insertFromPaste" ? 0 : 350);
  if (e.target.id === "output") return message();
  if (e.target.id === "preset") resetGrid();
  message();
  refresh();
});
function magnify(factor) {
  zoom = Math.max(0.5, Math.min(4, factor));
  draw();
  const stage = $("stage");
  stage.scrollLeft = (stage.scrollWidth - stage.clientWidth) / 2;
  stage.scrollTop = (stage.scrollHeight - stage.clientHeight) / 2;
}
$("prev").onclick = () => {
  page--;
  draw();
};
$("next").onclick = () => {
  page++;
  draw();
};
$("minus").onclick = () => magnify(zoom - 0.25);
$("plus").onclick = () => magnify(zoom + 0.25);
$("zoom").onclick = $("fit").onclick = () => magnify(1);
$("overrides").addEventListener(
  "invalid",
  () => {
    $("adjust").open = true;
  },
  true,
);
new ResizeObserver(draw).observe($("stage"));
async function init() {
  $("inputs").disabled = $("start").disabled = true;
  config = await api("config");
  initGrid();
  $("browse").hidden = $("destination").hidden = !config.picker;
  if (config.platform === "win32") {
    $("defaultFolder").textContent = "Videos";
    $("revealLabel").textContent = "Show in File Explorer";
  } else if (config.picker) {
    $("revealLabel").textContent = "Show in Finder";
  }
  if (config.missing.length) throw new Error("Install FFmpeg and ffprobe, then restart Reprint.");
  refresh();
  await poll(true);
  $("choose").hidden = !config.picker;
  if (!clip) setMedia(null);
}
