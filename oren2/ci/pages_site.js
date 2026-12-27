// #6242 the website the way Cloudflare Pages serves it, for the PR preview (local_preview.js) and the tests: a path excluded in _routes.json is answered from the
// upload folder (cf/dist/site, made by make_worker.py) and never reaches the worker; every other path goes to the worker. Same answers as Cloudflare's own asset server
// (checked with `wrangler pages dev`): headers from _headers over its defaults, /index.html -> 308 /, an unknown file -> 404.html with status 404, and with no 404.html the page with 200.
const fs = require('fs'), path = require('path');
const match = (rule, p) => rule.endsWith('*') ? p.startsWith(rule.slice(0, -1)) : p === rule;

// dir: the upload folder; worker: { fetch(req, env, ctx) }. -> the same shape. down: the worker is used up and the project fails open: every path goes to the files.
function site(dir, worker, down = false) {
  const files = new Map(); for (const f of fs.readdirSync(dir, { recursive: true })) { const x = path.join(dir, f); if (fs.statSync(x).isFile()) files.set('/' + f.split(path.sep).join('/'), fs.readFileSync(x)); }
  const own = ['/_worker.js', '/_routes.json', '/_headers'], R = JSON.parse(files.get('/_routes.json')), H = {}; let cur;
  for (const l of String(files.get('/_headers')).split('\n')) if (/^\S/.test(l)) cur = H[l.trim()] = {}; else if (l.trim()) { const i = l.indexOf(':'); cur[l.slice(0, i).trim().toLowerCase()] = l.slice(i + 1).trim(); }
  const asset = (req, p) => {
    const h = { 'access-control-allow-origin': '*', 'referrer-policy': 'strict-origin-when-cross-origin' };
    if (p === '/index.html') return new Response(null, { status: 308, headers: { ...h, location: '/' + new URL(req.url).search } });
    const hit = own.includes(p) ? null : files.get(p === '/' ? '/index.html' : p), page = hit || files.get('/404.html') || files.get('/index.html'), status = hit || !files.get('/404.html') ? 200 : 404;
    Object.assign(h, { 'x-content-type-options': 'nosniff', 'content-type': hit && p !== '/' ? 'application/octet-stream' : 'text/html; charset=utf-8', 'cache-control': status === 404 ? 'no-store' : 'public, max-age=0, must-revalidate' });
    for (const rule in H) if (match(rule, p)) Object.assign(h, H[rule]);
    return new Response(req.method === 'HEAD' ? null : page, { status, headers: h });
  };
  return { fetch: async (req, env, ctx) => { const p = new URL(req.url).pathname;
    return !down && R.include.some(r => match(r, p)) && !R.exclude.some(r => match(r, p)) ? worker.fetch(req, env, ctx) : asset(req, p); } };
}
module.exports = { site };
