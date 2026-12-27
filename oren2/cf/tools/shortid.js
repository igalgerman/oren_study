/* #5770 what the voice tools print in CI instead of text: a short id of a sentence or word (the same in every tool), and an error without its message. */
const crypto = require('crypto');
const sid = t => crypto.createHash('sha1').update(String(t)).digest('hex').slice(0, 8);
const errLine = e => [(e && e.name) || 'error', (e && e.code) || '', ...String((e && e.stack) || '').split('\n').filter(l => /^\s+at /.test(l)).slice(0, 6)].filter(Boolean).join('\n');
module.exports = { sid, errLine };
