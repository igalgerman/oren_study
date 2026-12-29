// #5558 (CI run of 24 Dec): the fake test clock (mute.js) took the calendar day anew at EVERY page load, so when real midnight fell
// inside a suite, a later page saw "tomorrow" and dropped the path an earlier page had saved (day-path '#677 old save').
// Here the page's init script runs in a sandbox whose "real" clock we set. clock-ok: no real date is read.
const vm = require('vm');
const L = require('./lib');
const { CLOCK, args } = require('./mute.js');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const load = realNow => {                       // one page load at that real moment: what the page then calls "now"
  const Real = class extends Date { constructor(...a) { super(...(a.length ? a : [realNow])); } static now() { return realNow; } };
  const box = { window: {}, Date: Real };
  vm.runInNewContext('(' + CLOCK + ')(...' + JSON.stringify(args()) + ')', box);
  const d = new box.window.Date(); return [d.getDate(), d.getHours()].join(' ');
};
const today = new Date(), at = (dd, h, m) => new Date(today.getFullYear(), today.getMonth(), today.getDate() + dd, h, m).getTime();
const before = load(at(0, 23, 59)), after = load(at(1, 0, 1));
const want = today.getDate() + ' 10';
ok('#5558 a page loaded before real midnight and one loaded after it are on the same day (the day the suite started), both at 10:00', before === want && after === want, JSON.stringify({ before, after, want }));
L.finish('clockday', res);
