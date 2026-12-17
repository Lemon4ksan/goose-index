(function () {
  "use strict";

  const KINDS = {
    package: "Package", binding: "Binding", tool: "Tool", editor: "Editor",
    app: "App", fork: "Fork", "learning-resource": "Learning",
  };
  const OS_META = [["linux", "L"], ["macos", "m"], ["windows", "W"]];
  const SYM = { pass: "✓", check: "◐", fail: "✕", skip: "–" };

  const esc = (s) => String(s).replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const norm = (s) => String(s || "").toLowerCase().replace(/[-_./]+/g, " ");

  // copy buttons
  document.addEventListener("click", (ev) => {
    const b = ev.target.closest(".copy");
    if (!b || !navigator.clipboard) return;
    const label = b.querySelector("span:not(.sr)");
    const was = label ? label.textContent : "";
    navigator.clipboard.writeText(b.dataset.copy).then(() => {
      b.classList.add("done");
      if (label) label.textContent = "Copied!";
      setTimeout(() => { b.classList.remove("done"); if (label) label.textContent = was; }, 1600);
    }, () => {});
  });

  // compatibility page filters
  const cq = document.getElementById("cq");
  const cs = document.getElementById("cs");
  const ck = document.getElementById("ck");
  const ccount = document.getElementById("ccount");
  if (cq && document.getElementById("matrix")) {
    const rows = Array.from(document.querySelectorAll("#matrix tbody tr"));
    const filterMatrix = () => {
      const words = norm(cq.value).split(/\s+/).filter(Boolean);
      const st = cs ? cs.value : "";
      const kd = ck ? ck.value : "";
      let shown = 0;
      for (const tr of rows) {
        const d = tr.dataset;
        const txt = norm(d.text);
        let ok = words.every((w) => txt.includes(w));
        if (ok && st === "fail") ok = d.st.split(" ").includes("fail");
        else if (ok && st === "check") ok = d.st.split(" ").includes("check");
        else if (ok && st === "allpass") ok = d.allpass === "1";
        else if (ok && st === "stale") ok = d.stale === "1";
        if (ok && kd === "importable") ok = d.kind === "package" || d.kind === "binding";
        else if (ok && kd === "program") ok = d.kind === "app" || d.kind === "tool";
        tr.hidden = !ok;
        if (ok) shown++;
      }
      if (ccount) ccount.textContent = shown === rows.length ? `${rows.length} entries` : `${shown} of ${rows.length}`;
    };
    cq.addEventListener("input", filterMatrix);
    if (cs) cs.addEventListener("change", filterMatrix);
    if (ck) ck.addEventListener("change", filterMatrix);
  }

  // authors directory filter
  const aq = document.getElementById("aq");
  if (aq && document.getElementById("authors-t")) {
    aq.addEventListener("input", () => {
      const words = norm(aq.value).split(/\s+/).filter(Boolean);
      document.querySelectorAll("#authors-t tbody tr").forEach((tr) => {
        const txt = norm(tr.dataset.text);
        tr.hidden = !words.every((w) => txt.includes(w));
      });
    });
  }

  // home index powered by search.json
  const list = document.getElementById("cards");
  const q = document.getElementById("q");
  if (!list || !q) return;

  const per = +list.dataset.perPage || 18;
  const os = document.getElementById("os");
  const importable = document.getElementById("importable");
  const pure = document.getElementById("pure");
  const tagged = document.getElementById("tagged");
  const licensed = document.getElementById("licensed");
  const avail = document.getElementById("avail");
  const resetBtn = document.getElementById("reset");
  const count = document.getElementById("count");
  const empty = document.getElementById("empty");
  const emptyWhat = document.getElementById("empty-what");
  const pager = document.getElementById("pager");
  const board = document.getElementById("index");
  const catsDetails = document.querySelector(".cats");
  let page = 1;
  let data = null;
  let catsMap = {};

  const radio = (name) => (document.querySelector(`input[name="${name}"]:checked`) || {}).value || "";
  const setRadio = (name, v) => {
    const el = document.querySelector(`input[name="${name}"][value="${CSS.escape(v)}"]`) ||
               document.querySelector(`input[name="${name}"][value=""]`) ||
               document.querySelector(`input[name="${name}"]`);
    if (el) el.checked = true;
  };
  const setText = (el, text) => { if (el.textContent !== text) el.textContent = text; };

  function art(name, cls, label) {
    const a11y = label ? `role="img" aria-label="${esc(label)}"` : 'aria-hidden="true" focusable="false"';
    const title = label ? `<title>${esc(label)}</title>` : "";
    return `<svg class="${cls || "i"}" ${a11y}>${title}<use href="assets/img/sprite.svg#${name}"/></svg>`;
  }

  // Damerau-Levenshtein distance <= 1 for single-typo tolerance
  function within1(a, b) {
    const la = a.length, lb = b.length;
    if (Math.abs(la - lb) > 1) return false;
    let i = 0, j = 0, edits = 0;
    while (i < la && j < lb) {
      if (a[i] === b[j]) { i++; j++; continue; }
      if (++edits > 1) return false;
      if (la === lb) {
        if (i + 1 < la && a[i] === b[j + 1] && a[i + 1] === b[j]) { i += 2; j += 2; }
        else { i++; j++; }
      } else if (la > lb) { i++; }
      else { j++; }
    }
    return edits + (la - i) + (lb - j) <= 1;
  }

  function score(x, words) {
    if (!words.length) return 1;
    let s = 0;
    for (const w of words) {
      if (x._name === w || x.id === w) { s += 20; continue; }
      if (x._name.startsWith(w)) { s += 12; continue; }
      if (x._name.includes(w) || x._tags.includes(w)) { s += 8; continue; }
      if (x._text.includes(w)) { s += 2; continue; }
      if (w.length >= 4 && x._toks.some((t) => within1(w, t))) { s += 3; continue; }
      return 0;
    }
    return s;
  }

  function renderCard(x) {
    const facts = [];
    if (!x.av) facts.push('<span class="flag">repository unavailable</span>');
    if (x.ar) facts.push('<span class="flag soft">archived</span>');
    if (x.r) facts.push(`<span title="GitHub stars">${art("i-star", "i star")}${x.s}</span>`);
    if (x.up) facts.push(`<span title="Last commit ${esc(x.up)}">${art("i-calendar", "i")}${esc(x.ag)}</span>`);
    if (x.tg) facts.push(`<span class="tag" title="Latest tag">${art("i-tag", "i")}${esc(x.tg)}</span>`);
    if (x.lc === "none") facts.push('<span class="flag" title="No license file: the code may not be reused until the author adds one">no license</span>');
    let oses = "";
    if (x.cp) {
      const bs = [];
      for (const [o, ch] of OS_META) {
        const c = x.cp[o];
        if (!c) continue;
        bs.push(`<span class="os s-${c[0]}${c[1] ? " old" : ""}" title="${esc(c[2])}">${SYM[c[0]]} ${ch}</span>`);
      }
      if (bs.length) oses = `<span class="oses">${bs.join("")}</span>`;
    }
    const tags = x.t.slice(0, 2).map((t) => `<span class="sprout">${esc(t)}</span>`).join("");
    const copy = x.im
      ? `<button type="button" class="copy pinbtn" data-copy="${esc(x.im)}" title="Copy: ${esc(x.im)}">${art("i-clip")}<span class="sr">Copy the import line</span></button>`
      : "";
    const by = x.u ? `<a href="u/${esc(x.u)}/">${esc(x.o)}</a>` : esc(x.o);
    const kindLabel = KINDS[x.k] || x.k;
    return `<li class="card">` +
      `<a class="card-pic" href="p/${esc(x.id)}/" tabindex="-1">${art("k-" + x.k, "packet", kindLabel)}</a>` +
      `<div class="card-body">` +
      `<a class="card-title" href="p/${esc(x.id)}/">${esc(x.n)}</a>` +
      `<span class="by">by ${by} · <a href="c/${esc(x.c)}/" title="${esc(catsMap[x.c] || x.c)}">${esc(kindLabel.toLowerCase())}</a></span>` +
      `<p class="desc">${esc(x.d)}</p>` +
      (tags ? `<div class="sprouts">${tags}</div>` : "") +
      `<div class="facts">${facts.join("")}${oses}</div>` +
      `</div>${copy}</li>`;
  }

  function hasActiveFilters() {
    return Boolean(
      q.value.trim() || radio("kind") || radio("cat") || (radio("sort") || "relevance") !== "relevance" ||
      os.value || importable.checked || pure.checked || tagged.checked || licensed.checked || avail.checked
    );
  }

  let drawn = "";
  function stones(pages) {
    if (drawn === pages + "/" + page) return;
    drawn = pages + "/" + page;
    pager.hidden = pages < 2;
    pager.textContent = "";
    if (pages < 2) return;
    const want = new Set([1, pages, page - 1, page, page + 1]);
    let last = 0;
    for (let n = 1; n <= pages; n++) {
      if (!want.has(n)) continue;
      if (n - last > 1) { const s = document.createElement("span"); s.textContent = "…"; pager.appendChild(s); }
      const b = document.createElement("button");
      b.type = "button"; b.textContent = n; b.dataset.page = n;
      b.setAttribute("aria-label", "Page " + n);
      if (n === page) b.setAttribute("aria-current", "page");
      pager.appendChild(b);
      last = n;
    }
  }

  function apply(mode) {
    if (!data) return;
    const words = norm(q.value).split(/\s+/).filter(Boolean);
    const kind = radio("kind"), cat = radio("cat"), by = radio("sort") || "relevance";
    const osVal = os.value;
    const shown = [];
    for (const x of data) {
      let s = score(x, words);
      if (s && kind && x.k !== kind) s = 0;
      if (s && cat && x.c !== cat) s = 0;
      if (s && osVal && !(x.cp && x.cp[osVal] && x.cp[osVal][0] === "pass")) s = 0;
      if (s && importable.checked && x.k !== "package" && x.k !== "binding") s = 0;
      if (s && pure.checked && !x.pu) s = 0;
      if (s && tagged.checked && !x.tg) s = 0;
      if (s && licensed.checked && (!x.lc || x.lc === "none")) s = 0;
      if (s && avail.checked && (!x.av || x.ar)) s = 0;
      if (s) shown.push([s, x]);
    }
    if (by === "relevance" && words.length) shown.sort((a, b) => b[0] - a[0] || b[1].s - a[1].s);
    else if (by === "updated") shown.sort((a, b) => (b[1].up || "").localeCompare(a[1].up || ""));
    else if (by === "created") shown.sort((a, b) => (b[1].cr || "").localeCompare(a[1].cr || ""));
    else if (by === "stars") shown.sort((a, b) => b[1].s - a[1].s || a[1]._name.localeCompare(b[1]._name));
    else if (by === "name") shown.sort((a, b) => a[1]._name.localeCompare(b[1]._name));
    else shown.sort((a, b) => a[1]._idx - b[1]._idx);

    const pages = Math.max(1, Math.ceil(shown.length / per));
    page = Math.min(Math.max(1, page), pages);
    const slice = shown.slice((page - 1) * per, page * per);
    list.innerHTML = slice.map(([, x]) => renderCard(x)).join("");
    stones(pages);

    setText(count, shown.length === data.length ? data.length + " entries" : shown.length + " of " + data.length);
    if (resetBtn) resetBtn.hidden = !hasActiveFilters();
    empty.hidden = shown.length > 0;
    list.hidden = shown.length === 0;
    if (!shown.length) setText(emptyWhat, words.length ? `No entries found for '${q.value.trim()}'` : "No entries match these filters");
    document.body.classList.toggle("searching", words.length > 0);
    if (mode === "push" || mode === "replace") save(mode === "push");
  }

  function save(push) {
    const p = new URLSearchParams();
    if (q.value) p.set("q", q.value);
    const kind = radio("kind"), cat = radio("cat"), by = radio("sort");
    if (kind) p.set("kind", kind);
    if (cat) p.set("cat", cat);
    if (os.value) p.set("os", os.value);
    if (by && by !== "relevance") p.set("sort", by);
    if (importable.checked) p.set("importable", "1");
    if (pure.checked) p.set("pure", "1");
    if (tagged.checked) p.set("tagged", "1");
    if (licensed.checked) p.set("licensed", "1");
    if (avail.checked) p.set("avail", "1");
    if (page > 1) p.set("page", page);
    const s = p.toString();
    const url = (s ? "?" + s : location.pathname) + location.hash;
    if (url !== location.pathname + location.search + location.hash) {
      history[push ? "pushState" : "replaceState"](null, "", url);
    }
  }

  function load() {
    const p = new URLSearchParams(location.search);
    q.value = p.get("q") || "";
    setRadio("kind", p.get("kind") || "");
    setRadio("cat", p.get("cat") || "");
    setRadio("sort", p.get("sort") || "relevance");
    os.value = p.get("os") || "";
    importable.checked = p.get("importable") === "1";
    pure.checked = p.get("pure") === "1";
    tagged.checked = p.get("tagged") === "1";
    licensed.checked = p.get("licensed") === "1";
    avail.checked = p.get("avail") === "1";
    page = +p.get("page") || 1;
    if (p.get("cat") && catsDetails) catsDetails.open = true;
  }

  pager.addEventListener("click", (ev) => {
    const b = ev.target.closest("button[data-page]");
    if (!b) return;
    page = +b.dataset.page;
    apply("push");
    board.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
  });

  if (resetBtn) resetBtn.addEventListener("click", () => {
    q.value = "";
    setRadio("kind", "");
    setRadio("cat", "");
    setRadio("sort", "relevance");
    os.value = "";
    importable.checked = pure.checked = tagged.checked = licensed.checked = avail.checked = false;
    page = 1;
    apply("push");
  });

  document.querySelector(".filters").addEventListener("change", () => { page = 1; apply("push"); });
  let t;
  q.addEventListener("input", () => { clearTimeout(t); t = setTimeout(() => { page = 1; apply("replace"); }, 70); });
  q.form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    page = 1; apply("push");
    board.scrollIntoView({ behavior: "smooth", block: "start" });
  });
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "/" && document.activeElement !== q && !/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)) {
      ev.preventDefault(); q.focus();
    }
  });
  window.addEventListener("popstate", () => { load(); apply(null); });

  load();
  fetch("search.json")
    .then((r) => r.json())
    .then((doc) => {
      catsMap = doc.cats || {};
      data = (doc.entries || []).map((x, i) => {
        const n = norm(x.n);
        const tg = norm(x.t.join(" "));
        const txt = norm([x.n, x.id, x.d, x.t.join(" "), x.k, x.o, catsMap[x.c] || "", x.in].join(" "));
        const toks = Array.from(new Set((n + " " + tg + " " + norm(x.o)).split(/\s+/).filter((w) => w.length >= 4)));
        return Object.assign(x, { _idx: i, _name: n, _tags: tg, _text: txt, _toks: toks });
      });
      apply(null);
    })
    .catch(() => {});
})();
