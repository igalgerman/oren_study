// #666 arcade runner: in the hall, plays a whole round to its end (keys, touch, autopilot), calm speed + cap + easier after a bad round (#351).
const L = require('./lib');
const {chromium}=require('playwright');const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const VP=L.VIEWPORT;const tag=process.argv[2]==='phone'?'p':'d';
const res=[];const ok=(n,c,i='')=>res.push((c?'PASS ':'FAIL ')+n+(i?' — '+i:''));
(async()=>{const b=await chromium.launch();const ctx=await b.newContext(VP);await ctx.addInitScript(()=>{try{localStorage.clear()}catch(e){};window.__fast=true;});
 const p=await ctx.newPage();const errs=[];p.on('pageerror',e=>errs.push(e.message));p.on('console',m=>{if(m.type()==='error'&&!/fonts|ERR_|Failed to load/.test(m.text()))errs.push('console: '+m.text());});
 await p.goto(L.URL);await L.noCoach(p);await sleep(500);
 await p.evaluate(()=>{const O=window.OREN,T=window.TAL;O.save.story.intro=1;T.S().prof={an:'cat',col:'#3a8fc4',love:'art'};window.TAL_arcade(()=>O.showMap());});await sleep(400);
 ok('reachable from the arcade: a runner cabinet',await p.evaluate(()=>[...document.querySelectorAll('.cab b')].some(x=>x.textContent==='רִיצָה')));
 await L.shot(p,{path:L.SHOTDIR+`/runner-${tag}-hall.png`,fullPage:true});
 await p.locator('.cab',{hasText:'רִיצָה'}).click();await sleep(300);
 { const f=await p.evaluate(()=>({intro:window.__run.intro,cd:!!document.querySelector('.cdown')}));ok('#2391 the very first round plays the intro',f.intro,JSON.stringify(f)); }
 ok('one rule line with nikud, spoken text is the same sentence',await p.evaluate(()=>/[ְ-ׇ]/.test(document.querySelector('.rule').textContent)&&document.querySelectorAll('.arc.game .rn-pad button').length===2));
 await sleep(800);await L.shot(p,{path:L.SHOTDIR+`/runner-${tag}-play.png`});
 // keyboard: space jumps, arrow down ducks
 await p.keyboard.press('Space');await sleep(60);const j=await p.evaluate(()=>window.__run.state.jumping);
 await sleep(1100);await p.keyboard.press('ArrowDown');await sleep(30);const dk=await p.evaluate(()=>window.__run.state.ducking);
 ok('keyboard: Space jumps, ArrowDown ducks',j&&dk,`h=${j} duck=${dk}`);
 // touch: the two big buttons and a tap on the field
 await sleep(900);await p.locator('.rn-j').dispatchEvent('pointerdown');await sleep(30);const tj=await p.evaluate(()=>window.__run.state.jumping);
 await sleep(900);await p.locator('.rn-d').dispatchEvent('pointerdown');await sleep(30);const td=await p.evaluate(()=>window.__run.state.ducking);
 ok('touch: jump and duck buttons work',tj&&td,`${tj} ${td}`);
 // play the round to its end by the autopilot (no finish() shortcut)
 let ended=false;for(let k=0;k<1500;k++){if(await p.evaluate(()=>!document.querySelector('#ov').hidden)){ended=true;break;}await p.evaluate(()=>window.__arc.hit());await sleep(15);}
 const r=await p.evaluate(()=>({ov:!document.querySelector('#ov').hidden,rec:(window.TAL.S().tl['arc-runner']||{}).s|0,plays:window.__arc.state().plays}));
 ok('a round plays to its end by itself, stars saved',ended&&r.ov&&r.rec>0,JSON.stringify(r));
 await L.shot(p,{path:L.SHOTDIR+`/runner-${tag}-result.png`});
 // #351
 const c=await p.evaluate(()=>{const a=window.__arc.state();a.lv={runner:999};a.gr={};const hi=window.__arc.tune('runner');a.lv={};const lo=window.__arc.tune('runner');return {hi,lo};});
 ok('base speed calm, level capped at 4 (no speed beyond the cap)',c.lo.lv===0&&c.hi.lv===4,JSON.stringify(c));
 const sp=await p.evaluate(async()=>{const a=window.__arc.state();const w=ms=>new Promise(r=>setTimeout(r,ms));const out={};
   document.querySelector('#ov').hidden=true;a.lv={runner:99};window.__arc.start('runner');await w(900);out.cap=window.__run.state.speed;window.__arc.finish(8);await w(200);document.querySelector('#ov').hidden=true;
   a.lv={};window.__arc.start('runner');await w(900);out.base=window.__run.state.speed;window.__arc.finish(0);await w(200);document.querySelector('#ov').hidden=true;
   a.lv={runner:3};window.__arc.start('runner');await w(300);window.__arc.finish(0);await w(200);out.after=window.__arc.tune('runner').lv;document.querySelector('#ov').hidden=true;return out;});
 ok('speed: base < cap <= 0.26 widths/s',sp.base<sp.cap&&sp.cap<=.26&&sp.base<=.21,JSON.stringify(sp));
 ok('easier after a bad round (level 3 -> 2)',sp.after===2,JSON.stringify(sp));
 // #2391 practice after a loss only, skippable, the intro plays once
 { const W=require('./walk');const ov=()=>p.evaluate(()=>!document.querySelector('#ov').hidden);const ovTxt=()=>p.evaluate(()=>document.querySelector('#ov').textContent);
   await p.evaluate(()=>{document.querySelector('#ov').hidden=true;window.__arc.state().lv={};window.__arc.open();});await sleep(200);
   await p.locator('.cab',{hasText:'רִיצָה'}).click();await sleep(250);
   await sleep(300);await p.evaluate(()=>window.__arc.finish(9));await sleep(250);   // a good round (3 stars)
   const win=await ovTxt();ok('#2391 no practice offer after a good round',!win.includes('לְהִתְאַמֵּן')&&await p.locator('#ov [data-act=again]').count()===1,win.slice(0,60));
   await p.locator('#ov [data-act=again]').click();await sleep(250);
   const again=await p.evaluate(()=>({intro:window.__run.intro,cd:!!document.querySelector('.cdown'),pr:window.__run.practice}));
   ok('#2391 the intro plays once: "again" starts at once, no countdown',!again.intro&&!again.cd&&!again.pr,JSON.stringify(again));
   await sleep(400);await p.evaluate(()=>{window.__said=[];const O=window.OREN,sy=O.say;O.say=function(t,...r){window.__said.push(String(t));return sy.call(this,t,...r);};});await p.evaluate(()=>window.__arc.finish(0));await sleep(250);   // a loss (1 star)
   const loss=await ovTxt();ok('#2391 practice is offered after a loss',loss.includes('לְהִתְאַמֵּן'),loss.slice(0,80));
   const wl=await W.walkScreens(['loss'],async()=>{},async()=>{const t=await ovTxt();return /[ְ-ׇ]/.test(t)&&await p.locator('#ov .bigbtn').count()<=2?true:'no nikud or too many buttons';});
   res.push(W.walkLine('#2391 result card: nikud, at most two buttons',wl));
   // the offer is spoken (a child who cannot read yet hears it)
   ok('#2391 the practice offer is spoken',await p.evaluate(()=>{const t=window.__said||[];return t.some(x=>x.includes('לְהִתְאַמֵּן'));}),'');
   await p.evaluate(()=>{
     const O=window.OREN,track=O.track;
     window.__runnerLeaves=[];
     O.track=function(k,d){
       if(k==='mleft')window.__runnerLeaves.push([d.m,d.why]);
       return track.apply(this,arguments);
     };
   });
   const leaves=()=>p.evaluate(()=>window.__runnerLeaves.splice(0));
   await p.locator('#ov [data-act=again]').click();await sleep(300);
   const pr=await p.evaluate(()=>({pr:window.__run.practice,intro:window.__run.intro,cd:!!document.querySelector('.cdown'),rule:document.querySelector('.rule').textContent}));
   ok('#2391 practice starts at once, says it is practice',pr.pr&&!pr.cd&&/[ְ-ׇ]/.test(pr.rule)&&pr.rule.includes('מִתְאַמְּנִים'),JSON.stringify(pr));
   await sleep(2800);const it=await p.evaluate(()=>[...document.querySelectorAll('.rn-i')].map(e=>e.className));
   ok('#2391 practice has obstacles only (no stars to collect)',it.length>0&&it.every(c=>/rock|bar/.test(c)&&!/star/.test(c)),it.join('|'));
   await L.shot(p,{path:L.SHOTDIR+`/runner-${tag}-practice.png`});
   await p.waitForFunction(()=>window.__run.practice===false,null,{timeout:10000});
   const nx=await p.evaluate(()=>({pr:window.__run.practice,intro:window.__run.intro,cd:!!document.querySelector('.cdown'),ov:!document.querySelector('#ov').hidden}));
   ok('#2391 after practice the real round starts, no result card, no second intro',!nx.pr&&!nx.intro&&!nx.cd&&!nx.ov,JSON.stringify(nx));
   const transition=await leaves();
   ok('#6230 practice ending on its own logs no mleft',transition.length===0,JSON.stringify(transition));
   const backLeaves=async label=>{
     await p.locator('#btnBack').click();
     const events=await leaves();
     ok(`#6230 Back during ${label} logs one mleft`,JSON.stringify(events)===JSON.stringify([['arc-runner','back']]),JSON.stringify(events));
   };
   await backLeaves('the real round after practice');
   const lose=async()=>{
     await p.locator('.cab',{hasText:'רִיצָה'}).click();
     await p.evaluate(()=>window.__arc.finish(0));
   };
   await lose();
   await p.locator('#ov [data-act=again]').click();
   await p.waitForFunction(()=>window.__run.practice&&window.__run.state.alive);
   await backLeaves('practice');
   await lose();
   await p.locator('#ov [data-act=next]').click();await sleep(300);
   ok('#2391 practice can be skipped: continue goes back to the hall',await p.evaluate(()=>!!document.querySelector('.cabs')&&document.querySelector('#ov').hidden));}
 // #2391 (#745) the walk: the intro plays again on every visit from the hall; every arcade game's result card follows the rules
 { const W=require('./walk');
   await p.evaluate(()=>{document.querySelector('#ov').hidden=true;window.__arc.open();});await sleep(200);
   await p.locator('.cab',{hasText:'רִיצָה'}).click();await sleep(250);
   ok('#2391 a new visit from the hall plays the intro again',await p.evaluate(()=>window.__run.intro===true),'');
   await p.evaluate(()=>{window.__arc.finish(0);document.querySelector('#ov').hidden=true;});
   const ids=await p.evaluate(()=>window.TAL.arcGames.map(g=>g.id));
   const w=await W.walkScreens(ids,async id=>{await p.evaluate(()=>{document.querySelector('#ov').hidden=true;window.__arc.open();});await sleep(60);await p.evaluate(id=>window.__arc.start(id),id);await sleep(350);await p.evaluate(()=>window.__arc.finish(0));await sleep(250);},
     async id=>{const r=await p.evaluate(()=>({t:document.querySelector('#ov').textContent,b:document.querySelectorAll('#ov .bigbtn').length,v:!document.querySelector('#ov').hidden}));
       const pr=await p.evaluate(id=>!!window.TAL.arcKit.practice[id],id);
       if(!r.v)return 'no result card';if(!/[ְ-ׇ]/.test(r.t))return 'no nikud';if(r.b>2)return r.b+' buttons';
       if(r.t.includes('לְהִתְאַמֵּן')!==pr)return 'practice offer '+(pr?'missing':'shown without practice');return true;});
   res.push(W.walkLine('#2391 every arcade game: result card has nikud, at most 2 buttons, practice offered only where it exists',w));}
 await p.evaluate(()=>window.OREN.showMap());await sleep(300);
 ok('no JS errors',!errs.length,errs.slice(0,5).join(' | '));await b.close();L.finish('runner-'+L.variant,res);})();
