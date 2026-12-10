// factory board herdr-app view (#1119, #1233): read-only 'Calm rows'. Reads the local board.json (the watchdog writes it) when it changes (file watch on its own small folder, #3398) and every 20 s as a fallback, and herdr's live agents().
// board.js layout() decides WHAT is shown (text + tone); this file only maps tones to theme tokens and draws. Nothing here writes, runs or fetches anything;
// links (#1233: tasks, PRs, issues, questions, agents) and the Answer button open an https address in the browser, the only action; no Link API = plain text.
// BOARD is the board.json path; install.sh replaces the placeholder (C:/... form on Windows). Unreplaced = file absent = '? No board data'.
// Namespace imports: a name that herdr-app does not export is undefined (and its part degrades) instead of failing the whole module.
import * as kit from "gpui-kit";
import * as base from "gpui-base";
import * as H from "herdr";
import { layout, visual } from "./board.js";
const BOARD = "__BOARD_JSON__";
const BOARD_DIR = BOARD.replace(/[\\/][^\\/]*$/, "");   // the folder that holds only board.json (#3398)
const UI_KEY = "factory-board.ui";
const { View, div } = kit;
const ICONS = "mods/workspace-chrome/";
const PANEL_W = 320, PAD = 14;

// Style calls: ['method', ...args]. A method the API does not have is skipped (the panel is plainer, never blank).
const S = (el, ...calls) => { for (const [m, ...a] of calls) if (el && typeof el[m] === "function") el = el[m](...a); return el; };
const hflex = () => (typeof base.h_flex === "function" ? base.h_flex() : S(div(), ["flex"], ["flex_row"]));
const vflex = () => (typeof base.v_flex === "function" ? base.v_flex() : S(div(), ["flex"], ["flex_col"]));
const hrow = () => S(hflex(), ["flex_row_reverse"]);   // #3474: right to left: the first child sits on the right
const grow = (el) => S(el, ["flex_1"], ["min_w", 0]);
const BOLD = [["font_bold"], ["font_semibold"]];

function colors(t) {
  return { need: t.ansi3, run: t.ansi4, done: t.ansi2, stuck: t.ansi1, unknown: t.unknown, plain: t.foreground, mute: t.muted, dim: t.dim, quiet: t.muted };
}

export default class FactoryBoard extends View {
  init(_props, cx) {
    this.cx = cx;
    this.board = null;
    this.ui = { open: {}, hidden: {} };
    this.menu = false;
    this.hist = 0;   // history timeline position: points back from the newest (not saved)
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
      try { this.board = JSON.parse(await H.readTextFile(BOARD)); } catch { this.board = null; }
      cx.notify();
    });
  }
  save() {
    try { if (typeof H.setShared === "function") H.setShared(UI_KEY, { open: this.ui.open, hidden: this.ui.hidden }); } catch { /* kept in memory */ }
    this.cx.notify();
  }
  toggle(id, isOpen) { this.ui.open = { ...this.ui.open, [id]: !isOpen }; this.save(); }
  openFold(id) { if (id) { this.ui.open = { ...this.ui.open, [id]: true }; this.save(); } }
  histMove(d) { this.hist = Math.max(0, (this.hist || 0) + d); this.cx.notify(); }   // layout() caps it at the oldest point
  toggleSection(id) { this.ui.hidden = { ...this.ui.hidden, [id]: !this.ui.hidden[id] }; this.save(); }

  render() {
    const t = H.theme(), C = colors(t);
    const col = (tone) => C[tone] || t.foreground;
    let agents = null;
    try { agents = typeof H.agents === "function" ? H.agents() : null; } catch { agents = null; }   // live: render runs again when it changes
    const L = layout(this.board, Date.now() / 1000, agents, { ...this.ui, hist: this.hist });

    const text = (s, tone = "plain", o = {}) => S(div(), ["text_color", col(tone)], ["text_size", o.size || 13.5], ...(o.bold ? BOLD : []), ...(o.cut ? [["truncate"]] : []), ["text_right"], ["child", visual(s)]);
    const pill = (p) => {
      const c = col(p.tone), solid = ["need", "run", "done", "stuck"].includes(p.tone);
      return S(div(), ["flex"], ["items_center"], ["flex_none"], ["h", 20], ["px", 9], ["rounded", 10], ["bg", solid ? c + "26" : t.hover], ["text_color", c], ["text_size", 12.5], ...BOLD, ["child", visual(p.text)]);
    };
    const icon = (name, glyph, tone, size) => {
      const color = col(tone);
      try {
        if (typeof kit.svg === "function") return S(kit.svg(`${ICONS}${name}.svg`), ["size", size], ["text_color", color], ["flex_none"], ...(name === "spinner" ? [["spin", 900]] : []));
      } catch { /* glyph below */ }
      return S(div(), ["flex_none"], ["text_color", color], ["text_size", size], ["child", glyph]);
    };
    const mark = (m) => m.kind === "spin" ? icon("spinner", "◌", m.tone, 15) : m.kind === "check" ? icon("circle-check", "✓", m.tone, 15)
      : m.kind === "dot" ? S(div(), ["flex_none"], ["w", 7], ["h", 7], ["rounded", 4], ["bg", m.tone === "quiet" ? t.dim : col(m.tone)], ["mx", 4])
      : S(div(), ["flex_none"], ["w", 15], ["text_color", col(m.tone)], ["text_size", 13.5], ...BOLD, ["child", m.glyph]);
    const bar = (pct, w, h) => S(div(), ["w", w], ["h", h], ["rounded", h / 2], ["bg", t.hover], ["flex_none"],
      ["child", pct == null ? div() : S(div(), ["h", h], ["rounded", h / 2], ["w", Math.max(0, Math.min(w, Math.round(w * pct / 100)))], ["bg", t.foreground + "99"])]);
    const clickable = (el, id, fn) => S(el, ["id", id], ["cursor_pointer"], ["on_click", fn]);
    // a link: the row opens an https address in the browser (the only action of the board). No Link API or no address = the row as it is.
    const Link = kit.Link || base.Link;
    let linkN = 0;
    // a linked row ends in a small arrow, so it looks different from a plain row (#1233 PC check of #1361)
    const linked = (el, url) => (url && Link && typeof Link.new === "function"
      ? S(Link.new("factory-link-" + ++linkN), ["href", url], ["child", S(hrow(), ["w_full"], ["items_center"], ["gap", 6], ["child", grow(el)], ["child", text("↗", "mute", { size: 12.5 })])])
      : el);

    // header: title + sections menu button
    const menuBtn = clickable(S(div(), ["flex"], ["items_center"], ["justify_center"], ["h", 28], ["min_w", 32], ["rounded", 8], ["text_color", col("mute")], ["text_size", 16], ["child", "⋯"]),
      "factory-menu", () => { this.menu = !this.menu; this.cx.notify(); });
    const header = S(hflex(), ["w_full"], ["h", 36], ["flex_none"], ["items_center"], ["justify_between"], ["pl", 6], ["pr", 12], ["border_b_1"], ["border_color", t.border],   // #3470: right to left: menu button on the left, title on the right
      ["child", menuBtn], ...(L.header.fresh ? [["child", text(L.header.fresh, "mute", { size: 12 })]] : []), ["child", text(L.header.title, "mute", { size: 13 })]);
    const menu = S(vflex(), ["w_full"], ["p", 8], ["gap", 2], ["bg", t.surface], ["border_b_1"], ["border_color", t.border],
      ["child", text("מדורים", "mute", { size: 13, bold: true })],
      ["children", L.sections.map((s) => clickable(S(div(), ["flex"], ["gap", 8], ["py", 4], ["child", text(s.mark || " ", "plain", { size: 13.5 })], ["child", text(s.title, s.shown ? "plain" : "dim")]),
        "section-" + s.id, () => this.toggleSection(s.id)))]);

    // headline: only the stale / missing message (a fresh board shows the tiles)
    const headline = L.view === "fresh" ? null : text(L.headline.text, L.headline.tone, { size: 19, bold: true });

    // #1802: six tiles, big value + short label + small sub; the Needs tile opens the first question, the others open their fold
    const spark = (vals) => S(hflex(), ["items_end"], ["gap", 1], ["h", 14], ["children", vals.map((v) => S(div(), ["w", 4], ["h", Math.max(2, Math.round(14 * v / 100))], ["bg", t.foreground + "66"]))]);
    const tileEl = (x) => {
      const inner = S(vflex(), ["min_w", 92], ["min_h", 76], ["flex_none"], ["p", 8], ["gap", 2], ["rounded", 10], ["bg", t.hover],
        ["child", text(x.label, "mute", { size: 12 })],
        ["child", text(x.value, x.tone, { size: 22, bold: true })],
        ["child", x.pct != null ? bar(x.pct, 76, 4) : div()],
        ["child", S(vflex(), ["gap", 1], ...(x.sub ? [["child", text(x.sub, x.subTone === "mute" ? "mute" : x.subTone, { size: 11.5 })]] : []), ...(x.trend ? [["child", text(x.trend, "mute", { size: 11.5 })]] : []), ...(x.spark ? [["child", spark(x.spark)]] : []))]);
      const withTip = (el) => (x.age ? S(el, ["tooltip", visual(x.age)]) : el);   // #3398: hover says how old the number is
      if (x.url && Link && typeof Link.new === "function") return withTip(S(Link.new("factory-answer"), ["href", x.url], ["child", inner]));
      return withTip(x.opens ? clickable(inner, "tile-" + x.key, () => this.openFold(x.opens)) : inner);
    };
    const tiles = L.tiles && L.tiles.length ? S(hrow(), ["w_full"], ["flex_wrap"], ["gap", 8], ["children", L.tiles.map(tileEl)]) : null;

    // #2967: the credit pace end, in words, under the tiles; the tile sub and trend are stacked so neither wraps beside the other
    const lines = (L.lines || []).length ? S(vflex(), ["w_full"], ["gap", 3], ["children", L.lines.map((x) => text(x.text, x.tone, { size: 13 }))]) : null;

    // running tasks (first screen): '#n title', state pill, link
    const runRow = (r) => linked(S(hrow(), ["w_full"], ["items_center"], ["gap", 8], ["py", 3], ["child", grow(text(r.text, "plain", { cut: true }))], ["child", pill(r.pill)]), r.url);
    const runNote = L.runNote ? text(L.runNote.text, L.runNote.tone, { size: 13 }) : null;

    // project rows
    const project = (p) => {
      const line1 = S(hrow(), ["items_center"], ["gap", 8], ["child", mark(p.mark)],
        ["child", S(hrow(), ["items_center"], ["gap", 6], ["flex_1"], ["min_w", 0], ["child", text(p.name, "plain", { bold: true, cut: true })], ...(p.kind && p.kind !== p.name ? [["child", text(p.kind, "mute", { size: 12.5 })]] : []))],
        ["child", p.tip ? S(pill(p.pill), ["tooltip", visual(p.tip)]) : pill(p.pill)]);
      const line2 = S(hflex(), ["flex_wrap"], ["pl", 23], ["gap_x", 12], ["gap_y", 2],
        ["children", p.meta.map((m) => text(m.text, m.tone === "plain" ? "mute" : m.tone, { size: 13, bold: m.bold }))]);
      return S(vflex(), ["w_full"], ["py", 8], ["px", 4], ["gap", 4], ["border_b_1"], ["border_color", t.border], ["child", line1], ["child", line2], ["children", (p.rows || []).map(runRow)], ...(p.more ? [["child", text(p.more, "mute", { size: 12.5 })]] : []));
    };

    // folds
    const sub = (s, first) => S(div(), ["mt", first ? 2 : 10], ["mb", 4], ["child", text(s.text, "plain", { bold: true })]);
    const item = (...kids) => S(hrow(), ["items_center"], ["gap", 8], ["p", 5], ...kids.map((k) => ["child", k]));
    const bodyBlock = (b, first, all) => {
      if (b.kind === "sub") return sub(b, first);
      if (b.kind === "none") return text(b.text, "mute");
      if (b.kind === "line") return text(b.text, b.tone);
      if (b.kind === "question" || b.kind === "alarm") {
        const row = S(item(mark(b.mark), grow(text(b.text, b.kind === "alarm" ? "stuck" : "plain", { cut: false })), text(b.from || b.since || "", "mute", { size: 12.5 })), ["items_start"]);
        if (b.kind === "alarm") return S(vflex(), ["child", row], ["children", [b.what, b.detail, b.todo].filter(Boolean).map((x) => S(text(x, "mute", { size: 12.5 }), ["pl", 28], ["pb", 3]))]);
        return linked(row, b.url);
      }
      if (b.kind === "agent") {
        return linked(S(vflex(), ["p", 5], ["child", S(hrow(), ["items_center"], ["gap", 8], ["child", grow(text(b.name, "plain", { bold: true, cut: true }))], ["child", pill(b.pill)])],
          ["child", S(div(), ["pl", 0], ["child", text(b.title || b.nolink ? `${b.where}: ${[b.title, b.nolink].filter(Boolean).join(', ')}` : b.where, "mute", { size: 12.5, cut: true })])]), b.url);
      }
      if (b.kind === "topic") return linked(S(vflex(), ["p", 5], ["child", text(b.title, "plain", { bold: true, cut: true })], ["child", text(b.status, b.tone === "plain" ? "mute" : b.tone, { size: 12.5, cut: false })]), b.url);   // #1362
      if (b.kind === "prstate") return null;   // grouped below
      if (b.kind === "pr") return linked(item(grow(text(b.text, "plain", { cut: true })), pill(b.pill)), b.url);
      if (b.kind === "issue") return linked(item(text(String(b.rank), "dim"), grow(text(b.text, "plain", { cut: true })), text(b.p || "", "mute", { size: 12.5 })), b.url);
      if (b.kind === "nav") {
        const btn = (label, on, id, d) => (on ? clickable(S(div(), ["flex"], ["items_center"], ["justify_center"], ["h", 28], ["min_w", 36], ["rounded", 8], ["bg", t.hover], ["text_size", 16], ["child", label]), id, () => this.histMove(d))
          : S(div(), ["flex"], ["items_center"], ["justify_center"], ["h", 28], ["min_w", 36], ["text_color", col("dim")], ["text_size", 16], ["child", label]));
        return S(hflex(), ["items_center"], ["justify_between"], ["py", 4], ["child", btn("‹", b.back, "hist-back", 1)], ["child", text(b.text, "plain", { bold: true })], ["child", btn("›", b.fwd, "hist-fwd", -1)]);
      }
      if (b.kind === "more") return text(b.text, "mute", { size: 13 });
      if (b.kind === "meter") {
        return S(vflex(), ["gap", 4], ["py", 4], ["child", S(hflex(), ["justify_between"], ["child", text(b.label, "plain")], ["child", text(b.text, b.tone, { bold: true })])],
          ["child", bar(b.pct, PANEL_W - 2 * PAD, 6)], ...(b.reset ? [["child", text(b.reset, b.resetTone, { size: 12.5 })]] : []));
      }
      if (b.kind === "stat") return S(hflex(), ["items_center"], ["justify_between"], ["p", 5], ["child", text(b.label, "plain")],
        ["child", S(hflex(), ["items_center"], ["gap", 8], ["child", text(b.value, b.tone, { bold: true })], ["child", text(b.trend, "mute", { size: 12.5 })])]);
      return null;
    };
    const body = (f) => {
      const out = [], pills = f.body.filter((b) => b.kind === "prstate");
      f.body.forEach((b, i) => {
        if (b.kind === "prstate") return;
        out.push(bodyBlock(b, i === 0, f.body));
        if (b.kind === "sub" && b.text === "Pull requests" && pills.length) out.push(S(hflex(), ["flex_wrap"], ["gap", 6], ["pb", 4], ["children", pills.map((p) => pill(p))]));
      });
      return S(vflex(), ["pb", 12], ["children", out.filter(Boolean)]);
    };
    const fold = (f) => {
      const line = clickable(S(hrow(), ["w_full"], ["items_center"], ["py", 9], ["px", 4], ["gap", 8], ["border_b_1"], ["border_color", t.border],
        ["child", text(f.title, "plain", { bold: true })],
        ["child", S(hrow(), ["flex_1"], ["min_w", 0], ["truncate"], ["children", f.summary.map((s) => (s.text.trim() === "," ? S(text(",", "mute", { size: 13 }), ["ml", 5]) : text(s.text, s.tone === "plain" ? "mute" : s.tone, { size: 13 })))])],   // #3474: source order from the right; the comma keeps its space (visual() trims it)
        ["child", f.open ? icon("chevron-down", "⌄", "dim", 14) : icon("chevron-right", "›", "dim", 14)]), "fold-" + f.id, () => this.toggle(f.id, f.open));
      return S(vflex(), ["w_full"], ["child", line], ...(f.open ? [["child", body(f)]] : []));
    };

    const footer = S(hflex(), ["items_center"], ["gap", 6], ["pt", 12], ["child", icon("clock", "◷", L.footer.tone, 13)], ["child", text(L.footer.text, L.footer.tone, { size: 13 })]);
    const projects = L.projects.length ? S(vflex(), ["w_full"], ["border_t_1"], ["border_color", t.border], ["children", L.projects.map(project)]) : null;
    const content = S(vflex(), ["w_full"], ["p", PAD], ["gap", 10],
      ...(headline ? [["child", headline]] : []), ...(tiles ? [["child", tiles]] : []), ...(lines ? [["child", lines]] : []), ...(runNote ? [["child", runNote]] : []), ...(projects ? [["child", projects]] : []),
      ...(L.folds.length ? [["child", S(vflex(), ["w_full"], ["children", L.folds.map(fold)])]] : []), ["child", footer]);
    const scroll = S(content, ["id", "factory-scroll"], ["flex_1"], ["min_h", 0], ["overflow_y_scrollbar"]);
    return S(vflex(), ["size_full"], ["bg", t.surface], ["text_size", 13.5], ["text_color", t.foreground], ["child", header], ...(this.menu ? [["child", menu]] : []), ["child", scroll]);
  }
}
