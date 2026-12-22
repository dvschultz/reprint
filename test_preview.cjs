// Run with node --test test_preview.cjs. Exercise the real thumbnail callback
// without a browser or a video decoder.
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { test } = require("node:test");
const vm = require("node:vm");

function preview(film) {
  const controls = {};
  const $ = (id) => (controls[id] ??= { style: {} });
  $("firstFrame").value = 11;
  $("lastFrame").value = 160;
  $("inspect").showModal = () => {};
  let loadPage;
  const state = {
    $,
    AbortController,
    count: String,
    page: 1,
    clip: { frames: 300, images: [] },
    init: async () => {},
    settings: () => ({ first: $("firstFrame").value, last: $("lastFrame").value, step: 3 }),
    layout: () => ({ rows: 5, columns: 5, film }),
    setTimeout: (callback) => {
      loadPage = callback;
    },
    refresh: () => state.draw(true),
    draw: (anchor) => {
      const result = state.preparePage(state.settings(), state.layout(), anchor);
      $("jump").max = result.pages;
    },
  };
  vm.runInNewContext(readFileSync(require.resolve("./static/preview.js"), "utf8"), state);
  // The test closes the inspector before its image is decoded.
  state.previews = async (_, spec) => Array(spec.count ?? 1).fill({});
  state.refresh();
  return { $, load: () => loadPage() };
}

for (const film of [true, false]) {
  test(`scrub and extend trim after thumbnails arrive (${film ? "film" : "grid"})`, async () => {
    const { $, load } = preview(film);
    $("scrub").value = 196;
    $("scrub").oninput();
    await load();
    assert.equal($("badge").textContent, "Ready");
    assert.equal($("cursor").textContent, "Frame 196 / 300");
    assert.equal($("scrub").value, 196);
    $("inspectFrame").onclick();
    assert.equal($("frameTitle").textContent, "Frame 158");
    assert.equal($("later").disabled, true);
    $("inspect").onclose();
    $("markOut").onclick();
    assert.equal($("lastFrame").value, 196);
    await load();
    assert.equal($("scrub").value, 196);

    $("scrub").value = 5;
    $("scrub").oninput();
    await load();
    $("markIn").onclick();
    assert.equal($("firstFrame").value, 5);

    $("scrub").value = 42;
    $("scrub").oninput();
    await load();
    assert.equal($("scrub").value, 42);
    $("inspectFrame").onclick();
    assert.equal($("frameTitle").textContent, "Frame 41");
    $("later").onclick();
    assert.equal($("scrub").value, 44);
    $("inspect").onclose();
    $(film ? "firstPage" : "lastPage").onclick();
    assert.equal($("scrub").value, film ? 194 : 155);
  });
}
