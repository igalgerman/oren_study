// #122: numbers sent to the voice are Hebrew words (digits stay on screen); prefixes joined, gender by the next word.
const L = require('./lib');
const {chromium}=require('playwright');
const fs=require('fs'),path=require('path');
const res=[];const ok=(n,c,i='')=>res.push((c?'PASS ':'FAIL ')+n+(i?' — '+i:''));
(async()=>{const b=await chromium.launch();const ctx=await b.newContext(L.VIEWPORT);
 await ctx.addInitScript(()=>{try{localStorage.clear()}catch(e){};window.__fast=true;window.__noFamily=true;});
 const p=await ctx.newPage();const errs=[];p.on('pageerror',e=>errs.push(e.message));await p.goto(L.URL);await L.noCoach(p);
 const S=s=>p.evaluate(x=>window.__fullSpell(x),s);
 const N=(n,f)=>p.evaluate(([a,b])=>window.__num.words(a,!b),[n,f]);
 const exp={0:'אפס',1:'אחת',2:'שתיים',3:'שלוש',7:'שבע',10:'עשר',11:'אחת עשרה',12:'שתים עשרה',14:'ארבע עשרה',20:'עשרים',21:'עשרים ואחת',37:'שלושים ושבע',48:'ארבעים ושמונה',99:'תשעים ותשע',100:'מאה',101:'מאה ואחת',120:'מאה ועשרים',121:'מאה עשרים ואחת',200:'מאתיים',305:'שלוש מאות וחמש',1000:'אלף',1250:'אלף מאתיים וחמישים',3000:'שלושת אלפים',12345:'שנים עשר אלף שלוש מאות ארבעים וחמש'};
 for(const k in exp){const g=await N(+k,true);ok('fem '+k,g===exp[k],g);}
 const m={1:'אחד',2:'שניים',3:'שלושה',10:'עשרה',11:'אחד עשר',12:'שנים עשר',15:'חמישה עשר',22:'עשרים ושניים'};
 for(const k in m){const g=await N(+k,false);ok('masc '+k,g===m[k],g);}
 let all=true,bad='';for(let i=0;i<=100;i++){const g=await N(i,true);if(!g||/\d/.test(g)){all=false;bad+=i+' ';}}ok('0-100 all words',all,bad);
 const a=await S('כְּשֶׁהָאֲחָדוֹת מַגִּיעוֹת לְ-10 אוֹ יוֹתֵר, נוֹצֶרֶת עוֹד עֲשֶׂרֶת.');ok('ל-10 joined',a.includes('ללעשר')===false&&a.includes('לעשר או יותר')&&!/\d/.test(a),a);
 const a2=await S('טִיפּ: כְּשֶׁיֵּשׁ 10 אֲחָדוֹת אוֹ יוֹתֵר, נוֹצֶרֶת עוֹד עֲשֶׂרֶת');ok('#86: the real help.js hint (add-cross) has no digits in the voice',a2.includes('עשר אחדות')&&!/\d/.test(a2),a2);
 const c=await S('כָּל מִסְפָּר דּוּ-סִפְרָתִי בָּנוּי מֵעֲשָׂרוֹת וַאֲחָדוֹת: 47 הוּא 4 עֲשָׂרוֹת וְ-7 אֲחָדוֹת.');ok('47 / 4 עשרות / ו-7',c.includes('ארבעים ושבע הוא ארבע עשרות ושבע אחדות')&&!/\d/.test(c),c);
 // #6048: the standalone formatter agrees with construct days and masculine plurals ending in ות.
 const NUM=require('../numbers');
 for(const [noun,want] of [['ימי משחק','שלושה ימי משחק'],['עולמות','שלושה עולמות'],['ארמונות','שלושה ארמונות'],['מפתחות','שלושה מפתחות'],['טירות','שלוש טירות']]){
  const g=NUM.text('3 '+noun);ok('#6048 '+want,g===want,g);}
 const days=await S('נִפְתָּח בְּעוֹד 3 יְמֵי מִשְׂחָק');
 ok('#6048 lock hint uses masculine days',days==='נפתח בעוד שלושה ימי משחק',days);
 const joined=await S('וּמִ-3');
 ok('#6048 joined from prefix has no extra yod',joined==='ומשלוש',joined);
 const d=await S('יֵשׁ 2 כַּדּוּרִים וְ-8 עֲשָׂרוֹת. הַשְׁלָמָה לְ-100');ok('masc/fem by next word, prefix',d.includes('שני כדורים')&&d.includes('ושמונה עשרות')&&d.endsWith('למאה'),d);
 const e=await S('הַשָּׁעָה 3:45 וְ-1.5');ok('#5765 times and decimals are words too',e==='השעה שלוש וארבעים וחמש ואחת נקודה חמש',e);
 // #5765 gender by the noun, not by its ending; signs between numbers; big numbers
 for(const [t,want] of [['3 פְּעָמִים','שלוש פעמים'],['2 מִלִּים','שתי מילים'],['5 שָׁנִים','חמש שנים'],['4 בֵּיצִים','ארבע ביצים'],['3 שֵׁמוֹת','שלושה שמות'],['8 עֶפְרוֹנוֹת','שמונה עפרונות'],['12 שִׁנַּיִם','שתים עשרה שיניים'],['3 כַּדּוּרִים','שלושה כדורים'],['11 יוֹם','אחד עשר יום'],
   ['8 + 2 = 10','שמונה ועוד שתיים שווה עשר'],['‎12 : 3 = 4','שתים עשרה חלקי שלוש שווה ארבע'],['1,250 שְׁקָלִים','אלף מאתיים וחמישים שקלים'],['ב- 5 שְׁקָלִים','בחמישה שקלים'],['הַשָּׁעָה 7:30','השעה שבע וחצי']]){
  const g=await S(t);ok('#5765 '+want,g===want,g);}
 // the nikud form: known spellings, and the same words as the plain form for every number and gender
 const NK=(t)=>p.evaluate(x=>window.__num.text(x,true,window.__fullSpell),t);
 for(const [t,want] of [['3 כַּדּוּרִים','שְׁלוֹשָׁה כַּדּוּרִים'],['3 בָּנוֹת','שָׁלוֹשׁ בָּנוֹת'],['22 בָּנוֹת','עֶשְׂרִים וּשְׁתַּיִם בָּנוֹת'],['25 יְלָדִים','עֶשְׂרִים וַחֲמִשָּׁה יְלָדִים'],['לְ-10','לְעֶשֶׂר'],['בְּ-8','בִּשְׁמוֹנֶה'],['לְ-5 יְלָדִים','לַחֲמִשָּׁה יְלָדִים'],['וְ-2 בָּנוֹת','וּשְׁתֵּי בָּנוֹת']]){
  const g=await NK(t);ok('#5765 nikud '+t,g===want.normalize('NFC')||g.normalize('NFC')===want.normalize('NFC'),g);}
 const diff=await p.evaluate(()=>{const o=[];for(let n=0;n<=12000;n=n<1200?n+1:n+37)for(const m of [true,false]){const k=window.__num.words(n,m,false,true),pl=window.__num.words(n,m);if(window.__fullSpell(k)!==pl||/[֑-ׇ]/.test(pl)||k.split(' ').some(w=>!/[ְ-ׇ]/.test(w)))o.push(n+':'+k+'/'+pl);}return o;});
 ok('#5765 every number has full nikud, and spells to the plain words',!diff.length,diff.slice(0,5).join(' | '));
 // מִ- before a number: מֵ before א ה ח ע ר, else a dagesh in the next letter, so the voice never gets an extra yod (מישבע)
 for(const [t,want] of [['מִ-7','מִשֶּׁבַע'],['מִ-100','מִמֵּאָה'],['מִ-15','מֵחֲמֵשׁ עֶשְׂרֵה'],['מִ-10','מֵעֶשֶׂר'],['וּמִ-3','וּמִשָּׁלוֹשׁ']]){const g=await NK(t);ok('#5765 nikud '+t,g.normalize('NFC')===want.normalize('NFC'),g);}
 const mi=await p.evaluate(()=>{const o=[];for(let n=0;n<=120;n++){const g=window.__fullSpell('מִ-'+n),w='מ'+window.__num.words(n,false);if(g!==w)o.push(n+':'+g+'/'+w);}return o;});
 ok('#5765 מִ- before every number 0-120 is spelled מ + the word',!mi.length,mi.slice(0,5).join(' | '));
 // one place: the page, the help and the site's worker use numbers.js, no second table of number words
 const src=f=>fs.readFileSync(path.join(L.ROOT,f),'utf8');
 const tables=['core.html','help.js','talents.js','cf/tools/make_worker.py'].filter(f=>/['"]שלושים['"]|['"]שְׁלוֹשִׁים['"]/.test(src(f)));
 ok('#5765 number words live only in numbers.js',!tables.length,tables.join(', '));
 // #6700 the sign words too: the sign table of the core, its math sentences and the help's speech() take them from numbers.js
 const help=src('help.js'),uses=src('core.html').split('\n').filter(l=>/const OPW=|replace\(\/\[\+−×=\]|q\.k==='(add3|rem|ch)'|q\.miss==='res'/.test(l)).concat(help.slice(help.indexOf('function speech('),help.indexOf('const say=t=>')).split('\n'));
 const own=uses.filter(l=>/(וְעוֹד|פָּחוֹת|כָּפוּל|חֶלְקֵי|שָׁוֶה)/.test(l.normalize('NFC')));
 ok('#6700 sign words live only in numbers.js',uses.length>5&&!own.length,own.map(l=>l.trim().slice(0,80)).join(' | '));
 // #6700 "תֵּבָה" is written without its yod under nikud: the voice keeps the full spelling תיבה, the screen keeps the nikud
 const box=await p.evaluate(()=>window.__fullSpell('וְכָל תֵּבָה תְּקַבֵּל. כַּמָּה תֵּבוֹת? מָה בְּתוֹךְ הַתֵּבָה?'));
 ok('#6700 the voice gets תיבה and תיבות',box==='וכל תיבה תקבל. כמה תיבות? מה בתוך התיבה?',box);
 const worker=src('cf/dist/_worker.js');
 ok('#5765 the worker bundle holds numbers.js',worker.includes(src('numbers.js').trim().slice(-200)));
 const hs=await p.evaluate(()=>{return window.HELP._speech('יֵשׁ 3 כַּדּוּרִים. 1250');});
 ok('#5765 help: the noun gives the gender, thousands are complete (#5876)',(await S(hs))==='יש שלושה כדורים. אלף מאתיים וחמישים',hs);
 // Latin words inside a Hebrew line: their own clip in the English voice
 const cut=t=>p.evaluate(x=>window.__ttsParts(window.__fullSpell(x)).map(y=>(window.__partEn(y)?'en:':'he:')+y),t);
 const eq=(n,g,w)=>ok('#5765 '+n,JSON.stringify(g)===JSON.stringify(w),g.join(' | '));
 eq('a Latin word is an English clip',await cut('הִיא אָמְרָה: thank you! וְנָתְנָה לָנוּ 2 כַּדּוּרִים.'),['he:היא אמרה:','en:thank you','he:ונתנה לנו שני כדורים.']);
 eq('at the start and at the end',await cut('apple זֶה תַּפּוּחַ, לֹא red.'),['en:apple','he:זה תפוח, לא','en:red']);
 eq('an English answer after a Hebrew question',await cut('מָה זֶה?\u2063cat'),['he:מה זה?','en:cat']);
 ok('#5765 a pure English line is not cut',JSON.stringify(await p.evaluate(()=>window.__ttsParts('Thank you, Tom. Good night!')))==='["Thank you, Tom. Good night!"]');
 eq('tags are not words',await p.evaluate(()=>window.__ttsParts('יֵשׁ <b>3</b> כַּדּוּרִים').map(x=>(window.__partEn(x)?'en:':'he:')+x)),['he:יֵשׁ <b>3</b> כַּדּוּרִים']);
 // the real path: say() asks the site for each clip in the right voice
 const urls=await p.evaluate(async()=>{const O=window.OREN,out=[];window.Audio=function(u){out.push(u);const a=this;a.pause=()=>{};a.play=()=>{setTimeout(()=>{a.onplaying&&a.onplaying();a.onended&&a.onended();},5);return Promise.resolve();};};
  window.__fast=false;window.__noAuto=true;window.__gv.ok=true;window.__gv.pending=false;O.hush();out.length=0;O.say('הִיא אָמְרָה: island! יֵשׁ 3 כַּדּוּרִים.');await new Promise(r=>setTimeout(r,500));O.hush();
  return out.map(u=>{const q=new URLSearchParams(u.split('?')[1]);return q.get('v')+'|'+q.get('t');});});
 eq('say() plays the Hebrew parts in the game voice and the word in the English voice',urls,['he-IL-Chirp3-HD-Kore|היא אמרה:','en-US-Chirp3-HD-Despina|island','he-IL-Chirp3-HD-Kore|יש שלושה כדורים.']);
 // #6564 a missing divisor is said with "divided by"; clock times, prose colons and a closing "?" stay as they were
 for(const [t,want] of [['‎36 : ? = 4','שְׁלוֹשִׁים וְשֵׁשׁ חֶלְקֵי כַּמָּה שָׁוֶה אַרְבַּע'],['‎36 ÷ ? = 4','שְׁלוֹשִׁים וְשֵׁשׁ חֶלְקֵי כַּמָּה שָׁוֶה אַרְבַּע'],['45:?=9','אַרְבָּעִים וְחָמֵשׁ חֶלְקֵי כַּמָּה שָׁוֶה תֵּשַׁע'],['100 : ? = 10','מֵאָה חֶלְקֵי כַּמָּה שָׁוֶה עֶשֶׂר'],['חִלּוּק = כָּל אֶחָד','חִלּוּק זֶה כָּל אֶחָד']]){
  const g=NUM.text(t,true);ok('#6564 '+t,g.normalize('NFC')===want.normalize('NFC'),g);}
 for(const [t,want] of [['בְּשָׁעָה 3:45','בשעה שלוש וארבעים וחמש'],['שִׂים לֵב: יֵשׁ 3 כַּדּוּרִים','שים לב: יש שלושה כדורים'],['כַּמָּה זֶה 5?','כמה זה חמש?']]){
  const g=await S(t);ok('#6564 unchanged '+want,g===want,g);}
 ok('#6564 prose without numbers is unchanged',NUM.text('שִׂים לֵב: מָה זֶה?',true)==='שִׂים לֵב: מָה זֶה?');
 // the real screen: the automatic first reading and the top button ask for a clip with "divided by"; the screen keeps its signs
 await p.evaluate(()=>{const O=window.OREN,u=[];window.__clips=u;window.Audio=function(x){u.push(x);const a=this;a.pause=()=>{};a.play=()=>{setTimeout(()=>{a.onplaying&&a.onplaying();a.onended&&a.onended();},5);return Promise.resolve();};};
  window.__fast=false;window.__noAuto=false;window.__gv.ok=true;window.__gv.pending=false;O.hush();delete O.save.seen['div-10'];O.startLevel(O.ALLLV.find(l=>l.type==='learn'&&l.u.id==='div-10'));});
 const said=()=>p.evaluate(()=>window.__clips.splice(0).map(x=>new URLSearchParams(x.split('?')[1]).get('t')).join(' '));
 const good=g=>g.includes('שלושים ושש חלקי כמה שווה ארבע')&&!/[=÷]|\s:\s/.test(g);
 await p.waitForTimeout(1500);const first=await said();ok('#6564 the automatic first reading says "divided by"',good(first),first);
 await p.click('#btnSay');await p.waitForTimeout(500);const again=await said();ok('#6564 the top read-aloud button says "divided by"',good(again),again);
 const line=await p.textContent('#sLearn .lsent');ok('#6564 the lesson line on screen is unchanged',line==='‎36 : ? = 4 → מְחַפְּשִׂים: אֵיזֶה מִסְפָּר כָּפוּל 4 נוֹתֵן 36?',line);
 // every lesson introduction: no raw math sign reaches the voice
 const raw=await p.evaluate(()=>{window.__fast=true;return window.OREN.ALLLV.filter(l=>l.type==='learn').map(l=>[l.u.id,window.__fullSpell(l.u.lesson)]).filter(([,s])=>/[=÷]|\s:(\s|$)/.test(s)).map(([id,s])=>id+': '+s);});
 ok('#6564 no lesson introduction sends a raw : ÷ = to the voice',!raw.length,raw.join(' | '));
 /* #6791 an arrow is screen-only: the voice gets a pause instead, in every lesson line and on the real div-10 screen */
 const arrows=await p.evaluate(()=>window.OREN.ALLLV.filter(l=>l.type==='learn').map(l=>[l.u.id,window.__fullSpell(l.u.lesson)]).filter(([,s])=>/[←→]/.test(s)).map(([id,s])=>id+': '+s));
 ok('#6791 no lesson introduction sends an arrow to the voice',!arrows.length,arrows.join(' | '));
 ok('#6791 the div-10 lesson clip has no arrow',!/[←→]/.test(first+again)&&first.includes('ארבע, מחפשים'),first);
 ok('#6791 an arrow becomes one pause, never two marks',NUM.text('כַּמָּה? → עוֹד',true)==='כַּמָּה? עוֹד'&&NUM.text('← עוֹד',true)==='עוֹד',NUM.text('כַּמָּה? → עוֹד',true));
 /* #6791 num-eo: a whole sentence, no "=" read as a word */
 const eo=await p.evaluate(()=>window.__fullSpell(window.OREN.ALLLV.find(l=>l.type==='learn'&&l.u.id==='num-eo').u.lesson));
 ok('#6791 the num-eo lesson says a natural sentence',eo.startsWith('מספר זוגי אפשר לסדר בזוגות בלי שארית.')&&!/=| זה /.test(eo),eo);
 ok('no page errors',errs.length===0,errs.join('|'));
 await b.close();L.finish('voice-numbers',res);})();
