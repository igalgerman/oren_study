// factory board herdr-app view (#1119, #1233): read-only. Reads the local board.json (watchdog writes it) every 60 s.
// BOARD is the board.json path; install.sh replaces the placeholder (C:/... form on Windows). Unreplaced = file absent = '? unknown'.
import { View, div } from "gpui-kit";
import { v_flex } from "gpui-base";
import { readTextFile, theme } from "herdr";
import { render as boardRows } from "./board.js";
const BOARD = "__BOARD_JSON__";

export default class FactoryBoard extends View {
  init(_props, cx) {
    this.board = null;
    cx.timer.every(60000, (cx) => this.refresh(cx));
    this.refresh(cx);
  }
  refresh(cx) {
    cx.spawn(async (cx) => {
      try { this.board = JSON.parse(await readTextFile(BOARD)); } catch { this.board = null; }
      cx.notify();
    });
  }
  render() {
    const t = theme();
    const color = { red: t.blocked, green: t.done, unknown: t.unknown, plain: t.foreground };
    return v_flex().size_full().p(10).gap(4).bg(t.surface).text_size(13)
      .children(boardRows(this.board, Date.now() / 1000).map((r) =>
        div().text_color(color[r.tone]).child(`${r.label}  ${r.text}`)));
  }
}
