// factory board herdr-app view (#1119, #1233): read-only 'Calm rows'. Reads the local board.json (the watchdog writes it) every 60 s and herdr's live agents().
// board.js layout() decides WHAT is shown (text + tone); this file only maps tones to theme tokens and draws. Nothing here writes, runs or fetches anything;
// links (#1233: tasks, PRs, issues, questions, agents) and the Answer button open an https address in the browser, the only action; no Link API = plain text.
// BOARD is the board.json path; install.sh replaces the placeholder (C:/... form on Windows). Unreplaced = file absent = '? No board data'.
// Namespace imports: a name that herdr-app does not export is undefined (and its part degrades) instead of failing the whole module.
import * as kit from "gpui-kit";
import * as base from "gpui-base";
import * as H from "herdr";
import { layout } from "./board.js";
const BOARD = "__BOARD_JSON__";
const UI_KEY = "factory-board.ui";
const { View, div } = kit;
const ICONS = "mods/workspace-chrome/";
const PANEL_W = 320, PAD = 14;

// Style calls: ['method', ...args]. A method the API does not have is skipped (the panel is plainer, never blank).
const S = (el, ...calls) => { for (const [m, ...a] of calls) if (el && typeof el[m] === "function") el = el[m](...a); return el; };
const hflex = () => (typeof base.h_flex === "function" ? base.h_flex() : S(div(), ["flex"], ["flex_row"]));
const vflex = () => (typeof base.v_flex === "function" ? base.v_flex() : S(div(), ["flex"], ["flex_col"]));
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
    cx.timer.every(60000, (cx) => this.refresh(cx));
    this.refresh(cx);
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

    const text = (s, tone = "plain", o = {}) => S(div(), ["text_color", col(tone)], ["text_size", o.size || 13.5], ...(o.bold ? BOLD : []), ...(o.cut ? [["truncate"]] : []), ["child", s]);
    const pill = (p) => {
      const c = col(p.tone), solid = ["need", "run", "done", "stuck"].includes(p.tone);
      return S(div(), ["flex"], ["items_center"], ["flex_none"], ["h", 20], ["px", 9], ["rounded", 10], ["bg", solid ? c + "26" : t.hover], ["text_color", c], ["text_size", 12.5], ...BOLD, ["child", p.text]);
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
      ? S(Link.new("factory-link-" + ++linkN), ["href", url], ["child", S(hflex(), ["w_full"], ["items_center"], ["gap", 6], ["child", grow(el)], ["child", text("↗", "mute", { size: 12.5 })])])
      : el);

    // header: title + sections menu button
    const menuBtn = clickable(S(div(), ["flex"], ["items_center"], ["justify_center"], ["h", 28], ["min_w", 32], ["rounded", 8], ["text_color", col("mute")], ["text_size", 16], ["child", "⋯"]),
      "factory-menu", () => { this.menu = !this.menu; this.cx.notify(); });
    const header = S(hflex(), ["w_full"], ["h", 36], ["flex_none"], ["items_center"], ["justify_between"], ["pl", 12], ["pr", 6], ["border_b_1"], ["border_color", t.border],
      ["child", text(L.header.title, "mute", { size: 13 })], ["child", menuBtn]);
    const menu = S(vflex(), ["w_full"], ["p", 8], ["gap", 2], ["bg", t.surface], ["border_b_1"], ["border_color", t.border],
      ["child", text("Sections", "mute", { size: 13, bold: true })],
      ["children", L.sections.map((s) => clickable(S(div(), ["flex"], ["gap", 8], ["py", 4], ["child", text(s.mark || " ", "plain", { size: 13.5 })], ["child", text(s.title, s.shown ? "plain" : "dim")]),
        "section-" + s.id, () => this.toggleSection(s.id)))]);

    // headline + Answer button
    const answer = L.headline.answer
      ? (Link && typeof Link.new === "function"
        ? S(Link.new("factory-answer"), ["href", L.headline.answer], ["child", S(div(), ["flex"], ["items_center"], ["h", 32], ["px", 14], ["rounded", 10], ["bg", t.solid], ["text_color", t.solid_foreground], ["text_size", 13.5], ...BOLD, ["child", "Answer"])])
        : text("see the questions issue", "mute", { size: 13 }))
      : null;
    const headline = S(hflex(), ["w_full"], ["items_center"], ["justify_between"], ["gap", 10], ["child", grow(text(L.headline.text, L.headline.tone, { size: 19, bold: true }))], ...(answer ? [["child", S(div(), ["flex_none"], ["child", answer])]] : []));

    // health line
    const healthItem = (i) => {
      const inner = i.key === "five_h" || i.key === "week"
        ? S(hflex(), ["items_center"], ["gap", 6], ["child", text(i.label, "mute", { size: 13 })], ["child", bar(i.pct, 44, 6)], ["child", text(i.text, i.tone, { size: 13 })])
        : text(i.text, i.tone === "plain" ? "mute" : i.tone, { size: 13 });
      return i.opens ? clickable(inner, "health-" + i.key, () => this.openFold(i.opens)) : inner;
    };
    const health = L.health.length ? S(hflex(), ["flex_wrap"], ["items_center"], ["gap_x", 14], ["gap_y", 6], ["children", L.health.map(healthItem)]) : null;

    // running tasks (first screen): '#n title', state pill, link
    const runRow = (r) => linked(S(hflex(), ["w_full"], ["items_center"], ["gap", 8], ["py", 3], ["child", grow(text(r.text, "plain", { cut: true }))], ["child", pill(r.pill)]), r.url);
    const lanes = L.lanes ? S(vflex(), ["w_full"], ["gap", 2], ["child", text(L.lanes.text, L.lanes.tone, { size: 13, bold: true })], ...(L.lanes.reason ? [["child", text(L.lanes.reason, "mute", { size: 12.5 })]] : [])) : null;
    const glance = L.glance && L.glance.length ? S(vflex(), ["w_full"], ["gap", 2], ["children", L.glance.map(row => S(hflex(), ["flex_wrap"], ["gap_x", 12], ["children", row.map(x => text(x.text, x.tone === "plain" ? "mute" : x.tone, { size: 13 }))]))]) : null;
    const running = L.running ? S(vflex(), ["w_full"], ["gap", 2],
      ["child", text(L.running.title, "mute", { size: 13, bold: true })],
      ...(L.running.note ? [["child", text(L.running.note, L.running.tone, { size: 13 })]] : []),
      ["children", L.running.rows.map(runRow)],
      ...(L.running.more ? [["child", text(L.running.more, "mute", { size: 12.5 })]] : [])) : null;

    // project rows
    const project = (p) => {
      const line1 = S(hflex(), ["items_center"], ["gap", 8], ["child", mark(p.mark)],
        ["child", S(hflex(), ["items_center"], ["gap", 6], ["flex_1"], ["min_w", 0], ["child", text(p.name, "plain", { bold: true, cut: true })], ...(p.kind && p.kind !== p.name ? [["child", text(p.kind, "mute", { size: 12.5 })]] : []))],
        ["child", p.tip ? S(pill(p.pill), ["tooltip", p.tip]) : pill(p.pill)]);
      const line2 = S(hflex(), ["flex_wrap"], ["pl", 23], ["gap_x", 12], ["gap_y", 2],
        ["children", p.meta.map((m) => text(m.text, m.tone === "plain" ? "mute" : m.tone, { size: 13, bold: m.bold }))]);
      return S(vflex(), ["w_full"], ["py", 8], ["px", 4], ["gap", 4], ["border_b_1"], ["border_color", t.border], ["child", line1], ["child", line2]);
    };

    // folds
    const sub = (s, first) => S(div(), ["mt", first ? 2 : 10], ["mb", 4], ["child", text(s.text, "plain", { bold: true })]);
    const item = (...kids) => S(hflex(), ["items_center"], ["gap", 8], ["p", 5], ...kids.map((k) => ["child", k]));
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
        return linked(S(vflex(), ["p", 5], ["child", S(hflex(), ["items_center"], ["gap", 8], ["child", grow(text(b.name, "plain", { bold: true, cut: true }))], ["child", pill(b.pill)])],
          ["child", S(div(), ["pl", 0], ["child", text(b.title ? `${b.where}: ${b.title}` : b.nolink ? `${b.where}: ${b.nolink}` : b.where, "mute", { size: 12.5, cut: true })])]), b.url);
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
      const line = clickable(S(hflex(), ["w_full"], ["items_center"], ["py", 9], ["px", 4], ["gap", 8], ["border_b_1"], ["border_color", t.border],
        ["child", text(f.title, "plain", { bold: true })],
        ["child", S(hflex(), ["flex_1"], ["min_w", 0], ["justify_end"], ["truncate"], ["children", f.summary.map((s) => text(s.text, s.tone === "plain" ? "mute" : s.tone, { size: 13 }))])],
        ["child", f.open ? icon("chevron-down", "⌄", "dim", 14) : icon("chevron-right", "›", "dim", 14)]), "fold-" + f.id, () => this.toggle(f.id, f.open));
      return S(vflex(), ["w_full"], ["child", line], ...(f.open ? [["child", body(f)]] : []));
    };

    const footer = S(hflex(), ["items_center"], ["gap", 6], ["pt", 12], ["child", icon("clock", "◷", L.footer.tone, 13)], ["child", text(L.footer.text, L.footer.tone, { size: 13 })]);
    const projects = L.projects.length ? S(vflex(), ["w_full"], ["border_t_1"], ["border_color", t.border], ["children", L.projects.map(project)]) : null;
    const content = S(vflex(), ["w_full"], ["p", PAD], ["gap", 10],
      ["child", headline], ...(health ? [["child", health]] : []), ...(lanes ? [["child", lanes]] : []), ...(glance ? [["child", glance]] : []), ...(running ? [["child", running]] : []), ...(projects ? [["child", projects]] : []),
      ...(L.folds.length ? [["child", S(vflex(), ["w_full"], ["children", L.folds.map(fold)])]] : []), ["child", footer]);
    const scroll = S(content, ["id", "factory-scroll"], ["flex_1"], ["min_h", 0], ["overflow_y_scrollbar"]);
    return S(vflex(), ["size_full"], ["bg", t.surface], ["text_size", 13.5], ["text_color", t.foreground], ["child", header], ...(this.menu ? [["child", menu]] : []), ["child", scroll]);
  }
}
