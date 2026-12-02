// #1666: the typing games get real key presses (rain game + lessons), with the OS layout English and Hebrew.
// Keys go through CDP Input.dispatchKeyEvent (a real keydown with its own `code` and `key`), never through window.__rain.hit.
const L = require('./lib');
const {chromium}=require('playwright');
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const NAME=require('../cf/tools/kidname.js').dummy().he_nikud;   /* #791 the page has the dummy name */
(async()=>{const b=await chromium.launch();const ctx=await b.newContext({viewport:{width:1366,height:768}});
 await ctx.addInitScript(()=>{try{localStorage.clear()}catch(e){};window.__fast=true;});
 const p=await ctx.newPage();const errs=[];p.on('pageerror',e=>errs.push(e.message));
 const cdp=await ctx.newCDPSession(p);const out=[];
 await p.goto(L.URL);await L.noCoach(p);await sleep(400);
 await p.evaluate(()=>{const O=window.OREN;O.save.story.intro=1;O.save.set={brk:0,hide:{}};O.save.prof={an:'cat',col:'#3a8fc4',love:'art'};O.showMap();});
 const T=await p.evaluate(()=>({CODE:window.TAL.TYPE.CODE,N:window.TAL.TYPE.LESSONS.length,learned:Array.from({length:window.TAL.TYPE.LESSONS.length},(_,n)=>window.TAL.TYPE.learned(n))}));
 const inv={};for(const c in T.CODE)inv[T.CODE[c]]=c;
 /* the physical key of every Hebrew letter on the standard Israeli keyboard (independent of the game's table) */
 const PHYS={'ק':'KeyE','ר':'KeyR','א':'KeyT','ט':'KeyY','ו':'KeyU','ן':'KeyI','ם':'KeyO','פ':'KeyP','ש':'KeyA','ד':'KeyS','ג':'KeyD','כ':'KeyF','ע':'KeyG','י':'KeyH','ח':'KeyJ','ל':'KeyK','ך':'KeyL','ף':'Semicolon','ז':'KeyZ','ס':'KeyX','ב':'KeyC','ה':'KeyV','נ':'KeyB','מ':'KeyN','צ':'KeyM','ת':'Comma','ץ':'Period'};
 const LATIN={KeyE:'e',KeyR:'r',KeyT:'t',KeyY:'y',KeyU:'u',KeyI:'i',KeyO:'o',KeyP:'p',KeyA:'a',KeyS:'s',KeyD:'d',KeyF:'f',KeyG:'g',KeyH:'h',KeyJ:'j',KeyK:'k',KeyL:'l',Semicolon:';',KeyZ:'z',KeyX:'x',KeyC:'c',KeyV:'v',KeyB:'b',KeyN:'n',KeyM:'m',Comma:',',Period:'.'};
 /* layout 'en': key = latin character; 'he': key = the Hebrew letter. */
 const press=async(ch,layout)=>{const code=PHYS[ch];const key=layout==='he'?ch:LATIN[code];
   const o={code,key,windowsVirtualKeyCode:key.length===1?key.toUpperCase().charCodeAt(0):0};
   await cdp.send('Input.dispatchKeyEvent',{type:'keyDown',...o});await cdp.send('Input.dispatchKeyEvent',{type:'keyUp',...o});};
 const lines=[];const ok=(c,m)=>lines.push((c?'PASS ':'FAIL ')+m);
 const all=[...new Set(T.learned[T.N-1])];
 ok(all.length===27,'the lessons cover 27 letters (all finals included), got '+all.length);
 ok(all.every(c=>PHYS[c]),'every letter has a physical key in this test');
 /* --- rain game: first key right after the screen opens, no click into the page --- */
 const openRain=async()=>{await p.evaluate(()=>{window.TAL.S().typ.best={}; Array.from({length:window.TAL.TYPE.LESSONS.length},(_,k)=>k).forEach(k=>window.TAL.S().typ.best[k]=3);window.TAL.ACT['type-rain'].run(window.OREN.showMap);});await sleep(300);};
 for(const layout of ['en','he']){
  await openRain();
  const bad=[];
  for(const ch of all){
    /* inject a block of this letter at the top (after clearing the natural ones), then press its key: the count of that letter must drop */
    await p.evaluate(ch=>{window.__rain.blocks.splice(0).forEach(o=>o.b.remove());const f=document.querySelector('#sTal .rainf');const d=document.createElement('div');d.className='rb';d.textContent=ch;f.appendChild(d);window.__inj={b:d,ch,y:-40};window.__rain.blocks.push(window.__inj);},ch);
    await press(ch,layout);await sleep(60);
    const left=await p.evaluate(()=>window.__rain.blocks.includes(window.__inj)?1:0);
    if(left>0)bad.push(ch);
    await p.evaluate(()=>{window.__rain.blocks.splice(0).forEach(o=>o.b.remove());});
  }
  ok(bad.length===0,`rain, layout ${layout}: real key press hits the falling letter for all ${all.length} letters`+(bad.length?' — misses: '+bad.join(' '):''));
 }
 /* --- odd keyboards: the label (key) and the physical code do not agree, or there is no code at all --- */
 const raw=async o=>{o={windowsVirtualKeyCode:0,...o};await cdp.send('Input.dispatchKeyEvent',{type:'keyDown',...o});await cdp.send('Input.dispatchKeyEvent',{type:'keyUp',...o});};
 const hitWith=async(ch,ev)=>{await openRain();await p.evaluate(ch=>{const f=document.querySelector('#sTal .rainf');const d=document.createElement('div');d.className='rb';d.textContent=ch;f.appendChild(d);window.__rain.blocks.splice(0).forEach(o=>o.b.remove());window.__inj={b:d,ch,y:-40};window.__rain.blocks.push(window.__inj);},ch);
   await raw(ev);await sleep(60);return p.evaluate(()=>!window.__rain.blocks.includes(window.__inj));};
 ok(await hitWith('ק',{code:'KeyT',key:'ק'}),'rain: a Hebrew letter on a key whose code is another letter (label wins) is hit');
 ok(await hitWith('ק',{code:'',key:'e'}),'rain: a key with no code but the Latin label e hits ק');
 ok(await hitWith('ף',{code:'Unidentified',key:';'}),'rain: a key with an unknown code but the Latin label ; hits ף');

 const inject=ch=>p.evaluate(ch=>{const f=document.querySelector('#sTal .rainf');const d=document.createElement('div');d.className='rb';d.textContent=ch;f.appendChild(d);window.__rain.blocks.splice(0).forEach(o=>o.b.remove());window.__inj={b:d,ch,y:-40};window.__rain.blocks.push(window.__inj);},ch);
 const gone=()=>p.evaluate(()=>!window.__rain.blocks.includes(window.__inj));
 const scoreOf=()=>p.evaluate(()=>+document.querySelector('#sTal .score').textContent.match(/⭐ (\d+)/)[1]);
 const countNo=()=>p.evaluate(()=>{if(window.__noN===undefined){window.__noN=0;const s=window.OREN.sfx,o=s.no;s.no=function(){window.__noN++;return o.apply(this,arguments);};}return window.__noN;});
 /* --- focus: a stray input that eats keys holds the focus when the game opens; the very first key press must still hit (no removing the input, no reopening) --- */
 await p.evaluate(()=>{const i=document.createElement('input');i.id='stray';i.style.cssText='position:fixed;left:0;top:0;opacity:.01';i.onkeydown=e=>e.stopPropagation();document.body.appendChild(i);i.focus();
   window.TAL.S().typ.best={};Array.from({length:window.TAL.TYPE.LESSONS.length},(_,k)=>k).forEach(k=>window.TAL.S().typ.best[k]=3);window.TAL.ACT['type-rain'].run(window.OREN.showMap);});
 await inject('ל');await press('ל','en');await sleep(60);
 ok(await gone(),'rain: the first key press right after the screen opens hits, although an input that eats keys held the focus (grab() takes it)');
 await p.evaluate(()=>{const o=document.querySelector('#stray');o&&o.remove();});
 /* --- a wrong letter while other letters fall: the block stays, the score does not change, "no" plays, the game goes on --- */
 await openRain();await countNo();await inject('ל');
 const s0=await scoreOf(),n0=await countNo();await press('ק','en');await sleep(80);
 const s1=await scoreOf(),n1=await countNo();
 ok(!(await gone())&&s1===s0&&n1===n0+1&&await p.evaluate(()=>!!document.querySelector('#sTal .rainf')&&document.querySelector('#ov').hidden),`rain: a wrong letter keeps the block, the score (${s0}->${s1}) and plays "no" once (${n0}->${n1}), the game goes on`);
 await p.evaluate(()=>window.__rain.blocks.splice(0).forEach(o=>o.b.remove()));await press('ק','en');await sleep(80);
 ok(await countNo()===n1+1,'rain: a key with no falling letter plays "no" too');
 /* --- #1666 cause: keys are dropped while an overlay (#ov) or dialog (#dlg) is open; the letters must not keep falling behind it --- */
 for(const sel of ['#ov','#dlg']){
  await openRain();await inject('ל');
  await p.evaluate(sel=>{const e=document.querySelector(sel);e.innerHTML='<div class="card"><h2>x</h2></div>';e.hidden=false;},sel);
  const y0=await p.evaluate(()=>window.__inj.y),t0=await p.evaluate(()=>document.querySelector('#sTal .score').textContent);
  await press('ל','en');await sleep(700);
  const y1=await p.evaluate(()=>window.__inj.y),t1=await p.evaluate(()=>document.querySelector('#sTal .score').textContent);
  ok(y1===y0&&t1===t0,`rain: while ${sel} is open the letters and the clock stand still (y ${Math.round(y0)}->${Math.round(y1)}, "${t0}"->"${t1}") and the key is not eaten later`);
  await p.evaluate(sel=>{const e=document.querySelector(sel);e.hidden=true;e.innerHTML='';},sel);
  await press('ל','en');await sleep(80);
  ok(await gone(),`rain: after ${sel} closes the key hits again and the game goes on`);
 }
 /* --- lessons: real keys for both layouts --- */
 for(const layout of ['en','he']){
  await p.evaluate(()=>{window.TAL.ACT['type-lessons'].run(window.OREN.showMap);});await sleep(200);
  await p.evaluate(()=>document.querySelector('#sTal .lvgo').click());await sleep(200);
  let n=0;
  for(let k=0;k<400;k++){
    if(!await p.evaluate(()=>document.querySelector('#ov').hidden))break;
    const ch=await p.evaluate(()=>{return window.__type?window.__type.cur:null;});
    if(ch==null){await sleep(50);continue;}
    const c=ch;
    if(c===' '){await raw({code:'Space',key:' ',windowsVirtualKeyCode:32});}
    else if(c==='Enter'){await raw({code:'Enter',key:'Enter',windowsVirtualKeyCode:13});}
    else if(c==='Backspace'){await raw({code:'Backspace',key:'Backspace',windowsVirtualKeyCode:8});}
    else await press(c,layout);
    await sleep(15);n++;
  }
  ok(await p.evaluate(()=>!document.querySelector('#ov').hidden),`lessons, layout ${layout}: real key presses finish the lesson (${n} keys)`);
 }
 /* --- #1729 the typing course --- */
 const FIN=await p.evaluate(()=>window.TAL.TYPE.FINGER);
 const openLvl=async n=>{await p.evaluate(n=>{document.querySelector('#ov').hidden=true;const O=window.OREN,T=window.TAL;T.S().typ.c={};for(let k=0;k<n;k++)T.S().typ.c[k]=3;T.ACT['type-lessons'].run(O.showMap);document.querySelector('#sTal .lvgo').click();},n);await sleep(250);};
 const typeKey=async c=>{if(c===' ')await raw({code:'Space',key:' ',windowsVirtualKeyCode:32});else if(c==='Enter')await raw({code:'Enter',key:'Enter',windowsVirtualKeyCode:13});else if(c==='Backspace')await raw({code:'Backspace',key:'Backspace',windowsVirtualKeyCode:8});else await press(c,'he');await sleep(12);};
 const runLevel=async(wrongFirst)=>{let bad=0,wrong=0;for(let k=0;k<400;k++){if(!await p.evaluate(()=>document.querySelector('#ov').hidden))break;
   const st=await p.evaluate(()=>{const g=document.querySelector('#sTal .kk.tgt'),f=document.querySelector('#sTal .thand .fg.on');return {cur:window.__type&&window.__type.cur,lit:g&&g.dataset.k,f:f&&+f.dataset.f};});
   if(st.cur==null){await sleep(40);continue;}
   if(st.lit!==st.cur||st.f==null||st.f!==(st.cur===' '?8:/^(Enter|Backspace)$/.test(st.cur)?7:FIN[st.cur]))bad++;
   if(wrongFirst&&!wrong){wrong=1;await typeKey(st.cur==='ש'?'ל':'ש');}
   await typeKey(st.cur);}return bad;};
 const tL=Date.now();await openLvl(0);
 ok(await p.evaluate(()=>window.__type.level===0&&window.__type.seq.join()===' ,Enter,Backspace,כ,ח'),'course level 1 = space, Enter, Backspace, then the two bumps כ ח');
 const bad0=await runLevel(false);
 ok(Date.now()-tL<90000&&await p.evaluate(()=>!document.querySelector('#ov').hidden),`course level 1 completes in under 90 s (${Date.now()-tL} ms)`);
 ok(bad0===0,'level 1: the lit key and the lit finger match the target at every step');
 await openLvl(1);
 const seq1=await p.evaluate(()=>window.__type.seq);ok(seq1.every(c=>'שדגכ'.includes(c))&&new Set(seq1).size===4,'level 2 uses exactly the home row letters ש ד ג כ');
 const bad1=await runLevel(true);
 ok(bad1===0,'level 2: the lit key and the finger hint match for every home-row letter');
 ok(await p.evaluate(()=>{const T=window.TAL;return T.S().typ.c[1]>=2&&T.TYPE.curLevel()===2;}),'level up: 2+ stars open the next level (one mistake in 12 keys)');
 await p.evaluate(()=>{document.querySelector('#ov').hidden=true;window.TAL.S().typ.c={0:3,1:1};});
 ok(await p.evaluate(()=>window.TAL.TYPE.curLevel()===1),'1 star: the level is not passed, the same level is offered again');
 let allOk=true;const NL=await p.evaluate(()=>window.TAL.TYPE.COURSE.length);
 for(let n=2;n<NL;n++){await openLvl(n);const b=await runLevel(false);if(b||await p.evaluate(()=>document.querySelector('#ov').hidden))allOk=false;}
 ok(allOk,'every course level 3-'+NL+' (rows, words, his name, sentences) finishes with real key presses');
 await p.evaluate(()=>{document.querySelector('#ov').hidden=true;const T=window.TAL;T.S().typ.c={};delete T.S().typ.lv;T.ACT['type-lessons'].run(window.OREN.showMap);document.querySelector('#sTal .lvgo').click();});await sleep(150);
 await p.evaluate(()=>document.querySelector('#btnBack').click());await sleep(100);
 const once=await p.evaluate(()=>({n:window.TAL.S().typ.lv&&window.TAL.S().typ.lv.n,off:window.TAL.TYPE.leftTwice()}));
 await p.evaluate(()=>{window.TAL.ACT['type-lessons'].run(window.OREN.showMap);document.querySelector('#sTal .lvgo').click();});await sleep(150);
 await p.evaluate(()=>document.querySelector('#btnBack').click());await sleep(100);
 const twice=await p.evaluate(()=>{window.__typeInvite=1;return {n:window.TAL.S().typ.lv.n,off:window.TAL.TYPE.leftTwice(),due:window.TAL.typeInviteDue(),pool:window.TAL.dailyPool().includes('type-lessons')};});
 ok(once.n===1&&!once.off&&twice.n===2&&twice.off&&!twice.due&&!twice.pool,'left a level early twice today: no invite and not on the path again today '+JSON.stringify({once,twice}));
 const menu=await p.evaluate(()=>{const T=window.TAL;T.openBuilding(T.ACT['type-lessons'].b);return [...document.querySelectorAll('#sTal .actc .an')].map(e=>e.textContent).includes('לוֹמְדִים לְהַקְלִיד')||!!document.querySelector('#sTal .lvgo');});
 ok(menu,'left twice: the keyboard tower still lists the typing lessons, so he can choose it himself');
 await p.evaluate(()=>{window.__typeInvite=1;const T=window.TAL;delete T.S().typ.lv;delete T.S().typ.inv;T.S().typ.c={};window.__onw=0;T.typeInvite(()=>{window.__onw++;});});await sleep(100);
 const invS=await p.evaluate(()=>({kb:!!document.querySelector('#sTal .tinv .kb'),btns:[...document.querySelectorAll('#sTal button')].map(b=>b.textContent.trim()),h:document.querySelector('#sTal h1').textContent}));
 ok(invS.kb&&invS.btns.length===1&&invS.btns[0]==='לֹא עַכְשָׁו'&&invS.h===NAME+', בּוֹא נִלְמַד לְהַקְלִיד!','invite: the friend line, a big keyboard, one small "not now" and no continue button '+JSON.stringify(invS));
 await sleep(2600);
 ok(await p.evaluate(()=>document.querySelector('#sTal .tblk')!==null),'invite: the typing level starts by itself after ~2 s');
 await p.evaluate(()=>{document.querySelector('#ov').hidden=true;const T=window.TAL;delete T.S().typ.lv;window.__onw=0;T.typeInvite(()=>{window.__onw++;});document.querySelector('#sTal .tinv button').click();});await sleep(2600);
 ok(await p.evaluate(()=>window.__onw===1&&document.querySelector('#sTal .tblk')===null),'invite: "not now" goes on and the level does not start');
 await p.evaluate(()=>{const T=window.TAL;T.S().typ.inv={d:window.OREN.today(),n:3,t:0};delete T.S().typ.lv;});
 ok(await p.evaluate(()=>!window.TAL.typeInviteDue()),'invite: at most 3 times a day');
 /* the start of a session: a fresh day, the big home 'הַמְשֵׁךְ' opens with the invite; 'not now' goes on to the first mission */
 await p.evaluate(()=>{const T=window.TAL,O=window.OREN;document.querySelector('#ov').hidden=true;window.__typeInvite=1;delete T.S().typ.lv;delete T.S().typ.inv;T.S().typ.c={};delete T.S().daily;O.showMap();});await sleep(400);
 const due0=await p.evaluate(()=>window.TAL.typeInviteDue());
 /* one evaluate: the invite is drawn at once on the tap (its ~2 s auto-start is shortened in test mode), then 'not now' */
 const st0=await p.evaluate(()=>{const q=s=>document.querySelector(s);q('#sHome .bigbtn.huge').click();const inv=q('#sTal .tinv'),h=(q('#sTal .tinv h1')||{}).textContent||'';const no=q('#sTal .tinv button');if(no)no.click();return {inv:!!inv,h};});
 ok(due0&&st0.inv&&st0.h.startsWith(NAME),'session start: a fresh day, the home start shows the typing invite first '+JSON.stringify({due0,st0}));
 await sleep(300);
 /* the invite counts only while its screen shows: a first mission on another screen (a math level) leaves it in the hidden #sTal */
 const st1=await p.evaluate(()=>({inv:!!document.querySelector('#sTal .tinv')&&!document.querySelector('#sTal').hidden,blk:!!document.querySelector('#sTal .tblk'),t:(window.TAL.S().daily||{t:[]}).t,home:!document.querySelector('#sHome').hidden}));
 ok(!st1.inv&&!st1.blk&&(st1.t.length>0||st1.home),'session start: "not now" goes on (the day\'s first mission, or home when startDay finds none) '+JSON.stringify(st1));
 await p.evaluate(()=>{const T=window.TAL;T.S().typ.days={};T.S().typ.days[window.OREN.today()]={l:2,a:92,n:1};});
 const par=await p.evaluate(()=>{const box=document.createElement('div');window.PDAY.view(box,{sec:(b,t,html)=>{const d=document.createElement('section');d.innerHTML='<h3>'+t+'</h3>'+(html||'');b.appendChild(d);return d;},nowTop:()=>{},more:()=>{}});return box.textContent;});
 ok(/הקלדה/.test(par)&&/92%/.test(par),'parent day view shows the typing level and the accuracy');
 ok(errs.length===0,'no page errors'+(errs.length?': '+errs[0]:''));
 await b.close();L.finish('typekeys',lines);
})().catch(e=>{console.log('FAIL crash '+e.message);process.exit(1);});
