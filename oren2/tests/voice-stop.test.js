// Reading aloud stops when the player leaves a screen (back, home, buildings, activities, arcade, dialogs, pop-up cards),
// and speech started by the new screen right after the switch still plays.
const L = require('./lib');
const {chromium}=require('playwright');const sleep=L.sleep;
const res=[];const ok=(n,c,i='')=>res.push((c?'PASS ':'FAIL ')+n+(i?' — '+i:''));
(async()=>{const b=await chromium.launch();const ctx=await b.newContext(L.VIEWPORT);
 await ctx.addInitScript(()=>{try{localStorage.clear()}catch(e){};window.__fast=true;window.__noFamily=true;
   // fake browser voice: records speak/cancel
   const fake={log:[],speaking:false,speak(u){this.log.push('speak:'+u.text);this.speaking=true;},cancel(){this.log.push('cancel');this.speaking=false;},getVoices(){return [];},onvoiceschanged:null,addEventListener(){}};
   Object.defineProperty(window,'speechSynthesis',{value:fake,configurable:true});});
 const p=await ctx.newPage();const errs=[];p.on('pageerror',e=>errs.push(e.message));await p.goto(L.URL);await L.noCoach(p);await sleep(300);
 await p.evaluate(()=>{const O=window.OREN,T=window.TAL;O.save.story.intro=1;T.S().prof={an:'cat',col:'#3a8fc4',love:'art'};O.showMap();});await sleep(200);
 // put a "speaking" Google audio + browser voice in place, run a navigation, check both were stopped
 const check=async(name,nav)=>{await p.evaluate(()=>{const a={paused:false,pause(){this.paused=true;}};window.__gv.audio=a;window.__fakeA=a;speechSynthesis.speaking=true;});
   await nav();await sleep(150);
   const r=await p.evaluate(()=>({paused:window.__fakeA.paused,cleared:window.__gv.audio!==window.__fakeA,synth:!speechSynthesis.speaking}));
   ok('speech stops: '+name,r.paused&&r.cleared&&r.synth,JSON.stringify(r));};
 await check('open city',()=>p.evaluate(()=>window.TAL.openHub()));
 await check('open group',()=>p.evaluate(()=>window.TAL.openGroup(window.TAL.GROUPS[0])));
 await check('open building',()=>p.evaluate(()=>window.TAL.openBuilding(window.TAL.BUILD[0])));
 await check('back button',()=>p.click('#btnBack'));
 await check('open activity',()=>p.evaluate(()=>window.TAL.ACT['art-mix'].run(()=>window.TAL.openHub())));
 await check('home button',()=>p.evaluate(()=>{const hb=document.querySelector('#btnHome');if(hb&&!hb.hidden)hb.click();else window.OREN.showMap();}));
 await check('arcade game',()=>p.evaluate(()=>{window.TAL_arcade(()=>window.OREN.showMap());window.__arc.start('balloon');}));
 await check('journey + world',()=>p.evaluate(()=>{window.OREN.showJourney();}));
 // story dialog: next panel and closing
 await p.evaluate(()=>window.OREN.story([['nar','א'],['nar','ב']],()=>{}));await sleep(100);
 await check('dialog next',()=>p.click('#dNext'));
 await check('dialog close',()=>p.click('#dNext'));
 // pop-up card button (stays on the same screen)
 await p.evaluate(()=>{window.OREN.showMap();window.TAL.callParents('בדיקה');});await sleep(150);
 await check('pop-up card button',()=>p.evaluate(()=>{const bt=document.querySelector('#ov:not([hidden]) button');bt&&bt.click();}));
 // the new screen's own speech right after the switch is not cut
 const r=await p.evaluate(()=>{window.__fast=false;speechSynthesis.log.length=0;window.OREN.setScreen('sTal','valley',window.OREN.showMap);window.OREN.say('שָׁלוֹם');const l=speechSynthesis.log.slice();window.__fast=true;return l;});
 ok('speech said right after a switch still plays',/^speak:/.test(r[r.length-1]||''),JSON.stringify(r));
 // #398: the voice stops when the screen changes: audio stopped AND the waiting line emptied, so nothing of the old screen is said later
 const OLD=['יָשָׁן אַחַת','יָשָׁן שְׁתַּיִם','יָשָׁן שָׁלוֹשׁ'];
 const fill=()=>p.evaluate(o=>{const O=window.OREN;O.hush();window.__fast=false;window.__noAuto=true;speechSynthesis.log.length=0;o.forEach(t=>O.say(t));
   const q=window.__sq;return {cur:q.cur&&q.cur.t,wait:q.list.length};},OLD);
 const oldLeft=()=>p.evaluate(o=>{const q=window.__sq,all=[q.cur,...q.list].filter(Boolean).map(x=>x.t);return {left:all.filter(t=>o.includes(t)),log:speechSynthesis.log.slice()};},OLD);
 const qf=await fill();ok('queue test setup: one speaking, two waiting',qf.cur===OLD[0]&&qf.wait===2,JSON.stringify(qf));
 await p.evaluate(()=>window.OREN.showMap());await sleep(50);
 let ql=await oldLeft();ok('screen change: waiting lines cleared; the playing one plays on (#2172)',ql.left.length<=1&&!ql.left.includes(OLD[1])&&!ql.left.includes(OLD[2]),JSON.stringify(ql));
 await p.evaluate(()=>{window.__fast=true;window.__noAuto=false;});
 // next question in a level: old lines (praise, the last question) do not go on into the new question
 await p.evaluate(()=>{const O=window.OREN;O.save.story.intro=1;const lv=O.ALLLV.find(l=>l.id==='add-0-0');O.save.story[lv.w.id+'-in']=1;O.startLevel(lv);});await sleep(300);await L.doLesson(p);await sleep(200);
 const nq=await p.evaluate(async o=>{const O=window.OREN,P=window.__oren4.play;if(!P||!P.qs[P.i])return {err:'no play',scr:[...document.querySelectorAll('.screen:not([hidden])')].map(e=>e.id),dlg:!document.querySelector('#dlg').hidden};const q=P.qs[P.i];
   const mk=document.createElement('i');mk.id='oldq';document.querySelector('#qa').appendChild(mk);
   if(P.choice){document.querySelectorAll('#qa .chs button, #qa .bubs button')[P.choice.ans].click();}
   else{for(const ch of String(q.ans)){document.querySelector(`#pad .key[data-k="${ch}"]`).click();}document.querySelector('#pad .key[data-k="go"]').click();}
   O.hush();window.__fast=false;window.__noAuto=true;speechSynthesis.log.length=0;o.forEach(t=>O.say(t));const before=window.__sq.list.length;
   for(let k=0;k<100&&document.querySelector('#oldq');k++)await new Promise(r=>setTimeout(r,30));
   const sq=window.__sq,all=[sq.cur,...sq.list].filter(Boolean).map(x=>x.t);window.__fast=true;window.__noAuto=false;
   return {before,moved:!document.querySelector('#oldq'),left:all.filter(t=>o.includes(t)),log:speechSynthesis.log.slice(-3)};},OLD);
 ok('next question: old lines cleared, voice stopped',nq.before===2&&nq.moved&&!nq.left.length&&nq.log.includes('cancel'),JSON.stringify(nq));
 // the new screen's first line is not cut: said right after the switch, it is the one speaking and nothing cancels it later
 const nl=await p.evaluate(async()=>{const O=window.OREN;window.__fast=false;window.__noAuto=false;await new Promise(r=>setTimeout(r,500));O.say('יָשָׁן');O.setScreen('sTal','valley',O.showMap);speechSynthesis.log.length=0;O.sayNow='הוֹרָאָה שֶׁל הַמָּסָךְ';O.say('חָדָשׁ רִאשׁוֹן');
   await new Promise(r=>setTimeout(r,700));const l=speechSynthesis.log.slice(),sq=window.__sq;window.__fast=true;O.hush();return {log:l,cur:sq.cur&&sq.cur.t};});
 const si=nl.log.findIndex(x=>/^speak:.*חדש/.test(x));ok('new screen first line plays and is not cut',si>=0&&!nl.log.slice(si+1).includes('cancel'),JSON.stringify(nl));
 // #401: a long text (1200 chars) is spoken fully, in order, in parts of at most 400 chars cut at sentence ends;
 // each next part is asked for only when the previous one ended; a short text is one request, as before
 const lt=await p.evaluate(async()=>{const urls=[],live=[];window.Audio=function(u){urls.push(u);const a={play(){live.push(a);setTimeout(()=>{a.onplaying&&a.onplaying();setTimeout(()=>a.onended&&a.onended(),20);},5);return Promise.resolve();},pause(){},addEventListener(){}};return a;};
   window.__gv.ok=true;window.__fast=false;window.__noAuto=true;const S='נוֹעַם הוֹלֵךְ לַגַּן עִם הַכֶּלֶב שֶׁלּוֹ וְרוֹאֶה פְּרָחִים יָפִים. ';let long='';for(let i=1;window.__fullSpell(long).length<1200;i++)long+=S.replace('.',' '+i+'.');long=long.trim();/* fullSpell shortens the text, so the length that must stay over 800 is the spelled one */
   const get=u=>new URLSearchParams(u.split('?')[1]).get('t');
   window.OREN.hush();window.OREN.say(long);/* #397: the fake browser voice above never ends, so the queue is emptied first */const first=urls.length;await new Promise(r=>setTimeout(r,1500));const parts=urls.map(get);
   urls.length=0;window.OREN.say('שָׁלוֹם נוֹעַם.');await new Promise(r=>setTimeout(r,100));const short=urls.map(get);
   const pre=window.__ttsParts?window.__ttsParts(window.__fullSpell(long)):[];
   window.__fast=true;window.__noAuto=false;window.__gv.ok=false;return {len:long.length,first,parts,full:window.__fullSpell(long),edge:window.__ttsParts('.'+' x'.repeat(250)+' 3.5 '+'y '.repeat(150)+'!'),short,shortWant:window.__fullSpell('שָׁלוֹם נוֹעַם.'),pre};});
 ok('long text: first part only at the start (next after it ended)',lt.first===1,'requests at start '+lt.first);
 ok('long text: split in several parts of at most 400 chars',lt.full.length>=1200&&lt.parts.length>=3&&lt.parts.every(x=>x.length<=400),lt.parts.map(x=>x.length).join(','));
 ok('long text: spoken fully and in order (no cut word)',lt.parts.join(' ')===lt.full.replace(/\s+/g,' ').trim(),lt.parts.join(' ').length+' vs '+lt.full.length);
 ok('long text: every part ends at a sentence end',lt.parts.every(x=>/[.!?]$/.test(x)),lt.parts.map(x=>x.slice(-3)).join('|'));
 ok('pregen splitting = runtime splitting (same audio keys)',JSON.stringify(lt.pre)===JSON.stringify(lt.parts),lt.pre.length+' vs '+lt.parts.length);
 const pg=require('fs').readFileSync(require('path').join(__dirname,'../cf/tools/pregen.js'),'utf8');
 ok('pregen static pass uses the same splitter',/__ttsParts\(/.test(pg)&&!/__fullSpell\(s\)\.slice\(0, 400\)/.test(pg));
 ok('splitter keeps a leading dot and 3.5 whole',lt.edge.length>=2&&lt.edge[0][0]==='.'&&lt.edge.join(' ').includes('3.5')&&!lt.edge.join(' ').includes('3. 5'),JSON.stringify(lt.edge).slice(0,200));
 ok('short text: one request, unchanged',lt.short.length===1&&lt.short[0]===lt.shortWant,JSON.stringify(lt.short));
 // #402 no waiting: while a question is shown, the next question's audio is already asked for in the background (mock fetch counts it);
 // the URL is exactly the one the voice plays next, asked for once; no Google voice = nothing fetched
 const pf=await p.evaluate(async()=>{const O=window.OREN,G=window.__oren4,fx=[],played=[];
   window.fetch=(u,o)=>{u=String(u);if(u.startsWith('/api/tts?'))fx.push(u);return Promise.resolve(new Response('',{status:200}));};
   window.Audio=function(u){played.push(u);const a={play(){setTimeout(()=>{a.onplaying&&a.onplaying();setTimeout(()=>a.onended&&a.onended(),10);},5);return Promise.resolve();},pause(){},addEventListener(){}};return a;};
   const wait=ms=>new Promise(r=>setTimeout(r,ms));window.__gv.ok=true;window.__gv.pending=false;window.__fast=false;window.__noAuto=false;
   const lv=O.ALLLV.find(l=>l.id==='add-1-1');G.playLevel(lv);await wait(700);const P=G.play,q1=P.qs[1];
   const fx0=fx.slice(),pl0=played.slice();
   /* answer the first question, the second one is shown and read */
   const q=P.qs[0];if(P.choice)document.querySelectorAll('#qa .chs button, #qa .bubs button')[P.choice.ans].click();
   else{for(const ch of String(q.ans))document.querySelector(`#pad .key[data-k="${ch}"]`).click();document.querySelector('#pad .key[data-k="go"]').click();}
   for(let k=0;k<200&&!played.some(u=>fx0.includes(u));k++)await wait(30);const pl1=played.slice(pl0.length);
   const off=async()=>{O.hush();fx.length=0;window.__gv.ok=false;G.playLevel(O.ALLLV.find(l=>l.id==='add-0-1'));await wait(500);return fx.length;};
   const noG=await off();window.__fast=true;window.__noAuto=false;O.hush();
   return {fx0,pl0,pl1,i:G.play&&G.play.i,noG,q1:G.qSpeech?G.qSpeech(q1):null};});
 const want=pf.pl1.find(u=>pf.fx0.includes(u));
 ok('#402 next question audio fetched in the background while a question is shown',pf.fx0.length>=1&&!pf.fx0.some(u=>pf.pl0.includes(u)),JSON.stringify({fx:pf.fx0.length,pl:pf.pl0.length}));
 ok('#402 the next question plays the prefetched audio (same URL)',!!want,JSON.stringify({fx:pf.fx0,pl1:pf.pl1}).slice(0,400));
 ok('#402 each prefetch URL asked for once',new Set(pf.fx0).size===pf.fx0.length,pf.fx0.length+'');
 ok('#402 no Google voice: nothing prefetched',pf.noG===0,'fetches '+pf.noG);
 // #402 the math sentence set (numbers as words, #122) is in pregen: every small math unit, said exactly as the game says it
 const ms=await p.evaluate(()=>{const O=window.OREN,G=window.__oren4,L=O.mathSpeechList(),S=new Set(L);
   const u=O.ALLU.find(x=>x.id==='add-0'),m=O.ALLU.find(x=>x.id==='mul-3');let miss=[];for(let i=0;i<40;i++)for(const x of [u,m]){const t=G.qSpeech(x.gen(i%10));if(!S.has(t))miss.push(t);}
   return {n:L.length,uniq:S.size,digits:L.map(window.__fullSpell).filter(t=>/\d/.test(t)).slice(0,3),miss:miss.slice(0,3)};});
 ok('#402 math sentence set: hundreds of sentences, no duplicates',ms.n>=500&&ms.uniq===ms.n,ms.n+' / '+ms.uniq);
 ok('#402 math sentence set: numbers said as words (no digits in the spoken text)',!ms.digits.length,JSON.stringify(ms.digits));
 ok('#402 math sentence set: covers every question of a small unit (add to 10, table of 5)',!ms.miss.length,JSON.stringify(ms.miss));
 ok('#402 pregen adds the math sentence set (after the random-question filter)',/const MATH = \[\.\.\.MATHS\.values\(\)\]\.filter\(x => !SAID\.has\(idOf\(x\)\) \|\| RANDOM\.test\(txt\(x\)\)\)/.test(pg)&&/RANDOM\.test\(txt\(x\)\) \|\| MATHS\.has\(idOf\(x\)\)/.test(pg)&&/mathSpeechList\(\)/.test(pg));
 // #1444 a delayed line (the English word that plays by itself, the coach hint) must not be spoken after the kid left its screen
 await p.evaluate(()=>{window.__enSaid=[];window.__fast=false;let n=0;window.TAL.quiz({id:'t1444',title:'t',bg:'sea',back:()=>{},n:3,gen:()=>({pr:'x',opts:['a','b'],ans:0,cls:'tx',play:()=>window.__enSaid.push('word'),auto:1,key:'k'+(n++)})});});
 await p.evaluate(()=>{window.OREN.showMap();});await sleep(900);
 const en=await p.evaluate(()=>{window.__fast=true;return window.__enSaid.slice();});
 ok('#1444 leaving the English listen task before its word plays: that word is not spoken on the next screen',en.length===0,JSON.stringify(en));
 // #1444 staying on the screen: the word still plays by itself (guards against a later() that always drops)
 await p.evaluate(()=>{window.__enSaid=[];window.__fast=false;let n=0;window.TAL.quiz({id:'t1444b',title:'t',bg:'sea',back:()=>{},n:3,gen:()=>({pr:'x',opts:['a','b'],ans:0,cls:'tx',play:()=>window.__enSaid.push('word'),auto:1,key:'k'+(n++)})});});
 await sleep(900);const st=await p.evaluate(()=>{window.__fast=true;const r=window.__enSaid.slice();window.OREN.showMap();return r;});
 ok('#1444 staying on the English listen task: its word plays by itself',st.length===1,JSON.stringify(st));
 // #1444 the rhyme task reads its 3 choices at 2.2-4.8 s: leaving after 0.8 s, none is spoken on the map; each dropped line is logged with its kind and mission
 await sleep(200);
 const ch=await p.evaluate(()=>{window.__fast=false;speechSynthesis.log=[];window.OREN.evMission('read-rhyme');window.GAPS.rhyRound(()=>window.OREN.showMap());return [...document.querySelectorAll('#sTal:not([hidden]) .chb, .tq .chb')].map(b=>b.textContent.trim()).filter(Boolean);});
 await sleep(800);
 await p.evaluate(()=>{window.__heard=[];window.__evAt=window.OREN.evBuf().length;window.OREN.showMap();window.__hp=setInterval(()=>{const q=window.__sq;[q.cur,...q.list].forEach(it=>{if(it)window.__heard.push(String(it.t));});},30);});
 await sleep(4800);
 const rh=await p.evaluate(()=>{clearInterval(window.__hp);window.__fast=true;const heard=[...window.__heard,...speechSynthesis.log.filter(x=>/^speak:/.test(x)).map(x=>x.slice(6))];
   const ev=window.OREN.evBuf().slice(window.__evAt).filter(e=>e.k==='au'&&e.ev==='drop'&&e.lk==='choice');return {heard,drop:ev.map(e=>e.lk+'/'+e.am)};});
 const leak=rh.heard.filter(t=>ch.some(c=>t.trim()===c));
 ok('#1444 leaving the rhyme task: none of its choices is spoken on the map',ch.length>=2&&!leak.length,JSON.stringify({ch,leak}));
 ok('#1444 a dropped delayed line is logged with its kind and the mission that asked for it',rh.drop.filter(x=>x==='choice/read-rhyme').length===ch.length,JSON.stringify(rh.drop));
 // #1444 the voice log names the line kind and the mission that asked for it
 const vl=await p.evaluate(()=>{window.__fast=false;window.OREN.hush();window.OREN.sayAs('coach',()=>window.OREN.say('בְּדִיקָה'));window.__fast=true;const v=window.OREN.evBuf().filter(e=>e.k==='voice').pop()||{};window.OREN.hush();return v;});
 ok('#1444 the voice event carries the line kind (lk) and the asking mission (am)',vl.lk==='coach',JSON.stringify(vl));
 await p.evaluate(()=>{window.__fast=false;window.__evAt=window.OREN.evBuf().length;window.OREN.leadTxt='שׁוּרַת סִפּוּר';window.OREN.sayNow='שׁוּרַת סִפּוּר שְׁאֵלָה';});await sleep(700);
 const ld=await p.evaluate(()=>{window.__fast=true;const v=window.OREN.evBuf().slice(window.__evAt).filter(e=>e.k==='voice').map(e=>e.lk);window.OREN.hush();window.OREN.sayNow='';return v;});
 ok('#1444 the screen line that starts with the story lead is logged as lead',ld.includes('lead'),JSON.stringify(ld));
 // #1444 he answers, then leaves before the next question comes: the quiz stops there (the next question is not drawn and its word does not play on the map)
 const nx=await p.evaluate(async()=>{const O=window.OREN,sl=ms=>new Promise(r=>setTimeout(r,ms));window.__enSaid=[];window.__fast=false;let n=0;
   window.TAL.quiz({id:'t1444c',title:'t',bg:'sea',back:()=>{},n:3,gen:()=>{const k='k'+(n++);return {pr:'x'+k,opts:['a','b'],ans:0,cls:'tx',play:()=>window.__enSaid.push(k),auto:1,key:k};}});
   await sl(600);const first=window.__enSaid.slice();document.querySelector('#sTal .chs .chb').click();O.showMap();await sl(1600);
   const r={first,after:window.__enSaid.slice(first.length),pr:(document.querySelector('#sTal .tqc')||{}).textContent||''};window.__fast=true;return r;});
 ok('#1444 answered, then left before the next question: it is not drawn and its word does not play on the map',nx.first.length===1&&!nx.after.length&&nx.pr.includes(nx.first[0]),JSON.stringify(nx));
 // #1444 every delayed line in the game goes through O.later (dropped once the kid left the screen): a bare setTimeout that speaks is listed (file:line)
 { const fs=require('fs'),path=require('path'),dir=path.join(__dirname,'..');
   const SPK=/\bsay\(|\.say\(|\.sayLang\(|\.play\(\)|\bsayW\(|\bvoice\(|\btalk\(|readEl\(|readSeq\(|\ben\(|\bhe\(|karaoke\(|rhySay\(|\.speak\(/;
   /* guards that end with the screen: here() (O.sameScr), reading.js Q and help.js S (both cleared on every screen change), the health lock (it covers every screen) */
   const ENDS=/\bhere\(\)|Q===me|S===st|H\.blocking\(\)/;
   const bare=src=>{const bad=[];for(const [f,s] of Object.entries(src)){const re=/setTimeout\(\s*(?:\(\)\s*=>|function\s*\(\)\s*)/g;let m;
     while((m=re.exec(s))){let j=m.index+11,d=1;while(j<s.length&&d>0){const c=s[j++];if('([{'.includes(c))d++;else if(')]}'.includes(c))d--;}const body=s.slice(m.index+11,j);/* the whole callback, over several lines */
       if(SPK.test(body)&&!ENDS.test(body))bad.push(f+':'+s.slice(0,m.index).split('\n').length);}}return bad;};
   const src={};for(const f of fs.readdirSync(dir).filter(f=>f.endsWith('.js')).concat('core.html'))src[f]=fs.readFileSync(path.join(dir,f),'utf8');
   const bad=bare(src);ok('#1444 no delayed line skips O.later (would speak after the kid left)',!bad.length,bad.join(' '));
   const pl=bare({'x.js':'a();\nsetTimeout(()=>{if(card.isConnected)O.say(t);},D(400));\nO.later(D(400),()=>O.say(t),"q");\nsetTimeout(()=>{if(s.isConnected)voice(\n t);},D(9));'});
   ok('#1444 checker: a planted bare delayed line fails (also over two lines), O.later passes',pl.join(' ')==='x.js:2 x.js:4',pl.join(' '));}
 // #6138 offline and Claude voice: a Latin word inside a Hebrew line is its own part in English; the whole line is one sentence. And the add-8 unit name
 { const q=await ctx.newPage();q.on('pageerror',e=>errs.push(e.message));await q.goto(L.URL);await L.noCoach(q);await sleep(300);
   const run=voice=>q.evaluate(async voice=>{const O=window.OREN,sl=ms=>new Promise(r=>setTimeout(r,ms)),log=[];window.__noAuto=true;O.hush();await sl(100);window.__fast=false;
     if(voice==='browser'){const f=speechSynthesis;f.speak=u=>{log.push([u.text,u.lang]);f.speaking=true;u.onstart&&u.onstart();setTimeout(()=>{f.speaking=false;u.onend&&u.onend();},400);};}
     else{const open=[];window.__tts.ns={speak:(t,o)=>{log.push([t,o.language]);return new Promise(r=>{open.push(r);setTimeout(r,400);});},stop:()=>{open.splice(0).forEach(r=>r());return Promise.resolve();}};window.__tts.he=window.__tts.en=true;window.__tts.blocked=false;}
     const L1='לוֹחֲצִים עַל Enter עַכְשָׁו',L2='שָׁלוֹם';O.say(L1);O.say(L2);await sl(2500);const whole=log.splice(0);
     O.say(L1);await sl(100);O.hush();await sl(1500);const cut=log.splice(0);window.__fast=true;window.__tts.ns=null;return {whole,cut};},voice);
   for(const [voice,he,en] of [['browser','he-IL','en-US'],['claude','he','en']]){const r=await run(voice),w=r.whole;
     ok(`#6138 ${voice} voice: a Latin word in a Hebrew line is its own English part, in order`,w.length===4&&w.slice(0,3).map(x=>x[1]).join()===[he,en,he].join()&&w[1][0]==='Enter'&&!/[A-Za-z]/.test(w[0][0]+w[2][0]),JSON.stringify(w));
     ok(`#6138 ${voice} voice: the next sentence starts only after the last part`,w.length===4&&w[3][1]===he&&/שלום|שָׁלוֹם/.test(w[3][0]),JSON.stringify(w));
     ok(`#6138 ${voice} voice: a stop drops the remaining parts`,r.cut.length===1,JSON.stringify(r.cut));}
   const name='מַעֲבַר עֲשֶׂרֶת';
   const u=await q.evaluate(()=>{const O=window.OREN,w=O.WORLDS.find(w=>w.units.some(u=>u.id==='add-8'));for(const l of w.levels){if(l.u.id==='add-8')break;O.save.s[l.id]=3;}O.save.story.intro=1;O.save.story[w.id+'-in']=1;O.showWorld(w);
     return {ban:[...document.querySelectorAll('#sWorld .wban')].map(e=>e.textContent),shown:document.querySelector('#sWorld .wsay').textContent,said:O.sayNow};});
   ok('#6138 the unit name has a patah on screen',[u.ban.join('|'),u.shown].every(t=>t.normalize('NFC').includes(name.normalize('NFC'))),JSON.stringify(u));
   // showWorld applies plain() to the instruction before handing it to the voice path.
   ok('#6138 the world instruction hands the unpointed unit name to the voice',u.said.includes('מעבר עשרת')&&!/[\u0591-\u05C7]/u.test(u.said),u.said);await q.close(); }
 ok('no errors',!errs.length,errs.join('|'));await b.close();L.finish('voice-stop',res);})();
