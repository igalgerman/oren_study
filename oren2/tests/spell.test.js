// fullSpell (nikud -> Israeli full spelling, sent to the Google voice): known words, Academy rules plus common exceptions.
// Wrong spellings change meaning (שנים/שיניים, ברכה/בריכה), so the voice says the wrong word.
const L = require('./lib');
const fs = require('fs'), path = require('path');
const src = fs.readFileSync(path.join(L.ROOT, 'index.html'), 'utf8');
const nm = src.match(/function numWords[\s\S]*?\nwindow.__numWords=numWords;/);
const m = src.match(/function fullSpell\(str(?:,keep)?\)\{[\s\S]*?\nwindow.__fullSpell=fullSpell;/);
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const W = [
  ['שֻׁלְחָן','שולחן'],['אֹזֶן','אוזן'],['כֻּלָּם','כולם'],['מִלָּה','מילה'],['צִפּוֹר','ציפור'],['תִּינוֹק','תינוק'],['בְּרֵכָה','בריכה'],['אַרְיֵה','אריה'],
  ['אִמָּא','אמא'],['שָׁמַיִם','שמיים'],['צָהֳרַיִם','צהריים'],['אוּנִיבֶרְסִיטָה','אוניברסיטה'],['שִׁנַּיִם','שיניים'],['מִסְפָּרַיִם','מספריים'],['יָדַיִם','ידיים'],['אוֹפַנַּיִם','אופניים'],
  ['מִשְׁקָפַיִם','משקפיים'],['מִכְנָסַיִם','מכנסיים'],['רַגְלַיִם','רגליים'],['עֵינַיִם','עיניים'],['מַיִם','מים'],['חַיִּים','חיים'],['יֶלֶד','ילד'],['יַלְדָּה','ילדה'],
  ['סֵפֶר','ספר'],['חָתוּל','חתול'],['כֶּלֶב','כלב'],['תַּפּוּחַ','תפוח'],['בַּיִת','בית'],['לַיְלָה','לילה'],['עַיִן','עין'],['סִפּוּר','סיפור'],
  ['דִּבֵּר','דיבר'],['לִמּוּד','לימוד'],['מִסְפָּר','מספר'],['שִׁעוּר','שיעור'],['קִיר','קיר'],['חֲבֵרִים','חברים'],['שָׁלוֹם','שלום'],['מְכוֹנִית','מכונית'],
  ['אֲוִיר','אוויר'],['תִּקְוָה','תקווה'],['מִצְוָה','מצווה'],['צִיּוּר','ציור'],['קַיִץ','קיץ'],['מְעִיל','מעיל'],['אִישׁ','איש'],['כִּתָּה','כיתה'],
  ['מַחְבֶּרֶת','מחברת'],['יְלָדִים','ילדים'],['מִטָּה','מיטה'],['פִּיל','פיל'],['אַרְנָב','ארנב'],['תְּמוּנָה','תמונה'],['עֲנָנִים','עננים'],['הַיּוֹם','היום'],
  ['עִפָּרוֹן','עיפרון'],['גְּבִינָה','גבינה'],['סַבְתָּא','סבתא'],['אַבָּא','אבא'],['מִשְׁפָּחָה','משפחה'],['שְׁתַּיִם','שתיים'],['מָאתַיִם','מאתיים'],['יִשְׂרָאֵל','ישראל'],
  ['לַבְּרֵכָה','לבריכה'],['וְאִמָּא','ואמא'],['הַשָּׁמַיִם','השמיים'],['שִׁמּוּשׁ','שימוש'],['שִׁלֵּם','שילם'],['מִבַּיִת','מבית'],['מִכָּל','מכל'],['מַרְיָם','מרים'],
  ['עֲנִיָּה','ענייה'],['הַמַּיִם','המים'],['בְּאִמָּא','באמא'],['שֶׁאִמָּא','שאמא'],['אִמָּא!','אמא!'],['נְיָר','נייר'],['בִּנְיָן','בניין'],['שֶׁבְּיַחַד','שביחד'],
  ['בְּיַחַד','ביחד'],['יְרוּשָׁלַיִם','ירושלים'],['לִוְיָתָן','לווייתן'],['עֲלִיָּה','עלייה'],['לְיַד','ליד'],['הַבְּרֵכָה','הבריכה'],['הַבַּיְתָה','הביתה'],['בַּלַּיְלָה','בלילה'],
  ['הַלִּוְיָתָן','הלווייתן'],['בַּבְּרֵכָה','בבריכה'],['וְשִׁלְּמָה','ושילמה']];
if (!m) ok('fullSpell found in index.html', false); else {
  const fullSpell = new Function(nm[0].replace('window.__numWords=numWords;', '') + m[0].replace('window.__fullSpell=fullSpell;', '') + ';return fullSpell;')();
  for (const [w, want] of W) { const got = fullSpell(w); ok('spell ' + want, got === want, got); }
  ok('sentence: words, prefixes and punctuation', fullSpell('אִמָּא, הַשָּׁמַיִם כְּחֻלִּים!') === 'אמא, השמיים כחולים!', fullSpell('אִמָּא, הַשָּׁמַיִם כְּחֻלִּים!'));
  // #405 voicecheck findings over all kid sentences: words the voice read in the wrong spelling
  for (const [w, want] of [['שָׁוֶה','שווה'],['שָׁוֶה בְּשָׁוֶה','שווה בשווה'],['שָׁוִים','שווים'],['מִדַּי','מדי'],['מִלִּים','מילים'],['הַמִּלִּים','המילים'],['לְמִלִּים','למילים']]) { const got = fullSpell(w); ok('spell ' + want + ' (#405)', got === want, got); }
  ok('the quiz reads its question aloud in full spelling, not with the nikud only stripped (#405: מלה → מילה)', /O\.sayNow=\(q\.say\|\|spoken\(q\.pr\)\)/.test(fs.readFileSync(path.join(L.ROOT, 'talents.js'), 'utf8')));
  for (const [w, want] of [['אוֹפַנַּיִם?','אופניים?'],['אוֹפַנַּיִם.','אופניים.']]) { const got = fullSpell(w); ok('spell ' + want + ' (final yod before punctuation, #2774)', got === want, got); }
  // #5800 left (שמאל) was sent as the name שמואל; the number words keep their full spelling
  for (const [w, want] of [['מִשְּׂמֹאל לְיָמִין','משמאל לימין'],['בְּצַד שְׂמֹאל','בצד שמאל'],['לִשְׂמֹאל','לשמאל'],['מָאתַיִם וַחֲמִשִּׁים','מאתיים וחמישים'],['שִׁשִּׁים וּשְׁתַּיִם','שישים ושתיים'],['פּוֹתְרִים בִּמְאֻנָּךְ, מֵהָאֲחָדוֹת.','פותרים במאונך, מהאחדות.']]) { const got = fullSpell(w); ok('spell ' + want, got === want, got); }
  ok('text without nikud is unchanged', fullSpell('ברכה שלום') === 'ברכה שלום');
  // #1000 keep: the parent's own words go to the voice exactly as typed (with his nikud); the rest of the text is spelled as always
  const K = (t, k) => fullSpell(t, k);
  ok('#1000 keep: the word stays as typed, two nikud spellings of the same letters stay two texts', K('יֵשׁ לִי סֵפֶר.', ['סֵפֶר']) === 'יש לי סֵפֶר.' && K('יֵשׁ לִי סַפָּר.', ['סַפָּר']) === 'יש לי סַפָּר.' && K('שִׁירָה', ['שִׁירָה']) !== K('שִׂירָה', ['שִׂירָה']), K('יֵשׁ לִי סַפָּר.', ['סַפָּר']));
  ok('#1000 keep: whole words only (a prefixed or longer word is spelled as always), the other words are spelled as always', K('לְסֵפֶר סְפָרִים סֵפֶר', ['סֵפֶר']) === 'לספר ספרים סֵפֶר' && K('אִמָּא וְסֵפֶר', ['סֵפֶר']) === 'אמא וספר', K('לְסֵפֶר סְפָרִים סֵפֶר', ['סֵפֶר']));
  ok('#1000 keep: a two-word entry, a sentence-start word (no command form) and regex characters in an entry', K('סַבְתָּא רָחֵל וַאֲנִי.', ['סַבְתָּא רָחֵל']) === 'סַבְתָּא רָחֵל ואני.' && K('קְרָא שָׁלוֹם', ['קְרָא']) === 'קְרָא שלום' && K('(מִי?) מִי', ['(מִי?)']) === '(מִי?) מי', [K('סַבְתָּא רָחֵל וַאֲנִי.', ['סַבְתָּא רָחֵל']), K('קְרָא שָׁלוֹם', ['קְרָא'])].join(' | '));
  ok('#1000 keep: no keep, an empty keep or a word not in the text = the same as before', K('אִמָּא, הַשָּׁמַיִם כְּחֻלִּים!', []) === 'אמא, השמיים כחולים!' && K('אִמָּא, הַשָּׁמַיִם כְּחֻלִּים!', ['סֵפֶר', '']) === 'אמא, השמיים כחולים!' && K('יֵשׁ לִי 3 סְפָרִים', ['סֵפֶר']) === fullSpell('יֵשׁ לִי 3 סְפָרִים'));
}
L.finish('spell', res);
