// #669 jump world: the extra home door, walk + jump (keys and the three phone buttons), a fall returns to the edge, the ONE door opens an existing mission, finishing turns it gold.
const L = require('./lib');
const {chromium}=require('playwright');const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const VP=L.VIEWPORT;const tag=process.argv[2]==='phone'?'p':'d';
const res=[];const ok=(n,c,i='')=>res.push((c?'PASS ':'FAIL ')+n+(i?' — '+i:''));
(async()=>{const b=await chromium.launch();const ctx=await b.newContext(VP);await ctx.addInitScript(()=>{try{localStorage.clear()}catch(e){};});
 const p=await ctx.newPage();const errs=[];p.on('pageerror',e=>errs.push(e.message));p.on('console',m=>{if(m.type()==='error'&&!/fonts|ERR_|Failed to load/.test(m.text()))errs.push('console: '+m.text());});
 await p.goto(L.URL);await L.noCoach(p);await sleep(500);
 await p.evaluate(()=>{const O=window.OREN,T=window.TAL;O.save.story.intro=1;T.S().prof={an:'cat',col:'#3a8fc4',love:'art'};T.S().set.noDaily=1;O.showMap();});await sleep(400);
 ok('home: an extra door opens the jump world, the other doors are still there',await p.evaluate(()=>{const d=[...document.querySelectorAll('#sHome .door')];return d.some(x=>x.classList.contains('jump'))&&d.some(x=>x.classList.contains('arcade'))&&d.some(x=>x.classList.contains('king'));}));
 await p.locator('#sHome .door.jump').click();await sleep(400);
 await L.shot(p,{path:L.SHOTDIR+`/jump-${tag}-start.png`});
 ok('the meadow: a canvas, a rule line with nikud, no timer / score / lives',await p.evaluate(()=>/[ְ-ׇ]/.test(document.querySelector('.jw-rule').textContent)&&!!document.querySelector('.jw-cv')&&!document.querySelector('.jw .tm,.jw .sc,.jw .lives')&&!!window.__jump));
 ok('phone controls: two walk buttons and one jump button',await p.evaluate(()=>document.querySelectorAll('.jw-pad button').length===3&&!!document.querySelector('.jw-l')&&!!document.querySelector('.jw-r')&&!!document.querySelector('.jw-j')));
 const T=(ms)=>p.evaluate(ms=>{for(let i=0;i<ms/16;i++)window.__jump.tick(16);},ms);
 /* keyboard walk + jump */
 const x0=await p.evaluate(()=>window.__jump.hero.x);await p.keyboard.down('ArrowRight');await sleep(300);await p.keyboard.up('ArrowRight');
 ok('desktop: the right arrow walks',await p.evaluate(x=>window.__jump.hero.x>x+20,x0));
 await p.keyboard.press('Space');await sleep(60);ok('Space jumps',await p.evaluate(()=>window.__jump.air));await sleep(1100);
 await p.keyboard.press('ArrowUp');await sleep(60);ok('Up jumps',await p.evaluate(()=>window.__jump.air));await sleep(1100);
 /* the phone buttons */
 await p.locator('.jw-r').dispatchEvent('pointerdown');await sleep(250);await p.locator('.jw-r').dispatchEvent('pointerup');const x1=await p.evaluate(()=>window.__jump.hero.x);
 await p.locator('.jw-l').dispatchEvent('pointerdown');await sleep(250);await p.locator('.jw-l').dispatchEvent('pointerup');
 ok('touch: right and left buttons walk',await p.evaluate(x=>window.__jump.hero.x<x-10,x1));
 await p.locator('.jw-j').dispatchEvent('pointerdown');await sleep(60);ok('touch: the jump button jumps',await p.evaluate(()=>window.__jump.air));await sleep(1100);
 /* a fall into a pit returns gently to the edge (no lives, no loss) */
 const f=await p.evaluate(async()=>{const J=window.__jump,pit=J.PITS[0];J.put(pit[0]-30);J.keys(0,1);for(let i=0;i<200&&J.falls<1;i++)J.tick(16);J.keys(0,0);for(let i=0;i<30;i++)J.tick(16);return {x:J.hero.x,y:J.hero.y,pit,falls:J.falls,air:J.air,alive:J.alive};});
 ok('a fall into a gap returns to the edge before it',f.falls===1&&f.x<f.pit[0]&&f.x>f.pit[0]-80&&f.y===290&&!f.air&&f.alive,JSON.stringify(f));
 /* a jump clears every pit */
 const c=await p.evaluate(async()=>{const J=window.__jump,out=[];for(const pit of J.PITS){J.put(pit[0]-40);J.keys(0,1);J.jump();for(let i=0;i<120;i++)J.tick(16);J.keys(0,0);out.push(J.hero.x>pit[1]);}return {out,falls:J.falls};});
 ok('a walking jump clears each pit',c.out.every(Boolean)&&c.falls===1,JSON.stringify(c));
 await p.evaluate(()=>{window.__jump.put(window.__jump.PITS[1][1]+300);window.__jump.draw();});await L.shot(p,{path:L.SHOTDIR+`/jump-${tag}-play.png`});
 /* #669 tester: the day's time lock freezes the meadow: holding → does not walk the hero to the door, no mission opens (or speaks) behind the lock */
 const lk=await p.evaluate(()=>{const O=window.OREN,T=window.TAL;window.__ran=0;const id=T.dailyPool().find(i=>T.ACT[i]&&T.ACT[i].run);const a=T.ACT[id],orig=a.run;a.run=function(){window.__ran++;return orig.apply(this,arguments);};window.__unwrap=()=>{a.run=orig;};
   const J=window.__jump;J.put(J.DOOR_X-120);T.S().time[O.today()]=600;const st=T.S().set;st.lim=Object.assign(st.lim||{},{daily:5,nofin:1});T.limCheck();return {lock:!!document.querySelector('.tlock:not(.tyay)')&&document.body.classList.contains('tlocked'),x:J.hero.x};});
 await p.keyboard.down('ArrowRight');await sleep(1500);await p.keyboard.up('ArrowRight');
 const lk2=await p.evaluate(()=>{const J=window.__jump;J.keys(0,1);for(let i=0;i<60;i++)J.tick(16);J.keys(0,0);return {x2:J.hero.x,jw:!!document.querySelector('.jw'),alive:J.alive,ran:window.__ran};});
 ok('under the time lock → does not walk and no mission opens behind the lock',lk.lock&&lk2.x2===lk.x&&lk2.jw&&lk2.alive&&lk2.ran===0,JSON.stringify({...lk,...lk2}));
 /* the parent gives more time: the lock goes, the meadow walks again (the short 'more time' cheer does not freeze it) */
 await p.evaluate(()=>{const O=window.OREN,T=window.TAL;T.S().time[O.today()]=0;const st=T.S().set;st.lim.daily=0;delete st.lim.nofin;T.limCheck();window.__jump.put(window.__jump.DOOR_X-500);});await sleep(100);
 const ux=await p.evaluate(()=>({lock:!!document.querySelector('.tlock:not(.tyay)'),x:window.__jump.hero.x}));
 await p.keyboard.down('ArrowRight');await sleep(300);await p.keyboard.up('ArrowRight');
 ok('after the unlock → walks again',!ux.lock&&await p.evaluate(x=>window.__jump.hero.x>x+20,ux.x),JSON.stringify(ux));
 await p.evaluate(()=>{document.querySelectorAll('.tlock').forEach(e=>e.remove());window.__unwrap();});

 const arm=()=>p.evaluate(()=>{const O=window.OREN,T=window.TAL;T.S().time[O.today()]=600;const st=T.S().set;st.lim=Object.assign(st.lim||{},{daily:5});delete st.lim.nofin;});
 const lockNow=()=>p.evaluate(()=>!!document.querySelector('.tlock:not(.tyay)')&&document.body.classList.contains('tlocked'));
 const graceNow=()=>p.evaluate(()=>!!document.querySelector('.tgrace'));
 const free=()=>p.evaluate(()=>{const O=window.OREN,T=window.TAL;T.S().time[O.today()]=0;T.S().set.lim.daily=0;T.limCheck();document.querySelectorAll('.tlock').forEach(e=>e.remove());document.body.classList.remove('tlocked');});
 /* the ONE door opens an existing mission; finishing turns it gold */
 const m=await p.evaluate(()=>{const T=window.TAL;const id=T.dailyPool().find(i=>T.ACT[i]&&T.ACT[i].run);const H=T.health,d0=H.domOf;window.__d0=d0;H.domOf=x=>d0(x)||'think';/* the door's mission counts as an activity for the health tracker (the #669 lock bug needs that) */const a=T.ACT[id],orig=a.run;window.__mid=id;window.__back=null;a.run=function(back){window.__back=back;return orig.apply(this,arguments);};
   const J=window.__jump;J.put(J.DOOR_X-150);J.keys(0,1);for(let i=0;i<60;i++)J.tick(16);J.keys(0,0);return {id,done:J.state.done,jw:!!document.querySelector('.jw')};});
 await sleep(500);
 ok('the door opens an existing mission',await p.evaluate(()=>!!window.__back&&!document.querySelector('.jw')),JSON.stringify(m));
 await L.shot(p,{path:L.SHOTDIR+`/jump-${tag}-mission.png`});
 /* leaving the mission with ‹ (O.navBack) does not turn the door gold */
 await arm();await p.evaluate(()=>document.querySelector('#btnBack').click());await sleep(40);const lkA=await lockNow(),grA=await graceNow();
 ok('leaving a mission without finishing does not turn the door gold',await p.evaluate(()=>!!document.querySelector('.jw')&&window.__jump.state.done===false&&window.__jump.alive));
 /* #669 tester round 2: the meadow is not an activity: back in it (left with ‹) the day's time lock applies at once, and the door opens nothing */
 ok('back in the meadow after ‹ from a mission: the time lock comes at once, not the "last exercise" grace',lkA&&!grA,JSON.stringify({lock:lkA,grace:grA}));
 ok('…and walking to the door under it opens no mission',await p.evaluate(()=>{window.__back=null;const J=window.__jump;J.put(J.DOOR_X-150);J.keys(0,1);for(let i=0;i<60;i++)J.tick(16);J.keys(0,0);return !window.__back&&!!document.querySelector('.jw');}));
 await free();
 /* walk into the door again; this time the mission is finished */
 await p.evaluate(()=>{window.__back=null;const J=window.__jump;J.put(J.DOOR_X-150);J.keys(0,1);for(let i=0;i<60;i++)J.tick(16);J.keys(0,0);});await sleep(500);
 ok('the door opens the mission again',await p.evaluate(()=>!!window.__back&&!document.querySelector('.jw')));
 await p.evaluate(()=>{window.TAL.record(window.__mid,3);if(window.__back)window.__back();});await sleep(500);
 ok('finishing the mission turns the door gold',await p.evaluate(()=>!!document.querySelector('.jw')&&window.__jump.state.done===true&&window.__jump.hero.x<window.__jump.DOOR_X-30),'');
 ok('the gold line is the screen sentence on return',await p.evaluate(()=>/הִזְהִיבָה/.test(String(window.OREN.sayNow))));
 await L.shot(p,{path:L.SHOTDIR+`/jump-${tag}-gold.png`});
 /* #669 tester round 2 (S1): back in the meadow after a FINISHED mission, the day's limit is reached there: the lock comes at once (no 'last exercise' grace) and the real → key does not walk */
 await arm();await p.evaluate(()=>window.TAL.limCheck());await sleep(40);
 const lkB=await p.evaluate(()=>({lock:!!document.querySelector('.tlock:not(.tyay)')&&document.body.classList.contains('tlocked'),grace:!!document.querySelector('.tgrace'),act:window.TAL.health.current(),x:window.__jump.hero.x}));
 await p.keyboard.down('ArrowRight');await sleep(600);await p.keyboard.up('ArrowRight');const xB=await p.evaluate(()=>window.__jump.hero.x);
 ok('back in the meadow after a FINISHED mission: the limit locks at once, no "last exercise" grace, → does not walk',lkB.lock&&!lkB.grace&&xB===lkB.x,JSON.stringify({...lkB,xB}));
 await free();await p.evaluate(()=>{if(window.__d0)window.TAL.health.domOf=window.__d0;});
 /* leaving the meadow with ‹ stops it: no loop, the arrow keys no longer move the hidden hero */
 await p.locator('#btnBack').click();await sleep(400);
 const lv=await p.evaluate(()=>({alive:window.__jump.alive,x:window.__jump.hero.x,home:!document.querySelector('#sHome').hidden}));
 await p.keyboard.down('ArrowRight');await sleep(400);await p.keyboard.up('ArrowRight');
 const x2=await p.evaluate(()=>window.__jump.hero.x);
 ok('after ‹ the meadow is stopped and the arrow keys do nothing',lv.home&&lv.alive===false&&x2===lv.x,JSON.stringify({...lv,x2}));
 ok('no JS errors',!errs.length,errs.slice(0,5).join(' | '));await b.close();L.finish('jump-'+L.variant,res);})();
