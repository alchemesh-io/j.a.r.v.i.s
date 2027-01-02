/* Architecture builder: a diagram editor whose building blocks are the work units (plus raw blocks, frames and text).
 *
 * Model (saved as is, in the browser and in the "builder file" .json):
 *   doc   = { format, version, name, nodes[], links[], view{x,y,k} }
 *   node  = { id, type: "unit"|"rect"|"frame"|"text"|"image"|"custom", x, y, w, h, label, fill, details?, kind?, unit? }
 *   a "custom" block: label (title), sub (subtitle), icon: { name } (an icon of icons.js) | { src } (a picture embedded as a data URL)
 *   layers: doc.layers = [{ id, name, parent?, hidden?, locked? }] are groups; a block joins one with g, and may carry name (a layer name), hidden, locked.
 *     The z-order is the order of doc.nodes, back to front.
 *   link  = { id, from, to, label, dashed, arrow: "end"|"both"|"none", color }
 * Exports: Excalidraw (.excalidraw, bound text and arrows, the builder doc is embedded to be re-imported), SVG, JSON.
 */
(() => {
  const app = document.getElementById("bb-app");
  const QS = new URLSearchParams(location.search), RO = false;                               // RO: read-only viewer, not offered by this service
  const SRC = "";                                                                  // no diagram is ever loaded from a URL
  if (RO) { app.classList.add("bb-embed"); document.documentElement.classList.add("bb-embedded"); }
  if (!app) return;
  // Feature switch, off by default: ?layers=1 turns the layer system on in this browser (kept in localStorage), ?layers=0 turns it off again.
  // Off, it is inert: no panel, shortcut or command, and the groups, names, hidden and locked flags a document carries are kept but ignored.
  const LAYERS = (() => {
    const q = QS.get("layers");
    try { if (!RO && (q === "1" || q === "0")) localStorage.setItem("bb.layers", q); return q === "1" || (q !== "0" && localStorage.getItem("bb.layers") === "1"); } catch { return q === "1"; }
  })();
  app.classList.toggle("bb-layers-on", LAYERS);
  const $ = (s, r = app) => r.querySelector(s);
  const $$ = (s, r = app) => [...r.querySelectorAll(s)];
  const DATA = JSON.parse(document.getElementById("bb-data").textContent);
  const UNITS = new Map(DATA.units.map((u) => [u.kind + ":" + u.name, u]));
  const BACK = new Map();                                              // unit key -> [{key, field}] who points at it
  DATA.units.forEach((u) => u.refs.forEach((r) => {
    const t = r.kind + ":" + r.name;
    if (!BACK.has(t)) BACK.set(t, []);
    BACK.get(t).push({ key: u.kind + ":" + u.name, field: r.field });
  }));

  const svg = $("#bb-svg"), stage = $("#bb-stage"), inspector = $("#bb-inspector"), nameInput = $("#bb-name");
  const NS = "http://www.w3.org/2000/svg";
  const SIZES = { unit: [230, 84], custom: [230, 84], rect: [170, 84], frame: [440, 280], text: [170, 30] };
  // backgrounds: white and greys, then each hue in three strengths, and one strong dark row; borders: one row of each
  const BACKGROUNDS = ["#ffffff", "#f1f3f5", "#dee2e6", "#adb5bd", "#495057", "#1e1e1e", "transparent",
    "#ffe3e3", "#fcc2d7", "#eebefa", "#d0bfff", "#bac8ff", "#a5d8ff", "#99e9f2",
    "#96f2d7", "#b2f2bb", "#d8f5a2", "#ffec99", "#ffd8a8", "#ffc9c9", "#e8dcd5",
    "#ffa8a8", "#faa2c1", "#e599f7", "#b197fc", "#91a7ff", "#74c0fc", "#66d9e8",
    "#63e6be", "#8ce99a", "#c0eb75", "#ffe066", "#ffc078", "#ff8787", "#bcaaa4",
    "#c92a2a", "#a61e4d", "#862e9c", "#5f3dc4", "#364fc7", "#1864ab", "#0b7285",
    "#087f5b", "#2b8a3e", "#5c940d", "#e67700", "#d9480f", "#e03131", "#5d4037"];
  const BORDERS = ["#1e1e1e", "#868e96", "#e03131", "#c2255c", "#9c36b5", "#6741d9", "#3b5bdb",
    "#1971c2", "#0c8599", "#099268", "#2f9e44", "#66a80f", "#f08c00", "#e8590c", "#795548", "#ffffff", "transparent"];
  const LINK_COLORS = ["#495057", "#e03131", "#e8590c", "#2f9e44", "#1971c2", "#6741d9"];
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
  const uid = () => Math.random().toString(36).slice(2, 10) + Math.random().toString(36).slice(2, 5);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  // icons: the markup of icons.js (window.BB_ICONS); an unknown name renders nothing and is logged, the editor keeps working
  const ICONS = window.BB_ICONS || {};
  // flip mirrors the drawing (the start of an arrow points back along the line); style is an inline style, which beats the .bb-i rules
  const svgIcon = (name, cls = "bb-i", flip = false, style = "") => {
    if (!(name in ICONS)) { console.error("builder: unknown icon", name); return ""; }
    const body = flip ? `<g transform="translate(24 0) scale(-1 1)">${ICONS[name]}</g>` : ICONS[name];
    return `<svg class="${cls}" viewBox="0 0 24 24" aria-hidden="true"${style ? ` style="${style}"` : ""}>${body}</svg>`;
  };
  // the static toolbar carries empty <svg data-icon="name"> placeholders (index.html): fill them before first paint
  const hydrateIcons = (root) => root.querySelectorAll("[data-icon]").forEach((el) => {
    const name = el.dataset.icon;
    if (!(name in ICONS)) console.error("builder: unknown icon", name);
    el.innerHTML = ICONS[name] || "";
  });
  hydrateIcons(app);
  // link style: path (straight|elbow|curve), line (solid|dashed|dotted), width, heads at both ends (none|arrow|triangle|dot)
  let linkDefaults = { path: "straight", line: "solid", width: 2, startHead: "none", endHead: "triangle", color: "#495057" };
  try { linkDefaults = { ...linkDefaults, ...JSON.parse(localStorage.getItem("bb.linkStyle") || "{}") }; } catch { /* storage unavailable */ }
  const newLink = (from, to, label = "") => ({ id: uid(), from, to, label, ...linkDefaults });
  function normalizeLink(l) {                                                        // diagrams saved before the link styles: arrow end|both|none, dashed
    if (l.endHead === undefined) { l.endHead = l.arrow === "none" ? "none" : "triangle"; l.startHead = l.arrow === "both" ? "triangle" : "none"; }
    if (!l.line) l.line = l.dashed ? "dashed" : "solid";
    l.path = l.path || "straight"; l.width = l.width || 2; l.color = l.color || "#495057"; l.startHead = l.startHead || "none";
    delete l.arrow; delete l.dashed;
    if (l.group) { l.wf = [...(l.wf || []), { g: l.group, s: l.step ?? 1 }]; }                // diagrams made when a relation had a single workflow
    delete l.group; delete l.step;
    return l;
  }
  const alignOf = (n) => (n.open && n.embed ? { h: "left", v: "top" } : { h: n.align || (n.type === "rect" ? "center" : "left"), v: n.valign || (n.type === "text" || n.type === "frame" ? "top" : "middle") });
  const human = (f) => f.replace(/Refs?$/, "").replace(/([A-Z])/g, " $1").toLowerCase().trim();

  // ---------------------------------------------------------------- state
  const blank = (name = "Untitled diagram") => ({ format: "jarvis-architecture-builder", version: 1, name, nodes: [], links: [], groups: [], layers: [], view: { x: 40, y: 40, k: 1 } });
  let doc = blank();
  let sel = new Set(), selLink = null, tool = "select", grid = true, linkFrom = null, dirty = false;
  const hist = { past: [], future: [] };
  let savedTimer = 0, autoTimer = 0;
  let tabs = [], activeTab = null;                                                   // [{id, doc, hist}]: every open diagram; the active one is `doc`

  const nodeById = (id) => doc.nodes.find((n) => n.id === id);
  const kindColor = (kind) => DATA.colors[kind] || { fill: "#e9ecef", stroke: "#495057" };
  const unitOf = (n) => (n.type === "unit" ? UNITS.get(n.kind + ":" + n.unit) : null);
  // an interface block lists the fields of its custom resource definition (name, type, * when required): the work unit's `fields`, synced from the CRD when the site is built
  const MAX_FIELDS = 120, FIELD_ROW = 15;
  const apiRows = (u) => (u && u.api ? [["kind", u.api.kind], ["group", u.api.group], ["version", u.api.version]].filter((r) => r[1]) : []);   // the apiVersion of the resource, split
  const collapsedOf = (n) => (n && n.collapsed) || [];
  const visibleFields = (u, n) => { const col = collapsedOf(n); return ((u && u.fields) || []).filter((x) => !col.some((p) => x.path.startsWith(p + "/"))); };   // a collapsed object hides everything under it
  const fieldRows = (list) => Math.min(list.length, MAX_FIELDS) + (list.length > MAX_FIELDS ? 1 : 0);
  const fieldsHtml = (u, n) => {
    const all = (u && u.fields) || [], a = apiRows(u); if ((!all.length && !a.length) || (n && n.compact)) return "";   // a compact block shows its title only
    const api = a.length ? `<div class="bb-api">${a.map(([k, v]) => `<div class="bb-fld"><span class="bb-fn">${k}</span><span class="bb-ft">${esc(v)}</span></div>`).join("")}</div>` : "";
    const col = collapsedOf(n), list = visibleFields(u, n);
    const rows = list.slice(0, MAX_FIELDS).map((x) => {
      const closed = col.includes(x.path), hidden = closed ? all.filter((y) => y.path.startsWith(x.path + "/")).length : 0;
      const tw = x.kids ? `<span class="bb-tw">${closed ? "\u25b8" : "\u25be"}</span>` : `<span class="bb-tw bb-tw-sp"></span>`;
      return `<div class="bb-fld${x.section ? " bb-sec" : ""}"><span class="bb-fl${x.kids ? " bb-fl-open" : ""}"${x.kids ? ` data-ftoggle="${n ? n.id : ""}" data-path="${esc(x.path)}" title="${closed ? "Expand" : "Collapse"}"` : ""} style="padding-left:${x.depth * 10}px">${tw}<span class="bb-fn">${esc(x.name)}${x.required ? "*" : ""}${hidden ? ` (+${hidden})` : ""}</span></span><span class="bb-ft">${esc(x.type)}</span></div>`;
    }).join("");
    return `<div class="bb-fields">${api}${rows}${list.length > MAX_FIELDS ? `<div class="bb-fmore"><span class="bb-fn">+${list.length - MAX_FIELDS} more</span></div>` : ""}</div>`;
  };
  const fieldsHeight = (u, n) => { const a = apiRows(u), list = visibleFields(u, n); return list.length || a.length ? 12 + (a.length ? a.length * FIELD_ROW + 9 : 0) + fieldRows(list) * FIELD_ROW : 0; };
  const expandable = (u) => !!(u && ((u.fields && u.fields.length) || u.api));
  function setCompact(n, on) {                                                      // compact: the title only, the height of a plain block; expanded: the height it had (kept in `fullH`, saved with the diagram)
    const u = unitOf(n); if (!n || !expandable(u) || !!n.compact === !!on) return;
    if (on) { n.fullH = n.h; n.h = SIZES.unit[1]; n.compact = true; }
    else { n.h = n.fullH || SIZES.unit[1] + fieldsHeight(u, n); delete n.fullH; delete n.compact; }
  }
  const twistSvg = (n, u, stroke) => !expandable(u) || n.id === "ghost" ? "" :
    `<g class="bb-twist" data-twist="${n.id}" role="button" aria-label="${n.compact ? "Expand" : "Compact"} the block"><title>${n.compact ? "Show the schema" : "Compact: title only"}</title>` +
    `<rect x="${n.x + n.w - 36}" y="${n.y}" width="36" height="36" fill="transparent"/>` +
    `<rect x="${n.x + n.w - 30}" y="${n.y + 7}" width="22" height="22" rx="5" fill="#ffffff" fill-opacity=".8" stroke="${stroke}" stroke-width="1.2"/>` +
    `<path d="${n.compact ? `M${n.x + n.w - 22} ${n.y + 12}l6 6-6 6` : `M${n.x + n.w - 25} ${n.y + 15}l6 6 6-6`}" fill="none" stroke="${stroke}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></g>`;
  function toggleField(n, path) {                                                   // collapse or expand one object of the schema; the block follows the number of rows it shows
    const u = unitOf(n); if (!n || !u) return;
    const before = fieldRows(visibleFields(u, n)), col = new Set(collapsedOf(n));
    if (col.has(path)) col.delete(path); else col.add(path);
    n.collapsed = [...col]; if (!n.collapsed.length) delete n.collapsed;
    const hk = n.compact ? "fullH" : "h";                                           // a compact block keeps its expanded height aside
    n[hk] = Math.max(SIZES.unit[1], (n[hk] || n.h) + (fieldRows(visibleFields(u, n)) - before) * FIELD_ROW);
  }
  function setAllFields(n, collapse) {                                              // collapse every object, or expand them all
    const u = unitOf(n); if (!n || !u) return;
    const before = fieldRows(visibleFields(u, n));
    n.collapsed = collapse ? u.fields.filter((x) => x.kids).map((x) => x.path) : []; if (!n.collapsed.length) delete n.collapsed;
    const hk = n.compact ? "fullH" : "h";
    n[hk] = Math.max(SIZES.unit[1], (n[hk] || n.h) + (fieldRows(visibleFields(u, n)) - before) * FIELD_ROW);
  }
  const titleOf = (n) => n.label || (unitOf(n) ? unitOf(n).title : n.unit || "");
  const snap = (v) => (grid ? Math.round(v / 10) * 10 : v);

  function snapshot() { return JSON.stringify({ nodes: doc.nodes, links: doc.links, groups: doc.groups, layers: doc.layers }); }
  function pushHistory() { hist.past.push(snapshot()); if (hist.past.length > 100) hist.past.shift(); hist.future = []; }
  function restore(s) { const o = JSON.parse(s); doc.nodes = o.nodes; doc.links = o.links; doc.groups = o.groups || []; doc.layers = o.layers || []; sel = new Set([...sel].filter((id) => { const n = nodeById(id); return n && !hiddenNode(n); })); if (selLink && !doc.links.find((l) => l.id === selLink)) selLink = null; changed(false); }
  function undo() { if (!hist.past.length) return; hist.future.push(snapshot()); restore(hist.past.pop()); }
  function redo() { if (!hist.future.length) return; hist.past.push(snapshot()); restore(hist.future.pop()); }

  // ---------------------------------------------------------------- layers: groups, z-order, hide and lock
  // doc.layers are the groups (not the workflows of doc.groups); a block joins one through node.g. The z-order is the order of doc.nodes, back to front.
  // A group is a contiguous run of it, at the place of its backmost block, and an empty group does not exist: buildTree() reads that structure,
  // applyTree() writes it back and enforces both rules. node.name is a layer name; node.hidden and node.locked are flags, and a group's flag covers its content.
  const MAX_DEPTH = 24;
  let GM = new Map(), GMsrc = null;
  const gmap = () => { if (GMsrc !== doc.layers || GM.size !== doc.layers.length) { GM = new Map(doc.layers.map((g) => [g.id, g])); GMsrc = doc.layers; } return GM; };
  const inherited = (o, key) => {                                                   // set by one of its groups; o is a block or a group
    const m = gmap(); let g = m.get("type" in o ? o.g : o.parent), k = 0;
    while (g && k++ < 50) { if (g[key]) return true; g = m.get(g.parent); }
    return false;
  };
  const flagged = (o, key) => !!o[key] || inherited(o, key);                       // on the block itself, or on one of its groups
  const hiddenNode = (n) => LAYERS && flagged(n, "hidden"), lockedNode = (n) => LAYERS && flagged(n, "locked");
  const linkShown = (l) => { const a = nodeById(l.from), b = nodeById(l.to); return !!a && !!b && !hiddenNode(a) && !hiddenNode(b); };
  const shownNodes = () => doc.nodes.filter((n) => !hiddenNode(n));
  function outerGroup(n) { const m = gmap(); let g = n.g && m.get(n.g), top = null, k = 0; while (g && k++ < 50) { top = g; g = g.parent && m.get(g.parent); } return top ? top.id : null; }

  // the tree: { kids: Map(parent id | null -> [{ t: "n" | "g", id }]) back to front, byId: Map of the groups }
  function buildTree() {
    const byId = new Map();
    doc.layers.forEach((g) => { if (g && g.id && !byId.has(g.id)) byId.set(g.id, g); });
    byId.forEach((g) => { if (g.parent && (!byId.has(g.parent) || g.parent === g.id)) delete g.parent; });
    byId.forEach((g) => { const seen = new Set([g.id]); let p = g.parent; while (p) { if (seen.has(p) || seen.size > MAX_DEPTH) { delete g.parent; break; } seen.add(p); p = byId.get(p).parent; } });   // a loop, or a chain deeper than MAX_DEPTH, is cut
    const kids = new Map([[null, []]]), placed = new Set();
    const list = (pid) => { if (!kids.has(pid)) kids.set(pid, []); return kids.get(pid); };
    const place = (g) => { if (placed.has(g.id)) return; placed.add(g.id); const p = g.parent ? byId.get(g.parent) : null; if (p) place(p); list(p ? p.id : null).push({ t: "g", id: g.id }); };
    doc.nodes.forEach((n) => { const g = n.g && byId.get(n.g); if (g) place(g); else delete n.g; list(g ? g.id : null).push({ t: "n", id: n.id }); });
    return { kids, byId };
  }
  function applyTree(T) {                                                           // write a tree back: the flat z-order, the parent of every block and group, no empty group
    const out = [], live = [], nodes = new Map(doc.nodes.map((n) => [n.id, n]));
    const walk = (pid) => (T.kids.get(pid) || []).forEach((it) => {
      if (it.t === "n") { const n = nodes.get(it.id); if (!n) return; if (pid) n.g = pid; else delete n.g; out.push(n); return; }
      const g = T.byId.get(it.id); if (!g) return;
      const before = out.length; walk(it.id);
      if (out.length === before) return;
      if (pid) g.parent = pid; else delete g.parent;
      live.push(g);
    });
    walk(null);
    const seen = new Set(out.map((n) => n.id));
    doc.nodes.forEach((n) => { if (!seen.has(n.id)) { delete n.g; out.push(n); } });   // a block the tree lost is kept, outside any group
    doc.nodes = out; doc.layers = live;
  }
  function normalizeLayers() { if (!LAYERS || (!doc.layers.length && !doc.nodes.some((n) => n.g))) return; applyTree(buildTree()); }
  const kidsOf = (T, pid) => T.kids.get(pid) || [];
  const rowKey = (it) => it.t + ":" + it.id, parseKey = (k) => ({ t: k[0], id: k.slice(2) });
  function descIds(T, gid, out = []) { kidsOf(T, gid).forEach((it) => (it.t === "n" ? out.push(it.id) : descIds(T, it.id, out))); return out; }
  const itemNodes = (T, it) => (it.t === "n" ? [it.id] : descIds(T, it.id));
  function parentOfItem(T, it) { for (const [pid, list] of T.kids) if (list.some((x) => x.t === it.t && x.id === it.id)) return pid; return null; }
  function selItems(T, set = sel) {                                                 // the selection as items: a group counts when all of its blocks are selected
    const out = [], walk = (pid) => kidsOf(T, pid).forEach((it) => {
      if (it.t === "n") { if (set.has(it.id)) out.push(it); return; }
      const ids = descIds(T, it.id);
      if (ids.length && ids.every((id) => set.has(id))) out.push(it); else walk(it.id);
    });
    walk(null); return out;
  }
  function withGroupMates(ids) {                                                    // a workflow highlight (playback, filter) also lights the blocks that share a group with a highlighted one:
    if (!LAYERS) return ids;                                                        // for each ancestor group, the blocks directly in it (not those of its subgroups), so the group reads as lit
    const direct = new Map();
    doc.nodes.forEach((n) => { if (n.g) { if (!direct.has(n.g)) direct.set(n.g, []); direct.get(n.g).push(n.id); } });
    if (!direct.size) return ids;
    const m = gmap(), out = new Set(ids), done = new Set();
    ids.forEach((id) => {
      const n = nodeById(id); let g = n && n.g && m.get(n.g), k = 0;
      while (g && k++ < 50 && !done.has(g.id)) { done.add(g.id); (direct.get(g.id) || []).forEach((x) => out.add(x)); g = g.parent && m.get(g.parent); }
    });
    return out;
  }
  function topMembers(id) { const n = nodeById(id), og = LAYERS && n && outerGroup(n); return og ? descIds(buildTree(), og) : [id]; }   // a click on a grouped block takes the whole outermost group
  function marqueeIds(inside) {                                                     // blocks fully enclosed; a group is one object, enclosed as a whole
    if (!LAYERS) return doc.nodes.filter(inside).map((n) => n.id);
    const objs = new Map();
    doc.nodes.forEach((n) => { if (hiddenNode(n) || lockedNode(n)) return; const k = n.g ? "g:" + outerGroup(n) : n.id; if (!objs.has(k)) objs.set(k, []); objs.get(k).push(n); });
    return [...objs.values()].filter((l) => l.every(inside)).flatMap((l) => l.map((n) => n.id));
  }
  function coveredGroups(ids) { const T = buildTree(), out = []; T.byId.forEach((g) => { const d = descIds(T, g.id); if (d.length && d.every((id) => ids.has(id))) out.push(g); }); return out; }
  function cloneGroups(defs, copies) {                                              // copies of blocks get copies of the groups that were entirely copied; the others lose their group
    const map = new Map(defs.filter((g) => g && g.id).map((g) => [g.id, uid()]));
    defs.forEach((g) => { if (!g || !g.id) return; doc.layers.push({ id: map.get(g.id), name: typeof g.name === "string" ? g.name : "", ...(map.has(g.parent) ? { parent: map.get(g.parent) } : {}), ...(g.hidden ? { hidden: true } : {}), ...(g.locked ? { locked: true } : {}) }); });
    copies.forEach((c) => { if (map.has(c.g)) c.g = map.get(c.g); else delete c.g; });
  }
  const nextGroupName = () => "Group " + (Math.max(0, ...doc.layers.map((g) => /^Group (\d+)$/.exec(g.name || "")).filter(Boolean).map((m) => +m[1])) + 1);
  function groupSel() {
    if (!LAYERS) return;
    const T = buildTree(), items = selItems(T); if (!items.length) return;
    pushHistory();
    const idx = new Map(doc.nodes.map((n, i) => [n.id, i])), z = (it) => Math.max(...itemNodes(T, it).map((id) => idx.get(id)));
    items.sort((a, b) => z(a) - z(b));
    const top = items[items.length - 1], pid = parentOfItem(T, top), before = kidsOf(T, pid), rem = new Set(items);
    const at = before.indexOf(top) - before.slice(0, before.indexOf(top)).filter((x) => rem.has(x)).length;
    T.kids.forEach((list, p) => { if (list.some((x) => rem.has(x))) T.kids.set(p, list.filter((x) => !rem.has(x))); });
    const g = { id: uid(), name: nextGroupName() };
    T.byId.set(g.id, g); T.kids.set(g.id, items);
    if (!T.kids.has(pid)) T.kids.set(pid, []);
    T.kids.get(pid).splice(at, 0, { t: "g", id: g.id });
    applyTree(T);
    sel = new Set(items.flatMap((it) => itemNodes(T, it))); selLink = null;
    changed();
  }
  function canUngroup() { const T = buildTree(); return selItems(T).some((it) => it.t === "g") || [...sel].some((id) => { const n = nodeById(id); return n && n.g; }); }
  function ungroupSel() {                                                           // the selected groups, or the group of a block picked alone
    if (!LAYERS) return;
    const T = buildTree(); let gs = selItems(T).filter((it) => it.t === "g");
    if (!gs.length) { const f = [...sel].map(nodeById).find((n) => n && n.g); if (!f) return; gs = [{ t: "g", id: f.g }]; }
    pushHistory();
    gs.forEach((it) => {
      const pl = kidsOf(T, parentOfItem(T, it)), i = pl.findIndex((x) => x.t === "g" && x.id === it.id); if (i < 0) return;
      pl.splice(i, 1, ...kidsOf(T, it.id)); T.kids.delete(it.id); T.byId.delete(it.id);
    });
    applyTree(T); changed();
  }
  function planMove(items, target, where) {                                         // the tree after moving items above / below a target, or into a group; null when that is not allowed
    const T = buildTree(), key = (x) => x.t + ":" + x.id, mv = new Set(items.map(key));
    if (target) {
      if (mv.has(key(target)) || (where === "into" && target.t !== "g")) return null;
      let pid = parentOfItem(T, target);
      for (let k = 0; pid && k < 50; k++) { if (mv.has("g:" + pid)) return null; pid = parentOfItem(T, { t: "g", id: pid }); }
    }
    const objs = [];
    T.kids.forEach((list) => list.forEach((x) => { if (mv.has(key(x))) objs.push(x); }));
    if (!objs.length) return null;
    const idx = new Map(doc.nodes.map((n, i) => [n.id, i])), z = (it) => Math.max(...itemNodes(T, it).map((id) => idx.get(id)));
    objs.sort((a, b) => z(a) - z(b));
    T.kids.forEach((list, p) => { if (list.some((x) => mv.has(key(x)))) T.kids.set(p, list.filter((x) => !mv.has(key(x)))); });
    let pid2 = null, at = 0;
    if (target) {
      if (where === "into") { pid2 = target.id; at = kidsOf(T, pid2).length; }
      else { pid2 = parentOfItem(T, target); const i = kidsOf(T, pid2).findIndex((x) => key(x) === key(target)); if (i < 0) return null; at = where === "above" ? i + 1 : i; }
    }
    if (!T.kids.has(pid2)) T.kids.set(pid2, []);
    T.kids.get(pid2).splice(at, 0, ...objs);
    return T;
  }
  function moveItems(items, target, where) { const T = planMove(items, target, where); if (!T) return false; pushHistory(); applyTree(T); changed(); return true; }
  function setFlag(it, key, on) {
    const o = it.t === "g" ? gmap().get(it.id) : nodeById(it.id); if (!o) return;
    pushHistory();
    if (on) o[key] = true; else delete o[key];
    if (key === "hidden" && on) {                                                   // what is hidden leaves the selection
      sel = new Set([...sel].filter((id) => { const n = nodeById(id); return n && !hiddenNode(n); }));
      const l = selLink && doc.links.find((x) => x.id === selLink); if (l && !linkShown(l)) selLink = null;
    }
    changed();
  }
  function setSelFlag(key, on) {
    const T = buildTree(), items = selItems(T); if (!items.length) return;
    pushHistory();
    items.forEach((it) => { const o = it.t === "g" ? T.byId.get(it.id) : nodeById(it.id); if (!o) return; if (on) o[key] = true; else delete o[key]; });
    if (key === "hidden" && on) sel = new Set([...sel].filter((id) => { const n = nodeById(id); return n && !hiddenNode(n); }));
    changed();
  }
  function clearFlags(key) { pushHistory(); doc.nodes.forEach((n) => delete n[key]); doc.layers.forEach((g) => delete g[key]); changed(); }

  function changed(autosave = true) {
    dirty = true;
    normalizeLayers();
    render();
    renderInspector();
    renderPalette();
    if (autosave) { clearTimeout(autoTimer); autoTimer = setTimeout(autosaveNow, 400); }
  }
  function autosaveNow() {
    if (RO) return;                                                                  // the viewer never touches what the editor saved
    syncTab();
    try { localStorage.setItem("bb.autosave", JSON.stringify(doc)); localStorage.setItem("bb.tabs", JSON.stringify({ active: activeTab, docs: tabs.map((t) => t.doc) })); } catch { /* storage unavailable */ }
  }
  function syncTab() { const t = tabs.find((x) => x.id === activeTab); if (t) t.doc = doc; }

  // ---------------------------------------------------------------- geometry
  const center = (n) => ({ x: n.x + n.w / 2, y: n.y + n.h / 2 });
  // free shapes of a raw block: a polygon outline (curves sampled), the area available to the text, and a markup for the canvas and the SVG export
  const SHAPES = [["rect", "Rectangle"], ["pill", "Pill"], ["ellipse", "Ellipse"], ["diamond", "Diamond"], ["hexagon", "Hexagon"], ["parallelogram", "Parallelogram"], ["cylinder", "Cylinder"], ["cloud", "Cloud"], ["document", "Document"], ["triangle", "Triangle"]];
  const arcPts = (cx, cy, rx, ry, a0, a1, steps = 24) => Array.from({ length: steps + 1 }, (_, i) => { const a = a0 + ((a1 - a0) * i) / steps; return [cx + rx * Math.cos(a), cy + ry * Math.sin(a)]; });
  const bezPts = (p0, c1, c2, p1, steps = 10) => Array.from({ length: steps + 1 }, (_, i) => { const t = i / steps, u = 1 - t; return [u * u * u * p0[0] + 3 * u * u * t * c1[0] + 3 * u * t * t * c2[0] + t * t * t * p1[0], u * u * u * p0[1] + 3 * u * u * t * c1[1] + 3 * u * t * t * c2[1] + t * t * t * p1[1]]; });
  const CLOUD = [[25, 55], [10, 55, 2, 45, 6, 34], [0, 25, 8, 14, 20, 15], [22, 5, 38, 0, 48, 7], [56, 0, 74, 2, 78, 14], [92, 12, 100, 26, 94, 36], [100, 46, 92, 55, 78, 55]];
  function shapePoints(n) {                                                           // absolute outline, null for the rectangle and the pill
    const { x, y, w, h } = n, cx = x + w / 2, cy = y + h / 2;
    switch (n.shape || "rect") {
      case "ellipse": return arcPts(cx, cy, w / 2, h / 2, 0, 2 * Math.PI, 64).slice(0, -1);
      case "diamond": return [[cx, y], [x + w, cy], [cx, y + h], [x, cy]];
      case "hexagon": { const i = Math.min(w * 0.22, h * 0.5); return [[x + i, y], [x + w - i, y], [x + w, cy], [x + w - i, y + h], [x + i, y + h], [x, cy]]; }
      case "parallelogram": { const k = Math.min(w * 0.2, h * 0.6); return [[x + k, y], [x + w, y], [x + w - k, y + h], [x, y + h]]; }
      case "triangle": return [[cx, y], [x + w, y + h], [x, y + h]];
      case "cylinder": { const ry = Math.min(h * 0.15, 18); return [...arcPts(cx, y + ry, w / 2, ry, Math.PI, 2 * Math.PI, 20), ...arcPts(cx, y + h - ry, w / 2, ry, 0, Math.PI, 20)]; }
      case "document": { const d = Math.min(12, h * 0.12); return [[x, y], [x + w, y], [x + w, y + h - d], ...bezPts([x + w, y + h - d], [x + w * 0.7, y + h + d * 0.2], [x + w * 0.3, y + h - d * 2.2], [x, y + h - d], 14).slice(1)]; }
      case "cloud": {
        const pts = [], sx = w / 100, sy = h / 60;
        let prev = CLOUD[0];
        pts.push([x + prev[0] * sx, y + prev[1] * sy]);
        CLOUD.slice(1).forEach((c) => { bezPts(prev, [c[0], c[1]], [c[2], c[3]], [c[4], c[5]], 8).slice(1).forEach((p) => pts.push([x + p[0] * sx, y + p[1] * sy])); prev = [c[4], c[5]]; });
        return pts;
      }
      default: return null;
    }
  }
  function shapeInner(n) {                                                            // the area of the shape where the text fits
    const sh = n.shape || "rect", { x, y, w, h } = n;
    let l = 0, t = 0, r = 0, b = 0;
    if (sh === "pill") l = r = Math.min(w, h) * 0.2;
    else if (sh === "ellipse") { l = r = w * 0.14; t = b = h * 0.14; }
    else if (sh === "diamond") { l = r = w * 0.25; t = b = h * 0.25; }
    else if (sh === "hexagon") l = r = Math.min(w * 0.22, h * 0.5) * 0.8;
    else if (sh === "parallelogram") l = r = Math.min(w * 0.2, h * 0.6) * 0.9;
    else if (sh === "cylinder") { t = Math.min(h * 0.15, 18) * 2; b = Math.min(h * 0.15, 18); }
    else if (sh === "cloud") { l = r = w * 0.12; t = h * 0.2; b = h * 0.14; }
    else if (sh === "document") b = Math.min(12, h * 0.12) * 2;
    else if (sh === "triangle") { l = r = w * 0.24; t = h * 0.42; b = h * 0.04; }
    return { x: x + l, y: y + t, w: Math.max(20, w - l - r), h: Math.max(16, h - t - b) };
  }
  const fillOp = (n) => (isFinite(n.fillOpacity) ? clamp(Number(n.fillOpacity), 0, 1) : n.type === "frame" ? 0.33 : 1);
  const frameFill = (n) => (n.fill && (n.fill !== "#ffffff" || isFinite(n.fillOpacity)) ? n.fill : "transparent");
  const hexA = (c, a) => (a >= 1 || !/^#[0-9a-f]{6}$/i.test(c || "") ? c : c + Math.round(a * 255).toString(16).padStart(2, "0"));   // Excalidraw takes the opacity of a background inside its colour
  const FILL_STYLES = [["solid", "Solid"], ["hatch", "Hatch"], ["cross", "Cross"], ["dots", "Dots"], ["dashed", "Dashed"]];
  // text on a dark background is written in white
  const isDark = (c) => { const m = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(c || ""); return !!m && 0.2126 * parseInt(m[1], 16) + 0.7152 * parseInt(m[2], 16) + 0.0722 * parseInt(m[3], 16) < 128; };
  const darkBlock = (n) => n.type !== "frame" && n.type !== "text" && n.type !== "image" && isDark(n.fill) && fillOp(n) >= 0.5 && (!n.fillStyle || n.fillStyle === "solid");
  const strokeHex = (c) => (/^#[0-9a-f]{6}$/i.test(c || "") ? c : "#495057");
  const patId = (st, c) => `bbp-${st}-${strokeHex(c).slice(1)}`;
  const nodeStroke = (n) => (n.type === "unit" ? kindColor(n.kind).stroke : n.type === "frame" ? n.stroke || "#868e96" : n.stroke || "#1e1e1e");
  const fillPaint = (n, stroke, fill) => (!n.fillStyle || n.fillStyle === "solid" ? fill : `url(#${patId(n.fillStyle, stroke)})`);
  function patternSvg(id, st, c) {                                                  // the marks are drawn in the stroke colour of the block; the gaps stay transparent
    const o = `id="${id}" patternUnits="userSpaceOnUse"`;
    if (st === "hatch") return `<pattern ${o} width="9" height="9" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="9" stroke="${c}" stroke-width="2"/></pattern>`;
    if (st === "cross") return `<pattern ${o} width="10" height="10" patternTransform="rotate(45)"><path d="M0 0V10M0 0H10" stroke="${c}" stroke-width="1.6" fill="none"/></pattern>`;
    if (st === "dots") return `<pattern ${o} width="10" height="10"><circle cx="5" cy="5" r="1.7" fill="${c}"/></pattern>`;
    return `<pattern ${o} width="16" height="10"><line x1="1.5" y1="5" x2="10.5" y2="5" stroke="${c}" stroke-width="2" stroke-linecap="round"/></pattern>`;
  }
  function patternDefs(nodes) {
    const seen = new Map();
    nodes.forEach((n) => { if (n.fillStyle && n.fillStyle !== "solid" && n.type !== "text" && n.type !== "image") { const c = strokeHex(nodeStroke(n)); seen.set(patId(n.fillStyle, c), [n.fillStyle, c]); } });
    return seen.size ? "<defs>" + [...seen].map(([id, [st, c]]) => patternSvg(id, st, c)).join("") + "</defs>" : "";
  }
  const exFill = (st) => ({ hatch: "hachure", cross: "cross-hatch", dots: "zigzag", dashed: "hachure" }[st] || "solid");
  function shapeEl(n, fill, stroke) {
    const sh = n.shape || "rect", base = `class="bb-box" fill="${fillPaint(n, stroke, fill)}" fill-opacity="${fillOp(n)}" stroke="${stroke}" stroke-width="2" stroke-linejoin="round"`;
    if (sh === "rect") return `<rect ${base} x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}" rx="10"/>`;
    if (sh === "pill") return `<rect ${base} x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}" rx="${Math.min(n.w, n.h) / 2}"/>`;
    if (sh === "ellipse") return `<ellipse ${base} cx="${n.x + n.w / 2}" cy="${n.y + n.h / 2}" rx="${n.w / 2}" ry="${n.h / 2}"/>`;
    const pts = shapePoints(n);
    if (!pts) return `<rect ${base} x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}" rx="10"/>`;
    const rim = sh === "cylinder" ? (() => { const ry = Math.min(n.h * 0.15, 18); return `<path d="M${n.x} ${n.y + ry}A${n.w / 2} ${ry} 0 0 0 ${n.x + n.w} ${n.y + ry}" fill="none" stroke="${stroke}" stroke-width="2"/>`; })() : "";
    return `<path ${base} d="M${pts.map((p) => p[0].toFixed(1) + " " + p[1].toFixed(1)).join("L")}Z"/>${rim}`;
  }
  function rayHit(c, dx, dy, pts) {                                                   // where the ray from c along (dx,dy) leaves the polygon
    let best = null;
    for (let i = 0; i < pts.length; i++) {
      const a = pts[i], b = pts[(i + 1) % pts.length], ex = b[0] - a[0], ey = b[1] - a[1], den = dx * ey - dy * ex;
      if (Math.abs(den) < 1e-9) continue;
      const t = ((a[0] - c.x) * ey - (a[1] - c.y) * ex) / den, u = ((a[0] - c.x) * dy - (a[1] - c.y) * dx) / den;
      if (t > 0 && u >= 0 && u <= 1 && (best === null || t > best)) best = t;
    }
    return best === null ? null : { x: c.x + dx * best, y: c.y + dy * best };
  }
  function edgePoint(n, tx, ty) {                                       // where the ray from the centre of n towards (tx,ty) leaves n
    const c = center(n), dx = tx - c.x, dy = ty - c.y;
    if (!dx && !dy) return c;
    if (n.type === "rect" && n.shape && n.shape !== "rect" && n.shape !== "pill") {              // links leave a free shape on its outline, not on its bounding box
      const hit = rayHit(c, dx, dy, shapePoints(n));
      if (hit) return hit;
    }
    const sx = dx ? (n.w / 2) / Math.abs(dx) : Infinity, sy = dy ? (n.h / 2) / Math.abs(dy) : Infinity, s = Math.min(sx, sy);
    return { x: c.x + dx * s, y: c.y + dy * s };
  }
  const NORM = { l: [-1, 0], r: [1, 0], t: [0, -1], b: [0, 1] };
  function anchorPoint(n, a) {                                                      // the place of an anchor on the outline of a block (free shapes: where the ray from the centre meets the outline)
    const raw = a.s === "l" ? { x: n.x, y: n.y + a.t * n.h } : a.s === "r" ? { x: n.x + n.w, y: n.y + a.t * n.h } : a.s === "t" ? { x: n.x + a.t * n.w, y: n.y } : { x: n.x + a.t * n.w, y: n.y + n.h };
    if (n.type === "rect" && n.shape && n.shape !== "rect" && n.shape !== "pill") {
      const c = center(n), hit = rayHit(c, raw.x - c.x, raw.y - c.y, shapePoints(n));
      if (hit) return hit;
    }
    return raw;
  }
  function anchorFromPoint(n, x, y) {                                               // the side of the block nearest to a point, and how far along it
    const d = { l: x - n.x, r: n.x + n.w - x, t: y - n.y, b: n.y + n.h - y }, side = Object.keys(d).sort((a, b) => d[a] - d[b])[0];
    const along = side === "l" || side === "r" ? (y - n.y) / n.h : (x - n.x) / n.w, len = side === "l" || side === "r" ? n.h : n.w;
    let t = clamp(along, 0.04, 0.96);
    if (Math.abs(t - 0.5) * len < 9) t = 0.5;                                      // a magnet on the middle of the side
    return { s: side, t: Math.round(t * 1000) / 1000 };
  }
  function orthoRoute(p, dp, q, dq, via) {                                        // a right-angled route that leaves p along dp and arrives at q against dq, never back through the blocks
    const G = 22, p1 = { x: p.x + dp[0] * G, y: p.y + dp[1] * G }, q1 = { x: q.x + dq[0] * G, y: q.y + dq[1] * G };
    const hp = dp[0] !== 0, hq = dq[0] !== 0;
    let mid;
    if (hp && hq) {
      let mx = null;
      if (via) mx = via.x;
      else if (dp[0] === dq[0]) mx = dp[0] > 0 ? Math.max(p1.x, q1.x) : Math.min(p1.x, q1.x);
      else if ((q1.x - p1.x) * dp[0] >= 0) mx = (p1.x + q1.x) / 2;
      if (mx === null) { const my = (p1.y + q1.y) / 2; mid = [p1, { x: p1.x, y: my }, { x: q1.x, y: my }, q1]; }
      else mid = [p1, { x: mx, y: p1.y }, { x: mx, y: q1.y }, q1];
    } else if (!hp && !hq) {
      let my = null;
      if (via) my = via.y;
      else if (dp[1] === dq[1]) my = dp[1] > 0 ? Math.max(p1.y, q1.y) : Math.min(p1.y, q1.y);
      else if ((q1.y - p1.y) * dp[1] >= 0) my = (p1.y + q1.y) / 2;
      if (my === null) { const mx = (p1.x + q1.x) / 2; mid = [p1, { x: mx, y: p1.y }, { x: mx, y: q1.y }, q1]; }
      else mid = [p1, { x: p1.x, y: my }, { x: q1.x, y: my }, q1];
    } else if (hp) {                                                              // leaves sideways, arrives vertically
      if (!via && (q1.x - p1.x) * dp[0] >= 0 && (q1.y - p1.y) * dq[1] <= 0) mid = [p1, { x: q1.x, y: p1.y }, q1];
      else { const ym = via ? via.y : (p1.y + q1.y) / 2; mid = [p1, { x: p1.x, y: ym }, { x: q1.x, y: ym }, q1]; }
    } else {                                                                      // leaves vertically, arrives sideways
      if (!via && (q1.y - p1.y) * dp[1] >= 0 && (q1.x - p1.x) * dq[0] <= 0) mid = [p1, { x: p1.x, y: q1.y }, q1];
      else { const xm = via ? via.x : (p1.x + q1.x) / 2; mid = [p1, { x: xm, y: p1.y }, { x: xm, y: q1.y }, q1]; }
    }
    const raw = [p, ...mid, q], out = [];
    raw.forEach((v) => {                                                          // drop repeated points and points in the middle of a straight run
      const a = out[out.length - 1];
      if (a && Math.abs(a.x - v.x) < 0.5 && Math.abs(a.y - v.y) < 0.5) return;
      const b = out[out.length - 2];
      if (a && b && ((Math.abs(a.x - b.x) < 0.5 && Math.abs(a.x - v.x) < 0.5) || (Math.abs(a.y - b.y) < 0.5 && Math.abs(a.y - v.y) < 0.5))) out.pop();
      out.push(v);
    });
    return out;
  }
  const rkey = (p, q) => `${Math.round(p.x)},${Math.round(p.y)},${Math.round(q.x)},${Math.round(q.y)}`;
  function linkGeom(l) {                                                            // the automatic path, or the route the user shaped (valid while both ends stay where they were)
    const g = linkGeomAuto(l);
    if (g && l.route && Array.isArray(l.route) && (l.path || "straight") === "elbow" && l.routeKey === rkey(g.p, g.q)) {
      const pts = [g.p, ...l.route, g.q], n = pts.length, i = Math.floor((n - 1) / 2);
      const mid = n <= 2 ? { x: (g.p.x + g.q.x) / 2, y: (g.p.y + g.q.y) / 2 } : n % 2 ? pts[(n - 1) / 2] : { x: (pts[i].x + pts[i + 1].x) / 2, y: (pts[i].y + pts[i + 1].y) / 2 };
      return { p: g.p, q: g.q, pts, d: "M" + pts.map((v) => `${v.x} ${v.y}`).join("L"), mid, route: true };
    }
    return g;
  }
  function simplifyRoute(all) {                                                     // no repeated point, no point in the middle of a straight run
    const out = [];
    all.forEach((v) => {
      const a = out[out.length - 1];
      if (a && Math.abs(a.x - v.x) < 0.5 && Math.abs(a.y - v.y) < 0.5) return;
      const b = out[out.length - 2];
      if (a && b && ((Math.abs(a.x - b.x) < 0.5 && Math.abs(a.x - v.x) < 0.5) || (Math.abs(a.y - b.y) < 0.5 && Math.abs(a.y - v.y) < 0.5))) out.pop();
      out.push(v);
    });
    return out;
  }
  // moves a corner (type "c") or a segment (type "s") of a right-angled route; `base` are the corners between p and q as they were when the drag began
  function routeMove(base, p, q, type, idx, pos) {
    const all = [p, ...base.map((v) => ({ ...v })), q], N = all.length, ax = (i) => (Math.abs(all[i].y - all[i + 1].y) < 0.5 ? "h" : "v");
    const axes = Array.from({ length: N - 1 }, (_, i) => ax(i));
    if (type === "c") {
      const j = idx + 1; let { x, y } = pos;
      if (j - 1 === 0) { if (axes[0] === "h") y = p.y; else x = p.x; }                      // the first run leaves the block straight
      if (j + 1 === N - 1) { if (axes[j] === "h") y = q.y; else x = q.x; }                  // the last run arrives straight
      all[j] = { x, y };
      if (j - 1 >= 1) { if (axes[j - 1] === "h") all[j - 1].y = y; else all[j - 1].x = x; }
      if (j + 1 <= N - 2) { if (axes[j] === "h") all[j + 1].y = y; else all[j + 1].x = x; }
      return all.slice(1, -1);
    }
    const i = idx, a = axes[i], v = a === "h" ? pos.y : pos.x, setC = (pt, val) => (a === "h" ? { x: pt.x, y: val } : { x: val, y: pt.y }), at = (pt, along) => (a === "h" ? { x: along, y: pt.y } : { x: pt.x, y: along });
    const m = { x: (all[i].x + all[i + 1].x) / 2, y: (all[i].y + all[i + 1].y) / 2 }, mAlong = a === "h" ? m.x : m.y;
    const lo = i === 0, hi = i === N - 2, out = all.slice(1, -1).map((pt) => ({ ...pt }));
    if (!lo && !hi) { out[i - 1] = setC(out[i - 1], v); out[i] = setC(out[i], v); return out; }
    if (lo && hi) {                                                                    // a single straight run between the two ends: it becomes a Z with the middle run moved
      const x1 = a === "h" ? p.x + (q.x - p.x) / 3 : p.x, y1 = a === "h" ? p.y : p.y + (q.y - p.y) / 3, x2 = a === "h" ? p.x + (2 * (q.x - p.x)) / 3 : q.x, y2 = a === "h" ? q.y : p.y + (2 * (q.y - p.y)) / 3;
      return a === "h" ? [{ x: x1, y: p.y }, { x: x1, y: v }, { x: x2, y: v }, { x: x2, y: q.y }] : [{ x: p.x, y: y1 }, { x: v, y: y1 }, { x: v, y: y2 }, { x: q.x, y: y2 }];
    }
    if (lo) { out[0] = setC(out[0], v); out.unshift(at(all[0], mAlong), setC(at(all[0], mAlong), v)); return out; }   // the run that touches the first end: a jog is added next to it
    out[out.length - 1] = setC(out[out.length - 1], v); out.push(setC(at(all[N - 1], mAlong), v), at(all[N - 1], mAlong)); return out;
  }
  function linkGeomAuto(l) {
    const a = nodeById(l.from), b = nodeById(l.to);
    if (!a || !b || a === b) return null;
    const ca = center(a), cb = center(b), path = l.path || "straight";
    const via = (l.via || []).filter((v) => v && isFinite(v.x) && isFinite(v.y));
    if (via.length && path !== "elbow") {
      const p = l.fromAnchor ? anchorPoint(a, l.fromAnchor) : edgePoint(a, via[0].x, via[0].y), q = l.toAnchor ? anchorPoint(b, l.toAnchor) : edgePoint(b, via[via.length - 1].x, via[via.length - 1].y), pts = [p, ...via, q];
      if (Math.hypot(q.x - p.x, q.y - p.y) < 4 && via.length < 2) return null;
      let d;
      if (path === "straight") d = "M" + pts.map((v) => `${v.x} ${v.y}`).join("L");
      else {                                                                          // a smooth curve through the waypoints (Catmull-Rom as cubic Béziers)
        d = `M${p.x} ${p.y}`;
        for (let i = 0; i < pts.length - 1; i++) {
          const p0 = pts[Math.max(0, i - 1)], p1 = pts[i], p2 = pts[i + 1], p3 = pts[Math.min(pts.length - 1, i + 2)];
          d += `C${p1.x + (p2.x - p0.x) / 6} ${p1.y + (p2.y - p0.y) / 6} ${p2.x - (p3.x - p1.x) / 6} ${p2.y - (p3.y - p1.y) / 6} ${p2.x} ${p2.y}`;
        }
      }
      const m = pts.length % 2 ? pts[(pts.length - 1) / 2] : { x: (pts[pts.length / 2 - 1].x + pts[pts.length / 2].x) / 2, y: (pts[pts.length / 2 - 1].y + pts[pts.length / 2].y) / 2 };
      return { p, q, pts, d, mid: m, via };
    }
    if (path === "straight") {
      const tb = l.toAnchor ? anchorPoint(b, l.toAnchor) : cb, ta = l.fromAnchor ? anchorPoint(a, l.fromAnchor) : ca;
      const p = l.fromAnchor ? anchorPoint(a, l.fromAnchor) : edgePoint(a, tb.x, tb.y), q = l.toAnchor ? anchorPoint(b, l.toAnchor) : edgePoint(b, ta.x, ta.y);
      if (Math.hypot(q.x - p.x, q.y - p.y) < 4) return null;
      return { p, q, pts: [p, q], d: `M${p.x} ${p.y}L${q.x} ${q.y}`, mid: { x: (p.x + q.x) / 2, y: (p.y + q.y) / 2 } };
    }
    const horiz = Math.abs(cb.x - ca.x) >= Math.abs(cb.y - ca.y), sg = (v) => (v >= 0 ? 1 : -1);
    if (l.fromAnchor || l.toAnchor) {                                               // elbow and curve with a pinned end: leave and enter by the side of the anchor
      const side = (from) => (horiz ? (from ? (cb.x >= ca.x ? "r" : "l") : (cb.x >= ca.x ? "l" : "r")) : (from ? (cb.y >= ca.y ? "b" : "t") : (cb.y >= ca.y ? "t" : "b")));
      const A = l.fromAnchor || { s: side(true), t: 0.5 }, Bn = l.toAnchor || { s: side(false), t: 0.5 };
      const p = anchorPoint(a, A), q = anchorPoint(b, Bn), dp = NORM[A.s], dq = NORM[Bn.s];
      if (Math.hypot(q.x - p.x, q.y - p.y) < 4) return null;
      if (path === "elbow") {
        const pts2 = orthoRoute(p, dp, q, dq, via.length ? via[0] : null), n2 = pts2.length;
        let m2;                                                                      // the handle sits on the middle segment (or on the corner of a two-segment route)
        if (n2 <= 3) m2 = pts2[1] || pts2[0];
        else { const i = Math.floor((n2 - 1) / 2); m2 = { x: (pts2[i].x + pts2[i + 1].x) / 2, y: (pts2[i].y + pts2[i + 1].y) / 2 }; }
        return { p, q, pts: pts2, d: "M" + pts2.map((v) => `${v.x} ${v.y}`).join("L"), mid: m2 };
      }
      const off = Math.max(40, Math.hypot(q.x - p.x, q.y - p.y) / 2), k1 = { x: p.x + dp[0] * off, y: p.y + dp[1] * off }, k2 = { x: q.x + dq[0] * off, y: q.y + dq[1] * off };
      const at2 = (t) => { const u = 1 - t; return { x: u * u * u * p.x + 3 * u * u * t * k1.x + 3 * u * t * t * k2.x + t * t * t * q.x, y: u * u * u * p.y + 3 * u * u * t * k1.y + 3 * u * t * t * k2.y + t * t * t * q.y }; };
      const m3 = at2(0.5);
      return { p, q, pts: [p, m3, q], d: `M${p.x} ${p.y}C${k1.x} ${k1.y} ${k2.x} ${k2.y} ${q.x} ${q.y}`, mid: m3 };
    }
    let p, q, c1, c2, pts, mid;
    if (horiz) {
      const dir = sg(cb.x - ca.x);
      p = { x: dir > 0 ? a.x + a.w : a.x, y: ca.y }; q = { x: dir > 0 ? b.x : b.x + b.w, y: cb.y };
      const off = Math.max(40, Math.abs(q.x - p.x) / 2), mx = via.length ? via[0].x : (p.x + q.x) / 2;
      pts = [p, { x: mx, y: p.y }, { x: mx, y: q.y }, q]; c1 = { x: p.x + dir * off, y: p.y }; c2 = { x: q.x - dir * off, y: q.y };
      mid = { x: mx, y: (p.y + q.y) / 2 };
    } else {
      const dir = sg(cb.y - ca.y);
      p = { x: ca.x, y: dir > 0 ? a.y + a.h : a.y }; q = { x: cb.x, y: dir > 0 ? b.y : b.y + b.h };
      const off = Math.max(40, Math.abs(q.y - p.y) / 2), my = via.length ? via[0].y : (p.y + q.y) / 2;
      pts = [p, { x: p.x, y: my }, { x: q.x, y: my }, q]; c1 = { x: p.x, y: p.y + dir * off }; c2 = { x: q.x, y: q.y - dir * off };
      mid = { x: (p.x + q.x) / 2, y: my };
    }
    if (Math.hypot(q.x - p.x, q.y - p.y) < 4) return null;
    if (path === "elbow") return { p, q, pts, d: "M" + pts.map((v) => `${v.x} ${v.y}`).join("L"), mid };
    const at = (t) => { const u = 1 - t; return { x: u * u * u * p.x + 3 * u * u * t * c1.x + 3 * u * t * t * c2.x + t * t * t * q.x, y: u * u * u * p.y + 3 * u * u * t * c1.y + 3 * u * t * t * c2.y + t * t * t * q.y }; };
    const m = at(0.5);
    return { p, q, pts: [p, m, q], d: `M${p.x} ${p.y}C${c1.x} ${c1.y} ${c2.x} ${c2.y} ${q.x} ${q.y}`, mid: m };
  }
  const toWorld = (ev) => { const r = svg.getBoundingClientRect(); return { x: (ev.clientX - r.left - doc.view.x) / doc.view.k, y: (ev.clientY - r.top - doc.view.y) / doc.view.k }; };

  // ---------------------------------------------------------------- rendering
  // an image block keeps its picture as a data URL (saved with the diagram); the canvas shows it through a blob URL, so a redraw never re-parses megabytes
  const blobCache = new Map();
  function imgUrl(n) {
    const src = n.src || "";
    if (!src.startsWith("data:")) return src;
    const hit = blobCache.get(n.id);
    if (hit && hit.src === src) return hit.url;
    try {
      const k = src.indexOf(","), meta = src.slice(5, k), b64 = /;base64$/.test(meta), mime = meta.replace(/;base64$/, "");
      const raw = b64 ? atob(src.slice(k + 1)) : decodeURIComponent(src.slice(k + 1)), arr = new Uint8Array(raw.length);
      for (let q = 0; q < raw.length; q++) arr[q] = raw.charCodeAt(q);
      const url = URL.createObjectURL(new Blob([arr], { type: mime }));
      blobCache.set(n.id, { src, url });
      return url;
    } catch { return src; }
  }
  // A custom block: an icon, a title and a subtitle, all chosen by the user. Its icon is a name of icons.js, or a picture embedded in the
  // block as a raster data URL (read from a local file, never fetched): a remote URL or a script can not get in through a saved or pasted diagram.
  const SAFE_IMG = /^data:image\/(png|jpeg|webp|gif)[;,]/i;
  const captionOf = (n) => (n.type === "custom" ? n.sub : n.kind) || "";
  function customIcon(n, cls = "bb-logo bb-cicon") {
    const ic = n.icon;
    if (!ic) return "";
    if (ic.name && ic.name.startsWith("brand:")) return "";                       // brand icons saved by earlier builds are no longer drawn
    if (ic.name) return svgIcon(ic.name, cls, false, `color:${strokeHex(n.stroke || "#1e1e1e")};stroke-width:1.8`);
    if (ic.src && SAFE_IMG.test(ic.src)) return `<img class="${cls}" src="${esc(imgUrl({ id: n.id + ":icon", src: ic.src }))}" alt="" draggable="false">`;
    return "";
  }
  const customDefaults = () => ({ label: "Title", sub: "Subtitle", icon: { name: "box" }, fill: "#ffffff", stroke: "#1e1e1e" });
  // edit: "label" or "sub" while that line is being edited in place (its element is left empty and marked for the editor)
  const customHtml = (n, stroke, edit = "") => `<div class="bb-card">${customIcon(n)}<div class="bb-ct"><b${edit === "label" ? ' class="bb-edit-me"' : ""}>${edit === "label" ? "" : esc(n.label || "")}</b>` +
    (n.sub || edit === "sub" ? `<i${edit === "sub" ? ' class="bb-edit-me"' : ""} style="color:${stroke}">${edit === "sub" ? "" : esc(n.sub || "")}</i>` : "") + "</div></div>";
  let editingId = null;                                                              // the block whose label is being edited: its own text is hidden while the editor shows it
  const JUSTIFY = { top: "flex-start", middle: "center", bottom: "flex-end" }, ITEMS = { left: "flex-start", center: "center", right: "flex-end" };
  function nodeSvg(n) {
    if (hiddenNode(n)) return "";
    const selected = (sel.has(n.id) ? " bb-sel" : "") + (stepFrom === n.id ? " bb-step-from" : "") + ((pinfo && n.type !== "frame" && !pinfo.nodes.has(n.id)) || (!pinfo && fset && n.type !== "frame" && !fset.has(n.id)) ? " bb-p-dim" : "") + (lockedNode(n) ? " bb-locked" : ""), al = alignOf(n);
    if (n.type === "image") {
      return `<g class="bb-node bb-image${selected}" data-id="${n.id}"><image href="${esc(imgUrl(n))}" x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}" preserveAspectRatio="none" draggable="false"/>` +
        `<rect x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}" fill="transparent"/></g>`;
    }
    if (n.type === "text") {
      return `<g class="bb-node bb-text${selected}" data-id="${n.id}"><rect class="bb-hit" x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}" fill="transparent"/>` +
        `<foreignObject x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}"><div xmlns="http://www.w3.org/1999/xhtml" class="bb-fo bb-fo-text" style="font-size:${n.size || 16}px;text-align:${al.h};justify-content:${JUSTIFY[al.v]}">${n.id === editingId ? "" : esc(n.label || "Text").replace(/\n/g, "<br>")}</div></foreignObject></g>`;
    }
    if (n.type === "frame") {
      const anchor = { left: "start", center: "middle", right: "end" }[al.h], tx = al.h === "left" ? n.x + 14 : al.h === "right" ? n.x + n.w - 14 : n.x + n.w / 2;
      const ty = al.v === "top" ? n.y + 24 : al.v === "bottom" ? n.y + n.h - 14 : n.y + n.h / 2 + 5;
      return `<g class="bb-node bb-frame${selected}" data-id="${n.id}"><rect class="bb-frame-hit" x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}" rx="14" fill="none" stroke="transparent" stroke-width="16"/><rect class="bb-box" x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}" rx="14" fill="${fillPaint(n, n.stroke || "#868e96", frameFill(n))}" fill-opacity="${fillOp(n)}" stroke="${n.stroke || "#868e96"}" stroke-width="2" stroke-dasharray="8 6"/>` +
        `<text class="bb-frame-label" x="${tx}" y="${ty}" text-anchor="${anchor}">${esc(n.label || "Frame")}</text></g>`;
    }
    const u = unitOf(n), isUnit = n.type === "unit";
    const stroke = isUnit ? kindColor(n.kind).stroke : n.stroke || "#1e1e1e";
    const fill = n.fill || "#ffffff";
    let inner;
    if (isUnit) {
      const logo = u && u.logo ? `<img class="bb-logo" src="${esc(u.logo)}" alt="" draggable="false">` : "";
      const desc = n.details && u && u.description ? `<div class="bb-desc">${esc(u.description)}</div>` : "";
      inner = n.id === editingId ? "" : `<div class="bb-card">${logo}<div class="bb-ct"><b>${esc(titleOf(n))}</b><i style="color:${stroke}">${esc(n.kind)}</i></div></div>${desc}${fieldsHtml(u, n)}`;
    } else if (n.type === "custom") {
      inner = n.id === editingId ? "" : customHtml(n, stroke);
    } else if (n.type === "rect" && n.kind) {                                         // a raw block with a kind reads like a work unit: title, then the kind in capitals
      inner = n.id === editingId ? "" : `<div class="bb-card"><div class="bb-ct"><b${n.size ? ` style="font-size:${n.size}px"` : ""}>${esc(n.label || "").replace(/\n/g, "<br>")}</b><i style="color:${stroke}">${esc(n.kind)}</i></div></div>`;
    } else {
      inner = n.id === editingId ? "" : `<div class="bb-raw" style="font-size:${n.size || 15}px">${esc(n.label || "").replace(/\n/g, "<br>")}</div>`;
    }
    const raw = n.type === "rect", fo = raw ? shapeInner(n) : { x: n.x, y: n.y, w: n.w, h: n.h };
    return `<g class="bb-node bb-${n.type}${selected}" data-id="${n.id}">${raw ? shapeEl(n, fill, stroke) : `<rect class="bb-box" x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}" rx="10" fill="${fillPaint(n, stroke, fill)}" fill-opacity="${fillOp(n)}" stroke="${stroke}" stroke-width="2"/>`}` +
      `<foreignObject x="${fo.x}" y="${fo.y}" width="${fo.w}" height="${fo.h}"><div xmlns="http://www.w3.org/1999/xhtml" class="bb-fo${darkBlock(n) ? " bb-dark" : ""}" style="justify-content:${JUSTIFY[al.v]};align-items:${ITEMS[al.h]};text-align:${al.h}">${inner}</div></foreignObject>${isUnit ? twistSvg(n, u, stroke) : ""}</g>`;
  }

  // ---------------------------------------------------------------- step groups: numbered sequences of links, each with its own numbering style
  const STEP_STYLES = [["I", "I, II, III"], ["A", "A, B, C"], ["i", "i, ii, iii"], ["a", "a, b, c"], ["1", "1, 2, 3"]];
  const STEP_COLORS = ["#1971c2", "#e8590c", "#2f9e44", "#6741d9", "#c2255c", "#0c8599"];
  let activeGroup = null;
  const groupById = (id) => (doc.groups || []).find((g) => g.id === id);
  const wfs = (l) => l.wf || [];
  const wfOf = (l, gid) => wfs(l).find((m) => m.g === gid);
  const addWf = (l, gid, st) => { l.wf = [...wfs(l).filter((m) => m.g !== gid), { g: gid, s: st }]; };
  const dropWf = (l, gid) => { l.wf = wfs(l).filter((m) => m.g !== gid); if (!l.wf.length) delete l.wf; };
  function stepFormat(style, n) {
    if (style === "1") return String(n);
    if (style === "A" || style === "a") { let t = "", k = n; while (k > 0) { const r = (k - 1) % 26; t = String.fromCharCode(65 + r) + t; k = Math.floor((k - 1) / 26); } return style === "a" ? t.toLowerCase() : t; }
    const R = [[1000, "M"], [900, "CM"], [500, "D"], [400, "CD"], [100, "C"], [90, "XC"], [50, "L"], [40, "XL"], [10, "X"], [9, "IX"], [5, "V"], [4, "IV"], [1, "I"]];
    let t = "", k = n; R.forEach(([v, r]) => { while (k >= v) { t += r; k -= v; } });
    return style === "i" ? t.toLowerCase() : t;
  }
  function stepMap() {                                                              // link id -> [{label, color, group, rank}]: the index of its step in each workflow it belongs to, written in that workflow's numbering
    const m = new Map();
    (doc.groups || []).forEach((g) => {
      const ls = doc.links.filter((l) => wfOf(l, g.id)), vals = [...new Set(ls.map((l) => wfOf(l, g.id).s ?? 1))].sort((a, b) => a - b);
      ls.forEach((l) => {
        const r = vals.indexOf(wfOf(l, g.id).s ?? 1) + 1;
        if (!m.has(l.id)) m.set(l.id, []);
        m.get(l.id).push({ label: stepFormat(g.style, r), color: g.color, group: g, rank: r });
      });
    });
    return m;
  }
  let badgeLayer = [];
  let steps = new Map(), pinfo = null, stepFrom = null, wfilter = "", fset = null, wfHtml = "";
  let player = null, playTimer = 0;
  const badgeList = (l) => { const all = steps.get(l.id) || [], f = player ? player.gid : wfilter; return f ? all.filter((e) => e.group.id === f) : all; };   // focusing on a workflow (filter or playback) hides the indexes of the others
  function badgeBoxes(g, list, l) {                                                 // one badge per workflow, side by side, ending just left of the relation label (centred on the link without a label)
    const ws = list.map((e) => Math.max(24, e.label.length * 8 + 12)), gap = 4, total = ws.reduce((a, b) => a + b, 0) + gap * (list.length - 1);
    const lw = l && l.label ? l.label.length * 7.2 + 12 : 0, x0 = lw ? g.mid.x - lw / 2 - 4 - total : g.mid.x - total / 2;
    return list.map((e, i) => ({ e, w: ws[i], cx: x0 + ws.slice(0, i).reduce((a, b) => a + b + gap, 0) + ws[i] / 2, cy: g.mid.y, h: 24 }));
  }
  function badgeSvg(g, list, l, live) {
    return badgeBoxes(g, list, l).map((q) => {
      const st = q.e, on = live && pinfo && player && st.group.id === player.gid && pinfo.cls.get(l && l.id) === " bb-p-now";
      const halo = on ? `<rect class="bb-halo" x="${q.cx - q.w / 2}" y="${q.cy - 12}" width="${q.w}" height="24" rx="12" fill="none" stroke="${st.color}" stroke-width="3"/>` : "";
      return `<g class="bb-step${on ? " bb-live" : ""}">${halo}<rect x="${q.cx - q.w / 2}" y="${q.cy - 12}" width="${q.w}" height="24" rx="12" fill="${st.color}" stroke="#fff" stroke-width="2"/><text x="${q.cx}" y="${q.cy + 4.5}" text-anchor="middle" font-size="13" font-weight="700" fill="#fff">${esc(st.label)}</text></g>`;
    }).join("");
  }

  const dashOf = (l) => (l.line === "dashed" ? ' stroke-dasharray="9 6"' : l.line === "dotted" ? ` stroke-dasharray="0.1 ${Math.max(5, l.width * 2.5)}" stroke-linecap="round"` : "");
  const markerId = (head, color) => `bbm-${head}-${color.slice(1)}`;
  function linkSvg(l) {
    if (!linkShown(l)) return "";
    if (wfilter && !pinfo && !wfOf(l, wfilter)) return "";                         // the workflow filter keeps only the relations of one workflow
    const g = linkGeom(l);
    if (!g) return "";
    const color = l.color || "#495057", sel_ = selLink === l.id ? " bb-sel" : "", w = l.width || 2;
    const mEnd = l.endHead !== "none" ? ` marker-end="url(#${markerId(l.endHead, color)})"` : "";
    const mStart = l.startHead !== "none" ? ` marker-start="url(#${markerId(l.startHead, color)})"` : "";
    const { x: mx, y: my } = g.mid;
    const label = l.label
      ? `<g class="bb-link-label"><rect x="${mx - l.label.length * 3.6 - 6}" y="${my - 11}" width="${l.label.length * 7.2 + 12}" height="22" rx="6"/><text x="${mx}" y="${my + 4}" text-anchor="middle">${esc(l.label)}</text></g>` : "";
    const pc = pinfo ? (pinfo.cls.get(l.id) || " bb-p-other") : "";
    const packet = "";
    const html = `<g class="bb-link${sel_}${pc}" data-link="${l.id}"><path class="bb-link-hit" d="${g.d}"/>` +
      `<path class="bb-link-line" d="${g.d}" stroke="${color}" stroke-width="${w}"${dashOf(l)}${mEnd}${mStart}/>${label}${packet}</g>`;
    const bl = badgeList(l);
    if (bl.length) badgeLayer.push(`<g class="bb-link-badges${pc}" data-link="${l.id}">${badgeSvg(g, bl, l, true)}</g>`);
    return html;
  }

  // one marker per head and colour; auto-start-reverse lets the same marker serve both ends
  function markerDefs(colors) {
    return "<defs>" + colors.map((c) => {
      const o = 'viewBox="0 0 10 10" markerUnits="userSpaceOnUse" markerWidth="15" markerHeight="15" orient="auto-start-reverse"';
      return `<marker id="${markerId("triangle", c)}" ${o} refX="9" refY="5"><path d="M0 0.5 L10 5 L0 9.5 z" fill="${c}"/></marker>` +
             `<marker id="${markerId("arrow", c)}" ${o} refX="9" refY="5"><path d="M1 1 L9 5 L1 9" fill="none" stroke="${c}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></marker>` +
             `<marker id="${markerId("dot", c)}" ${o} refX="5" refY="5"><circle cx="5" cy="5" r="3.6" fill="${c}"/></marker>`;
    }).join("") + "</defs>";
  }
  const linkColors = () => [...new Set(["#495057", ...LINK_COLORS, ...allLinks(doc.links, doc.nodes).map((l) => l.color).filter(Boolean)])];
  const markers = () => markerDefs(linkColors());

  // the preview of a link while it is drawn or reconnected: the very path the link will get, in its own style (an end that follows the pointer is a tiny ghost block)
  function previewSvg(tmp, free, accent) {
    const ghost = free ? { id: "__cursor", type: "rect", x: free.x - 1, y: free.y - 1, w: 2, h: 2 } : null;
    if (ghost) doc.nodes.push(ghost);
    let g = null;
    try { g = linkGeom(tmp); } finally { if (ghost) doc.nodes.pop(); }
    if (!g) return "";
    const color = tmp.color || "#495057", mk = (h) => (h && h !== "none" ? ` marker-${h === tmp.endHead ? "end" : "start"}="url(#${markerId(h, color)})"` : "");
    return `<path class="bb-link-line bb-preview" d="${g.d}" stroke="${color}" stroke-width="${tmp.width || 2}"${dashOf(tmp)}${mk(tmp.endHead)}${tmp.startHead && tmp.startHead !== "none" && tmp.startHead !== tmp.endHead ? mk(tmp.startHead) : ""} opacity=".7"/>`;
  }
  function linkHandlesSvg() {                                                        // dots to bend the selected link: drag a dot to move it, drag a pale dot to add a waypoint, double-click a dot to remove it
    const l = doc.links.find((x) => x.id === selLink), g = l && linkGeom(l);
    if (!g) return "";
    const k = doc.view.k, r = 5.5 / k, path = l.path || "straight", via = g.via || [];
    let out = `<circle class="bb-vend" data-vend="from" data-vlink="${l.id}" cx="${g.p.x}" cy="${g.p.y}" r="${r * 1.15}"><title>Drag onto another block to move the source</title></circle>` +
              `<circle class="bb-vend" data-vend="to" data-vlink="${l.id}" cx="${g.q.x}" cy="${g.q.y}" r="${r * 1.15}"><title>Drag onto another block to move the destination</title></circle>`;
    if (path === "elbow") {
      const pts = g.pts;
      for (let i = 0; i < pts.length - 1; i++) {
        if (Math.hypot(pts[i + 1].x - pts[i].x, pts[i + 1].y - pts[i].y) * doc.view.k < 22) continue;
        out += `<circle class="bb-via bb-via-add" data-vlink="${l.id}" data-rt="s" data-ridx="${i}" cx="${(pts[i].x + pts[i + 1].x) / 2}" cy="${(pts[i].y + pts[i + 1].y) / 2}" r="${r * 0.8}"><title>Drag to move this run</title></circle>`;
      }
      for (let i = 1; i < pts.length - 1; i++) out += `<circle class="bb-via bb-via-set" data-vlink="${l.id}" data-rt="c" data-ridx="${i - 1}" cx="${pts[i].x}" cy="${pts[i].y}" r="${r}"><title>Drag to move this corner</title></circle>`;
    } else {
      const pts = g.pts;
      for (let i = 0; i < pts.length - 1; i++) {
        const m = via.length === 0 ? g.mid : { x: (pts[i].x + pts[i + 1].x) / 2, y: (pts[i].y + pts[i + 1].y) / 2 };
        out += `<circle class="bb-via bb-via-add" data-vlink="${l.id}" data-viaadd="${i}" cx="${m.x}" cy="${m.y}" r="${r * 0.8}"><title>Drag to bend the link</title></circle>`;
      }
      via.forEach((v, i) => { out += `<circle class="bb-via bb-via-set" data-vlink="${l.id}" data-via="${i}" cx="${v.x}" cy="${v.y}" r="${r}"><title>Drag to move, double-click to remove</title></circle>`; });
    }
    return `<g class="bb-handles bb-linkhandles">${out}</g>`;
  }
  function handlesSvg() {
    if (player || editingId) return "";
    if (selLink && !sel.size) return linkHandlesSvg();
    if (!sel.size) return "";
    const nodes = [...sel].map(nodeById).filter((n) => n && !hiddenNode(n));
    if (!nodes.length) return "";
    const k = doc.view.k, pad = 5 / k;
    if (nodes.every((n) => lockedNode(n))) return `<g class="bb-handles">` + nodes.map((n) => `<rect class="bb-outline" x="${n.x - pad}" y="${n.y - pad}" width="${n.w + 2 * pad}" height="${n.h + 2 * pad}" rx="${12 / k}" fill="none"/>`).join("") + `</g>`;   // locked: no handle to move or resize it
    if (nodes.length > 1) {                                                          // several blocks: a thin outline on each and one box around the group
      const b = bbox(nodes), g = 9 / k;
      return `<g class="bb-handles bb-multi">` + nodes.map((n) => `<rect class="bb-outline bb-outline-item" x="${n.x - 3 / k}" y="${n.y - 3 / k}" width="${n.w + 6 / k}" height="${n.h + 6 / k}" rx="${12 / k}" fill="none"/>`).join("") +
        `<rect class="bb-outline bb-outline-group" x="${b.x0 - g}" y="${b.y0 - g}" width="${b.x1 - b.x0 + 2 * g}" height="${b.y1 - b.y0 + 2 * g}" rx="${6 / k}" fill="none"/>` +
        `<g class="bb-size" transform="translate(${(b.x0 + b.x1) / 2} ${b.y1 + g + 16 / k}) scale(${1 / k})"><rect x="-44" y="-11" width="88" height="22" rx="11"/><text y="4" text-anchor="middle">${Math.round(b.x1 - b.x0)} × ${Math.round(b.y1 - b.y0)}</text></g></g>`;
    }
    const n = nodes[0];
    const r = 4.5 / k, o = 18 / k, x0 = n.x - pad, y0 = n.y - pad, x1 = n.x + n.w + pad, y1 = n.y + n.h + pad;
    const corners = [["nw", x0, y0], ["ne", x1, y0], ["se", x1, y1], ["sw", x0, y1]];
    const sides = [["n", (x0 + x1) / 2, y0, true], ["s", (x0 + x1) / 2, y1, true], ["e", x1, (y0 + y1) / 2, false], ["w", x0, (y0 + y1) / 2, false]];
    const roomX = n.w * k > 56, roomY = n.h * k > 40;                                  // side handles only when the block is big enough for them
    const dots = [[n.x + n.w / 2, y0 - o], [x1 + o, n.y + n.h / 2], [n.x + n.w / 2, y1 + o], [x0 - o, n.y + n.h / 2]];
    return `<g class="bb-handles"><rect class="bb-outline" x="${x0}" y="${y0}" width="${x1 - x0}" height="${y1 - y0}" rx="${12 / k}" fill="none"/>` +
      sides.filter(([, , , h]) => (h ? roomX : roomY)).map(([h, x, y, horiz]) => { const w = (horiz ? 14 : 6) / k, hh = (horiz ? 6 : 14) / k; return `<rect class="bb-h bb-h-${h} bb-h-side" data-handle="${h}" x="${x - w / 2}" y="${y - hh / 2}" width="${w}" height="${hh}" rx="${3 / k}"/>`; }).join("") +
      corners.map(([h, x, y]) => `<rect class="bb-h bb-h-${h}" data-handle="${h}" x="${x - r}" y="${y - r}" width="${2 * r}" height="${2 * r}" rx="${2 / k}"/>`).join("") +
      dots.map(([x, y]) => `<circle class="bb-conn" data-conn="${n.id}" cx="${x}" cy="${y}" r="${5.5 / k}"/>`).join("") + "</g>";
  }

  // ---------------------------------------------------------------- a diagram inside a block
  // node.embed = { from: "local" | "repo", name, repo, path } refers to another diagram, read each time it is drawn, so its changes show.
  // "local" is an open tab or a diagram saved in this browser, by name; "repo" is a file of a repository. node.open shows it (the eye).
  const EMBED_HEAD = 56, EMBED_PAD = 10, EMBED_DEPTH = 3, EMBED_KINDS = new Set(["unit", "rect", "custom"]);
  let embedDepth = 0, embedSeen = new Map();                                        // embedSeen: the local diagrams read during one drawing
  const embedRead = new Map(), embedLoading = new Map();                            // the repository diagrams: read once per visit of the page
  const embedKey = (e) => `${e.repo}\n${e.path}`;
  function normalizeDiagram(d) {                                                    // a referenced diagram, made safe to draw
    const c = d && clean(JSON.parse(JSON.stringify(d)));
    if (!c || !Array.isArray(c.nodes)) return null;
    const nodes = c.nodes.filter((n) => n && n.id && [n.x, n.y, n.w, n.h].every(Number.isFinite));
    nodes.forEach((n) => { delete n.g; delete n.hidden; delete n.locked; });
    const ids = new Set(nodes.map((n) => n.id));
    const links = (c.links || []).filter((l) => l && ids.has(l.from) && ids.has(l.to)).map(normalizeLink).map((l) => { delete l.wf; return l; });
    return nodes.length ? { nodes, links } : null;
  }
  const rawLocal = (name) => { const tab = tabs.find((x) => x.doc && x.doc.name === name); return tab ? tab.doc : (library()[name] || {}).doc; };
  function loadEmbed(e) {                                                           // a repository diagram: fetched once, the canvas is drawn again when it arrives
    const key = embedKey(e);
    if (!embedLoading.has(key)) {
      const source = window.bbRepoDiagrams;
      embedLoading.set(key, Promise.resolve().then(() => source.load(e.repo, e.path)).then(normalizeDiagram).catch(() => null).then((d) => { embedRead.set(key, d); render(); }));
    }
    return embedLoading.get(key);
  }
  // the diagram a block refers to: { nodes, links }, null when it cannot be found, undefined while it loads
  function target(e) {
    if (e.from === "repo") { if (!embedRead.has(embedKey(e))) loadEmbed(e); return embedRead.get(embedKey(e)); }
    if (!embedSeen.has(e.name)) embedSeen.set(e.name, normalizeDiagram(rawLocal(e.name)));
    return embedSeen.get(e.name);
  }
  const isOpen = (n) => !!(n.open && n.embed && embedDepth < EMBED_DEPTH);
  function contentBox(d) {                                                          // the blocks and the bend points of the links
    const pts = d.nodes.flatMap((n) => [[n.x, n.y], [n.x + n.w, n.y + n.h]]).concat(d.links.flatMap((l) => {                                        // a label sits on its link: leave it room
      const half = l.label ? l.label.length * 3.6 + 8 : 0;
      return [...(l.via || []), ...(l.route || [])].flatMap((q) => [[q.x - half, q.y], [q.x + half, q.y]]);
    }));
    const xs = pts.map((q) => q[0]), ys = pts.map((q) => q[1]);
    return { x0: Math.min(...xs), y0: Math.min(...ys), x1: Math.max(...xs), y1: Math.max(...ys) };
  }
  // draws the diagram of `n` as if it were the current one: returns where it goes in the block, and how to go back
  function enterEmbed(n, d) {
    const b = contentBox(d), bw = Math.max(1, b.x1 - b.x0), bh = Math.max(1, b.y1 - b.y0);
    const w = n.w - 2 * EMBED_PAD, h = Math.max(1, n.h - EMBED_HEAD - EMBED_PAD), k = Math.max(0.05, Math.min(w / bw, h / bh, 1));
    const tx = n.x + EMBED_PAD + (w - bw * k) / 2 - b.x0 * k, ty = n.y + EMBED_HEAD - b.y0 * k;
    const kept = { doc, sel, selLink, wfilter, pinfo, fset, stepFrom, steps, badgeLayer }, v = doc.view;
    const own = (id) => n.id + "~" + id;                                             // unique ids: a diagram may be drawn in several blocks
    doc = { ...blank(kept.doc.name), view: { x: v.x + tx * v.k, y: v.y + ty * v.k, k: v.k * k },
            nodes: d.nodes.map((c) => ({ ...c, id: own(c.id) })), links: d.links.map((l) => ({ ...l, id: own(l.id), from: own(l.from), to: own(l.to) })) };
    sel = new Set(); selLink = null; wfilter = ""; pinfo = null; fset = null; stepFrom = null; steps = new Map(); badgeLayer = []; embedDepth++;
    return { tx, ty, k, transform: `translate(${tx} ${ty}) scale(${k})`, leave: () => { embedDepth--; ({ doc, sel, selLink, wfilter, pinfo, fset, stepFrom, steps, badgeLayer } = kept); } };
  }
  function embedSvg(n) {                                                            // read only: clicks go to the block that holds it
    if (!isOpen(n) || hiddenNode(n)) return "";
    const d = target(n.embed);
    if (!d) {
      const why = d === undefined ? "Loading the diagram…" : `Diagram not found: ${n.embed.name}`;
      return `<g class="bb-embed-g"><text x="${n.x + n.w / 2}" y="${n.y + Math.min(n.h - 8, EMBED_HEAD + 14)}" text-anchor="middle" font-size="12" fill="#868e96">${esc(why)}</text></g>`;
    }
    const at = enterEmbed(n, d);
    try {
      const first = doc.nodes.findIndex((c) => c.type !== "frame"), cut = first < 0 ? doc.nodes.length : first;
      const inner = doc.nodes.slice(0, cut).map(drawnSvg).join("") + doc.links.filter((l) => l.z === "back").map(linkSvg).join("") +
        doc.nodes.slice(cut).map(drawnSvg).join("") + doc.links.filter((l) => l.z !== "back").map(linkSvg).join("") + badgeLayer.join("");
      return `<g class="bb-embed-g" transform="${at.transform}">${inner.replace(/class="bb-node /g, 'class="bb-sub-node ').replace(/class="bb-link(-badges)?(?=[ "])/g, 'class="bb-sub-link$1').replace(/ data-(link|twist)="[^"]*"/g, "")}</g>`;
    } finally { at.leave(); }
  }
  const eyeSvg = (n) => {
    if (!n.embed || !EMBED_KINDS.has(n.type) || embedDepth || n.id === "ghost") return "";
    const label = n.open ? "Show the block only" : `Show the diagram: ${n.embed.name || "Untitled"}`, x = n.x + n.w - 32, y = n.y + 7;
    return `<g class="bb-eye" data-eye="${n.id}" role="button" aria-label="${esc(label)}" aria-pressed="${!!n.open}"><title>${esc(label)}</title>` +
      `<rect x="${x}" y="${y}" width="25" height="22" rx="5" fill="#ffffff" stroke="#868e96" stroke-width="1.2"/>` +
      `<svg x="${x + 4.5}" y="${y + 3}" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#343a40" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${ICONS[n.open ? "eye" : "eye-off"] || ""}</svg></g>`;
  };
  function setOpen(n, on) {                                                         // the block keeps a size for each state
    if (!n || !n.embed || !!n.open === !!on) return;
    if (on) {
      const d = target(n.embed), b = d && contentBox(d);
      n.closedW = n.w; n.closedH = n.h; n.open = true;
      n.w = n.openW || (b ? Math.min(2400, Math.max(n.w, Math.ceil(b.x1 - b.x0) + 2 * EMBED_PAD)) : n.w);
      n.h = n.openH || (b ? Math.min(1800, Math.max(n.h, Math.ceil(b.y1 - b.y0) + EMBED_HEAD + EMBED_PAD)) : n.h);
    } else {
      n.openW = n.w; n.openH = n.h; n.w = n.closedW || n.w; n.h = n.closedH || n.h; delete n.open;
    }
  }
  // every block and link, those of the shown diagrams too: for the patterns, the arrow heads and the logos of a picture
  const allBlocks = (nodes, depth = 0) => nodes.flatMap((n) => [n, ...(n.open && n.embed && depth < EMBED_DEPTH && target(n.embed) ? allBlocks(target(n.embed).nodes, depth + 1) : [])]);
  const allLinks = (links, nodes, depth = 0) => links.concat(nodes.flatMap((n) => (n.open && n.embed && depth < EMBED_DEPTH && target(n.embed) ? allLinks(target(n.embed).links, target(n.embed).nodes, depth + 1) : [])));
  async function settleEmbeds(nodes, depth = 0) {                                   // before a picture is made: wait for the diagrams it shows
    for (const n of nodes) {
      if (!n.open || !n.embed || depth >= EMBED_DEPTH) continue;
      if (n.embed.from === "repo" && !embedRead.has(embedKey(n.embed))) await loadEmbed(n.embed);
      const d = target(n.embed); if (d) await settleEmbeds(d.nodes, depth + 1);
    }
  }
  function drawnSvg(n) { return nodeSvg(n) + embedSvg(n) + eyeSvg(n); }

  function render() {
    if (!embedDepth) embedSeen = new Map();
    const v = doc.view;
    steps = stepMap(); pinfo = playInfo(); badgeLayer = [];
    if (wfilter && !groupById(wfilter)) wfilter = "";
    fset = wfilter ? withGroupMates(new Set(doc.links.filter((l) => wfOf(l, wfilter)).flatMap((l) => [l.from, l.to]))) : null;
    const firstBlock = doc.nodes.findIndex((n) => n.type !== "frame");                 // frames drawn before the first block are the background; the links go just above them
    svg.innerHTML = markers() + patternDefs(allBlocks(doc.nodes)) +
      `<rect class="bb-bg" x="-100000" y="-100000" width="200000" height="200000" data-bg="1"/>` +
      `<g id="bb-world" transform="translate(${v.x} ${v.y}) scale(${v.k})">` +
      doc.nodes.slice(0, firstBlock < 0 ? doc.nodes.length : firstBlock).map(drawnSvg).join("") +
      doc.links.filter((l) => l.z === "back").map(linkSvg).join("") +
      (firstBlock < 0 ? "" : doc.nodes.slice(firstBlock).map(drawnSvg).join("")) +
      doc.links.filter((l) => l.z !== "back").map(linkSvg).join("") +
      badgeLayer.join("") + handlesSvg() + `<g id="bb-overlay"></g></g>`;
    svg.classList.toggle("bb-grid", grid);
    svg.style.setProperty("--gs", `${20 * v.k}px`);
    svg.style.setProperty("--gx", `${v.x}px`);
    svg.style.setProperty("--gy", `${v.y}px`);
    $("#bb-hint").hidden = doc.nodes.length > 0;
    $$('[data-tool]').forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.tool === tool)));
    const pct = $("#bb-pct"); if (pct) pct.textContent = Math.round(v.k * 100) + "%";
    const sp = $("#bb-shapes"); if (sp) sp.hidden = tool !== "rect";
    const st = $("#bb-steps"); if (st) { st.hidden = tool !== "step"; if (tool === "step") renderSteps(); }
    app.classList.toggle("bb-step-mode", tool === "step");
    renderWFilter();
    if (RO) { const tl = $(".bb-tools"); if (tl) tl.hidden = !(doc.groups || []).some((g) => doc.links.some((l) => wfOf(l, g.id))); }
    $('[data-act="grid"]').setAttribute("aria-pressed", String(grid));
    const hb = $('[data-act="hover"]'); if (hb) { hb.hidden = RO; hb.setAttribute("aria-pressed", String(hoverFocus)); }
    svg.dataset.tool = tool;
    svg.classList.toggle("bb-pan", RO || !!player);   // these modes pan on drag whatever the tool: say so with the hand cursor
    applyHoverFocus();
  }

  // hover focus: over a block, it, the group it sits in and its relations (and the blocks at their other end) stay lit, the rest fades.
  // Classes are toggled on the drawn elements, never a re-render: that would rebuild the svg under the pointer.
  let hoverId = null, hoverFocus = true;                                            // the toggle, kept in this browser: off means hovering never changes the drawing
  try { hoverFocus = localStorage.getItem("bb.hoverFocus") !== "0"; } catch { /* storage unavailable */ }
  function applyHoverFocus() {
    const id = hoverId, n = id && nodeById(id);
    const base = hoverFocus && !RO && !!n && n.type !== "frame" && !hiddenNode(n) && !player && !editor && !drag && tool === "select" && !wfilter;   // not while another focus (playback, filter), an edit or a drag is on
    const links = base ? doc.links.filter((l) => (l.from === id || l.to === id) && linkShown(l)) : [];
    const lit = base ? withGroupMates(new Set([id, ...links.flatMap((l) => [l.from, l.to])])) : new Set();   // a block in a group lights the whole group, as in playback
    const on = base && (links.length > 0 || lit.size > 1);                          // a block with no relation and no group: leave the drawing alone rather than fade it for nothing
    svg.classList.toggle("bb-focusing", on);
    svg.querySelectorAll(".bb-hl").forEach((e) => e.classList.remove("bb-hl"));
    if (!on) return;
    svg.querySelectorAll(".bb-node[data-id]").forEach((e) => { const x = nodeById(e.dataset.id); if (lit.has(e.dataset.id) || (x && x.type === "frame")) e.classList.add("bb-hl"); });
    const ids = new Set(links.map((l) => l.id));
    svg.querySelectorAll("[data-link]").forEach((e) => { if (ids.has(e.dataset.link)) e.classList.add("bb-hl"); });
  }
  function setHover(id) { if (id === hoverId) return; hoverId = id; applyHoverFocus(); }
  svg.addEventListener("pointerover", (ev) => { const el = ev.target.closest && ev.target.closest(".bb-node[data-id]"); setHover(el ? el.dataset.id : null); });
  svg.addEventListener("pointerleave", () => setHover(null));

  // ---------------------------------------------------------------- palette: what is on the canvas, then one collapsible group per kind
  const openKinds = new Set();
  let onlyFree = false, usedOpen = true;
  const CTX_FIELDS = ["platformRef", "platformRefs", "serviceRef", "productSolutionRef", "hostRef", "ownerRef", "technologyRef", "cloudProviderRef", "regionRef"];
  function ctxOf(u) {                                              // a short context line: the platform of a service, the service of a feature, the owner of a platform…
    if (u.ctx !== undefined) return u.ctx;
    u.ctx = "";
    for (const f of CTX_FIELDS) { const r = u.refs.find((x) => x.field === f && UNITS.has(x.kind + ":" + x.name)); if (r) { u.ctx = UNITS.get(r.kind + ":" + r.name).title; break; } }
    return u.ctx;
  }
  const mark = (text, q) => {
    const t = String(text ?? ""), i = q ? t.toLowerCase().indexOf(q) : -1;
    return i < 0 ? esc(t) : esc(t.slice(0, i)) + "<mark>" + esc(t.slice(i, i + q.length)) + "</mark>" + esc(t.slice(i + q.length));
  };
  function locate(id) {                                            // select a block and bring it to the middle of the free canvas
    const n = nodeById(id);
    if (!n) return;
    sel = new Set([n.id]); selLink = null;
    const r = svg.getBoundingClientRect(), ins = insets(), v = doc.view, cx = ins.left + (r.width - ins.left - ins.right) / 2;
    v.x = cx - (n.x + n.w / 2) * v.k; v.y = r.height / 2 - (n.y + n.h / 2) * v.k;
    render(); renderInspector();
  }
  const CUSTOM_KEY = "@custom";                                                       // the key of the Custom block entry of the palette: it is not a work unit
  function renderPalette() {
    const list = $("#bb-list"), top = list.scrollTop, q = $("#bb-q").value.trim().toLowerCase();
    const usedCount = new Map(), firstNode = new Map();
    doc.nodes.filter((n) => n.type === "unit").forEach((n) => { const k = n.kind + ":" + n.unit; usedCount.set(k, (usedCount.get(k) || 0) + 1); if (!firstNode.has(k)) firstNode.set(k, n.id); });
    const tile = (u) => { const c = kindColor(u.kind); return `<span class="bb-tile" style="--kf:${c.fill};--ks:${c.stroke}">${u.logo ? `<img src="${esc(u.logo)}" alt="" loading="lazy" draggable="false">` : `<span>${esc((u.title || "?").trim().charAt(0).toUpperCase())}</span>`}</span>`; };
    const row = (u) => {
      const key = u.kind + ":" + u.name, on = usedCount.has(key), ctx = ctxOf(u);
      return `<button type="button" class="bb-item${on ? " bb-used" : ""}" draggable="true" data-key="${esc(key)}" title="${esc(u.description || u.title)}">${tile(u)}` +
        `<span class="bb-rt"><b>${mark(u.title, q)}</b>${ctx ? `<small>${mark(ctx, q)}</small>` : ""}</span>` +
        `<span class="bb-state" title="${on ? `On the canvas${usedCount.get(key) > 1 ? " ×" + usedCount.get(key) : ""}: click to add another one` : "Add to the canvas"}">${on ? "✓" : "+"}</span></button>`;
    };
    const match = (u) => !q || (u.title + " " + u.name + " " + u.description + " " + ctxOf(u)).toLowerCase().includes(q);
    const all = DATA.kinds.map((k) => ({ k, items: DATA.units.filter((u) => u.kind === k && match(u)) }));
    const groups = all.map((g) => ({ ...g, shown: onlyFree ? g.items.filter((u) => !usedCount.has(u.kind + ":" + u.name)) : g.items })).filter((g) => g.shown.length);
    // the units already drawn, to find them again on a big canvas
    const drawn = [...usedCount.keys()].map((k) => UNITS.get(k)).filter(Boolean).filter(match).sort((a, b) => a.title.localeCompare(b.title));
    const drawnHtml = drawn.length
      ? `<section class="bb-grp bb-grp-used"><button type="button" class="bb-gh" data-toggle-used aria-expanded="${usedOpen}">${svgIcon("chevron-right", "bb-i bb-chev")}` +
        `<span>On the canvas</span><em>${drawn.length}</em></button>` +
        (usedOpen ? `<div class="bb-gl">${drawn.map((u) => { const key = u.kind + ":" + u.name, c = usedCount.get(key); return `<button type="button" class="bb-item" data-locate="${firstNode.get(key)}" title="Show it on the canvas">${tile(u)}<span class="bb-rt"><b>${mark(u.title, q)}</b><small>${esc(u.kind)}${c > 1 ? " · ×" + c : ""}</small></span><span class="bb-state" style="opacity:1">⌖</span></button>`; }).join("")}</div>` : "") + "</section>" : "";
    const customRow = !q || "custom block your own icon title subtitle".includes(q)
      ? `<section class="bb-grp bb-grp-custom"><div class="bb-gl"><button type="button" class="bb-item" draggable="true" data-key="${CUSTOM_KEY}" title="A block with an icon, a title and a subtitle of your own">` +
        `<span class="bb-tile" style="--kf:#ffffff;--ks:#868e96">${svgIcon("id-card", "bb-i")}</span><span class="bb-rt"><b>Custom block</b><small>Your own icon, title and subtitle</small></span><span class="bb-state" title="Add to the canvas">+</span></button></div></section>` : "";
    list.innerHTML = customRow + drawnHtml + groups.map((g) => {
      const c = kindColor(g.k), open = q ? true : openKinds.has(g.k), usedN = g.items.filter((u) => usedCount.has(u.kind + ":" + u.name)).length;
      return `<section class="bb-grp"><button type="button" class="bb-gh" data-toggle="${esc(g.k)}" aria-expanded="${open}" style="--ks:${c.stroke};--kf:${c.fill}">` +
        `${svgIcon("chevron-right", "bb-i bb-chev")}` +
        `<i class="bb-gdot"></i><span>${esc(g.k)}</span>${usedN ? `<u>${usedN} used</u>` : ""}<em>${q || onlyFree ? g.shown.length + "/" : ""}${DATA.units.filter((u) => u.kind === g.k).length}</em></button>` +
        (open ? `<div class="bb-gl">${g.shown.map(row).join("")}</div>` : "") + "</section>";
    }).join("") || (customRow ? "" : '<p class="bb-more">No work unit matches.</p>');
    list.scrollTop = top;
    const total = groups.reduce((a, g) => a + g.shown.length, 0), cnt = $("#bb-count");
    if (cnt) cnt.textContent = q || onlyFree ? `${total} unit${total === 1 ? "" : "s"}` : `${DATA.units.length} units`;
    $('[data-pal="clear"]').hidden = !q;
    $('[data-pal="free"]').setAttribute("aria-pressed", String(onlyFree));
    firstResult = (groups[0] && groups[0].shown[0]) || null;
  }
  let firstResult = null;

  function addUnit(key, x, y, link) {
    const u = UNITS.get(key);
    if (!u) return null;
    pushHistory();
    const [w0, h0] = SIZES.unit, fh = fieldsHeight(u, null), w = fh ? Math.max(w0, 300) : w0, h = h0 + fh;   // an interface block is wide and tall enough for its fields
    const n = { id: uid(), type: "unit", kind: u.kind, unit: u.name, x: snap(x), y: snap(y), w, h, label: "", details: false, ...(fh ? { valign: "top" } : {}) };   // the title on top, the fields under it
    doc.nodes.push(n);
    if (link) doc.links.push(newLink(link.from, link.to === "self" ? n.id : link.to, link.label || ""));
    return n;
  }
  // the floating panels sit over the canvas: fitting and centring use the room that is left
  function insets() {
    const sr = stage.getBoundingClientRect(), vis = (el) => (el && getComputedStyle(el).display !== "none" ? el.getBoundingClientRect() : null);
    const l = vis($("#bb-palette")), r = vis(inspector);
    return { left: l ? Math.max(0, l.right - sr.left + 12) : 0, right: r ? Math.max(0, sr.right - r.left + 12) : 0, top: RO ? 56 : 64, bottom: RO ? 52 : 64 };
  }
  function viewCenter() { const r = svg.getBoundingClientRect(), i = insets(), cx = i.left + (r.width - i.left - i.right) / 2; return { x: (cx - doc.view.x) / doc.view.k, y: (r.height / 2 - doc.view.y) / doc.view.k }; }
  let cascade = 0;
  function addCustom(x, y) {
    pushHistory();
    const [w, h] = SIZES.custom, n = { id: uid(), type: "custom", x: snap(x), y: snap(y), w, h, ...customDefaults() };
    doc.nodes.push(n);
    return n;
  }
  function addFromPalette(key) {
    const c = viewCenter(), off = (cascade++ % 8) * 24;
    if (key === CUSTOM_KEY) {                                                          // the title is ready to be typed, as with the toolbar tool
      const n = addCustom(c.x - SIZES.custom[0] / 2 + off, c.y - SIZES.custom[1] / 2 + off);
      sel = new Set([n.id]); selLink = null; changed(); editLabel(n.id);
      return;
    }
    const n = addUnit(key, c.x - SIZES.unit[0] / 2 + off, c.y - SIZES.unit[1] / 2 + off);
    if (n) { sel = new Set([n.id]); selLink = null; changed(); }
  }

  // ---------------------------------------------------------------- interactions
  let drag = null;
  function startDrag(d) { drag = { moved: false, ...d }; }
  const minSize = { unit: [120, 56], custom: [120, 56], rect: [40, 28], frame: [80, 60], text: [30, 20], image: [24, 24] };

  svg.addEventListener("pointerdown", (ev) => {
    if (RO) {
      if (ev.button > 2) return;
      const tw = ev.target.closest && ev.target.closest("[data-twist]");
      if (tw) { setCompact(nodeById(tw.dataset.twist), !nodeById(tw.dataset.twist).compact); render(); tellHeight(); return; }   // the viewer: a view only, nothing is saved
      const ft = ev.target.closest && ev.target.closest("[data-ftoggle]");
      const ne = ev.target.closest && ev.target.closest("[data-id]"), nn = ne && nodeById(ne.dataset.id);
      startDrag({ kind: "pan", sx: ev.clientX, sy: ev.clientY, vx: doc.view.x, vy: doc.view.y, openUnit: nn && nn.type === "unit" ? nn.id : null, field: ft ? { id: ft.dataset.ftoggle, path: ft.dataset.path } : null });
      try { svg.setPointerCapture(ev.pointerId); } catch { /* ignore */ }
      return;
    }
    if (ev.button === 1 || ev.button === 2) { startDrag({ kind: "pan", sx: ev.clientX, sy: ev.clientY, vx: doc.view.x, vy: doc.view.y }); try { svg.setPointerCapture(ev.pointerId); } catch { /* ignore */ } ev.preventDefault(); return; }
    if (ev.button !== 0) return;
    if (player) { startDrag({ kind: "pan", sx: ev.clientX, sy: ev.clientY, vx: doc.view.x, vy: doc.view.y }); try { svg.setPointerCapture(ev.pointerId); } catch { /* ignore */ } return; }
    if (tool === "hand" || spaceDown) { startDrag({ kind: "pan", sx: ev.clientX, sy: ev.clientY, vx: doc.view.x, vy: doc.view.y }); try { svg.setPointerCapture(ev.pointerId); } catch { /* ignore */ } ev.preventDefault(); return; }
    svg.focus({ preventScroll: true });
    const t = ev.target, w = toWorld(ev);
    const twist = t.closest && t.closest("[data-twist]"), ftEl = t.closest && t.closest("[data-ftoggle]");
    const eye = t.closest && t.closest("[data-eye]");
    if (eye) { const en = nodeById(eye.dataset.eye); pushHistory(); setOpen(en, !en.open); changed(); render(); renderInspector(); ev.preventDefault(); return; }
    if (twist) { const tn = nodeById(twist.dataset.twist); pushHistory(); setCompact(tn, !tn.compact); changed(); render(); renderInspector(); ev.preventDefault(); return; }
    const handle = t.closest("[data-handle]"), conn = t.closest("[data-conn]"), nodeEl = t.closest("[data-id]"), linkEl = t.closest("[data-link]");
    try { svg.setPointerCapture(ev.pointerId); } catch { /* synthetic or ended pointer */ }

    const endEl = t.closest("[data-vend]");
    if (endEl) { startDrag({ kind: "reend", id: endEl.dataset.vlink, end: endEl.dataset.vend, sx: w.x, sy: w.y }); return; }
    const viaEl = t.closest("[data-vlink]");
    if (viaEl && viaEl.dataset.rt) { startDrag({ kind: "route", id: viaEl.dataset.vlink, rt: viaEl.dataset.rt, idx: parseInt(viaEl.dataset.ridx, 10), sx: w.x, sy: w.y }); return; }
    if (viaEl) {
      const l = doc.links.find((x) => x.id === viaEl.dataset.vlink);
      if (l) {
        const add = viaEl.dataset.viaadd !== undefined;
        startDrag({ kind: "via", id: l.id, idx: add ? parseInt(viaEl.dataset.viaadd, 10) : parseInt(viaEl.dataset.via, 10), add, sx: w.x, sy: w.y });
        return;
      }
    }
    if (handle) { const n = nodeById([...sel][0]); startDrag({ kind: "resize", h: handle.dataset.handle, n, o: { x: n.x, y: n.y, w: n.w, h: n.h }, sx: w.x, sy: w.y }); return; }
    if (conn) { startDrag({ kind: "link", from: conn.dataset.conn, x: w.x, y: w.y }); return; }
    if (tool === "link") {
      if (nodeEl) {
        if (linkFrom && linkFrom !== nodeEl.dataset.id) { createLink(linkFrom, nodeEl.dataset.id); linkFrom = null; return; }
        linkFrom = nodeEl.dataset.id; startDrag({ kind: "link", from: linkFrom, x: w.x, y: w.y, pick: true });
      } else linkFrom = null;
      return;
    }
    if (nodeEl && tool === "select") {
      const id = nodeEl.dataset.id, deep = LAYERS && (ev.metaKey || ev.ctrlKey), mem = deep ? [id] : topMembers(id);   // a grouped block takes its whole group; Ctrl/⌘ picks the block alone
      if (ev.shiftKey) { if (mem.every((i) => sel.has(i))) mem.forEach((i) => sel.delete(i)); else mem.forEach((i) => sel.add(i)); selLink = null; render(); renderInspector(); return; }
      const onIcon = !!t.closest(".bb-cicon") && sel.size === 1 && sel.has(id) && nodeById(id).type === "custom";   // a click on the icon of a custom block that is already selected opens the icon picker
      if (!sel.has(id) || (deep && sel.size > 1)) { sel = new Set(mem); selLink = null; render(); renderInspector(); }
      const items = withContained([...sel].map((i) => nodeById(i)));            // a locked block cannot be picked, but it follows the group or the frame that is moved
      startDrag({ kind: "move", sx: w.x, sy: w.y, items, o: items.map((n) => ({ x: n.x, y: n.y })), ids: new Set(items.map((n) => n.id)), ax: 0, ay: 0, icon: onIcon ? id : null, field: ftEl ? { id: ftEl.dataset.ftoggle, path: ftEl.dataset.path } : null });
      return;
    }
    if (tool === "step") {                                                              // click a link to number it, or click one block after the other to link and number them
      const nid = nodeEl && nodeEl.dataset.id, nn = nid && nodeById(nid);
      if (nn && nn.type !== "frame") stepClickNode(nid, ev.shiftKey);
      else if (linkEl) toggleStep(linkEl.dataset.link, ev.shiftKey);
      else { stepFrom = null; render(); }
      drag = null; return;
    }
    if (linkEl) {
      if (selLink !== linkEl.dataset.link || sel.size) { selLink = linkEl.dataset.link; sel = new Set(); render(); renderInspector(); }
      drag = null;
      const l = doc.links.find((x) => x.id === linkEl.dataset.link), g = l && linkGeom(l);     // dragging the line itself bends it: a waypoint appears under the pointer
      if (l && g && tool === "select") {
        let idx = 0, add = true;
        if ((l.path || "straight") === "elbow") {
          let best = Infinity;
          for (let i = 0; i < g.pts.length - 1; i++) {
            const a = g.pts[i], b = g.pts[i + 1], dx = b.x - a.x, dy = b.y - a.y, t = clamp(((w.x - a.x) * dx + (w.y - a.y) * dy) / (dx * dx + dy * dy || 1), 0, 1), dd = Math.hypot(w.x - (a.x + t * dx), w.y - (a.y + t * dy));
            if (dd < best) { best = dd; idx = i; }
          }
          startDrag({ kind: "route", id: l.id, rt: "s", idx, sx: w.x, sy: w.y });
          return;
        } else {
          let best = Infinity;
          for (let i = 0; i < g.pts.length - 1; i++) {
            const a = g.pts[i], b = g.pts[i + 1], dx = b.x - a.x, dy = b.y - a.y, t = clamp(((w.x - a.x) * dx + (w.y - a.y) * dy) / (dx * dx + dy * dy || 1), 0, 1), dd = Math.hypot(w.x - (a.x + t * dx), w.y - (a.y + t * dy));
            if (dd < best) { best = dd; idx = i; }
          }
        }
        startDrag({ kind: "via", id: l.id, idx, add, sx: w.x, sy: w.y });
      }
      return;
    }
    if (tool !== "select") { startDrag({ kind: "create", type: tool, sx: w.x, sy: w.y }); return; }
    // background in select mode
    startDrag({ kind: "marquee", sx: w.x, sy: w.y, base: ev.shiftKey ? new Set(sel) : new Set(), shift: ev.shiftKey });
  });

  svg.addEventListener("pointermove", (ev) => {
    if (!drag) return;
    const w = toWorld(ev), v = doc.view;
    if (drag.kind === "pan") {
      const dx = ev.clientX - drag.sx, dy = ev.clientY - drag.sy;
      if (!drag.moved && Math.hypot(dx, dy) < 3) return;
      drag.moved = true; v.x = drag.vx + dx; v.y = drag.vy + dy; render(); return;
    }
    if (drag.kind === "move") {
      const dx = w.x - drag.sx, dy = w.y - drag.sy;
      if (!drag.moved) { if (Math.hypot(dx, dy) * v.k < 3) return; drag.moved = true; pushHistory(); }
      drag.items.forEach((n, i) => { n.x = snap(drag.o[i].x + dx); n.y = snap(drag.o[i].y + dy); });
      const tx = drag.items[0].x - drag.o[0].x, ty = drag.items[0].y - drag.o[0].y;
      shiftLinks(drag.ids, tx - drag.ax, ty - drag.ay); drag.ax = tx; drag.ay = ty;
      render(); return;
    }
    if (drag.kind === "route") {
      const l = doc.links.find((x) => x.id === drag.id), g0 = l && linkGeom(l); if (!l || !g0) return;
      if (!drag.moved) {
        if (Math.hypot(w.x - drag.sx, w.y - drag.sy) * v.k < 3) return;
        drag.moved = true; pushHistory(); drag.p = g0.p; drag.q = g0.q; drag.base = g0.pts.slice(1, -1).map((q) => ({ ...q }));
      }
      l.route = routeMove(drag.base, drag.p, drag.q, drag.rt, drag.idx, { x: snap(w.x), y: snap(w.y) }); l.routeKey = rkey(drag.p, drag.q);
      render(); return;
    }
    if (drag.kind === "reend") {
      const l = doc.links.find((x) => x.id === drag.id); if (!l) return;
      drag.moved = true;
      const fixed = nodeById(drag.end === "from" ? l.to : l.from), over = nodeNear(w.x, w.y, fixed.id, 12 / v.k);
      const anc = over ? anchorFromPoint(over, w.x, w.y) : null, tgt = over ? anchorPoint(over, anc) : w;
      const same = over && over.id === (drag.end === "from" ? l.from : l.to);
      const tmp = { ...l, id: "__preview", route: undefined, via: same ? l.via : undefined };
      if (drag.end === "from") { tmp.from = over ? over.id : "__cursor"; tmp.fromAnchor = anc || undefined; } else { tmp.to = over ? over.id : "__cursor"; tmp.toAnchor = anc || undefined; }
      $("#bb-overlay").innerHTML = previewSvg(tmp, over ? null : w) + (over ? `<rect class="bb-target" x="${over.x - 4}" y="${over.y - 4}" width="${over.w + 8}" height="${over.h + 8}" rx="12"/><circle class="bb-anchor" cx="${tgt.x}" cy="${tgt.y}" r="${6 / v.k}"/>` : "");
      return;
    }
    if (drag.kind === "via") {
      const l = doc.links.find((x) => x.id === drag.id); if (!l) return;
      if (!drag.moved) {
        if (Math.hypot(w.x - drag.sx, w.y - drag.sy) * v.k < 3) return;
        drag.moved = true; pushHistory();
        if (drag.add) { l.via = [...(l.via || [])]; l.via.splice(drag.idx, 0, { x: drag.sx, y: drag.sy }); }
      }
      l.via = l.via || [{ x: w.x, y: w.y }];
      l.via[drag.idx] = { x: snap(w.x), y: snap(w.y) };
      render(); return;
    }
    if (drag.kind === "resize") {
      const dx = w.x - drag.sx, dy = w.y - drag.sy, o = drag.o, n = drag.n, h = drag.h, [mw, mh] = minSize[n.type];
      if (!drag.moved) { if (Math.hypot(dx, dy) * v.k < 2) return; drag.moved = true; pushHistory(); }
      let x = o.x, y = o.y, ww = o.w, hh = o.h;
      if (h.includes("e")) ww = Math.max(mw, snap(o.w + dx));
      if (h.includes("s")) hh = Math.max(mh, snap(o.h + dy));
      if (h.includes("w")) { const nx = Math.min(snap(o.x + dx), o.x + o.w - mw); ww = o.x + o.w - nx; x = nx; }
      if (h.includes("n")) { const ny = Math.min(snap(o.y + dy), o.y + o.h - mh); hh = o.y + o.h - ny; y = ny; }
      if (n.type === "image" && n.lock !== false && !ev.shiftKey) {                                  // keep the proportions (hold Shift to stretch)
        const ratio = o.w / o.h, ew = h.includes("e") || h.includes("w"), ns = h.includes("n") || h.includes("s");
        if (ew && ns) { const sc = Math.max(ww / o.w, hh / o.h); ww = Math.max(mw, o.w * sc); hh = ww / ratio; }
        else if (ew) hh = ww / ratio;
        else hh = hh, ww = hh * ratio;
        ww = Math.round(ww); hh = Math.round(hh);
        if (h.includes("w")) x = o.x + o.w - ww;
        if (h.includes("n")) y = o.y + o.h - hh;
      }
      Object.assign(n, { x, y, w: ww, h: hh }); render(); renderInspector(true); return;
    }
    if (drag.kind === "link") {
      drag.moved = true;
      const over = nodeAt(w.x, w.y, drag.from);
      const tmp = { id: "__preview", from: drag.from, to: over ? over.id : "__cursor", label: "", ...linkDefaults };
      $("#bb-overlay").innerHTML = previewSvg(tmp, over ? null : w) + (over ? `<rect class="bb-target" x="${over.x - 4}" y="${over.y - 4}" width="${over.w + 8}" height="${over.h + 8}" rx="12"/>` : "");
      return;
    }
    if (drag.kind === "create" || drag.kind === "marquee") {
      drag.moved = true; drag.ex = w.x; drag.ey = w.y;
      const x = Math.min(drag.sx, w.x), y = Math.min(drag.sy, w.y), ww = Math.abs(w.x - drag.sx), hh = Math.abs(w.y - drag.sy);
      $("#bb-overlay").innerHTML = `<rect class="${drag.kind === "marquee" ? "bb-marquee" : "bb-creating"}" x="${x}" y="${y}" width="${ww}" height="${hh}" rx="8"/>`;
    }
  });

  function withContained(nodes) {                                                   // the blocks, plus everything whose centre lies inside a frame that is moved (nested frames included)
    const out = new Set(nodes);
    const grow = (f) => doc.nodes.forEach((o) => {
      if (out.has(o) || o === f) return;
      const c = center(o), tol = 2;
      if (o.type === "frame") {                                                      // a frame follows only when it fits inside the moved one: a parent, or a frame that merely overlaps, never moves
        if (o.x >= f.x - tol && o.y >= f.y - tol && o.x + o.w <= f.x + f.w + tol && o.y + o.h <= f.y + f.h + tol && o.w * o.h < f.w * f.h) { out.add(o); grow(o); }
      } else if (c.x >= f.x && c.x <= f.x + f.w && c.y >= f.y && c.y <= f.y + f.h) out.add(o);
    });
    nodes.filter((n) => n.type === "frame").forEach(grow);
    return [...out];
  }
  function shiftLinks(set, dx, dy) {                                                 // links between moved blocks keep their waypoints and their shaped route
    if (!dx && !dy) return;
    doc.links.forEach((l) => {
      if (!set.has(l.from) || !set.has(l.to)) return;
      if (l.via) l.via = l.via.map((v) => ({ x: v.x + dx, y: v.y + dy }));
      if (l.route) { l.route = l.route.map((v) => ({ x: v.x + dx, y: v.y + dy })); const k = (l.routeKey || "").split(",").map(Number); if (k.length === 4) l.routeKey = `${k[0] + dx},${k[1] + dy},${k[2] + dx},${k[3] + dy}`; }
    });
  }
  function nodeNear(x, y, except, tol) {                                            // the block under a point, or within a few pixels of its edge
    const hit = nodeAt(x, y, except); if (hit) return hit;
    for (let i = doc.nodes.length - 1; i >= 0; i--) { const n = doc.nodes[i]; if (n.id !== except && n.type !== "frame" && !hiddenNode(n) && !lockedNode(n) && x >= n.x - tol && x <= n.x + n.w + tol && y >= n.y - tol && y <= n.y + n.h + tol) return n; }
    return null;
  }
  function nodeAt(x, y, except) {
    for (let i = doc.nodes.length - 1; i >= 0; i--) {
      const n = doc.nodes[i];
      if (n.id !== except && n.type !== "frame" && !hiddenNode(n) && !lockedNode(n) && x >= n.x && x <= n.x + n.w && y >= n.y && y <= n.y + n.h) return n;
    }
    return null;
  }

  svg.addEventListener("pointerup", (ev) => {
    if (!drag) return;
    const d = drag, w = toWorld(ev);
    drag = null;
    try { svg.releasePointerCapture(ev.pointerId); } catch { /* already released */ }
    if (d.kind === "pan" && RO && !d.moved && d.field) { toggleField(nodeById(d.field.id), d.field.path); render(); tellHeight(); return; }
    if (d.kind === "pan" && RO) { if (!d.moved && d.openUnit) { const un = nodeById(d.openUnit), uu = un && unitOf(un); if (uu) window.open(new URL(uu.href, location.href).href, "_top"); } return; }
    if (d.kind === "pan") { if (!d.moved && d.bg) { sel = new Set(); selLink = null; render(); renderInspector(); } else autosaveNow(); return; }
    if (d.kind === "move") {
      if (d.moved) changed();
      else if (d.icon) toggleIconPicker(d.icon);
      else if (d.field) { const fn = nodeById(d.field.id); if (fn) { pushHistory(); toggleField(fn, d.field.path); changed(); render(); renderInspector(); } }   // a click on an object of the schema: collapse or expand it
      return;
    }
    if (d.kind === "resize") { if (d.moved) changed(); return; }
    if (d.kind === "via") { if (d.moved) changed(); return; }
    if (d.kind === "route") {
      if (d.moved) { const l = doc.links.find((x) => x.id === d.id); if (l && l.route) l.route = simplifyRoute([d.p, ...l.route, d.q]).slice(1, -1); changed(); }
      return;
    }
    if (d.kind === "reend") {
      $("#bb-overlay").innerHTML = "";
      const l = doc.links.find((x) => x.id === d.id); if (!l || !d.moved) return;
      const keep = nodeById(d.end === "from" ? l.to : l.from), over = nodeNear(w.x, w.y, keep.id, 12 / doc.view.k);
      if (!over) { render(); return; }                                                                   // dropped on nothing: nothing changes
      const from = d.end === "from" ? over.id : l.from, to = d.end === "to" ? over.id : l.to, same = over.id === (d.end === "from" ? l.from : l.to);
      if (!same && doc.links.some((x) => x !== l && x.from === from && x.to === to)) { flash("These two blocks are already linked in that direction"); render(); return; }
      pushHistory();
      if (!same) { l.from = from; l.to = to; delete l.via; }
      delete l.route; delete l.routeKey;
      const anc = anchorFromPoint(over, w.x, w.y);
      if (d.end === "from") l.fromAnchor = anc; else l.toAnchor = anc;
      changed(); return;
    }
    if (d.kind === "link") {
      $("#bb-overlay").innerHTML = "";
      const over = nodeAt(w.x, w.y, d.from);
      if (over) { createLink(d.from, over.id); linkFrom = null; }
      else if (d.pick) { /* click on the source: wait for the target click */ }
      else render();
      return;
    }
    if (d.kind === "marquee") {
      $("#bb-overlay").innerHTML = "";
      const x0 = Math.min(d.sx, w.x), y0 = Math.min(d.sy, w.y), x1 = Math.max(d.sx, w.x), y1 = Math.max(d.sy, w.y);
      const inside = (n) => n.x >= x0 && n.x + n.w <= x1 && n.y >= y0 && n.y + n.h <= y1;        // fully enclosed blocks, as in Excalidraw
      if (!d.moved) { if (!d.shift) { sel = new Set(); selLink = null; render(); renderInspector(); } return; }
      sel = new Set([...d.base, ...marqueeIds(inside)]);
      selLink = null; render(); renderInspector(); return;
    }
    if (d.kind === "create") {
      $("#bb-overlay").innerHTML = "";
      const [dw, dh] = SIZES[d.type === "rect" ? "rect" : d.type];
      let x = Math.min(d.sx, w.x), y = Math.min(d.sy, w.y), ww = Math.abs(w.x - d.sx), hh = Math.abs(w.y - d.sy);
      if (!d.moved || ww < 12 || hh < 12) { x = d.sx - dw / 2; y = d.sy - dh / 2; ww = dw; hh = dh; }
      pushHistory();
      const n = { id: uid(), type: d.type, shape: d.type === "rect" ? nextShape : undefined, kind: d.type === "rect" && nextKind ? nextKind : undefined, x: snap(x), y: snap(y), w: snap(ww), h: snap(hh), label: d.type === "frame" ? "Frame" : d.type === "text" ? "Text" : "",
                  fill: d.type === "rect" || d.type === "frame" ? "#ffffff" : undefined, stroke: d.type === "rect" ? (nextKind ? kindColor(nextKind).stroke : "#1e1e1e") : d.type === "frame" ? "#868e96" : undefined };
      if (n.type === "custom") Object.assign(n, customDefaults());
      doc.nodes.push(n);
      sel = new Set([n.id]); selLink = null; tool = "select";
      changed();
      if (n.type !== "frame") editLabel(n.id);
    }
  });

  function createLink(from, to) {
    if (from === to || !nodeById(from) || !nodeById(to)) return;
    if (doc.links.some((l) => l.from === from && l.to === to)) { render(); return; }
    pushHistory();
    const l = newLink(from, to);
    doc.links.push(l);
    selLink = l.id; sel = new Set();
    changed();
  }

  svg.addEventListener("dblclick", (ev) => {
    if (RO) return;
    const under = document.elementFromPoint(ev.clientX, ev.clientY) || ev.target;
    const nodeEl = under.closest && under.closest("[data-id]"), linkEl = under.closest && under.closest("[data-link]");
    const viaEl = under.closest && under.closest("[data-vlink]");
    if (viaEl && viaEl.dataset.via !== undefined) {
      const l = doc.links.find((x) => x.id === viaEl.dataset.vlink);
      if (l && l.via && l.via.length) { pushHistory(); l.via.splice(parseInt(viaEl.dataset.via, 10), 1); if (!l.via.length) delete l.via; changed(); }
      return;
    }
    if (nodeEl && under.closest(".bb-cicon")) openIconPicker(nodeEl.dataset.id);
    else if (nodeEl) editLabel(nodeEl.dataset.id, under.closest(".bb-ct i") ? "sub" : "label");   // the line that is double-clicked is the one that is edited
    else if (linkEl) editLinkLabel(linkEl.dataset.link);
    else if (under.closest && under.closest("[data-bg]")) fit();
  });
  svg.addEventListener("contextmenu", (ev) => ev.preventDefault());

  svg.addEventListener("wheel", (ev) => {
    if (RO && !(ev.ctrlKey || ev.metaKey)) return;                                   // inside a document the wheel scrolls the page; Ctrl/⌘ + wheel zooms
    ev.preventDefault();
    const r = svg.getBoundingClientRect(), v = doc.view;
    if (ev.ctrlKey || ev.metaKey) {
      const f = Math.exp(-clamp(ev.deltaY, -40, 40) * 0.01), nk = clamp(v.k * f, 0.1, 3), cx = ev.clientX - r.left, cy = ev.clientY - r.top;
      v.x = cx - (cx - v.x) * (nk / v.k); v.y = cy - (cy - v.y) * (nk / v.k); v.k = nk;
    } else { v.x -= ev.deltaX; v.y -= ev.deltaY; }
    render(); clearTimeout(autoTimer); autoTimer = setTimeout(autosaveNow, 400);
  }, { passive: false });

  // palette: click and drag and drop
  $("#bb-list").addEventListener("click", (ev) => {
    if (ev.target.closest("[data-toggle-used]")) { usedOpen = !usedOpen; renderPalette(); return; }
    const t = ev.target.closest("[data-toggle]");
    if (t) { const k = t.dataset.toggle; openKinds.has(k) ? openKinds.delete(k) : openKinds.add(k); renderPalette(); return; }
    const l = ev.target.closest("[data-locate]");
    if (l) { locate(l.dataset.locate); return; }
    const b = ev.target.closest("[data-key]"); if (b) addFromPalette(b.dataset.key);
  });
  $("#bb-palette").addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-pal]");
    if (!b) return;
    const a = b.dataset.pal;
    if (a === "clear") { $("#bb-q").value = ""; $("#bb-q").focus(); }
    else if (a === "free") onlyFree = !onlyFree;
    else if (a === "expand") DATA.kinds.forEach((k) => openKinds.add(k));
    else if (a === "collapse") openKinds.clear();
    renderPalette();
  });
  $("#bb-q").addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" && firstResult) { addFromPalette(firstResult.kind + ":" + firstResult.name); ev.preventDefault(); }
    else if (ev.key === "ArrowDown") { const f = $("#bb-list .bb-item, #bb-list .bb-gh"); if (f) { f.focus(); ev.preventDefault(); } }
    else if (ev.key === "Escape" && ev.target.value) { ev.target.value = ""; renderPalette(); ev.stopPropagation(); }
  });
  $("#bb-list").addEventListener("keydown", (ev) => {
    if (ev.key !== "ArrowDown" && ev.key !== "ArrowUp") return;
    const els = $$("#bb-list .bb-item, #bb-list .bb-gh"), k = els.indexOf(document.activeElement);
    if (k < 0) return;
    ev.preventDefault();
    const next = els[k + (ev.key === "ArrowDown" ? 1 : -1)];
    if (next) next.focus(); else if (ev.key === "ArrowUp") $("#bb-q").focus();
  });
  const BLANK = new Image(); BLANK.src = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7";
  let dragKey = null, ghostPos = "";
  function showGhost(ev) {
    const u = UNITS.get(dragKey);
    if (!u && dragKey !== CUSTOM_KEY) return;
    const p = toWorld(ev), [w, h] = SIZES.unit, x = snap(p.x - w / 2), y = snap(p.y - h / 2), sig = x + "," + y;
    if (sig === ghostPos) return;                                       // only when it moves to another grid cell
    ghostPos = sig;
    const g = u ? { id: "ghost", type: "unit", kind: u.kind, unit: u.name, x, y, w, h, label: "", details: false } : { id: "ghost", type: "custom", x, y, w, h, ...customDefaults() };
    $("#bb-overlay").innerHTML = `<g class="bb-ghost" pointer-events="none">${nodeSvg(g)}<rect class="bb-ghost-box" x="${x - 4}" y="${y - 4}" width="${w + 8}" height="${h + 8}" rx="13"/></g>`;
  }
  function hideGhost() { ghostPos = ""; const o = $("#bb-overlay"); if (o) o.innerHTML = ""; }
  $("#bb-list").addEventListener("dragstart", (ev) => {
    const b = ev.target.closest("[data-key]");
    if (!b) return;
    dragKey = b.dataset.key;
    ev.dataTransfer.setData("text/plain", dragKey); ev.dataTransfer.effectAllowed = "copy";
    if (ev.dataTransfer.setDragImage) ev.dataTransfer.setDragImage(BLANK, 0, 0);       // no copy of the list row under the cursor: the block itself is previewed on the grid
    b.classList.add("bb-dragging");
  });
  $("#bb-list").addEventListener("dragend", () => { dragKey = null; hideGhost(); $$(".bb-dragging").forEach((e) => e.classList.remove("bb-dragging")); });
  stage.addEventListener("dragover", (ev) => {
    ev.preventDefault(); ev.dataTransfer.dropEffect = "copy";
    if (dragKey && !ev.target.closest(".bb-float")) showGhost(ev); else hideGhost();
  });
  stage.addEventListener("dragleave", (ev) => { if (!stage.contains(ev.relatedTarget)) hideGhost(); });
  stage.addEventListener("drop", (ev) => {
    ev.preventDefault(); hideGhost();
    if (RO) return;
    const files = [...(ev.dataTransfer.files || [])].filter((f) => f.type.startsWith("image/"));
    if (files.length) { const p = toWorld(ev); files.forEach((f, q) => addImageFile(f, { x: p.x + q * 30, y: p.y + q * 30 })); return; }
    const key = ev.dataTransfer.getData("text/plain") || dragKey;
    dragKey = null;
    if (key === CUSTOM_KEY) { const w = toWorld(ev), n = addCustom(w.x - SIZES.custom[0] / 2, w.y - SIZES.custom[1] / 2); sel = new Set([n.id]); selLink = null; changed(); editLabel(n.id); return; }
    if (!UNITS.has(key)) return;
    const w = toWorld(ev), n = addUnit(key, w.x - SIZES.unit[0] / 2, w.y - SIZES.unit[1] / 2);
    if (n) { sel = new Set([n.id]); selLink = null; changed(); }
  });
  $("#bb-q").addEventListener("input", renderPalette);

  // ---------------------------------------------------------------- inline label editing
  let editor = null;
  function openEditor(x, y, w, h, value, onCommit, multiline = true) {
    closeEditor();
    const r = svg.getBoundingClientRect(), v = doc.view, ta = document.createElement("textarea");
    ta.className = "bb-editor";
    ta.value = value;
    Object.assign(ta.style, { left: `${r.left - stage.getBoundingClientRect().left + x * v.k + v.x}px`, top: `${r.top - stage.getBoundingClientRect().top + y * v.k + v.y}px`, width: `${Math.max(90, w * v.k)}px`, height: `${Math.max(32, h * v.k)}px` });
    stage.appendChild(ta);
    ta.focus(); ta.select();
    const commit = () => { if (!editor) return; const val = ta.value; editor = null; ta.remove(); onCommit(val); };
    ta.addEventListener("blur", commit);
    ta.addEventListener("keydown", (e) => {
      if (e.key === "Escape") { editor = null; ta.remove(); svg.focus(); }
      else if (e.key === "Enter" && (!multiline || !e.shiftKey)) { e.preventDefault(); commit(); svg.focus(); }
      e.stopPropagation();
    });
    editor = ta;
  }
  function closeEditor() { if (editor) { const ta = editor; editor = null; ta.remove(); if (editingId) { editingId = null; render(); } } }
  // The block is edited in place with the same rendering as on the canvas (colours, font, alignment, logo, kind caption): a copy of the
  // block, scaled like the canvas, whose text is the editable part.
  function editLabel(id, field = "label") {                                          // field: "sub" edits the subtitle of a custom block
    const n = nodeById(id);
    if (!n || n.type === "image") return;
    closeEditor(); closeIconPicker();
    const key = n.type === "custom" && field === "sub" ? "sub" : "label";
    const v = doc.view, sr = stage.getBoundingClientRect(), r = svg.getBoundingClientRect(), al = alignOf(n), u = unitOf(n);
    let fill = "transparent", stroke = "transparent", html, initial, x = n.x, y = n.y, w = n.w, h = n.h, radius = 10, style = "";
    if (n.type === "unit") {
      stroke = kindColor(n.kind).stroke; fill = n.fill || "#ffffff"; initial = n.label || (u ? u.title : "");
      const logo = u && u.logo ? `<img class="bb-logo" src="${esc(u.logo)}" alt="" draggable="false">` : "";
      const desc = n.details && u && u.description ? `<div class="bb-desc">${esc(u.description)}</div>` : "";
      html = `<div class="bb-card">${logo}<div class="bb-ct"><b class="bb-edit-me"></b><i style="color:${stroke}">${esc(n.kind)}</i></div></div>${desc}${fieldsHtml(u, n)}`;
    } else if (n.type === "custom") {
      fill = n.fill || "#ffffff"; stroke = n.stroke || "#1e1e1e"; initial = n[key] || "";
      html = customHtml(n, stroke, key);
    } else if (n.type === "rect") {
      fill = n.fill || "#ffffff"; stroke = n.stroke || "#1e1e1e"; initial = n.label || "";
      html = n.kind ? `<div class="bb-card"><div class="bb-ct"><b class="bb-edit-me"${n.size ? ` style="font-size:${n.size}px"` : ""}></b><i style="color:${stroke}">${esc(n.kind)}</i></div></div>` : `<div class="bb-raw bb-edit-me" style="font-size:${n.size || 15}px"></div>`;
      if (n.shape && n.shape !== "rect") {                                          // a free shape: the editor sits on its text area
        const q = shapeInner(n); x = q.x; y = q.y; w = q.w; h = q.h; radius = 4;
      }
    } else if (n.type === "text") {
      initial = n.label || ""; stroke = "transparent"; style = "border:0;padding:0;overflow:visible;box-shadow:none;align-items:stretch;outline:2px dashed #1971c2;outline-offset:3px;border-radius:2px;";
      html = `<div class="bb-edit-me bb-fo-text" style="font-size:${n.size || 16}px;white-space:pre-wrap"></div>`;
    } else {                                                           // frame: only its label is edited, on the strip where the label is drawn
      initial = n.label || ""; fill = "#fbfbfd"; radius = 8; h = 32; x = n.x + 6; w = Math.max(120, n.w - 12);
      y = al.v === "top" ? n.y + 4 : al.v === "bottom" ? n.y + n.h - 36 : n.y + n.h / 2 - 16;
      html = `<div class="bb-edit-me" style="font-size:16px;font-weight:650;color:#495057"></div>`;
    }
    if (n.type === "unit" || n.type === "custom" || n.type === "rect" || n.type === "text") { editingId = n.id; render(); fill = "transparent"; stroke = "transparent"; }   // the block keeps its background rendering; only its own text is hidden while the editor shows it
    const box = document.createElement("div");
    box.className = darkBlock(n) ? "bb-edit bb-dark" : "bb-edit";
    box.style.cssText = `left:${r.left - sr.left + x * v.k + v.x}px;top:${r.top - sr.top + y * v.k + v.y}px;width:${w}px;height:${h}px;transform:scale(${v.k});background:${fill};border:2px solid ${stroke};border-radius:${radius}px;` +
      `justify-content:${n.type === "frame" ? "center" : JUSTIFY[al.v]};align-items:${ITEMS[al.h]};text-align:${al.h};${style}`;
    box.innerHTML = html;
    stage.appendChild(box);
    const me = box.querySelector(".bb-edit-me");
    me.contentEditable = "true"; me.spellcheck = false; me.textContent = initial;
    me.focus();
    const range = document.createRange(); range.selectNodeContents(me); const sl = getSelection(); sl.removeAllRanges(); sl.addRange(range);
    const read = () => (n.type === "custom" ? me.textContent : me.innerText).replace(/\n+$/, "");   // innerText would return the subtitle in capitals, as drawn
    const endEdit = () => { if (editingId) { editingId = null; render(); } };
    const commit = () => {
      if (editor !== box) return;
      editor = null; const val = read(); box.remove(); endEdit();
      if (n.type === "unit") { const t = val.trim(), next = t === (u ? u.title : "") ? "" : t; if (next === (n.label || "")) return; pushHistory(); n.label = next; changed(); return; }
      if (n.type === "custom") { const t = val.trim(); if (t === (n[key] || "")) return; pushHistory(); n[key] = t; changed(); return; }
      if (val === (n.label || "")) return;
      pushHistory(); n.label = val;
      if (n.type === "text") { const fs = n.size || 16, need = Math.ceil(textSize(wrap(val || "Text", fs, n.w), fs).height) + 4; if (need > n.h) n.h = need; }   // the block grows with its text
      changed();
    };
    me.addEventListener("blur", commit);
    me.addEventListener("keydown", (e) => {
      if (e.key === "Escape") { editor = null; box.remove(); endEdit(); svg.focus(); }
      else if (e.key === "Enter" && (n.type === "unit" || n.type === "custom" || !e.shiftKey)) { e.preventDefault(); commit(); svg.focus(); }
      else if (e.key === "Enter") { e.preventDefault(); document.execCommand("insertLineBreak"); }
      e.stopPropagation();
    });
    me.addEventListener("paste", (e) => { e.preventDefault(); document.execCommand("insertText", false, e.clipboardData.getData("text/plain")); });
    editor = box;
  }
  function editLinkLabel(id) {
    const l = doc.links.find((x) => x.id === id), g = l && linkGeom(l);
    if (!g) return;
    const w = Math.max(140, (l.label || "").length * 8 + 40);
    openEditor(g.mid.x - w / 2, g.mid.y - 16, w, 32, l.label || "", (val) => { if (val.trim() === (l.label || "")) return; pushHistory(); l.label = val.trim(); changed(); }, false);
  }

  // ---------------------------------------------------------------- inspector
  function field(label, html) { return `<label class="bb-f"><span>${label}</span>${html}</label>`; }
  function swatches(colors, current, attr) {
    const checker = "repeating-conic-gradient(#ccc 0 25%, #fff 0 50%) 50%/10px 10px";
    return `<div class="bb-swatches">${colors.map((c) => `<button type="button" class="bb-sw" ${attr}="${c}" aria-pressed="${c === current}" title="${c}" aria-label="${c}" style="background:${c === "transparent" ? checker : c}"></button>`).join("")}</div>`;
  }
  // background of the selected blocks, and their border (a work unit's border is the colour of its kind)
  function colorHtml(nodes) {
    const ns = nodes.filter((n) => n.type !== "text" && n.type !== "image"); if (!ns.length) return "";
    const common = (get) => (ns.every((n) => get(n) === get(ns[0])) ? get(ns[0]) : "");
    const row = (label, what, colors, current) => {
      const hex = /^#[0-9a-f]{6}$/i.test(current) ? current : "#ffffff";
      return `<div class="bb-f"><span>${label}</span>${swatches(colors, current, `data-${what}`)}` +
        `<div class="bb-custom"><label title="Any colour"><input type="color" data-color="${what}" value="${hex}"> Custom</label><button type="button" data-creset="${what}">Default</button></div></div>`;
    };
    return row("Background", "bg", BACKGROUNDS, common((n) => n.fill || "#ffffff")) +
      (ns.every((n) => n.type !== "unit") ? row("Border", "border", BORDERS, common((n) => n.stroke || (n.type === "frame" ? "#868e96" : "#1e1e1e"))) : "");
  }
  function setColor(what, value) {                                                  // value "" puts the default back
    const ns = [...sel].map(nodeById).filter((n) => n && n.type !== "text" && n.type !== "image" && !(what === "border" && n.type === "unit"));
    if (!ns.length) return;
    pushHistory();
    ns.forEach((n) => {
      if (what === "bg") { if (value) n.fill = value; else if (n.type === "unit") delete n.fill; else n.fill = "#ffffff"; }
      else n.stroke = value || (n.kind ? kindColor(n.kind).stroke : n.type === "frame" ? "#868e96" : "#1e1e1e");
    });
    changed(); renderInspector();
  }
  // References and Used by of a unit block, filterable (title, kind and name of the link)
  let relQuery = "", relFor = "";
  function relData(n) {
    const key = n.kind + ":" + n.unit, u = UNITS.get(key);
    if (!u) return null;
    const q = relQuery.trim().toLowerCase();
    const ok = (x) => { const t = UNITS.get(x.k); return !q || (t.title + " " + t.kind + " " + human(x.f)).toLowerCase().includes(q); };
    const out = u.refs.map((r) => ({ k: r.kind + ":" + r.name, f: r.field })).filter((x) => UNITS.has(x.k));
    const inc = (BACK.get(key) || []).map((b) => ({ k: b.key, f: b.field })).filter((x) => UNITS.has(x.k));
    return { out, inc, outF: out.filter(ok), incF: inc.filter(ok), q };
  }
  function relBodyHtml(n) {
    const D = relData(n);
    if (!D) return "";
    const LIMIT = D.q ? 100 : 40;
    const line = (x, dir) => {
      const t = UNITS.get(x.k), present = doc.nodes.some((o) => o.type === "unit" && o.kind + ":" + o.unit === x.k);
      return `<button type="button" class="bb-rel" data-rel="${esc(x.k)}" data-dir="${dir}" data-field="${esc(x.f)}" title="${esc(t.title)} · ${esc(human(x.f))}: ${present ? "already on the canvas, add the link" : "add it to the canvas with a link"}">` +
        `<span class="bb-plus">${present ? "↔" : "+"}</span><span class="bb-rel-t"><b>${markIn(t.title, D.q)}</b></span><i>${esc(human(x.f))}</i></button>`;
    };
    const PER = D.q ? 100 : 25;
    const section = (title, all, list, dir) => {
      if (!all.length) return "";
      const head = `<h4>${title} <span class="bb-n">${D.q ? list.length + " of " : ""}${all.length}</span>${list.length ? `<button type="button" class="bb-link-btn" data-relall="${dir}">add ${D.q ? "these" : "all"}</button>` : ""}</h4>`;
      if (!list.length) return head + '<p class="bb-more">Nothing matches.</p>';
      const byKind = new Map();
      list.forEach((x) => { const k = UNITS.get(x.k).kind; if (!byKind.has(k)) byKind.set(k, []); byKind.get(k).push(x); });
      const kinds = [...byKind.keys()].sort((a, b) => DATA.kinds.indexOf(a) - DATA.kinds.indexOf(b));
      return head + kinds.map((k) => {
        const items = byKind.get(k), c = kindColor(k);
        return `<div class="bb-rel-kind" style="--ks:${c.stroke};--kf:${c.fill}"><i class="bb-gdot"></i><span>${esc(k)}</span><em>${items.length}</em><button type="button" class="bb-link-btn" data-relkind="${esc(k)}" data-dir="${dir}" title="Add the ${items.length} ${esc(k)} to the canvas with their links">add all</button></div>` +
          `<div class="bb-rels">${items.slice(0, PER).map((x) => line(x, dir)).join("")}${items.length > PER ? `<p class="bb-more">${items.length - PER} more: refine the filter</p>` : ""}</div>`;
      }).join("");
    };
    return section("References", D.out, D.outF, "out") + section("Used by", D.inc, D.incF, "in");
  }
  const markIn = (text, q) => { const t = String(text ?? ""), i = q ? t.toLowerCase().indexOf(q.trim().toLowerCase()) : -1, L = q.trim().length; return i < 0 || !L ? esc(t) : esc(t.slice(0, i)) + "<mark>" + esc(t.slice(i, i + L)) + "</mark>" + esc(t.slice(i + L)); };
  function addRelatedHtml(n) {
    if (relFor !== n.id) { relFor = n.id; relQuery = ""; }
    const D = relData(n);
    if (!D || (!D.out.length && !D.inc.length)) return "";
    const filter = D.out.length + D.inc.length > 6
      ? `<div class="bb-relsearch">${svgIcon("search")}<input type="search" data-relq placeholder="Filter references and users…" value="${esc(relQuery)}" autocomplete="off" aria-label="Filter references and users"></div>` : "";
    return `${filter}<div id="bb-rel-body">${relBodyHtml(n)}</div>`;
  }

  // labelled option buttons (an icon and its name), so every choice reads without hovering
  const styleOpts = (attr, cur, list) => `<div class="bb-opts" role="group">${list.map(([v, lab, key, flip]) => `<button type="button" class="bb-opt" data-lstyle="${attr}" data-v="${v}" aria-pressed="${String(cur) === String(v)}" title="${lab}">${svgIcon(key, "bb-i", flip)}<span>${lab}</span></button>`).join("")}</div>`;
  // a start head points back along the line, so its drawing is mirrored
  const headOpts = (start) => [["none", "None", "sample-head-none"], ["triangle", "Triangle", "sample-head-triangle"], ["arrow", "Arrow", "sample-head-arrow"], ["dot", "Dot", "sample-head-dot"]]
    .map(([v, lab, key]) => [v, lab, key, start]);
  function renderInspector(skipIfFocused = false) {
    renderLayers();
    if (skipIfFocused && inspector.contains(document.activeElement)) return;
    if (selLink) {
      const l = doc.links.find((x) => x.id === selLink);
      if (!l) { selLink = null; return renderInspector(); }
      const a = nodeById(l.from), b = nodeById(l.to);
      const opts = (cur, list) => list.map(([v, lab]) => `<option value="${v}"${String(cur) === String(v) ? " selected" : ""}>${lab}</option>`).join("");
      const HEADS = [["none", "none"], ["triangle", "filled triangle"], ["arrow", "open arrow"], ["dot", "dot"]];
      inspector.innerHTML = `<h3>Link</h3><p class="bb-sub">${esc(titleOf(a))} → ${esc(titleOf(b))}</p>` +
        field("Label", `<input data-lf="label" value="${esc(l.label)}" placeholder="e.g. runs on">`) +
        `<h4>Style</h4>` +
        `<div class="bb-f"><span>Path</span>${styleOpts("path", l.path, [["straight", "Straight", "sample-path-straight"], ["elbow", "Elbow", "sample-path-elbow"], ["curve", "Curved", "sample-path-curve"]])}</div>` +
        `<div class="bb-f"><span>Line</span>${styleOpts("line", l.line, [["solid", "Solid", "sample-line-solid"], ["dashed", "Dashed", "sample-line-dashed"], ["dotted", "Dotted", "sample-line-dotted"]])}</div>` +
        `<div class="bb-f"><span>Thickness</span>${styleOpts("width", Number(l.width) || 2, [[1.5, "Thin", "sample-width-thin"], [2, "Normal", "sample-width-normal"], [3.5, "Bold", "sample-width-bold"]])}</div>` +
        `<div class="bb-f"><span>Start of the arrow</span>${styleOpts("startHead", l.startHead || "none", headOpts(true))}</div>` +
        `<div class="bb-f"><span>End of the arrow</span>${styleOpts("endHead", l.endHead || "none", headOpts(false))}</div>` +
        `<div class="bb-f"><span>Colour</span><div class="bb-swatches">${LINK_COLORS.map((c) => `<button type="button" class="bb-sw" data-lcolor="${c}" aria-pressed="${(l.color || "#495057") === c}" style="background:${c}"></button>`).join("")}</div></div>` +
        `<div class="bb-f"><span>Drawn</span><div class="bb-seg"><button type="button" data-ia="link-front" aria-pressed="${l.z !== "back"}" title="Over the blocks it crosses">In front</button><button type="button" data-ia="link-back" aria-pressed="${l.z === "back"}" title="Behind the blocks it crosses">Behind</button></div></div>` +
        stepSectionHtml(l) +
        `<p class="bb-sub">Drag the dots on the link to bend it${l.via && l.via.length ? "" : " (the pale dot adds a waypoint)"}. Drag an end along a block, or onto another one, to choose where it attaches.</p>` +
        `<div class="bb-row"><button type="button" data-ia="reverse">Reverse</button>${(l.via && l.via.length) || l.route ? '<button type="button" data-ia="straighten" title="Remove the waypoints and the shaped route">Reset route</button>' : ""}${l.fromAnchor || l.toAnchor ? '<button type="button" data-ia="autoattach" title="Let the link choose where it meets the blocks">Auto attach</button>' : ""}<button type="button" data-ia="del-link" class="bb-danger">Delete</button></div>`;
      return;
    }
    const nodes = [...sel].map(nodeById).filter(Boolean);
    if (!nodes.length) {
      const nu = doc.nodes.filter((n) => n.type === "unit").length;
      inspector.innerHTML = `<h3>Diagram</h3><p class="bb-sub">${nu} work unit${nu === 1 ? "" : "s"}, ${doc.nodes.length - nu} other block${doc.nodes.length - nu === 1 ? "" : "s"}, ${doc.links.length} link${doc.links.length === 1 ? "" : "s"}.</p>` +
        `<ul class="bb-tips"><li><b>Add</b> a work unit: click it in the list, or drag it onto the canvas.</li><li><b>Link</b> two blocks: drag one of the dots around a selected block onto another block, or use the Link tool.</li>` +
        `<li><b>Raw blocks</b>, <b>custom blocks</b> (your own icon, title and subtitle), frames and text: pick one in the toolbar, then click or drag on the canvas.</li><li><b>Edit</b> a label: double-click. <b>Delete</b>: Delete key. <b>Undo</b>: Ctrl/⌘ Z.</li>` +
        `${LAYERS ? "<li><b>Layers</b>: the Layers tab of the left panel lists everything, the front on top. Group with Ctrl/⌘ G, drag a row to reorder, the eye hides, the padlock locks.</li>" : ""}<li><b>Find anything</b>: Ctrl/⌘ K opens the command palette: a command, a block of the canvas or a work unit to add.</li><li><b>Copy, cut, paste</b>: Ctrl/⌘ C, X, V (also between tabs and browser windows). <b>Save</b> keeps the diagram in this browser; <b>Export</b> gives Excalidraw, SVG, PNG, JPEG or a builder file.</li></ul><div class="bb-row"><button type="button" data-clip="paste" title="Paste (Ctrl/⌘ V)">Paste</button></div>`;
      return;
    }
    if (nodes.length > 1) {
      inspector.innerHTML = `<h3>${nodes.length} blocks</h3>${colorHtml(nodes)}${opacityHtml(nodes)}${bgStyleHtml(nodes)}${alignHtml(nodes)}${orderHtml()}${groupHtml()}${clipRow()}<div class="bb-row"><button type="button" data-ia="dup">Duplicate</button><button type="button" data-ia="del" class="bb-danger">Delete</button></div>` +
        `<div class="bb-row"><button type="button" data-ia="align-left">Align left</button><button type="button" data-ia="align-top">Align top</button></div>` +
        `<div class="bb-row"><button type="button" data-ia="spread-h">Spread ↔</button><button type="button" data-ia="spread-v">Spread ↕</button></div>`;
      return;
    }
    const n = nodes[0], u = unitOf(n);
    let html = "";
    if (n.type === "unit") {
      html += `<h3>${esc(u ? u.title : n.unit)}</h3><p class="bb-sub"><span class="bb-kind" style="background:${kindColor(n.kind).fill};border-color:${kindColor(n.kind).stroke}">${esc(n.kind)}</span>` +
              (u ? ` <a href="${esc(u.href)}" target="_blank" rel="noopener">Open the page ↗</a>` : "") + "</p>" +
              (u && u.description ? `<p class="bb-desc-ins">${esc(u.description)}</p>` : "") +
              field("Caption (replaces the title)", `<input data-nf="label" value="${esc(n.label || "")}" placeholder="${esc(u ? u.title : "")}">`) +
              `<label class="bb-check"><input type="checkbox" data-nf="details"${n.details ? " checked" : ""}> Show the description in the block</label>` +
              (expandable(u) ? `<label class="bb-check"><input type="checkbox" data-nf="compact"${n.compact ? " checked" : ""}> Compact the block: title only</label>` : "") +
              (u && u.fields && u.fields.some((x) => x.kids) ? `<div class="bb-f"><span>Schema</span><span class="bb-fc"><button type="button" data-fc="collapse">Collapse all</button> <button type="button" data-fc="expand">Expand all</button></span></div>` : "");
    } else if (n.type === "custom") {
      html += `<h3>Custom block</h3><p class="bb-sub">Double-click the title or the subtitle to edit it in place. Click the icon of the selected block to change it.</p>` +
              field("Title", `<input data-nf="label" value="${esc(n.label || "")}">`) +
              field("Subtitle", `<input data-nf="sub" value="${esc(n.sub || "")}">`) +
              `<div class="bb-f"><span>Icon</span><button type="button" class="bb-iconbtn" data-pickicon aria-haspopup="dialog"><span class="bb-iconprev">${customIcon(n, "bb-i")}</span>${n.icon ? "Change icon…" : "Choose an icon…"}</button></div>` +
              "";
    } else if (n.type === "image") {
      html += `<h3>Image</h3><p class="bb-sub">Paste, drop or pick another image to add more. Hold Shift while resizing to stretch it.</p>` +
              `<label class="bb-check"><input type="checkbox" data-nf="lock"${n.lock !== false ? " checked" : ""}> Keep the proportions</label>`;
    } else {
      html += `<h3>${n.type === "rect" ? "Raw block" : n.type === "frame" ? "Frame" : "Text"}</h3>` +
              field(n.type === "text" ? "Text" : "Label", `<textarea data-nf="label" rows="3">${esc(n.label || "")}</textarea>`) +
              (n.type === "rect" ? `<div class="bb-f"><span>Kind</span>${kindSelect(n.kind || "", "data-rawkind")}</div>` : "") +
              (n.type === "rect" ? `<div class="bb-f"><span>Shape</span><div class="bb-shapegrid">${shapeButtons(n.shape || "rect", "data-shape")}</div></div>` : "") +
              field("Font size", `<input type="number" data-nf="size" min="8" max="64" value="${n.size || (n.type === "text" ? 16 : 15)}">`);
    }
    html += embedHtml(n) + colorHtml([n]) + opacityHtml([n]) + bgStyleHtml([n]);
    if (n.type !== "image") html += alignHtml([n]);
    html += `<div class="bb-dims">${["x", "y", "w", "h"].map((k) => field(k === "w" ? "Width" : k === "h" ? "Height" : k.toUpperCase(), `<input type="number" data-nf="${k}" value="${Math.round(n[k])}" step="10">`)).join("")}</div>` +
            orderHtml() + groupHtml() +
            clipRow() + `<div class="bb-row"><button type="button" data-ia="dup">Duplicate</button><button type="button" data-ia="del" class="bb-danger">Delete</button></div>`;
    if (n.type === "unit") html += addRelatedHtml(n);
    inspector.innerHTML = html;
  }

  function stepSectionHtml(l) {
    const gs = doc.groups || [], mine = steps.get(l.id) || [], free = gs.filter((g) => !wfOf(l, g.id));
    const rows = mine.map((e) => `<div class="bb-f bb-wfrow"><span>${esc(e.group.name)}: step (${orderedSteps(e.group.id).length} in all)</span><div class="bb-row"><button type="button" data-lmove="-1" data-gid="${e.group.id}" title="Earlier">←</button><input type="number" min="1" data-lstepn data-gid="${e.group.id}" value="${e.rank}" aria-label="Step number in ${esc(e.group.name)}"><b class="bb-stp-badge" style="background:${e.color}">${esc(e.label)}</b><button type="button" data-lmove="1" data-gid="${e.group.id}" title="Later">→</button><button type="button" class="bb-danger" data-lrm data-gid="${e.group.id}" title="Remove from this workflow">✕</button></div></div>`).join("");
    return `<h4>Workflows</h4>${rows}<div class="bb-f"><span>${mine.length ? "Also in" : "Add to"}</span><select data-ladd><option value="">choose a workflow…</option>${free.map((g) => `<option value="${g.id}">${esc(g.name)} (${STEP_STYLES.find((q) => q[0] === g.style)[1]})</option>`).join("")}<option value="__new">+ new workflow…</option></select></div>` +
      (mine.length ? '<small class="bb-sub">A relation can be in several workflows, with its own step in each. The same number as another relation puts them in the same step.</small>' : "");
  }
  const clipRow = () => `<div class="bb-row"><button type="button" data-clip="copy" title="Copy (Ctrl/⌘ C)">Copy</button><button type="button" data-clip="cut" title="Cut (Ctrl/⌘ X)">Cut</button><button type="button" data-clip="paste" title="Paste (Ctrl/⌘ V)">Paste</button></div>`;
  // what a block can refer to: the other diagrams of this browser (open or saved) and those of the repositories
  function embedSources() {
    const local = [...new Set([...tabs.filter((x) => x.id !== activeTab).map((x) => x.doc.name), ...Object.keys(library())])].filter((name) => name && name !== doc.name);
    const repo = window.bbRepoDiagrams ? window.bbRepoDiagrams.list() : [];
    return [["In this browser", local.map((name) => [{ from: "local", name }, name])],
            ["Repositories", repo.map((d) => [{ from: "repo", repo: d.repo, path: d.path, name: d.name }, `${d.name} (${d.repo})`])]].filter(([, list]) => list.length);
  }
  let embedChoices = [];
  function embedHtml(n) {
    if (!EMBED_KINDS.has(n.type)) return "";
    embedChoices = [];
    const groups = embedSources().map(([label, list]) => `<optgroup label="${label}">${list.map(([ref, name]) => `<option value="${embedChoices.push(ref) - 1}">${esc(name)}</option>`).join("")}</optgroup>`).join("");
    const pick = `<select data-embed aria-label="Diagram to show in the block"${groups ? "" : " disabled"}><option value="">${n.embed ? "Refer to another…" : groups ? "Choose a diagram…" : "No other diagram yet"}</option>${groups}</select>`;
    return `<div class="bb-f"><span>Diagram inside the block</span>` + (n.embed
      ? `<b>${esc(n.embed.name || "Untitled")}</b><p class="bb-sub">${n.embed.from === "repo" ? esc(`${n.embed.repo} · ${n.embed.path}`) : "A diagram of this browser"}</p>` +
        `<label class="bb-check"><input type="checkbox" data-embedopen${n.open ? " checked" : ""}> Show it (the eye on the block)</label>` +
        `<div class="bb-row"><button type="button" data-embedtab>Open in a tab</button><button type="button" data-embedrm>Remove</button></div>` : "") + pick + "</div>";
  }
  async function attachDiagram(n, ref) {
    if (ref.from === "repo") { embedRead.delete(embedKey(ref)); embedLoading.delete(embedKey(ref)); await loadEmbed(ref); }
    embedSeen = new Map();
    if (!target(ref)) { flash("That diagram has no block to show"); renderInspector(); return; }
    if (!nodeById(n.id)) return;                                                    // the block was removed while the file was read
    pushHistory(); setOpen(n, false); delete n.openW; delete n.openH; n.embed = { ...ref }; setOpen(n, true); changed(); renderInspector();
  }
  function openReferenced(e) {                                                      // the diagram itself, to edit it: its changes show in the blocks that refer to it
    const tab = tabs.find((x) => x.doc && x.doc.name === e.name);
    if (tab) { switchTab(tab.id); return; }
    const saved = e.from === "local" ? (library()[e.name] || {}).doc : target(e);
    if (!saved) { flash("That diagram cannot be found"); return; }
    addTab({ ...blank(e.name), ...JSON.parse(JSON.stringify(saved)), name: e.name, view: undefined }); autosaveNow();
  }
  inspector.addEventListener("change", (ev) => {
    const t = ev.target, n = sel.size === 1 ? nodeById([...sel][0]) : null;
    if (!n || !t.dataset) return;
    if (t.dataset.embed !== undefined && t.value !== "") attachDiagram(n, embedChoices[Number(t.value)]);
    else if (t.dataset.embedopen !== undefined) { pushHistory(); setOpen(n, t.checked); changed(); renderInspector(); }
  });

  function orderHtml() {
    const B = [["front", "Bring to front (Ctrl/⌘ Shift ])", "bring-to-front"], ["forward", "Bring forward (Ctrl/⌘ ])", "arrow-up"],
               ["backward", "Send backward (Ctrl/⌘ [)", "arrow-down"], ["back", "Send to back (Ctrl/⌘ Shift [)", "send-to-back"]];
    return `<div class="bb-f"><span>Layer</span><div class="bb-seg">${B.map(([a, lab, key]) => `<button type="button" data-ia="${a}" title="${lab}" aria-label="${lab}">${svgIcon(key)}</button>`).join("")}</div></div>`;
  }
  const groupHtml = () => !LAYERS ? "" : `<div class="bb-row"><button type="button" data-ia="group" title="Group the selection (Ctrl/⌘ G)">Group</button>${canUngroup() ? `<button type="button" data-ia="ungroup" title="Take the blocks out of their group (Ctrl/⌘ Shift G)">Ungroup</button>` : ""}</div>`;
  let typing = false;
  inspector.addEventListener("input", (ev) => {
    const t = ev.target;
    if (t.dataset.relq !== undefined) {
      relQuery = t.value;
      const nn = sel.size === 1 ? nodeById([...sel][0]) : null, body = $("#bb-rel-body");
      if (nn && body) body.innerHTML = relBodyHtml(nn);
      return;
    }
    if (t.dataset.fop !== undefined) {
      const ns = [...sel].map(nodeById).filter(hasFill); if (!ns.length) return;
      if (!typing) { pushHistory(); typing = true; }
      const v = clamp(parseInt(t.value, 10) / 100, 0, 1);
      ns.forEach((q) => { q.fillOpacity = v; });
      const o = t.closest(".bb-opac") && t.closest(".bb-opac").querySelector("output"); if (o) o.textContent = Math.round(v * 100) + "%";
      render(); dirty = true; clearTimeout(autoTimer); autoTimer = setTimeout(autosaveNow, 400);
      return;
    }
    const n = sel.size === 1 ? nodeById([...sel][0]) : null;
    const l = selLink ? doc.links.find((x) => x.id === selLink) : null;
    if (!typing) { pushHistory(); typing = true; }
    if (t.dataset.nf && n) {
      const f = t.dataset.nf;
      if (f === "details") n.details = t.checked;
      else if (f === "compact") { setCompact(n, t.checked); typing = false; changed(); renderInspector(); return; }
      else if (f === "lock") n.lock = t.checked;
      else if (["x", "y", "w", "h", "size"].includes(f)) {
        const v = parseFloat(t.value);
        if (isFinite(v)) {
          n[f] = f === "w" || f === "h" ? Math.max(20, v) : v;
          if (n.type === "image" && n.lock !== false && (f === "w" || f === "h") && n.ratio) { if (f === "w") n.h = Math.round(n[f] / n.ratio); else n.w = Math.round(n[f] * n.ratio); }
        }
      }
      else n[f] = t.value;
      render(); renderPalette(); clearTimeout(autoTimer); autoTimer = setTimeout(autosaveNow, 400); dirty = true;
    } else if (t.dataset.lf && l) {
      const f = t.dataset.lf;
      l[f] = f === "width" ? parseFloat(t.value) : t.value;
      rememberLinkStyle(l);
      render(); clearTimeout(autoTimer); autoTimer = setTimeout(autosaveNow, 400); dirty = true;
    }
  });
  inspector.addEventListener("change", (ev) => {
    typing = false;
    const t = ev.target;
    if (t.dataset && t.dataset.rawkind !== undefined) {
      const ns = [...sel].map(nodeById).filter((q) => q && q.type === "rect"); if (!ns.length) return;
      pushHistory();
      ns.forEach((q) => { if (t.value) { q.kind = t.value; q.stroke = kindColor(t.value).stroke; } else { delete q.kind; q.fill = "#ffffff"; q.stroke = "#1e1e1e"; } });
      changed(); return;
    }
    if (t.dataset && t.dataset.lstepn !== undefined && selLink) { const l = doc.links.find((x) => x.id === selLink); if (l) setStepNumber(l, t.dataset.gid, parseInt(t.value, 10)); return; }
    if (t.dataset && t.dataset.ladd !== undefined && selLink) {
      const l = doc.links.find((x) => x.id === selLink); if (!l || !t.value) return;
      pushHistory();
      const gid = t.value === "__new" ? newGroup().id : t.value;
      addWf(l, gid, lastStep(gid, l) + 1); activeGroup = gid;
      changed();
    }
  });
  inspector.addEventListener("focusout", () => { typing = false; });
  inspector.addEventListener("change", (ev) => { if (ev.target.dataset && ev.target.dataset.color) setColor(ev.target.dataset.color, ev.target.value); });

  inspector.addEventListener("click", (ev) => {
    const b = ev.target.closest("button");
    if (!b) return;
    const n = sel.size === 1 ? nodeById([...sel][0]) : null;
    if (b.dataset.pickicon !== undefined && n) { toggleIconPicker(n.id, b); return; }
    if (b.dataset.fc && n) { pushHistory(); setAllFields(n, b.dataset.fc === "collapse"); changed(); renderInspector(); return; }
    if (b.dataset.bg) { setColor("bg", b.dataset.bg); return; }
    if (b.dataset.border) { setColor("border", b.dataset.border); return; }
    if (b.dataset.creset) { setColor(b.dataset.creset, ""); return; }
    if (b.dataset.embedrm !== undefined && n) { pushHistory(); setOpen(n, false); delete n.embed; delete n.openW; delete n.openH; delete n.closedW; delete n.closedH; changed(); renderInspector(); return; }
    if (b.dataset.embedtab !== undefined && n && n.embed) { openReferenced(n.embed); return; }
    if (b.dataset.lcolor && selLink) { pushHistory(); const l = doc.links.find((x) => x.id === selLink); l.color = b.dataset.lcolor; rememberLinkStyle(l); changed(); return; }
    if (b.dataset.lstyle && selLink) { pushHistory(); const l = doc.links.find((x) => x.id === selLink); l[b.dataset.lstyle] = b.dataset.lstyle === "width" ? parseFloat(b.dataset.v) : b.dataset.v; rememberLinkStyle(l); changed(); return; }
    if (b.dataset.clip) { clipButton(b.dataset.clip); return; }
    if (b.dataset.lmove && selLink) { const l = doc.links.find((x) => x.id === selLink); if (l && wfOf(l, b.dataset.gid)) moveStep(l, b.dataset.gid, parseInt(b.dataset.lmove, 10)); return; }
    if (b.dataset.lrm !== undefined && selLink) { const l = doc.links.find((x) => x.id === selLink); if (l) { pushHistory(); dropWf(l, b.dataset.gid); normSteps(b.dataset.gid); changed(); } return; }
    if (b.dataset.fs) {
      const ns = [...sel].map(nodeById).filter(hasFill); if (!ns.length) return;
      pushHistory(); ns.forEach((q) => { if (b.dataset.fs === "solid") delete q.fillStyle; else q.fillStyle = b.dataset.fs; }); changed(); return;
    }
    if (b.dataset.shape) { setShape(b.dataset.shape); return; }
    if (b.dataset.alignH || b.dataset.alignV) { setAlign(b.dataset.alignH ? "align" : "valign", b.dataset.alignH || b.dataset.alignV); return; }
    if (b.dataset.rel && n) { addRelated(n, [{ key: b.dataset.rel, dir: b.dataset.dir, field: b.dataset.field }]); return; }
    if (b.dataset.relkind && n) {
      const D = relData(n), dir = b.dataset.dir;
      if (!D) return;
      addRelated(n, (dir === "out" ? D.outF : D.incF).filter((x) => UNITS.get(x.k).kind === b.dataset.relkind).map((x) => ({ key: x.k, dir, field: x.f })));
      return;
    }
    if (b.dataset.relall && n) {
      const D = relData(n), dir = b.dataset.relall;
      if (!D) return;
      addRelated(n, (dir === "out" ? D.outF : D.incF.slice(0, 40)).map((x) => ({ key: x.k, dir, field: x.f })));
      return;
    }
    if (b.dataset.ia) action(b.dataset.ia);
  });

  function rememberLinkStyle(l) {                                                  // the next links are drawn with the style you chose last
    linkDefaults = { path: l.path, line: l.line, width: l.width, startHead: l.startHead, endHead: l.endHead, color: l.color };
    try { localStorage.setItem("bb.linkStyle", JSON.stringify(linkDefaults)); } catch { /* storage unavailable */ }
  }
  function setAlign(prop, val) {
    const nodes = [...sel].map(nodeById).filter(Boolean);
    if (!nodes.length) return;
    pushHistory();
    nodes.forEach((n) => { n[prop] = val; });
    changed();
  }
  function bgStyleHtml(nodes) {
    const ns = nodes.filter(hasFill); if (!ns.length) return "";
    const cur = ns.every((n) => (n.fillStyle || "solid") === (ns[0].fillStyle || "solid")) ? ns[0].fillStyle || "solid" : "";
    return `<div class="bb-f"><span>Background style</span><div class="bb-opts bb-opts5" role="group">${FILL_STYLES.map(([v, lab]) => `<button type="button" class="bb-opt" data-fs="${v}" aria-pressed="${cur === v}" title="${lab}">${svgIcon("sample-fill-" + v)}<span>${lab}</span></button>`).join("")}</div></div>`;
  }
  const hasFill = (n) => n && n.type !== "text" && n.type !== "image";
  function opacityHtml(nodes) {
    const ns = nodes.filter(hasFill); if (!ns.length) return "";
    const v = Math.round((ns.reduce((a, n) => a + fillOp(n), 0) / ns.length) * 100);
    return `<div class="bb-f bb-opac"><span>Background opacity <output>${v}%</output></span><input type="range" min="0" max="100" step="5" value="${v}" data-fop aria-label="Background opacity"><small class="bb-sub">The border and the text keep their full opacity.</small></div>`;
  }
  function alignHtml(nodes) {
    const cur = alignOf(nodes[0]), same = (k) => nodes.every((n) => alignOf(n)[k] === cur[k]);
    const H = [["left", "Align left", "sample-align-left"], ["center", "Align centre", "sample-align-center"], ["right", "Align right", "sample-align-right"]];
    const V = [["top", "Align top", "sample-align-top"], ["middle", "Align middle", "sample-align-middle"], ["bottom", "Align bottom", "sample-align-bottom"]];
    const seg = (list, attr, key) => `<div class="bb-seg">${list.map(([v, lab, p]) => `<button type="button" data-${attr}="${v}" aria-pressed="${same(key) && cur[key] === v}" title="${lab}">${svgIcon(p)}</button>`).join("")}</div>`;
    return `<div class="bb-f"><span>Text alignment</span><div class="bb-segs">${seg(H, "align-h", "h")}${seg(V, "align-v", "v")}</div></div>`;
  }
  function addRelated(src, items) {
    pushHistory();
    const [w, h] = SIZES.unit;
    let io = 0, ii = 0;
    items.forEach((it) => {
      let target = doc.nodes.find((x) => x.type === "unit" && x.kind + ":" + x.unit === it.key);
      if (!target) {
        const out = it.dir === "out", idx = out ? io++ : ii++;
        const x = snap(out ? src.x + src.w + 90 : src.x - w - 90);
        let y = snap(src.y + idx * (h + 24));
        const taken = (yy) => doc.nodes.some((o) => o.type !== "frame" && x < o.x + o.w + 12 && x + w + 12 > o.x && yy < o.y + o.h + 12 && yy + h + 12 > o.y);
        for (let guard = 0; taken(y) && guard < 60; guard++) y += h + 24;                  // never on top of an existing block
        target = { id: uid(), type: "unit", kind: it.key.split(":")[0], unit: it.key.split(":").slice(1).join(":"), x, y: snap(y), w, h, label: "", details: false };
        doc.nodes.push(target);
      }
      const from = it.dir === "out" ? src.id : target.id, to = it.dir === "out" ? target.id : src.id;
      if (from !== to && !doc.links.some((l) => l.from === from && l.to === to)) doc.links.push(newLink(from, to, human(it.field)));
    });
    changed();
  }

  // layer order = array order: what was added last is drawn on top
  function reorder(a, ids) {                                                        // among the siblings of each selected block or group
    if (!LAYERS) {                                                                  // the flat z-order of doc.nodes
      const A = doc.nodes, pick = A.filter((n) => ids.has(n.id));
      if (a === "front" || a === "back") { const rest = A.filter((n) => !ids.has(n.id)); doc.nodes = a === "front" ? [...rest, ...pick] : [...pick, ...rest]; return; }
      const up = a === "forward";
      for (let k = 0; k < A.length; k++) {
        const i = up ? A.length - 1 - k : k;
        if (!ids.has(A[i].id)) continue;
        const j = i + (up ? 1 : -1);
        if (!A[j] || ids.has(A[j].id)) continue;
        [A[i], A[j]] = [A[j], A[i]];
      }
      return;
    }
    const T = buildTree(), per = new Map();
    selItems(T, ids).forEach((it) => { const pid = parentOfItem(T, it); if (!per.has(pid)) per.set(pid, new Set()); per.get(pid).add(it); });
    per.forEach((set, pid) => {
      const A = kidsOf(T, pid);
      if (a === "front" || a === "back") { const rest = A.filter((x) => !set.has(x)), pick = A.filter((x) => set.has(x)); T.kids.set(pid, a === "front" ? [...rest, ...pick] : [...pick, ...rest]); return; }
      const up = a === "forward";
      for (let k = 0; k < A.length; k++) {
        const i = up ? A.length - 1 - k : k;
        if (!set.has(A[i])) continue;
        const j = i + (up ? 1 : -1);
        if (!A[j] || set.has(A[j])) continue;
        [A[i], A[j]] = [A[j], A[i]];
      }
    });
    applyTree(T);
  }
  function action(a) {
    const nodes = [...sel].map(nodeById).filter(Boolean);
    if (a === "group") { groupSel(); return; }
    if (a === "ungroup") { ungroupSel(); return; }
    if (a === "del-link") { pushHistory(); doc.links = doc.links.filter((l) => l.id !== selLink); selLink = null; changed(); return; }
    if (a === "reverse") { pushHistory(); const l = doc.links.find((x) => x.id === selLink); [l.from, l.to] = [l.to, l.from]; if (l.via) l.via.reverse(); delete l.route; delete l.routeKey; [l.fromAnchor, l.toAnchor] = [l.toAnchor, l.fromAnchor]; if (!l.fromAnchor) delete l.fromAnchor; if (!l.toAnchor) delete l.toAnchor; changed(); return; }
    if (a === "link-front" || a === "link-back") { pushHistory(); const l = doc.links.find((x) => x.id === selLink); if (a === "link-back") l.z = "back"; else delete l.z; changed(); return; }
    if (a === "autoattach") { pushHistory(); const l = doc.links.find((x) => x.id === selLink); delete l.fromAnchor; delete l.toAnchor; changed(); return; }
    if (a === "straighten") { pushHistory(); const l = doc.links.find((x) => x.id === selLink); delete l.via; delete l.route; delete l.routeKey; changed(); return; }
    if (!nodes.length) return;
    const free = nodes.filter((n) => !lockedNode(n));                              // a locked block is changed from the Layers tab only
    if ((a === "del" || a.startsWith("align-") || a.startsWith("spread-")) && !free.length) { flash("Locked: unlock it in the Layers tab first"); return; }
    pushHistory();
    if (a === "del") { const ids = new Set(free.map((n) => n.id)); doc.nodes = doc.nodes.filter((n) => !ids.has(n.id)); doc.links = doc.links.filter((l) => !ids.has(l.from) && !ids.has(l.to)); sel = new Set(); }
    else if (a === "dup") {
      const map = new Map(), copies = nodes.map((n) => { const c = { ...JSON.parse(JSON.stringify(n)), id: uid(), x: n.x + 30, y: n.y + 30 }; map.set(n.id, c.id); return c; });
      cloneGroups(LAYERS ? coveredGroups(new Set(nodes.map((n) => n.id))) : [], copies);
      doc.nodes.push(...copies);
      doc.links.filter((l) => map.has(l.from) && map.has(l.to)).forEach((l) => doc.links.push({ ...l, id: uid(), from: map.get(l.from), to: map.get(l.to), ...(l.via ? { via: l.via.map((v) => ({ x: v.x + 30, y: v.y + 30 })) } : {}) }));
      sel = new Set(copies.map((c) => c.id));
    }
    else if (a === "front" || a === "back" || a === "forward" || a === "backward") reorder(a, new Set(nodes.map((n) => n.id)));
    else if (a === "align-left") { const x = Math.min(...free.map((n) => n.x)); free.forEach((n) => { n.x = x; }); }
    else if (a === "align-top") { const y = Math.min(...free.map((n) => n.y)); free.forEach((n) => { n.y = y; }); }
    else if (a === "spread-h" || a === "spread-v") {
      const h = a === "spread-h", s = free.slice().sort((p, q) => (h ? p.x - q.x : p.y - q.y));
      if (s.length > 2) { const first = h ? s[0].x : s[0].y, last = h ? s[s.length - 1].x : s[s.length - 1].y; s.forEach((n, i) => { const v = first + ((last - first) * i) / (s.length - 1); if (h) n.x = snap(v); else n.y = snap(v); }); }
    }
    changed();
  }

  // ---------------------------------------------------------------- images and clipboard
  function readImage(file) {
    return new Promise((resolve, reject) => {
      const fr = new FileReader();
      fr.onerror = reject;
      fr.onload = () => {
        const src0 = String(fr.result), img = new Image();
        img.onerror = () => reject(new Error("not an image"));
        img.onload = () => {
          let w = img.naturalWidth || 240, h = img.naturalHeight || 160, src = src0;
          const raster = /^data:image\/(png|jpeg|webp|bmp)/.test(src0), big = Math.max(w, h) > 1600 || file.size > 900000;
          if (raster && big) {                                          // keep diagrams light enough for the browser storage
            const k = Math.min(1, 1600 / Math.max(w, h)), c = document.createElement("canvas");
            c.width = Math.round(w * k); c.height = Math.round(h * k);
            c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
            const out = c.toDataURL("image/webp", 0.9);
            src = out.startsWith("data:image/webp") ? out : c.toDataURL("image/png");
            w = c.width; h = c.height;
          }
          resolve({ src, w, h });
        };
        img.src = src0;
      };
      fr.readAsDataURL(file);
    });
  }
  async function addImageFile(file, at) {
    try {
      const d = await readImage(file);
      const k = Math.min(1, 480 / d.w), w = Math.max(24, Math.round(d.w * k)), h = Math.max(24, Math.round(d.h * k)), c = at || viewCenter(), off = at ? 0 : (cascade++ % 6) * 24;
      pushHistory();
      const n = { id: uid(), type: "image", src: d.src, x: snap(c.x - w / 2 + off), y: snap(c.y - h / 2 + off), w, h, ratio: d.w / d.h };
      doc.nodes.push(n); sel = new Set([n.id]); selLink = null; tool = "select";
      changed();
    } catch { flash("The browser could not read this image"); }
  }
  $("#bb-image-file").addEventListener("change", (ev) => { [...ev.target.files].forEach((f) => addImageFile(f)); ev.target.value = ""; });

  // ---------------------------------------------------------------- icon picker of a custom block
  // One of the icons of icons.js, or a picture of your own. A picture is embedded in the block (so it is saved, copied and exported with it)
  // and remembered in "Your icons" to be used again. Both stay in this browser: nothing is uploaded anywhere.
  const ICON_GROUPS = (window.BB_ICON_GROUPS || []).map(([g, names]) => [g, names.filter((x) => x in ICONS)]);
  const SHELF = "bb.icons", SHELF_MAX = 24, ICON_PX = 160;
  const shelf = () => { try { const a = JSON.parse(localStorage.getItem(SHELF) || "[]"); return Array.isArray(a) ? a.filter((s) => typeof s === "string" && SAFE_IMG.test(s)) : []; } catch { return []; } };
  const saveShelf = (a) => { try { localStorage.setItem(SHELF, JSON.stringify(a.slice(0, SHELF_MAX))); return true; } catch { return false; } };
  function readIcon(file) {                                                          // a square PNG as a data URL: any picture (an SVG too) is drawn centred in a square of at most ICON_PX
    const ext = (file.name.match(/\.(\w+)$/) || [])[1], type = file.type || { svg: "image/svg+xml", png: "image/png", jpg: "image/jpeg", jpeg: "image/jpeg", webp: "image/webp", gif: "image/gif" }[String(ext).toLowerCase()];
    return new Promise((resolve, reject) => {
      if (!/^image\/(png|jpeg|webp|gif|svg\+xml)$/.test(type || "")) { reject(new Error("An icon is a PNG, JPEG, WebP, GIF or SVG file")); return; }
      if (file.size > 4000000) { reject(new Error("This file is too heavy for an icon (4 MB at most)")); return; }
      const fr = new FileReader();
      fr.onerror = () => reject(new Error("The browser could not read this file"));
      fr.onload = () => {
        const img = new Image();
        img.onerror = () => reject(new Error("This file is not a readable picture"));
        img.onload = () => {
          const nw = img.naturalWidth || ICON_PX, nh = img.naturalHeight || ICON_PX, big = Math.max(nw, nh);
          const side = type === "image/svg+xml" ? ICON_PX : Math.min(ICON_PX, big), k = side / big, c = document.createElement("canvas");   // a vector is drawn at full size, a bitmap is never enlarged
          c.width = c.height = side;
          try { c.getContext("2d").drawImage(img, (side - nw * k) / 2, (side - nh * k) / 2, nw * k, nh * k); resolve(c.toDataURL("image/png")); }
          catch { reject(new Error("The browser could not convert this picture: try a PNG")); }
        };
        img.src = String(fr.result).replace(/^data:[^;,]*/, "data:" + type);
      };
      fr.readAsDataURL(file);
    });
  }
  let picker = null;                                                                 // { id, box, off, fromInspector }
  function closeIconPicker() { if (!picker) return; const p = picker; picker = null; p.box.remove(); document.removeEventListener("pointerdown", p.off, true); }
  function setIcon(id, icon) {
    const n = nodeById(id), back = picker && picker.fromInspector ? () => inspector.querySelector("[data-pickicon]") : () => svg;
    closeIconPicker();
    if (!n || n.type !== "custom") return;
    pushHistory(); if (icon) n.icon = icon; else delete n.icon;
    changed();
    const el = back(); if (el) el.focus({ preventScroll: true });
  }
  async function uploadIcon(id, file) {
    try {
      const src = await readIcon(file), mine = shelf().filter((s) => s !== src);
      mine.unshift(src);
      const kept = saveShelf(mine);
      setIcon(id, { src });
      if (!kept) flash("The icon is in the block, but the browser storage is full: it is not kept in Your icons");
    } catch (e) { flash(e.message || "The browser could not read this file"); }
  }
  function fillPicker(q) {
    const n = nodeById(picker.id), cur = (n && n.icon) || {}, s = q.trim().toLowerCase(), mine = shelf();
    const cell = (name) => `<button type="button" class="bb-pk-i" data-pk-name="${name}" title="${name}" aria-label="${name}" aria-pressed="${cur.name === name}">${svgIcon(name, "bb-i")}</button>`;
    let html = "";
    if (!s) {
      html += `<h4>Your icons</h4>` + (mine.length
        ? `<div class="bb-pk-grid">${mine.map((src, i) => `<span class="bb-pk-mine"><button type="button" class="bb-pk-i" data-pk-src="${i}" title="Use this picture" aria-label="Your icon ${i + 1}" aria-pressed="${cur.src === src}"><img src="${esc(src)}" alt="" draggable="false"></button>` +
            `<button type="button" class="bb-pk-x" data-pk-del="${i}" title="Remove from Your icons (the blocks that use it keep it)" aria-label="Remove your icon ${i + 1}">${svgIcon("x", "bb-i")}</button></span>`).join("")}</div>`
        : `<p class="bb-pk-empty">The pictures you upload are kept here, in this browser, to use again.</p>`);
    }
    const found = ICON_GROUPS.map(([g, names]) => [g, s ? names.filter((x) => x.replace(/-/g, " ").includes(s) || g.toLowerCase().includes(s)) : names]).filter(([, l]) => l.length);
    html += found.map(([g, l]) => `<h4>${esc(g)}</h4><div class="bb-pk-grid">${l.map(cell).join("")}</div>`).join("");
    if (s && !found.length) html = `<p class="bb-pk-empty">No icon matches “${esc(q.trim())}”.</p>`;
    picker.box.querySelector(".bb-picker-body").innerHTML = html;
  }
  function openIconPicker(id, anchor) {
    const n = nodeById(id);
    if (!n || n.type !== "custom") return;
    closeEditor(); closeIconPicker();
    anchor = anchor || svg.querySelector(`[data-id="${id}"] .bb-cicon`) || svg.querySelector(`[data-id="${id}"]`);
    const box = document.createElement("div");
    box.className = "bb-picker"; box.setAttribute("role", "dialog"); box.setAttribute("aria-label", "Choose an icon");
    box.innerHTML = `<div class="bb-picker-head"><input type="search" class="bb-picker-q" placeholder="Search icons" aria-label="Search icons" autocomplete="off" spellcheck="false">` +
      `<button type="button" data-pk="upload" title="Use a picture of your own: PNG, JPEG, WebP, GIF or SVG">Upload…</button></div><div class="bb-picker-body"></div>` +
      `<div class="bb-picker-foot"><span>Nothing leaves this browser.</span><button type="button" data-pk="none">No icon</button></div>`;
    stage.appendChild(box);
    const off = (ev) => { if (!box.contains(ev.target) && !(ev.target.closest(".bb-cicon") && (ev.target.closest("[data-id]") || {}).dataset?.id === id) && !ev.target.closest("[data-pickicon]")) closeIconPicker(); };
    document.addEventListener("pointerdown", off, true);                            // a press anywhere else closes it; the icon that opened it toggles it
    picker = { id, box, off, fromInspector: !!(anchor && anchor.closest && anchor.closest("#bb-inspector")) };
    box.addEventListener("click", (ev) => {
      const b = ev.target.closest("button"); if (!b) return;
      if (b.dataset.pkName) setIcon(id, { name: b.dataset.pkName });
      else if (b.dataset.pkSrc !== undefined) { const src = shelf()[+b.dataset.pkSrc]; if (src) setIcon(id, { src }); }
      else if (b.dataset.pkDel !== undefined) { const mine = shelf(); mine.splice(+b.dataset.pkDel, 1); saveShelf(mine); fillPicker(box.querySelector(".bb-picker-q").value); }
      else if (b.dataset.pk === "upload") $("#bb-icon-file").click();
      else if (b.dataset.pk === "none") setIcon(id, null);
    });
    box.addEventListener("input", (ev) => { if (ev.target.matches(".bb-picker-q")) fillPicker(ev.target.value); });
    box.addEventListener("keydown", (ev) => {
      ev.stopPropagation();                                                          // the keys of the picker are not the shortcuts of the canvas (Delete would delete the block)
      if (ev.key === "Escape") { const back = picker.fromInspector ? inspector.querySelector("[data-pickicon]") : svg; closeIconPicker(); if (back) back.focus({ preventScroll: true }); }
      else if (ev.key === "Enter" && ev.target.matches(".bb-picker-q")) { const first = box.querySelector("[data-pk-name]"); if (first) { ev.preventDefault(); setIcon(id, { name: first.dataset.pkName }); } }
    });
    box.addEventListener("dragover", (ev) => { ev.preventDefault(); ev.stopPropagation(); ev.dataTransfer.dropEffect = "copy"; });
    box.addEventListener("drop", (ev) => { ev.preventDefault(); ev.stopPropagation(); const f = (ev.dataTransfer.files || [])[0]; if (f) uploadIcon(id, f); });
    fillPicker("");
    const sr = stage.getBoundingClientRect(), W = box.offsetWidth, H = box.offsetHeight, m = 8, node = svg.querySelector(`[data-id="${id}"]`), nr = node && node.getBoundingClientRect();
    let x = sr.left + 90, y = sr.top + 90;
    if (picker.fromInspector && anchor) { x = inspector.getBoundingClientRect().left - W - m; y = anchor.getBoundingClientRect().top; }   // beside the whole inspector, level with the button
    else if (nr) { x = nr.left; y = nr.bottom + m; if (y + H > sr.bottom - m) y = nr.top - H - m; }                                   // under the block (over it when there is no room): the block stays in view while you choose
    box.style.left = clamp(x - sr.left, m, Math.max(m, sr.width - W - m)) + "px";
    box.style.top = clamp(y - sr.top, m, Math.max(m, sr.height - H - m)) + "px";
    box.querySelector(".bb-picker-q").focus();
  }
  function toggleIconPicker(id, anchor) { if (picker && picker.id === id) closeIconPicker(); else openIconPicker(id, anchor); }
  $("#bb-icon-file").addEventListener("change", (ev) => { const f = ev.target.files[0], id = picker && picker.id; ev.target.value = ""; if (f && id) uploadIcon(id, f); });

  const CLIP = "jarvis-architecture-builder-clip:";
  const isTyping = (t) => !!t && (/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName) || t.isContentEditable);
  let pasteN = 0, lastClip = "";
  function clipPayload() {                                                          // the selected blocks, the links between them and the step groups they use, as text
    const nodes = [...sel].map(nodeById).filter(Boolean);
    if (!nodes.length) return null;
    const ids = new Set(nodes.map((q) => q.id));
    const pl = doc.links.filter((l) => ids.has(l.from) && ids.has(l.to)).map((l) => ({ ...l }));
    const payload = { nodes: JSON.parse(JSON.stringify(nodes.map((q) => q))), ...(LAYERS ? { layers: JSON.parse(JSON.stringify(coveredGroups(ids))) } : {}), links: pl, groups: (doc.groups || []).filter((g) => pl.some((l) => wfOf(l, g.id))).map((g) => ({ ...g })) };
    return { text: CLIP + JSON.stringify(payload), count: nodes.length };
  }
  function pasteText(txt) {
    if (!txt || !txt.startsWith(CLIP)) return false;
    try {
      const o = clean(JSON.parse(txt.slice(CLIP.length)));
      pasteN = txt === lastClip ? pasteN + 1 : 1; lastClip = txt;
      const map = new Map(), d = 30 * pasteN, copies = o.nodes.map((q) => { const c = { ...q, id: uid(), x: q.x + d, y: q.y + d }; map.set(q.id, c.id); return c; });
      pushHistory();
      (o.groups || []).forEach((g) => { if (!groupById(g.id)) doc.groups = [...(doc.groups || []), g]; });
      cloneGroups(LAYERS && Array.isArray(o.layers) ? o.layers : [], copies);
      doc.nodes.push(...copies);
      o.links.filter((l) => map.has(l.from) && map.has(l.to)).forEach((l) => doc.links.push(normalizeLink({ ...l, id: uid(), from: map.get(l.from), to: map.get(l.to), ...(l.via ? { via: l.via.map((v) => ({ x: v.x + d, y: v.y + d })) } : {}) })));
      sel = new Set(copies.map((q) => q.id)); selLink = null; tool = "select";
      changed(); flash(`${copies.length} block${copies.length > 1 ? "s" : ""} pasted`);
      return true;
    } catch { return false; }
  }
  const clipActive = (ev) => !RO && app.isConnected && !editor && !isTyping(ev.target);
  document.addEventListener("copy", (ev) => {
    if (!clipActive(ev) || !ev.clipboardData) return;
    const c = clipPayload(); if (!c) return;
    ev.clipboardData.setData("text/plain", c.text); ev.preventDefault();
    flash(`${c.count} block${c.count > 1 ? "s" : ""} copied`);
  });
  document.addEventListener("cut", (ev) => {
    if (!clipActive(ev) || !ev.clipboardData) return;
    const c = clipPayload(); if (!c) return;
    ev.clipboardData.setData("text/plain", c.text); ev.preventDefault();
    action("del"); flash(`${c.count} block${c.count > 1 ? "s" : ""} cut`);
  });
  document.addEventListener("paste", (ev) => {
    if (!clipActive(ev) || !ev.clipboardData) return;
    const imgs = [...ev.clipboardData.items].filter((it) => it.kind === "file" && it.type.startsWith("image/"));
    if (imgs.length) { ev.preventDefault(); imgs.forEach((it) => { const f = it.getAsFile(); if (f) addImageFile(f); }); return; }
    if (pasteText(ev.clipboardData.getData("text/plain"))) ev.preventDefault();
  });
  // the same three, from the buttons (the clipboard API needs a user gesture and may ask for permission)
  async function clipButton(a) {
    try {
      if (a === "paste") { if (!pasteText(await navigator.clipboard.readText())) flash("Nothing to paste: copy some blocks first"); return; }
      const c = clipPayload(); if (!c) return;
      await navigator.clipboard.writeText(c.text);
      if (a === "cut") { action("del"); flash(`${c.count} block${c.count > 1 ? "s" : ""} cut`); } else flash(`${c.count} block${c.count > 1 ? "s" : ""} copied`);
    } catch { flash("The browser blocked the clipboard: use Ctrl/⌘ C, X and V"); }
  }

  // ---------------------------------------------------------------- toolbar and keyboard
  let nextShape = "rect", nextKind = "";
  const shapeIcon = (key) => {                                                        // a small drawing of each shape, from the same outlines
    const n = { x: 3, y: 4, w: 22, h: 16, shape: key };
    return `<svg viewBox="0 0 28 24" width="26" height="22" aria-hidden="true">${shapeEl(n, "none", "currentColor").replace('stroke-width="2"', 'stroke-width="1.6"').replace(/rx="10"/, 'rx="3"')}</svg>`;
  };
  const shapeButtons = (cur, attr) => SHAPES.map(([k, lab]) => `<button type="button" class="bb-shp" ${attr}="${k}" aria-pressed="${cur === k}" title="${lab}" aria-label="${lab}">${shapeIcon(k)}</button>`).join("");
  const kindSelect = (cur, attr) => `<select class="bb-kindsel" ${attr} aria-label="Kind of the block"><option value="">No kind</option>${DATA.kinds.map((k) => `<option value="${esc(k)}"${k === cur ? " selected" : ""}>${esc(k)}</option>`).join("")}</select>`;
  function renderShapes() { const sp = $("#bb-shapes"); if (sp) sp.innerHTML = shapeButtons(nextShape, "data-newshape") + `<span class="bb-kindrow"><i class="bb-gdot" style="--ks:${nextKind ? kindColor(nextKind).stroke : "#868e96"};--kf:${nextKind ? kindColor(nextKind).fill : "#fff"}"></i>${kindSelect(nextKind, "data-newkind")}</span>`; }
  $("#bb-shapes").addEventListener("change", (ev) => { if (ev.target.matches("[data-newkind]")) { nextKind = ev.target.value; renderShapes(); } });
  function setShape(k) {
    const nodes = [...sel].map(nodeById).filter((q) => q && q.type === "rect");
    if (!nodes.length) return;
    pushHistory(); nodes.forEach((q) => { q.shape = k; }); changed();
  }
  function newGroup(style = "I") {
    const n = (doc.groups || []).length, g = { id: uid(), name: "Workflow " + (n + 1), style, color: STEP_COLORS[n % STEP_COLORS.length] };
    doc.groups = [...(doc.groups || []), g]; activeGroup = g.id; return g;
  }
  function normSteps(gid) { const m = stepMap(); doc.links.forEach((l) => { const e = wfOf(l, gid); if (e) { const q = (m.get(l.id) || []).find((x) => x.group.id === gid); if (q) e.s = q.rank; } }); }   // steps become 1, 2, 3… with no gap
  const lastStep = (gid, except) => Math.max(0, ...doc.links.filter((x) => x !== except && wfOf(x, gid)).map((x) => wfOf(x, gid).s ?? 1));
  function toggleStep(id, same) {                                                  // a click numbers the relation as the next step of the active workflow; Shift puts it in the step of the last one; a second click removes it
    const l = doc.links.find((x) => x.id === id); if (!l) return;
    pushHistory();
    let g = groupById(activeGroup) || (doc.groups || [])[0] || newGroup();
    activeGroup = g.id;
    if (wfOf(l, g.id)) { dropWf(l, g.id); normSteps(g.id); }
    else { const mx = lastStep(g.id, l); addWf(l, g.id, same && mx ? mx : mx + 1); }
    changed();
  }
  function moveStep(l, gid, dir) {                                                  // earlier / later: a relation alone in its step moves the whole step past its neighbour; one sharing a step leaves it for a step of its own
    const me = wfOf(l, gid); if (!me) return;
    normSteps(gid);
    const gl = doc.links.filter((x) => wfOf(x, gid)), cur = me.s, max = Math.max(...gl.map((x) => wfOf(x, gid).s)), alone = gl.filter((x) => wfOf(x, gid).s === cur).length === 1;
    if (alone && (cur + dir < 1 || cur + dir > max)) return;
    pushHistory();
    me.s = alone ? cur + dir + dir * 0.5 : cur + dir * 0.5;
    normSteps(gid); changed();
  }
  function setStepNumber(l, gid, n) {                                               // the step number of a relation in a workflow: an existing one to share it, or a new one at the end
    const me = wfOf(l, gid); if (!me || !isFinite(n)) return;
    normSteps(gid);
    const max = Math.max(...doc.links.filter((x) => wfOf(x, gid)).map((x) => wfOf(x, gid).s));
    pushHistory(); me.s = Math.max(1, Math.min(max + 1, Math.round(n)));
    normSteps(gid); changed();
  }
  const orderedSteps = (gid) => {                                                   // the steps of a workflow, in order: [{rank, s, links}]
    const by = new Map();
    [...steps.entries()].forEach(([id, list]) => {
      const q = list.find((e) => e.group.id === gid); if (!q) return;
      const l = doc.links.find((x) => x.id === id); if (!l) return;
      if (!by.has(q.rank)) by.set(q.rank, { rank: q.rank, s: q, links: [] });
      by.get(q.rank).links.push(l);
    });
    return [...by.values()].sort((a, b) => a.rank - b.rank);
  };
  function stepClickNode(id, same) {
    if (!stepFrom || stepFrom === id) { stepFrom = stepFrom === id ? null : id; render(); return; }
    pushHistory();
    let l = doc.links.find((x) => x.from === stepFrom && x.to === id);
    if (!l) { l = newLink(stepFrom, id); doc.links.push(l); }
    const g = groupById(activeGroup) || (doc.groups || [])[0] || newGroup();
    activeGroup = g.id;
    if (!wfOf(l, g.id)) { const mx = lastStep(g.id, l); addWf(l, g.id, same && mx ? mx : mx + 1); }
    stepFrom = id; changed();
  }
  function renderSteps() {
    const pop = $("#bb-steps"); if (!pop || pop.contains(document.activeElement) && document.activeElement.tagName === "INPUT") return;
    const gs = doc.groups || [], ag = groupById(activeGroup), list = ag ? orderedSteps(ag.id) : [];
    const nextLbl = stepFormat(ag ? ag.style : "I", list.length + 1), nextCol = ag ? ag.color : STEP_COLORS[0], fromN = stepFrom && nodeById(stepFrom);
    const prompt = fromN
      ? `<b>${esc(titleOf(fromN))}</b> → now click the <b>target block</b> <small>(Esc or a click on the background to start from another block)</small>`
      : `click the <b>source block</b>, then the <b>target block</b> <small>(hold Shift on the target to add it to the previous step instead of a new one)</small>`;
    pop.innerHTML = `<div class="bb-stp-next"><i style="background:${nextCol}">${esc(nextLbl)}</i><span><b>Next step${ag ? " of " + esc(ag.name) : ""}:</b> ${prompt}</span></div>` +
      gs.map((g) => {
        const cnt = doc.links.filter((l) => wfOf(l, g.id)).length;
        return `<div class="bb-stp${g.id === activeGroup ? " bb-on" : ""}" data-gid="${g.id}"><button type="button" class="bb-stp-pick" data-gact="pick" title="Use this workflow" aria-pressed="${g.id === activeGroup}"><i class="bb-gdot" style="background:${g.color}"></i></button>` +
          `<input data-gname value="${esc(g.name)}" aria-label="Workflow name"><select data-gstyle aria-label="Numbering">${STEP_STYLES.map(([v, lab]) => `<option value="${v}"${g.style === v ? " selected" : ""}>${lab}</option>`).join("")}</select>` +
          `<span class="bb-stp-n">${cnt}</span><button type="button" class="bb-danger" data-gact="del" title="Delete the workflow (the links stay)">✕</button></div>`;
      }).join("") +
      (list.length ? `<ol class="bb-stp-list">${list.map(({ links, s: q }) => `<li class="bb-stp-step"><i style="background:${q.color}">${esc(q.label)}</i><div>${links.map((l) => `<div class="bb-stp-lk" data-sl="${l.id}"><span>${esc(titleOf(nodeById(l.from)))} → ${esc(titleOf(nodeById(l.to)))}${l.label ? ` <em>${esc(l.label)}</em>` : ""}</span><button type="button" data-gact="up" title="Earlier">↑</button><button type="button" data-gact="down" title="Later">↓</button></div>`).join("")}</div></li>`).join("")}</ol>` : "") +
      `<div class="bb-stp-add"><span class="bb-stp-lbl">New workflow, steps numbered</span>${STEP_STYLES.map(([v, lab]) => `<button type="button" data-gact="new" data-style="${v}" title="New workflow whose steps are numbered ${lab}">${lab}</button>`).join("")}<button type="button" class="bb-stp-play" data-gact="play"${list.length ? "" : " disabled"} title="Play the active workflow">▶ Play</button></div>`;
  }
  $("#bb-steps").addEventListener("click", (ev) => {
    const li = ev.target.closest("[data-sl]"), b = ev.target.closest("[data-gact]");
    if (li && (!b || b.dataset.gact === "up" || b.dataset.gact === "down")) {
      const l = doc.links.find((x) => x.id === li.dataset.sl);
      if (b && l) { moveStep(l, activeGroup, b.dataset.gact === "up" ? -1 : 1); return; }
      if (l) { selLink = l.id; sel = new Set(); render(); renderInspector(); }
      return;
    }
    if (!b) return;
    const row = b.closest("[data-gid]"), a = b.dataset.gact;
    if (a === "new") { pushHistory(); newGroup(b.dataset.style); changed(); return; }
    if (a === "play") { startPlayer(activeGroup); return; }
    if (!row) return;
    if (a === "pick") { activeGroup = row.dataset.gid; renderSteps(); return; }
    if (a === "del") { pushHistory(); doc.groups = doc.groups.filter((g) => g.id !== row.dataset.gid); doc.links.forEach((l) => dropWf(l, row.dataset.gid)); if (activeGroup === row.dataset.gid) activeGroup = (doc.groups[0] || {}).id || null; changed(); }
  });
  $("#bb-steps").addEventListener("input", (ev) => {
    const row = ev.target.closest("[data-gid]"), g = row && groupById(row.dataset.gid); if (!g) return;
    if (!typing) { pushHistory(); typing = true; }
    if (ev.target.matches("[data-gname]")) g.name = ev.target.value;
    else if (ev.target.matches("[data-gstyle]")) { g.style = ev.target.value; typing = false; }
    dirty = true; const keep = document.activeElement; steps = stepMap(); const pop = $("#bb-steps"); const cur = pop.innerHTML;
    svg.querySelectorAll(".bb-link").length && render(); if (keep && keep.tagName === "SELECT") renderSteps();
    clearTimeout(autoTimer); autoTimer = setTimeout(autosaveNow, 400); void cur;
  });
  $("#bb-steps").addEventListener("change", () => { typing = false; });
  // ---- player: reveals the steps of a group one after the other, the current link animated
  function playInfo() {
    if (!player) return null;
    const list = orderedSteps(player.gid);
    if (!list.length) { clearTimeout(playTimer); player = null; return null; }
    const i = Math.min(player.i, list.length - 1), cls = new Map(), nodes = new Set();
    list.forEach((o, k) => o.links.forEach((l) => { cls.set(l.id, k < i ? " bb-p-done" : k === i ? " bb-p-now" : " bb-p-later"); if (k <= i) { nodes.add(l.from); nodes.add(l.to); } }));
    return { cls, nodes: withGroupMates(nodes), list, i, cur: list[i] };
  }
  function schedulePlay() { clearTimeout(playTimer); if (player && player.running) playTimer = setTimeout(playTick, player.speed * 1000); }
  function playTick() {
    if (!player) return;
    const n = orderedSteps(player.gid).length;
    if (player.i + 1 < n) player.i++; else if (player.loop) player.i = 0; else player.running = false;
    render(); renderPlayer(); schedulePlay();
  }
  function startPlayer(gid) {
    if (!gid || !orderedSteps(gid).length) { flash("Add some steps first: Workflow tool (W), then click the blocks in order"); return; }
    clearTimeout(playTimer);
    player = { gid, i: 0, running: true, loop: player ? player.loop : false, speed: player ? player.speed : 4 };
    stepFrom = null; sel = new Set(); selLink = null; tool = "select";
    render(); renderInspector(); renderPlayer(); schedulePlay();
  }
  function stopPlayer() { clearTimeout(playTimer); player = null; render(); renderInspector(); renderPlayer(); }
  function playGo(to) {
    if (!player) return;
    const n = orderedSteps(player.gid).length;
    player.i = Math.max(0, Math.min(n - 1, to)); player.running = false; clearTimeout(playTimer);
    render(); renderPlayer();
  }
  function playToggle() {
    if (!player) return;
    const n = orderedSteps(player.gid).length;
    if (player.running) { player.running = false; clearTimeout(playTimer); }
    else { if (player.i >= n - 1) player.i = 0; player.running = true; schedulePlay(); }
    render(); renderPlayer();
  }
  function renderPlayer() {
    const el = $("#bb-player"); if (!el) return;
    if (!player) { el.hidden = true; el.innerHTML = ""; return; }
    const P = playInfo(); if (!P) { el.hidden = true; return; }
    const g = groupById(player.gid), cur = P.cur, n = P.list.length;
    const groupsWith = (doc.groups || []).filter((q) => doc.links.some((l) => wfOf(l, q.id)));
    el.hidden = false;
    const ICON = { first: svgIcon("skip-back"), prev: svgIcon("chevron-left"), next: svgIcon("chevron-right"), last: svgIcon("skip-forward"),
      play: svgIcon("play"), pause: svgIcon("pause"), again: svgIcon("rotate-ccw"), loop: svgIcon("repeat"), close: svgIcon("x") };
    const pct = Math.round(((P.i + 1) / n) * 100), mainIcon = player.running ? ICON.pause : P.i >= n - 1 ? ICON.again : ICON.play;
    const btn = (a, title, icon, extra = "") => `<button type="button" class="bb-pl-b" data-pl="${a}" title="${title}" aria-label="${title}"${extra}>${icon}</button>`;
    el.innerHTML =
      `<div class="bb-pl-top">${groupsWith.length > 1 ? `<select data-plgroup aria-label="Workflow">${groupsWith.map((q) => `<option value="${q.id}"${q.id === player.gid ? " selected" : ""}>${esc(q.name)}</option>`).join("")}</select>` : `<span class="bb-pl-name">${esc(g.name)}</span>`}` +
        `<span class="bb-pl-step"><b class="bb-pl-count" style="background:${cur.s.color}">${esc(cur.s.label)}</b><span class="bb-pl-of">${P.i + 1} / ${n}</span></span>${btn("close", "Close (Esc)", ICON.close)}</div>` +
      `<div class="bb-pl-bar" aria-hidden="true"><i style="width:${pct}%;background:${cur.s.color}"></i></div>` +
      `<ul class="bb-pl-cap" aria-live="polite">${cur.links.map((l) => `<li><span class="bb-pl-rel">${esc(titleOf(nodeById(l.from)))} <b>→</b> ${esc(titleOf(nodeById(l.to)))}</span>${l.label ? `<em>${esc(l.label)}</em>` : ""}</li>`).join("")}</ul>` +
      `<div class="bb-pl-ctl">${btn("first", "First step (Home)", ICON.first)}${btn("prev", "Previous step (←)", ICON.prev)}` +
        `<button type="button" class="bb-pl-b bb-pl-main" data-pl="toggle" title="${player.running ? "Pause" : P.i >= n - 1 ? "Play again" : "Play"} (Space)" aria-label="${player.running ? "Pause" : "Play"}">${mainIcon}</button>` +
        `${btn("next", "Next step (→)", ICON.next)}${btn("last", "Last step (End)", ICON.last)}<span class="bb-pl-sp"></span>` +
        `<select data-plspeed aria-label="Seconds per step">${[[2, "2 s"], [3, "3 s"], [4, "4 s"], [6, "6 s"], [8, "8 s"]].map(([v, lab]) => `<option value="${v}"${player.speed === v ? " selected" : ""}>${lab} / step</option>`).join("")}</select>` +
        `${btn("loop", "Loop", ICON.loop, ` aria-pressed="${player.loop}"`)}</div>`;
  }
  $("#bb-player").addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-pl]"); if (!b || !player) return;
    const a = b.dataset.pl, P = playInfo();
    if (a === "toggle") playToggle(); else if (a === "next") playGo((P ? P.i : 0) + 1); else if (a === "prev") playGo((P ? P.i : 0) - 1);
    else if (a === "first") playGo(0); else if (a === "last") playGo(1e9);
    else if (a === "loop") { player.loop = !player.loop; renderPlayer(); } else if (a === "close") stopPlayer();
  });
  $("#bb-player").addEventListener("change", (ev) => {
    if (!player) return;
    if (ev.target.matches("[data-plspeed]")) { player.speed = parseFloat(ev.target.value); schedulePlay(); }
    else if (ev.target.matches("[data-plgroup]")) { const sp = player.speed, lp = player.loop; startPlayer(ev.target.value); player.speed = sp; player.loop = lp; renderPlayer(); }
  });
  function renderWFilter() {
    const el = $("#bb-wfilter"); if (!el) return;
    const gs = (doc.groups || []).filter((g) => doc.links.some((l) => wfOf(l, g.id)));
    const html = player || !gs.length ? "" : `<span>Show</span><select data-wf aria-label="Show only the relations of a workflow"><option value="">all relations</option>${gs.map((g) => `<option value="${g.id}"${g.id === wfilter ? " selected" : ""}>${esc(g.name)} (${doc.links.filter((l) => wfOf(l, g.id)).length})</option>`).join("")}</select>`;
    if (html === wfHtml) return;
    wfHtml = html; el.hidden = !html; el.innerHTML = html;
  }
  $("#bb-wfilter").addEventListener("change", (ev) => {
    if (!ev.target.matches("[data-wf]")) return;
    wfilter = ev.target.value;
    const sl = doc.links.find((x) => x.id === selLink); if (sl && wfilter && !wfOf(sl, wfilter)) selLink = null;
    render(); renderInspector();
  });
  const TOOL_KEYS = { v: "select", l: "link", r: "rect", c: "custom", f: "frame", t: "text", w: "step", h: "hand" };
  const KEY_OF = Object.fromEntries(Object.entries(TOOL_KEYS).map(([k, t]) => [t, k.toUpperCase()]));   // the letter shown in the palette is the one the keydown handler reads
  function setTool(t) { tool = t; linkFrom = null; stepFrom = null; render(); }
  // what the buttons of the toolbar do (the command palette runs the same)
  function runAct(a) {
    if (a === "undo") undo(); else if (a === "redo") redo(); else if (a === "fit") fit();
    else if (a === "grid") { grid = !grid; render(); }
    else if (a === "hover") { hoverFocus = !hoverFocus; if (!hoverFocus) hoverId = null; try { localStorage.setItem("bb.hoverFocus", hoverFocus ? "1" : "0"); } catch { /* storage unavailable */ } render(); }
    else if (a === "zoom-in") zoomBy(1.2); else if (a === "zoom-out") zoomBy(1 / 1.2); else if (a === "zoom-100") { const r = svg.getBoundingClientRect(), v = doc.view, ins = insets(), cx = ins.left + (r.width - ins.left - ins.right) / 2, cy = r.height / 2; v.x = cx - (cx - v.x) / v.k; v.y = cy - (cy - v.y) / v.k; v.k = 1; render(); }
    else if (a === "play") startPlayer(wfilter && orderedSteps(wfilter).length ? wfilter : activeGroup && orderedSteps(activeGroup).length ? activeGroup : ((doc.groups || []).find((q) => orderedSteps(q.id).length) || {}).id);   // a focus on a workflow decides what plays
    else if (a === "panel-left") togglePanel("left"); else if (a === "panel-right") togglePanel("right");
    else if (a === "new") newDiagram(); else if (a === "open") openDialog(); else if (a === "save") save();
    else if (a === "export-excalidraw") toExcalidraw().then((x) => download(doc.name + ".excalidraw", JSON.stringify(x, null, 2)));
    else if (a === "copy-excalidraw") copyExcalidraw();
    else if (a === "export-json") download(doc.name + ".archdiagram.json", JSON.stringify(doc, null, 2));
    else if (a === "export-svg") toSvg().then((x) => download(doc.name + ".svg", x, "image/svg+xml"));
    else if (a === "export-png") exportRaster("image/png", "png"); else if (a === "export-jpeg") exportRaster("image/jpeg", "jpg");
    else if (a === "import") $("#bb-file").click();
    else if (a === "image") $("#bb-image-file").click();
    else if (a === "palette") openCmdk();
  }
  app.addEventListener("click", (ev) => {
    const ns = ev.target.closest("[data-newshape]");
    if (ns) { nextShape = ns.dataset.newshape; renderShapes(); return; }
    const b = ev.target.closest("[data-tool], [data-act]");
    if (!b || !app.contains(b)) return;
    if (b.dataset.tool) { setTool(b.dataset.tool); return; }
    runAct(b.dataset.act);
    if (b.closest(".bb-menu")) b.closest(".bb-menu").open = false;
  });

  document.addEventListener("keydown", (ev) => {
    if (!app.isConnected || editor || (RO && !player)) return;
    const typingNow = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement && document.activeElement.tagName);
    const mod = ev.metaKey || ev.ctrlKey;
    if (player && !isTyping(document.activeElement) && !mod) {
      const P = playInfo();
      if (ev.key === "Escape") stopPlayer(); else if (ev.key === "ArrowRight") playGo((P ? P.i : 0) + 1); else if (ev.key === "ArrowLeft") playGo((P ? P.i : 0) - 1);
      else if (ev.key === "Home") playGo(0); else if (ev.key === "End") playGo(1e9); else if (ev.code === "Space" || ev.key === "Enter") playToggle(); else return;
      ev.preventDefault(); return;
    }
    if (mod && ev.key.toLowerCase() === "s") { ev.preventDefault(); save(); return; }
    if (typingNow) return;
    if (mod && (ev.code === "BracketRight" || ev.code === "BracketLeft") && sel.size) { ev.preventDefault(); action(ev.code === "BracketRight" ? (ev.shiftKey ? "front" : "forward") : (ev.shiftKey ? "back" : "backward")); return; }
    if (mod && ev.key.toLowerCase() === "z") { ev.preventDefault(); ev.shiftKey ? redo() : undo(); return; }
    if (mod && ev.key.toLowerCase() === "y") { ev.preventDefault(); redo(); return; }
    if (mod && ev.key.toLowerCase() === "a") { ev.preventDefault(); selectAll(); return; }
    if (LAYERS && mod && ev.key.toLowerCase() === "g") { ev.preventDefault(); if (ev.shiftKey) ungroupSel(); else groupSel(); return; }
    if (mod && ev.key.toLowerCase() === "d") { ev.preventDefault(); action("dup"); return; }
    if (ev.key === "Delete" || ev.key === "Backspace") { ev.preventDefault(); selLink ? action("del-link") : action("del"); return; }
    if (ev.key === "Escape") { if (tool === "step" && stepFrom) { stepFrom = null; render(); return; } sel = new Set(); selLink = null; linkFrom = null; setTool("select"); renderInspector(); return; }
    if (ev.key === "Enter" && sel.size === 1) { editLabel([...sel][0]); ev.preventDefault(); return; }
    const step = ev.shiftKey ? 50 : 10;
    const arrows = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
    if (arrows[ev.key] && sel.size) { ev.preventDefault(); if ([...sel].map(nodeById).every((n) => !n || lockedNode(n))) return; const mv = withContained([...sel].map(nodeById)); pushHistory(); mv.forEach((n) => { n.x += arrows[ev.key][0]; n.y += arrows[ev.key][1]; }); shiftLinks(new Set(mv.map((n) => n.id)), arrows[ev.key][0], arrows[ev.key][1]); changed(); return; }
    if (mod) return;
    if (TOOL_KEYS[ev.key.toLowerCase()]) { setTool(TOOL_KEYS[ev.key.toLowerCase()]); return; }
    if (ev.key.toLowerCase() === "b") togglePanel("left");
    else if (ev.key.toLowerCase() === "i") togglePanel("right");
    else if (ev.key === "0") fit();
    else if (ev.key === "+" || ev.key === "=") zoomBy(1.2);
    else if (ev.key === "-") zoomBy(1 / 1.2);
  });

  let spaceDown = false;
  document.addEventListener("keydown", (ev) => { if (!RO && ev.code === "Space" && app.isConnected && !isTyping(document.activeElement) && !editor) { spaceDown = true; svg.classList.add("bb-hand"); ev.preventDefault(); } });
  document.addEventListener("keyup", (ev) => { if (ev.code === "Space") { spaceDown = false; svg.classList.remove("bb-hand"); } });
  const panels = { left: true, right: true };
  try { Object.assign(panels, JSON.parse(localStorage.getItem("bb.panels") || "{}")); } catch { /* storage unavailable */ }
  function applyPanels() {
    app.classList.toggle("bb-no-left", !panels.left); app.classList.toggle("bb-no-right", !panels.right);
    $('[data-act="panel-left"]').setAttribute("aria-pressed", String(panels.left)); $('[data-act="panel-right"]').setAttribute("aria-pressed", String(panels.right));
    try { localStorage.setItem("bb.panels", JSON.stringify(panels)); } catch { /* storage unavailable */ }
  }
  function togglePanel(which) { panels[which] = !panels[which]; applyPanels(); }
  function zoomBy(f) { const r = svg.getBoundingClientRect(), v = doc.view, nk = clamp(v.k * f, 0.1, 3), ins = insets(), cx = ins.left + (r.width - ins.left - ins.right) / 2, cy = r.height / 2; v.x = cx - (cx - v.x) * (nk / v.k); v.y = cy - (cy - v.y) * (nk / v.k); v.k = nk; render(); }
  function bbox(nodes = shownNodes()) {
    if (!nodes.length) return null;
    return { x0: Math.min(...nodes.map((n) => n.x)), y0: Math.min(...nodes.map((n) => n.y)), x1: Math.max(...nodes.map((n) => n.x + n.w)), y1: Math.max(...nodes.map((n) => n.y + n.h)) };
  }
  function fit() {
    const b = bbox(), r = svg.getBoundingClientRect(), ins = insets();
    const aw = r.width - ins.left - ins.right, ah = r.height - ins.top - ins.bottom;
    if (!b) { doc.view = { x: ins.left + 40, y: ins.top, k: 1 }; render(); return; }
    const k = clamp(Math.min((aw - 40) / (b.x1 - b.x0), (ah - 20) / (b.y1 - b.y0), 1.5), 0.1, 3);
    doc.view = { k, x: ins.left + (aw - (b.x1 - b.x0) * k) / 2 - b.x0 * k, y: ins.top + (ah - (b.y1 - b.y0) * k) / 2 - b.y0 * k };
    render();
  }

  // ---------------------------------------------------------------- layers panel: the second tab of the left panel
  const pal = $("#bb-palette");
  let ptab = "units", renaming = false, lastSelKey = "";
  if (LAYERS) try { ptab = localStorage.getItem("bb.ptab") === "layers" ? "layers" : "units"; } catch { /* storage unavailable */ }
  else pal.setAttribute("aria-label", "Work units");
  const collapsed = new Set(), lyList = $("#bb-ly-list");
  const LY_ICON = { unit: "boxes", custom: "id-card", rect: "square", frame: "square-dashed", text: "type", image: "image" };
  const FLAGS = { hidden: { on: "eye-off", off: "eye", verbs: ["Show", "Hide"] }, locked: { on: "lock", off: "lock-open", verbs: ["Unlock", "Lock"] } };
  const rowName = (it, o) => (it.t === "g" ? o.name || "Group" : o.name || blockName(o) || TYPE_NAMES[o.type] || "Block");
  function setPtab(t) {
    ptab = LAYERS && t === "layers" ? "layers" : "units";
    if (LAYERS) try { localStorage.setItem("bb.ptab", ptab); } catch { /* storage unavailable */ }
    pal.classList.toggle("bb-ptab-layers", ptab === "layers");
    $$("[data-ptab]", pal).forEach((b) => { const on = b.dataset.ptab === ptab; b.setAttribute("aria-selected", String(on)); b.tabIndex = on ? 0 : -1; });
    if (ptab === "layers") renderLayers();
  }
  function renderLayers() {
    if (!LAYERS || ptab !== "layers" || RO || renaming || !lyList) return;
    const T = buildTree(), rows = [], act = document.activeElement, fk = act && lyList.contains(act) && act.closest("[data-k]") ? act.closest("[data-k]").dataset.k : null;
    const flagBtn = (o, kind, name) => {
      const f = FLAGS[kind], own = !!o[kind], inh = !own && inherited(o, kind), on = own || inh, label = `${f.verbs[own ? 0 : 1]} ${name}${inh ? " (set by its group)" : ""}`;
      return `<button type="button" class="bb-ly-b${inh ? " bb-inh" : ""}" data-lyt="${kind}" aria-pressed="${on}" title="${esc(label)}" aria-label="${esc(label)}" tabindex="-1">${svgIcon(on ? f.on : f.off)}</button>`;
    };
    const walk = (pid, depth) => {
      const list = kidsOf(T, pid);
      for (let i = list.length - 1; i >= 0; i--) {                                  // the front first
        const it = list[i], isG = it.t === "g", o = isG ? T.byId.get(it.id) : nodeById(it.id); if (!o) continue;
        const open = isG && !collapsed.has(it.id), ids = isG ? descIds(T, it.id) : [it.id];
        const on = ids.length > 0 && ids.every((id) => sel.has(id)), off = flagged(o, "hidden"), name = rowName(it, o);
        rows.push(`<div class="bb-ly-row${on ? " bb-on" : ""}${off ? " bb-ly-off" : ""}" role="treeitem" aria-selected="${on}"${isG ? ` aria-expanded="${open}"` : ""} aria-level="${depth + 1}" data-k="${esc(rowKey(it))}" draggable="true" tabindex="${rows.length ? -1 : 0}" style="--d:${depth}">` +
          (isG ? `<button type="button" class="bb-ly-tw" data-lyt="tw" tabindex="-1" aria-label="${open ? "Collapse" : "Expand"} ${esc(name)}">${svgIcon(open ? "chevron-down" : "chevron-right")}</button>` : `<span class="bb-ly-tw"></span>`) +
          `<span class="bb-ly-ic">${svgIcon(isG ? "folder" : LY_ICON[o.type] || "square")}</span><span class="bb-ly-nm">${esc(name)}</span>` +
          `<span class="bb-ly-fl">${flagBtn(o, "hidden", name)}${flagBtn(o, "locked", name)}</span></div>`);
        if (open) walk(it.id, depth + 1);
      }
    };
    walk(null, 0);
    lyList.innerHTML = rows.join("") || `<p class="bb-pk-empty">Nothing on the canvas yet.</p>`;
    $("#bb-ly-count").textContent = `${doc.nodes.length} block${doc.nodes.length === 1 ? "" : "s"}${T.byId.size ? `, ${T.byId.size} group${T.byId.size === 1 ? "" : "s"}` : ""}`;
    $('[data-ly="group"]').disabled = !sel.size; $('[data-ly="ungroup"]').disabled = !canUngroup();
    if (fk) { const r = lyList.querySelector(`[data-k="${CSS.escape(fk)}"]`); if (r) r.focus({ preventScroll: true }); }
    const sk = [...sel].join(",");
    if (sk !== lastSelKey) { lastSelKey = sk; const f = lyList.querySelector(".bb-on"); if (f && sel.size === 1) f.scrollIntoView({ block: "nearest" }); }
  }
  function pickRow(it, ev) {                                                        // select a block, or every block of a group
    const T = buildTree(), ids = itemNodes(T, it).filter((id) => { const n = nodeById(id); return n && !hiddenNode(n); });
    if (!ids.length) return;
    if (ev.shiftKey || ev.metaKey || ev.ctrlKey) { const all = ids.every((id) => sel.has(id)); ids.forEach((id) => (all ? sel.delete(id) : sel.add(id))); } else sel = new Set(ids);
    selLink = null; render(); renderInspector();
  }
  function startRename(row) {
    if (renaming) return;
    const it = parseKey(row.dataset.k), o = it.t === "g" ? gmap().get(it.id) : nodeById(it.id), nm = row.querySelector(".bb-ly-nm"); if (!o || !nm) return;
    const input = document.createElement("input"), dflt = it.t === "g" ? "" : blockName(o);
    input.className = "bb-ly-in"; input.value = o.name || dflt; input.placeholder = it.t === "g" ? "Group" : dflt; input.maxLength = 120; input.setAttribute("aria-label", "Layer name");
    renaming = true; row.draggable = false; nm.replaceWith(input); input.focus(); input.select();
    let done = false;
    const end = (save) => {
      if (done) return; done = true; renaming = false;
      const v = input.value.trim(), nv = v === dflt ? "" : v;
      if (save && nv !== (o.name || "")) { pushHistory(); if (nv) o.name = nv; else delete o.name; changed(); } else renderLayers();
    };
    input.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Enter") { e.preventDefault(); end(true); } else if (e.key === "Escape") { e.preventDefault(); end(false); } });
    input.addEventListener("blur", () => end(true));
  }
  $(".bb-ptabs").addEventListener("click", (ev) => { const b = ev.target.closest("[data-ptab]"); if (b) setPtab(b.dataset.ptab); });
  $(".bb-ptabs").addEventListener("keydown", (ev) => {
    if (ev.key !== "ArrowLeft" && ev.key !== "ArrowRight") return;
    ev.preventDefault(); ev.stopPropagation(); setPtab(ptab === "units" ? "layers" : "units"); $(`[data-ptab="${ptab}"]`).focus();
  });
  $("#bb-layers .bb-ly-acts").addEventListener("click", (ev) => { const b = ev.target.closest("[data-ly]"); if (b && !b.disabled) action(b.dataset.ly); });
  lyList.addEventListener("click", (ev) => {
    const row = ev.target.closest("[data-k]"); if (!row) return;
    const it = parseKey(row.dataset.k), t = ev.target.closest("[data-lyt]");
    if (t) {
      if (t.dataset.lyt === "tw") { if (collapsed.has(it.id)) collapsed.delete(it.id); else collapsed.add(it.id); renderLayers(); return; }
      const o = it.t === "g" ? gmap().get(it.id) : nodeById(it.id); if (o) setFlag(it, t.dataset.lyt, !o[t.dataset.lyt]);
      return;
    }
    if (ev.detail === 2 && ev.target.closest(".bb-ly-nm")) { startRename(row); return; }   // a double-click: the first click has already re-rendered the list, so a dblclick event would target a row that is gone
    pickRow(it, ev);
  });
  lyList.addEventListener("keydown", (ev) => {
    const row = ev.target.closest && ev.target.closest("[data-k]");
    if (!row || ev.target !== row) return;
    const rows = [...lyList.querySelectorAll("[data-k]")], i = rows.indexOf(row), it = parseKey(row.dataset.k), stop = () => { ev.preventDefault(); ev.stopPropagation(); };
    if (ev.key === "ArrowDown") { stop(); if (rows[i + 1]) rows[i + 1].focus(); }
    else if (ev.key === "ArrowUp") { stop(); if (rows[i - 1]) rows[i - 1].focus(); }
    else if (ev.key === "Home") { stop(); rows[0].focus(); } else if (ev.key === "End") { stop(); rows[rows.length - 1].focus(); }
    else if (ev.key === "ArrowRight" || ev.key === "ArrowLeft") { stop(); if (it.t === "g") { if (ev.key === "ArrowRight") collapsed.delete(it.id); else collapsed.add(it.id); renderLayers(); } }
    else if (ev.key === "Enter") { stop(); pickRow(it, ev); }
    else if (ev.key === "F2") { stop(); startRename(row); }
  });
  let lyDrag = null;                                                                 // the items being dragged
  const LY_MARKS = ["bb-ly-drop-above", "bb-ly-drop-below", "bb-ly-drop-into", "bb-ly-drop-end"];
  const clearMarks = () => lyList.querySelectorAll("." + LY_MARKS.join(", .")).forEach((e) => e.classList.remove(...LY_MARKS));
  function dropPlan(ev) {                                                            // { target, where } under the pointer: above, below, or into a group; the end of the list is the back
    const row = ev.target.closest && ev.target.closest("[data-k]");
    if (!row) return { row: null, target: null, where: "back" };
    const r = row.getBoundingClientRect(), f = (ev.clientY - r.top) / (r.height || 1), isG = row.dataset.k[0] === "g";
    return { row, target: parseKey(row.dataset.k), where: isG ? (f < 0.28 ? "above" : f > 0.72 ? "below" : "into") : f < 0.5 ? "above" : "below" };
  }
  lyList.addEventListener("dragstart", (ev) => {
    const row = ev.target.closest && ev.target.closest("[data-k]"); if (!row || RO) return;
    const it = parseKey(row.dataset.k), items = selItems(buildTree());
    lyDrag = items.some((x) => x.t === it.t && x.id === it.id) ? items : [it];
    ev.dataTransfer.setData("application/x-bb-layer", "1"); ev.dataTransfer.setData("text/plain", "bb-layer"); ev.dataTransfer.effectAllowed = "move";
    row.classList.add("bb-ly-drag");
  });
  lyList.addEventListener("dragover", (ev) => {
    if (!lyDrag) return;
    ev.stopPropagation();                                                            // the canvas would answer "copy" to a drag that is a move
    clearMarks();
    const { row, target, where } = dropPlan(ev);
    if (!planMove(lyDrag, target, where)) return;
    ev.preventDefault(); ev.dataTransfer.dropEffect = "move";
    (row || lyList).classList.add(where === "above" ? "bb-ly-drop-above" : where === "below" ? "bb-ly-drop-below" : where === "into" ? "bb-ly-drop-into" : "bb-ly-drop-end");
  });
  lyList.addEventListener("drop", (ev) => {
    if (!lyDrag) return;
    ev.preventDefault(); ev.stopPropagation(); clearMarks();
    const { target, where } = dropPlan(ev), items = lyDrag; lyDrag = null;
    if (target && where === "into") collapsed.delete(target.id);
    moveItems(items, target, where);
  });
  lyList.addEventListener("dragend", () => { lyDrag = null; clearMarks(); lyList.querySelectorAll(".bb-ly-drag").forEach((e) => e.classList.remove("bb-ly-drag")); });
  lyList.addEventListener("dragleave", (ev) => { if (!lyList.contains(ev.relatedTarget)) clearMarks(); });

  // ---------------------------------------------------------------- command palette (Ctrl/⌘ K): commands, blocks of the canvas, work units to add
  const MAC = /Mac|iPhone|iPad/.test(navigator.platform || "");
  const KEYS = { mod: MAC ? "⌘" : "Ctrl", shift: MAC ? "⇧" : "Shift", del: MAC ? "⌫" : "Del" };
  const BLOCK_ICONS = { unit: "boxes", custom: "id-card", rect: "square", frame: "square-dashed", text: "type", image: "image" };
  const TYPE_NAMES = { unit: "Work unit", custom: "Custom block", rect: "Raw block", frame: "Frame", text: "Text", image: "Image" };
  function selectAll() { sel = new Set(doc.nodes.filter((n) => !hiddenNode(n) && !lockedNode(n)).map((n) => n.id)); selLink = null; render(); renderInspector(); }
  function goToNode(id) {                                                            // select a block and bring it to the middle of the free part of the canvas
    const n = nodeById(id); if (!n) return;
    const r = svg.getBoundingClientRect(), v = doc.view, ins = insets();
    v.x = ins.left + (r.width - ins.left - ins.right) / 2 - (n.x + n.w / 2) * v.k; v.y = r.height / 2 - (n.y + n.h / 2) * v.k;
    sel = new Set([id]); selLink = null; render(); renderInspector();
  }
  function renameDiagram() { const el = $("#bb-tabs [data-tabname]") || nameInput; el.focus(); el.select(); }
  // what the palette can do now: an entry whose `when` is false (nothing selected, nothing to undo) is left out
  function cmdkCommands() {
    const C = [], some = sel.size > 0;
    const add = (group, label, icon, run, o = {}) => { if (o.when !== false) C.push({ group, label, icon, run, kbd: o.kbd, kw: o.kw || "" }); };
    [["select", "Select and move", "mouse-pointer-2"], ["hand", "Hand: move around", "hand"], ["link", "Link two blocks", "link"], ["rect", "Raw block", "square"],
     ["custom", "Custom block", "id-card"], ["frame", "Frame", "square-dashed"], ["text", "Text", "type"], ["step", "Workflow: number the relations", "workflow"]]
      .forEach(([t, label, icon]) => add("Tool", label, icon, () => setTool(t), { kbd: [KEY_OF[t]], kw: t }));
    add("Add", "Add a custom block", "id-card", () => addFromPalette(CUSTOM_KEY), { kw: "new title subtitle icon" });
    add("Add", "Insert an image…", "image", () => runAct("image"), { kw: "picture photo logo" });
    add("Edit", "Undo", "undo-2", () => runAct("undo"), { kbd: ["mod", "Z"], when: hist.past.length > 0 });
    add("Edit", "Redo", "redo-2", () => runAct("redo"), { kbd: ["mod", "shift", "Z"], when: hist.future.length > 0 });
    add("Edit", "Select all blocks", "boxes", selectAll, { kbd: ["mod", "A"], when: doc.nodes.length > 0 });
    add("Edit", "Duplicate", "copy", () => action("dup"), { kbd: ["mod", "D"], when: some });
    add("Edit", "Delete", "trash-2", () => (selLink ? action("del-link") : action("del")), { kbd: ["del"], kw: "remove", when: some || !!selLink });
    add("Edit", "Bring to front", "bring-to-front", () => action("front"), { kbd: ["mod", "shift", "]"], when: some });
    add("Edit", "Send to back", "send-to-back", () => action("back"), { kbd: ["mod", "shift", "["], when: some });
    add("Edit", "Align left", "align-start-vertical", () => action("align-left"), { when: sel.size > 1 });
    add("Edit", "Align top", "align-start-horizontal", () => action("align-top"), { when: sel.size > 1 });
    add("Edit", "Spread horizontally", "align-horizontal-distribute-center", () => action("spread-h"), { kw: "distribute", when: sel.size > 2 });
    add("Edit", "Spread vertically", "align-vertical-distribute-center", () => action("spread-v"), { kw: "distribute", when: sel.size > 2 });
    if (LAYERS) {
      const anyOn = (key) => doc.nodes.some((n) => n[key]) || doc.layers.some((g) => g[key]);
      add("Layers", "Group the selection", "group", groupSel, { kbd: ["mod", "G"], when: some });
      add("Layers", "Ungroup", "ungroup", ungroupSel, { kbd: ["mod", "shift", "G"], when: some && canUngroup() });
      add("Layers", "Hide the selection", "eye-off", () => setSelFlag("hidden", true), { kw: "layer visibility", when: some });
      add("Layers", "Lock the selection", "lock", () => setSelFlag("locked", true), { kw: "layer protect", when: some });
      add("Layers", "Unlock the selection", "lock-open", () => setSelFlag("locked", false), { kw: "layer", when: some && [...sel].some((id) => lockedNode(nodeById(id))) });
      add("Layers", "Show every hidden block", "eye", () => clearFlags("hidden"), { kw: "layer unhide reveal", when: anyOn("hidden") });
      add("Layers", "Unlock every block", "lock-open", () => clearFlags("locked"), { kw: "layer", when: anyOn("locked") });
      add("Layers", ptab === "layers" ? "Show the units tab" : "Show the layers tab", "layers", () => { panels.left = true; applyPanels(); setPtab(ptab === "layers" ? "units" : "layers"); }, { kw: "panel order z-index stack" });
    }
    add("View", "Fit the diagram", "maximize", () => runAct("fit"), { kbd: ["0"] });
    add("View", "Zoom in", "plus", () => runAct("zoom-in"), { kbd: ["+"] });
    add("View", "Zoom out", "minus", () => runAct("zoom-out"), { kbd: ["−"] });
    add("View", "Actual size (100%)", "percent", () => runAct("zoom-100"), { kw: "reset zoom" });
    add("View", grid ? "Turn off the snap to the grid" : "Turn on the snap to the grid", "grid-3x3", () => runAct("grid"), { kw: "grid" });
    add("View", hoverFocus ? "Turn off the focus on hover" : "Turn on the focus on hover", "target", () => runAct("hover"), { kw: "highlight relations hover focus group" });
    add("View", panels.left ? "Hide the work units" : "Show the work units", "panel-left", () => togglePanel("left"), { kbd: ["B"], kw: "palette panel" });
    add("View", panels.right ? "Hide the properties" : "Show the properties", "panel-right", () => togglePanel("right"), { kbd: ["I"], kw: "inspector panel" });
    add("View", "Play a workflow", "play", () => runAct("play"), { kw: "steps animate present" });
    add("File", "Save", "save", () => runAct("save"), { kbd: ["mod", "S"], kw: "browser" });
    add("File", "New diagram", "file-plus", () => runAct("new"), { kw: "tab blank" });
    add("File", "Open a saved diagram…", "folder-open", () => runAct("open"));
    add("File", "Import a file…", "upload", () => runAct("import"), { kw: "json excalidraw" });
    add("File", "Rename the diagram", "pencil", renameDiagram, { kw: "name title" });
    add("Export", "Excalidraw file (.excalidraw)", "download", () => runAct("export-excalidraw"));
    add("Export", "Copy for Excalidraw", "clipboard-copy", () => runAct("copy-excalidraw"), { kw: "clipboard paste" });
    add("Export", "Builder file (.json)", "download", () => runAct("export-json"), { kw: "share keep" });
    add("Export", "SVG image", "download", () => runAct("export-svg"));
    add("Export", "PNG image", "download", () => runAct("export-png"));
    add("Export", "JPEG image", "download", () => runAct("export-jpeg"));
    return C;
  }
  const blockName = (n) => String(titleOf(n) || "").split("\n")[0].trim() || ({ image: "Image", frame: "Frame", rect: "Block" }[n.type] || "");
  // every word of the query must be in the entry; a match at the start of the label, then at the start of a word, ranks higher
  function cmdkScore(hay, label, tokens) {
    let sc = 0;
    for (const t of tokens) {
      if (!hay.includes(t)) return 0;
      const i = label.indexOf(t);
      sc += i === 0 ? 6 : i > 0 && /[^a-z0-9]/.test(label[i - 1]) ? 4 : i > 0 ? 2 : 1;
    }
    return sc;
  }
  function cmdkSections(q) {
    const tokens = q.toLowerCase().split(/\s+/).filter(Boolean);
    const rank = (list, limit) => {
      const r = list.map((e, i) => ({ e, i, sc: tokens.length ? cmdkScore(e.hay, e.label.toLowerCase(), tokens) : 1 })).filter((x) => x.sc > 0);
      if (tokens.length) r.sort((a, b) => b.sc - a.sc || a.e.label.length - b.e.label.length || a.i - b.i);
      return r.slice(0, limit).map((x) => ({ ...x.e, sc: x.sc }));
    };
    const cmds = cmdkCommands().map((c) => ({ ...c, sub: c.group, hay: `${c.label} ${c.group} ${c.kw}`.toLowerCase() }));
    const blocks = shownNodes().map((n) => {
      const label = blockName(n), cap = captionOf(n); if (!label) return null;
      return { label, sub: TYPE_NAMES[n.type] + (cap ? ` · ${cap}` : ""), icon: BLOCK_ICONS[n.type] || "square", hay: `${label} ${LAYERS ? n.name || "" : ""} ${cap} ${TYPE_NAMES[n.type]}`.toLowerCase(), run: () => goToNode(n.id) };
    }).filter(Boolean);
    const used = new Set(doc.nodes.filter((n) => n.type === "unit").map((n) => n.kind + ":" + n.unit));
    const units = tokens.length ? DATA.units.map((u) => ({ label: u.title, sub: `${u.kind}${used.has(u.kind + ":" + u.name) ? " · already on the canvas" : ""}`, icon: "plus", hay: `${u.title} ${u.name} ${u.kind}`.toLowerCase(), run: () => addFromPalette(u.kind + ":" + u.name) })) : [];
    const secs = [["Commands", rank(cmds, 100)], ["On the canvas", rank(blocks, 6)], ["Add a work unit", rank(units, 8)]].filter(([, l]) => l.length);
    if (tokens.length) secs.sort((a, b) => b[1][0].sc - a[1][0].sc);                 // the section with the best match first
    return { tokens, secs };
  }
  const cmdk = { items: [], active: 0 };
  // ⌘K on a Mac, Ctrl+K elsewhere: Ctrl+K is "delete to the end of the line" in a Mac text field, so it is not used there
  // the physical key (code) is a fallback only for a layout whose letter is not Latin (Cyrillic, Greek…): on Colemak or Dvorak it would claim another letter's Ctrl shortcut
  const isCmdK = (ev) => !ev.altKey && !ev.shiftKey && typeof ev.key === "string" && (ev.key.toLowerCase() === "k" || (!/^[a-z]$/i.test(ev.key) && ev.code === "KeyK")) && (MAC ? ev.metaKey && !ev.ctrlKey : ev.ctrlKey && !ev.metaKey);
  function paintCmdk(q) {
    const dlg = $("#bb-cmdk"), input = $(".bb-cmdk-q", dlg), { tokens, secs } = cmdkSections(q);
    const re = tokens.length ? new RegExp("(" + tokens.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).sort((a, b) => b.length - a.length).join("|") + ")", "gi") : null;
    const mark = (t) => (re ? t.split(re).map((x, i) => (i % 2 ? `<mark>${esc(x)}</mark>` : esc(x))).join("") : esc(t));
    cmdk.items = []; let html = "";
    secs.forEach(([title, list]) => {
      html += `<li class="bb-cmdk-h" role="presentation">${esc(title)}</li>`;
      list.forEach((it) => {
        const i = cmdk.items.push(it) - 1;
        html += `<li class="bb-cmdk-o" role="option" id="bb-cmdk-o${i}" data-i="${i}" aria-selected="false">${svgIcon(it.icon, "bb-i")}<span class="bb-cmdk-t"><b>${mark(it.label)}</b>${it.sub ? `<i>${esc(it.sub)}</i>` : ""}</span>` +
          (it.kbd ? `<span class="bb-cmdk-k">${it.kbd.map((k) => `<kbd>${esc(KEYS[k] || k)}</kbd>`).join("")}</span>` : "") + `</li>`;
      });
    });
    $(".bb-cmdk-list", dlg).innerHTML = html || `<li class="bb-cmdk-empty" role="presentation">Nothing matches “${esc(q.trim())}”.</li>`;
    $("#bb-cmdk-n", dlg).textContent = cmdk.items.length ? `${cmdk.items.length} result${cmdk.items.length === 1 ? "" : "s"}` : "No result";
    if (!cmdk.items.length) input.removeAttribute("aria-activedescendant");
    setCmdkActive(0);
  }
  function setCmdkActive(i, scroll = true) {
    const dlg = $("#bb-cmdk"), n = cmdk.items.length; if (!n) return;
    cmdk.active = (i + n) % n;
    dlg.querySelectorAll(".bb-cmdk-o").forEach((el) => {
      const on = +el.dataset.i === cmdk.active;
      el.setAttribute("aria-selected", String(on));
      if (on) { $(".bb-cmdk-q", dlg).setAttribute("aria-activedescendant", el.id); if (scroll) el.scrollIntoView({ block: "nearest" }); }
    });
  }
  function openCmdk() {
    const dlg = $("#bb-cmdk"); if (RO || !dlg || dlg.open || $("#bb-dialog").open) return;
    if (editor) document.activeElement.blur();                                      // commit an open label edit first, so the list sees it (its blur handler commits)
    closeIconPicker();
    const input = $(".bb-cmdk-q", dlg); input.value = "";
    paintCmdk("");
    dlg.showModal(); input.focus();
  }
  function runCmdk(i) {
    const it = cmdk.items[i], dlg = $("#bb-cmdk"); if (!it) return;
    dlg.close(); svg.focus({ preventScroll: true });                                  // the keyboard goes back to the canvas, unless the command takes the focus itself
    it.run();
  }
  (() => {
    const dlg = $("#bb-cmdk"); if (!dlg || RO) return;
    dlg.innerHTML = `<div class="bb-cmdk-head"><svg class="bb-i" viewBox="0 0 24 24" aria-hidden="true" data-icon="search"></svg>` +
      `<input class="bb-cmdk-q" type="text" role="combobox" aria-expanded="true" aria-controls="bb-cmdk-list" aria-autocomplete="list" placeholder="Type a command, or find a block or a work unit" autocomplete="off" spellcheck="false" aria-label="Commands and blocks"></div>` +
      `<ul class="bb-cmdk-list" id="bb-cmdk-list" role="listbox" aria-label="Results"></ul>` +
      `<div class="bb-cmdk-foot"><span><kbd>↑</kbd><kbd>↓</kbd> move</span><span><kbd>↵</kbd> run</span><span><kbd>esc</kbd> close</span><span class="sr-only" id="bb-cmdk-n" role="status"></span></div>`;
    hydrateIcons(dlg);
    const input = $(".bb-cmdk-q", dlg);
    input.addEventListener("input", () => paintCmdk(input.value));
    dlg.addEventListener("keydown", (ev) => {
      if (isCmdK(ev)) return;                                                         // the document toggles the palette
      ev.stopPropagation();                                                           // the keys are the palette's: the canvas must not act on them (Enter, Escape, Ctrl+S)
      if (ev.isComposing) return;
      if (ev.key === "ArrowDown" || ev.key === "ArrowUp") { ev.preventDefault(); setCmdkActive(cmdk.active + (ev.key === "ArrowDown" ? 1 : -1)); }
      else if (ev.key === "Enter") { ev.preventDefault(); runCmdk(cmdk.active); }
      else if (ev.key === "Tab") ev.preventDefault();
    });
    dlg.addEventListener("click", (ev) => {
      if (ev.target === dlg) { dlg.close(); return; }                                 // the backdrop
      const o = ev.target.closest("[data-i]"); if (o) runCmdk(+o.dataset.i);
    });
    dlg.addEventListener("mousemove", (ev) => { const o = ev.target.closest("[data-i]"); if (o && +o.dataset.i !== cmdk.active) setCmdkActive(+o.dataset.i, false); });
    document.addEventListener("keydown", (ev) => {                                    // in the capture phase: the name field, the icon picker and the text editor stop their keys from bubbling
      if (!app.isConnected || !isCmdK(ev)) return;
      ev.preventDefault();
      if (dlg.open) dlg.close(); else openCmdk();
    }, true);
  })();

  // ---------------------------------------------------------------- save, open, new, import
  function stamp() { const d = new Date(); return d.toTimeString().slice(0, 5); }
  function flash(msg) { const s = $("#bb-saved"); s.textContent = msg; clearTimeout(savedTimer); savedTimer = setTimeout(() => { s.textContent = ""; }, 3500); }
  function library() { try { return JSON.parse(localStorage.getItem("bb.diagrams") || "{}"); } catch { return {}; } }
  function save() {
    doc.name = nameInput.value.trim() || "Untitled diagram";
    nameInput.value = doc.name; renderTabs();
    const lib = library();
    lib[doc.name] = { doc, savedAt: Date.now() };
    try { localStorage.setItem("bb.diagrams", JSON.stringify(lib)); autosaveNow(); dirty = false; flash(`Saved in this browser at ${stamp()}`); }
    catch { flash("Could not save: the browser storage is full or blocked. Use Export."); }
  }
  // a diagram may come from a file someone else wrote: ids, colours and numbers are interpolated into markup, so only
  // their expected form gets through (the free texts are escaped where they are drawn)
  const TEXT_KEYS = new Set(["label", "sub", "name", "title", "field", "kind", "unit"]);
  const NUMBER_KEYS = new Set(["x", "y", "w", "h", "k", "s", "size", "width", "fullH", "step", "opacity"]);
  const COLOR_KEYS = new Set(["fill", "stroke", "color"]);
  function clean(v, key = "") {
    if (Array.isArray(v)) return v.map((x) => clean(x, key)).filter((x) => x !== undefined);
    if (v && typeof v === "object") {
      return Object.fromEntries(Object.entries(v).filter(([k]) => /^\w+$/.test(k) && k !== "__proto__").map(([k, x]) => [k, clean(x, k)]).filter(([, x]) => x !== undefined));
    }
    if (key === "s" && /^[lrtb]$/.test(v)) return v;                           // the side of a pinned link end; elsewhere `s` is a step number
    if (NUMBER_KEYS.has(key)) return Number.isFinite(Number(v)) ? Number(v) : undefined;
    if (TEXT_KEYS.has(key)) return typeof v === "string" ? v : undefined;
    if (typeof v !== "string") return v;
    if (COLOR_KEYS.has(key)) return /^(#[0-9a-fA-F]{3,8}|[a-zA-Z]+)$/.test(v) ? v : undefined;
    return v.replace(/[<>"'`\\]/g, "");
  }
  function load(input) {
    const d = clean(input);
    closeIconPicker();
    doc = { ...blank(d.name), ...d, view: d.view || { x: 40, y: 40, k: 1 } };
    doc.nodes = (doc.nodes || []).filter((n) => n && n.id);
    doc.layers = (Array.isArray(d.layers) ? d.layers : []).filter((g) => g && typeof g.id === "string" && g.id).map((g) => ({ id: g.id, name: typeof g.name === "string" ? g.name : "", ...(typeof g.parent === "string" && g.parent ? { parent: g.parent } : {}), ...(g.hidden ? { hidden: true } : {}), ...(g.locked ? { locked: true } : {}) }));
    doc.nodes.forEach((n) => { if (typeof n.g !== "string") delete n.g; if (n.name !== undefined && typeof n.name !== "string") delete n.name; });
    normalizeLayers();
    doc.links = (doc.links || []).filter((l) => l && nodeById(l.from) && nodeById(l.to)).map(normalizeLink);
    doc.groups = (doc.groups || []).filter((g) => g && g.id).map((g) => ({ ...g, name: String(g.name || "").replace(/^Steps (\d+)$/, "Workflow $1") }));
    doc.links.forEach((l) => { if (l.wf) { l.wf = l.wf.filter((m) => groupById(m.g)); if (!l.wf.length) delete l.wf; } });
    activeGroup = (doc.groups[0] || {}).id || null;
    nameInput.value = doc.name; sel = new Set(); selLink = null; hist.past = []; hist.future = []; dirty = false;
    if (player) { clearTimeout(playTimer); player = null; renderPlayer(); }
    wfilter = ""; wfHtml = "";
    if (!tabs.length) { activeTab = uid(); tabs.push({ id: activeTab, doc }); }
    syncTab(); renderTabs();
    render(); renderInspector(); renderPalette();
    requestAnimationFrame(() => { if (doc.nodes.length && !d.view) fit(); });
  }
  function addTab(d) {                                                              // a diagram in a new tab; an empty current tab is reused
    const before = { tabs: tabs.map((t) => ({ ...t })), activeTab, doc, past: hist.past, future: hist.future };
    try { openInTab(d); } catch (error) {                                           // a diagram that cannot be drawn leaves the open ones as they were
      tabs = before.tabs; activeTab = before.activeTab;
      load(before.doc); hist.past = before.past; hist.future = before.future;
      throw error;
    }
  }
  function openInTab(d) {
    if (!doc.nodes.length && d) { load(d); return; }
    syncTab(); const cur = tabs.find((t) => t.id === activeTab); if (cur) cur.hist = { past: hist.past, future: hist.future };
    activeTab = uid(); tabs.push({ id: activeTab, doc: null });
    load(d || blank());
  }
  function switchTab(id) {
    if (id === activeTab) return;
    syncTab(); const cur = tabs.find((t) => t.id === activeTab); if (cur) cur.hist = { past: hist.past, future: hist.future };
    const t = tabs.find((x) => x.id === id); if (!t) return;
    activeTab = id; load(JSON.parse(JSON.stringify(t.doc)));
    if (t.hist) { hist.past = t.hist.past; hist.future = t.hist.future; }
    autosaveNow();
  }
  function closeTab(id) {
    const t = tabs.find((x) => x.id === id); if (!t) return;
    const d = id === activeTab ? doc : t.doc;
    if (d.nodes.length && !confirm(`Close "${d.name}"? Unsaved changes are lost; Save keeps it in this browser.`)) return;
    const i = tabs.indexOf(t); tabs.splice(i, 1);
    if (!tabs.length) { activeTab = null; load(blank()); }
    else if (id === activeTab) { const n = tabs[Math.min(i, tabs.length - 1)]; activeTab = n.id; load(JSON.parse(JSON.stringify(n.doc))); }
    renderTabs(); autosaveNow();
  }
  function renderTabs() {
    const el = $("#bb-tabs"); if (!el) return;
    syncTab();
    const one = tabs.length === 1;
    el.innerHTML = tabs.map((t) => t.id === activeTab
      ? `<span class="bb-tab bb-on"><input class="bb-tab-name" data-tabname value="${esc(t.doc.name)}" size="${Math.max(8, Math.min(28, (t.doc.name || "").length + 1))}" aria-label="Diagram name" spellcheck="false">${one ? "" : `<button type="button" class="bb-tab-x" data-tabx="${t.id}" title="Close" aria-label="Close">×</button>`}</span>`
      : `<span class="bb-tab"><button type="button" data-tab="${t.id}" title="${esc(t.doc.name)}">${esc(t.doc.name || "Untitled")}</button><button type="button" class="bb-tab-x" data-tabx="${t.id}" title="Close" aria-label="Close ${esc(t.doc.name)}">×</button></span>`).join("") +
      `<button type="button" class="bb-tab-add" data-tabnew="1" title="New diagram in a tab" aria-label="New diagram in a tab">+</button>`;
    const on = el.querySelector(".bb-on"); if (on) on.scrollIntoView({ block: "nearest", inline: "nearest" });
  }
  $("#bb-tabs").addEventListener("input", (ev) => {
    if (!ev.target.matches("[data-tabname]")) return;
    nameInput.value = ev.target.value; doc.name = ev.target.value; dirty = true; ev.target.size = Math.max(8, Math.min(28, ev.target.value.length + 1));
    clearTimeout(autoTimer); autoTimer = setTimeout(autosaveNow, 400);
  });
  $("#bb-tabs").addEventListener("keydown", (ev) => { if (ev.key === "Enter" && ev.target.matches("[data-tabname]")) ev.target.blur(); ev.stopPropagation(); });
  $("#bb-tabs").addEventListener("click", (ev) => {
    const a = ev.target.closest("[data-tab]"), x = ev.target.closest("[data-tabx]"), n = ev.target.closest("[data-tabnew]");
    if (a) switchTab(a.dataset.tab); else if (x) closeTab(x.dataset.tabx); else if (n) { addTab(); autosaveNow(); }
  });
  function newDiagram() { addTab(blank()); autosaveNow(); }
  function openDialog() {
    const dlg = $("#bb-dialog"), lib = library(), names = Object.keys(lib).sort((a, b) => lib[b].savedAt - lib[a].savedAt);
    dlg.innerHTML = `<form method="dialog"><h3>Open a diagram</h3>` + (names.length
      ? `<ul class="bb-lib">${names.map((n) => `<li><button type="button" data-open="${esc(n)}"><b>${esc(n)}</b><i>${lib[n].doc.nodes.length} blocks · ${new Date(lib[n].savedAt).toLocaleString()}</i></button><button type="button" class="bb-danger" data-del="${esc(n)}" title="Delete">✕</button></li>`).join("")}</ul>`
      : '<p class="bb-sub">Nothing saved yet in this browser. Use Save, or Import a file.</p>') +
      `<div class="bb-row"><button value="close">Close</button></div></form>`;
    dlg.showModal();
  }
  $("#bb-dialog").addEventListener("click", (ev) => {
    const o = ev.target.closest("[data-open]"), d = ev.target.closest("[data-del]"), lib = library();
    if (o && lib[o.dataset.open]) { addTab(JSON.parse(JSON.stringify(lib[o.dataset.open].doc))); $("#bb-dialog").close(); }
    if (d && confirm(`Delete "${d.dataset.del}" from this browser?`)) { delete lib[d.dataset.del]; localStorage.setItem("bb.diagrams", JSON.stringify(lib)); openDialog(); }
  });
  nameInput.addEventListener("input", () => { doc.name = nameInput.value; dirty = true; if (!document.activeElement.matches || !document.activeElement.matches("[data-tabname]")) renderTabs(); clearTimeout(autoTimer); autoTimer = setTimeout(autosaveNow, 400); });
  $("#bb-file").addEventListener("change", async (ev) => {
    const f = ev.target.files[0];
    ev.target.value = "";
    if (!f) return;
    try {
      const o = JSON.parse(await f.text());
      const d = o.format === "jarvis-architecture-builder" ? o : o.jarvisArchitectureBuilder;
      if (!d) throw new Error("not a builder file");
      addTab(d); autosaveNow(); flash(`Imported ${f.name}`);
    } catch { alert("This file is not an architecture builder file (.json), nor an .excalidraw file exported from the builder."); }
  });
  // PNG / JPEG: the static SVG export drawn on a canvas at 2x (logos and images are embedded, so nothing is tainted)
  async function rasterize(mime, scale = 2) {
    const svgText = await toSvg(), m = svgText.match(/ width="([\d.]+)" height="([\d.]+)"/);
    let W = parseFloat(m[1]), H = parseFloat(m[2]);
    const k = Math.min(scale, 8000 / Math.max(W, H));                                  // stay below browser canvas limits
    const url = URL.createObjectURL(new Blob([svgText], { type: "image/svg+xml;charset=utf-8" }));
    try {
      const img = await new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = () => rej(new Error("render")); i.src = url; });
      const c = document.createElement("canvas"); c.width = Math.round(W * k); c.height = Math.round(H * k);
      const g = c.getContext("2d"); g.fillStyle = "#fbfbfd"; g.fillRect(0, 0, c.width, c.height); g.drawImage(img, 0, 0, c.width, c.height);
      return await new Promise((res) => c.toBlob(res, mime, 0.92));
    } finally { URL.revokeObjectURL(url); }
  }
  async function exportRaster(mime, ext) {
    try {
      const blob = await rasterize(mime);
      if (!blob) throw new Error("empty");
      const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = (doc.name + "." + ext).replace(/[\\/:*?"<>|]+/g, "-");
      document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
    } catch { flash("The browser could not render the image: export the SVG instead"); }
  }
  function download(name, text, type = "application/json") {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([text], { type }));
    a.download = name.replace(/[\\/:*?"<>|]+/g, "-");
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  }
  async function copyExcalidraw() {
    const x = await toExcalidraw(), text = JSON.stringify({ type: "excalidraw/clipboard", elements: x.elements, files: x.files });   // the format Excalidraw reads when you paste
    try { await navigator.clipboard.writeText(text); flash("Copied: paste it in excalidraw.com (Ctrl/⌘ V)"); }
    catch { download(doc.name + ".excalidraw", JSON.stringify(x, null, 2)); flash("Clipboard blocked: downloaded the file instead"); }
  }

  // ---------------------------------------------------------------- Excalidraw export
  function fracIndex(i) {                                              // valid fractional indices in increasing order: a0..az, b00.., c000..
    const D = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz";
    let len = 1, cap = 62;
    while (i >= cap) { i -= cap; len++; cap *= 62; }
    let s = "";
    for (let k = 0; k < len; k++) { s = D[i % 62] + s; i = Math.floor(i / 62); }
    return String.fromCharCode(96 + len) + s;
  }
  function textSize(text, fs) { const lines = text.split("\n"); return { width: Math.max(8, Math.ceil(Math.max(...lines.map((l) => l.length)) * fs * 0.58)), height: Math.ceil(lines.length * fs * 1.25) }; }
  function wrap(text, fs, maxw) {
    const per = Math.max(6, Math.floor(maxw / (fs * 0.58)));
    return text.split("\n").flatMap((p) => { const out = []; let line = ""; p.split(/\s+/).forEach((wd) => { if ((line + " " + wd).trim().length > per) { if (line) out.push(line); line = wd; } else line = (line + " " + wd).trim(); }); out.push(line); return out; }).join("\n");
  }

  // the logos, as data URLs (fetched once): the exports embed them like the builder draws them
  const logoCache = new Map();
  function logoData(url) {
    if (!url) return Promise.resolve(null);
    if (!logoCache.has(url)) {
      logoCache.set(url, fetch(url).then((r) => (r.ok ? r.blob() : Promise.reject(new Error("logo")))).then((blob) => new Promise((res, rej) => {
        const fr = new FileReader();
        fr.onload = () => {
          let mime = blob.type;
          if (!/^image\/[a-z0-9.+-]+$/.test(mime)) mime = /\.svg(\?|$)/i.test(url) ? "image/svg+xml" : /\.png(\?|$)/i.test(url) ? "image/png" : "image/jpeg";
          res({ mime, dataURL: String(fr.result).replace(/^data:[^;,]*/, "data:" + mime) });
        };
        fr.onerror = rej; fr.readAsDataURL(blob);
      })).catch(() => null));
    }
    return logoCache.get(url);
  }
  const hex = (n) => Array.from({ length: n }, () => Math.floor(Math.random() * 16).toString(16)).join("");
  function iconData(n) {                                                            // the icon of a custom block as a picture to embed in an export: { mime, dataURL }
    const ic = n.type === "custom" && n.icon;
    if (!ic) return null;
    if (ic.name && ICONS[ic.name]) {
      const doc_ = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="${strokeHex(n.stroke || "#1e1e1e")}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${ICONS[ic.name]}</svg>`;
      return { mime: "image/svg+xml", dataURL: "data:image/svg+xml;base64," + btoa(doc_) };
    }
    return ic.src && SAFE_IMG.test(ic.src) ? { mime: /^data:([^;,]+)/.exec(ic.src)[1], dataURL: ic.src } : null;
  }

  // what a unit block shows, laid out as in the builder: the logo, the title (bold) with the kind under it, then the description,
  // as a group placed in the block by its horizontal and vertical alignment
  const rgbHex = (c) => { const m = /rgba?\(([\d.]+)[, ]+([\d.]+)[, ]+([\d.]+)/.exec(c || ""); return m ? "#" + [m[1], m[2], m[3]].map((v) => Math.round(parseFloat(v)).toString(16).padStart(2, "0")).join("") : "#1e1e1e"; };
  function domNode(id) {                                                            // the lines of every text of a block (break, position, size, spacing, colour) and its logo, as the browser draws them on the canvas
    const g = svg.querySelector(`[data-id="${id}"]`); if (!g) return null;
    const v = doc.view, k = v.k, sr = svg.getBoundingClientRect(), measure = document.createElement("canvas").getContext("2d");
    const wx = (cx) => (cx - sr.left - v.x) / k, wy = (cy) => (cy - sr.top - v.y) / k;
    const blocks = [];
    g.querySelectorAll(".bb-ct b, .bb-ct i, .bb-desc, .bb-fn, .bb-ft, .bb-raw, .bb-fo-text").forEach((el) => {
      const cs = getComputedStyle(el), fs = parseFloat(cs.fontSize) || 14, up = cs.textTransform === "uppercase";
      const clip = Math.min(el.getBoundingClientRect().bottom, (el.closest(".bb-fo") || el).getBoundingClientRect().bottom);
      measure.font = `${cs.fontWeight} ${fs}px ${cs.fontFamily}`;
      const asc = measure.measureText("Hg").fontBoundingBoxAscent || fs * 0.9, lines = [], walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
      let tn;
      while ((tn = walker.nextNode())) {
        const txt = tn.nodeValue; let cur = null;
        for (let i = 0; i < txt.length; i++) {
          const r = document.createRange(); r.setStart(tn, i); r.setEnd(tn, i + 1);
          const b = r.getClientRects()[0]; if (!b) continue;
          if (!cur || Math.abs(b.top - cur.top) > b.height * 0.6) { cur = { top: b.top, bottom: b.bottom, left: b.left, right: b.right, s: "" }; lines.push(cur); }
          cur.s += txt[i]; cur.right = b.right; cur.bottom = Math.max(cur.bottom, b.bottom);
        }
      }
      const row = el.matches(".bb-fn, .bb-ft"), live = lines.filter((l) => l.s.trim()), kept = live.filter((l) => (row ? l.bottom <= clip + 1 : l.top < clip - 2));   // a field row cut by the block is left out, not drawn over its border
      if (!kept.length) return;
      if (kept.length < live.length && cs.webkitLineClamp && cs.webkitLineClamp !== "none") kept[kept.length - 1].s = kept[kept.length - 1].s.replace(/\s+$/, "") + "…";
      blocks.push({ right: el.matches(".bb-ft") ? wx(Math.max(...kept.map((l) => l.right))) : null, fs, weight: cs.fontWeight, family: cs.fontFamily, ls: cs.letterSpacing === "normal" ? 0 : parseFloat(cs.letterSpacing) / 1, color: rgbHex(cs.color), align: cs.textAlign,
        lines: kept.map((l) => { const t = l.s.replace(/\s+$/, ""); return { t: up ? t.toUpperCase() : t, x: wx(l.left), top: wy(l.top), y: wy(l.top) + asc, w: (l.right - l.left) / k }; }) });
    });
    const lg = g.querySelector(".bb-logo"), lr = lg && lg.getBoundingClientRect();
    return { blocks, logo: lr && lr.width ? { x: wx(lr.left), y: wy(lr.top), w: lr.width / k, h: lr.height / k } : null };
  }
  const domSvg = (D) => D.blocks.map((b) => b.lines.map((l) => `<text x="${+l.x.toFixed(2)}" y="${+l.y.toFixed(2)}" font-size="${b.fs}" font-weight="${b.weight}" font-family="${esc(b.family)}"${b.ls ? ` letter-spacing="${b.ls}"` : ""} fill="${b.color}" xml:space="preserve">${esc(l.t)}</text>`).join("")).join("");
  function sampleD(d) {                                                              // points along any SVG path (curves become polylines)
    const host = svg.querySelector("#bb-overlay") || svg, path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", d); host.appendChild(path);
    const len = path.getTotalLength(), n = Math.max(8, Math.ceil(len / 14)), pts = [];
    for (let i = 0; i <= n; i++) { const q = path.getPointAtLength((len * i) / n); pts.push({ x: q.x, y: q.y }); }
    path.remove();
    return pts;
  }
  const textW = (t, fs, weight = 400) => { const c = document.createElement("canvas").getContext("2d"); c.font = `${weight} ${fs}px ${getComputedStyle(svg).fontFamily}`; return Math.ceil(c.measureText(t).width); };
  function unitLayout(nd, u, withLogo) {
    const padX = 10, padY = 8, logo = withLogo ? 28 : 0, gap = logo ? 10 : 0, al = alignOf(nd);
    const room = nd.w - 2 * padX - (logo ? logo + gap : 0);
    const title = wrap(titleOf(nd), 15, room).split("\n").slice(0, 2).join("\n");
    const kindH = 12, titleH = Math.ceil(title.split("\n").length * 15 * 1.25);
    const desc = nd.details && u && u.description ? wrap(u.description, 11, room).split("\n").slice(0, 4).join("\n") : "";
    const descH = desc ? Math.ceil(desc.split("\n").length * 11 * 1.25) + 4 : 0;
    const bw = Math.min(room, Math.max(textSize(title, 15).width, textSize(captionOf(nd).toUpperCase(), 10).width, desc ? textSize(desc, 11).width : 0));
    const cardTextH = titleH + 2 + kindH, cardH = Math.max(logo, cardTextH), total = cardH + descH;
    const contentW = (logo ? logo + gap : 0) + bw;
    const startX = al.h === "left" ? nd.x + padX : al.h === "right" ? nd.x + nd.w - padX - contentW : nd.x + (nd.w - contentW) / 2;
    const top = al.v === "top" ? nd.y + padY : al.v === "bottom" ? nd.y + nd.h - padY - total : nd.y + (nd.h - total) / 2;
    const textTop = top + (cardH - cardTextH) / 2, tx = startX + (logo ? logo + gap : 0);
    return { tx, bw, title, titleH, titleY: textTop, kindY: textTop + titleH + 2, desc, descH, descY: top + cardH + 4, logo, logoX: startX, logoY: top + (cardH - logo) / 2, align: al.h };
  }
  // the label of a raw block, placed by its alignment
  function rawLayout(nd) {
    const q = nd.type === "rect" ? shapeInner(nd) : { x: nd.x, y: nd.y, w: nd.w, h: nd.h };
    const fs = nd.size || 15, label = wrap(nd.label || "", fs, q.w - 20), t = textSize(label, fs), al = alignOf(nd);
    return { fs, label, t, textAlign: al.h, x: al.h === "left" ? q.x + 10 : al.h === "right" ? q.x + q.w - 10 - t.width : q.x + (q.w - t.width) / 2,
             y: al.v === "top" ? q.y + 8 : al.v === "bottom" ? q.y + q.h - 8 - t.height : q.y + (q.h - t.height) / 2, v: al.v };
  }

  async function toExcalidraw() {
    if (!embedDepth) {                                                               // read everything first: a referenced diagram stands in for the current one while it is drawn
      await settleEmbeds(shownNodes());
      await Promise.all(allBlocks(shownNodes()).filter((x) => x.type === "unit").map((x) => logoData((unitOf(x) || {}).logo)));
    }
    steps = stepMap();
    const els = [], files = {}, now = Date.now(), seedOf = () => Math.floor(Math.random() * 2 ** 31);
    let n = 0;
    const base = (type, o) => ({ id: o.id || uid() + uid(), type, x: o.x, y: o.y, width: o.width, height: o.height, angle: 0, strokeColor: o.strokeColor || "#1e1e1e", backgroundColor: o.backgroundColor || "transparent",
      fillStyle: o.fillStyle || "solid", strokeWidth: o.strokeWidth || 2, strokeStyle: o.strokeStyle || "solid", roughness: 0, opacity: 100, groupIds: o.groupIds || [], frameId: null, index: fracIndex(n++),
      roundness: o.roundness === undefined ? null : o.roundness, seed: seedOf(), version: 1, versionNonce: seedOf(), isDeleted: false, boundElements: o.boundElements || [], updated: now, link: o.link || null, locked: false,
      ...(o.customData ? { customData: o.customData } : {}) });
    const text = (o) => ({ ...base("text", { ...o, width: o.width, height: o.height }), text: o.text, fontSize: o.fontSize, fontFamily: o.fontFamily || 2, textAlign: o.textAlign || "left", verticalAlign: o.verticalAlign || "top",
      containerId: o.containerId || null, originalText: o.text, autoResize: o.autoResize !== false, lineHeight: 1.25 });
    const blockTexts = (D, groupIds, extra) => D.blocks.map((b) => {                // one text element per block of text, with the lines of the canvas
      const w = Math.max(...b.lines.map((l) => l.w)), x = Math.min(...b.lines.map((l) => l.x)), h = Math.ceil(b.lines.length * b.fs * 1.25), al = ["center", "right"].includes(b.align) ? b.align : "left";
      if (b.right != null) {                                                       // a value flush right: a box ending at the right edge of the block text, right-aligned, so another font only moves its left side
        const bw = Math.ceil(w) + 40;
        return text({ x: b.right - bw, y: b.lines[0].y - 0.97 * b.fs, width: bw, height: h, text: b.lines.map((l) => l.t).join("\n"), fontSize: b.fs, textAlign: "right", verticalAlign: "top", strokeColor: b.color, groupIds, autoResize: false, ...extra });
      }
      return text({ x, y: b.lines[0].y - 0.97 * b.fs, width: Math.ceil(w), height: h, text: b.lines.map((l) => l.t).join("\n"), fontSize: b.fs, textAlign: al, verticalAlign: "top", strokeColor: b.color, groupIds, ...extra });
    });
    const R10 = { type: 3, value: 10 }, R14 = { type: 3, value: 14 };       // the corner radii of the builder (10px blocks, 14px frames)
    const rectOf = {};
    const frames = shownNodes().filter((x) => x.type === "frame"), others = shownNodes().filter((x) => x.type !== "frame");
    const logos = new Map(await Promise.all([...new Set(others.filter((x) => x.type === "unit").map((x) => (unitOf(x) || {}).logo).filter(Boolean))].map(async (u) => [u, await logoData(u)])));

    const frameList = [];
    frames.forEach((f) => {
      rectOf[f.id] = { type: "frame" };
      frameList.push(f);
      if (frameFill(f) !== "transparent" || (f.fillStyle && f.fillStyle !== "solid")) {               // an Excalidraw frame has no background: the fill is a shape of its own, inside the frame
        const bg = base("rectangle", { x: f.x, y: f.y, width: f.w, height: f.h, strokeColor: "transparent", backgroundColor: frameFill(f) === "transparent" ? "#ffffff" : hexA(frameFill(f), fillOp(f)), fillStyle: exFill(f.fillStyle), roundness: R14, customData: { builderId: f.id, frameBackground: true } });
        bg._fof = f.id; els.push(bg);
      }
    });

    others.forEach((nd) => {
      if (nd.type === "image") {
        const m = /^data:([^;,]+)/.exec(nd.src || ""), fileId = hex(40);
        files[fileId] = { mimeType: m ? m[1] : "image/png", id: fileId, dataURL: nd.src, created: now, lastRetrieved: now };
        const e = { ...base("image", { x: nd.x, y: nd.y, width: nd.w, height: nd.h, customData: { builderId: nd.id } }), status: "saved", fileId, scale: [1, 1], crop: null };
        els.push(e); rectOf[nd.id] = e; return;
      }
      if (nd.type === "text") {
        const DT = domNode(nd.id);
        if (DT && DT.blocks.length) { const tes = blockTexts(DT, [], { customData: { builderId: nd.id } }); els.push(...tes); rectOf[nd.id] = tes[0]; return; }
        const fs = nd.size || 16, t = textSize(nd.label || "Text", fs), ta = alignOf(nd), tw = Math.max(nd.w, t.width), th = t.height;
        const e = text({ x: nd.x, y: ta.v === "top" ? nd.y : ta.v === "bottom" ? nd.y + nd.h - th : nd.y + (nd.h - th) / 2, width: tw, height: th, text: nd.label || "Text", fontSize: fs, textAlign: ta.h, autoResize: false, customData: { builderId: nd.id } });
        els.push(e); rectOf[nd.id] = e; return;
      }
      const u = unitOf(nd), isUnit = nd.type === "unit";
      const stroke = isUnit ? kindColor(nd.kind).stroke : nd.stroke || "#1e1e1e", fill = nd.fill || "#ffffff";
      const D = domNode(nd.id), gid = isUnit || nd.kind || nd.label || nd.type === "custom" ? [uid()] : [];
      const sh = !isUnit && nd.type === "rect" ? nd.shape || "rect" : "rect";
      const exType = sh === "ellipse" ? "ellipse" : sh === "diamond" ? "diamond" : sh === "rect" || sh === "pill" ? "rectangle" : "line";
      const exProps = { x: nd.x, y: nd.y, width: nd.w, height: nd.h, strokeColor: stroke, backgroundColor: fill === "transparent" ? "transparent" : hexA(fill, fillOp(nd)), fillStyle: exFill(nd.fillStyle), roundness: exType === "rectangle" ? R10 : null, groupIds: gid,
        customData: { builderId: nd.id, ...(sh !== "rect" ? { shape: sh } : {}), ...(isUnit && nd.collapsed ? { collapsed: nd.collapsed } : {}), ...(isUnit && nd.compact ? { compact: true, fullHeight: nd.fullH } : {}), ...(isUnit ? { workUnit: `${nd.kind}:${nd.unit}`, url: u ? u.href : undefined } : {}) } };
      let rect;
      if (exType === "line") {
        const pts = shapePoints(nd), rel = [...pts, pts[0]].map((p) => [p[0] - nd.x, p[1] - nd.y]);
        rect = { ...base("line", exProps), points: rel, lastCommittedPoint: null, startBinding: null, endBinding: null, startArrowhead: null, endArrowhead: null, polygon: true };
      } else rect = base(exType, exProps);
      const bindable = exType !== "line";
      els.push(rect); rectOf[nd.id] = rect;
      if (!isUnit && !nd.kind && nd.type !== "custom") {                  // raw block: its label as a text of its own, grouped with the shape
        if (nd.label && D && D.blocks.length) { els.push(...blockTexts(D, gid, {})); return; }
        if (nd.label) {
          const R = rawLayout(nd);
          const te = text({ x: R.x, y: R.y, width: R.t.width, height: R.t.height, text: R.label, fontSize: R.fs, textAlign: R.textAlign, verticalAlign: R.v, containerId: bindable ? rect.id : null });
          els.push(te); if (bindable) rect.boundElements.push({ type: "text", id: te.id });
        }
        return;
      }
      if (D && D.blocks.length) {
        const lg = nd.type === "custom" ? iconData(nd) : u && u.logo ? logos.get(u.logo) : null;
        if (lg && D.logo) {
          const fileId = hex(40);
          files[fileId] = { mimeType: lg.mime, id: fileId, dataURL: lg.dataURL, created: now, lastRetrieved: now };
          els.push({ ...base("image", { x: D.logo.x, y: D.logo.y, width: D.logo.w, height: D.logo.h, groupIds: gid }), status: "saved", fileId, scale: [1, 1], crop: null });
        }
        els.push(...blockTexts(D, gid, {})); return;
      }
      const logo = nd.type === "custom" ? iconData(nd) : u && u.logo ? logos.get(u.logo) : null, L = unitLayout(nd, u, !!logo);
      if (logo) {
        const fileId = hex(40);
        files[fileId] = { mimeType: logo.mime, id: fileId, dataURL: logo.dataURL, created: now, lastRetrieved: now };
        els.push({ ...base("image", { x: L.logoX, y: L.logoY, width: L.logo, height: L.logo, groupIds: gid }), status: "saved", fileId, scale: [1, 1], crop: null });
      }
      const ext = Math.ceil(L.bw * 0.2) + 10, common = { x: L.align === "left" ? L.tx : L.align === "right" ? L.tx - ext : L.tx - ext / 2, width: L.bw + ext, textAlign: L.align, autoResize: false, groupIds: gid };
      els.push(text({ ...common, y: L.titleY, height: L.titleH, text: L.title, fontSize: 15 }));
      if (captionOf(nd)) els.push(text({ ...common, y: L.kindY, height: 12, text: captionOf(nd).toUpperCase(), fontSize: 10, strokeColor: stroke }));
      if (L.desc) els.push(text({ ...common, y: L.descY, height: L.descH - 4, text: L.desc, fontSize: 11, strokeColor: "#495057" }));
    });

    const lateEls = [];                                                                  // step badges, added after every arrow so they sit on top
    const fixedOf = (a) => (a.s === "l" ? [0, a.t] : a.s === "r" ? [1, a.t] : a.s === "t" ? [a.t, 0] : [a.t, 1]);
    const HEAD = { triangle: "triangle", arrow: "arrow", dot: "circle", none: null }, WIDTH = (w) => (w <= 1.5 ? 1 : w >= 3 ? 4 : 2);
    doc.links.forEach((l) => {
      if (wfilter && !wfOf(l, wfilter)) return;
      if (!linkShown(l)) return;
      const g = linkGeom(l), a = rectOf[l.from], b = rectOf[l.to];
      if (!g || !a || !b) return;
      const curved = /C/.test(g.d), pts = curved ? sampleD(g.d) : g.pts, p0 = pts[0];
      const rel = pts.map((v) => [v.x - p0.x, v.y - p0.y]), xs = rel.map((v) => v[0]), ys = rel.map((v) => v[1]);
      els.push({ ...base("arrow", { x: p0.x, y: p0.y, width: Math.max(...xs) - Math.min(...xs), height: Math.max(...ys) - Math.min(...ys), strokeColor: l.color || "#495057", strokeWidth: WIDTH(l.width), strokeStyle: l.line || "solid",
                                  roundness: curved ? { type: 2 } : null, customData: { builderId: l.id, from: l.from, to: l.to } }),
        points: rel, lastCommittedPoint: null, startBinding: null, endBinding: null,                      // not bound: Excalidraw keeps the route exactly as drawn
        startArrowhead: HEAD[l.startHead] ?? null, endArrowhead: HEAD[l.endHead] ?? null, elbowed: false });
      if (l.label) {
        const lw = textW(l.label, 13), mx = g.mid.x, my = g.mid.y, lg = [uid()];
        lateEls.push(base("rectangle", { x: mx - lw / 2 - 6, y: my - 11, width: lw + 12, height: 22, strokeColor: "transparent", backgroundColor: "#fbfbfd", roundness: { type: 3, value: 6 }, groupIds: lg }),
          text({ x: mx - lw / 2, y: my - 8.1, width: lw, height: 16.25, text: l.label, fontSize: 13, textAlign: "center", verticalAlign: "top", strokeColor: "#343a40", groupIds: lg }));
      }
      badgeBoxes(g, badgeList(l), l).forEach((q) => {
        const st = q.e, tw = textW(st.label, 13, 700), bg = [uid()];
        lateEls.push(base("rectangle", { x: q.cx - q.w / 2, y: q.cy - 12, width: q.w, height: 24, strokeColor: "#ffffff", backgroundColor: st.color, roundness: { type: 3, value: 12 }, customData: { builderStep: st.group.name + " " + st.label }, groupIds: bg }),
          text({ x: q.cx - tw / 2, y: q.cy - 8.1, width: tw, height: 16.25, text: st.label, fontSize: 13, textAlign: "center", verticalAlign: "top", strokeColor: "#ffffff", groupIds: bg }));
      });
    });
    els.push(...lateEls);
    const frameEls = frameList.map((f) => ({ f, fe: { ...base("frame", { x: f.x, y: f.y, width: f.w, height: f.h, strokeColor: f.stroke || "#868e96", backgroundColor: "transparent", customData: { builderId: f.id } }), name: f.label || "Frame" } }));
    const feOf = new Map(frameEls.map((o) => [o.f.id, o.fe]));
    els.forEach((e) => {                                                                 // everything inside a frame belongs to the smallest frame around it
      if (e._fof) { e.frameId = feOf.get(e._fof).id; delete e._fof; return; }
      const cx = e.x + e.width / 2, cy = e.y + e.height / 2;
      let best = null;
      frameEls.forEach((o) => { if (cx >= o.f.x && cx <= o.f.x + o.f.w && cy >= o.f.y && cy <= o.f.y + o.f.h && (!best || o.f.w * o.f.h < best.f.w * best.f.h)) best = o; });
      if (best) e.frameId = best.fe.id;
    });
    els.push(...frameEls.map((o) => o.fe));                                              // a frame comes after what it contains
    // the diagrams of the open blocks, drawn on their own and then scaled into their block
    for (const holder of shownNodes().filter(isOpen)) {
      const d = target(holder.embed); if (!d) continue;
      const at = enterEmbed(holder, d);
      let part;
      try { part = await toExcalidraw(); } finally { at.leave(); }
      const group = uid();
      part.elements.forEach((e) => {
        e.x = at.tx + e.x * at.k; e.y = at.ty + e.y * at.k; e.width *= at.k; e.height *= at.k;
        if (e.points) e.points = e.points.map(([x, y]) => [x * at.k, y * at.k]);
        if (e.fontSize) e.fontSize *= at.k;
        e.strokeWidth = Math.max(0.5, e.strokeWidth * at.k);
        e.index = fracIndex(n++); e.groupIds = [...(e.groupIds || []), group];
        els.push(e);
      });
      Object.assign(files, part.files);
    }
    return { type: "excalidraw", version: 2, source: location.origin + location.pathname, elements: els,
             appState: { gridSize: 20, gridStep: 5, gridModeEnabled: false, viewBackgroundColor: "#fbfbfd" }, files, jarvisArchitectureBuilder: doc };
  }

  // ---------------------------------------------------------------- SVG export (static: no foreignObject, so it opens anywhere)
  async function toSvg() {
    await settleEmbeds(shownNodes());
    steps = stepMap();
    const everyBlock = allBlocks(shownNodes());
    const b = bbox() || { x0: 0, y0: 0, x1: 200, y1: 100 }, m = 30, W = b.x1 - b.x0 + 2 * m, H = b.y1 - b.y0 + 2 * m;
    const anchorOf = { left: "start", center: "middle", right: "end" };
    const lines = (t, x, y, fs, anchor, color, weight = 400, lh = 1.25) => t.split("\n").map((s_, i) => `<text x="${x}" y="${y + i * fs * lh}" font-size="${fs}" font-weight="${weight}" text-anchor="${anchor}" fill="${color}">${esc(s_)}</text>`).join("");
    const units = everyBlock.filter((n) => n.type === "unit");
    const logos = new Map(await Promise.all([...new Set(units.map((x) => (unitOf(x) || {}).logo).filter(Boolean))].map(async (u) => [u, await logoData(u)])));
    let out = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${b.x0 - m} ${b.y0 - m} ${W} ${H}" width="${W}" height="${H}" font-family="${esc(getComputedStyle(document.body).fontFamily)}"><rect x="${b.x0 - m}" y="${b.y0 - m}" width="${W}" height="${H}" fill="#fbfbfd"/>` + markerDefs(linkColors()) + patternDefs(allBlocks(doc.nodes));
    const body = () => {
    shownNodes().filter((n) => n.type === "frame").forEach((f) => {
      const fa = alignOf(f), tx = fa.h === "left" ? f.x + 14 : fa.h === "right" ? f.x + f.w - 14 : f.x + f.w / 2, ty = fa.v === "top" ? f.y + 24 : fa.v === "bottom" ? f.y + f.h - 14 : f.y + f.h / 2 + 5;
      out += `<rect x="${f.x}" y="${f.y}" width="${f.w}" height="${f.h}" rx="14" fill="${fillPaint(f, f.stroke || "#868e96", frameFill(f) === "transparent" ? "none" : frameFill(f))}" fill-opacity="${fillOp(f)}" stroke="${f.stroke || "#868e96"}" stroke-width="2" stroke-dasharray="8 6"/>` + lines(f.label || "Frame", tx, ty, 16, anchorOf[fa.h], "#495057", 600);
    });
    const drawLink = (l) => {
      if (wfilter && !wfOf(l, wfilter) || !linkShown(l)) return;
      const g = linkGeom(l); if (!g) return;
      const c = l.color || "#495057", { x: mx, y: my } = g.mid;
      out += `<path d="${g.d}" fill="none" stroke="${c}" stroke-width="${l.width || 2}"${dashOf(l)}${l.endHead !== "none" ? ` marker-end="url(#${markerId(l.endHead, c)})"` : ""}${l.startHead !== "none" ? ` marker-start="url(#${markerId(l.startHead, c)})"` : ""}/>`;
      if (l.label) out += `<rect x="${mx - l.label.length * 3.6 - 6}" y="${my - 11}" width="${l.label.length * 7.2 + 12}" height="22" rx="6" fill="#fbfbfd"/>` + lines(l.label, mx, my + 4, 13, "middle", "#343a40");
    };
    doc.links.filter((l) => l.z === "back").forEach(drawLink);
    const nested = (n) => {                                                          // the diagram a block shows, scaled into it
      const d = isOpen(n) && target(n.embed); if (!d) return;
      const at = enterEmbed(n, d);
      try { out += `<g transform="${at.transform}">`; body(); out += "</g>"; } finally { at.leave(); }
    };
    shownNodes().filter((n) => n.type !== "frame").forEach((n) => { drawBlock(n); nested(n); });
    function drawBlock(n) {
      if (n.type === "image") { out += `<image x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}" href="${esc(n.src)}" preserveAspectRatio="none"/>`; return; }
      if (n.type === "text") {
        const DT = domNode(n.id); if (DT && DT.blocks.length) { out += domSvg(DT); return; }
        const ta = alignOf(n), fs = n.size || 16, cnt = (n.label || "Text").split("\n").length, tw = ta.h === "left" ? n.x : ta.h === "right" ? n.x + n.w : n.x + n.w / 2;
        const ty = (ta.v === "top" ? n.y : ta.v === "bottom" ? n.y + n.h - cnt * fs * 1.25 : n.y + (n.h - cnt * fs * 1.25) / 2) + fs;
        out += lines(n.label || "Text", tw, ty, fs, anchorOf[ta.h], "#1e1e1e"); return;
      }
      const isUnit = n.type === "unit", stroke = isUnit ? kindColor(n.kind).stroke : n.stroke || "#1e1e1e", fill = n.fill || "#ffffff";
      out += !isUnit && n.type === "rect" ? shapeEl(n, fill === "transparent" ? "none" : fill, stroke) : `<rect x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}" rx="10" fill="${fillPaint(n, stroke, fill === "transparent" ? "none" : fill)}" fill-opacity="${fillOp(n)}" stroke="${stroke}" stroke-width="2"/>`;
      const D = domNode(n.id);
      if (D && D.blocks.length) {                                                    // the text exactly as the canvas lays it out
        const u0 = unitOf(n), lg = n.type === "custom" ? iconData(n) : u0 && u0.logo ? logos.get(u0.logo) : null;
        if (lg && D.logo) out += `<image x="${D.logo.x}" y="${D.logo.y}" width="${D.logo.w}" height="${D.logo.h}" href="${esc(lg.dataURL)}"/>`;
        out += domSvg(D); return;
      }
      if (isUnit || n.type === "custom" || (n.type === "rect" && n.kind)) {
        const u = unitOf(n), logo = n.type === "custom" ? iconData(n) : u && u.logo ? logos.get(u.logo) : null, L = unitLayout(n, u, !!logo);
        const ax = L.align === "left" ? L.tx : L.align === "right" ? L.tx + L.bw : L.tx + L.bw / 2, an = anchorOf[L.align];
        if (logo) out += `<image x="${L.logoX}" y="${L.logoY}" width="${L.logo}" height="${L.logo}" href="${esc(logo.dataURL)}"/>`;
        out += lines(L.title, ax, L.titleY + 13, 15, an, "#1e1e1e", 700) + (captionOf(n) ? lines(captionOf(n).toUpperCase(), ax, L.kindY + 9, 10, an, stroke, 700) : "");
        if (L.desc) out += lines(L.desc, ax, L.descY + 9, 11, an, "#495057");
      } else if (n.label) {
        const R = rawLayout(n), ax = R.textAlign === "left" ? R.x : R.textAlign === "right" ? R.x + R.t.width : R.x + R.t.width / 2;
        out += lines(R.label, ax, R.y + R.fs, R.fs, anchorOf[R.textAlign], "#1e1e1e");
      }
    }
        doc.links.filter((l) => l.z !== "back").forEach(drawLink);
    doc.links.forEach((l) => {                                                      // the step badges come last: nothing hides them
      if (wfilter && !wfOf(l, wfilter) || !linkShown(l)) return;
      const g = linkGeom(l), bl = badgeList(l); if (g && bl.length) out += badgeSvg(g, bl, l, false);
    });
    };
    body();
    return out + "</svg>";
  }

  // ---------------------------------------------------------------- start
  window.addEventListener("beforeunload", autosaveNow);
  renderPalette(); applyPanels(); renderShapes(); setPtab(ptab);
  let start = null, saved = null;
  if (!RO) try { start = JSON.parse(localStorage.getItem("bb.autosave") || "null"); saved = JSON.parse(localStorage.getItem("bb.tabs") || "null"); } catch { start = null; }
  // each saved diagram is tried alone: one that cannot be drawn is set aside, the others are restored
  const drawable = (d) => {
    try { tabs = []; activeTab = null; load(JSON.parse(JSON.stringify(d))); return true; } catch (error) {
      console.error("builder: cannot restore a diagram", error);
      try { localStorage.setItem("bb.autosave.broken." + uid(), JSON.stringify(d)); } catch { /* storage unavailable */ }
      return false;
    }
  };
  const docs = saved && Array.isArray(saved.docs) ? saved.docs.filter((d) => d && d.format && drawable(d)) : [];
  const last = !docs.length && start && start.format && drawable(start) ? start : null;
  tabs = []; activeTab = null;
  if (docs.length) {
    tabs = docs.map((d) => ({ id: uid(), doc: d }));
    const ai = Math.max(0, docs.findIndex((d) => start && d.name === start.name)); activeTab = tabs[ai].id;
    load(JSON.parse(JSON.stringify(tabs[ai].doc)));
    tabs.forEach((t, i) => { if (i !== ai) t.doc = { ...blank(t.doc.name), ...t.doc, groups: t.doc.groups || [] }; });
  } else load(last || blank());
  render();
  if (RO) { const op = document.getElementById("bb-embed-open"); if (op && SRC) { op.href = location.pathname + "?open=" + encodeURIComponent(SRC); op.hidden = false; } }
  function tellHeight() {                                                           // the height at which the whole diagram fits the width of the frame, for the page that embeds the viewer
    const b = bbox(); if (!b || window.parent === window) return;
    const r = svg.getBoundingClientRect(), ins = insets(), k = clamp((r.width - 40) / (b.x1 - b.x0), 0.1, 1.5);
    const need = Math.ceil((b.y1 - b.y0) * k + ins.top + ins.bottom + 24);
    try { window.parent.postMessage({ type: "bb-embed-height", src: SRC, height: need }, location.origin); } catch { /* ignore */ }
  }
  if (RO) { let rt = 0; window.addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(() => { if (doc.nodes.length) fit(); }, 120); }); }
  if (SRC) {                                                                         // a diagram of the site: shown (viewer) or opened in a tab of the editor
    fetch(new URL(SRC, location.href)).then((r) => { if (!r.ok) throw new Error(String(r.status)); return r.json(); }).then((o) => {
      const d = o && (o.format === "jarvis-architecture-builder" ? o : o.jarvisArchitectureBuilder);
      if (!d || !Array.isArray(d.nodes)) throw new Error("not a builder diagram");
      const dd = JSON.parse(JSON.stringify(d)); delete dd.view;
      if (RO) { load(dd); requestAnimationFrame(() => requestAnimationFrame(() => { fit(); tellHeight(); })); return; }
      const same = tabs.find((t) => t.doc && t.doc.name === dd.name && (t.doc.nodes || []).length === dd.nodes.length);
      if (same) switchTab(same.id); else addTab(dd);
      try { history.replaceState(null, "", location.pathname); } catch { /* ignore */ }
      flash(`Opened ${dd.name}`);
    }).catch(() => { const h = $("#bb-hint"); if (h) { h.hidden = false; h.textContent = "The diagram could not be loaded"; } });
  }
  window.__bb = { get layersEnabled() { return LAYERS; }, get doc() { return doc; }, toExcalidraw, toSvg, addUnit: (k, x, y) => { const n = addUnit(k, x, y); changed(); return n; }, createLink, load, save, fit, undo, redo, rasterize, startPlayer, stopPlayer, playGo, get player() { return player; }, addTab, switchTab, closeTab, get tabs() { return tabs; } };
})();
