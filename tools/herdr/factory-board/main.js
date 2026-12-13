// factory board herdr-app view (#1119, #1233, #3404): read-only. Reads the local board.json (the watchdog writes it) when it changes (file watch on its own small folder, #3398) and every 20 s as a fallback.
// board.js layout() decides WHAT is shown (text + tone + hover); this file only maps tones to theme tokens and draws. Nothing here writes, runs, fetches or raises anything;
// links (#1233: tasks, PRs, issues, questions, the timeline) open an https address in the browser, the only action; no Link API = plain text. A click on a tile opens its list in place.
// BOARD is the board.json path; install.sh replaces the placeholder (C:/... form on Windows). Unreplaced = file absent = '? No board data'.
// Namespace imports: a name that herdr-app does not export is undefined (and its part degrades) instead of failing the whole module.
import * as kit from "gpui-kit";
import * as base from "gpui-base";
import * as H from "herdr";
import { layout, visual, nobr, wrapHe, tipText, isTipCached, TILE_W, TILE_PAD, LABEL_SIZE } from "./board.js";
const BOARD = "__BOARD_JSON__";
const BOARD_DIR = BOARD.replace(/[\\/][^\\/]*$/, "");   // the folder that holds only board.json (#3398)
const UI_KEY = "factory-board.ui";
const { View, div } = kit;
const ICONS = "mods/workspace-chrome/";
const PANEL_W = 320, PAD = 14;
// #3591: herdr stops a render script that runs too long ("interrupted"). The ~100 hover texts are the biggest part, so a pass computes a NEW hover only while it is inside TIP_MS
// (but at least TIP_MIN of them, so every pass makes progress); the rest is drawn without its hover and a new pass (cx.notify) finishes it from the cache. Visible text is never skipped.
const TIP_MS = 30, TIP_MIN = 12, WARM_MS = 30;
const FULL_W = PANEL_W - 2 * PAD, CHAR = 0.53, TIP_CHARS = 48;   // #3954: how many letters fit a width: about 0.53 em per Hebrew letter
// #3954: the render must stay far below the host's ~100 ms, so the long lists are shown a page at a time
const HOURS_PAGE = 6, STEPS_SHOWN = 3;

// Style calls: ['method', ...args]. A method the API does not have is skipped (the panel is plainer, never blank).
const S = (el, ...calls) => { for (const [m, ...a] of calls) if (el && typeof el[m] === "function") el = el[m](...a); return el; };
const hflex = () => (typeof base.h_flex === "function" ? base.h_flex() : S(div(), ["flex"], ["flex_row"]));
const vflex = () => (typeof base.v_flex === "function" ? base.v_flex() : S(div(), ["flex"], ["flex_col"]));
const hrow = () => S(hflex(), ["flex_row_reverse"]);   // #3474: right to left: the first child sits on the right
const grow = (el) => S(el, ["flex_1"], ["min_w", 0]);
const BOLD = [["font_bold"], ["font_semibold"]];
// the console home's icon names, each drawn as one plain character (herdr-app has no inline svg)
const GLYPH = { bell: "!", work: "◐", play: "▶", check: "✓", heart: "♥", warn: "▲", meter: "◔", q: "·" };

function colors(t) {
  return { need: t.ansi3, run: t.ansi4, done: t.ansi2, stuck: t.ansi1, unknown: t.unknown, plain: t.foreground, mute: t.muted, dim: t.dim, quiet: t.muted };
}

// #3954: the panel is several views, so that each is built in its own render pass (the host stops one pass at ~100 ms). OWNER holds the state; a part only asks it to draw.
let OWNER = null;
const PARTS = ["low", "day", "table"];   // under the top: the folded lines and topics, the day timeline, the sub-project table
class BoardPart extends View {
  init(props) { this.name = props && props.name; }
  update() {}   // set_props from the owner only asks for a new render
  render() { return OWNER ? OWNER.draw(this.name) : div(); }
}

export default class FactoryBoard extends View {
  init(_props, cx) {
    this.cx = cx;
    this.board = null;
    this.ui = { open: {}, hidden: {} };
    this.menu = false;
    this.tile = null;   // the tile whose list is open in place (not saved)
    this.dialog = null; // #3409: the index of the question whose card dialog is open (not saved)
    this.area = null;   // #3957: the sub-project row whose list is open (not saved)
    this.hour = null;   // #3954: the hour of the day timeline that is open (not saved)
    this.page = 0;      // #3954: the page of the day timeline, 0 = the newest hours (not saved)
    this.v = 0;
    this.stuck = {}; this.light = {};   // the parts: the same stopped-render guard as `rendering` / `lite`
    OWNER = this;
    // a host without nested views (the tests) gets everything in one view
    this.parts = typeof cx.new === "function" ? Object.fromEntries(PARTS.map((name) => [name, cx.new(BoardPart, { name })])) : null;
    try {   // the open / hidden sections are remembered by herdr (UI state, not a file write)
      Promise.resolve(typeof H.shared === "function" ? H.shared(UI_KEY) : null).then((v) => {
        if (v && typeof v === "object") { this.ui = { open: v.open || {}, hidden: v.hidden || {} }; this.redraw(); }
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
  refresh(cx) {
    cx.spawn(async (cx) => {
      let b = null;
      try { b = JSON.parse(await H.readTextFile(BOARD)); } catch { b = null; }
      // #3591: herdr stops a script that runs ~100 ms without giving control back ("interrupted"), render() included. So everything heavy happens HERE, in slices with an await between:
      // the layout of the new board and the display text (visual()) of every string in it. render() then only builds elements from the finished layout and finds every text in the cache.
      try { const L = b ? layout(b, Date.now() / 1000, { ...this.ui, tile: this.tile, dialog: this.dialog, area: this.area, hour: this.hour }) : null; await this.warm(L); this.cache = L ? { board: b, open: this.ui.open, hidden: this.ui.hidden, tile: this.tile, dialog: this.dialog, area: this.area, hour: this.hour, L } : null; } catch { this.cache = null; }
      this.board = b; this.lite = false; this.light = {}; this.stuck = {};
      this.redraw();
    });
  }
  async warm(L) {   // slices of at most WARM_MS, an await between them
    const strs = [], walk = (o, k) => { if (typeof o === "string") strs.push([o, k === "hover"]); else if (o && typeof o === "object") for (const k in o) walk(o[k], k); };
    walk(L);
    for (let i = 0; i < strs.length;) { const c0 = Date.now(); while (i < strs.length && Date.now() - c0 < WARM_MS) { const [s, hover] = strs[i++]; if (hover) tipText(s, TIP_CHARS); else visual(nobr(s)); } await Promise.resolve(); }
  }
  redraw() {
    this.cx.notify();
    if (this.parts) { this.v++; for (const name of PARTS) this.redrawPart(name); }
  }
  redrawPart(name) { try { this.parts[name].set_props({ name, v: ++this.v }); } catch { /* the part keeps its last drawing */ } }
  layoutNow() {   // the layout built by refresh() while nothing it depends on changed; else (a click) built here, its texts are mostly cached already
    const c = this.cache;
    if (c && c.board === this.board && c.open === this.ui.open && c.hidden === this.ui.hidden && c.tile === this.tile && c.dialog === this.dialog && c.area === this.area && c.hour === this.hour) return c.L;
    const L = layout(this.board, Date.now() / 1000, { ...this.ui, tile: this.tile, dialog: this.dialog, area: this.area, hour: this.hour });
    this.cache = { board: this.board, open: this.ui.open, hidden: this.ui.hidden, tile: this.tile, dialog: this.dialog, area: this.area, hour: this.hour, L };
    return L;
  }
  save() {
    try { if (typeof H.setShared === "function") H.setShared(UI_KEY, { open: this.ui.open, hidden: this.ui.hidden }); } catch { /* kept in memory */ }
    this.redraw();
  }
  toggle(id, isOpen) { this.ui.open = { ...this.ui.open, [id]: !isOpen }; this.save(); }
  openTile(key) { this.tile = this.tile === key ? null : key; this.redraw(); }
  openDialog(i) { this.dialog = i; this.redraw(); }
  openArea(key) { this.area = this.area === key ? null : key; this.redraw(); }
  openHour(h) { this.hour = this.hour === h ? null : h; this.redraw(); }
  turnPage(p) { this.page = p; this.redraw(); }
  toggleSection(id) { this.ui.hidden = { ...this.ui.hidden, [id]: !this.ui.hidden[id] }; this.save(); }

  render() { return this.draw(null); }
  // part = null: the panel itself; else one of PARTS
  draw(part) {
    const t = H.theme(), C = colors(t);
    const col = (tone) => C[tone] || t.foreground;
    // #3591: a render that never finished (the host stopped it) leaves `rendering` set: then the panel draws the light version (no hovers, folds closed) until the next board read
    let lite;
    if (part) { if (this.stuck[part]) this.light[part] = true; this.stuck[part] = true; lite = !!this.light[part]; }
    else { if (this.rendering) this.lite = true; this.rendering = true; lite = !!this.lite; }
    const L = this.layoutNow();

    const t0 = Date.now(); let fresh = 0, later = false;
    const tip = (el, s) => {   // the hover text: the why and the age
      if (!s || lite) return el;
      if (!isTipCached(s) && ++fresh > TIP_MIN && Date.now() - t0 > TIP_MS) { later = true; return el; }
      return S(el, ["tooltip", tipText(s, TIP_CHARS)]);
    };
    const line = (s, tone, o) => S(div(), ["text_color", col(tone)], ["text_size", o.size || 13.5], ...(o.bold ? BOLD : []), ...(o.cut ? [["truncate"]] : []), ["text_right"], ["child", visual(s)]);
    // #3954: a text wider than its place (o.w px) is broken into lines here (wrapHe), each drawn on its own, so the right-to-left order holds
    const text = (s, tone = "plain", o = {}) => {
      const parts = o.w && !o.cut ? wrapHe(nobr(s), Math.max(8, Math.floor(o.w / ((o.size || 13.5) * CHAR)))) : [nobr(s)];
      return parts.length === 1 ? line(parts[0], tone, o) : S(vflex(), ["w_full"], ["wrapped"], ["children", parts.map((x) => line(x, tone, o))]);
    };
    const pill = (p) => {
      const c = col(p.tone), solid = ["need", "run", "done", "stuck"].includes(p.tone);
      return tip(S(div(), ["flex"], ["items_center"], ["flex_none"], ["h", 20], ["px", 9], ["rounded", 10], ["bg", solid ? c + "26" : t.hover], ["text_color", c], ["text_size", 12.5], ...BOLD, ["child", visual(nobr(p.text))]), p.hover);
    };
    // the icon NAMES are the console home's (tools/console/console_page.html); here each is one plain character
    const icon = (name, tone, size) => S(div(), ["flex_none"], ["w", size + 4], ["text_color", col(tone)], ["text_size", size], ["text_center"], ["child", GLYPH[name] || GLYPH.q]);
    const svgIcon = (name, tone, size) => {
      try { if (typeof kit.svg === "function") return S(kit.svg(`${ICONS}${name}.svg`), ["size", size], ["text_color", col(tone)], ["flex_none"]); } catch { /* glyph below */ }
      return S(div(), ["flex_none"], ["text_color", col(tone)], ["text_size", size], ["child", name === "clock" ? "◷" : name === "chevron-down" ? "⌄" : "›"]);
    };
    const clickable = (el, id, fn) => S(el, ["id", id], ["cursor_pointer"], ["on_click", fn]);
    // a link: the row opens an https address in the browser (the only action of the board). No Link API or no address = the row as it is.
    const Link = kit.Link || base.Link;
    let linkN = 0;
    const linked = (el, url) => (url && Link && typeof Link.new === "function"
      ? S(Link.new("factory-link-" + ++linkN), ["href", url], ["child", S(hrow(), ["w_full"], ["items_center"], ["gap", 6], ["child", grow(el)], ["child", text("↗", "mute", { size: 12.5 })])])
      : el);

    // header: sections menu button on the left, data age, title on the right
    const menuBtn = () => clickable(S(div(), ["flex"], ["items_center"], ["justify_center"], ["h", 28], ["min_w", 32], ["rounded", 8], ["text_color", col("mute")], ["text_size", 16], ["child", "⋯"]),
      "factory-menu", () => { this.menu = !this.menu; this.redraw(); });
    const header = () => S(hflex(), ["w_full"], ["h", 36], ["flex_none"], ["items_center"], ["justify_between"], ["pl", 6], ["pr", 12], ["border_b_1"], ["border_color", t.border],
      ["child", menuBtn()], ...(L.header.fresh ? [["child", text(L.header.fresh, "mute", { size: 12 })]] : []), ["child", text(L.header.title, "mute", { size: 13 })]);
    const menu = () => S(vflex(), ["w_full"], ["p", 8], ["gap", 2], ["bg", t.surface], ["border_b_1"], ["border_color", t.border],
      ["child", text("מדורים", "mute", { size: 13, bold: true })],
      ["children", L.sections.map((s) => clickable(S(div(), ["flex"], ["gap", 8], ["py", 4], ["child", text(s.mark || " ", "plain", { size: 13.5 })], ["child", text(s.title, s.shown ? "plain" : "dim")]),
        "section-" + s.id, () => this.toggleSection(s.id)))]);

    const headline = () => L.headline ? text(L.headline.text, L.headline.tone, { size: 19, bold: true }) : null;   // only the stale / missing message

    // 1. six tiles in 3 x 2: icon, big number, label; a click opens the tile's list in place
    const tileEl = (x) => {
      // #3602: the label has its own full-width row (it used to share a row with the icon and spill over the tile edge); the icon sits with the number
      const inner = S(vflex(), ["w", TILE_W], ["min_h", 84], ["flex_none"], ["p", TILE_PAD], ["gap", 2], ["rounded", 10], ["overflow_hidden"], ["bg", this.tile === x.key ? t.border : t.hover],
        ["child", text(x.label, "mute", { size: LABEL_SIZE })],
        ["child", S(hrow(), ["items_center"], ["gap", 4], ["child", icon(x.icon, x.tone, 15)], ["child", text(x.value, x.tone, { size: 22, bold: true })])],
        ["child", text(x.sub, "mute", { size: 11.5 })]);
      return tip(x.opens ? clickable(inner, "tile-" + x.key, () => (x.dialog != null ? this.openDialog(x.dialog) : this.openTile(x.key))) : inner, x.hover);   // done and week have no list: only the hover
    };
    const tiles = () => L.tiles.length ? S(hrow(), ["w_full"], ["flex_wrap"], ["gap", 8], ["children", L.tiles.map(tileEl)]) : null;

    // one row: icon, one line, a pill; a link when it has an address
    const rowBody = (r) => S(hrow(), ["w_full"], ["items_center"], ["gap", 8], ["py", 3], ["child", icon(r.icon, r.pill ? r.pill.tone : "plain", 14)], ["child", grow(text(r.text, "plain", { cut: true }))], ...(r.pill ? [["child", pill(r.pill)]] : []));
    // a question row (it has `dialog`: the card key) opens its card dialog (#3409); every other row is a link when it has an address
    const row = (r) => tip(r.dialog != null ? clickable(rowBody(r), "needs-row-" + r.dialog, () => this.openDialog(r.dialog)) : linked(rowBody(r), r.url), r.hover);
    const card = (title, hover, ...kids) => S(vflex(), ["w_full"], ["gap", 2], ["child", tip(text(title, "plain", { bold: true }), hover)], ...kids.filter(Boolean).map((k) => ["child", k]));

    // 2. the strip: blue = busy, grey = no data, red = no worker while work could start
    const CELL = { busy: "run", none: "dim", zero: "stuck", idle: "quiet" };
    const stripEl = () => L.strip ? card(L.strip.title, L.strip.hover, L.strip.points.length ? linked(S(hrow(), ["w_full"], ["gap", 0], ["h", 16], ["items_end"],
      ["children", L.strip.runs.map((p) => tip(S(div(), ["w", 3 * p.n], ["h", p.kind === "idle" ? 4 : 14], ["bg", p.kind === "idle" ? t.hover : col(CELL[p.kind])]), p.hover))]), L.strip.url) : text(L.strip.note.text, L.strip.note.tone, { size: 12.5 }),
      L.strip.points.length && L.strip.legend ? S(hrow(), ["w_full"], ["flex_wrap"], ["gap_x", 10], ["gap_y", 2], ["children", L.strip.legend.map((x) => text(x.text, x.tone, { size: 12 }))]) : null) : null;   // #3591: the legend

    // 3. Needs you, 4. Working now
    const needsEl = () => L.needs ? card(L.needs.title, L.needs.hover, ...L.needs.rows.map(row), L.needs.more ? text(L.needs.more, "mute", { size: 12.5 }) : null, L.needs.note ? text(L.needs.note.text, L.needs.note.tone, { size: 13 }) : null,
      L.needs.oneByOne ? linked(text(L.needs.oneByOne.text, "run", { size: 13 }), L.needs.oneByOne.url) : null) : null;
    const workEl = () => L.working ? card(L.working.title, L.working.hover, ...L.working.rows.map(row), L.working.why ? tip(text(L.working.why.text, L.working.why.tone, { size: 12.5, w: FULL_W }), L.working.hover) : null) : null;

    // 5. All open tasks: one bar in five parts and a legend line
    const barEl = () => L.bar ? card(L.bar.title, L.bar.hover, L.bar.parts.length ? S(hrow(), ["w_full"], ["h", 14], ["rounded", 7], ["overflow_hidden"],
      ["children", L.bar.parts.map((p) => tip(S(div(), ["flex_grow", p.n], ["flex_basis", 0], ["h", 14], ["bg", p.tone === "quiet" ? t.dim : col(p.tone)]), p.hover))]) : null,
      S(hrow(), ["w_full"], ["flex_wrap"], ["gap_x", 10], ["gap_y", 2], ["children", L.bar.legend.map((x) => text(x.text, x.tone === "quiet" ? "mute" : x.tone, { size: 12 }))])) : null;

    // 5b. Budget (#3591): the week with its estimate and pace, the API credit with its pace
    const budgetEl = () => L.budget ? card(L.budget.title, L.budget.hover, ...L.budget.lines.map((x) => text(x.text, x.tone, { size: 12.5, w: FULL_W }))) : null;

    // 6. Health: five rows and one quiet line
    const healthEl = () => L.health ? card(L.health.title, L.health.hover, ...L.health.rows.map((r) => tip(S(hrow(), ["w_full"], ["items_center"], ["gap", 8], ["py", 2], ["child", pill(r.pill)], ["child", grow(text(r.text, "plain", { cut: true }))]), r.hover)),
      L.health.note ? text(L.health.note.text, L.health.note.tone, { size: 13 }) : null, tip(text(L.health.alarm.text, L.health.alarm.tone, { size: 12.5, w: FULL_W }), L.health.alarm.hover)) : null;

    // the list a tile opened, in place
    const listEl = () => L.list ? S(vflex(), ["w_full"], ["p", 8], ["rounded", 10], ["bg", t.hover], ["gap", 2], ["child", text(L.list.title, "mute", { size: 12, bold: true })],
      ["children", L.list.rows.length ? L.list.rows.map(row) : [text("אין מה להראות", "mute")]]) : null;

    // folds below: topics and credit
    const sub = (s, first) => S(div(), ["mt", first ? 2 : 10], ["mb", 4], ["child", text(s.text, "plain", { bold: true })]);
    const bodyBlock = (b) => {
      if (b.kind === "none") return text(b.text, "mute");
      if (b.kind === "line") return text(b.text, b.tone, { w: FULL_W });
      if (b.kind === "topic") return linked(S(vflex(), ["p", 5], ["child", text(b.title, "plain", { bold: true, cut: true })], ["child", text(b.status, b.tone === "plain" ? "mute" : b.tone, { size: 12.5, w: FULL_W - 10 })]), b.url);   // #1362
      return null;
    };
    const fold = (f) => {
      const line = clickable(S(hrow(), ["w_full"], ["items_center"], ["py", 9], ["px", 4], ["gap", 8], ["border_b_1"], ["border_color", t.border],
        ["child", text(f.title, "plain", { bold: true })],
        ["child", S(hrow(), ["flex_1"], ["min_w", 0], ["truncate"], ["children", f.summary.map((s) => (s.text.trim() === "," ? S(text(",", "mute", { size: 13 }), ["ml", 5]) : text(s.text, s.tone === "plain" ? "mute" : s.tone, { size: 13 })))])],   // #3474: source order from the right; the comma keeps its space (visual() trims it)
        ["child", svgIcon(f.open ? "chevron-down" : "chevron-right", "dim", 14)]), "fold-" + f.id, () => this.toggle(f.id, f.open));
      return S(vflex(), ["w_full"], ["child", line], ...(f.open ? [["child", S(vflex(), ["pb", 12], ["children", f.body.map(bodyBlock).filter(Boolean)])]] : []));
    };

    // ---- #3954: the redesigned blocks. Folding, never dropping: the health rows, the task bar and the budget lines are the blocks above, drawn when their line is open.
    // one text per colour, not one element per square (the render budget)
    const mark = (ch, n, tone, size) => (n > 0 ? [S(div(), ["flex_none"], ["text_color", col(tone)], ["text_size", size], ["child", ch.repeat(n)])] : []);
    const squares = (run, miss, unknown, size) => S(hrow(), ["gap", 1], ["children", [...mark("■", run, "run", size), ...mark("□", miss, "stuck", size), ...mark("▨", unknown ? 1 : 0, "dim", size)]]);
    const W = L.now;
    const nowEl = () => W ? card(W.title, W.hover,
      S(hrow(), ["w_full"], ["items_center"], ["gap", 10], ["child", text(W.num, W.pill.tone === "unknown" ? "unknown" : "plain", { size: 34, bold: true })],
        ["child", S(vflex(), ["flex_1"], ["min_w", 0], ["gap", 4], ["child", squares(W.run, W.miss, false, 19)], ["child", text(W.sub, "mute", { size: 12.5, w: 150 })])], ["child", pill(W.pill)]),
      ...W.rows.map(row),
      W.missing ? S(hrow(), ["w_full"], ["gap", 8], ["p", 8], ["rounded", 10], ["bg", col("stuck") + "14"], ["child", S(div(), ["flex_none"], ["text_color", col("stuck")], ["child", "□"])],
        ["child", grow(S(vflex(), ["w_full"], ["child", text(W.missing.text, "plain", { size: 13, w: FULL_W - 35 })], ...(W.missing.meta ? [["child", text(W.missing.meta, "mute", { size: 12 })]] : [])))]) : null,
      W.over ? text(W.over, "need", { size: 12.5, w: FULL_W }) : null,
      W.why ? text(W.why, "mute", { size: 12.5, w: FULL_W }) : null,
      text(W.below, "mute", { size: 12.5, w: FULL_W })) : null;

    const G = L.groups;
    const groupHead = (label, n) => text(`${label} · ${n}`, "need", { size: 13, bold: true });
    const itemBox = (...kids) => S(vflex(), ["w_full"], ["p", 8], ["gap", 3], ["rounded", 10], ["bg", t.hover], ...kids.filter(Boolean).map((k) => ["child", k]));
    const button = (label) => S(div(), ["flex_none"], ["px", 12], ["py", 3], ["rounded", 8], ["bg", col("need")], ["text_color", t.surface], ["text_size", 12.5], ...BOLD, ["child", visual(label)]);
    const decideItem = (x) => {
      const body = S(hrow(), ["w_full"], ["items_center"], ["gap", 8], ["child", grow(S(vflex(), ["w_full"],
        ["child", text(x.text.startsWith(x.kind) ? x.text : `${x.kind}: ${x.text}`, "plain", { size: 13, bold: true, w: FULL_W - 80 })], ["child", text(x.meta, "mute", { size: 12, w: FULL_W - 80 })]))], ["child", button(x.action)]);
      return tip(itemBox(x.dialog != null ? clickable(body, "needs-row-" + x.dialog, () => this.openDialog(x.dialog)) : linked(body, x.url)), x.hover);
    };
    const doItem = (x) => tip(itemBox(text(x.text, "plain", { size: 13, bold: true, w: FULL_W - 16 }), text(`מחכה לזה: ${x.waits}`, "mute", { size: 12, w: FULL_W - 16 }),
      text(`כמה זמן: ${x.minutes} · ${x.age}`, "mute", { size: 12, w: FULL_W - 16 }), x.cmd ? text(x.cmd, "mute", { size: 11.5, w: FULL_W - 16 }) : null,
      x.url ? linked(text("פתח את הצעד", "need", { size: 12.5, bold: true }), x.url) : null), x.hover);
    const fold2 = (id, title, summary, isOpen, hover, ...kids) => S(vflex(), ["w_full"], ["gap", 4],
      ["child", tip(clickable(S(vflex(), ["w_full"], ["py", 5], ["border_b_1"], ["border_color", t.border], ["child", text(`${title} ${isOpen ? "▾" : "◂"}`, "plain", { bold: true })],
        ["child", text(summary.text, summary.tone, { size: 12.5, w: FULL_W })]), "fold-" + id, () => this.toggle(id, isOpen)), hover)], ...(isOpen ? kids.map((k) => (typeof k === "function" ? k() : k)).filter(Boolean).map((k) => ["child", k]) : []));
    const opened = (id, dflt) => (id in this.ui.open ? !!this.ui.open[id] : dflt);
    const groupsEl = () => G ? card(G.count == null ? G.title : `${G.title} · ${G.count}`, G.hover,
      G.sub ? text(G.sub, "mute", { size: 12.5 }) : null,
      G.decide.length ? groupHead("להחליט", G.decide.length) : null, ...G.decide.map(decideItem),
      G.todo.length ? groupHead("לעשות עכשיו", G.todo.length) : null, ...(opened("steps", false) ? G.todo : G.todo.slice(0, STEPS_SHOWN)).map(doItem),
      G.todo.length > STEPS_SHOWN ? clickable(text(opened("steps", false) ? "פחות צעדים ▴" : `עוד ${G.todo.length - STEPS_SHOWN} צעדים ▾`, "need", { size: 12.5, bold: true }), "steps-more", () => this.toggle("steps", opened("steps", false))) : null,
      G.later.length ? fold2("later", `אחר כך · ${G.later.length}`, { text: "לא נספר, עולה לבד כשמה שהוא מחכה לו נגמר", tone: "mute" }, opened("later", false), "",
        ...G.later.map((x) => linked(itemBox(text(x.text, "plain", { size: 13, w: FULL_W - 16 }), text(x.dep, "mute", { size: 12, w: FULL_W - 16 })), x.url))) : null,
      G.more ? text(G.more, "mute", { size: 12.5 }) : null, G.note ? text(G.note.text, G.note.tone, { size: 13 }) : null,
      G.oneByOne ? linked(text(G.oneByOne.text, "run", { size: 13 }), G.oneByOne.url) : null) : null;

    const Sm = L.summaries;
    const healthFold = () => L.health && Sm ? fold2("health", L.health.title, Sm.health, opened("health", L.health.rows.some((r) => r.tone === "stuck")), L.health.hover,
      ...L.health.rows.map((r) => () => S(vflex(), ["w_full"], ["child", tip(S(hrow(), ["w_full"], ["items_center"], ["gap", 8], ["py", 2], ["child", pill(r.pill)], ["child", grow(text(r.text, "plain", { cut: true }))]), r.hover)],
        ...(r.meta ? [["child", text(r.reason, "plain", { size: 12, w: FULL_W })], ["child", text(r.meta, "mute", { size: 12, w: FULL_W })]] : []))),
      () => (L.health.note ? text(L.health.note.text, L.health.note.tone, { size: 13 }) : null), () => tip(text(L.health.alarm.text, L.health.alarm.tone, { size: 12.5, w: FULL_W }), L.health.alarm.hover)) : null;
    const barDetail = () => (L.bar && L.bar.detail ? L.bar.detail : []).map((d) => S(vflex(), ["w_full"], ["gap", 2], ["mt", 6], ["child", text(d.title, "plain", { size: 13, bold: true })],
      ["children", d.rows.map((r) => linked(text(r.text, "plain", { size: 12.5, w: FULL_W - 18 }), r.url))], ...(d.more ? [["child", text(d.more, "mute", { size: 12 })]] : [])));
    const barFold = () => L.bar && Sm ? fold2("tasks", L.bar.title, Sm.tasks, opened("tasks", false), L.bar.hover, barEl, ...barDetail()) : null;
    const budgetFold = () => L.budget && Sm ? fold2("budget", L.budget.title, Sm.budget, opened("budget", false), L.budget.hover, budgetEl) : null;

    const T = L.timeline;
    const EV_GLYPH = { done: "✓", live: "↑", prob: "!", gap: "·", ans: "↩", wait: "?" };
    const hourRow = (x) => {
      if (x.quiet) return text(x.text, "dim", { size: 12, w: FULL_W });
      const body = S(hrow(), ["w_full"], ["gap", 6], ["py", 5], ["border_b_1"], ["border_color", t.border], ...(x.below ? [["bg", col("stuck") + "10"]] : []),
        ["child", S(vflex(), ["w", 40], ["flex_none"], ["child", text(x.time, "plain", { size: 12.5, bold: true })], ...(x.now ? [["child", text("עכשיו", "run", { size: 10.5, bold: true })]] : []))],
        ["child", S(vflex(), ["w", 52], ["flex_none"], ["gap", 2], ["child", squares(x.run, x.miss, x.unknown, 10)], ["child", text(x.cap, x.below ? "stuck" : "dim", { size: 10.5, w: 52 })])],
        ["child", grow(S(vflex(), ["w_full"], ["gap", 3], ["children", [...x.lines.map((e) => text(`${EV_GLYPH[e.t]} ${e.text}`, e.tone === "done" ? "plain" : e.tone, { size: 12, w: FULL_W - 104 })),
          ...(x.more ? [text(x.more, "mute", { size: 11.5 })] : []), ...(x.lines.length ? [] : [text("שקט", "dim", { size: 12 })])]]))]);
      return S(vflex(), ["w_full"], ["child", clickable(body, "hour-" + x.h, () => this.openHour(x.h))],
        ...(x.open ? [["child", S(vflex(), ["w_full"], ["p", 8], ["gap", 4], ["rounded", 8], ["bg", t.hover], ["children", x.detail.length ? x.detail.map((d) => linked(text(d.text, d.tone, { size: 12, w: FULL_W - 36 }), d.url)) : [text("לא קרה כלום שנרשם", "mute", { size: 12 })]])]] : []));
    };
    const pages = T ? Math.max(1, Math.ceil(T.rows.length / HOURS_PAGE)) : 1, page = Math.min(this.page, pages - 1);
    const turn = (label, to, id) => clickable(text(label, "run", { size: 12.5, bold: true }), id, () => this.turnPage(to));
    const timeEl = () => T ? card(T.title, T.hover,
      T.chips.length ? S(hrow(), ["w_full"], ["flex_wrap"], ["gap_x", 10], ["gap_y", 2], ["children", T.chips.map((c) => text(`${EV_GLYPH[c.t]} ${c.text}`, c.tone, { size: 12 }))]) : null,
      T.note ? text(T.note.text, T.note.tone, { size: 12.5 }) : null,
      page > 0 ? turn("שעות מאוחרות יותר ▴", page - 1, "day-newer") : null, ...T.rows.slice(page * HOURS_PAGE, (page + 1) * HOURS_PAGE).map(hourRow),
      page < pages - 1 ? turn("שעות מוקדמות יותר ▾", page + 1, "day-older") : null) : null;

    // 7. #3957 + #3954: the sub-project table, at the very end; a tap on a row opens its issues in place
    const NUM_W = 34;
    const cellsRow = (name, cells, bold) => S(hrow(), ["w_full"], ["items_center"], ["gap", 2], ["child", grow(text(name, "plain", { size: 12.5, bold, cut: true }))],
      ["children", cells.map((c) => S(text(c.text, c.tone, { size: 12, bold: c.tone !== "dim" }), ["w", NUM_W], ["flex_none"], ["text_center"]))]);
    const barOfRow = (b) => S(hrow(), ["w", Math.max(4, Math.round(b.total * FULL_W))], ["h", 5], ["gap", 1], ["children", [["run", b.work], ["need", b.you], ["stuck", b.blocked], ["dim", b.rest]]
      .filter(([, n]) => n > 0).map(([tone, n]) => S(div(), ["flex_grow", n], ["flex_basis", 0], ["h", 5], ["rounded", 2], ["bg", col(tone)]))]);
    const areaRow = (r) => S(vflex(), ["w_full"], ["child", tip(clickable(S(vflex(), ["w_full"], ["py", 4], ["gap", 2], ["border_b_1"], ["border_color", t.border], ...(r.open ? [["bg", t.hover]] : []),
      ["child", cellsRow(r.name, r.cells, true)], ["child", S(hrow(), ["w_full"], ["child", barOfRow(r.bar)])]), "area-" + r.key, () => this.openArea(r.key)), r.hover)],
      ...(r.open ? [["child", S(vflex(), ["w_full"], ["px", 4], ["gap", 2], ["children", [...(r.goal ? [text(r.goal, "mute", { size: 12.5 })] : []), ...r.items.map(row),
        ...(r.more ? [text(r.more, "mute", { size: 12.5 })] : []), ...(r.items.length ? [] : [text("אין משימות פתוחות", "mute")])]])]] : []));
    const TB = L.table;
    const areasEl = () => TB ? card(TB.title, TB.hover, TB.head.length ? cellsRow("תת-פרויקט", TB.head.map((h) => ({ text: h, tone: "dim" })), false) : null, ...TB.rows.map(areaRow),
      TB.total ? cellsRow(TB.total.name, TB.total.cells, true) : null, TB.head.length ? text("ארבע העמודות מימין: מה פתוח עכשיו. יום ושבוע: כמה הסתיימו ביממה ובשבוע.", "dim", { size: 11.5, w: FULL_W }) : null,
      TB.note ? text(TB.note.text, TB.note.tone, { size: 12, w: FULL_W }) : null) : null;

    const footer = () => L.footer ? S(hflex(), ["items_center"], ["gap", 6], ["pt", 12], ["child", svgIcon("clock", L.footer.tone, 13)], ["child", text(L.footer.text, L.footer.tone, { size: 13 })]) : null;
    // #3954 order: tiles, the workers now with the 24 h strip, needs you (this view); then the parts: the folded health / tasks / budget lines, the day, the sub-projects
    const creditFold = L.folds.find((f) => f.id === "credit"), topicFolds = L.folds.filter((f) => f.id !== "credit");   // the API credit and its paid checks stay right under the budget line
    const column = (kids) => S(vflex(), ["w_full"], ["gap", 12], ...kids.filter(Boolean).map((k) => ["child", k]));
    const PART = {
      low: () => column([healthFold() || healthEl(), barFold() || barEl(), budgetFold() || budgetEl(), creditFold && !lite ? fold(creditFold) : null,
        topicFolds.length && !lite ? S(vflex(), ["w_full"], ["children", topicFolds.map(fold)]) : null]),
      day: () => (T && !lite ? column([timeEl()]) : null),
      table: () => (TB && !lite ? column([areasEl()]) : null),
    };
    const finish = () => {   // the hovers still missing are drawn by the next pass
      if (part) this.stuck[part] = false; else this.rendering = false;
      if (later) this.cx.spawn(async (cx) => { if (part) this.redrawPart(part); else cx.notify(); });
    };
    if (part) { const el = (L.dialog ? null : PART[part]()) || div(); finish(); return el; }
    const blocks = [headline(), tiles(), listEl(), nowEl() || workEl(), stripEl(), groupsEl() || needsEl()].filter(Boolean);
    const below = this.parts ? PARTS.map((name) => this.parts[name]) : PARTS.map((name) => PART[name]()).filter(Boolean);
    const content = S(vflex(), ["w_full"], ["p", PAD], ["gap", 12], ...[...blocks, ...below].map((k) => ["child", k]), ...(L.footer ? [["child", footer()]] : []));
    // #3409: the question dialog over the panel (FALLBACK: it shows the card; every button opens that exact card in the console, nothing is answered or stored here)
    const D = L.dialog;
    if (!D && this.dialog != null) this.dialog = null;   // the card is gone (answered, or the list shrank): back to the panel, and it does not come back by itself
    const box = (b) => S(vflex(), ["w_full"], ["p", 8], ["gap", 2], ["rounded", 10], ["bg", t.hover], ["child", text(b.label, "mute", { size: 12, bold: true })], ["child", text(b.text, "plain", { size: 13, w: FULL_W - 16 })]);
    const optBtn = (o) => linked(S(hrow(), ["w_full"], ["items_center"], ["gap", 8], ["p", 8], ["rounded", 10], ["bg", t.hover], ["child", text(String(o.n), "mute", { size: 12.5 })], ["child", grow(text(o.text, "plain", { size: 13.5 }))]), o.url);   // no accent: a button here is only a way into the console, not an answer
    const nav = (txt, to, id) => (to == null ? text(txt, "dim", { size: 13 }) : clickable(text(txt, "run", { size: 13 }), id, () => this.openDialog(to)));
    const dialog = () => D ? tip(S(vflex(), ["w_full"], ["p", PAD], ["gap", 8],
      ["child", S(hrow(), ["w_full"], ["items_center"], ["gap", 8], ["child", text(D.kind, "need", { size: 12.5, bold: true })], ["child", grow(text(D.waits, "mute", { size: 12.5 }))], ["child", text(D.position, "mute", { size: 12.5 })],
        ["child", clickable(text(D.closeText, "run", { size: 13 }), "dialog-close", () => { this.dialog = null; this.redraw(); })])],
      ["child", text(D.title, "plain", { size: 16, bold: true, w: FULL_W })],
      ...D.details.map((d) => ["child", text(d, "mute", { size: 13, w: FULL_W })]),
      ["child", box(D.recommended)], ["child", box(D.why)], ["child", box(D.whyYou)], ["child", box(D.blocks)],
      ...D.options.map((o) => ["child", optBtn(o)]),
      ["child", text(D.notice, "mute", { size: 12, w: FULL_W })],
      ["child", S(hrow(), ["w_full"], ["items_center"], ["justify_between"], ["gap", 8], ["child", nav(D.prevText, D.prev, "dialog-prev")], ["child", linked(text(D.other.text, "run", { size: 13 }), D.other.url)],
        ["child", linked(text(D.detailsLink.text, "run", { size: 13 }), D.detailsLink.url)], ["child", nav(D.nextText, D.next, "dialog-next")])]), D.hover) : null;
    const scroll = S(D ? dialog() : content, ["id", "factory-scroll"], ["flex_1"], ["min_h", 0], ["overflow_y_scrollbar"]);
    finish();
    return S(vflex(), ["size_full"], ["bg", t.surface], ["text_size", 13.5], ["text_color", t.foreground], ["child", header()], ...(this.menu ? [["child", menu()]] : []), ["child", scroll]);
  }
}
