/* #791 the kid-name tokens for the node voice tools (pregen.js, voicecheck.js, the voice-audit test); the same rules as
   oren2/kidname.py over the same table (oren2/kidname.json). Real forms: env KID_NAME (the secret, JSON); unset = the dummy.
   buildKind(): what the last build_talents.py filled in ('real' | 'dummy' | ''), from oren2/.build-stamp. Nothing here prints a form. */
const fs = require('fs'), path = require('path');
const ROOT = path.resolve(__dirname, '..', '..');                  // oren2/
const TABLE = JSON.parse(fs.readFileSync(path.join(ROOT, 'kidname.json'), 'utf8')).tokens;
const TOKEN = /\{\{(KID_NAME(?:_[A-Z]+)?)(?:\|([^{}|]*))?\}\}/g;
const dummy = () => Object.fromEntries(Object.values(TABLE).map(t => [t.key, t.dummy]));
function forms(env = process.env) {
  const raw = String(env.KID_NAME || '').trim(); if (!raw) return { forms: dummy(), kind: 'dummy' };
  let got = null; try { got = JSON.parse(raw); } catch (e) {}
  const keys = Object.values(TABLE).map(t => t.key);
  if (!got || typeof got !== 'object' || keys.some(k => typeof got[k] !== 'string' || !got[k].trim())) throw new Error('KID_NAME secret is not JSON with the keys ' + keys.join(', ') + ' (#791)');
  return { forms: Object.fromEntries(keys.map(k => [k, got[k]])), kind: 'real' };
}
function fill(s, f) {
  const out = String(s).replace(TOKEN, (m, name, pre = '') => { const t = TABLE[name];
    if (!t) throw new Error('unknown kid-name token {{' + name + '}} (#791, kidname.json)');
    if (pre && !t.prefixes.includes(pre)) throw new Error('prefix not in the kidname.json list of {{' + name + '}} (#791)');
    return pre + f[t.key]; });
  if (out.includes('{{KID_NAME')) throw new Error('a malformed kid-name token is left (#791)');
  return out;
}
const buildKind = (root = ROOT) => { try { return fs.readFileSync(path.join(root, '.build-stamp'), 'utf8').split(/\s+/)[1] || ''; } catch (e) { return ''; } };
const REFUSE = 'refused (#791): the built page or the voice list has the dummy kid name, so nothing is uploaded (the job builds with the KID_NAME secret)';
module.exports = { TABLE, dummy, forms, fill, buildKind, REFUSE };
