/* Knowledge-graph view for graph/visual.md. Hand-written, no dependencies; reads api/graph.json.
 *
 * Two views on one SVG:
 *   overview  - datasets and problems (groups or individual problems), an edge where a dataset has findings
 *               of that problem; edge width = number of findings. Force-directed layout.
 *   focus     - one node and its neighbours, grouped by relation in sectors around it. Click a neighbour to
 *               move there; the panel lists every neighbour with links to its page (the text/table view).
 * Colour encodes the node type (fixed order, validated palette); a red ring marks high-severity findings.
 */
(function () {
  "use strict";

  const TYPES = ["Dataset", "Problem", "Finding", "Evidence", "Task", "Capability", "Other"];
  const OTHER = new Set(["ETL", "ETLRelease", "DatasetVersion", "Table", "Reference"]);
  const typeKey = (t) => (OTHER.has(t) ? "Other" : t);
  const TYPE_LABEL = {Other: "Other (ETL, release, version, table, reference)"};
  // Order in which relations are shown in the focus view, most informative first.
  const REL_ORDER = ["instance_of", "about", "same_as", "related_to", "affects", "limits", "supported_by", "contradicted_by",
    "not_affected_by", "broader", "requires", "provides", "listed_for", "observed_in", "introduced_by", "mitigated_by",
    "has_version", "has_table", "converts", "cited_by"];
  const FOCUS_BUDGET = 70; // neighbours drawn by default; the panel always lists all

  let G = null, byId, out, inc, root, siteRoot, state;

  const NS = "http://www.w3.org/2000/svg";
  const h = (tag, attrs = {}, text) => {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
    if (text !== undefined) e.textContent = text;
    return e;
  };
  const s = (tag, attrs = {}, text) => {
    const e = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
    if (text !== undefined) e.textContent = text;
    return e;
  };
  const short = (t, n) => (t.length > n ? t.slice(0, n - 1) + "…" : t);
  const name = (n) => n.notation || n.label;
  const pageUrl = (n) => (n.iri && n.iri.startsWith(G.site) ? new URL(n.iri.slice(G.site.length), siteRoot).href : n.iri || n.url || "#");

  /* ---------- data ---------- */

  function index(g) {
    G = g; byId = new Map(); out = new Map(); inc = new Map();
    for (const n of g.nodes) byId.set(n.id, n);
    for (const e of g.edges) {
      (out.get(e.source) || out.set(e.source, []).get(e.source)).push(e);
      (inc.get(e.target) || inc.set(e.target, []).get(e.target)).push(e);
    }
  }

  // Leaf problem -> its group (via `broader`).
  function problemGroup(id) {
    const n = byId.get(id);
    if (!n || n.level === "group") return id;
    const up = (out.get(id) || []).find((e) => e.relation === "broader");
    return up ? up.target : id;
  }

  // {dataset, problem} pairs with the findings behind them.
  function overviewData(level, groupFilter, highOnly) {
    const pairs = new Map();
    for (const f of G.nodes) {
      if (f.type !== "Finding" || (highOnly && f.severity !== "high")) continue;
      const ds = (out.get(f.id) || []).filter((e) => e.relation === "about" && byId.get(e.target)?.type === "Dataset").map((e) => e.target);
      let ps = (out.get(f.id) || []).filter((e) => e.relation === "instance_of").map((e) => e.target);
      if (groupFilter) ps = ps.filter((p) => problemGroup(p) === groupFilter);
      if (level === "group") ps = ps.map(problemGroup);
      for (const d of ds) for (const p of new Set(ps)) {
        const k = d + "|" + p;
        if (!pairs.has(k)) pairs.set(k, {source: d, target: p, findings: new Set(), high: 0});
        const pr = pairs.get(k);
        if (!pr.findings.has(f.id)) { pr.findings.add(f.id); if (f.severity === "high") pr.high++; }
      }
    }
    const edges = [...pairs.values()];
    const ids = new Set(edges.flatMap((e) => [e.source, e.target]));
    return {nodes: [...ids].map((id) => byId.get(id)), edges};
  }

  /* ---------- layout ---------- */

  // Two columns: datasets left, problems right (grouped by problem group). Datasets are ordered by the mean
  // position of the problems they link to, which keeps crossings down.
  function bipartiteLayout(nodes, edges) {
    const groupsOrder = G.nodes.filter((n) => n.type === "Problem" && n.level === "group").map((n) => n.id);
    const weight = new Map();
    for (const e of edges) for (const id of [e.source, e.target]) weight.set(id, (weight.get(id) || 0) + e.findings.size);
    const probs = nodes.filter((n) => n.type === "Problem").sort((a, b) =>
      groupsOrder.indexOf(problemGroup(a.id)) - groupsOrder.indexOf(problemGroup(b.id)) || weight.get(b.id) - weight.get(a.id));
    const step = 19, top = 40, rows = Math.max(probs.length, nodes.length - probs.length);
    const H = Math.max(560, top * 2 + step * rows), W = 900;
    const P = new Map();
    const placeColumn = (list, x) => {
      const gap = (H - 2 * top) / Math.max(list.length, 1);
      list.forEach((n, i) => P.set(n.id, {x, y: top + gap * (i + 0.5)}));
    };
    placeColumn(probs, 600);
    const pos = new Map(probs.map((n, i) => [n.id, i]));
    const bary = new Map();
    for (const n of nodes) if (n.type === "Dataset") {
      let s = 0, w = 0;
      for (const e of edges) if (e.source === n.id) { s += pos.get(e.target) * e.findings.size; w += e.findings.size; }
      bary.set(n.id, w ? s / w : 0);
    }
    placeColumn(nodes.filter((n) => n.type === "Dataset").sort((a, b) => bary.get(a.id) - bary.get(b.id)), 230);
    return {P, W, H};
  }

  /* ---------- rendering helpers ---------- */

  let tip;
  function showTip(evt, lines) {
    tip.replaceChildren(...lines.map((l, i) => h(i ? "div" : "strong", {}, l)));
    tip.hidden = false;
    const r = root.querySelector(".kg-stage").getBoundingClientRect();
    let x = evt.clientX - r.left + 14, y = evt.clientY - r.top + 14;
    if (x + tip.offsetWidth > r.width) x = evt.clientX - r.left - tip.offsetWidth - 14;
    if (y + tip.offsetHeight > r.height) y = evt.clientY - r.top - tip.offsetHeight - 14;
    tip.style.left = x + "px"; tip.style.top = y + "px";
  }
  const hideTip = () => { tip.hidden = true; };

  function nodeMark(g, n, x, y, r, opts = {}) {
    const k = typeKey(n.type);
    if (n.type === "Finding" && n.severity === "high") g.append(s("circle", {cx: x, cy: y, r: r + 3.5, class: "kg-high"}));
    const shape = n.type === "Dataset" ? s("rect", {x: x - r, y: y - r, width: 2 * r, height: 2 * r, rx: 3})
      : s("circle", {cx: x, cy: y, r});
    shape.setAttribute("class", "kg-node kg-t-" + k + (opts.centre ? " kg-centre" : ""));
    shape.setAttribute("tabindex", "0");
    shape.setAttribute("role", "button");
    shape.setAttribute("aria-label", n.type + ": " + name(n));
    g.append(shape);
    return shape;
  }

  function wireNode(el, n, tipLines) {
    el.addEventListener("mousemove", (e) => showTip(e, tipLines));
    el.addEventListener("mouseleave", hideTip);
    el.addEventListener("click", () => { hideTip(); focus(n.id); });
    el.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); focus(n.id); } });
  }

  function clearStage() {
    const svg = root.querySelector("svg.kg-svg");
    svg.replaceChildren();
    const viewport = s("g", {class: "kg-viewport"});
    svg.append(viewport);
    state.zoom = {k: 1, x: 0, y: 0};
    applyZoom();
    return viewport;
  }

  function setViewBox(W, H) { root.querySelector("svg.kg-svg").setAttribute("viewBox", `0 0 ${W} ${H}`); }

  function applyZoom() {
    const vp = root.querySelector(".kg-viewport");
    if (vp) vp.setAttribute("transform", `translate(${state.zoom.x},${state.zoom.y}) scale(${state.zoom.k})`);
  }

  function enableZoom(svg) {
    let drag = null;
    svg.addEventListener("wheel", (e) => {
      e.preventDefault();
      const r = svg.getBoundingClientRect(), vb = svg.viewBox.baseVal;
      const px = ((e.clientX - r.left) / r.width) * vb.width, py = ((e.clientY - r.top) / r.height) * vb.height;
      const z = state.zoom, k = Math.min(6, Math.max(0.4, z.k * (e.deltaY < 0 ? 1.15 : 1 / 1.15)));
      z.x = px - ((px - z.x) * k) / z.k; z.y = py - ((py - z.y) * k) / z.k; z.k = k;
      applyZoom();
    }, {passive: false});
    svg.addEventListener("pointerdown", (e) => {
      if (e.target !== svg) return;
      drag = {x: e.clientX, y: e.clientY, zx: state.zoom.x, zy: state.zoom.y};
      svg.setPointerCapture(e.pointerId);
    });
    svg.addEventListener("pointermove", (e) => {
      if (!drag) return;
      const r = svg.getBoundingClientRect(), f = svg.viewBox.baseVal.width / r.width;
      state.zoom.x = drag.zx + (e.clientX - drag.x) * f; state.zoom.y = drag.zy + (e.clientY - drag.y) * f;
      applyZoom();
    });
    svg.addEventListener("pointerup", () => { drag = null; });
  }

  /* ---------- overview ---------- */

  function overview() {
    state.view = "overview"; state.trail = [];
    updateUrl();
    renderControls();
    const {nodes, edges} = overviewData(state.level, state.group, state.highOnly);
    const {P, W, H} = bipartiteLayout(nodes, edges);
    setViewBox(W, H);
    const vp = clearStage();
    if (!nodes.length) { vp.append(s("text", {x: W / 2, y: H / 2, "text-anchor": "middle", class: "kg-label"}, "No findings match these filters.")); renderOverviewPanel(nodes, edges); return; }
    vp.append(s("text", {x: 230, y: 18, "text-anchor": "middle", class: "kg-sector"}, "Datasets"),
      s("text", {x: 600, y: 18, "text-anchor": "middle", class: "kg-sector"}, state.level === "group" ? "Problem groups" : "Problems"));
    const maxW = Math.max(1, ...edges.map((e) => e.findings.size));
    const eg = s("g", {class: "kg-edges"}), ng = s("g");
    vp.append(eg, ng);
    const lines = new Map();
    for (const e of edges) {
      const a = P.get(e.source), b = P.get(e.target);
      const w = 0.6 + 6 * (e.findings.size / maxW);
      const mx = (a.x + b.x) / 2, path = `M${a.x},${a.y} C${mx},${a.y} ${mx},${b.y} ${b.x},${b.y}`;
      const ln = s("path", {d: path, "stroke-width": w, class: "kg-edge kg-curve"});
      const hit = s("path", {d: path, class: "kg-edge-hit kg-curve"});
      const d = byId.get(e.source), p = byId.get(e.target);
      hit.addEventListener("mousemove", (ev) => { ln.classList.add("kg-hot"); showTip(ev, [`${name(d)} × ${p.label}`, `${e.findings.size} finding${e.findings.size === 1 ? "" : "s"}, ${e.high} high severity`, "Click to list them"]); });
      hit.addEventListener("mouseleave", () => { ln.classList.remove("kg-hot"); hideTip(); });
      hit.addEventListener("click", () => { hideTip(); renderPairPanel(d, p, e); });
      eg.append(ln, hit);
      for (const id of [e.source, e.target]) (lines.get(id) || lines.set(id, []).get(id)).push(ln);
    }
    const deg = new Map();
    for (const e of edges) { deg.set(e.source, (deg.get(e.source) || 0) + e.findings.size); deg.set(e.target, (deg.get(e.target) || 0) + e.findings.size); }
    const maxDeg = Math.max(1, ...deg.values());
    for (const n of nodes) {
      const p = P.get(n.id), r = 4 + 6 * Math.sqrt((deg.get(n.id) || 0) / maxDeg);
      const g = s("g", {class: "kg-n"});
      const mark = nodeMark(g, n, p.x, p.y, r);
      const left = n.type === "Dataset";
      g.append(s("text", {x: p.x + (left ? -r - 7 : r + 7), y: p.y + 3.5, "text-anchor": left ? "end" : "start",
        class: "kg-label" + (left ? " kg-strong" : "")}, left ? name(n) : short(n.label, 44)));
      ng.append(g);
      const tipLines = [`${n.type}: ${n.type === "Dataset" ? name(n) : n.label}`, `${deg.get(n.id) || 0} finding links in this view`, "Click to open its neighbourhood"];
      wireNode(mark, n, tipLines);
      mark.addEventListener("mouseenter", () => (lines.get(n.id) || []).forEach((l) => l.classList.add("kg-hot")));
      mark.addEventListener("mouseleave", () => (lines.get(n.id) || []).forEach((l) => l.classList.remove("kg-hot")));
    }
    renderOverviewPanel(nodes, edges);
  }

  function renderOverviewPanel(nodes, edges) {
    const panel = root.querySelector(".kg-panel");
    panel.replaceChildren();
    panel.append(h("h3", {}, "Datasets and problems"));
    const nd = nodes.filter((n) => n.type === "Dataset").length;
    const nf = new Set(edges.flatMap((e) => [...e.findings])).size;
    panel.append(h("p", {}, `${nd} datasets, ${nodes.length - nd} ${state.level === "group" ? "problem groups" : "problems"}, ${nf} findings. ` +
      "Edge width is the number of findings. Hover an edge for counts, click it to list the findings; click a node to open its neighbourhood."));
    const top = [...edges].sort((a, b) => b.findings.size - a.findings.size).slice(0, 12);
    if (top.length) {
      panel.append(h("h4", {}, "Largest connections"));
      const t = h("table"); t.append(h("thead")); t.tHead.append(row(["Dataset", "Problem", "Findings", "High"], "th"));
      const tb = h("tbody");
      for (const e of top) {
        const d = byId.get(e.source), p = byId.get(e.target);
        const tr = row([name(d), p.label, String(e.findings.size), String(e.high)]);
        tr.classList.add("kg-click"); tr.tabIndex = 0;
        tr.addEventListener("click", () => renderPairPanel(d, p, e));
        tb.append(tr);
      }
      t.append(tb); panel.append(t);
    }
    panel.append(h("p", {class: "kg-muted"}, "The same counts as a table: "), );
    panel.lastChild.append(h("a", {href: new URL("problems/matrix/", siteRoot).href}, "dataset × problem matrix"), ".");
  }

  function row(cells, tag = "td") { const tr = h("tr"); for (const c of cells) tr.append(h(tag, {}, c)); return tr; }

  function renderPairPanel(d, p, e) {
    const panel = root.querySelector(".kg-panel");
    panel.replaceChildren();
    const back = h("button", {type: "button", class: "md-button kg-small"}, "← All connections");
    back.addEventListener("click", () => overview());
    panel.append(back, h("h3", {}, `${name(d)} × ${p.label}`));
    const links = h("p");
    links.append(link(d, "Dataset page"), " · ", link(p, "Problem page"));
    panel.append(links);
    const ul = h("ul", {class: "kg-list"});
    const fs = [...e.findings].map((id) => byId.get(id)).sort((a, b) => (a.severity === "high" ? 0 : 1) - (b.severity === "high" ? 0 : 1) || a.id.localeCompare(b.id));
    for (const f of fs) ul.append(findingItem(f));
    panel.append(ul);
  }

  function link(n, text) { return h("a", {href: pageUrl(n)}, text || name(n)); }

  function findingItem(f) {
    const li = h("li");
    const b = h("button", {type: "button", class: "kg-link"}, f.notation || f.id);
    b.addEventListener("click", () => focus(f.id));
    li.append(b, " ");
    if (f.severity) li.append(h("span", {class: "sev sev-" + f.severity}, f.severity), " ");
    li.append(short(f.label, 140), " ");
    li.append(h("a", {href: pageUrl(f), class: "kg-muted"}, "page"));
    return li;
  }

  /* ---------- focus (neighbourhood) ---------- */

  function neighbours(id) {
    const groups = new Map();
    const add = (key, rel, dir, other, e) => {
      if (!other) return;
      if (!groups.has(key)) groups.set(key, {rel, dir, items: []});
      groups.get(key).items.push({n: other, e});
    };
    for (const e of out.get(id) || []) add(e.relation + " →", e.relation, "out", byId.get(e.target), e);
    for (const e of inc.get(id) || []) add("← " + e.relation, e.relation, "in", byId.get(e.source), e);
    // Within a relation, keep like with like: by type, then ID (finding IDs carry their category letter).
    for (const g of groups.values()) g.items.sort((a, b) => a.n.type.localeCompare(b.n.type) || name(a.n).localeCompare(name(b.n), undefined, {numeric: true}));
    const rank = (g) => { const i = REL_ORDER.indexOf(g.rel); return i < 0 ? 99 : i; };
    return [...groups.entries()].sort((a, b) => rank(a[1]) - rank(b[1]) || a[0].localeCompare(b[0]));
  }

  function defaultSelection(groups) {
    const sel = new Set(); let total = 0;
    for (const [key, g] of groups) {
      if (!sel.size || total + g.items.length <= FOCUS_BUDGET) { sel.add(key); total += g.items.length; }
    }
    return sel;
  }

  function focus(id, keepSel) {
    const n = byId.get(id); if (!n) return;
    if (state.view !== "focus") state.trail = [];
    if (state.trail[state.trail.length - 1] !== id) state.trail.push(id);
    if (state.trail.length > 8) state.trail.shift();
    state.view = "focus"; state.centre = id;
    updateUrl();
    renderControls();
    const groups = neighbours(id);
    if (!keepSel) state.sel = defaultSelection(groups);
    const shown = groups.filter(([k]) => state.sel.has(k));
    const W = 900, H = 640, cx = W / 2, cy = H / 2;
    setViewBox(W, H);
    const vp = clearStage();
    const total = shown.reduce((t, [, g]) => t + g.items.length, 0);
    const ring = s("g"), nodesG = s("g");
    vp.append(ring, nodesG);
    let i = 0;
    const gap = shown.length > 1 ? 0.18 : 0; // radians between sectors
    const span = 2 * Math.PI - gap * shown.length;
    let angle = -Math.PI / 2;
    for (const [key, g] of shown) {
      const count = g.items.length;
      const width = span * (count / Math.max(total, 1));
      const radius = count > 36 ? [190, 270] : [235, 235];
      // sector label
      const mid = angle + width / 2;
      const lx = cx + 300 * Math.cos(mid), ly = cy + 300 * Math.sin(mid);
      nodesG.append(s("text", {x: lx, y: ly, "text-anchor": Math.cos(mid) < -0.2 ? "end" : Math.cos(mid) > 0.2 ? "start" : "middle", class: "kg-sector"},
        `${key.replaceAll("_", " ")} (${count})`));
      g.items.forEach(({n: m, e}, j) => {
        const a = angle + (width * (j + 0.5)) / count;
        const r = radius[j % radius.length];
        const x = cx + r * Math.cos(a), y = cy + r * Math.sin(a);
        ring.append(s("line", {x1: cx, y1: cy, x2: x, y2: y, class: "kg-edge kg-thin"}));
        const gg = s("g", {class: "kg-n"});
        const mark = nodeMark(gg, m, x, y, 6.5);
        if (count <= 40) {
          const anchor = Math.cos(a) < -0.2 ? "end" : Math.cos(a) > 0.2 ? "start" : "middle";
          const dx = anchor === "end" ? -10 : anchor === "start" ? 10 : 0, dy = anchor === "middle" ? (Math.sin(a) < 0 ? -11 : 17) : 4;
          gg.append(s("text", {x: x + dx, y: y + dy, "text-anchor": anchor, class: "kg-label kg-small-label"}, short(name(m), 24)));
        }
        nodesG.append(gg);
        const extra = [e.status && "status: " + e.status, e.basis && "basis: " + e.basis, m.severity && "severity: " + m.severity].filter(Boolean);
        wireNode(mark, m, [`${m.type}: ${short(name(m), 60)}`, ...(m.notation && m.label !== m.notation ? [short(m.label, 110)] : []), `${key.replaceAll("_", " ")}`, ...extra]);
        i++;
      });
      angle += width + gap;
    }
    const cg = s("g", {class: "kg-n"});
    nodeMark(cg, n, cx, cy, 13, {centre: true});
    cg.append(s("text", {x: cx, y: cy + 32, "text-anchor": "middle", class: "kg-label kg-strong"}, short(name(n), 44)));
    nodesG.append(cg);
    renderFocusPanel(n, groups);
  }

  function renderFocusPanel(n, groups) {
    const panel = root.querySelector(".kg-panel");
    panel.replaceChildren();
    const nav = h("div", {class: "kg-trail"});
    const ov = h("button", {type: "button", class: "kg-link"}, "Overview");
    ov.addEventListener("click", () => overview());
    nav.append(ov);
    for (const id of state.trail) {
      nav.append(" › ");
      const b = h("button", {type: "button", class: "kg-link"}, short(name(byId.get(id)), 22));
      if (id === n.id) b.disabled = true; else b.addEventListener("click", () => focus(id));
      nav.append(b);
    }
    panel.append(nav);
    const title = h("h3");
    title.append(h("span", {class: "kg-swatch kg-t-" + typeKey(n.type)}), " ", n.notation ? n.notation + ": " : "", n.label);
    panel.append(title);
    const meta = h("p", {class: "kg-meta"});
    meta.append(h("span", {class: "kg-type"}, n.type));
    if (n.severity) meta.append(" ", h("span", {class: "sev sev-" + n.severity}, n.severity));
    for (const k of ["verification", "scope", "evidence_type", "kind", "version", "date", "latest_version"]) if (n[k]) meta.append(" ", h("span", {class: "kg-muted"}, `${k.replace("_", " ")}: ${n[k]}`));
    panel.append(meta);
    if (n.description) panel.append(h("p", {}, short(n.description, 600)));
    if (n.mitigation) panel.append(h("p", {}, "Mitigation: " + n.mitigation));
    const links = h("p");
    links.append(h("a", {href: pageUrl(n), class: "md-button md-button--primary kg-small"}, "Open page"));
    if (n.url && n.url !== pageUrl(n)) links.append(" ", h("a", {href: n.url, class: "md-button kg-small", rel: "noopener"}, "Source"));
    panel.append(links);

    panel.append(h("h4", {}, "Relations"));
    panel.append(h("p", {class: "kg-muted"}, "Ticked relations are drawn; all are listed below."));
    const chips = h("div", {class: "kg-chips"});
    for (const [key, g] of groups) {
      const lab = h("label", {class: "kg-chip"});
      const cb = h("input", {type: "checkbox"});
      cb.checked = state.sel.has(key);
      cb.addEventListener("change", () => { cb.checked ? state.sel.add(key) : state.sel.delete(key); focus(n.id, true); });
      lab.append(cb, ` ${key.replaceAll("_", " ")} (${g.items.length})`);
      chips.append(lab);
    }
    panel.append(chips);
    for (const [key, g] of groups) {
      const det = h("details", {class: "kg-details"});
      if (g.items.length <= 12) det.open = true;
      det.append(h("summary", {}, `${key.replaceAll("_", " ")} (${g.items.length})`));
      const ul = h("ul", {class: "kg-list"});
      for (const {n: m, e} of g.items.slice(0, 400)) {
        if (m.type === "Finding") { ul.append(findingItem(m)); continue; }
        const li = h("li");
        const b = h("button", {type: "button", class: "kg-link"}, short(name(m), 70));
        b.addEventListener("click", () => focus(m.id));
        li.append(h("span", {class: "kg-swatch kg-t-" + typeKey(m.type)}), " ", b, " ", h("span", {class: "kg-type"}, m.type));
        if (e.status) li.append(" ", h("span", {class: "kg-muted"}, e.status));
        li.append(" ", h("a", {href: pageUrl(m), class: "kg-muted"}, "page"));
        ul.append(li);
      }
      if (g.items.length > 400) ul.append(h("li", {class: "kg-muted"}, `… and ${g.items.length - 400} more`));
      det.append(ul);
      panel.append(det);
    }
  }

  /* ---------- controls ---------- */

  function renderControls() {
    const c = root.querySelector(".kg-controls");
    c.replaceChildren();
    const search = h("input", {type: "search", placeholder: "Find a node: MIMIC-IV, leakage, EV-0001, mortality …", "aria-label": "Find a node", class: "kg-search"});
    const results = h("ul", {class: "kg-results", hidden: ""});
    search.addEventListener("input", () => {
      const q = search.value.trim().toLowerCase();
      results.replaceChildren();
      if (q.length < 2) { results.hidden = true; return; }
      const hits = [];
      for (const n of G.nodes) {
        const hay = (n.id + " " + (n.notation || "") + " " + n.label).toLowerCase();
        if (hay.includes(q)) { hits.push(n); if (hits.length > 40) break; }
      }
      hits.sort((a, b) => TYPES.indexOf(typeKey(a.type)) - TYPES.indexOf(typeKey(b.type)));
      for (const n of hits.slice(0, 30)) {
        const li = h("li"); const b = h("button", {type: "button", class: "kg-link"}, short(name(n), 80));
        b.addEventListener("click", () => { results.hidden = true; search.value = ""; focus(n.id); });
        li.append(h("span", {class: "kg-swatch kg-t-" + typeKey(n.type)}), " ", b, " ", h("span", {class: "kg-type"}, n.type));
        results.append(li);
      }
      if (!hits.length) results.append(h("li", {class: "kg-muted"}, "No node matches."));
      results.hidden = false;
    });
    const wrap = h("div", {class: "kg-searchwrap"}); wrap.append(search, results);
    c.append(wrap);
    if (state.view === "overview") {
      const lvl = h("select", {"aria-label": "Problem level"});
      for (const [v, t] of [["group", "Problem groups"], ["problem", "Individual problems"]]) { const o = h("option", {value: v}, t); o.selected = state.level === v; lvl.append(o); }
      lvl.addEventListener("change", () => { state.level = lvl.value; overview(); });
      const grp = h("select", {"aria-label": "Problem group"});
      grp.append(h("option", {value: ""}, "All problem groups"));
      for (const n of G.nodes.filter((x) => x.type === "Problem" && x.level === "group")) { const o = h("option", {value: n.id}, n.label); o.selected = state.group === n.id; grp.append(o); }
      grp.addEventListener("change", () => { state.group = grp.value; if (grp.value) state.level = "problem"; overview(); });
      const hi = h("label", {class: "kg-chip"}); const cb = h("input", {type: "checkbox"}); cb.checked = state.highOnly;
      cb.addEventListener("change", () => { state.highOnly = cb.checked; overview(); });
      hi.append(cb, " High severity only");
      c.append(lvl, grp, hi);
    } else {
      const b = h("button", {type: "button", class: "md-button kg-small"}, "← Overview");
      b.addEventListener("click", () => overview());
      c.append(b);
    }
    const reset = h("button", {type: "button", class: "md-button kg-small", title: "Reset zoom"}, "Reset zoom");
    reset.addEventListener("click", () => { state.zoom = {k: 1, x: 0, y: 0}; applyZoom(); });
    c.append(reset);
  }

  function legend() {
    const lg = root.querySelector(".kg-legend");
    lg.replaceChildren();
    for (const t of TYPES) {
      const it = h("span", {class: "kg-legend-item"});
      it.append(h("span", {class: "kg-swatch kg-t-" + t + (t === "Dataset" ? " kg-square" : "")}), " " + (TYPE_LABEL[t] || t));
      lg.append(it);
    }
    const hi = h("span", {class: "kg-legend-item"}); hi.append(h("span", {class: "kg-swatch kg-ring"}), " High-severity finding");
    lg.append(hi);
  }

  function updateUrl() {
    const p = new URLSearchParams();
    if (state.view === "focus") p.set("node", state.centre);
    else { if (state.level !== "group") p.set("level", state.level); if (state.group) p.set("group", state.group); if (state.highOnly) p.set("high", "1"); }
    const q = p.toString();
    history.replaceState(history.state, "", location.pathname + (q ? "#" + q : ""));
  }

  /* ---------- start ---------- */

  function start(el) {
    if (el.dataset.ready) return;
    el.dataset.ready = "1";
    root = el;
    siteRoot = new URL(el.dataset.root || "../../", location.href);
    state = {view: "overview", level: "group", group: "", highOnly: false, trail: [], sel: new Set(), zoom: {k: 1, x: 0, y: 0}};
    el.innerHTML = '<div class="kg-controls"></div><div class="kg-legend"></div><div class="kg-body"><div class="kg-stage">' +
      '<svg class="kg-svg" viewBox="0 0 900 640" role="img" aria-label="Knowledge graph view"></svg><div class="kg-tip" hidden></div></div>' +
      '<aside class="kg-panel"><p>Loading the graph …</p></aside></div>';
    tip = el.querySelector(".kg-tip");
    enableZoom(el.querySelector("svg"));
    fetch(new URL("api/graph.json", siteRoot)).then((r) => { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); }).then((g) => {
      index(g);
      legend();
      const p = new URLSearchParams(location.hash.slice(1));
      state.level = p.get("level") === "problem" ? "problem" : "group";
      state.group = byId.has(p.get("group")) ? p.get("group") : "";
      state.highOnly = p.get("high") === "1";
      if (byId.has(p.get("node"))) focus(p.get("node")); else overview();
    }).catch((err) => {
      el.querySelector(".kg-panel").replaceChildren(h("p", {}, "Could not load api/graph.json (" + err.message + "). The page has to be served over HTTP, for example with `zensical serve`."));
    });
  }

  // Works with and without instant navigation: start whenever the container appears.
  const scan = () => document.querySelectorAll("#kg-app").forEach(start);
  if (window.document$ && typeof window.document$.subscribe === "function") window.document$.subscribe(scan);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", scan); else scan();
  new MutationObserver(scan).observe(document.documentElement, {childList: true, subtree: true});
})();
