// Opens and plays every Talents City activity to completion through test hooks.
const L = require('./lib');
const {chromium}=require('playwright');
const URL=L.URL;const sleep=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{const b=await chromium.launch();const ctx=await b.newContext({viewport:{width:1366,height:700}});
 await ctx.addInitScript(()=>{try{localStorage.clear()}catch(e){};window.__fast=true;});
 const p=await ctx.newPage();const errs=[];p.on('pageerror',e=>errs.push(e.message));p.on('console',m=>{if(m.type()==='error'&&!/fonts|ERR_|Failed to load/.test(m.text()))errs.push('console: '+m.text());});
 await p.goto(URL);await L.noCoach(p);await sleep(400);await p.evaluate(()=>{const O=window.OREN;O.save.story.intro=1;O.save.set={brk:0,hide:{}};O.save.prof={an:'cat',col:'#3a8fc4',love:'art'};O.showMap();});
 const only=process.argv[2];
 const ids=(await p.evaluate(()=>Object.keys(window.TAL.ACT))).filter(i=>!only||i===only);const res=[];
 const ovOpen=()=>p.evaluate(()=>!document.querySelector('#ov').hidden);
 const tl=id=>p.evaluate(id=>(window.TAL.S().tl[id]||{}).s|0,id);
 async function quizLoop(n=80){for(let k=0;k<n;k++){if(await ovOpen())return true;await p.evaluate(()=>{const q=window.__quiz;if(!q||!q.wrap.isConnected)return;const c=q.wrap.querySelector('.chs');if(c&&c.children[q.ans])c.children[q.ans].click();});await sleep(120);}return ovOpen();}
 const click=sel=>p.evaluate(sel=>{const e=document.querySelector(sel);if(e)e.click();return !!e;},sel);
 /* batch A packs: each is played to the end in its own suite (gaps, read-bank2, music2, chess, explore2); here we only open it and check the screen is not empty */
 const OPENED=async()=>{const n=await p.evaluate(()=>document.querySelector('#sTal').children.length+(document.querySelector('#ov').hidden?0:1));return n>0?'skip':'EMPTY SCREEN';};
 /* batch B: the thinking tracks and reading comprehension are answered through window.__think (always the right option) */
 const THK=async()=>{for(let k=0;k<500&&!(await ovOpen());k++){await p.evaluate(()=>{const q=window.__think;if(!q||!q.wrap.isConnected)return;const c=q.wrap.querySelector('.chs');if(c&&c.children[q.ans])c.children[q.ans].click();});await sleep(120);}};
 /* batch C: math training (answers through window.__learn; the placement screen first when it comes) and paper & pencil (math: type the result, writing: tick "done") */
 const LNM=async()=>{for(let r=0;r<4&&!(await tl('ln-math'));r++){if(await ovOpen()){await click('#ov .bigbtn');await sleep(200);}
   for(let k=0;k<400&&!(await ovOpen());k++){await p.evaluate(()=>{const q=window.__learn,w=document.querySelector('#sTal'),row=w.querySelector('.chs');
     if(row&&q&&q.wrap&&q.wrap.isConnected&&row.children[q.ans]&&!row.children[q.ans].disabled){row.children[q.ans].click();return;}
     const nb=w.querySelector('.hintbox:not([hidden]) .bigbtn')||(!row&&w.querySelector('.btnrow .bigbtn'));if(nb)nb.click();});await sleep(100);}}};
 const LNP=async()=>{await p.evaluate(()=>{window.__learn=null;});await click('#sTal .lnpaper .btnrow .bigbtn');await sleep(200);
   const t=await p.evaluate(()=>{const q=window.__learn;if(q&&q.type){q.type(q.ans);return 1;}const d=document.querySelector('.lnchk .btnrow .bigbtn');if(d){d.click();return 2;}return 0;});
   if(!t){await click('#sTal .lnpaper .btnrow .bigbtn');await sleep(200);await click('.lnchk .btnrow .bigbtn');}await sleep(300);};
 const SCI=async()=>{await p.evaluate(()=>window.EXPLORE2.step());await sleep(1300);await p.evaluate(()=>{const b=document.querySelector('#sTal .e2simbtn');if(b)b.click();});await sleep(3200);await p.evaluate(()=>{const b=document.querySelector('#sTal .e2next');if(b)b.click();});await sleep(300);for(let k=0;k<12&&!(await ovOpen());k++){await p.evaluate(()=>{const b=[...document.querySelectorAll('#sTal .bigbtn')].find(x=>x.offsetParent&&!x.disabled);if(b)b.click();});await sleep(200);}};
/* activities that are not questions (stories, free play, canvas, pet, breathing...) or that have their own suite */
 const EVSKIP=new Set(['art-draw','art-gal','mind-breath','mind-feel','mind-jar','mind-sounds','mind-scan','story-new','mus-piano','type-lessons','type-rain','type-workshop','code-maze']);
const S={
  'read-rc':THK,'think-pat':THK,'think-ana':THK,'think-ser':THK,'think-rel':THK,'think-mat':THK,'think-sen':THK,
  'ln-math':LNM,'ln-paper':LNP,
  'shop-coins':async()=>{for(let k=0;k<400&&!(await ovOpen());k++){await p.evaluate(()=>{const w=document.querySelector('#sTal .shop'),s=window.__shop;if(!w||!s||w.querySelector('.coins').dataset.lock)return;let n=s.price;for(const v of [10,5,2,1])while(n>=v){w.querySelector(`.cbank .coinb[data-v="${v}"]`).dispatchEvent(new MouseEvent('click',{bubbles:true}));n-=v;}w.querySelector('.shcheck').click();});await sleep(100);}},
  'bridge-measure':async()=>{for(let k=0;k<400&&!(await ovOpen());k++){await p.evaluate(()=>{const w=document.querySelector('#sTal .bridge'),b=window.__bridge;if(!w||!b||w.querySelector('.brcheck').disabled)return;const n=w.querySelectorAll('.brgap .brcell').length;const cur=+w.querySelector('.brnum').textContent;for(let x=cur;x<n;x++)w.querySelector('.brplus').click();w.querySelector('.brcheck').click();});await sleep(100);}},
  'array-share':async()=>{for(let k=0;k<400&&!(await ovOpen());k++){await p.evaluate(()=>{const w=document.querySelector('#sTal .arscr'),b=window.__arr;if(!w||!b||w.querySelector('.archeck').disabled)return;const set=(k,n)=>{const st=w.querySelector('[data-k='+k+']');let c=+st.querySelector('.arnum').textContent;while(c<n){st.querySelector('.arplus').click();c++;}while(c>n){st.querySelector('.arminus').click();c--;}};set('t',b.op==='×'?b.res:b.res);if(b.needLeft)set('o',b.left);w.querySelector('.archeck').click();});await sleep(100);}},
  'fraction-bridge':async()=>{await p.evaluate(()=>{const f=window.__fb,t=f.sol.map(x=>({n:x.n,d:x.d}));t.push({n:f.sol[0].n,d:f.sol[0].d});window.__fbSet(t.reverse());});for(let k=0;k<80&&!(await ovOpen());k++){await p.evaluate(()=>{const w=document.querySelector('#sTal .fb');if(!w||w.classList.contains('built')||!window.__fb)return;/* #3551 a decoy can equal a solution piece (3/4, 2/3, 1/6): take the solution minus what is already in the gap, else the decoy copy is clicked again and again and the bridge never fills */const need=window.__fb.sol.slice();for(const g of w.querySelectorAll('.fbgap .fbp')){const i=need.findIndex(x=>x.n===+g.dataset.n&&x.d===+g.dataset.d);if(i>=0)need.splice(i,1);}for(const x of need){const b=[...w.querySelectorAll('.fbtray .fbp')].find(e=>+e.dataset.n===x.n&&+e.dataset.d===x.d);if(b){b.click();return;}}});await sleep(150);}},
  'fraction-forms':async()=>{for(let k=0;k<400&&!(await ovOpen());k++){await p.evaluate(()=>{const w=document.querySelector('#sTal .fr'),b=window.__fr;if(!w||!b||w.querySelector('.frcheck').disabled)return;let c=+w.querySelector('.frnum').textContent;while(c<b.n2){w.querySelector('.frplus').click();c++;}while(c>b.n2){w.querySelector('.frminus').click();c--;}w.querySelector('.frcheck').click();});await sleep(100);}},
  'place-blocks':async()=>{for(let k=0;k<400&&!(await ovOpen());k++){await p.evaluate(()=>{const w=document.querySelector('#sTal .place'),b=window.__place;if(!w||!b||w.querySelector('.plcheck').disabled)return;const set=(k,n)=>{const st=w.querySelector('[data-k='+k+']');let c=+st.querySelector('.plnum').textContent;while(c<n){st.querySelector('.plplus').click();c++;}while(c>n){st.querySelector('.plminus').click();c--;}};set('t',Math.floor(b.res/10));set('o',b.res%10);w.querySelector('.plcheck').click();});await sleep(100);}},
  'pizza-share':async()=>{for(let k=0;k<400&&!(await ovOpen());k++){await p.evaluate(()=>{const w=document.querySelector('#sTal .pizza'),b=window.__pizza;if(!w||!b||w.querySelector('.pzcheck').disabled)return;const cur=+w.querySelector('.pznum').textContent;for(let x=cur;x<b.each;x++)w.querySelector('.pzplus').click();w.querySelector('.pzcheck').click();});await sleep(100);}},
  'write-mix':OPENED,
  'write-paper':OPENED,
  'read-nik':OPENED,
  'read-flu':OPENED,
  'write-spell':OPENED,
  'mus2-rhythm':OPENED,
  'mus3-copy':OPENED,
  'mus3-song':OPENED,
  'mus3-inst':OPENED,   /* #3196: played in music2.test.js */
  'chess-board':OPENED,'games-hub':OPENED,   /* #2208: hub only, played in chess4.test.js */
  'chess-world':OPENED,'chess-duo':OPENED,'chess-practice':OPENED,'chess-daily':OPENED,   /* #1750: played in chess4.test.js */
  'sky-sun':OPENED,
  'sky-planets':OPENED,
  'sky-order':OPENED,
  'sky-astro':OPENED,
  'nat-home':OPENED,
  'nat-groups':OPENED,
  'nat-cycle':OPENED,
  'nat-il':OPENED,
  'map-read':OPENED,
  'map-il':OPENED,
  'map-world':OPENED,
  'map-flags':OPENED,
  'his-then':OPENED,
  'his-inv':OPENED,
  'his-old':OPENED,
  'yr-hol':OPENED,
  'yr-order':OPENED,
  'yr-sport':OPENED,
  'blk-plan':OPENED,
  'blk-count':OPENED,
  'blk-mirror':OPENED,
  'blk-view':OPENED,
  'blk-free':OPENED,
  'read-build':async()=>{for(let k=0;k<200&&!(await ovOpen());k++){await p.evaluate(()=>{const b=[...document.querySelectorAll('#sTal .chs .chb')].filter(x=>!x.disabled);if(b.length)b[Math.floor(Math.random()*b.length)].click();});await sleep(60);}},
  'type-lessons':async()=>{await click('#sTal .lvgo');await sleep(200);const inv=await p.evaluate(()=>{const C=window.TAL.TYPE.CODE;const o={Enter:'Enter',Backspace:'Backspace'};for(const k in C)o[C[k]]=k;return o;});
    for(let k=0;k<400&&!(await ovOpen());k++){const ch=await p.evaluate(()=>window.__type?window.__type.cur:null);if(ch==null){await sleep(100);continue;}const code=ch===' '?'Space':inv[ch];if(!code){console.log('no code for',JSON.stringify(ch));break;}await p.keyboard.press(code);await sleep(20);}},
  'type-workshop':async()=>{await sleep(300);for(let k=0;k<30&&!(await ovOpen());k++){const ch=await p.evaluate(()=>window.__shop?window.__shop.cur:null);if(ch==null){await sleep(100);continue;}await p.evaluate(c=>document.dispatchEvent(new KeyboardEvent('keydown',{key:c,code:c.length>1||c===' '?({' ':'Space',Enter:'Enter',Backspace:'Backspace'})[c]:'',bubbles:true,cancelable:true})),ch);await sleep(60);}},
  'type-rain':async()=>{await sleep(500);await p.evaluate(()=>{window.__rain.blocks.slice().forEach(o=>window.__rain.hit(o.ch));window.__rain.finish();});await sleep(500);},
  'mus-rhythm':async()=>{for(let k=0;k<12&&!(await ovOpen());k++){await click('#sTal .bigbtn');await sleep(30);await p.evaluate(()=>{const on=window.__rhythm.onsets();on.forEach(t=>setTimeout(()=>window.__rhythm.tap(),Math.max(0,t-performance.now())));});await sleep(1500);}},
  'mus-piano':async()=>{await click('#sTal .pmode:nth-child(2)');await sleep(200);for(let k=0;k<200&&!(await ovOpen());k++){await p.evaluate(()=>{const P=window.__piano;if(P.song&&P.pos<P.song[1].length)P.press(P.song[1][P.pos]);});await sleep(40);}},
  'sci-phys':SCI,'sci-bio':SCI,'sci-chem':SCI,
  'sci-plant':async()=>{for(let k=0;k<4;k++){await p.evaluate(()=>{window.__plant.water();window.__plant.next();});await sleep(50);}await sleep(400);await quizLoop();},
  'sci-states':async()=>{await click('#sTal > .bigbtn');await quizLoop();},'sci-day':async()=>{await click('#sTal > .bigbtn');await quizLoop();},
  'sci-circ':async()=>{const bs=await p.$$('#sTal .btnrow button');await bs[0].click();await bs[1].click();await sleep(500);await quizLoop();},
  'art-draw':async()=>{await p.evaluate(()=>{window.__art.paint(0,2);window.__art.paint(17,5);window.__art.fill(100,8);window.__art.save();});},
  'art-gal':async()=>{const n=await p.evaluate(()=>{window.TAL.S().tunes=[[60,62]];window.TAL.ACT['art-gal'].run(()=>{});return document.querySelectorAll('#sTal .gltune').length;});return n===1?'skip':'NO TUNE';},   // #1022
  'art-cbn':async()=>{await p.evaluate(()=>window.__cbn.solve());await sleep(500);},
  'art-mix':async()=>{await p.evaluate(()=>{const b=document.querySelectorAll('#sTal .mixb');b[0].click();b[1].click();});await click('#sTal .btnrow .bigbtn');await quizLoop();},
  'art-sym':async()=>{for(let k=0;k<5;k++){await p.evaluate(()=>window.__sym.solve());await sleep(300);}},
  'mind-breath':async()=>{await p.evaluate(()=>window.__breath.finish());const say=await p.evaluate(()=>window.OREN.sayNow);if(!say.includes('אֵיךְ אַתָּה מַרְגִּישׁ'))return 'BAD done say '+say;/* #3938 */await click('#sTal .face');},
  'mind-feel':async()=>{await click('#sTal .face');await sleep(100);},
  'mind-jar':async()=>{await p.evaluate(()=>{const b=document.querySelectorAll('#sTal .thb');[0,3,5].forEach(i=>b[i].click());});await click('#sTal .btnrow .bigbtn');},
  'mind-sounds':async()=>{   // #1582: 60 s timer, 4 choices (no night in the field), done flow after the minute
    const pre=await p.evaluate(()=>({n:[...document.querySelectorAll('#sTal .ambb span:last-child')].map(x=>x.textContent),sec:window.__sounds.sec,txt:window.__sounds.text}));
    if(pre.n.length!==4||pre.n.some(x=>x.includes('בַּשָּׂדֶה'))||pre.sec!==60||!pre.txt.endsWith('1:00'))return 'BAD '+JSON.stringify(pre);
    await click('#sTal .ambb');await sleep(300);await click('#sTal .ambb:nth-child(2)');await sleep(300);
    await p.evaluate(()=>window.__sounds.finish());await sleep(200);
    return await p.evaluate(()=>document.querySelectorAll('#sTal .face').length===4&&!document.querySelector('#sTal .ambb')&&window.OREN.sayNow.includes('אֵיךְ אַתָּה מַרְגִּישׁ')?'skip':'NO DONE FLOW');},   // #3938 the spoken line is the done line, not 'pick a sound'
  'mind-scan':async()=>{for(let k=0;k<9&&!(await ovOpen());k++){await click('#sTal .btnrow .bigbtn');await sleep(50);}},
  'code-maze':async()=>{let ok=0;for(let i=0;i<15;i++){await p.evaluate(()=>{document.querySelector('#ov').hidden=true;window.TAL.ACT['code-maze'].run(()=>{});});await sleep(100);await p.locator('#sTal .lvgo').click();await sleep(100);
      const L=await p.evaluate(()=>({n:window.__code.L.n,opt:window.__code.L.opt,len:window.__code.L.len,rep:window.__code.L.rep}));await p.evaluate(()=>window.__code.solve());for(let k=0;k<150&&!(await ovOpen());k++)await sleep(50);if(await ovOpen())ok++;console.log('  code lvl',i+1,JSON.stringify(L));}
    return 'levels '+ok+'/15 stars '+JSON.stringify(await p.evaluate(()=>window.TAL.S().code));},
  'think-sudoku':async()=>{for(let k=0;k<3;k++){await p.evaluate(()=>window.__sud.solve());await sleep(300);}},
  /* #6214 the opening voice line and the sentence on screen: the same words and vowel signs (only the arrows hint is screen-only) */
  'think-maze':async()=>{const m=await p.evaluate(()=>({say:window.OREN.sayNow.split('\u2063').pop().trim()/* a first-time lesson sentence is spoken before it */,line:[...document.querySelector('#sTal .lsent').childNodes].filter(n=>!(n.classList&&n.classList.contains('rdb'))).map(n=>n.textContent).join('').replace(' (אֶפְשָׁר גַּם עִם הַחִצִּים)','')}));
    res.push((m.line&&m.say===m.line?'PASS':'FAIL')+' #6214 maze: the spoken line is the sentence on screen: '+JSON.stringify(m));
    await p.evaluate(()=>window.__maze.solve());await sleep(400);},
  'think-mem':async()=>{
    const size=()=>p.locator('#sTal .memg .mc').count();
    res.push((await size()===8?'PASS':'FAIL')+' memory: a fresh save starts with four pairs');
    await p.evaluate(()=>{const T=window.TAL;T.S().tl['think-mem']={n:12,s:3};T.ACT['think-mem'].run(()=>{});});
    res.push((await size()===12?'PASS':'FAIL')+' memory: an old save starts with six pairs');
    for(const [result,next] of [['two stars',16],['perfect',16],['weak',16],['perfect',16],['weak',16],['weak',12],['weak',12],['weak',8],['weak',8],['weak',8]]){
      await p.evaluate(async result=>{
        const cards=[...document.querySelectorAll('#sTal .memg .mc')];
        const by=new Map();
        for(const c of cards){if(!by.has(c.dataset.k))by.set(c.dataset.k,[]);by.get(c.dataset.k).push(c);}
        const pairs=[...by.values()];
        const misses=result==='weak'?pairs.length+1:result==='two stars'?Math.floor(pairs.length/2)+1:0;
        const wait=async ready=>{
          const until=performance.now()+2000;
          while(!ready()&&performance.now()<until)await new Promise(r=>setTimeout(r,10));
          if(!ready())throw new Error('Memory cards did not settle');
        };
        for(let i=0;i<misses;i++){
          const [a]=pairs[0],[b]=pairs[1];a.click();b.click();
          await wait(()=>!a.classList.contains('flip')&&!b.classList.contains('flip'));
        }
        for(const [a,b] of pairs){a.click();b.click();await wait(()=>b.classList.contains('got'));}
      },result);
      await p.locator('#ov [data-act="again"]').waitFor();
      await click('#ov [data-act="again"]');
      const actual=await size();
      res.push((actual===next?'PASS':'FAIL')+` memory: ${result} gives ${actual} cards next, expected ${next}`);
    }
  },
  'write-trace':async()=>{await p.evaluate(()=>window.__wr.scribble());await p.evaluate(()=>window.__wr.ok());const f=await p.evaluate(()=>document.querySelector('#sTal .lcap').textContent);
    let r='scribble-> '+f;await click('#sTal .bigbtn.plain');
    for(let k=0;k<4;k++){const sc=await p.evaluate(()=>{window.__wr.fill();return window.__wr.score();});r+=` | cov ${sc.cov.toFixed(2)} out ${sc.out.toFixed(2)}`;await p.evaluate(()=>window.__wr.ok());await sleep(300);}return r;},
 };
 for(const id of ids){await p.evaluate(()=>{document.querySelector('#ov').hidden=true;window.TAL.openHub();});await sleep(80);const e0=errs.length;/* #3259 an empty event buffer per activity: nobody sends it here, so after ~100 activities it sits at EV.max (600) full of answers/missions (tier 2) and evTrim cuts the q events (tier 1) of the next one */const ev0=await p.evaluate(()=>{window.__EV.buf=[];return window.__EV.n;});
   const avail=await p.evaluate(id=>{const a=window.TAL.ACT[id];return !a.avail||a.avail();},id);if(!avail){res.push(`---- ${id}: unavailable here (dictation)`);continue;}
   if(id==='write-trace'){await p.evaluate(()=>window.TAL.ACT['write-trace'].run(()=>{}));await sleep(100);await click('#sTal .btnrow .bigbtn');}
   else if(id.startsWith('story-')){await p.evaluate(id=>window.TAL.ACT[id].run(()=>{}),id);await sleep(100);for(let k=0;k<6&&await p.evaluate(()=>!!document.querySelector('#sTal .stgo'));k++){await click('#sTal .btnrow .bigbtn:last-child');await sleep(150);}}
   else if(id!=='code-maze')await p.evaluate(id=>window.TAL.ACT[id].run(()=>{}),id);
   await sleep(150);let extra='';
   if(S[id])extra=await S[id]()||'';else if(!(await quizLoop()))extra='QUIZ NOT DONE';
   await sleep(200);
   /* #1924 every played activity logs a question event and an answer event (right/wrong, time, level): ids and numbers only (#786) */
   { const evs=await p.evaluate(n=>window.OREN.evBuf().filter(e=>e.i>n),ev0),qs=evs.filter(e=>e.k==='q'),as=evs.filter(e=>e.k==='ans');
     const bad=[...qs,...as].filter(e=>Object.entries(e).some(([k,v])=>k!=='x'&&typeof v==='string'&&/[\u0590-\u05ff]/.test(v)));
     if(process.env.EVDBG)console.log(id,JSON.stringify(evs.slice(0,4)));if(EVSKIP.has(id)||extra==='skip'){}else if(!(qs.length>=1&&as.length>=1&&as.every(e=>(e.ok===0||e.ok===1)&&e.ms>=0)&&qs.every(e=>e.lv!=null)&&as.every(e=>e.lv!=null)&&!bad.length))res.push(`FAIL ${id}: events q ${qs.length} ans ${as.length} no level/ok/ms or free text ${JSON.stringify(bad[0]||'')}`);} 
   const st=await tl(id);res.push(`${(st>0||extra==='skip')&&!/^(BAD|NO DONE)/.test(String(extra))?'PASS':'FAIL'} ${id}: stars ${st} ${extra} errs ${errs.length-e0}`);}
 /* #1924 the rhythm drum is not listed as available here, so it is run directly: 4 rounds -> 4 question events, 4 answer events with the number of beats as level */
 { const n0=await p.evaluate(()=>{document.querySelector('#ov').hidden=true;window.__EV.buf=[];const n=window.__EV.n;window.TAL.ACT['mus-rhythm'].run(()=>{});return n;});
   for(let k=0;k<12&&!(await ovOpen());k++){await click('#sTal .bigbtn');await sleep(30);await p.evaluate(()=>{const on=window.__rhythm.onsets();on.forEach(t=>setTimeout(()=>window.__rhythm.tap(),Math.max(0,t-performance.now())));});await sleep(1500);}
   const evs=await p.evaluate(n=>window.OREN.evBuf().filter(e=>e.i>n),n0),qs=evs.filter(e=>e.k==='q'),as=evs.filter(e=>e.k==='ans');
   res.push((qs.length===4&&as.length===4&&as.every(e=>(e.ok===0||e.ok===1)&&e.ms>=0&&e.lv>=1)&&qs.every(e=>e.lv>=1)?'PASS':'FAIL')+` #1924 mus-rhythm: q ${qs.length} ans ${as.length} ${JSON.stringify(as[0]||{})}`);}
 /* #6117 the plant experiment says why it did not grow, and the line stays on the screen; a day with water and sun says nothing of the kind */
 if(!only||only==='sci-plant'){const btn=t=>p.locator('#sTal .btnrow .bigbtn',{hasText:t}).click(),cap=async()=>{await sleep(100);const l=p.locator('#sTal .lcap');return await l.isVisible()?l.textContent():'(hidden)';};
   await p.evaluate(()=>{document.querySelector('#ov').hidden=true;window.TAL.ACT['sci-plant'].run(()=>{});});
   await btn('הַיּוֹם הַבָּא');const dry=await cap();
   await btn('לְהַשְׁקוֹת');await btn('שֶׁמֶשׁ');await btn('הַיּוֹם הַבָּא');const dark=await cap();
   await btn('שֶׁמֶשׁ');await btn('לְהַשְׁקוֹת');await btn('הַיּוֹם הַבָּא');const grew=await cap();
   res.push((dry==='הַצֶּמַח צָמֵא! צָרִיךְ מַיִם.'?'PASS':'FAIL')+' #6117 plant, next day without water: the thirsty line stays: '+dry);
   res.push((dark==='בְּלִי שֶׁמֶשׁ הַצֶּמַח לֹא גָּדֵל.'?'PASS':'FAIL')+' #6117 plant, next day without sun: the no-sun line stays: '+dark);
   res.push((grew==='הָאֲדָמָה יְבֵשָׁה'?'PASS':'FAIL')+' #6117 plant, a day with water and sun: no reason line: '+grew);}
 /* #6205 drum round: a held Space (one keydown, then repeats) is one tap; separate presses count one each. The clock is pinned to the beat for each key event, so a slow machine changes nothing */
 if(!only||only==='mus-rhythm'){const round=held=>p.evaluate(async held=>{const wait=ms=>new Promise(r=>setTimeout(r,ms));const s=document.querySelector('#sTal');for(let k=0;k<100&&!(s.querySelector(':scope > .bigbtn')&&!s.querySelector(':scope > .bigbtn').disabled);k++)await wait(20);
     const msg=s.querySelector('.lcap');s.querySelector(':scope > .bigbtn').click();const on=window.__rhythm.onsets(),real=performance.now;
     const key=(t,repeat)=>{performance.now=()=>t;try{document.dispatchEvent(new KeyboardEvent('keydown',{code:'Space',key:' ',repeat,bubbles:true,cancelable:true}));}finally{performance.now=real;}};
     on.forEach((t,i)=>{key(t,held&&i>0);if(!held){key(t+1,true);key(t+2,true);}});
     for(let k=0;k<200&&!/בְּדִיּוּק|פָּגַעְתָּ/.test(msg.textContent);k++)await wait(20);return {m:msg.textContent,n:on.length};},held);
   await p.evaluate(()=>{document.querySelector('#ov').hidden=true;window.TAL.ACT['mus-rhythm'].run(()=>{});});
   const each=await round(false),one=await round(true);
   res.push((each.m==='מְעֻלֶּה! בְּדִיּוּק בַּקֶּצֶב.'?'PASS':'FAIL')+` #6205 mus-rhythm: a press on every beat, each held a little, is a perfect round (${each.n} beats): `+each.m);
   res.push((one.n>1&&one.m===`פָּגַעְתָּ בְּ-1 מִתּוֹךְ ${one.n}`?'PASS':'FAIL')+` #6205 mus-rhythm: one Space held through ${one.n} beats is one tap: `+one.m);}
 /* #6233 drum round with the real keyboard, mouse and finger (the browser itself clicks a focused button on Enter, again on every repeat). The clock is pinned to the beat for each press; the round runs at real speed, so the presses always fit in it */
 if(!only||only==='mus-rhythm'){const cdp=await ctx.newCDPSession(p);await cdp.send('Emulation.setTouchEmulationEnabled',{enabled:true});
   const round=async press=>{await p.waitForSelector('#sTal > .bigbtn:not([disabled])');
     const on=await p.evaluate(()=>{window.__fast=false;const real=performance.now.bind(performance);window.__pin=null;performance.now=()=>window.__pin??real();document.querySelector('#sTal > .bigbtn').click();return window.__rhythm.onsets();});
     await p.focus('#sTal .drum');for(let i=0;i<on.length;i++){await p.evaluate(t=>{window.__pin=t;},on[i]);await press(i);}
     const msg=await p.waitForFunction(()=>{const t=document.querySelector('#sTal .lcap').textContent;return /בְּדִיּוּק|פָּגַעְתָּ/.test(t)&&t;},null,{timeout:15000}).then(h=>h.jsonValue());
     await p.evaluate(()=>{delete performance.now;window.__fast=true;});return {m:msg,n:on.length};};
   const perfect='מְעֻלֶּה! בְּדִיּוּק בַּקֶּצֶב.',onlyOne=r=>r.n>1&&r.m===`פָּגַעְתָּ בְּ-1 מִתּוֹךְ ${r.n}`,t=(c,n,r)=>res.push((c?'PASS':'FAIL')+` #6233 mus-rhythm: ${n} (${r.n} beats): ${r.m}`);
   const held=async key=>{const r=await round(()=>p.keyboard.down(key));await p.keyboard.up(key);return r;};
   await p.evaluate(()=>{document.querySelector('#ov').hidden=true;window.TAL.ACT['mus-rhythm'].run(()=>{});});
   const enter=await held('Enter');t(onlyOne(enter),'one Enter held on the drum is one tap',enter);
   const each=await round(async()=>{await p.keyboard.down('Enter');await p.keyboard.down('Enter');await p.keyboard.up('Enter');});t(each.m===perfect,'separate Enter presses count one each',each);
   const space=await held(' ');t(onlyOne(space),'one Space held on the drum is one tap',space);
   const box=await p.locator('#sTal .drum').boundingBox(),x=box.x+box.width/2,y=box.y+box.height/2;
   const hand=await round(async i=>{if(i%2){await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x,y}]});await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});}else await p.mouse.click(x,y);});t(hand.m===perfect,'a click or a touch on the drum counts',hand);
   await cdp.send('Emulation.setTouchEmulationEnabled',{enabled:false});await cdp.detach();}
 /* #6205 the reason the plant did not grow is said once by itself, the voice button says it again, and it is gone once the plant is looked after. A page of its own: real speed and a voice that only writes down */
 if(!only||only==='sci-plant'){const c2=await b.newContext({viewport:{width:1366,height:700}});
   await c2.addInitScript(()=>{try{localStorage.clear()}catch(e){};window.__fast=true;window.__noFamily=true;
     const v={log:[],speaking:false,speak(u){this.log.push(u.text);setTimeout(()=>u.onend&&u.onend(),20);},cancel(){},getVoices(){return [];},onvoiceschanged:null,addEventListener(){}};Object.defineProperty(window,'speechSynthesis',{value:v,configurable:true});});
   const q=await c2.newPage();q.on('pageerror',e=>errs.push(e.message));await q.goto(URL);await L.noCoach(q);
   await q.evaluate(()=>{const O=window.OREN;O.save.story.intro=1;Object.assign(O.save.set,{brk:0});O.save.prof={an:'cat',col:'#3a8fc4',love:'art'};O.showMap();});await sleep(500);
   const heard=async(f,none)=>{await q.evaluate(()=>{speechSynthesis.log=[];});await f();if(!none)await q.waitForFunction(()=>speechSynthesis.log.length>0,null,{timeout:5000}).catch(()=>{});await sleep(900);return q.evaluate(()=>speechSynthesis.log.map(x=>x.trim()));};
   const btn=t=>q.locator('#sTal .btnrow .bigbtn',{hasText:t}).click(),day=()=>btn('הַיּוֹם הַבָּא'),voice=()=>q.click('#btnSay');
   const open=await heard(()=>q.evaluate(()=>{window.__fast=false;window.TAL.ACT['sci-plant'].run(()=>{});}));
   const dry=await heard(day),dryBtn=await heard(voice),dry2=await heard(day);
   const wet=await heard(()=>btn('לְהַשְׁקוֹת'),true),wetBtn=await heard(voice);
   await btn('שֶׁמֶשׁ');const dark=await heard(day),darkBtn=await heard(voice);
   await btn('שֶׁמֶשׁ');await btn('לְהַשְׁקוֹת');const grew=await heard(day,true);
   const is=(a,re)=>a.length===1&&re.test(a[0]),t=(c,n,i)=>res.push((c?'PASS':'FAIL')+' #6205 plant: '+n+': '+JSON.stringify(i));
   const DRY=/^הצמח צמא! צריך מים\.$/,DARK=/^בלי שמש הצמח לא גדל\.$/;
   t(is(open,/השקה את הצמח/),'the opening instruction is still said',open);
   t(is(dry,DRY)&&is(dryBtn,DRY),'no water: the reason is said once, the voice button says it again',[dry,dryBtn]);
   t(is(dry2,DRY),'a second dry day says it again',dry2);
   t(is(dark,DARK)&&is(darkBtn,DARK),'no sun: the reason is said once, the voice button says it again',[dark,darkBtn]);
   t(!wet.length&&is(wetBtn,/^השקה/)&&!grew.length,'after watering no old reason: nothing said by itself, the voice button has the instruction; a day it grows says nothing',[wet,wetBtn,grew]);
   const miss=await q.evaluate(()=>{const l=window.TAL.choiceList();return ['הַצֶּמַח צָמֵא! צָרִיךְ מַיִם.','בְּלִי שֶׁמֶשׁ הַצֶּמַח לֹא גָּדֵל.'].filter(x=>!l.includes(x));});
   t(!miss.length,'both reasons are in the list pregen records (TAL.choiceList)',miss);await c2.close();}
 res.push((errs.length?'FAIL':'PASS')+' no JS errors '+errs.slice(0,8).join(' | '));await b.close();L.finish('activities',res);})();
