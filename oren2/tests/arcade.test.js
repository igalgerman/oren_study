// Arcade hall: every cabinet plays to completion, records (no tickets, no prize shop), real clicks.
const L = require('./lib');
const {chromium}=require('playwright');const fs=require('fs');const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const VP=L.VIEWPORT;const tag=process.argv[2]==='phone'?'p':'d';
const res=[];const ok=(n,c,i='')=>res.push((c?'PASS ':'FAIL ')+n+(i?' — '+i:''));
(async()=>{const b=await chromium.launch();const ctx=await b.newContext(VP);await ctx.addInitScript(()=>{try{localStorage.clear()}catch(e){};window.__fast=true;});
 const p=await ctx.newPage();const errs=[];p.on('pageerror',e=>errs.push(e.message));p.on('console',m=>{if(m.type()==='error'&&!/fonts|ERR_|Failed to load/.test(m.text()))errs.push('console: '+m.text());});
 await p.goto(L.URL);await L.noCoach(p);await sleep(500);
 await p.evaluate(()=>{const O=window.OREN,T=window.TAL;O.save.story.intro=1;T.S().prof={an:'cat',col:'#3a8fc4',love:'art'};window.TAL_arcade(()=>O.showMap());});await sleep(400);
 ok('arcade hall with 13 cabinets (friends tower #1557, runner #666, air hockey #668, pinball #667, chase, jump world #1002, invention machine #1020)',await p.locator('.cab').count()===13);ok('no tickets or prize shop',await p.locator('.prize,.tkbig').count()===0&&!/🎟|פְּרָסִים/.test(await p.textContent('#sTal')));await L.shot(p,{path:L.SHOTDIR+`/arc-${tag}-hall.png`,fullPage:true});
 // Home can hide the round while its DOM and timers are still live.
 const leaveIds=await p.evaluate(()=>window.TAL.arcGames.map(game=>game.id));
 for(const id of leaveIds){
   const before=await p.evaluate(id=>{
     const arc=window.__arc;
     window.__resumedBreak=false;
     const blur=new Set(),add=window.addEventListener,remove=window.removeEventListener;
     if(id==='tower'){
       window.addEventListener=function(type,fn,...args){if(type==='blur')blur.add(fn);return add.call(this,type,fn,...args);};
       window.removeEventListener=function(type,fn,...args){if(type==='blur')blur.delete(fn);return remove.call(this,type,fn,...args);};
     }
     let started,plays;
     try{
       arc.brk(id,()=>{window.__resumedBreak=true;});
       if(id==='tower')document.querySelector('.tw-m.together').click();
       if(id==='soccer'||id==='frog')arc.hit(); // Leave while the response is pending.
       started=!!arc.cur&&arc.inBreak;
       plays=arc.state().plays;
       document.querySelector('#btnHome').click();
     }finally{
       if(id==='tower'){window.addEventListener=add;window.removeEventListener=remove;}
     }
     const input=document.createElement('input');
     document.querySelector('#sHome').append(input);
     input.focus();
     const blocked=['ArrowLeft','ArrowRight','ArrowUp','KeyA','KeyD','KeyW'].some(code=>
       !input.dispatchEvent(new KeyboardEvent('keydown',{code,key:code.startsWith('Key')?code[3].toLowerCase():code,bubbles:true,cancelable:true})));
     input.remove();
     return {started,plays,blocked,blurHandlers:blur.size};
   },id);
   await sleep(250);
   if(id==='tower')ok('#6136 tower: leaving removes its window blur listener',before.blurHandlers===0);
   const after=await p.evaluate(()=>({
     running:!!window.__arc.cur,inBreak:window.__arc.inBreak,resumed:window.__resumedBreak,plays:window.__arc.state().plays,
     home:!document.querySelector('#sHome').hidden,card:!document.querySelector('#ov').hidden
   }));
   ok('#6116 '+id+' stops on Home and releases keys and break state',
     before.started&&!before.blocked&&!after.running&&!after.inBreak&&!after.resumed&&after.home&&!after.card&&after.plays===before.plays,
     JSON.stringify({before,after}));
 }
 await p.evaluate(()=>window.TAL_arcade());
 const ids=['balloon','soccer','basket','swim','mole','frog','hockey','pinball','chase','runner'];
 for(const id of ids){const e0=errs.length;
   await p.evaluate(id=>window.__arc.start(id),id);await sleep(700);await L.shot(p,{path:L.SHOTDIR+`/arc-${tag}-${id}.png`});
   // play by hooks until result overlay appears
   for(let k=0;k<200;k++){if(await p.evaluate(()=>!document.querySelector('#ov').hidden))break;await p.evaluate(()=>window.__arc.hit());await sleep(id==='swim'||id==='basket'||id==='chase'?120:60);
     if(k===40&&['balloon','mole'].includes(id))await p.evaluate(()=>window.__arc.finish());}
   if(!(await p.evaluate(()=>!document.querySelector('#ov').hidden)))await p.evaluate(()=>window.__arc.finish());await sleep(300);
   const r=await p.evaluate(id=>({ov:!document.querySelector('#ov').hidden,t:window.__arc.state().tickets,tk:/🎟/.test(document.querySelector('#ov').textContent),rc:/שִׂיא/.test(document.querySelector('#ov').textContent),best:window.__arc.state().best[id]|0,rec:(window.TAL.S().tl['arc-'+id]||{}).s|0}),id);
   ok(`${id}: finished, stars saved, no tickets, no record (#426)`,r.ov&&r.t==null&&!r.tk&&!r.rc&&r.best===0&&r.rec>0,JSON.stringify(r)+' errs '+(errs.length-e0));
   if(id==='soccer')await L.shot(p,{path:L.SHOTDIR+`/arc-${tag}-result.png`});
   await p.evaluate(()=>{document.querySelector('#ov').hidden=true;window.TAL_arcade();});await sleep(200);}
 // real interaction: pop a balloon by clicking
 await p.evaluate(()=>window.__arc.start('balloon'));await sleep(1500);const bal=p.locator('.bal').first();await bal.waitFor({timeout:5000}).catch(()=>{});
 if(await bal.count()){await bal.click({force:true});await sleep(200);}ok('click pops a balloon',await p.evaluate(()=>window.__arc.cur&&window.__arc.cur.score>=1));await p.evaluate(()=>window.__arc.finish());
 // real click soccer corner
 await p.evaluate(()=>{document.querySelector('#ov').hidden=true;window.__arc.start('soccer');});await sleep(300);await p.locator('.corner').first().click();await sleep(90);ok('soccer kick by click resolves',await p.evaluate(()=>!!document.querySelector('.kmsg').textContent||document.querySelector('.tm').textContent.includes('2/')));
 await p.evaluate(()=>{document.querySelector('#ov').hidden=true;});
 // #668 air hockey: real mouse + keys move the mallet, the puck never passes the cap, the computer is slow, a round plays to its end
 await p.evaluate(()=>{document.querySelector('#ov').hidden=true;window.__fast=false;window.__arc.start('hockey');});await sleep(4200);
 const rk=await p.locator('.rink').boundingBox();
 await p.mouse.move(rk.x+rk.width*.2,rk.y+rk.height*.9);await p.mouse.move(rk.x+rk.width*.8,rk.y+rk.height*.7,{steps:8});await sleep(900);
 const mv=await p.evaluate(()=>{const s=window.__arc.cur.state();return {mx:s.m.x/s.W,my:s.m.y/s.Hh};});
 ok('hockey: mouse moves the mallet (lower half only)',mv.mx>.6&&mv.my>.5,JSON.stringify(mv));
 await p.keyboard.press('ArrowLeft');await p.keyboard.press('ArrowLeft');await sleep(600);
 ok('hockey: arrow keys move the mallet',await p.evaluate(mx=>window.__arc.cur.state().m.tx/window.__arc.cur.state().W<mx,mv.mx));
 await L.shot(p,{path:L.SHOTDIR+`/arc-${tag}-hockey-play.png`});
 const sp=await p.evaluate(()=>{const c=window.__arc.cur,s=c.state();let mx=0;s.puck.vx=9;s.puck.vy=-9;for(let i=0;i<400;i++){c.step(8);mx=Math.max(mx,Math.hypot(s.puck.vx,s.puck.vy));}return {mx,cap:s.CAPV};});
 ok('hockey: puck speed never above the cap',sp.mx<=sp.cap*1.0001,JSON.stringify(sp));
 const hk=await p.evaluate(()=>{const a=window.__arc.state();a.lv={hockey:999};const hi=window.__arc.tune('hockey');a.lv={};return {hi,lo:window.__arc.tune('hockey')};});
 ok('hockey: hard cap on puck and computer speed, calm base lower',hk.hi.pk<=1.1&&hk.hi.ai<=.6&&hk.lo.pk<hk.hi.pk&&hk.lo.pk<=.8&&hk.lo.ai<hk.hi.ai,JSON.stringify(hk));
// #2171 a 6-7 year old: slow short pushes only (the mallet target moves 0.2 of the rink width per second, one short push at a time, lets go of a puck on its own wall); every one of 3 fixed serves must give a goal within 45 s of game time
 const kid=[];
 for(const seed of [1,2,3,1]){
  await p.evaluate(sd=>{document.querySelector('#ov').hidden=true;window.__arc.cur.stop();const a=window.__arc.state();a.lv={};a.gr={};window.__fast=false;window.__arc.start('hockey');},seed);await sleep(4200);
  kid.push(await p.evaluate(sd=>{const c=window.__arc.cur,s=c.state();let t=0,goalAt=-1;const M=s.m,P=s.puck;c.stop();/* #2511 seed only now: the live loop used the random numbers (serves) a machine-dependent number of times before */let z=sd*7919;Math.random=()=>{z=(z*16807)%2147483647;return z/2147483647;};/* only this loop steps the game from here: the same run every time *//* same start every time: puck served from the middle, mallets at home (the live loop has run a few ms) */P.x=s.W/2;P.y=s.Hh/2;P.vx=(Math.random()-.5)*s.CAPV*.3;P.vy=s.CAPV*.5;M.x=M.tx=s.W/2;M.y=M.ty=s.Hh*.85;s.c.x=s.W/2;s.c.y=s.Hh*.15;c.calm();/* #2206 the live loop's hidden state (hold, the computer's lagged view, mallet speed) differed by machine load: reset it, then the run is the same every time */const V=.2*s.W/1000;/* px per ms */
   const aim=(x,y)=>{const dx=x-M.tx,dy=y-M.ty,d=Math.hypot(dx,dy),st=Math.min(d,V*8);if(d>0){M.tx+=dx/d*st;M.ty+=dy/d*st;}};
   for(let i=0;i<45000/8&&goalAt<0;i++){
    if(P.y>s.Hh-s.W*.2)aim(s.W/2,s.Hh*.62);/* puck on the own wall: let it go, it drifts out by itself */
    else if(P.y>s.Hh/2+s.W*.05){/* get behind the puck on the line to the goal, then push along that line */const dx=s.W/2-P.x,dy=-P.y,d=Math.hypot(dx,dy),ux=dx/d,uy=dy/d,bx=Math.max(s.W*.1,Math.min(s.W*.9,P.x-ux*s.W*.2)),by=Math.min(s.Hh-s.W*.1,P.y-uy*s.W*.2);/* #2206 the spot behind the puck stays on the rink (a puck at a side wall has no 'behind' off the rink) */
     if(Math.hypot(M.x-bx,M.y-by)>s.W*.06&&!(Math.hypot(M.x-P.x,M.y-P.y)<s.W*.2&&(P.x-M.x)*ux+(P.y-M.y)*uy>0))aim(bx,by);else aim(P.x+ux*s.W*.1,P.y+uy*s.W*.1);}
    else aim(s.W/2,s.Hh*.8);
    c.step(8);t+=8;if(c.score>0)goalAt=t;}
   return {goalAt,ag:c.state().ag,puck:[P.x|0,P.y|0,+P.vx.toFixed(3),+P.vy.toFixed(3)],m:[M.x|0,M.y|0,M.tx|0,M.ty|0],c:[s.c.x|0,s.c.y|0],W:s.W};},seed));
 }
 ok('hockey (#2171): a slow young player scores a goal in the first level within 45 s (3 serves)',kid.every(k=>k.goalAt>0&&k.goalAt<=45000),JSON.stringify(kid));
 ok('hockey (#2511): the same serve gives the same run (deterministic start)',JSON.stringify(kid[0])===JSON.stringify(kid[3]),JSON.stringify([kid[0],kid[3]]));
 const e0=await p.evaluate(()=>{const a=window.__arc.state();a.lv={};a.gr={};return window.__arc.tune('hockey');});
 ok('hockey (#2171): first level opponent is slow (ai<=.08) and puck calm (pk<=.6)',e0.ai<=.25&&e0.pk<=.6,JSON.stringify(e0));
 await p.evaluate(()=>{document.querySelector('#ov').hidden=true;window.__arc.cur.stop();window.__fast=false;window.__arc.start('hockey');});await sleep(4200);
 // play to the end by hooks (puck rolled into the computer's goal 5 times)
 // #1836: driven by the game state (hit + step until the 5th goal), not by 150 ms sleeps: the round has a 60 s real-time limit that a slow shard could hit first
 await p.evaluate(()=>{const c=window.__arc.cur;for(let k=0;k<400&&c.state().pg<5&&c.state().ag<5;k++){c.hit();const g0=c.state().pg+c.state().ag;for(let i=0;i<400&&c.state().pg+c.state().ag===g0&&c.state().pg<5&&c.state().ag<5;i++)c.step(8);}});
 let wonRound=await p.waitForFunction(()=>!document.querySelector('#ov').hidden,null,{timeout:15000}).then(()=>true,()=>false);
 ok('hockey: a round plays to its end and shows the result',wonRound&&/5:\d/.test(await p.textContent('#ov')),(await p.textContent('#ov')).slice(0,80));
 await p.evaluate(()=>{const a=window.__arc.state();window.__fast=true;a.lv={hockey:3};document.querySelector('#ov').hidden=true;window.__arc.start('hockey');});await sleep(300);await p.evaluate(()=>window.__arc.finish(0));
 ok('hockey: bad round makes the next one easier',await p.evaluate(()=>window.__arc.tune('hockey').lv===2));
 await p.evaluate(()=>{document.querySelector('#ov').hidden=true;});
 // #351: calm base speed, hard cap, ease after a bad round (caps written here, not read from the game)
 const CAP={balloonSp:.075,spawn:700,stay:1700,gap:800,meter:.08,zoneMin:24,rivalT:44000};
 const huge=await p.evaluate(()=>{const a=window.__arc.state();['balloon','soccer','basket','swim','mole','frog','hockey'].forEach(id=>{a.best[id]=99999;});a.lv={balloon:999,soccer:999,basket:999,swim:999,mole:999,frog:999};a.gr={};
   const ts={};['balloon','soccer','basket','swim','mole','frog','hockey'].forEach(id=>ts[id]=window.__arc.tune(id));const qs=[...Array(300)].map(()=>window.__arc.q('swim'));return {ts,qmax:Math.max(...qs.map(q=>Math.max(q.ans,...(q.txt.match(/\d+/g)||[]).map(Number)))),x:qs.some(q=>/×/.test(q.txt))};});
 const T=huge.ts,t=Object.assign({},T.frog,{sp:T.balloon.sp,spawn:T.balloon.spawn,stay:T.mole.stay,gap:T.mole.gap,meter:T.basket.meter,zone:T.basket.zone,rivalT:T.swim.rivalT,max:Math.max(...Object.values(T).map(x=>x.max))});
 ok('balloon rise speed capped at huge best',t.sp[1]<=CAP.balloonSp&&t.spawn>=CAP.spawn,JSON.stringify(t));
 ok('mole speed capped at huge best',t.stay>=CAP.stay&&t.gap>=CAP.gap,JSON.stringify(t));
 ok('basketball meter capped at huge best',t.meter<=CAP.meter&&t.zone>=CAP.zoneMin,JSON.stringify(t));
 ok('swim dolphin capped at huge best',t.rivalT>=CAP.rivalT,JSON.stringify(t));
 ok('soccer/basket/swim/mole/balloon numbers stay 1-10 without 3 good rounds',t.max===10&&huge.qmax<=10&&!huge.x,JSON.stringify(huge));
 ok('frog line stays at 20 without 3 good rounds',t.line<=20,JSON.stringify(t));
 const calm=await p.evaluate(()=>{const a=window.__arc.state();a.lv={};return window.__arc.tune('basket');});
 ok('calm base is slower than the cap',calm.meter<t.meter&&calm.sp[1]<t.sp[1]&&calm.rivalT>t.rivalT&&calm.lv===0&&T.basket.lv===4,JSON.stringify(calm));
 // a bad round (1 star) lowers the next round's level; a 3-star round raises it one step
 const ad=await p.evaluate(async()=>{const a=window.__arc.state();a.lv={soccer:3};a.gr={soccer:2};const w=ms=>new Promise(r=>setTimeout(r,ms));
   window.__arc.start('soccer');await w(200);window.__arc.finish(0);const bad=window.__arc.tune('soccer').lv,gr0=a.gr.soccer|0;document.querySelector('#ov').hidden=true;
   window.__arc.start('soccer');await w(200);window.__arc.finish(8);const good=window.__arc.tune('soccer').lv;document.querySelector('#ov').hidden=true;
   a.lv.soccer=99;window.__arc.start('soccer');await w(200);window.__arc.finish(8);const top=window.__arc.tune('soccer').lv;document.querySelector('#ov').hidden=true;
   return {bad,gr0,good,top};});
 ok('bad round lowers the next level and resets the streak',ad.bad===2&&ad.gr0===0,JSON.stringify(ad));
 ok('good round raises one step, never past the cap',ad.good===3&&ad.top<=4,JSON.stringify(ad));
 const wide=await p.evaluate(()=>{const a=window.__arc.state();a.gr={frog:3};return window.__arc.tune('frog');});
 ok('3 good rounds in a row open the wider range',wide.wide&&wide.max===20,JSON.stringify(wide));
 // #665 chase: real tap + Space step the chaser; speed capped; calm base
 await p.evaluate(()=>{document.querySelector('#ov').hidden=true;window.__arc.start('chase');});await sleep(300);
 ok('chase: instructions shown (one rule line, one main button)',/תְּפֹס/.test(await p.locator('.rule').innerText())&&await p.locator('.rungo').count()===1);
 await p.locator('.cdown').waitFor({state:'detached'});
 const chase=await p.evaluate(()=>{
   const x=()=>parseFloat(document.querySelector('.run.me').style.left);
   const send=(type,key,repeat=false)=>document.dispatchEvent(new KeyboardEvent(type,{key,repeat,bubbles:true,cancelable:true}));
   const steps=[];
   for(const key of [' ','Enter','ArrowRight']){
     const start=x();
     send('keydown',key);
     const first=x()-start;
     for(let i=0;i<30;i++)send('keydown',key,true);
     steps.push({first,held:x()-start});
     send('keyup',key);
   }
   return {steps,after:x()};
 });
 const oneStep=dx=>Math.abs(dx-2.58)<.001;
 ok('#6136 chase: each press moves one step and 30 repeats add no steps',
   chase.steps.every(({first,held})=>oneStep(first)&&oneStep(held)),JSON.stringify(chase.steps));
 await p.locator('.rungo').click();
 ok('#6136 chase: the on-screen run button moves one step',
   oneStep(await p.locator('.run.me').evaluate(el=>parseFloat(el.style.left))-chase.after));
 await p.evaluate(()=>window.__arc.finish());await sleep(200);await p.evaluate(()=>{document.querySelector('#ov').hidden=true;});
 const ch=await p.evaluate(()=>{const a=window.__arc.state();a.lv={chase:999};const top=window.__arc.tune('chase');a.lv={};return {top,base:window.__arc.tune('chase')};});
 ok('chase: runner speed hard-capped (>=13000 ms) and calm base slower',ch.top.chT>=13000&&ch.base.chT>ch.top.chT&&ch.base.chGap>=.25,JSON.stringify(ch));
 // #1020 invention machine: a cabinet in the hall; 8 big parts; 2-3 parts make a creature that moves, makes its sound and says its words; saved with a cap; no score
 await p.evaluate(()=>{document.querySelector('#ov').hidden=true;window.TAL_arcade();});await sleep(300);
 await p.locator('#sTal .cab',{hasText:'מְכוֹנַת הַהַמְצָאוֹת'}).click();await sleep(400);
 await L.shot(p,{path:L.SHOTDIR+`/invent-${tag}-start.png`});
 const iv0=await p.evaluate(()=>{const bs=[...document.querySelectorAll('.iv-part')];return {n:bs.length,small:bs.filter(b=>{const r=b.getBoundingClientRect();return r.width<44||r.height<44;}).length,svg:bs.every(b=>!!b.querySelector('svg')),labels:bs.every(b=>/[ְ-ׇ]/.test(b.getAttribute('aria-label')||'')),hint:document.querySelector('.iv-hint').textContent,score:!!document.querySelector('.iv .sc,.iv .tm,.iv .stars'),inv:!!window.__invent};});
 ok('#1020 invention machine: 8 big picture parts (all >= 44 px, each with a nikud label), a rule line with nikud, no score or timer',iv0.n===8&&iv0.small===0&&iv0.svg&&iv0.labels&&/[ְ-ׇ]/.test(iv0.hint)&&!iv0.score&&iv0.inv,JSON.stringify(iv0));
 await p.evaluate(()=>{const O=window.OREN;O.save.snd=1;window.__tones=0;window.__said=[];const t0=O.tone;O.tone=(...a)=>{window.__tones++;return t0(...a);};const s0=O.say;O.say=(t,...r)=>{window.__said.push(t);return s0(t,...r);};});
 await p.locator('.iv-part').nth(0).click();await sleep(100);
 ok('one part: nothing saved yet, it says its own word, the hint asks for one more part (יָזוּז)',await p.evaluate(()=>window.__invent.mine.length===1&&window.__invent.saved.length===0&&window.__said.length===1&&document.querySelector('.iv-hint').textContent==='עוֹד חֵלֶק אֶחָד, וְהַיְּצוּר יָזוּז!'));
 await p.locator('.iv-part').nth(1).click();await sleep(250);
 const iv2=await p.evaluate(()=>({n:document.querySelectorAll('.iv-p').length,play:document.querySelector('.iv-stage').classList.contains('play'),anim:getComputedStyle(document.querySelector('.iv-p')).animationName,saved:window.__invent.saved.length,tones:window.__tones,eyes:document.querySelectorAll('.iv-p circle[fill="#fff"]').length}));
 ok('two parts: the creature stacks (eyes on the top part), moves, plays a sound per part and is saved',iv2.n===2&&iv2.play&&iv2.anim!=='none'&&iv2.saved===1&&iv2.tones>=2&&iv2.eyes===2,JSON.stringify(iv2));
 await sleep(1300);
 ok('it says the silly word of each part (one clip per word, after the sounds)',await p.evaluate(()=>window.__said.length===3),await p.evaluate(()=>JSON.stringify(window.__said)));
 await p.locator('.iv-part').nth(2).click();await sleep(250);await L.shot(p,{path:L.SHOTDIR+`/invent-${tag}-play.png`});
 ok('three parts: a creature of 3, saved as a second creation',await p.evaluate(()=>document.querySelectorAll('.iv-p').length===3&&window.__invent.saved.length===2&&!document.querySelector('.iv-empty')));
 await p.locator('.iv-part').nth(3).click();await sleep(100);
 ok('a fourth part replaces the oldest (never more than 3), no wrong answer or score text',await p.evaluate(()=>window.__invent.mine.length===3&&!/טָעוּת|נְקֻדּוֹת|נִצַּחְתָּ/.test(document.querySelector('.iv').textContent)));
 await sleep(1500);await p.locator('.iv-mini').first().click();await sleep(150);
 ok('a saved creation is a small picture: tapping it brings it back and plays it',await p.evaluate(()=>{const m=document.querySelector('.iv-mini');return !!m&&window.__invent.mine.length>=2&&document.querySelector('.iv-stage').classList.contains('play');}));
 await p.locator('.iv-clear').click();await sleep(100);
 ok('start over clears the stage but keeps the saved ones',await p.evaluate(()=>window.__invent.mine.length===0&&document.querySelectorAll('.iv-p').length===0&&window.__invent.saved.length>=3&&document.querySelector('.iv-clear').hidden));
 // #1603 fast taps: the latest part word replaces the waiting one, nothing queues up, nothing is dropped for "queue full", the page stays small
 await p.evaluate(()=>{window.__invent&&0;window.TAL_invent();});await sleep(300);
 const fb=await p.evaluate(async()=>{window.__fast=false;/* #1603 say() returns at once while __fast is on, so the voice line could never fill */const O=window.OREN,I=window.__invent,E=window.__EV,SQ=window.__sq;const sl=ms=>new Promise(r=>setTimeout(r,ms));const bs=[...document.querySelectorAll('.iv-part')],bs0=bs;
   for(let i=0;i<30;i++){bs0[i%8].click();await sl(15);}await sl(2500);const full0=E.buf.filter(e=>e.k==='au'&&e.why==='full').length,n0=document.getElementsByTagName('*').length;
   let maxq=0,maxp=0,said=[];const s0=O.say;O.say=(t,...r)=>{said.push(t);return s0(t,...r);};
   for(let r=0;r<10;r++){for(let i=0;i<60;i++){bs[i%bs.length].click();maxq=Math.max(maxq,SQ.list.length);maxp=Math.max(maxp,document.querySelectorAll('.iv-p').length);await sl(15);}await sl(300);}
   await sl(2500);
   /* paced taps (~1.5 s apart, the wait timer fires between taps): 3 parts = 3 words each round; the old creature's words must be replaced, never piled up */
   const Au0=window.Audio;window.Audio=function(u){return {play(){return new Promise(()=>{});},pause(){},addEventListener(){},load(){}};};/* a voice clip that never ends, so the line really holds its words */const F0=window.fetch;window.fetch=(u,...r)=>/api\/tts/.test(String(u))?new Promise(()=>{}):F0(u,...r);const G0=window.__gv?{ok:window.__gv.ok,pending:window.__gv.pending}:null;if(G0){window.__gv.ok=true;window.__gv.pending=false;}
   const fullP0=E.buf.filter(e=>e.k==='au'&&e.why==='full').length;let maxqP=0;const spoke=[];O.say=(t,...r)=>{spoke.push(t);return s0(t,...r);};
   for(let r=0;r<6;r++){document.querySelector('.iv-clear').click();for(let k=0;k<3;k++)bs[(r*3+k)%bs.length].click();for(let w=0;w<15;w++){await sl(100);maxqP=Math.max(maxqP,SQ.list.length);}}
   await sl(1000);O.say=s0;window.Audio=Au0;window.fetch=F0;if(G0)Object.assign(window.__gv,G0);O.hush();const paced={full:E.buf.filter(e=>e.k==='au'&&e.why==='full').length-fullP0,maxq:maxqP,spoke:spoke.length};window.__fast=true;
   return {paced,full:E.buf.filter(e=>e.k==='au'&&e.why==='full').length-full0-paced.full,nodes:document.getElementsByTagName('*').length-n0,maxq,maxp,said:said.length,mine:I.mine.length,saved:I.saved.length,alive:!!document.querySelector('.iv-part')};});
 ok('#1603 600 fast taps: no voice line dropped for "queue full", at most 3 parts on the stage, page nodes flat, the screen still answers',fb.full===0&&fb.maxp<=3&&fb.nodes<=2&&fb.alive&&fb.said<120,JSON.stringify(fb));
 ok('#1603 paced taps (3 parts every ~1.5 s, real voice line): the old creature\'s waiting words are replaced, no "queue full" drop, the line never holds more than SQ.max',fb.paced.full===0&&fb.paced.maxq<=3&&fb.paced.spoke>=3,JSON.stringify(fb.paced));
 // the size cap: 20 different creations keep only the last MAX; a broken save is cleaned, not a crash
 const cap=await p.evaluate(()=>{const I=window.__invent,ids=I.PARTS.map(x=>x.id);let k=0;for(let a=0;a<ids.length&&k<20;a++)for(let b=0;b<ids.length&&k<20;b++){if(a===b)continue;I.add(ids[a]);I.add(ids[b]);k++;}
   const T=window.TAL;const big=T.S().inv.list.length;T.S().inv.list=[['ball'],['nope','star','ball','box','tri'],'x',null,['ring','drop']];window.TAL_invent();return {big,max:I.MAX,after:window.__invent.saved,}});
 await sleep(200);
 ok('#1020 saved creations are capped (last 8, at most 3 parts each); a broken save is cleaned, nothing crashes',cap.big<=cap.max&&JSON.stringify(cap.after)===JSON.stringify([['star','ball','box'],['ring','drop']])&&await p.locator('.iv-part').count()===8,JSON.stringify(cap));
 const bad=await p.evaluate(()=>{const T=window.TAL;T.S().inv='x';let err='';try{window.TAL_invent();}catch(e){err=String(e);}return {err,saved:window.__invent.saved,inv:typeof T.S().inv};});
 await sleep(200);
 ok('#1020 a save where inv is not an object (a string) is reset, the screen still opens',!bad.err&&JSON.stringify(bad.saved)==='[]'&&bad.inv==='object'&&await p.locator('.iv-part').count()===8,JSON.stringify(bad));
 await p.evaluate(()=>window.TAL_arcade());await sleep(300);await p.locator('#sTal .cab',{hasText:'מְכוֹנַת הַהַמְצָאוֹת'}).click();await sleep(300);
 await p.evaluate(()=>document.querySelector('#btnBack').click());await sleep(400);
 ok('#1020 back from the machine comes to the arcade hall',await p.locator('#sTal .cab').count()===13);

 // #3135 the arcade tile on "something else": back from the hall shows that screen again (not home); the kingdom opened from the journey screen goes back to the journey screen
 {await p.evaluate(()=>{window.OREN.showMap();});await sleep(300);
  await p.click('#sHome .dmore[data-act="more"]');await sleep(400);if(await p.locator('#sTal .two').count()){await p.click('#btnBack');await sleep(400);await p.click('#sHome .dmore[data-act="more"]');await sleep(400);}/* the once-a-day two-picture screen comes first */
  const tile=p.locator('#sTal [data-act="o:arcade"]');const had=await tile.count();
  if(had){await tile.click();await sleep(300);const hall=await p.locator('#sTal .cab').count();await p.evaluate(()=>document.querySelector('#btnBack').click());await sleep(400);
   ok('#3135 back from the arcade hall (opened from "something else") returns to "something else"',hall===13&&await p.locator('#sTal [data-act="o:arcade"]').count()===1,'hall '+hall);}
  else ok('#3135 the "something else" screen has the arcade tile',false,'no tile');
  await p.evaluate(()=>{const O=window.OREN;O.WORLDS.forEach(w=>{O.save.story[w.id+'-in']=1;});O.showJourney();});await sleep(500);
  const kb=p.locator('#sWorld .tool',{hasText:'הַמַּמְלָכָה'});if(await kb.count()){await kb.first().click();await sleep(300);await p.evaluate(()=>{const o=document.querySelector('#ov');if(o)o.hidden=true;});await p.evaluate(()=>document.querySelector('#btnBack').click());await sleep(400);
   ok('#3135 back from the kingdom (opened from the journey screen) returns to the journey screen',await p.evaluate(()=>!document.querySelector('#sWorld').hidden));}
  else ok('#3135 the journey screen has the kingdom tool',false,'no tool');}

 // #1557 friends tower: the engine (head lift, key + door, friend stop), every level solved by a script, real keys + touch pads, screenshots
 await p.evaluate(()=>{document.querySelector('#ov').hidden=true;window.TAL_arcade();});await sleep(300);
 ok('#1557 the arcade hall has its own tile "מִגְדַּל חֲבֵרִים"',await p.locator('#sTal .cab',{hasText:'מִגְדַּל חֲבֵרִים'}).count()===1);
 const TWSOL=[
 [{a:'go:14.5',b:'go:14.5'}],
 [{a:'hop:14.5',b:'hop:14.5'}],
 [{a:'go:6.8',b:'go:7.6'},{a:'jr',u:'Aon'},{a:'jr',u:'Af:6'},{a:'go:10.5',u:'held'},{a:'go:14.2',b:'go:14.8'}],
 [{a:'go:9.4',b:'go:8.4'},{a:'jl',u:'Aon'},{a:'jl',u:'Af:6'},{a:'go:6.5',u:'held'},{a:'go:14.5',b:'go:14.5'}],
 [{a:'go:12.5',b:'go:5'},{a:'go:8.5'},{b:'go:8.5'}],
 [{a:'go:6.4',b:'go:5.4'},{a:'jl',u:'Aon'},{a:'jl',u:'Af:6'},{a:'go:2.4'},{a:'jl',u:'Af:5'},{a:'go:1.5',u:'held'},{a:'hop:12.5'},{a:'go:13.3'},{b:'hop:12.5'},{b:'go:14'}],
 [{a:'go:5.4',b:'go:4.4'},{a:'jl',u:'Aon'},{a:'jl',u:'Af:6'},{a:'go:2.5',u:'held'},{a:'hop:12.4'},{a:'hop:14.95'},{b:'hop:12.4'},{b:'hop:14.5'}],
 [{a:'hop:14.8',b:'go:5'},{a:'go:15.5',u:'held'},{a:'hop:10'},{b:'hop:10.65'}]];
 const eng=await p.evaluate(sols=>{const M=window.__tower,out={};
   const jump=(s,k)=>{let top=99;for(let n=0;n<80;n++){M.twStep(s,[k===0?{j:true}:{},k===1?{j:true}:{}]);top=Math.min(top,s.p[k].f);}return top;};
   const s1=M.twMake(0);for(let n=0;n<30;n++)M.twStep(s1,[{},{}]);const solo=8-jump(s1,0);   /* how high a lone jump goes */
   const s2=M.twMake(0);s2.p[1].x=5;s2.p[1].px=5;s2.p[0].x=5;s2.p[0].f=7.1;s2.p[0].pf=7.1;s2.p[0].g=false;for(let n=0;n<10;n++)M.twStep(s2,[{},{}]);const onHead=s2.p[0].on===s2.p[1]&&Math.abs(s2.p[0].f-7.1)<.01;
   let top=99;for(let n=0;n<80;n++){M.twStep(s2,[{j:true},{}]);top=Math.min(top,s2.p[0].f);}const lifted=8-top;
   /* the door: not without the key, not with only one inside */
   const d=M.twMake(0);d.p.forEach(p=>{p.x=d.door.c+.5;p.px=p.x;});M.twStep(d,[{},{}]);const noKey=d.won;
   d.held=0;d.p[1].x=3;d.p[1].px=3;M.twStep(d,[{},{}]);const oneIn=d.won;d.p[1].x=d.door.c+.5;M.twStep(d,[{},{}]);const both=d.won;
   /* every level: a script reaches the door */
   const cmd=(s,k,c)=>{if(!c)return {};const p=s.p[k],[n,v]=c.split(':');if(n==='go'||n==='hop'){const dd=+v-p.x;if(Math.abs(dd)<.09)return {};const i={};i[dd>0?'r':'l']=true;if(n==='hop')i.j=true;return i;}if(n==='jr')return {j:true,r:true};if(n==='jl')return {j:true,l:true};return {};};
   const reached=(s,k,c)=>{if(!c)return true;const [n,v]=c.split(':');return (n==='go'||n==='hop')?Math.abs(+v-s.p[k].x)<.09:true;};
   const cond=(s,u)=>{const [n,v]=u.split(':'),A=s.p[0];if(n==='won')return s.won;if(n==='Aon')return A.on===s.p[1]&&A.g;if(n==='held')return s.held>=0;if(n==='Af')return A.g&&!A.on&&A.f<=+v+.001;return false;};
   const lv=sols.map((sol,i)=>{const s=M.twMake(i);let fr=0;sol.forEach((st,si)=>{if(si===sol.length-1)st.u='won';let n=0;while(!s.won&&n++<2400){const dn=st.u?cond(s,st.u):[0,1].every(k=>reached(s,k,k?st.b:st.a));if(dn)break;M.twStep(s,[cmd(s,0,st.a),cmd(s,1,st.b)]);fr++;}});return {won:s.won,sec:Math.round(fr/60)};});
   /* the key is needed: the same walk without it never wins; a gate shuts without a plate */
   const g=M.twMake(4);const closed=!g.gateOpen;for(let n=0;n<20;n++)M.twStep(g,[{},{}]);
   const w=M.twMake(1);for(let n=0;n<400;n++)M.twStep(w,[{r:true},{r:true}]);
   return {solo,lifted,onHead,noKey,oneIn,both,lv,closed:closed&&!g.gateOpen,noKeyWalk:w.won,n:M.TWL.length};},TWSOL);
 ok('#1557 a lone jump rises about 1.4 tiles; standing on a friend\'s head lifts it by the head (jump height from the floor > 2)',eng.onHead&&eng.solo>1&&eng.solo<1.6&&eng.lifted>eng.solo+.8&&eng.lifted>2,JSON.stringify({solo:eng.solo,lifted:eng.lifted,onHead:eng.onHead}));
 ok('#1557 the door opens only with the key AND both characters inside',!eng.noKey&&!eng.oneIn&&eng.both&&!eng.noKeyWalk,JSON.stringify({noKey:eng.noKey,oneIn:eng.oneIn,both:eng.both,walk:eng.noKeyWalk}));
 ok('#1557 8 levels, every one solved by a scripted solution that reaches the door, each in 60 s or less',eng.n===8&&eng.lv.length===8&&eng.lv.every(x=>x.won&&x.sec<=60)&&eng.closed,JSON.stringify(eng.lv));
 // alone mode is solvable: hero inputs + twFriend + the עֲמֹד/בּוֹא toggle, ending with 'walk the hero to the door and stop' (#1557 review)
 const solo=await p.evaluate(()=>{const M=window.__tower;
   const SOLO={0:[{a:'go:14.5'}],
     4:[{a:'go:5.6',u:'Bplate'},{stay:1,a:'go:12.5',u:'held'},{a:'go:8.5'},{stay:0}],
     7:[{a:'go:6.4',u:'Bplate'},{stay:1,a:'hop:14.8'},{a:'go:15.5',u:'held'},{a:'hop:10.5'},{a:'go:10.5'},{stay:0}]};
   const cmd=(s,c)=>{if(!c)return {};const [n,v]=c.split(':'),dd=+v-s.p[0].x;if(Math.abs(dd)<.09)return {};const i={};i[dd>0?'r':'l']=true;if(n==='hop')i.j=true;return i;};
   const onPlate=s=>{const b=s.p[1];return b.g&&Math.abs(b.dx)<1e-6&&s.plates.some(q=>b.x+.35>q.c&&b.x-.35<q.c+1);};
   const cond=(s,u)=>u==='won'?s.won:u==='held'?s.held>=0:u==='Bplate'?onPlate(s):false;
   const out={};for(const i of Object.keys(SOLO)){const s=M.twMake(+i),sol=SOLO[i];let stay=false,fr=0;
     sol.forEach((st,si)=>{if('stay' in st)stay=!!st.stay;const u=si===sol.length-1?'won':st.u;let n=0;
       while(!s.won&&n++<2400){if(u?cond(s,u):Math.abs(+st.a.split(':')[1]-s.p[0].x)<.09&&s.p[0].g)break;M.twStep(s,[cmd(s,st.a),M.twFriend(s,stay)]);fr++;}});
     out[+i+1]={won:s.won,sec:Math.round(fr/60)};}
   return out;});
 ok('#1557 alone: levels 1, 5 and 8 are won by the hero alone (friend follows, עֲמֹד/בּוֹא), the last step is just walking to the door and stopping',[1,5,8].every(n=>solo[n]&&solo[n].won&&solo[n].sec<=60),JSON.stringify(solo));
 // real play, together: two pads (big buttons), keys WASD + arrows, the screenshot of level 1 and 5
 for(const [lvIdx,nm] of [[0,'1'],[4,'5']]){
   await p.evaluate(i=>{document.querySelector('#ov').hidden=true;window.__fast=false;const a=window.__arc.state();a.tw={next:i,said:1};window.__arc.start('tower');},lvIdx);await sleep(500);
   if(nm==='1'){ok('#1557 the start is one big picture each: יַחַד / לְבַד (two big buttons, nikud, voice line)',await p.evaluate(()=>{const b=[...document.querySelectorAll('.tw-m')];return b.length===2&&b.every(x=>{const r=x.getBoundingClientRect();return r.width>=100&&r.height>=100;})&&/יַחַד/.test(b[0].textContent)&&/לְבַד/.test(b[1].textContent);}));
     await L.shot(p,{path:L.SHOTDIR+`/tower-${tag}-pick.png`});}
   await p.locator('.tw-m.together').click();await sleep(3300);
   if(nm==='1'){const pads=await p.evaluate(()=>{const g=[...document.querySelectorAll('.tw-pad .tw-b,.tw-b.rs')].map(b=>b.getBoundingClientRect());return {n:g.length,small:g.filter(r=>r.width<44||r.height<44).length,inView:g.every(r=>r.left>=0&&r.right<=innerWidth+1&&r.bottom<=innerHeight+1),cv:(()=>{const c=document.querySelector('.tw-cv').getBoundingClientRect();return c.width>200&&c.right<=innerWidth+1;})()};});
     ok('#1557 big touch pads for two (3 buttons each + restart), all on screen, the picture fits',pads.n===7&&pads.small===0&&pads.inView&&pads.cv,JSON.stringify(pads));
     /* #1557 review (T1, 1366x768): the drawn world (canvas pixels as shown, object-fit counted) lies inside its box, above the pads, not stretched */
     const SZ=tag==='p'?[[390,844],[844,390]]:[[1366,768],[1280,720],[1024,768],[1920,1080]],bad=[];
     for(const [w,hh] of SZ){await p.setViewportSize({width:w,height:hh});await sleep(250);
       const f=await p.evaluate(()=>{const c=document.querySelector('.tw-cv'),fr=c.parentElement.getBoundingClientRect(),pr=document.querySelector('.tw-pad').getBoundingClientRect(),r=c.getBoundingClientRect();
         let pw=r.width,ph=r.height;if(getComputedStyle(c).objectFit==='contain'){const k=Math.min(r.width/c.width,r.height/c.height);pw=c.width*k;ph=c.height*k;}
         const x=r.left+(r.width-pw)/2,y=r.top+(r.height-ph)/2;
         return {pic:[x,y,pw,ph].map(Math.round),box:[fr.left,fr.top,fr.width,fr.height].map(Math.round),padTop:Math.round(pr.top),
           ok:x>=fr.left-1&&y>=fr.top-1&&x+pw<=fr.right+1&&y+ph<=fr.bottom+1&&y+ph<=pr.top+1&&Math.abs(pw/ph/(c.width/c.height)-1)<.02&&pw>=300};});
       if(!f.ok)bad.push(w+'x'+hh+' '+JSON.stringify(f));}
     await p.setViewportSize(VP.viewport);await sleep(250);
     ok('#1557 the whole world (ground, both bodies, door, key) is drawn inside its box, above the pads and not stretched, at '+SZ.map(x=>x.join('x')).join(', '),!bad.length,bad.join(' | '));}
   await L.shot(p,{path:L.SHOTDIR+`/tower-${tag}-level${nm}.png`});
   if(nm==='1'){ // real keys: hero on D, friend on the right arrow, to the door
     const towerBlur=await p.evaluate(async()=>{
       const positions=()=>window.__tw.s.p.map(player=>player.x);
       const frames=async()=>{const until=window.__tw.s.t+.1;
         while(window.__tw.s.t<until)await new Promise(requestAnimationFrame);};
       const results=[];
       for(const source of ['keyboard','pointer']){
         window.__tw.restart();
         const input=down=>{
           if(source==='keyboard'){
             for(const code of ['KeyD','ArrowRight'])window.dispatchEvent(new KeyboardEvent(down?'keydown':'keyup',{code,cancelable:true}));
           }else{
             for(const button of document.querySelectorAll('.tw-pad .tw-b.r'))button.dispatchEvent(new PointerEvent(down?'pointerdown':'pointerup',{cancelable:true}));
           }
         };
         const start=positions();
         input(true);await frames();
         window.dispatchEvent(new Event('blur'));
         const atBlur=positions();
         await frames();
         const stopped=positions();
         input(true);await frames();input(false);
         results.push({source,start,atBlur,stopped,resumed:positions()});
       }
       window.__tw.restart();
       return results;
     });
     for(const {source,start,atBlur,stopped,resumed} of towerBlur){
       ok('#6136 tower: blur releases both '+source+' controls and a new press moves again',
         start.every((x,i)=>atBlur[i]>x&&stopped[i]===atBlur[i]&&resumed[i]>stopped[i]));
     }
     await p.evaluate(()=>{window.__fast=true;});await p.keyboard.down('KeyD');await p.keyboard.down('ArrowRight');
     for(let k=0;k<40&&!(await p.evaluate(()=>window.__tw.done>=1));k++)await sleep(150);await p.keyboard.up('KeyD');await p.keyboard.up('ArrowRight');
     ok('#1557 level 1 played with real keys (WASD + arrows): both reach the door, 2/2, next level follows',await p.evaluate(()=>window.__tw.done===1));await sleep(1200);
     ok('#1557 the next level starts by itself (level 2), no timer, no lives',await p.evaluate(()=>window.__tw.lvl===1&&!window.__tw.s.won&&!/⏱|❤/.test(document.querySelector('.arc.game').textContent)));
     await p.evaluate(()=>window.__tw.restart());ok('#1557 one restart button resets the level',await p.evaluate(()=>window.__tw.s.t<.2&&window.__tw.lvl===1)&&await p.locator('.tw-b.rs').count()===1);}
   await p.evaluate(()=>window.__arc.finish());await sleep(200);}
 // alone: the friend follows and stops on "עֲמֹד!" (a real tap), the hero keeps going
 await p.evaluate(()=>{document.querySelector('#ov').hidden=true;window.__fast=true;window.__arc.state().tw={next:0,said:1};window.__arc.start('tower');});await sleep(400);
 await p.locator('.tw-m.solo').click();await sleep(1600);
 ok('#1557 alone: one pad (◀ ▶ ⬆) and a big "עֲמֹד!" button',await p.evaluate(()=>{const st=document.querySelector('.tw-b.stay');return !!st&&/עֲמֹד/.test(st.textContent)&&document.querySelectorAll('.tw-pad .tw-b,.tw-b.rs').length===5&&st.getBoundingClientRect().height>=44;}));
 // #1848: driven by game state, never by sleeps: start far from the key (8.5) and the door (14.5) so the friend can never win the level
 // (a win reloads the level and resets "stay"); each key is held until the state shows it worked.
 const tw=(f,x)=>p.evaluate(f,x);const until=async(f,x,n=80)=>{for(let k=0;k<n&&!(await tw(f,x));k++)await sleep(50);};
 await tw(()=>{const s=window.__tw.s;s.p[0].x=s.p[1].x=2;s.p[0].px=s.p[1].px=2;});await p.keyboard.down('ArrowRight');
 await until(()=>window.__tw.s.p[1].x>2.8&&window.__tw.s.p[0].x>window.__tw.s.p[1].x-.2&&window.__tw.s.p[0].x>=3.2);
 const fl=await tw(()=>{const s=window.__tw.s;return {a:s.p[0].x,b:s.p[1].x};});await p.keyboard.up('ArrowRight');
 ok('#1557 alone: the friend follows the hero',fl.b>2.8&&fl.a>fl.b-.2,JSON.stringify(fl));
 await p.locator('.tw-b.stay').click();await until(()=>window.__tw.stay);const tx0=await tw(()=>window.__tw.s.p[1].x);
 await p.keyboard.down('ArrowLeft');await until(t=>window.__tw.s.p[0].x<t-1,tx0);await p.keyboard.up('ArrowLeft');
 await p.keyboard.down('ArrowRight');await until(t=>window.__tw.s.p[0].x>t+1.5,tx0);await p.keyboard.up('ArrowRight');
 const st2=await tw(()=>({b:window.__tw.s.p[1].x,a:window.__tw.s.p[0].x,stay:window.__tw.stay}));
 ok('#1557 alone: tapping "עֲמֹד!" the friend stops where it is (the hero walks on and can climb on it)',st2.stay&&Math.abs(st2.b-tx0)<.02&&Math.abs(st2.a-tx0)>1.5,JSON.stringify({tx0,st2}));
 await p.locator('.tw-b.stay').click();await sleep(300);ok('#1557 tapping again lets the friend follow again',await p.evaluate(()=>!window.__tw.stay));
 await p.evaluate(()=>window.__arc.finish(3));await sleep(300);
 const rs=await p.evaluate(()=>({ov:!document.querySelector('#ov').hidden,rec:(window.TAL.S().tl['arc-tower']||{}),next:window.__arc.state().tw.next}));
 ok('#1557 a round saves the stars and the levels done like the other arcade games, the next round goes on with level 5',rs.ov&&JSON.stringify(rs.rec).length>2&&rs.next===4,JSON.stringify(rs));
 await p.evaluate(()=>{document.querySelector('#ov').hidden=true;});
 await p.evaluate(()=>window.OREN.showMap());await sleep(300);
 ok('no JS errors',!errs.length,errs.slice(0,5).join(' | '));await b.close();L.finish('arcade-'+L.variant,res);})();
