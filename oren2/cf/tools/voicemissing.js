#!/usr/bin/env node
/* #400 Read-only report after pregen: how many kid sentences have no recording yet, and the short ids of the first 20 (#5770: never the text).
   Reads pregen's said.json and state.json and the site's aggregate voice check report.
   Prints to the log, adds the job summary in GitHub Actions
   ($GITHUB_STEP_SUMMARY) and `missing=<n>` + `text=<line>` to $GITHUB_OUTPUT (the deploy workflow posts the line
   as the 'voice-missing' commit status, the runner dashboard shows it). Always exits 0: missing audio is not a failure.
   Usage: node oren2/cf/tools/voicemissing.js        (PREGEN_DIR=... to read another folder)                        */
const path = require('path'), fs = require('fs'), os = require('os');
const { sid } = require('./shortid.js');
const DIR = process.env.PREGEN_DIR || path.join(os.homedir(), '.cache', 'oren-pregen');
const LIST = path.join(DIR, 'said.json'), STATE = path.join(DIR, 'state.json'), SHOW = 20;
const txt = x => typeof x === 'string' ? x : x.t, idOf = x => typeof x === 'string' ? x : x.v + '|' + x.r + '|' + x.t;   // as in pregen.js
const add = (f, s) => { if (f) try { fs.appendFileSync(f, s); } catch (e) {} };
async function main() {
  let L, st = {};
  try { L = JSON.parse(fs.readFileSync(LIST, 'utf8')); } catch (e) {
    console.log('voice missing: no sentence list yet (' + LIST + '); run pregen.js first');
    add(process.env.GITHUB_STEP_SUMMARY, '### Voice recordings\nno sentence list yet (pregen did not collect)\n'); return; }
  try { st = JSON.parse(fs.readFileSync(STATE, 'utf8')); } catch (e) {}
  const miss = L.filter(x => !(st.done || {})[idOf(x)]);
  // The pronunciation checker runs in a separate job with its own cache.
  let bad = null;
  try {
    const site = (process.env.SITE || 'https://oren-game.pages.dev').replace(/\/$/, '');
    const response = await fetch(site + '/api/tts/health', { signal: AbortSignal.timeout(5000) });
    if (response.ok) {
      const health = await response.json();
      if (Number.isSafeInteger(health.bad) && health.bad >= 0) bad = health.bad;
    }
  } catch (e) {}
  const day = new Date().toISOString().slice(0, 10), made = st.day === day ? st.newToday || 0 : 0;
  const dline = `voice ${day}: made ${made} · missing ${miss.length} · bad ${bad ?? 'unknown'}`;
  try { const f = path.join(DIR, 'daily.json'); let d = {}; try { d = JSON.parse(fs.readFileSync(f, 'utf8')); } catch (e) {} d[day] = { made, missing: miss.length, bad }; fs.writeFileSync(f, JSON.stringify(d)); } catch (e) {}
  /* #2942: said.json comes from the pregen cache; if pregen failed early it can be from an earlier run, so say its age in the summary */
  let age = ''; try { const h = (Date.now() - fs.statSync(LIST).mtimeMs) / 36e5; if (h > 24) age = `\n(sentence list is ${Math.round(h)} h old: pregen may have failed early)\n`; } catch (e) {}
  /* #3903 pregen stopped on the monthly voice cap this month: say so in the status the dashboard and the night report read */
  /* same month key as capAlarm() in pregen.js (YYYY-MM, UTC) */
  const capped = st.capMonth === new Date().toISOString().slice(0, 7) ? ' · monthly voice cap reached' : '';
  const line = `${miss.length} of ${L.length} kid sentences have no recording yet · ${dline}${capped}`;
  const top = miss.slice(0, SHOW).map(x => sid(txt(x)));   // #5770 counts and short ids only
  console.log('voice missing: ' + line + (miss.length > SHOW ? ` (first ${SHOW}):` : miss.length ? ':' : ''));
  if (top.length) console.log('  ' + top.join(' '));
  add(process.env.GITHUB_STEP_SUMMARY, `### Voice recordings\n${line}\n` + age + (top.length ? '\n' + top.join(' ') + '\n' : ''));
  add(process.env.GITHUB_OUTPUT, `missing=${miss.length}\ntext=${line}\n`);
}
main();
