// #1666: the typing games get real key presses (rain game + lessons), with the OS layout English and Hebrew.
// Keys go through CDP Input.dispatchKeyEvent (a real keydown with its own `code` and `key`), never through window.__rain.hit.
const L = require('./lib');
const {chromium}=require('playwright');
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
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
 const openRain=async()=>{await p.evaluate(()=>{window.TAL.S().typ.best={}; [...Array(13).keys()].forEach(k=>window.TAL.S().typ.best[k]=3);window.TAL.ACT['type-rain'].run(window.OREN.showMap);});await sleep(300);};
 for(const layout of ['en','he']){
  await openRain();
  const bad=[];
  for(const ch of all){
    /* inject a block of this letter at the top (after clearing the natural ones), then press its key: the count of that letter must drop */
    const n0=await p.evaluate(ch=>{window.__rain.blocks.splice(0).forEach(o=>o.b.remove());const f=document.querySelector('#sTal .rainf');const d=document.createElement('div');d.className='rb';d.textContent=ch;f.appendChild(d);window.__inj={b:d,ch,y:-40};window.__rain.blocks.push(window.__inj);return 1;},ch);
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
 /* --- focus: a stray element that eats keys (a parent-panel style input) must not keep the kid's keys --- */
 await p.evaluate(()=>{window.TAL.S().typ.best={};const i=document.createElement('input');i.id='stray';i.style.cssText='position:fixed;left:0;top:0;opacity:.01';i.onkeydown=e=>e.stopPropagation();document.body.appendChild(i);i.focus();window.TAL.ACT['type-rain'].run(window.OREN.showMap);});
 await sleep(200);
 ok(await p.evaluate(()=>{const i=document.querySelector('#stray');return document.activeElement!==i;}),'rain: focus is taken when the game opens (a stray focused input is blurred)');
 await p.evaluate(()=>{const o=document.querySelector('#stray');o&&o.remove();});
 ok(await hitWith('ל',{code:'KeyK',key:'k'}),'rain: the first key press right after the screen opens hits');
 /* --- wrong key / key with no falling letter: "no" sound, game goes on --- */
 await openRain();
 await p.evaluate(()=>{window.__noN=0;const s=window.OREN.sfx,o=s.no;s.no=function(){window.__noN++;return o.apply(this,arguments);};window.__rain.blocks.splice(0).forEach(o=>o.b.remove());});
 await press('ק','en');await sleep(80);
 const r=await p.evaluate(()=>({no:window.__noN,score:document.querySelector('#sTal .score').textContent,alive:!!document.querySelector('#sTal .rainf')&&document.querySelector('#ov').hidden}));
 ok(r.no>=1&&r.alive,'rain: a key with no falling letter plays the "no" sound and the game goes on');
 /* --- lessons: real keys for both layouts --- */
 for(const layout of ['en','he']){
  await p.evaluate(()=>{window.TAL.ACT['type-lessons'].run(window.OREN.showMap);});await sleep(200);
  await p.evaluate(()=>document.querySelector('#sTal .lvgo').click());await sleep(200);
  let n=0;
  for(let k=0;k<400;k++){
    if(!await p.evaluate(()=>document.querySelector('#ov').hidden))break;
    const ch=await p.evaluate(()=>{const c=document.querySelector('#sTal .tc.cur');return c?c.textContent:null;});
    if(ch==null){await sleep(50);continue;}
    const c=ch.trim()===''||ch===' '?' ':ch;
    if(c===' '){const o={code:'Space',key:' ',windowsVirtualKeyCode:32};await cdp.send('Input.dispatchKeyEvent',{type:'keyDown',...o});await cdp.send('Input.dispatchKeyEvent',{type:'keyUp',...o});}
    else await press(c,layout);
    await sleep(15);n++;
  }
  ok(await p.evaluate(()=>!document.querySelector('#ov').hidden),`lessons, layout ${layout}: real key presses finish the lesson (${n} keys)`);
 }
 ok(errs.length===0,'no page errors'+(errs.length?': '+errs[0]:''));
 await b.close();L.finish('typekeys',lines);
})().catch(e=>{console.log('FAIL crash '+e.message);process.exit(1);});
