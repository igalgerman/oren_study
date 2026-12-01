#!/usr/bin/env node
/* #879 prints a fresh VAPID key pair for the console's Web Push (nothing is written, nothing is sent).
   Owner step: put the two values in Cloudflare Pages > oren-game > Settings > Variables and Secrets (type Secret):
   VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY (optional VAPID_SUBJECT = mailto:you@example.com). Undo: delete the two secrets (the console then shows no notification button).
   Without the two secrets the worker sends no push and the page shows no button. */
const c = require('crypto');
const { privateKey } = c.generateKeyPairSync('ec', { namedCurve: 'prime256v1' });
const j = privateKey.export({ format: 'jwk' });
const pub = Buffer.concat([Buffer.from([4]), Buffer.from(j.x, 'base64url'), Buffer.from(j.y, 'base64url')]).toString('base64url');
console.log('VAPID_PUBLIC_KEY=' + pub);
console.log('VAPID_PRIVATE_KEY=' + j.d);
