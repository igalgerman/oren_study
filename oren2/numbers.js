/* #5765 the ONE place that turns numbers in a Hebrew text into words, with nikud and the right gender. Built into the page core
   (build_talents.py, between the NUMBERS markers) and into the site's worker (cf/tools/make_worker.py); tests and voicecheck.js require() it.
   A number before a noun agrees with it (ng: m/f, else by its ending), "2" before a noun is שני/שתי; a bare number, a list or arithmetic uses
   the counting (feminine) form; 1:30 → אחת וחצי; + − × : = between numbers → ועוד פחות כפול חלקי שווה; 36 : ? = 4 → חלקי כמה שווה; "=" between words → זה; ו-7 → ושבע. */
const NUM=(()=>{
const ng=(()=>{const g={},add=(s,v)=>s.split(' ').forEach(w=>{g[w]=v;});
 add('נוסעים עמודים שקלים דברים בלוקים גלגלים תפוחים עפרונות עיפרונות ספרים כדורים ילדים צדפים ימים ימי שבועות חלקים צעצועים אפסים כוכבים זוגות מספרים פרחים עצים חתולים כלבים דגים בלונים מטבעות יהלומים צעדים ריבועים משולשים עיגולים כיסאות כסאות סוסים כבשים חודשים לילות תותים ענבים אגסים תפוזים גזרים צבעים קלפים עלים פרפרים צבים ארנבים דובים אריות פילים קופים שירים סיפורים חדרים חלונות מזלגות מטרים ליטרים סנטימטרים קילומטרים תרגילים שלבים שיעורים ציורים ניסויים בניינים תווים ילד ספר כדור תפוח גלגל צעצוע יום שבוע חודש עמוד שקל בלוק מטר דבר כוכב צעד יהלום בנים אנשים גברים מכתבים פעמונים שולחנות קירות בתים מגדלים אוטובוסים מטוסים קרונות טורים','m');
 add('שמות מקומות קולות נרות פירות שטרות סולמות ארונות עולמות ארמונות מפתחות רחובות זנבות מקלות לוחות חלומות רעיונות פתרונות אורות מלפפונים נסיונות ניסיונות ס״מ ק״מ ק״ג','m');
 add('עשרות אחדות מאות דקות מדבקות עוגיות אצבעות קבוצות מכוניות שעות חבילות גולות ערמות שניות מילים מלים אותיות משימות נקודות קפיצות פעמים שורות צורות רגליים רגלים ידיים עיניים כנפיים אוזניים נעליים שיניים כפיים ברכיים חיות פרות תרנגולות ביצים סוכריות בננות מחברות קוביות אבנים שלוליות נמלים דבורים ג׳ירפות תמונות דלתות קומות מדרגות כפות צלחות כוסות פיצות פרוסות חתיכות ספרות שנים ילדות בנות נשים ציפורים צפורים בובות עגבניות שאלות נשימות תקלות רכבות ערים דרכים עשרת דקה שעה שנייה מילה אות משימה מכונית עוגייה עוגיה אצבע קבוצה שנה ילדה ספרה נקודה תחנות תחנה לחמניות לביבות','f');
 /* after a number, but not a noun */
 add('פחות לפחות מוסיפים מורידים סופרים קופצים נותנים מתחלקים כופלים מחלקים מקבלים מתחילים שווים נשארים','');
 return g;})();
const NIK=/[֑-ׇ]/g,W=s=>s.normalize('NFC').split('|');
/* 1-10 feminine, masculine; the first word of 11-19; tens; hundreds; thousands */
const UF=W('אֶפֶס|אַחַת|שְׁתַּיִם|שָׁלוֹשׁ|אַרְבַּע|חָמֵשׁ|שֵׁשׁ|שֶׁבַע|שְׁמוֹנֶה|תֵּשַׁע|עֶשֶׂר'),UM=W('אֶפֶס|אֶחָד|שְׁנַיִם|שְׁלוֹשָׁה|אַרְבָּעָה|חֲמִשָּׁה|שִׁשָּׁה|שִׁבְעָה|שְׁמוֹנָה|תִּשְׁעָה|עֲשָׂרָה');
const TF=W('|אַחַת|שְׁתֵּים|שְׁלוֹשׁ|אַרְבַּע|חֲמֵשׁ|שֵׁשׁ|שְׁבַע|שְׁמוֹנֶה|תְּשַׁע'),TM=W('|אַחַד|שְׁנֵים|שְׁלוֹשָׁה|אַרְבָּעָה|חֲמִשָּׁה|שִׁשָּׁה|שִׁבְעָה|שְׁמוֹנָה|תִּשְׁעָה');
const TENS=W('||עֶשְׂרִים|שְׁלוֹשִׁים|אַרְבָּעִים|חֲמִשִּׁים|שִׁשִּׁים|שִׁבְעִים|שְׁמוֹנִים|תִּשְׁעִים');
const TC=W('|||שְׁלוֹשֶׁת|אַרְבַּעַת|חֲמֵשֶׁת|שֵׁשֶׁת|שִׁבְעַת|שְׁמוֹנַת|תִּשְׁעַת|עֲשֶׂרֶת');
const [ASF,ASM,TWOF,TWOM,HUND,HUND2,HUNDS,ELEF,ELEF2,ELEFS,HALF,QUART,POINT]=W('עֶשְׂרֵה|עָשָׂר|שְׁתֵּי|שְׁנֵי|מֵאָה|מָאתַיִם|מֵאוֹת|אֶלֶף|אַלְפַּיִם|אֲלָפִים|חֵצִי|רֶבַע|נְקֻדָּה');
/* the plain spelling: the word without its nikud, except these */
const PL={};[['שְׁתַּיִם','שתיים'],['שְׁנַיִם','שניים'],['חֲמִשָּׁה','חמישה'],['שִׁשָּׁה','שישה'],['חֲמִשִּׁים','חמישים'],['שִׁשִּׁים','שישים'],['מָאתַיִם','מאתיים'],['אַלְפַּיִם','אלפיים'],['נְקֻדָּה','נקודה'],['שָׁוֶה','שווה']].forEach(([k,v])=>{PL[k.normalize('NFC')]=v;});
const plain=s=>s.split(' ').map(w=>PL[w]||w.replace(NIK,'')).join(' ');
/* a prefix before a word with nikud: וּשְׁתַּיִם, וַחֲמִשָּׁה, בִּשְׁמוֹנֶה, לַעֲשָׂרָה, מֵחָמֵשׁ, מִשֶּׁבַע; other prefixes stay as written (הַ, שֶׁ, and בַּ with its own vowel) */
function pre(p,w){const m=/^(.*?)([א-ת])([֑-ׇ]*)$/.exec(p.normalize('NFC'));if(!m)return p+w;const [,head,L,own]=m,v=(/^.([֑-ׇ]*)/.exec(w)||[])[1]||'',haf=v.includes('ֱ')?'ֶ':v.includes('ֲ')?'ַ':'',sh=v.includes('ְ');
 const soft=()=>/^[בגדכפת]/.test(w)?w[0]+v.replace('ּ','')+w.slice(1+v.length):w;
 if(L==='ו')return head+(sh||/^[במפ]/.test(w)?'וּ':'ו'+(haf||'ְ'))+soft();
 if('בכל'.includes(L)&&/^[ְּ]*$/.test(own))return head+L+(sh?'ִ':haf||'ְ')+(own.includes('ּ')?'ּ':'')+soft();
 if(L==='מ'&&own==='ִ')return /^[אהחער]/.test(w)?head+'מֵ'+w:head+L+own+(v.includes('ּ')?w:(w[0]+'ּ'+w.slice(1)).normalize('NFC'));
 return p+w;}
/* n in words, or null (not a whole number from 0 to 999,999). m = masculine, before = right before its noun, nk = with nikud */
function words(n,m,before,nk){n=+n;if(!isFinite(n)||n<0||n>=1e6||n!==Math.floor(n))return null;
 const out=s=>nk?s:plain(s);if(n===2&&before)return out(m?TWOM:TWOF);if(n===0)return out(UF[0]);
 const P=[],U=m?UM:UF,th=Math.floor(n/1000),h=Math.floor(n%1000/100),r=n%100;
 if(th)P.push(th===1?ELEF:th===2?ELEF2:th<=10?TC[th]+' '+ELEFS:words(th,true,false,nk)+' '+out(ELEF));
 if(h)P.push(h===1?HUND:h===2?HUND2:TF[h]+' '+HUNDS);
 if(r&&r<=10)P.push(U[r]);else if(r&&r<20)P.push((m?TM:TF)[r-10]+' '+(m?ASM:ASF));else if(r){P.push(TENS[Math.floor(r/10)]);if(r%10)P.push(U[r%10]);}
 const last=P.pop(),and=P.length?(nk?pre('ו',last):'ו'+plain(last)):out(last);return P.map(out).concat(and).join(' ');}
const END='\uE7FF';/* after a number that no noun belongs to (the hour, a decimal), removed at the end */
const OPS={'+':'וְעוֹד','−':'פָּחוֹת','-':'פָּחוֹת','×':'כָּפוּל','x':'כָּפוּל','*':'כָּפוּל',':':'חֶלְקֵי','÷':'חֶלְקֵי','=':'שָׁוֶה'};for(const k in OPS)OPS[k]=OPS[k].normalize('NFC');
/* every number of a text in words. nk = with nikud; spell = the full spelling of a noun with nikud (the page's fullSpell), to find it in ng */
function text(t,nk,spell){t=String(t);
 /* #6791 an arrow is a screen sign: the voice pauses there (a comma, or nothing after another mark or at an end) */
 if(/[←→]/.test(t))t=t.replace(/\s*[←→]\s*/g,'\uE7FE').replace(/^\uE7FE|\uE7FE$/g,'').replace(/([.,:;!?])\uE7FE/g,'$1 ').replace(/\uE7FE/g,', ');
 if(!/[\d=]/.test(t))return t;
 const out=s=>nk?s:plain(s),and=s=>nk?pre('ו',s):'ו'+plain(s);
 /* #6564 "=" between two Hebrew words is a definition: זֶה. A missing divisor: 36 : ? = 4 → חֶלְקֵי כַּמָּה שָׁוֶה */
 t=t.replace(/([א-ת][֑-ׇ\x22\x27׳״]*)\s*=\s*(?=[א-ת])/g,(x,w)=>w+' '+out('זֶה')+' ');
 t=t.replace(/(\d)\s*[:÷]\s*\?\s*=\s*(?=\d)/g,(x,a)=>a+' '+out(OPS[':']+' '+'כַּמָּה'.normalize('NFC')+' '+OPS['='])+' ');
 t=t.replace(/[\u200e\u200f]/g,'').replace(/\d{1,3}(?:,\d{3})+(?!\d)/g,x=>x.replace(/,/g,''));
 t=t.replace(/(^|[^\d:])(\d{1,2}):(\d{2})(?![\d:])/g,(x,p,h,mi)=>{h=+h;mi=+mi;if(h>24||mi>59)return x;
  return p+h+END+(mi===0?'':mi===30?' '+(nk?'וָ'+HALF:'ו'+plain(HALF)):mi===15?' '+(nk?'וָ'+QUART:'ו'+plain(QUART)):' '+and(words(mi,false,false,true)));});
 for(let i=0;i<3;i++)t=t.replace(/(\d)\s*([+−×÷=*])\s*(?=\d)/g,(x,a,o)=>a+' '+out(OPS[o])+' ').replace(/(\d)\s+([-:x])\s+(?=\d)/g,(x,a,o)=>a+' '+out(OPS[o])+' ');
 t=t.replace(/(\d)[ ]+(?=\d)/g,'$1, ');/* a list of numbers: a short pause between them */
 t=t.replace(/(\d+)\.(\d+)/g,(x,a,b)=>a+END+' '+out(POINT)+' '+b.split('').join(END+' ')+END);
 return t.replace(/(?<![\dA-Za-zא-ת֑-ׇ])((?:ו[֑-ׇ]*)?[ובלמהכש][֑-ׇ]*-\s?)?(\d+)/g,(x,p,d,off,all)=>{
  const nx=/^\s+([א-ת][א-ת֑-ׇ׳״'"]*)/.exec(all.slice(off+x.length)),noun=nx?String(/[֑-ׇ]/.test(nx[1])&&spell?spell(nx[1]):nx[1]).replace(NIK,'').replace(/['"״׳]+$/,''):'';
  /* a word that is not in ng: by its ending, but not "and ..." or an infinitive (לקנות) */
  const g=noun in ng?ng[noun]:noun.length<4||/^ו/.test(noun)||/^ל.*ות$/.test(noun)?'':/ים$/.test(noun)?'m':/ות$/.test(noun)?'f':'';
  const w=words(d,g==='m',!!g,nk);if(w==null)return x;const q=(p||'').replace(/-\s?$/,'');return q&&nk?pre(q,w):q+w;}).split(END).join('');}
return {ng,words,text,OPS};})();
if(typeof module!=='undefined'&&module.exports)module.exports=NUM;
