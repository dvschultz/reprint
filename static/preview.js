"use strict";

// All frame numbers outside the canvas drawing loop are 1-based source positions.
let cells = [],
  cursor,
  showCursor,
  view,
  pendingPage,
  detail,
  stripRequest;
const cache = new Map();
const clamp = (n, lo, hi) => Math.min(hi, Math.max(lo, n));
function decodeImages(sources) {
  return Promise.all(
    sources.map(async (src) => {
      const img = new Image();
      img.src = src;
      img.alt = "";
      await img.decode();
      return img;
    }),
  );
}
function previews(source, spec, signal) {
  return api("preview", { path: source.path, drop_id: source.drop_id, ...spec }, signal).then((result) =>
    decodeImages(result.thumbs),
  );
}
function resetPreview() {
  pendingPage?.abort();
  stripRequest?.abort();
  detail?.abort();
  cache.clear();
  view = null;
  cursor = null;
  showCursor = false;
  zoom = 1;
  $("editor").hidden = !clip;
  $("welcome").hidden = !!clip;
  $("preflight").hidden = !clip || busy;
  $("firstFrame").value = 1;
  $("lastFrame").value = "";
  $("lastFrame").placeholder = clip?.frames || "End";
  for (const id of ["firstFrame", "lastFrame"]) {
    $(id).max = clip?.frames && !clip.estimated ? clip.frames : 2147483647;
  }
  $("strip").replaceChildren();
  if (!clip) return;
  $("strip").append(...clip.images);
  $("scrub").max = clip.frames || 1;
  $("scrub").disabled = !clip.frames;
  const source = clip;
  stripRequest = new AbortController();
  // Give the actual sheet priority over the timeline.
  const { signal } = stripRequest;
  setTimeout(async () => {
    if (signal.aborted) return;
    try {
      const images = await previews(source, { kind: "strip" }, signal);
      if (!signal.aborted && images.length) $("strip").replaceChildren(...images);
    } catch {
      // The timeline's range input still works with the first frame alone.
    }
  }, 400);
}
function requestPage(first, length, step) {
  const key = [first, length, step].join("-");
  if (view?.key === key) return view.images;
  pendingPage?.abort();
  const images = cache.get(key) || new Map();
  view = { key, images };
  if (cache.has(key)) {
    cache.delete(key);
    cache.set(key, images);
    $("badge").textContent = clip.estimated ? "Estimated" : "Ready";
    return images;
  }
  $("badge").textContent = "Loading…";
  const source = clip;
  if (first === 1) images.set(1, source.images[0]);
  pendingPage = new AbortController();
  const { signal } = pendingPage;
  setTimeout(async () => {
    if (signal.aborted) return;
    try {
      // Bound memory for unusually dense custom grids.
      const limit = Math.min(length, 1200);
      let received = 0;
      for (let i = 0; i < limit; i += 300) {
        const batch = await previews(
          source,
          { first: first + i * step, count: Math.min(300, limit - i), step },
          signal,
        );
        if (signal.aborted) return;
        batch.forEach((image, j) => images.set(first + (i + j) * step, image));
        received += batch.length;
        draw();
        if (batch.length < Math.min(300, limit - i)) break;
      }
      if (received === length) {
        cache.set(key, images);
        while (cache.size > 3) cache.delete(cache.keys().next().value);
      }
      $("badge").textContent =
        received !== length ? "Partial preview" : source.estimated ? "Estimated" : "Ready";
    } catch (err) {
      if (signal.aborted) return;
      $("badge").textContent = "Preview unavailable";
      message(err.message);
      view = null;
    }
  }, 90);
  return images;
}
function preparePage(data, s, anchor) {
  const capacity = s.rows * s.columns,
    step = Math.max(1, Math.floor(data.step || 1));
  const first = Math.max(1, Math.floor(data.first));
  const last = Math.max(first, data.last || clip.frames || first + (capacity - 1) * step);
  const total = Math.floor((last - first) / step) + 1;
  const pages = Math.ceil(total / capacity);
  if (anchor && cursor != null) {
    const idx = clamp(Math.round((cursor - first) / step), 0, total - 1);
    cursor = first + idx * step;
    page = 1 + Math.floor((s.film ? total - 1 - idx : idx) / capacity);
  }
  page = clamp(page, 1, pages);
  const start = (page - 1) * capacity;
  const length = Math.min(capacity, total - start);
  const low = first + (s.film ? total - start - length : start) * step;
  if (!anchor || cursor == null) {
    if (cursor == null || cursor < low || cursor > low + (length - 1) * step) {
      cursor = low + (s.film ? length - 1 : 0) * step;
    }
  }
  const images = requestPage(low, length, step);
  $("scrub").value = cursor;
  $("cursor").textContent = "Frame " + count(cursor) + " / " + (clip.frames ? count(clip.frames) : "?");
  const n = clip.frames || last;
  $("selection").style.left = clamp(((first - 1) * 100) / n, 0, 100) + "%";
  $("selection").style.right = clamp(((n - last) * 100) / n, 0, 100) + "%";
  return { total, pages, step, first, images };
}
function durationLabel(seconds) {
  if (seconds < 60) return Math.max(1, Math.ceil(seconds)) + "s";
  if (seconds < 3600) return Math.ceil(seconds / 60) + " min";
  return (seconds / 3600).toFixed(1) + " h";
}
function preflight(data, s, total, pages, height) {
  const { width: w, height: h } = clip;
  const ppi = Math.min((w * 72) / s.item_width, (h * 72) / height);
  const fitScale = Math.min(1, 600 / ppi);
  const stretch = !data.fit || data.fit === "stretch";
  const printW = data.optimize
    ? Math.min(w, Math.ceil(stretch ? (s.item_width * 600) / 72 : fitScale * w))
    : w;
  const printH = data.optimize
    ? Math.min(h, Math.ceil(stretch ? (height * 600) / 72 : fitScale * h))
    : h;
  const printed = Math.min((printW * 72) / s.item_width, (printH * 72) / height);
  const warnings = [];
  if (data.printer) {
    if (ppi < 599.999) warnings.push("below 600");
    const [a, b] = [s.page_width, s.page_height].sort((a, b) => a - b);
    if (a < 216 || a > 612 || b < 360 || b > 1008) warnings.push("check paper size");
    if (data.format === "tiff" && data.dpi !== 600) warnings.push(data.dpi + " DPI TIFF");
  }
  $("quality").classList.toggle("warn", !!warnings.length);
  $("quality").textContent =
    Math.round(printed) + " PPI at print size" + (warnings.length ? " · " + warnings.join(" · ") : "");
  // Rough ranges from the sample and textured HD fixture. Compression depends on content.
  const native = (w * h * total) / 1e6;
  const printMP = (printW * printH * total) / 1e6;
  const tiffMP = (s.page_width * s.page_height * pages * (data.dpi / 72) ** 2) / 1e6;
  const outputMP =
    data.format === "pdf"
      ? printMP
      : Math.min(tiffMP, (total * s.item_width * height * (data.dpi / 72) ** 2) / 1e6);
  const storage = outputMP + (data.keep ? native : 0);
  const seconds =
    0.5 +
    native / 130 +
    printMP / 115 +
    total / 1000 +
    (data.format === "tiff" ? printMP / 50 + tiffMP / 30 : 0);
  const mb = (n) => (n >= 1000 ? (n / 1000).toFixed(1) + " GB" : Math.max(0.1, +n.toFixed(1)) + " MB");
  $("estimate").textContent =
    clip.frames || data.last
      ? "Est. " + mb(storage * 0.6) + "–" + mb(storage * 2.4) + " · ~" + durationLabel(seconds)
      : "Size unknown until extraction";
  $("estimate").title =
    "Rough output estimate including kept frames. Allow extra space for temporary files.";
}
function go(number) {
  cursor = number;
  showCursor = true;
  draw(true);
}
$("jump").onchange = () => {
  page = Number($("jump").value) || 1;
  draw();
};
$("jump").onkeydown = (e) => {
  if (e.key === "Enter") e.target.blur();
};
$("firstPage").onclick = () => {
  page = 1;
  draw();
};
$("lastPage").onclick = () => {
  page = Number($("jump").max);
  draw();
};
$("guides").onclick = () => {
  $("guides").setAttribute("aria-pressed", $("guides").getAttribute("aria-pressed") !== "true");
  draw();
};
$("scrub").oninput = () => {
  const frame = Number($("scrub").value);
  go(frame);
  // The handle can move outside a trim so the artist can extend either end.
  $("scrub").value = frame;
  $("cursor").textContent = "Frame " + count(frame) + " / " + count(clip.frames);
};
$("markIn").onclick = () => {
  $("firstFrame").value = $("scrub").value;
  if (+$("lastFrame").value < +$("firstFrame").value) $("lastFrame").value = "";
  cursor = +$("firstFrame").value;
  refresh();
};
$("markOut").onclick = () => {
  $("lastFrame").value = $("scrub").value;
  if (+$("lastFrame").value < +$("firstFrame").value) $("firstFrame").value = 1;
  cursor = +$("lastFrame").value;
  refresh();
};
$("fullLength").onclick = () => {
  $("firstFrame").value = 1;
  $("lastFrame").value = "";
  refresh();
};
$("demo").onclick = () => $("sample").click();
$("choose").onclick = () => $("browse").click();
$("paper").onclick = (e) => {
  const s = layout(settings()),
    rect = $("paper").getBoundingClientRect();
  const x = ((e.clientX - rect.left) * s.page_width) / rect.width,
    y = ((e.clientY - rect.top) * s.page_height) / rect.height;
  const cell = cells.findLast((c) => x >= c.x && x <= c.x + c.w && y >= c.y && y <= c.y + c.height);
  if (cell) openInspector(cell.number);
};
$("inspectFrame").onclick = () => openInspector(cursor);
$("inspect").onclose = () => detail?.abort();
$("earlier").onclick = () => openInspector(cursor - settings().step);
$("later").onclick = () => openInspector(cursor + settings().step);
async function openInspector(number) {
  go(number);
  const d = settings(),
    s = layout(d);
  $("inspect").showModal();
  $("frameTitle").textContent = "Frame " + count(cursor);
  $("tryFit").hidden = !s.film;
  $("earlier").disabled = cursor - d.step < d.first;
  $("later").disabled = cursor + d.step > (d.last || clip.frames);
  $("trimNote").textContent = "Loading frame…";
  $("compare").hidden = true;
  detail?.abort();
  detail = new AbortController();
  const { signal } = detail;
  try {
    const [img] = await previews(clip, { kind: "detail", first: cursor }, signal);
    if (signal.aborted) return;
    if (!img) throw new Error("Could not decode this frame.");
    $("compare").hidden = false;
    function paint() {
      const data = settings(),
        ratio = clip.width / clip.height,
        cell = s.item_width / s.item_height;
      const fx = data.fit === "crop" ? Math.min(1, cell / ratio) : 1;
      const fy = data.fit === "crop" ? Math.min(1, ratio / cell) : 1;
      const pad = data.fit === "pad" ? cell / ratio : 1;
      const a = $("original"),
        b = $("placed");
      a.width = img.naturalWidth;
      a.height = img.naturalHeight;
      b.width = Math.max(1, Math.round(Math.min(1440, 1080 * cell)));
      b.height = Math.max(1, Math.round(Math.min(1080, 1440 / cell)));
      const orig = a.getContext("2d"),
        out = b.getContext("2d");
      orig.drawImage(img, 0, 0);
      const w = a.width * fx,
        h = a.height * fy,
        x = (a.width - w) / 2,
        y = (a.height - h) / 2;
      orig.fillStyle = "#111b";
      orig.beginPath();
      orig.rect(0, 0, a.width, a.height);
      orig.rect(x, y, w, h);
      orig.fill("evenodd");
      if (x || y) {
        orig.strokeStyle = "#ff743a";
        orig.lineWidth = Math.max(1, a.width / 210);
        orig.strokeRect(x, y, w, h);
      }
      out.fillStyle = "white";
      out.fillRect(0, 0, b.width, b.height);
      if (s.film) {
        out.translate(0, b.height);
        out.scale(1, -1);
      }
      out.drawImage(img, x, y, w, h, 0, (b.height * (1 - pad)) / 2, b.width, b.height * pad);
      $("placedLabel").textContent = s.film ? "On paper · vertical flip" : "On paper";
      $("trimNote").textContent =
        (x || y
          ? ((1 - fx * fy) * 100).toFixed(1) + "% of the " + (x ? "width" : "height") + " trimmed evenly"
          : pad > 1
            ? "Tall frames overlap in Pad mode"
            : pad < 1
              ? "Centered with white space above and below"
              : "Full image stretched to the cell") +
        " · " +
        $("quality").textContent;
      for (const button of $("tryFit").children) {
        button.setAttribute("aria-pressed", button.dataset.fit === data.fit);
        button.disabled = busy;
        button.onclick = () => {
          form.elements.namedItem("fit").value = button.dataset.fit;
          refresh();
          paint();
        };
      }
    }
    paint();
  } catch (err) {
    if (!signal.aborted) $("trimNote").textContent = err.message;
  }
}

// Save settings separately from paths so presets work for any source.
function showRecipes(entries) {
  $("savedList").replaceChildren();
  for (const [name, values] of Object.entries(entries)) {
    const row = document.createElement("div"),
      load = document.createElement("button"),
      remove = document.createElement("button");
    row.className = "row";
    load.textContent = name;
    remove.textContent = "Delete";
    remove.className = "link";
    load.onclick = () => {
      for (const k of ["mode", "format", "perf", "fit"])
        if (k in values) form.elements.namedItem(k).value = String(values[k]);
      for (const k of ["film", "step", "preset", "dpi"]) if (k in values) $(k).value = values[k];
      for (const k of ["keep", "printer", "optimize"]) $(k).checked = !!values[k];
      if (values.mode === "grid") {
        resetGrid();
        for (const k in gridFields) if (k in values) $("grid-" + k).value = values[k];
      } else if (values.rows) $("rows").value = values.rows;
      $("saved").close();
      refresh();
    };
    remove.onclick = () => {
      if (confirm("Delete “" + name + "” from saved presets?")) recipes({ name, delete: true });
    };
    row.append(load, remove);
    $("savedList").append(row);
  }
}
let recipeVersion = 0;
async function recipes(body) {
  const version = ++recipeVersion;
  $("presetError").textContent = "";
  try {
    const entries = await api("presets", body);
    if (version !== recipeVersion) return;
    showRecipes(entries);
    if (body?.settings) $("recipeName").value = "";
  } catch (err) {
    $("presetError").textContent = err.message;
  }
}
$("recipes").onclick = () => {
  $("recipeName").value = "";
  $("savedList").replaceChildren();
  $("saved").showModal();
  recipes();
};
$("saveRecipe").onsubmit = (e) => {
  e.preventDefault();
  const { path, drop_id, output, first, last, ...values } = settings();
  recipes({ name: $("recipeName").value, settings: values });
};
init().catch((err) => message(err.message));
