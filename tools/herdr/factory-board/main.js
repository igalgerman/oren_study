// factory board herdr-app view (#1119, #1233, #3404, #3954): read-only. Reads the local board.json (the watchdog writes it) when it changes (file watch on its own small folder, #3398) and every 20 s as a fallback.
// board.js layout() decides WHAT is shown (its `panel` = the approved mockup, section by section); this file only draws it, in the mockup's colours and sizes. Nothing here runs, fetches or raises anything;
// a click opens a section or a row, jumps to a section, opens an https address in the browser (#1233) or copies a to-do command to the clipboard.
// BOARD is the board.json path; install.sh replaces the placeholder (C:/... form on Windows). Unreplaced = file absent = '? No board data'.
// Namespace imports: a name that herdr-app does not export is undefined (and its part degrades) instead of failing the whole module.
import * as kit from "gpui-kit";
import * as base from "gpui-base";
import * as H from "herdr";
import { layout, visual, clip, wrapPx, textPx, tipText, isTipCached } from "./board.js";
const BOARD = "__BOARD_JSON__";
const IS_PREVIEW = /[\\/]panel-preview[\\/]/.test(BOARD);   // #4055: the preview reads its own folder; its stale view says how to restart it
const BOARD_DIR = BOARD.replace(/[\\/][^\\/]*$/, "");   // the folder that holds only board.json (#3398)
const UI_KEY = "factory-board.ui";
const { View, div } = kit;
// #3591: herdr stops a render script that runs too long ("interrupted"). So every section is its own view (its own render pass), and a pass computes a NEW hover only inside TIP_MS.
const TIP_MS = 30, TIP_MIN = 12, WARM_MS = 30;
const DEFAULT_W = 590;   // the panel's width until herdr says it (on_size_change)

// the mockup's colours (reports/3954-panel-mockup.html :root)
const C = { panel: "#15181e", card: "#1c2028", raise: "#262b35", line: "#2b313c", text: "#e8eaef", mute: "#a3aab7", dim: "#6f7684", run: "#86b3ee", done: "#93cf8a", need: "#ecc36b", bad: "#f28b8f", live: "#c4a5f2",
  ink: "#1b1608", inkBad: "#1d0c0d", code: "#0f1216", clear: "#00000000" };
const hex2 = (n) => Math.round(n).toString(16).padStart(2, "0");
const alpha = (c, pct) => c + hex2(pct * 2.55);
const mix = (a, b, pct) => "#" + [1, 3, 5].map((i) => hex2(parseInt(a.slice(i, i + 2), 16) * pct / 100 + parseInt(b.slice(i, i + 2), 16) * (100 - pct) / 100)).join("");
const COL = { text: C.text, mute: C.mute, dim: C.dim, run: C.run, done: C.done, ok: C.done, need: C.need, bad: C.bad, stuck: C.bad, live: C.live, quiet: C.mute, unknown: C.mute, plain: C.text };
const col = (tone) => COL[tone] || C.text;

// Style calls: ['method', ...args]. A method the API does not have is skipped (the panel is plainer, never blank).
const S = (el, ...calls) => { for (const [m, ...a] of calls) if (el && typeof el[m] === "function") el = el[m](...a); return el; };
const hflex = () => (typeof base.h_flex === "function" ? base.h_flex() : S(div(), ["flex"], ["flex_row"]));
const vflex = () => (typeof base.v_flex === "function" ? base.v_flex() : S(div(), ["flex"], ["flex_col"]));
const hrow = () => S(hflex(), ["flex_row_reverse"]);   // #3474: right to left: the first child sits on the right
const grow = (el) => S(el, ["flex_1"], ["min_w", 0]);
const kids = (list) => list.filter(Boolean).map((k) => ["child", k]);
// owner 21 Dec: real icons. A provider = herdr's own program icon (full colour, image()); where a worker runs = this mod's own one-colour icon (svg(), tinted). No icon API or no file = no icon, the words stay.
const img = (p, n) => { const f = kit.image || base.image; return p && typeof f === "function" ? S(f(p), ["w", n], ["h", n], ["flex_none"]) : null; };
const ico = (p, n, c) => { const f = kit.svg || base.svg; return p && typeof f === "function" ? S(f(p), ["size", n], ["flex_none"], ["text_color", c]) : null; };
const PLACE = { cloud: ["mods/factory-board/icon-cloud.svg", "בענן"], local: ["mods/factory-board/icon-local.svg", "במחשב"] };
const col_ = (calls, ...list) => S(vflex(), ...calls, ...kids(list));
const row_ = (calls, ...list) => S(hrow(), ...calls, ...kids(list));
const LINE = 1.45;
// the mockup's hatching (unmeasured time, the untagged row): a background colour cannot be a pattern here, so the stripes are painted over the box
const hatch = (el, color, width, gap) => {
  const P = kit.PathBuilder || base.PathBuilder, B = kit.Background || base.Background, win = globalThis.window;
  if (!P || !B || !win || typeof win.paint_path !== "function") return S(el, ["bg", color]);
  const rect = P.fill().move_to("0%", "0%").line_to("100%", "0%").line_to("100%", "100%").line_to("0%", "100%").close().build();
  return S(el, ["relative"], ["overflow_hidden"], ["child", S(win.paint_path(rect, B.pattern_slash(color, width, gap)), ["absolute"], ["top", 0], ["left", 0], ["size_full"])]);
};

// OWNER holds the state; each part only asks it to draw itself
let OWNER = null;
class BoardPart extends View {
  init(props) { this.name = props && props.name; }
  update() {}   // set_props from the owner only asks for a new render
  render() { return OWNER ? OWNER.draw(this.name) : div(); }
}
const ROWS_MAX = 26, TODO_CHUNK = 4, TODO_CHUNKS = 8, AREAS_MAX = 14;
const PARTS = ["head", "tiles", "fold-server", "tasks", "fold-tasks", "workers", "needs", ...Array.from({ length: TODO_CHUNKS }, (_, i) => "todo" + i), "fold-health", "fold-budget", "dayhead",
  ...Array.from({ length: ROWS_MAX }, (_, i) => "row" + i), "thead", ...Array.from({ length: AREAS_MAX }, (_, i) => "tr" + i), "tfoot", "foot"];

export default class FactoryBoard extends View {
  init(_props, cx) {
    this.cx = cx;
    this.board = null;
    this.ui = { open: {}, hidden: {} };
    this.menu = false;
    this.dialog = null;   // #3409: the question whose card dialog is open (not saved)
    this.hours = {};      // #3954: the timeline rows the reader opened or closed (not saved)
    this.area = null;     // #3957: the table row that is open (not saved)
    this.sub = null;
    this.width = DEFAULT_W;
    this.copied = null;
    this.state = 0; this.v = 0; this.order = [];
    this.stuck = {}; this.light = {};
    OWNER = this;
    const SH = base.ScrollHandle || kit.ScrollHandle;
    try { this.scroll = SH ? SH.new() : null; } catch { this.scroll = null; }
    // a host without nested views (the tests) gets everything in one view
    this.parts = typeof cx.new === "function" ? Object.fromEntries(PARTS.map((name) => [name, cx.new(BoardPart, { name })])) : null;
    try {   // the open / hidden sections are remembered by herdr (UI state, not a file write)
      Promise.resolve(typeof H.shared === "function" ? H.shared(UI_KEY) : null).then((v) => {
        if (v && typeof v === "object") { this.ui = { open: v.open || {}, hidden: v.hidden || {} }; this.changed(); }
      }).catch(() => {});
    } catch { /* kept in memory */ }
    cx.timer.every(20000, (cx) => this.refresh(cx));   // fallback; the file watch below wakes it at once
    this.watch(cx);
    this.refresh(cx);
  }
  // #3470: herdr.d.ts: watchFolder(path) returns a promise that resolves on the next change, so it is awaited in a loop
  watch(cx) {
    if (typeof H.watchFolder !== "function") return;
    cx.spawn(async (cx) => {
      for (;;) {
        try { await H.watchFolder(BOARD_DIR); } catch { return; }   // the 20 s timer still runs
        this.refresh(cx);
      }
    });
  }
  uiNow() { return { ...this.ui, preview: IS_PREVIEW, dialog: this.dialog, hours: this.hours, area: this.area, sub: this.sub }; }
  refresh(cx) {
    cx.spawn(async (cx) => {
      let b = null;
      try { b = JSON.parse(await H.readTextFile(BOARD)); } catch { b = null; }
      // #3591: herdr stops a script that runs ~100 ms without giving control back, render() included: everything heavy happens HERE, in slices with an await between
      try { const L = b ? layout(b, Date.now() / 1000, this.uiNow()) : null; await this.warm(L); this.cache = L ? { board: b, state: this.state, L } : null; } catch { this.cache = null; }
      this.board = b; this.light = {}; this.stuck = {};
      this.redraw();
    });
  }
  async warm(L) {   // slices of at most WARM_MS, an await between them: the display form of every text of the drawn panel
    const strs = [], walk = (o, k) => { if (typeof o === "string") strs.push([o, k === "hover"]); else if (o && typeof o === "object") for (const k in o) walk(o[k], k); };
    walk(L && { panel: L.panel, dialog: L.dialog, header: L.header });
    for (let i = 0; i < strs.length;) { const c0 = Date.now(); while (i < strs.length && Date.now() - c0 < WARM_MS) { const [s, hover] = strs[i++]; if (hover) tipText(s, 48); else visual(s); } await Promise.resolve(); }
  }
  changed() { this.state++; this.redraw(); }
  redraw() {
    this.cx.notify();
    if (this.parts) { this.v++; for (const name of PARTS) this.redrawPart(name); }
  }
  redrawPart(name) { try { this.parts[name].set_props({ name, v: this.v }); } catch { /* the part keeps its last drawing */ } }
  layoutNow() {
    const c = this.cache;
    if (c && c.board === this.board && c.state === this.state) return c.L;
    let L;
    try { L = layout(this.board, Date.now() / 1000, this.uiNow()); }
    catch (e) {   // #4055: a board the layout cannot read must say so, never leave the panel black
      L = { header: { title: "המפעל" }, sections: [], view: "error", headline: { text: "אי אפשר לצייר את הלוח", tone: "bad" }, footer: { text: String((e && e.message) || e), tone: "mute" }, dialog: null, panel: null };
    }
    this.cache = { board: this.board, state: this.state, L };
    return L;
  }
  save() {
    try { if (typeof H.setShared === "function") H.setShared(UI_KEY, { open: this.ui.open, hidden: this.ui.hidden }); } catch { /* kept in memory */ }
    this.changed();
  }
  toggle(id, isOpen) { this.ui.open = { ...this.ui.open, [id]: !isOpen }; this.save(); }
  toggleSection(id) { this.ui.hidden = { ...this.ui.hidden, [id]: !this.ui.hidden[id] }; this.save(); }
  openDialog(i) { this.dialog = i; this.changed(); }
  openArea(key, isOpen) { this.area = isOpen ? null : key; this.sub = null; this.changed(); }
  openSub(id, isOpen) { this.sub = isOpen ? null : id; this.changed(); }
  openHour(key, isOpen) { this.hours = { ...this.hours, [key]: !isOpen }; this.changed(); }
  copy(cmd, cx) { try { (cx || this.cx).write_to_clipboard(cmd); this.copied = cmd; this.changed(); } catch { /* the command stays on screen */ } }
  // bring a section to the TOP of the panel (the mockup's behaviour): herdr only reveals a child with the smallest scroll, so first go to the end, then back up to it
  jump(name) {
    const i = this.order.indexOf(name);
    if (i < 0 || !this.scroll) return;
    const go = (n) => { try { this.scroll.scroll_to_item(n); } catch { /* no scrolling here */ } this.cx.notify(); };
    go(this.order.length - 1);
    if (this.cx.timer && typeof this.cx.timer.after === "function") this.cx.timer.after(60, () => go(i)); else go(i);
  }
  jumpTo(to) {
    const fold = ["health", "tasks", "budget"].includes(to);
    if (fold) { this.ui.open = { ...this.ui.open, [to]: true }; this.save(); this.order = this.sections(this.layoutNow()); }
    this.jump(fold && to !== "tasks" ? "fold-" + to : to === "day" ? "dayhead" : to);
  }
  jumpHour(ts) {
    const L = this.layoutNow(), rows = L.panel ? L.panel.day.rows : [];
    const i = rows.findIndex((r) => r.hours.includes(ts));
    if (i < 0) return;
    this.hours = { ...this.hours, [rows[i].key]: true }; this.changed(); this.jump("row" + Math.max(0, i - 2));   // two rows above it, so the hour sits mid-screen
  }

  // #4055: the panel is never black: a layout (layoutNow) or a drawing that throws shows ONE plain line that says so
  render() {
    try { return this.draw(null); } catch (e) { return this.failed(e); }
  }
  failed(e) {
    try {
      return col_([["size_full"], ["bg", C.panel], ["p", 14], ["gap", 6], ["text_color", C.text]], S(div(), ["text_size", 19], ["text_right"], ["font_bold"], ["child", visual("אי אפשר לצייר את הלוח")]),
        S(div(), ["text_size", 13], ["text_color", C.mute], ["child", String((e && e.message) || e).slice(0, 200)]));
    } catch { return S(div(), ["child", visual("אי אפשר לצייר את הלוח")]); }
  }

  // the sections of this board, top to bottom (the children of the scroll area, so a jump can reach each)
  sections(L) {
    const P = L.panel;
    if (!P) return ["head", "foot", "fold-server"];
    const todos = Math.min(TODO_CHUNKS, Math.ceil(P.needs.todo.length / TODO_CHUNK));
    return ["head", "tiles", ...(P.server ? ["fold-server"] : []), "tasks", ...(P.tasks.open ? ["fold-tasks"] : []), "workers", "needs", ...Array.from({ length: todos }, (_, i) => "todo" + i), "fold-health", "fold-budget", "dayhead",
      ...P.day.rows.slice(0, ROWS_MAX).map((_, i) => "row" + i), "thead", ...P.table.rows.slice(0, AREAS_MAX).map((_, i) => "tr" + i), "tfoot"];
  }

  // name = null: the panel itself; else one section of PARTS
  draw(name) {
    if (name === null) {
      const L = this.layoutNow();
      const D = L.dialog;
      if (!D && this.dialog != null) this.dialog = null;   // the card is gone (answered, or the list shrank): back to the panel, and it does not come back by itself
      this.order = this.sections(L);
      const body = (D ? [this.part("dialog", L)] : this.order.map((n) => (this.parts ? this.parts[n] : this.part(n, L)))).map((el) => S(div(), ["w_full"], ["flex_none"], ["child", el]));   // each section keeps its own height
      const zoom = () => { try { const z = typeof H.settings === "function" ? H.settings().zoom : 0; return z > 0 ? z : 1.3; } catch { return 1.3; } };
      const scroll = S(vflex(), ["id", "factory-scroll"], ...(this.scroll ? [["track_scroll", this.scroll]] : []), ["flex_1"], ["min_h", 0], ["w_full"], ["overflow_y_scrollbar"], ...kids(body));
      return S(vflex(), ["id", "factory-root"], ["size_full"], ["bg", C.panel], ["text_color", C.text], ["text_size", 14], ["font_family", "Segoe UI"],
        ["on_size_change", (size) => { const w = size && size.width / zoom(); if (w > 200 && Math.abs(w - this.width) > 8) { this.width = w; this.redraw(); } }], ["child", scroll]);
    }
    return this.part(name, this.layoutNow()) || div();
  }

  part(name, L) {
    // #3591: a render that never finished (the host stopped it) leaves `stuck` set: that section is then drawn without hovers until the next board read
    if (this.stuck[name]) this.light[name] = true;
    this.stuck[name] = true;
    let el;
    try { el = this.build(name, L, !!this.light[name]); } catch (e) { el = this.failed(e); }   // #4055: a section that throws says so, the rest of the panel stays
    this.stuck[name] = false;
    return el;
  }

  build(name, L, lite) {
    const P = L.panel, W = this.width, inner = Math.max(240, W - 28);
    const t0 = Date.now(); let fresh = 0, later = false;
    const tip = (el, s) => {
      if (!s || lite) return el;
      if (!isTipCached(s) && ++fresh > TIP_MIN && Date.now() - t0 > TIP_MS) { later = true; return el; }
      return S(el, ["tooltip", tipText(s, 48)]);
    };
    const done = (el) => { if (later) this.cx.spawn(async (cx) => { if (this.parts && this.parts[name]) this.redrawPart(name); else cx.notify(); }); return el; };
    // one line of text, already broken: drawn right to left
    const line = (s, o) => S(div(), ["text_color", o.c || C.text], ["text_size", o.s], ["line_height", o.lh || LINE], ["whitespace_nowrap"], ...(o.bold ? [["font_bold"], ["font_semibold"]] : []), ...(o.mid ? [["font_medium"]] : []),
      ...(o.center ? [["text_center"]] : o.left ? [] : [["text_right"]]), ["child", visual(s)]);
    // a text wider than its place is broken into lines here (on the logical text), so the right-to-left order holds
    const T = (s, o = {}) => {
      o = { s: 14, ...o };
      const parts = o.w ? wrapPx(clip(s), o.w, o.s, o.bold || o.mid) : [clip(s)];   // #3561: cut before the lines are made
      return parts.length === 1 ? line(parts[0], o) : S(vflex(), ["w_full"], ["wrapped"], ...kids(parts.map((x) => line(x, o))));
    };
    // a paragraph of differently styled pieces
    const rich = (segs, w, size = 14) => {
      const lines = [[]]; let used = 0;
      for (const g of segs.filter((x) => x && x.t)) for (const word of clip(g.t).split(/\s+/).filter(Boolean)) {
        const len = textPx(word, g.s || size, g.bold || g.mid), space = Math.round(size * 0.27);
        if (used && used + space + len > w) { lines.push([]); used = 0; }
        const cur = lines[lines.length - 1], last = cur[cur.length - 1];
        if (last && last.g === g) last.words.push(word); else cur.push({ g, words: [word] });
        used += (used ? space : 0) + len;
      }
      const one = (runs) => S(hrow(), ["w_full"], ["items_baseline"], ["gap", Math.round(size * 0.27)], ...kids(runs.map(({ g, words }) => S(div(), ["flex_none"], ["text_color", g.c || C.text], ["text_size", g.s || size], ["line_height", LINE],
        ["whitespace_nowrap"], ...(g.bold ? [["font_bold"], ["font_semibold"]] : []), ...(g.mid ? [["font_medium"]] : []), ["child", visual(words.join(" "))]))));
      return lines.length === 1 ? one(lines[0]) : S(vflex(), ["w_full"], ["wrapped"], ...kids(lines.map(one)));
    };
    // "text ↗": the arrow is drawn in the symbol font (the text font has none)
    const out = (label, o) => S(hrow(), ["flex_none"], ["items_center"], ["gap", 4], ["child", T(label, o)], ["child", S(div(), ["font_family", "Segoe UI Symbol"], ["text_size", o.s], ["text_color", o.c || C.text], ["child", "↗"])]);
    const clickable = (el, id, fn) => S(el, ["id", id], ["cursor_pointer"], ["on_click", fn]);
    const Link = kit.Link || base.Link;
    // a link opens an https address in the browser; no Link API or no address = the element as it is
    const linked = (el, url, id, full = true) => (url && Link && typeof Link.new === "function"
      ? S(Link.new("factory-link-" + name + "-" + id), ["href", url], ...(full ? [["w_full"]] : []), ["child", el]) : el);
    const sq = (kind, size = 11) => {
      const r = size > 20 ? 6 : 3, box = [["flex_none"], ["w", size], ["h", size], ["rounded", r]];
      if (kind === "miss") return S(div(), ...box, ["border_2"], ["border_color", C.bad], ["bg", alpha(C.bad, 16)]);
      if (kind === "empty") return S(div(), ...box, ["border_1"], ["border_color", C.dim], ["bg", C.card]);   // #4457: what an empty part of a strip box looks like
      if (kind === "gap") return hatch(S(div(), ...box, ["border_1"], ["border_color", C.dim]), C.dim, 2, 2.5);
      return S(div(), ...box, ["bg", kind === "badfill" ? C.bad : col(kind)]);
    };
    const PILL = { run: [C.run, alpha(C.run, 16)], bad: [C.bad, alpha(C.bad, 16)], quiet: [C.mute, C.raise], mute: [C.mute, C.raise], ok: [C.done, alpha(C.done, 14)], need: [C.need, alpha(C.need, 16)] };
    const pill = (p, h = 22, size = 12) => { const [fg, bg] = PILL[p.tone] || PILL.quiet; return S(div(), ["flex"], ["flex_none"], ["items_center"], ["h", h], ["px", 10], ["rounded", h / 2], ["bg", bg], ["text_color", fg], ["text_size", size], ["font_bold"], ["font_semibold"], ["whitespace_nowrap"], ["child", visual(p.text)]); };
    const chip = (c, maxW) => { const [fg, bg] = c.tone === "bad" ? [C.bad, alpha(C.bad, 14)] : c.tone === "ok" ? [C.done, alpha(C.done, 13)] : [C.mute, C.raise];
      return S(div(), ["flex_none"], ["px", 7], ["py", 1], ["rounded", 6], ["bg", bg], ["child", T(c.t, { s: 11.5, c: fg, w: maxW })]); };
    const chips = (list, maxW) => (list && list.length ? S(hrow(), ["w_full"], ["flex_wrap"], ["gap", 4], ["mt", 4], ...kids(list.map((c) => chip(c, maxW)))) : null);
    const legend = (items, note) => S(hrow(), ["w_full"], ["flex_wrap"], ["gap_x", 14], ["gap_y", 4], ["items_center"], ...kids([...items.map((x) => row_([["items_center"], ["gap", 5]], sq(x.sq), S(div(), ["child", T(x.t, { s: 12, c: C.mute })]))),
      note ? S(div(), ["w_full"], ["child", T(note, { s: 12, c: C.dim, w: inner - 24 })]) : null]));
    const section = (calls, ...list) => col_([["w_full"], ["px", 14], ["py", 16], ["gap", 12], ["border_b_1"], ["border_color", C.line], ...calls], ...list);
    const h2 = (s) => T(s, { s: 15, bold: true });
    const chev = (open) => S(div(), ["flex_none"], ["w", 10], ["text_color", C.dim], ["text_size", 15], ["child", open ? "⌄" : "‹"]);

    // ---- the header, the menu, the stale / missing message and the dialog
    if (name === "head") {
      const fresh_ = P ? P.head.fresh : "";
      const menuBtn = clickable(S(div(), ["flex_none"], ["px", 6], ["rounded", 8], ["text_color", C.dim], ["text_size", 18], ["child", "⋯"]), "factory-menu", () => { this.menu = !this.menu; this.changed(); });
      const bar = row_([["w_full"], ["px", 14], ["py", 10], ["gap", 10], ["items_center"], ["justify_between"], ["border_b_1"], ["border_color", C.line]],
        S(div(), ["flex_none"], ["child", T(L.header.title, { s: 14, bold: true })]), grow(S(div(), ["child", T(fresh_, { s: 12.5, c: C.mute, w: inner - 90, center: true })])), menuBtn);
      const menu = this.menu ? col_([["w_full"], ["p", 8], ["gap", 2], ["bg", C.card], ["border_b_1"], ["border_color", C.line]], T("להציג", { s: 13, c: C.mute, bold: true }),
        ...L.sections.map((s) => clickable(row_([["gap", 8], ["py", 4]], S(div(), ["w", 14], ["child", s.mark || " "]), T(s.title, { s: 13.5, c: s.shown ? C.text : C.dim })), "section-" + s.id, () => this.toggleSection(s.id)))) : null;
      return done(col_([["w_full"]], bar, menu));
    }
    if (name === "foot") return done(col_([["w_full"], ["px", 14], ["py", 16], ["gap", 8]], L.headline ? T(L.headline.text, { s: 19, bold: true, c: col(L.headline.tone), w: inner }) : null, L.footer ? T(L.footer.text, { s: 13, c: col(L.footer.tone), w: inner }) : null));
    if (name === "dialog") {
      const D = L.dialog;
      if (!D) return null;
      const box = (b) => col_([["w_full"], ["p", 8], ["gap", 2], ["rounded", 10], ["bg", C.card]], T(b.label, { s: 12, c: C.mute, bold: true }), T(b.text, { s: 13, w: inner - 16 }));
      const optBtn = (o) => linked(row_([["w_full"], ["items_center"], ["gap", 8], ["p", 8], ["rounded", 10], ["bg", C.card]], T(String(o.n), { s: 12.5, c: C.mute }), grow(S(div(), ["child", T(o.text, { s: 13.5, w: inner - 50 })]))), o.url, "opt" + o.n);
      const nav = (txt, to, id) => (to == null ? S(div(), ["child", T(txt, { s: 13, c: C.dim })]) : clickable(S(div(), ["child", T(txt, { s: 13, c: C.run })]), id, () => this.openDialog(to)));
      const flat = (s, o) => S(div(), ["flex_none"], ["child", T(s, o)]);
      return done(tip(col_([["w_full"], ["p", 14], ["gap", 8]],
        row_([["w_full"], ["items_center"], ["gap", 8]], flat(D.kind, { s: 12.5, c: C.need, bold: true }), grow(S(div(), ["child", T(D.waits, { s: 12.5, c: C.mute })])), flat(D.position, { s: 12.5, c: C.mute }), clickable(flat(D.closeText, { s: 13, c: C.run }), "dialog-close", () => { this.dialog = null; this.changed(); })),
        T(D.title, { s: 16, bold: true, w: inner }), ...D.details.map((d) => T(d, { s: 13, c: C.mute, w: inner })), box(D.recommended), box(D.why), box(D.whyYou), box(D.blocks), ...D.options.map(optBtn), T(D.notice, { s: 12, c: C.mute, w: inner }),
        row_([["w_full"], ["items_center"], ["justify_between"], ["gap", 8]], nav(D.prevText, D.prev, "dialog-prev"), linked(flat(D.other.text, { s: 13, c: C.run }), D.other.url, "other", false), linked(flat(D.detailsLink.text, { s: 13, c: C.run }), D.detailsLink.url, "details", false), nav(D.nextText, D.next, "dialog-next"))), D.hover));
    }
    // #5665: the SERVER section, drawn also when the rest of the board is stale or the server does not answer
    if (name === "fold-server") {
      const f = P ? P.server : L.server;
      if (!f) return null;
      const head = clickable(row_([["w_full"], ["items_center"], ["gap", 10], ["py", 10]], S(div(), ["flex_none"], ["child", T(f.title, { s: 13.5, bold: true })]),
        grow(S(div(), ["child", rich(f.summary.map((s) => ({ t: s.t, c: col(s.tone), s: 12.5 })), inner - 90, 12.5)])), chev(f.open)), "fold-server", () => this.toggle("server", f.open));
      const entry = (title, small, x) => row_([["w_full"], ["items_start"], ["gap", 8], ["py", 3], ["border_t_1"], ["border_color", C.line]], pill(x.pill),
        grow(col_([["w_full"]], rich([{ t: title }, { t: small, c: C.mute, s: 12.5 }], inner - 80, 13), T(x.seen, { s: 11.5, c: x.red ? C.bad : C.dim, w: inner - 80 }))));
      const body = f.open ? [...f.rows.map((r) => entry(r.name, `· ${r.value}`, r)), S(div(), ["w_full"], ["mt", 6], ["child", T(f.tasksTitle, { s: 12, c: C.mute, bold: true })]),
        ...f.tasks.map((t, i) => linked(entry(t.title, `${t.ref} · ${t.where} · ${t.value}`, t), t.url, "task" + i))] : null;
      return done(col_([["w_full"], ["px", 14], ["border_b_1"], ["border_color", C.line]], head, body ? col_([["w_full"], ["pb", 12]], ...body) : null));
    }
    if (!P) return null;

    // ---- the six numbers
    if (name === "tiles") {
      const cols = W >= 528 ? 6 : 3, tw = Math.floor((inner - 6 * (cols - 1)) / cols);
      const tile = (x) => tip(clickable(col_([["w", tw], ["flex_none"], ["px", 7], ["py", 8], ["gap", 1], ["rounded", 10], ["bg", C.card], ["hover", (s) => S(s, ["bg", C.raise])], ["overflow_hidden"]],
        T(x.value, { s: String(x.value).length > 5 ? 16 : 22, bold: true, c: x.tone === "text" ? C.text : col(x.tone), lh: 1.15 }), T(x.label, { s: 12, bold: true, w: tw - 14, c: x.tone === "need" || x.tone === "bad" || x.tone === "stuck" ? col(x.tone) : C.text }), T(x.sub, { s: 11, c: C.mute, w: tw - 14, lh: 1.3 })), "tile-" + x.key, () => this.jumpTo(x.to)), x.hover);
      return done(row_([["w_full"], ["flex_wrap"], ["items_stretch"], ["gap", 6], ["px", 14], ["py", 12], ["border_b_1"], ["border_color", C.line]], ...P.tiles.map(tile)));
    }

    // ---- workers now
    if (name === "workers") {
      const K = P.workers;
      const hero = row_([["w_full"], ["items_center"], ["gap", 14]], S(div(), ["flex_none"], ["child", T(K.num, { s: 46, bold: true, lh: 1 })]),
        col_([["gap", 6], ["items_end"]], K.slots.run + K.slots.over + K.slots.miss ? row_([["gap", 6]], ...Array.from({ length: K.slots.run }, () => sq("run", 24)), ...Array.from({ length: K.slots.over }, () => sq("need", 24)), ...Array.from({ length: K.slots.miss }, () => sq("miss", 24))) : null, T(K.of, { s: 13.5, c: C.mute })),
        grow(div()), pill(K.pill, 26, 13));
      const card = (calls, ...list) => S(hrow(), ["w_full"], ["items_start"], ["gap", 10], ["rounded", 10], ["px", 11], ["py", 9], ...calls, ...kids(list));
      // #5061 + owner 21 Dec: under a running row's name: its provider (icon, model, effort) and where it runs (cloud / this PC icon); the week % is in the budget fold, not here
      const meta = (r) => {
        const pl = PLACE[r.place];
        if (!r.by && !pl) return null;
        return row_([["w_full"], ["items_center"], ["gap", 5], ["mt", 4]], r.by ? img(r.byIcon, 14) : null, r.by ? T(r.by, { s: 12, c: C.mute }) : null,
          r.by && pl ? S(div(), ["flex_none"], ["w", 1], ["h", 11], ["mx", 3], ["bg", C.line]) : null, pl ? tip(ico(pl[0], 13, C.mute) || T(pl[1], { s: 12, c: C.mute }), "רץ " + pl[1]) : null);   // owner 21 Dec: an icon needs no word (the word is the hover, or the fallback when there is no icon API)
      };
      const worker = (r, i) => linked(card([["bg", C.card]], S(div(), ["flex_none"], ["mt", 5], ["child", sq("run")]), grow(col_([["w_full"]], S(div(), ["child", rich([{ t: r.title, bold: true }, { t: r.ref, c: C.dim, s: 12 }], inner - 180)]), meta(r))), pill(r.pill)), r.url, "w" + i);
      const M = K.missing;
      const missing = M ? card([["bg", mix(C.bad, C.card, 8)], ["border_1"], ["border_color", alpha(C.bad, 35)]], S(div(), ["flex_none"], ["mt", 5], ["child", sq("miss")]),
        grow(col_([["w_full"]], rich([{ t: M.lead, bold: true, c: C.bad }, { t: M.text }], inner - 45), chips(M.chips, inner - 70)))) : null;
      const alarm = K.alarm ? tip(T(K.alarm.text, { s: 13, c: col(K.alarm.tone), w: inner }), K.alarm.hover) : null;   // #5061: only while a provider move / stuck lasts
      const why = K.why ? rich([{ t: K.why.q, bold: true }, { t: K.why.text, c: C.mute }], inner, 13) : null;
      const over = [K.over, K.outside].filter(Boolean).length ? T([K.over, K.outside].filter(Boolean).join(' '), { s: 13, c: C.mute, w: inner }) : null;
      // one column per hour, as in the mockup: missing on top, ran below; an hour not measured is hatched; the running hour has a white outline
      const column = (c) => {
        const piece = (n, bg) => S(div(), ["w_full"], ["flex_grow", n], ["flex_basis", 0], ["min_h", 0], ["bg", bg]);
        const hatched = (n) => hatch(S(div(), ["w_full"], ["flex_grow", n], ["flex_basis", 0], ["min_h", 0]), C.dim, 2, 2.5);
        // #4104: pieces by minutes: missing (red) on top, ran (blue), measured but empty (just the outline), not measured (hatched)
        const fill = [c.miss ? piece(c.miss, C.bad) : null, c.over ? piece(c.over, C.need) : null, c.run ? piece(c.run, C.run) : null, c.empty ? S(div(), ["w_full"], ["flex_grow", c.empty], ["flex_basis", 0], ["min_h", 0]) : null, c.hole ? hatched(c.hole) : null];
        const frame = c.now ? [["h", 32], ["my", -3], ["p", 1], ["border_2"], ["border_color", C.text], ["rounded", 5]] : [["h", 26], ["rounded", 3], ["border_1"], ["border_color", C.dim]];
        return tip(clickable(S(vflex(), ["flex_1"], ["min_w", 0], ["overflow_hidden"], ...frame, ...kids(fill)), "dc-" + c.ts, () => this.jumpHour(c.ts)), c.hover);
      };
      const today = col_([["w_full"], ["p", 11], ["gap", 8], ["rounded", 10], ["bg", C.card]],
        rich([{ t: K.today.lead, s: 13 }, { t: K.today.big, bold: true, c: C.bad, s: 16 }, { t: K.today.tail, c: C.mute, s: 13 }], inner - 22, 13),
        col_([["w_full"], ["gap", 2]], row_([["w_full"], ["gap", 2], ["items_center"]], ...K.strip.map(column)),
          row_([["w_full"]], ...K.ticks.map((x) => S(div(), ["flex_grow", x.span], ["flex_basis", 0], ["min_w", 0], ["child", T(x.t, { s: 11, c: x.now ? C.text : C.dim, bold: !!x.now, left: !!x.now })])))),
        legend(K.legend, K.note));
      return done(section([], h2(K.title), hero, K.rows.length ? col_([["w_full"], ["gap", 6]], ...K.rows.map(worker)) : null, K.waiting ? col_([["w_full"], ["gap", 6]], T(K.waiting.title, { s: 13, c: C.mute, bold: true }), ...K.waiting.rows.map((r, i) => worker(r, 100 + i))) : null, missing ? S(div(), ["mt", -6], ["w_full"], ["child", missing]) : null, alarm, why, over, today));
    }

    // ---- needs you (+ its to-do steps, a few per view)
    const N = P.needs, chunks = Math.min(TODO_CHUNKS, Math.ceil(N.todo.length / TODO_CHUNK));
    const actBtn = (label, leaves) => S(div(), ["flex"], ["flex_none"], ["items_center"], ["justify_center"], ["min_h", 32], ["px", 14], ["py", 4], ["rounded", 9], ["bg", C.need], ["text_color", C.ink], ["text_size", 13], ["font_bold"], ["whitespace_nowrap"], ["child", leaves ? out(label, { s: 13, c: C.ink, bold: true }) : visual(label)]);
    const item = (...list) => col_([["w_full"], ["px", 11], ["py", 10], ["gap", 6], ["rounded", 10], ["bg", C.card], ["border_r_3"], ["border_color", C.need]], ...list);
    const badge = (n, size, bg, fg) => S(div(), ["flex"], ["flex_none"], ["items_center"], ["justify_center"], ["min_w", size], ["h", size], ["px", size > 24 ? 8 : 4], ["rounded", size / 2], ["bg", bg], ["text_color", fg], ["text_size", size > 24 ? 17 : 12], ["font_bold"], ["child", String(n)]);
    const groupHead = (label, n, extra) => row_([["w_full"], ["items_center"], ["gap", 8]], S(div(), ["flex_none"], ["child", T(label, { s: 13, c: C.need, bold: true })]), badge(n, 20, alpha(C.need, 18), C.need), extra ? grow(S(div(), ["child", T(extra, { s: 12.5, c: C.dim, w: inner - 130 })])) : null);
    const todoItem = (x, i) => {
      const id = `${name}-${i}`;
      const facts = x.facts.map(([dt, dd]) => row_([["w_full"], ["items_start"], ["gap", 10]], S(div(), ["flex_none"], ["w", 68], ["child", T(dt, { s: 12.5, c: C.dim })]), grow(S(div(), ["child", T(dd, { s: 12.5, w: inner - 105 })]))));
      const code = x.cmd ? S(div(), ["px", 8], ["py", 4], ["rounded", 6], ["bg", C.code], ["border_1"], ["border_color", C.line], ["font_family", "Consolas"], ["text_size", 12], ["text_color", C.mute], ["child", x.cmd]) : null;
      const open = x.url ? linked(actBtn("פתח את הצעד", true), x.url, "todo-" + id, false) : null;
      const copy = x.cmd ? clickable(actBtn(this.copied === x.cmd ? "הועתק" : "העתק פקודה"), "copy-" + id, (_e, cx) => this.copy(x.cmd, cx)) : null;
      return tip(item(T(x.title, { s: 14, bold: true, w: inner - 30 }), col_([["w_full"], ["gap", 3]], ...facts), open || copy ? row_([["w_full"], ["flex_wrap"], ["items_center"], ["gap", 8], ["mt", 2]], copy, code, open) : null), x.age);
    };
    const laterBox = () => {
      if (!N.later.length) return null;
      const open = P.laterOpen;
      const head = clickable(row_([["w_full"], ["items_center"], ["gap", 8], ["px", 11], ["py", 9]], S(div(), ["flex_none"], ["child", T("אחר כך", { s: 13, c: C.mute, bold: true })]), badge(N.later.length, 20, C.raise, C.mute),
        grow(S(div(), ["child", T("לא נספר · עולה לבד כשמגיע הזמן", { s: 12.5, c: C.dim, w: inner - 130 })])), chev(open)), "fold-later", () => this.toggle("later", open));
      const li = (x, i) => linked(col_([["w_full"], ["py", 8], ["gap", 3], ["border_t_1"], ["border_color", C.line]], T(x.title, { s: 14, w: inner - 30 }),
        row_([["w_full"], ["items_start"], ["gap", 6]], chip({ t: x.chip }, 120), grow(S(div(), ["child", rich([{ t: x.dep, c: C.mute }, { t: x.ref, c: C.dim, s: 12 }, { t: x.when, c: C.mute }], inner - 36 - textPx(x.chip, 11.5) - 14, 12.5)])))), x.url, "later" + i);
      return col_([["w_full"], ["rounded", 10], ["border_1"], ["border_dashed"], ["border_color", C.line]], head, open ? col_([["w_full"], ["px", 11], ["pb", 6]], ...N.later.map(li)) : null,
        open ? col_([["w_full"], ["px", 11], ["pt", 8], ["pb", 10], ["border_t_1"], ["border_color", C.line]], T('כשהמיזוג, המשימה או התאריך מגיעים, הפריט עולה לבד ל"לעשות עכשיו" ונספר. פריט שלא ידוע למה הוא מחכה לא נשאר כאן.', { s: 12, c: C.dim, w: inner - 26 })) : null);
    };
    const needsEnd = (last) => [["w_full"], ["px", 14], ["gap", 6], ...(last ? [["pb", 16], ["border_b_1"], ["border_color", C.line]] : [])];
    if (name === "needs") {
      const head = row_([["w_full"], ["items_center"], ["gap", 8]], S(div(), ["flex_none"], ["child", h2(N.title)]), N.count == null ? null : badge(N.count, 30, C.need, C.ink),
        grow(S(div(), ["child", T(N.sub, { s: 12.5, c: C.mute, w: inner - 240 })])), N.oneByOne ? linked(S(div(), ["flex_none"], ["px", 10], ["py", 3], ["rounded", 8], ["border_1"], ["border_color", C.line], ["child", T(N.oneByOne.t, { s: 12.5, c: C.mute })]), N.oneByOne.url, "one", false) : null);
      const decide = (x, i) => {
        const open = () => this.openDialog(x.dialog);
        const text = col_([["w_full"], ["gap", 2]], rich([{ t: x.kind, c: C.need, mid: true }, { t: x.title, bold: true }], inner - 110), T(x.meta, { s: 12.5, c: C.mute, w: inner - 110 }));
        return S(hrow(), ["w_full"], ["items_center"], ["gap", 12], ["px", 11], ["py", 10], ["rounded", 10], ["bg", C.card], ["border_r_3"], ["border_color", C.need],
          ["child", grow(clickable(text, "needs-row-" + x.dialog, open))], ["child", clickable(actBtn(x.action), "needs-act-" + x.dialog, open)]);
      };
      return done(col_([...needsEnd(!chunks), ["pt", 16], ["gap", 12]], head, N.note ? T(N.note.t, { s: 13, c: col(N.note.tone) }) : null,
        N.decide.length ? col_([["w_full"], ["gap", 6]], groupHead("להחליט", N.decide.length), ...N.decide.map(decide)) : null,
        N.todo.length ? groupHead("לעשות עכשיו", N.todo.length, "צעדים שרק אתה יכול לעשות, ומשהו מחכה להם") : null,
        N.more ? T(N.more, { s: 12.5, c: C.mute }) : null, chunks ? null : laterBox()));
    }
    if (name.startsWith("todo")) {
      const i = Number(name.slice(4)), last = i === chunks - 1;
      return done(col_([...needsEnd(last), ["pt", 6]], ...N.todo.slice(i * TODO_CHUNK, (i + 1) * TODO_CHUNK).map(todoItem), last ? S(div(), ["w_full"], ["mt", 6], ["child", laterBox() || div()]) : null));
    }

    // ---- #6728: all open tasks: the total, then three lines that add up to it; the first opens "fold-tasks" under it
    if (name === "tasks") {
      const K = P.tasks;
      const line = (x) => {
        const el = row_([["w_full"], ["items_center"], ["gap", 8], ["py", 6]], sq(x.tone), grow(S(div(), ["child", rich([{ t: `${x.name}: ${x.n}`, bold: true, s: 15 }, { t: x.note ? `(${x.note})` : "", c: C.mute, s: 13 }], inner - 50, 15)])), x.key === "todo" && x.n ? chev(K.open) : null);
        return x.key === "todo" && x.n ? clickable(el, "tasks-todo", () => this.toggle("tasks", K.open)) : el;
      };
      return done(section([], row_([["w_full"], ["items_baseline"], ["gap", 10]], S(div(), ["flex_none"], ["child", h2(K.title)]), S(div(), ["flex_none"], ["child", T(K.n == null ? "אין נתוני משימות" : String(K.n), { s: K.n == null ? 13 : 22, bold: K.n != null })])),
        K.bar.length ? row_([["w_full"], ["h", 12], ["rounded", 6], ["overflow_hidden"]], ...K.bar.map((p) => S(div(), ["flex_grow", p.n], ["flex_basis", 0], ["h", 12], ["bg", col(p.tone)]))) : null,
        K.lines.length ? col_([["w_full"]], ...K.lines.map(line)) : null));
    }

    // ---- the folded lines: health, why tasks wait, budget
    if (name.startsWith("fold-")) {
      const f = P.folds.find((x) => "fold-" + x.id === name);
      if (f.id === "tasks" && !f.open) return null;
      const head = f.id === "tasks" ? null : clickable(row_([["w_full"], ["items_center"], ["gap", 10], ["py", 10]], S(div(), ["flex_none"], ["child", T(f.title, { s: 13.5, bold: true })]),
        grow(S(div(), ["child", rich(f.summary.map((s) => ({ t: s.t, c: col(s.tone), s: 12.5 })), inner - 130, 12.5)])), chev(f.open)), "fold-" + f.id, () => this.toggle(f.id, f.open));
      let body = null;
      const subTitle = (s) => S(div(), ["w_full"], ["mt", 6], ["child", T(s, { s: 12, c: C.mute, bold: true })]);
      // #5061 + owner 21 Dec: one row per provider: its icon, name, where it runs, a week bar, the % and one state word
      // the week bar, right to left: the used part, then a tick at the stop line (amber) and at the end line (red); an unknown week is hatched, its ticks still drawn
      const meter = (v, stop, end) => {
        const fill = v == null ? null : v >= (end ?? 101) ? C.bad : v >= (stop ?? 101) ? C.need : C.run;
        const cuts = [...new Set([v ?? 0, stop, end, 100].filter((x) => x != null && x > 0 && x <= 100))].sort((a, b) => a - b);
        const parts = []; let from = 0;
        for (const x of cuts) {
          parts.push(S(div(), ["flex_grow", x - from], ["flex_basis", 0], ["h", 6], ["bg", v != null && x <= v ? fill : C.raise]));
          if (x === stop || x === end) parts.push(S(div(), ["flex_none"], ["w", 2], ["h", 12], ["rounded", 1], ["bg", x === end ? C.bad : C.need]));
          from = x;
        }
        return row_([["w_full"], ["h", 12], ["items_center"]], ...parts);
      };
      // owner 21 Dec: icons, not words: the provider's icon (its name only when there is no icon), where it runs, the bar with its stop / end ticks, the %, the state; the limits in small words under the bar
      const prov = (r) => tip(col_([["w_full"], ["gap", 3], ["px", 10], ["py", 8], ["rounded", 8], ["bg", C.card]],
        row_([["w_full"], ["items_center"], ["gap", 8]], img(r.icon, 18) || T(r.name, { s: 13.5, bold: true }), ...(r.places || []).map((x) => PLACE[x] ? ico(PLACE[x][0], 13, C.mute) : null),
          grow(S(div(), ["px", 4], ["child", meter(r.week, r.stop, r.limit)])), S(div(), ["flex_none"], ["child", T(r.weekText, { s: 13, bold: r.week != null, c: r.week == null ? C.mute : C.text })]), pill(r.pill)),
        T(r.limits, { s: 11.5, c: C.dim })), r.hover);
      if (f.open && f.id === "health") body = [
        ...f.rows.map((r) => row_([["w_full"], ["items_start"], ["gap", 8]], pill(r.pill), grow(col_([["w_full"]], rich([{ t: r.name }, { t: r.detail ? `· ${r.detail}` : "", c: C.mute, s: 12.5 }], inner - 80, 13), chips(r.chips, inner - 100))))),
        f.who ? T(f.who.t, { s: 12.5, c: col(f.who.tone), w: inner }) : null,
        tip(S(div(), ["w_full"], ["child", T(f.foot, { s: 12.5, c: C.dim, w: inner })]), f.footHover)];
      else if (f.open && f.id === "tasks") body = [
        subTitle("למה הן עוד לא התחילו"),
        ...f.states.map((r) => row_([["w_full"], ["items_start"], ["gap", 8]], sq(r.tone), grow(S(div(), ["child", rich([{ t: `${r.name}: ${r.n}`, bold: true }, { t: r.why, c: C.mute, s: 12.5 }], inner - 40, 13.5)])))),
        ...(f.topics.length ? [subTitle("לפי נושא"), S(hrow(), ["w_full"], ["flex_wrap"], ["gap", 4], ...kids(f.topics.map((c) => chip(c, inner - 30))))] : []),
        ...f.held.map((t) => T(t, { s: 12.5, c: C.bad, w: inner })),
        ...(f.next ? [subTitle(f.next.title), col_([["w_full"]],
          ...f.next.rows.map((r, i) => linked(row_([["w_full"], ["items_center"], ["gap", 8], ["py", 4], ["border_t_1"], ["border_color", C.line]], grow(S(div(), ["child", rich([{ t: r.title }, { t: r.ref, c: C.dim, s: 12 }], inner - 100, 13)])), r.chip ? chip({ t: r.chip }, 90) : null), r.url, "next" + i)),
          f.next.more || f.next.link ? row_([["w_full"], ["items_center"], ["justify_between"], ["py", 4], ["border_t_1"], ["border_color", C.line]], S(div(), ["child", T(f.next.more, { s: 13, c: C.mute })]),
            f.next.link ? linked(out(f.next.link.t, { s: 12.5, c: C.run, bold: true }), f.next.link.url, "all-ready", false) : null) : null)] : [])];
      else if (f.open && f.id === "budget") body = [
        ...(f.prov && f.prov.length ? [col_([["w_full"], ["gap", 6]], ...f.prov.map(prov))] : []),
        ...f.lines.map((x) => T(x.t, { s: 13, c: col(x.tone), w: inner })),
        ...(f.paid.length ? [subTitle(f.paidTitle), ...f.paid.map((x) => T(x.t, { s: 13, c: col(x.tone), w: inner }))] : []),
        T(f.foot, { s: 12.5, c: C.dim, w: inner })];
      const lastFold = f.id === "budget";
      return done(col_([["w_full"], ["px", 14], ...(f.id === "health" ? [["pt", 4]] : []), ...(lastFold ? [["pb", 4], ["border_b_1"], ["border_color", C.line]] : [])],
        col_([["w_full"], ...(lastFold ? [] : [["border_b_1"], ["border_color", C.line]])], head, body ? col_([["w_full"], ["pb", 12], ["gap", 6]], ...body) : null)));
    }

    // ---- the last 24 hours, hour by hour
    const D = P.day;
    const ICON = { done: ["✓", C.done, alpha(C.done, 18)], live: ["↑", C.live, alpha(C.live, 20)], prob: ["!", C.inkBad, C.bad], fixed: ["!", C.bad, alpha(C.bad, 18)], ans: ["↩", C.need, alpha(C.need, 18)], wait: ["?", C.ink, C.need] };
    const icon = (e) => { const [g, fg, bg] = ICON[e.icon === "prob" && e.fixed ? "fixed" : e.icon]; return S(div(), ["flex"], ["flex_none"], ["items_center"], ["justify_center"], ["w", 18], ["h", 18], ["rounded", 9], ["bg", bg], ["text_color", fg], ["text_size", 12], ["font_bold"], ["child", g]); };
    if (name === "dayhead") {
      const sum = (c) => row_([["items_center"], ["gap", 6], ["px", 10], ["py", 5], ["rounded", 9], ["bg", C.card]], icon(c), S(div(), ["child", T(c.n, { s: 15, bold: true })]), S(div(), ["child", T(c.label, { s: 12.5, c: C.mute })]));
      return done(col_([["w_full"], ["px", 14], ["pt", 16], ["pb", 12], ["gap", 12]],
        row_([["w_full"], ["flex_wrap"], ["items_center"], ["gap", 8]], S(div(), ["flex_none"], ["child", h2(D.title)]), S(div(), ["flex_none"], ["child", T(D.hint, { s: 12.5, c: C.mute })])),
        D.note ? T(D.note, { s: 13, c: C.mute }) : null,
        D.chips.length ? S(hrow(), ["w_full"], ["flex_wrap"], ["gap", 6], ...kids(D.chips.map(sum))) : null,
        legend(D.legend)));
    }
    const squaresCol = (q, cap, below) => col_([["flex_none"], ["w", 58], ["gap", 4], ["pt", 3], ["items_end"]], row_([["gap", 3], ["flex_wrap"], ["w_full"]], ...Array.from({ length: q.gap }, () => sq("gap")), ...Array.from({ length: q.run }, () => sq("run")), ...Array.from({ length: q.over || 0 }, () => sq("need")), ...Array.from({ length: q.miss }, () => sq("miss"))),
      ...(cap || []).map((line) => T(line, { s: 11, c: below ? C.bad : C.dim, bold: below, w: 58 })));
    const hourCol = (r) => col_([["flex_none"], ["w", 42], ["gap", 2], ["items_end"]], T(r.time, { s: r.type === "quiet" ? 12 : 13.5, bold: r.type !== "quiet", c: r.type === "quiet" ? C.dim : C.text }),
      r.now ? S(div(), ["px", 5], ["rounded", 5], ["bg", C.text], ["child", S(div(), ["text_size", 10.5], ["text_color", C.code], ["font_bold"], ["child", visual("עכשיו")])]) : null, r.yday ? T("אתמול", { s: 10.5, c: C.dim, bold: true }) : null);
    if (name.startsWith("row")) {
      const i = Number(name.slice(3)), r = D.rows[i];
      if (!r) return null;
      const first = i === 0, last = i === Math.min(D.rows.length, ROWS_MAX) - 1, evW = inner - 2 - 3 - 18 - 42 - 58 - 10 - 30;
      let summary, det = null;
      const summaryBox = (calls, ...list) => clickable(row_([["w_full"], ["items_start"], ["gap", 10], ["pl", 8], ["pr", 10], ...calls], ...list), "hour-" + r.key, () => this.openHour(r.key, r.open));
      const detBox = (...list) => S(div(), ["w_full"], ["px", 12], ["pb", 12], ["child", col_([["w_full"], ["p", 11], ["gap", 10], ["rounded", 10], ["bg", C.panel]], ...list)]);
      if (r.type === "quiet") {
        const stripes = Array.from({ length: 12 }, (_, k) => S(div(), ["absolute"], ["left", 0], ["right", 0], ["top", 5 + k * 6], ["h", 1], ["bg", alpha(C.text, 2.5)]));   // the mockup's fine lines
        summary = summaryBox([["py", 7], ["items_center"], ["relative"], ["overflow_hidden"], ["border_r_3"], ["border_color", C.clear], ...kids(stripes)], hourCol(r), squaresCol(r.squares, "", false),
          grow(S(div(), ["child", rich([{ t: r.lead, bold: true, c: C.dim }, { t: r.text, c: C.dim }], evW, 12.5)])), chev(r.open));
        if (r.open) det = detBox(T(r.more, { s: 13, w: inner - 50 }));
      } else {
        const ev = (e) => row_([["w_full"], ["items_start"], ["gap", 7]], S(div(), ["flex_none"], ["mt", 1], ["child", icon(e)]),
          grow(col_([["w_full"]], rich([{ t: e.head, bold: true, c: e.headTone === "text" ? C.text : col(e.headTone) }, { t: e.text }, { t: e.tail, c: C.mute }], evW - 25, 13.5), chips(e.chips, evW - 40))));
        summary = summaryBox([["py", 10], ["border_r_3"], ["border_color", r.below ? C.bad : C.clear], ...(r.below ? [["bg", alpha(C.bad, 6)]] : [])], hourCol(r), squaresCol(r.squares, r.capLines, r.below),
          grow(col_([["w_full"], ["gap", 7]], ...(r.events.length ? r.events.map(ev) : [T(r.cap === "לא נמדד" ? "לא נמדד" : "שום דבר לא הסתיים ושום דבר לא נשבר.", { s: 12.5, c: C.dim, w: evW })]))), chev(r.open));
        if (r.open) {
          const w = inner - 2 - 24 - 22;
          const block = (b, k) => col_([["w_full"], ["pt", 10], ["gap", 6], ["border_t_1"], ["border_color", C.line]],
            row_([["w_full"], ["items_center"], ["gap", 7]], icon(b), S(div(), ["flex_none"], ["child", T(b.title, { s: 13, bold: true })])),
            ...(b.list ? b.list.map((x, j) => row_([["w_full"], ["items_start"], ["justify_between"], ["gap", 8], ["py", 2]], grow(S(div(), ["child", T(x.name, { s: 13, w: w - 70 })])),
              x.ref ? linked(out(x.ref, { s: 12.5, c: C.run, bold: true }), x.url, `ev${k}-${j}`, false) : null)) : []),
            ...b.dl.map(([dt, dd]) => row_([["w_full"], ["items_start"], ["gap", 12]], S(div(), ["flex_none"], ["w", 80], ["child", T(dt, { s: 13, c: C.dim })]), grow(S(div(), ["child", T(dd, { s: 13, w: w - 95 })])))),
            b.link ? row_([["w_full"]], linked(out(b.link.t, { s: 12.5, c: C.run, bold: true }), b.link.url, "evl" + k, false)) : null);
          det = detBox(row_([["w_full"], ["items_start"], ["gap", 7]], S(div(), ["flex_none"], ["mt", 3], ["child", sq(r.sentence.sq)]), grow(S(div(), ["child", T(r.sentence.text, { s: 13, c: C.mute, w: w - 20 })]))), ...r.blocks.map(block));
        }
      }
      const piece = col_([["w_full"], ["bg", C.card], ["border_l_1"], ["border_r_1"], ["border_color", C.line], ...(first ? [["border_t_1"], ["rounded_t", 12]] : []), ["border_b_1"], ...(last ? [["rounded_b", 12]] : []), ["overflow_hidden"]], summary, det);
      return done(col_([["w_full"], ["px", 14], ...(last ? [["pb", 16], ["border_b_1"], ["border_color", C.line]] : [])], piece));
    }

    // ---- status per sub-project
    const TB = P.table, NW = 34;
    const cellsOf = (list) => [...list.slice(0, 4), S(div(), ["flex_none"], ["w", 8]), ...list.slice(4), S(div(), ["flex_none"], ["w", 10])];
    const cellBox = (el) => S(div(), ["flex"], ["flex_none"], ["justify_center"], ["items_center"], ["w", NW], ["child", el]);
    const TONES = [C.text, C.run, C.need, C.bad, C.done, C.done];
    const num = (n, i, size, total) => cellBox(n && i === 2 ? S(div(), ["flex"], ["items_center"], ["justify_center"], ["min_w", 22], ["h", 20], ["px", 5], ["rounded", 10], ["bg", C.need], ["text_color", C.ink], ["text_size", 12.5], ["font_bold"], ["child", String(n)])
      : S(div(), ["text_size", size], ["text_color", !n ? C.dim : total && !i ? C.mute : TONES[i]], ...(n ? [["font_bold"], ["font_semibold"]] : []), ["child", String(n)]));
    const boxSides = [["w_full"], ["bg", C.card], ["border_l_1"], ["border_r_1"], ["border_color", C.line]];
    if (name === "thead") {
      const head = (h) => S(vflex(), ["flex_none"], ["w", NW], ["items_center"], ["gap", 4], ...kids([h.sq ? sq(h.sq) : h.mark ? S(div(), ["text_size", 11], ["text_color", C.done], ["font_bold"], ["child", h.mark]) : null, ...h.t.map((x) => T(x, { s: 10, c: h.mark ? C.done : C.mute, center: true, lh: 1.2 }))]));
      return done(col_([["w_full"], ["px", 14], ["pt", 16], ["gap", 12]],
        row_([["w_full"], ["flex_wrap"], ["items_center"], ["gap", 8]], S(div(), ["flex_none"], ["child", h2(TB.title)]), S(div(), ["flex_none"], ["child", T(TB.hint, { s: 12.5, c: C.mute })])),
        col_([...boxSides, ["border_t_1"], ["border_b_1"], ["rounded_t", 12]], row_([["w_full"], ["items_end"], ["gap", 3], ["px", 10], ["py", 8]], grow(S(div(), ["child", T("תת-פרויקט", { s: 10.5, c: C.mute })])), ...cellsOf(TB.head.map(head))))));
    }
    if (name.startsWith("tr")) {
      const i = Number(name.slice(2)), r0 = TB.rows[i];
      if (!r0) return null;
      const oneRow = (r) => {
        const barW = Math.max(4, Math.round((inner - 22) * r.bar.width)), open = r.bar.work + r.bar.you + r.bar.blocked + r.bar.rest;
        const segs = [["run", r.bar.work], ["need", r.bar.you], ["bad", r.bar.blocked], ["dim", r.bar.rest]].filter(([, n]) => n > 0).map(([tone, n]) => S(div(), ["flex_none"], ["w", Math.max(2, Math.round(barW * n / Math.max(1, open)) - 1)], ["h", 6], ["rounded", 2], ["bg", col(tone)]));
        const summary = col_([["w_full"], ["px", 10], ["py", 9], ["gap", 5], ...(r.sub ? [["pr", 22]] : [])],
          row_([["w_full"], ["items_center"], ["gap", 3]], grow(S(div(), ["child", rich([{ t: r.name, bold: !r.sub }, { t: r.small, c: C.dim, s: 11.5 }], inner - 290, 13.5)])), ...cellsOf(r.nums.map((n, k) => num(n, k, 13.5))).slice(0, -1), chev(r.open)),
          r.bar.width ? row_([["w_full"], ["gap", 1]], ...segs) : null);
        return clickable(r.untagged ? hatch(S(vflex(), ["w_full"], ["child", summary]), alpha(C.text, 6), 1, 6) : summary, "area-" + r.id, () => (r.sub ? this.openSub(r.id, r.open) : this.openArea(r.key, r.open)));
      };
      const lw = inner - 2 - 20 - 22;
      const listOf = (r) => {
        const note = (segs) => col_([["w_full"], ["py", 7], ["border_b_1"], ["border_color", C.line]], rich(segs, lw, 12.5));
        const st = r.status;
        const li = (x, j) => col_([["w_full"], ["py", 7], ["gap", 2], ["border_b_1"], ["border_color", C.line]],
          linked(row_([["w_full"], ["items_start"], ["gap", 8]], S(div(), ["flex_none"], ["px", 7], ["py", 1], ["rounded", 6], ["bg", x.st.tone === "need" ? C.need : alpha(col(x.st.tone), 16)], ["text_color", x.st.tone === "need" ? C.ink : col(x.st.tone)], ["text_size", 11.5], ["font_bold"], ["font_semibold"], ["child", visual(x.st.t)]),
            grow(col_([["w_full"], ["gap", 2]], rich([{ t: x.name }, { t: x.ref, c: C.dim, s: 12 }], lw - 80, 13), T(x.note, { s: 12.5, c: C.mute, w: lw - 80 })))), x.url, `it${r.id}-${j}`));
        return S(div(), ["w_full"], ["px", 10], ["pb", 10], ["child", col_([["w_full"], ["px", 11], ["py", 6], ["rounded", 10], ["bg", C.panel]],
          st ? linked(note([{ t: "המצב במילים:", bold: true }, { t: st.status, c: st.tone === "text" ? C.mute : col(st.tone) }]), st.url, "st" + r.id) : null,
          r.note ? note([{ t: r.note, c: C.mute }]) : null,
          ...r.items.map(li), ...r.subs.map((s) => col_([["w_full"], ["border_b_1"], ["border_color", C.line]], oneRow(s), s.open ? listOf(s) : null)),
          r.more || r.link ? row_([["w_full"], ["items_center"], ["justify_between"], ["gap", 8], ["pt", 8], ["pb", 4]], S(div(), ["child", T(r.more, { s: 12.5, c: C.mute, w: lw - 150 })]),
            r.link ? linked(out(r.link.t, { s: 12.5, c: C.run, bold: true }), r.link.url, "all" + r.id, false) : null) : null)]);
      };
      return done(col_([["w_full"], ["px", 14]], col_([...boxSides, ["border_b_1"]], oneRow(r0), r0.open ? listOf(r0) : null)));
    }
    if (name === "tfoot") {
      const total = TB.total ? row_([["w_full"], ["items_center"], ["gap", 3], ["px", 10], ["py", 9], ["bg", C.panel]], grow(S(div(), ["child", T(TB.total.name, { s: 12.5, c: C.mute })])), ...cellsOf(TB.total.nums.map((n, i) => num(n, i, 13, true)))) : null;
      const extra = TB.extra.length ? col_([["w_full"], ["gap", 4]], ...TB.extra.map((x, i) => linked(rich([{ t: `${x.name}:`, bold: true }, { t: x.status, c: x.tone === "text" ? C.mute : col(x.tone) }], inner, 12.5), x.url, "topic" + i))) : null;
      return done(col_([["w_full"], ["px", 14], ["pb", 16], ["gap", 12]],
        col_([["w_full"], ["border_1"], ["border_color", C.line], ["rounded_b", 12], ["overflow_hidden"], ["mt", -1]], total),
        TB.note ? T(TB.note, { s: 12.5, c: C.mute, w: inner }) : null, extra,
        row_([["w_full"], ["flex_wrap"], ["gap_x", 14], ["gap_y", 4], ["items_center"]], S(div(), ["flex_none"], ["child", T("אורך הפס: כמה משימות פתוחות.", { s: 12, c: C.dim })]), ...TB.legend.map((x) => row_([["items_center"], ["gap", 5]], sq(x.sq), S(div(), ["child", T(x.t, { s: 12, c: C.mute })]))))));
    }
    return null;
  }
}
