#!/usr/bin/env python3
"""#3730 build the console's own Pages worker: only the console (page, /api/console/*, /mcp + OAuth, the GitHub hook), no game route.
Reads tools/console/ only (no game file); writes the bundle to CONSOLE_WORKER_OUT (default tools/console/dist/_worker.js).
Usage: python3 tools/console/make_console_worker.py"""
import json, os, pathlib, sys

CON = pathlib.Path(__file__).resolve().parent

def build():
    js = (CON / "worker_part.js").read_text(encoding="utf-8")
    page = "const CON_PAGE=" + json.dumps((CON / "console_page.html").read_text(encoding="utf-8"), ensure_ascii=False) + ";"
    page += "const CON_SW=" + json.dumps((CON / "console_sw.js").read_text(encoding="utf-8"), ensure_ascii=False) + ";"
    part = (CON / "console_part.js").read_text(encoding="utf-8").replace("/*CONSOLE_PAGE*/", page)
    js = js.replace("/*CONSOLE_PART*/", part).replace("/*GHHOOK_PART*/", (CON / "ghhook_part.js").read_text(encoding="utf-8"))
    return js

def main():
    out = pathlib.Path(os.environ.get("CONSOLE_WORKER_OUT") or CON / "dist" / "_worker.js")
    out.parent.mkdir(parents=True, exist_ok=True)
    js = build()
    out.write_text(js, encoding="utf-8", newline="\n")
    print("console worker", len(js.encode()))

if __name__ == "__main__": main()
