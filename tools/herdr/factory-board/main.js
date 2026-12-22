// factory board herdr-app view (#1119, #1233, #3404): read-only. Reads the local board.json (the watchdog writes it) when it changes (file watch on its own small folder, #3398) and every 20 s as a fallback.
// board.js layout() decides WHAT is shown (text + tone + hover); this file only maps tones to theme tokens and draws. Nothing here writes, runs, fetches or raises anything;
// links (#1233: tasks, PRs, issues, questions, the timeline) open an https address in the browser, the only action; no Link API = plain text. A click on a tile opens its list in place.
// BOARD is the board.json path; install.sh replaces the placeholder (C:/... form on Windows). Unreplaced = file absent = '? No board data'.
// Namespace imports: a name that herdr-app does not export is undefined (and its part degrades) instead of failing the whole module.
import * as kit from "gpui-kit";
import * as base from "gpui-base";
import * as H from "herdr";
import { layout, visual, isCached, TILE_W, TILE_PAD, LABEL_SIZE } from "./board.js";
const BOARD = "__BOARD_JSON__";
const BOARD_DIR = BOARD.replace(/[\\/][^\\/]*$/, "");   // the folder that holds only board.json (#3398)
const UI_KEY = "factory-board.ui";
const { View, div } = kit;
const ICONS = "mods/workspace-chrome/";
const PANEL_W = 320, PAD = 14;
// #3591: herdr stops a render script that runs too long ("interrupted"). The ~100 hover texts are the biggest part, so a pass computes a NEW hover only while it is inside TIP_MS
// (but at least TIP_MIN of them, so every pass makes progress); the rest is drawn without its hover and a new pass (cx.notify) finishes it from the cache. Visible text is never skipped.
const TIP_MS = 40, TIP_MIN = 12, WARM_MS = 30;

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

export default class FactoryBoard extends View {
  init(_props, cx) {
    this.cx = cx;
    this.board = null;
    this.ui = { open: {}, hidden: {} };
    this.menu = false;
    this.tile = null;   // the tile whose list is open in place (not saved)
    this.dialog = null; // #3409: the index of the question whose card dialog is open (not saved)
    this.area = null;   // #3957: the project row that is open (not saved)
    this.sub = null;    // #3957: the sub-project row whose list is open, 'project/sub' (not saved)
    try {   // the open / hidden sections are remembered by herdr (UI state, not a file write)
      Promise.resolve(typeof H.shared === "function" ? H.shared(UI_KEY) : null).then((v) => {
        if (v && typeof v === "object") { this.ui = { open: v.open || {}, hidden: v.hidden || {} }; cx.notify(); }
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
      try { const L = b ? layout(b, Date.now() / 1000, { ...this.ui, tile: this.tile, dialog: this.dialog, area: this.area, sub: this.sub }) : null; await this.warm(L); this.cache = L ? { board: b, open: this.ui.open, hidden: this.ui.hidden, tile: this.tile, dialog: this.dialog, area: this.area, sub: this.sub, L } : null; } catch { this.cache = null; }
      this.board = b; this.lite = false;
      cx.notify();
    });
  }
  async warm(L) {   // slices of at most WARM_MS, an await between them
    const strs = [], walk = (o) => { if (typeof o === "string") strs.push(o); else if (o && typeof o === "object") for (const k in o) walk(o[k]); };
    walk(L);
    for (let i = 0; i < strs.length;) { const c0 = Date.now(); while (i < strs.length && Date.now() - c0 < WARM_MS) visual(strs[i++]); await Promise.resolve(); }
  }
  layoutNow() {   // the layout built by refresh() while nothing it depends on changed; else (a click) built here, its texts are mostly cached already
    const c = this.cache;
    if (c && c.board === this.board && c.open === this.ui.open && c.hidden === this.ui.hidden && c.tile === this.tile && c.dialog === this.dialog && c.area === this.area && c.sub === this.sub) return c.L;
    const L = layout(this.board, Date.now() / 1000, { ...this.ui, tile: this.tile, dialog: this.dialog, area: this.area, sub: this.sub });
    this.cache = { board: this.board, open: this.ui.open, hidden: this.ui.hidden, tile: this.tile, dialog: this.dialog, area: this.area, sub: this.sub, L };
    return L;
  }
  save() {
    try { if (typeof H.setShared === "function") H.setShared(UI_KEY, { open: this.ui.open, hidden: this.ui.hidden }); } catch { /* kept in memory */ }
    this.cx.notify();
  }
  toggle(id, isOpen) { this.ui.open = { ...this.ui.open, [id]: !isOpen }; this.save(); }
  openTile(key) { this.tile = this.tile === key ? null : key; this.cx.notify(); }
  openDialog(i) { this.dialog = i; this.cx.notify(); }
  openArea(key) { this.area = this.area === key ? null : key; this.sub = null; this.cx.notify(); }
  openSub(key) { this.sub = this.sub === key ? null : key; this.cx.notify(); }
  toggleSection(id) { this.ui.hidden = { ...this.ui.hidden, [id]: !this.ui.hidden[id] }; this.save(); }

  // #4055: the panel is never black. A layout or a drawing that throws, or old data, shows ONE plain line that says so (the layout's own stale / missing view says old data).
  render() {
    try { return this.draw(); } catch (e) {
      this.rendering = false;
      try {
        const t = H.theme();
        return S(vflex(), ["size_full"], ["bg", t.surface], ["p", PAD], ["gap", 6], ["text_color", t.foreground],
          ["child", S(div(), ["text_size", 19], ["text_right"], ...BOLD, ["child", visual("אי אפשר לצייר את הלוח")])],
          ["child", S(div(), ["text_size", 13], ["text_color", t.muted], ["child", String((e && e.message) || e).slice(0, 200)])]);
      } catch { return S(div(), ["child", visual("אי אפשר לצייר את הלוח")]); }
    }
  }
  draw() {
    const t = H.theme(), C = colors(t);
    const col = (tone) => C[tone] || t.foreground;
    // #3591: a render that never finished (the host stopped it) leaves `rendering` set: then the panel draws the light version (no hovers, folds closed) until the next board read
    if (this.rendering) this.lite = true;
    this.rendering = true;
    const L = this.layoutNow();

    const t0 = Date.now(); let fresh = 0, later = false;
    const tip = (el, s) => {   // the hover text: the why and the age
      if (!s || this.lite) return el;
      if (!isCached(s) && ++fresh > TIP_MIN && Date.now() - t0 > TIP_MS) { later = true; return el; }
      return S(el, ["tooltip", visual(s)]);
    };
    const text = (s, tone = "plain", o = {}) => S(div(), ["text_color", col(tone)], ["text_size", o.size || 13.5], ...(o.bold ? BOLD : []), ...(o.cut ? [["truncate"]] : []), ["text_right"], ["child", visual(s)]);
    const pill = (p) => {
      const c = col(p.tone), solid = ["need", "run", "done", "stuck"].includes(p.tone);
      return tip(S(div(), ["flex"], ["items_center"], ["flex_none"], ["h", 20], ["px", 9], ["rounded", 10], ["bg", solid ? c + "26" : t.hover], ["text_color", c], ["text_size", 12.5], ...BOLD, ["child", visual(p.text)]), p.hover);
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
    const menuBtn = clickable(S(div(), ["flex"], ["items_center"], ["justify_center"], ["h", 28], ["min_w", 32], ["rounded", 8], ["text_color", col("mute")], ["text_size", 16], ["child", "⋯"]),
      "factory-menu", () => { this.menu = !this.menu; this.cx.notify(); });
    const header = S(hflex(), ["w_full"], ["h", 36], ["flex_none"], ["items_center"], ["justify_between"], ["pl", 6], ["pr", 12], ["border_b_1"], ["border_color", t.border],
      ["child", menuBtn], ...(L.header.fresh ? [["child", text(L.header.fresh, "mute", { size: 12 })]] : []), ["child", text(L.header.title, "mute", { size: 13 })]);
    const menu = S(vflex(), ["w_full"], ["p", 8], ["gap", 2], ["bg", t.surface], ["border_b_1"], ["border_color", t.border],
      ["child", text("מדורים", "mute", { size: 13, bold: true })],
      ["children", L.sections.map((s) => clickable(S(div(), ["flex"], ["gap", 8], ["py", 4], ["child", text(s.mark || " ", "plain", { size: 13.5 })], ["child", text(s.title, s.shown ? "plain" : "dim")]),
        "section-" + s.id, () => this.toggleSection(s.id)))]);

    const headline = L.headline ? text(L.headline.text, L.headline.tone, { size: 19, bold: true }) : null;   // only the stale / missing message

    // 1. six tiles in 3 x 2: icon, big number, label; a click opens the tile's list in place
    const tileEl = (x) => {
      // #3602: the label has its own full-width row (it used to share a row with the icon and spill over the tile edge); the icon sits with the number
      const inner = S(vflex(), ["w", TILE_W], ["min_h", 84], ["flex_none"], ["p", TILE_PAD], ["gap", 2], ["rounded", 10], ["overflow_hidden"], ["bg", this.tile === x.key ? t.border : t.hover],
        ["child", text(x.label, "mute", { size: LABEL_SIZE })],
        ["child", S(hrow(), ["items_center"], ["gap", 4], ["child", icon(x.icon, x.tone, 15)], ["child", text(x.value, x.tone, { size: 22, bold: true })])],
        ["child", text(x.sub, "mute", { size: 11.5 })]);
      return tip(x.opens ? clickable(inner, "tile-" + x.key, () => (x.dialog != null ? this.openDialog(x.dialog) : this.openTile(x.key))) : inner, x.hover);   // done and week have no list: only the hover
    };
    const tiles = L.tiles.length ? S(hrow(), ["w_full"], ["flex_wrap"], ["gap", 8], ["children", L.tiles.map(tileEl)]) : null;

    // one row: icon, one line, a pill; a link when it has an address
    const rowLine = (r) => S(hrow(), ["w_full"], ["items_center"], ["gap", 8], ["py", 3], ["child", icon(r.icon, r.pill ? r.pill.tone : "plain", 14)], ["child", grow(text(r.text, "plain", { cut: true }))], ...(r.pill ? [["child", pill(r.pill)]] : []));
    const rowBody = (r) => (r.sub ? S(vflex(), ["w_full"], ["child", rowLine(r)], ["child", text(r.sub, "mute", { size: 11.5, cut: true })]) : rowLine(r));   // #5061: provider + model + effort under a running task
    // a question row (it has `dialog`: the card key) opens its card dialog (#3409); every other row is a link when it has an address
    const row = (r) => tip(r.dialog != null ? clickable(rowBody(r), "needs-row-" + r.dialog, () => this.openDialog(r.dialog)) : linked(rowBody(r), r.url), r.hover);
    const card = (title, hover, ...kids) => S(vflex(), ["w_full"], ["gap", 2], ["child", tip(text(title, "plain", { bold: true }), hover)], ...kids.filter(Boolean).map((k) => ["child", k]));

    // 2. the strip: blue = busy, grey = no data, red = no worker while work could start
    const CELL = { busy: "run", none: "dim", zero: "stuck", idle: "quiet" };
    const stripEl = L.strip ? card(L.strip.title, L.strip.hover, L.strip.points.length ? linked(S(hrow(), ["w_full"], ["gap", 0], ["h", 16], ["items_end"],
      ["children", L.strip.runs.map((p) => tip(S(div(), ["w", 3 * p.n], ["h", p.kind === "idle" ? 4 : 14], ["bg", p.kind === "idle" ? t.hover : col(CELL[p.kind])]), p.hover))]), L.strip.url) : text(L.strip.note.text, L.strip.note.tone, { size: 12.5 }),
      L.strip.points.length && L.strip.legend ? S(hrow(), ["w_full"], ["flex_wrap"], ["gap_x", 10], ["gap_y", 2], ["children", L.strip.legend.map((x) => text(x.text, x.tone, { size: 12 }))]) : null) : null;   // #3591: the legend

    // 3. Needs you, 4. Working now
    const needsEl = L.needs ? card(L.needs.title, L.needs.hover, ...L.needs.rows.map(row), L.needs.more ? text(L.needs.more, "mute", { size: 12.5 }) : null, L.needs.groups ? text(L.needs.groups, "mute", { size: 12 }) : null, L.needs.note ? text(L.needs.note.text, L.needs.note.tone, { size: 13 }) : null,
      L.needs.oneByOne ? linked(text(L.needs.oneByOne.text, "run", { size: 13 }), L.needs.oneByOne.url) : null) : null;
    const workEl = L.working ? card(L.working.title, L.working.hover, ...L.working.rows.map(row), L.working.why ? tip(text(L.working.why.text, L.working.why.tone, { size: 12.5 }), L.working.hover) : null,
      L.working.alarm ? tip(text(L.working.alarm.text, L.working.alarm.tone, { size: 12.5 }), L.working.alarm.hover) : null,
      ...(L.working.waiting ? [text(L.working.waiting.title, "mute", { bold: true }), ...L.working.waiting.rows.map(row)] : [])) : null;   // #5061: the one move / stuck line, only while it lasts

    // 5. All open tasks: one bar in five parts and a legend line
    const barEl = L.bar ? card(L.bar.title, L.bar.hover, L.bar.parts.length ? S(hrow(), ["w_full"], ["h", 14], ["rounded", 7], ["overflow_hidden"],
      ["children", L.bar.parts.map((p) => tip(S(div(), ["flex_grow", p.n], ["flex_basis", 0], ["h", 14], ["bg", p.tone === "quiet" ? t.dim : col(p.tone)]), p.hover))]) : null,
      S(hrow(), ["w_full"], ["flex_wrap"], ["gap_x", 10], ["gap_y", 2], ["children", L.bar.legend.map((x) => text(x.text, x.tone === "quiet" ? "mute" : x.tone, { size: 12 }))])) : null;

    // 5b. Budget (#3591): the week with its estimate and pace, the API credit with its pace
    const budgetEl = L.budget ? card(L.budget.title, L.budget.hover, ...L.budget.lines.map((x) => text(x.text, x.tone, { size: 12.5 }))) : null;

    // 6. Health: five rows and one quiet line
    const healthEl = L.health ? card(L.health.title, L.health.hover, ...L.health.rows.map((r) => tip(S(hrow(), ["w_full"], ["items_center"], ["gap", 8], ["py", 2], ["child", pill(r.pill)], ["child", grow(text(r.text, "plain", { cut: true }))]), r.hover)),
      L.health.note ? text(L.health.note.text, L.health.note.tone, { size: 13 }) : null, L.health.who ? text(L.health.who.text, L.health.who.tone, { size: 12.5 }) : null, tip(text(L.health.alarm.text, L.health.alarm.tone, { size: 12.5 }), L.health.alarm.hover)) : null;

    // the list a tile opened, in place
    const listEl = L.list ? S(vflex(), ["w_full"], ["p", 8], ["rounded", 10], ["bg", t.hover], ["gap", 2], ["child", text(L.list.title, "mute", { size: 12, bold: true })],
      ["children", L.list.rows.length ? L.list.rows.map(row) : [text("אין מה להראות", "mute")]]) : null;

    // folds below: topics and credit
    const sub = (s, first) => S(div(), ["mt", first ? 2 : 10], ["mb", 4], ["child", text(s.text, "plain", { bold: true })]);
    const bodyBlock = (b) => {
      if (b.kind === "none") return text(b.text, "mute");
      if (b.kind === "line") return text(b.text, b.tone);
      if (b.kind === "topic") return linked(S(vflex(), ["p", 5], ["child", text(b.title, "plain", { bold: true, cut: true })], ["child", text(b.status, b.tone === "plain" ? "mute" : b.tone, { size: 12.5, cut: false })]), b.url);   // #1362
      return null;
    };
    const fold = (f) => {
      const line = clickable(S(hrow(), ["w_full"], ["items_center"], ["py", 9], ["px", 4], ["gap", 8], ["border_b_1"], ["border_color", t.border],
        ["child", text(f.title, "plain", { bold: true })],
        ["child", S(hrow(), ["flex_1"], ["min_w", 0], ["truncate"], ["children", f.summary.map((s) => (s.text.trim() === "," ? S(text(",", "mute", { size: 13 }), ["ml", 5]) : text(s.text, s.tone === "plain" ? "mute" : s.tone, { size: 13 })))])],   // #3474: source order from the right; the comma keeps its space (visual() trims it)
        ["child", svgIcon(f.open ? "chevron-down" : "chevron-right", "dim", 14)]), "fold-" + f.id, () => this.toggle(f.id, f.open));
      return S(vflex(), ["w_full"], ["child", line], ...(f.open ? [["child", S(vflex(), ["pb", 12], ["children", f.body.map(bodyBlock).filter(Boolean)])]] : []));
    };

    // 7. #3957: the project rows, at the very end; a tap opens the sub-project rows (with none: the issues) in place; a tap on a sub row opens its issues
    const areaHead = (r, onTap) => tip(clickable(S(vflex(), ["w_full"], ["py", 5], ["px", 4], ["rounded", 8], ...(r.open ? [["bg", t.hover]] : []),
      ["child", text(r.name, "plain", { bold: true })], ["child", text(r.line, r.tone, { size: 12.5 })]), "area-" + r.key, onTap), r.hover);
    const areaList = (r) => [...r.items.map(row), ...(r.more ? [text(r.more, "mute", { size: 12.5 })] : []), ...(r.items.length ? [] : [text("אין משימות פתוחות", "mute")])];
    const subRow = (r) => S(vflex(), ["w_full"], ["child", areaHead(r, () => this.openSub(r.key))],
      ...(r.open ? [["child", S(vflex(), ["w_full"], ["px", 4], ["gap", 2], ["children", areaList(r)])]] : []));
    const areaRow = (r) => S(vflex(), ["w_full"], ["child", areaHead(r, () => this.openArea(r.key))],
      ...(r.open ? [["child", S(vflex(), ["w_full"], ["px", 12], ["gap", 2], ["children", [...(r.goal ? [text(r.goal, "mute", { size: 12.5 })] : []),
        ...(r.subs.length ? r.subs.map(subRow) : areaList(r))]])]] : []));
    const areasEl = L.areas ? card(L.areas.title, L.areas.hover, ...L.areas.rows.map(areaRow), L.areas.note ? text(L.areas.note.text, L.areas.note.tone, { size: 12.5 }) : null) : null;

    const footer = L.footer ? S(hflex(), ["items_center"], ["gap", 6], ["pt", 12], ["child", svgIcon("clock", L.footer.tone, 13)], ["child", text(L.footer.text, L.footer.tone, { size: 13 })]) : null;
    const blocks = [headline, tiles, listEl, stripEl, needsEl, workEl, barEl, budgetEl, healthEl].filter(Boolean);
    const content = S(vflex(), ["w_full"], ["p", PAD], ["gap", 12], ...blocks.map((k) => ["child", k]),
      ...(L.folds.length && !this.lite ? [["child", S(vflex(), ["w_full"], ["children", L.folds.map(fold)])]] : []), ...(areasEl ? [["child", areasEl]] : []), ...(footer ? [["child", footer]] : []));
    // #3409: the question dialog over the panel (FALLBACK: it shows the card; every button opens that exact card in the console, nothing is answered or stored here)
    const D = L.dialog;
    if (!D && this.dialog != null) this.dialog = null;   // the card is gone (answered, or the list shrank): back to the panel, and it does not come back by itself
    const box = (b) => S(vflex(), ["w_full"], ["p", 8], ["gap", 2], ["rounded", 10], ["bg", t.hover], ["child", text(b.label, "mute", { size: 12, bold: true })], ["child", text(b.text, "plain", { size: 13 })]);
    const optBtn = (o) => linked(S(hrow(), ["w_full"], ["items_center"], ["gap", 8], ["p", 8], ["rounded", 10], ["bg", t.hover], ["child", text(String(o.n), "mute", { size: 12.5 })], ["child", grow(text(o.text, "plain", { size: 13.5 }))]), o.url);   // no accent: a button here is only a way into the console, not an answer
    const nav = (txt, to, id) => (to == null ? text(txt, "dim", { size: 13 }) : clickable(text(txt, "run", { size: 13 }), id, () => this.openDialog(to)));
    const dialog = D ? tip(S(vflex(), ["w_full"], ["p", PAD], ["gap", 8],
      ["child", S(hrow(), ["w_full"], ["items_center"], ["gap", 8], ["child", text(D.kind, "need", { size: 12.5, bold: true })], ["child", grow(text(D.waits, "mute", { size: 12.5 }))], ["child", text(D.position, "mute", { size: 12.5 })],
        ["child", clickable(text(D.closeText, "run", { size: 13 }), "dialog-close", () => { this.dialog = null; this.cx.notify(); })])],
      ["child", text(D.title, "plain", { size: 16, bold: true })],
      ...D.details.map((d) => ["child", text(d, "mute", { size: 13 })]),
      ["child", box(D.recommended)], ["child", box(D.why)], ["child", box(D.whyYou)], ["child", box(D.blocks)],
      ...D.options.map((o) => ["child", optBtn(o)]),
      ["child", text(D.notice, "mute", { size: 12 })],
      ["child", S(hrow(), ["w_full"], ["items_center"], ["justify_between"], ["gap", 8], ["child", nav(D.prevText, D.prev, "dialog-prev")], ["child", linked(text(D.other.text, "run", { size: 13 }), D.other.url)],
        ["child", linked(text(D.detailsLink.text, "run", { size: 13 }), D.detailsLink.url)], ["child", nav(D.nextText, D.next, "dialog-next")])]), D.hover) : null;
    const scroll = S(D ? dialog : content, ["id", "factory-scroll"], ["flex_1"], ["min_h", 0], ["overflow_y_scrollbar"]);
    this.rendering = false;
    if (later) this.cx.spawn(async (cx) => { cx.notify(); });   // the hovers still missing are drawn by the next pass
    return S(vflex(), ["size_full"], ["bg", t.surface], ["text_size", 13.5], ["text_color", t.foreground], ["child", header], ...(this.menu ? [["child", menu]] : []), ["child", scroll]);
  }
}
