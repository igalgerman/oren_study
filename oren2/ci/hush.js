// #5924: the live walks run on the real build, and their lines go to public CI logs and issues: no text of the game (it can hold the real name).
module.exports = { hush: s => String(s).replace(/[\u0590-\u05FF]+/g, '…') };
