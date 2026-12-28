// The day's path: "what do you feel like today?" choice, something else, together time (parent and the kid initiated),
// real-world missions, fewer rewards, the first-time tour, family merge of the new save keys.
const L = require('./lib');
const {chromium}=require('playwright');const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const res=[];const ok=(n,c,i='')=>res.push((c?'PASS ':'FAIL ')+n+(i?' — '+i:''));
(async()=>{const b=await chromium.launch();const ctx=await b.newContext(L.VIEWPORT);await L.fixedClock(ctx);/* #5547 one pinned day: a run that crosses 00:00 must not start a new day on a reload */await ctx.addInitScript(()=>{try{localStorage.clear()}catch(e){};window.__fast=true;window.__noFamily=true;window.__moments=false;/* the friend moments (#572) have their own tests */});
 const p=await ctx.newPage();const errs=[];p.on('pageerror',e=>errs.push(e.message));await p.goto(L.URL);await p.waitForFunction(()=>window.TAL&&window.TAL.S);await sleep(300);
 const home=()=>p.evaluate(()=>window.OREN.showMap());
 // --- first-time tour ---
 await p.evaluate(()=>{const O=window.OREN,T=window.TAL;O.save.story.intro=1;T.S().prof={an:'cat',col:'#3a8fc4',love:'art'};O.showMap();});await sleep(1200);
 ok('tour starts on the first home visit',await p.locator('.tour').count()===1);
 let n=0;while(await p.locator('.tour').count()&&n<30){await p.locator('.tour').click({position:{x:5,y:5}});n++;await sleep(120);}
 ok('#1077 tour on the very first start: ONE step (the big button), one tap, then gone',n===1&&await p.locator('.tour').count()===0,'taps '+n);
 await home();await sleep(1200);ok('tour shows only once',await p.locator('.tour').count()===0&&await p.evaluate(()=>window.TAL.S().coach.tour===1));
 await p.locator('#sHome .hpair').click();await sleep(300);ok('tapping the friend opens two choices',await p.locator('#ov .tpch .bigbtn').count()===2);await p.locator('#ov .tpch .bigbtn').first().click();await sleep(300);ok('the first choice replays the tour',await p.locator('.tour').count()===1);
 n=0;while(await p.locator('.tour').count()&&n<30){await p.locator('.tour').click({position:{x:5,y:5}});n++;await sleep(120);}ok('the replayed tour keeps its 3 short steps (friend, big button, something else)',n===3,'taps '+n);
 await p.evaluate(()=>window.OREN.showMap());await sleep(200);ok('leaving home ends the tour',await p.locator('.tour').count()===0);
 await L.noCoach(p);
 // --- #677 home is a level map along the story: the levels are the story's chapters (save.mix); one big play starts the glowing current level ---
 await p.evaluate(()=>{const st=window.TAL.S().set;st.hide.lab=1;st.hide.art=1;st.offA=st.offA||{};st.offA['read-pw']=1;window.OREN.save.mix={c:4,s:2};
   const F=window.FRIEND,f=F.stepStart;F.stepStart=i=>{window.__st=i;return f(i);};/* which path step a tap started */});await home();await sleep(300);
 const lmap=()=>p.evaluate(()=>{const q=s=>[...document.querySelectorAll('#sHome '+s)],T=window.TAL;const cur=q('.lmap .lvl.cur')[0],done=q('.lmap .lvl.done');
   return {map:q('.lmap').length,done:done.length,cur:q('.lmap .lvl.cur').length,top:!!cur&&done.every(x=>x.getBoundingClientRect().top>cur.getBoundingClientRect().top),
     chs:done.slice().reverse().concat(cur?[cur]:[]).map(x=>x.dataset.ch).join(),names:done.slice().reverse().concat(cur?[cur]:[]).map(x=>x.getAttribute('aria-label')).join(),
     want:window.STORYMIX.SCRIPT.slice(window.OREN.save.mix.c-3,window.OREN.save.mix.c).map(x=>T.plainHe(x.n)).join(),
     roles:done.map(x=>x.getAttribute('role')).join(),btns:q('.lmap button:not(.sdoor)').length,cards:q('.dchoice .dcard').length,big:q('.bigbtn.huge').length,more:q('.dmore').length,doors:q('.doors2 .door').length,bub:(q('.hbub2')[0]||{}).textContent||''};});
 const c=await lmap();
 ok('#677 home (no path yet) is the level map: one big play + "something else", no day cards, the doors live inside "something else"',c.map===1&&c.big===1&&c.more===1&&c.cards===0&&c.doors===0,JSON.stringify(c));
 ok('#677 the levels come from the story progress: at chapter 4 the last two played (2, 3) are green, chapter 4 glows at the top; named for screen readers; the played ones are role=button (#995), no other button on the map',c.done===2&&c.cur===1&&c.top&&c.chs==='2,3,4'&&c.names===c.want&&c.roles==='button,button'&&c.btns===0,JSON.stringify(c));
 await p.locator('#sHome .bigbtn.huge').click({force:true});await sleep(400);
 const d1=await p.evaluate(()=>{const T=window.TAL,d=T.S().daily;const off=new Set(['lab','art']);return {t:d.t,ch:d.ch,st:window.__st,home:!document.querySelector('#sHome').hidden,mix:window.OREN.save.mix,
   bad:d.t.filter(id=>T.ACT[id]&&(off.has(T.ACT[id].b.id)||id==='read-pw')).length,dom:(T.S().dom||{})[d.ch]};});
 ok('#677 play (no path yet): the day\'s path is built (a full one, enabled parts only) and its first mission starts at once',!!d1.ch&&d1.ch!=='plan'&&d1.t.length>=4&&d1.bad===0&&d1.st===0&&!d1.home&&d1.mix.c===4,JSON.stringify(d1));
 ok('balancing remembers the domain play picked',d1.dom>0,JSON.stringify(d1));
 await home();await sleep(200);
 const c2=await lmap();ok('#677 on the path: the same map and one big play',c2.map===1&&c2.cur===1&&c2.done===2&&c2.big===1&&c2.more===1,JSON.stringify(c2));
 // --- #995 tap a played (green) level on the map (a real pointer tap): it starts again, its name is spoken; the replayed mission is
 //     FINISHED (record -> dailyMark, the result card -> FRIEND.stepCheck, levelDone for math) and the progress still never moves ---
 {const snap=()=>p.evaluate(()=>{const T=window.TAL,d=T.S().daily;return JSON.stringify({mix:window.OREN.save.mix,t:d.t,done:d.done,ch:d.ch,claimed:d.claimed});});
  /* the progress: story chapter + scene, the path's steps in order with what is done, how it was formed. A real-world mission that the replay earned by
     finishing a whole building (checkRW, as after any mission) may join as the next step; it is reported (rw) and nothing else may change */
  const prog=(s,ref)=>{s=JSON.parse(s);ref=JSON.parse(ref);return JSON.stringify({mix:s.mix,ch:s.ch,claimed:s.claimed,steps:s.t.map((x,i)=>x+'='+s.done[i]).filter((x,i)=>!/^rw:/.test(s.t[i])||ref.t.includes(s.t[i]))});};
  const rwNew=(s,ref)=>JSON.parse(s).t.filter(x=>/^rw:/.test(x)&&!JSON.parse(ref).t.includes(x));
  const map=()=>p.evaluate(()=>({cur:document.querySelector('#sHome .lmap .lvl.cur').dataset.ch,done:[...document.querySelectorAll('#sHome .lmap .lvl.done')].map(x=>x.dataset.ch).join()}));
  await p.evaluate(()=>{window.__said=[];const O=window.OREN,T=window.TAL;if(!window.__rpSay){window.__rpSay=1;const sy=O.say;O.say=(t,...a)=>{window.__said.push(String(t||''));return sy.call(O,t,...a);};
    /* which mission (or math level) a tap started, and its way back */
    Object.keys(T.ACT).forEach(id=>{const r=T.ACT[id].run;T.ACT[id].run=(bk,...a)=>{window.__rp={id,bk};return r(bk,...a);};});const sl=O.startLevel;O.startLevel=lv=>{window.__rp={lv:lv.id};return sl(lv);};}
    O.save.s[O.WORLDS[0].levels[0].id]=O.save.s[O.WORLDS[0].levels[0].id]||2;/* a played math level exists, so a math replay is possible */});
  const fin=async()=>{if(await p.evaluate(()=>!!(window.__rp&&window.__rp.lv)))await L.doLesson(p);/* a math level may open with its lesson card */
   const rp=await p.evaluate(()=>{const rp=window.__rp;if(!rp)return null;if(rp.lv){window.__oren4.finishLevel();return {lv:rp.lv};}
    const n=((window.TAL.S().tl[rp.id]||{}).n|0);window.TAL.finishAct(rp.id,0,5,0,rp.bk);return {id:rp.id,n};});await sleep(800);
   if(rp&&rp.id){await p.locator('#ov .bigbtn:not(.plain)').click();await sleep(300);rp.fin=await p.evaluate(id=>((window.TAL.S().tl[id]||{}).n|0),rp.id)>rp.n;}/* "continue" on the result card */
   else if(rp){rp.fin=await p.evaluate(()=>!!window.__oren4.play&&window.__oren4.play.finished);await p.evaluate(()=>{document.querySelector('#ov').hidden=true;window.OREN.showMap();});await sleep(300);}
   return rp;};
  const res=[],cases=[{ch:3,k:'reading'},
   {ch:3,k:'every reading mission open in the path: never one of those',set:()=>{const T=window.TAL,d=T.S().daily;window.__d0=JSON.stringify(d);
     T.dailyPool().filter(id=>window.STORYMIX.topicOf(id)==='read').forEach(id=>{if(!d.t.includes(id)){d.t.push(id);d.done.push(0);}});},un:()=>{window.TAL.S().daily=JSON.parse(window.__d0);}},{ch:2,k:'math open in the path: not math',set:()=>{const d=window.TAL.S().daily;if(!d.t.some((x,i)=>x==='math'&&!d.done[i])){d.t.push('math');d.done.push(0);}}},
   {ch:2,k:'nothing of its kinds fits: another mission',set:()=>{window.TAL.S().set.hide.eng=1;},un:()=>{delete window.TAL.S().set.hide.eng;}},
   {ch:2,k:'math done in the path: a played math level',set:()=>{const d=window.TAL.S().daily;d.t.forEach((x,i)=>{if(x==='math')d.done[i]=1;});}}];
  for(const cs of cases){const ch=cs.ch;if(cs.set)await p.evaluate(cs.set);await home();await sleep(300);const before=await snap(),m1=await map();
   await p.evaluate(()=>{window.__said=[];window.__st=null;window.__rp=null;});
   const nm=await p.evaluate(c=>window.TAL.plainHe(window.STORYMIX.SCRIPT[c-1].n),ch);
   const btn=await p.evaluate(c=>{const e=document.querySelector('#sHome .lmap .lvl.done[data-ch="'+c+'"]');return {role:e&&e.getAttribute('role'),tab:e&&e.tabIndex};},ch);
   const tap=await p.locator('#sHome .lmap .lvl.done[data-ch="'+ch+'"]').click({timeout:5000}).then(()=>1,()=>0);await sleep(700);/* no force: the finger must land on the level */
   /* spoken: O.say got it, or it leads the screen's instruction (sayNow), which the auto-read says first (off under __fast) */
   const r=await p.evaluate(()=>{const P=window.TAL.plainHe;return {home:!document.querySelector('#sHome').hidden,st:window.__st,said:window.__said.map(P),now:P(String(window.OREN.sayNow||'').replace(/[⁠-⁤]/g,' '))};});
   const mid=await snap();const rp=await fin();const after=await snap(),m2=await map();if(cs.un)await p.evaluate(cs.un);
   res.push({k:cs.k,ch,tap,role:btn.role,tab:btn.tab,left:!r.home,named:r.said.some(x=>x.includes(nm))||r.now.startsWith(nm),notStep:r.st===-1,rp,fin:!!(rp&&rp.fin),
     same:prog(mid,before)===prog(before,before)&&prog(after,before)===prog(before,before),rw:rwNew(after,before),map:JSON.stringify(m1)===JSON.stringify(m2)&&m2.cur==='4'&&m2.done==='3,2',home:await p.evaluate(()=>!document.querySelector('#sHome').hidden)});}
  ok('#995 every played (green) level starts again with one real tap: it is a button, it leaves home and its name is spoken first',res.every(x=>x.tap&&x.role==='button'&&x.tab===0&&x.left&&x.named),JSON.stringify(res));
  ok('#995 the replays cover a mission, a math level and the fallback',res[0].rp&&res[0].rp.id&&res[3].rp&&res[3].rp.id&&res[4].rp&&res[4].rp.lv,JSON.stringify(res.map(x=>x.rp)));
  ok('#995 a FINISHED replay never moves or loses the progress: story chapter and scene, the day\'s path and what is done stay the same (only a real-world mission it earned may join), the map shows the same levels, no path step is started',res.every(x=>x.fin&&x.notStep&&x.same&&x.map),JSON.stringify(res));
  ok('#995 #2845 the level being played now (glowing) is not a replay button: its tap is the big play (aria-current kept)',await p.evaluate(()=>document.querySelector('#sHome .lmap .lvl.cur').getAttribute('aria-current')==='step'));}
 // --- #996 ahead of the glowing level: the next level is locked (grey, says why when tapped, never starts), the goal at the top shows where the story ends;
 // the next level opens when the missions of the level are done (a new day alone does not open it) ---
 {const ahead=()=>p.evaluate(()=>{const q=s=>[...document.querySelectorAll('#sHome '+s)],y=e=>e?e.getBoundingClientRect().top:-1,O=window.OREN,T=window.TAL;
     const cur=q('.lmap .lvl.cur')[0],lk=q('.lmap .lvl.lock'),g=q('.lmap .lgoal')[0];
     return {c:O.save.mix.c,cur:cur&&cur.dataset.ch,lock:lk.map(x=>x.dataset.ch).join(),lockRole:lk.map(x=>x.getAttribute('role')+':'+x.tabIndex).join(),lockName:lk.map(x=>x.getAttribute('aria-label')).join(),
       goal:q('.lmap .lgoal').length,goalText:g?g.textContent:'',order:!!cur&&(!g||y(g)<y(cur))&&lk.every(x=>y(x)<y(cur)&&(!g||y(g)<y(x))),
       bub:(q('.hbub2')[0]||{}).textContent||'',homeShown:!document.querySelector('#sHome').hidden,st:window.__st,mix:JSON.stringify(O.save.mix),daily:JSON.stringify(T.S().daily),
       wrong:q('.lmap .lvl.lock').filter(x=>x.matches('button,.bad,.err')).length};});
   await p.evaluate(()=>{const O=window.OREN,T=window.TAL;O.save.mix={c:4,s:2};delete T.S().daily;T.S().set.offW={};window.__st=undefined;});await home();await sleep(300);
   const a0=await ahead();
   ok('#996 at chapter 4 the next level (5) is locked and grey, above the glowing one, and the goal (the last level) is at the top; the locked level is a button for screen readers',a0.cur==='4'&&a0.lock==='5'&&a0.lockRole==='button:0'&&/^נעול/.test(a0.lockName)&&a0.goal===1&&a0.order,JSON.stringify(a0));
   ok('#996 the goal shows the last level\'s name',await p.evaluate(()=>document.querySelector('#sHome .lmap .lgoal small').textContent===window.STORYMIX.SCRIPT[11].n));
   await p.locator('#sHome .lmap .lvl.lock').click({timeout:5000});await sleep(500);const a1=await ahead();
   const want=await p.evaluate(()=>window.STORYMIX.lockSay(5));
   ok('#996 a tap on the locked level: the friend says why (the level name + it opens when the missions are done), nothing starts, nothing changes, still on home',a1.bub===want&&/\S/.test(want)&&a1.homeShown&&a1.st===undefined&&a1.mix===a0.mix&&a1.daily===a0.daily&&a1.lock==='5'&&a1.wrong===0,JSON.stringify(a1)+' want '+want);
   await p.locator('#sHome .lmap .lgoal').click({timeout:5000});await sleep(400);const a2=await ahead();
   ok('#996 a tap on the goal says where the story ends, nothing starts',a2.bub===await p.evaluate(()=>window.STORYMIX.goalSay())&&a2.homeShown&&a2.st===undefined&&a2.mix===a0.mix&&a2.daily===a0.daily,JSON.stringify(a2));
   ok('#2845 the glowing level is a button; the start-of-day bubble no longer asks a question; the lock line speaks of this level',await p.evaluate(()=>{const c=document.querySelector('#sHome .lmap .lvl.cur'),b=document.querySelector('#sHome .hbub2');return !!c&&c.getAttribute('role')==='button'&&c.tabIndex===0&&!(b&&/מָה בָּא לְךָ/.test(b.textContent))&&/הַשָּׁלָב הַזֶּה/.test(window.STORYMIX.lockSay(5));}));
   await p.evaluate(()=>{window.__goHit=0;const g=document.querySelector('#sHome [data-act="go"]');const o=g.onclick;g.onclick=e=>{window.__goHit++;};});
   await p.locator('#sHome .lmap .lvl.cur').click({timeout:5000});await sleep(200);
   ok('#2845 a tap on the glowing node does what the big play does',await p.evaluate(()=>window.__goHit===1));
   ok('#2845 the effects canvas is hidden on the parent panel and back on home',await p.evaluate(()=>{const O=window.OREN,cv=document.getElementById('fx');O.setScreen('sPar','valley',()=>{});const a=cv.style.visibility;O.setScreen('sHome','meadow');return a==='hidden'&&cv.style.visibility==='';}));
   // fake date: yesterday's path is gone, a new day starts; the level of the story is still not finished, so the next level stays locked
   await p.evaluate(()=>{const O=window.OREN,T=window.TAL;T.dailyEnsure();T.S().daily.d='2000-01-01';O.persist();});await home();await sleep(300);const a3=await ahead();
   ok('#996 a new day alone does not open the next level (fake date: the story is where it was)',a3.cur==='4'&&a3.lock==='5'&&a3.mix===a0.mix&&await p.evaluate(()=>window.TAL.S().daily.d===window.OREN.today()),JSON.stringify(a3));
   // the missions of the level done (the last scene ends: the story moves on): level 5 opens and glows, level 6 is the one locked, 4 turns green
   const a4=await p.evaluate(async()=>{const O=window.OREN,M=window.STORYMIX;M.advance();M.advance();M.advance();const mid=JSON.stringify(O.save.mix);O.showMap();await new Promise(r=>setTimeout(r,300));const lockMid=document.querySelectorAll('#sHome .lmap .lvl.lock[data-ch="5"]').length;M.advance();O.showMap();await new Promise(r=>setTimeout(r,300));
     const q=s=>[...document.querySelectorAll('#sHome '+s)];return {mid,lockMid,mix:JSON.stringify(O.save.mix),cur:q('.lmap .lvl.cur').map(x=>x.dataset.ch).join(),lock:q('.lmap .lvl.lock').map(x=>x.dataset.ch).join(),done:q('.lmap .lvl.done').map(x=>x.dataset.ch).reverse().join()};});
   ok('#996 level 5 stays locked on the last scene of 4; when the level\'s missions are done the next level opens: 5 glows (no longer locked), 6 is locked, 3 and 4 are green',a4.mid==='{"c":4,"s":5}'&&a4.lockMid===1&&a4.cur==='5'&&a4.lock==='6'&&a4.done==='3,4',JSON.stringify(a4));
   const edge=await p.evaluate(async()=>{const O=window.OREN,out={};for(const c of [1,10,11,12]){O.save.mix={c,s:1};O.showMap();await new Promise(r=>setTimeout(r,150));const q=s=>[...document.querySelectorAll('#sHome '+s)];
       out[c]={cur:q('.lmap .lvl.cur').length,lock:q('.lmap .lvl.lock').map(x=>x.dataset.ch).join(),goal:q('.lmap .lgoal').length,done:q('.lmap .lvl.done').length};}return out;});
   ok('#996 edges: chapter 1 (nothing played, 2 locked); 10 (11 locked); 11 (the next is the goal, no locked level); 12 (the end: no locked level, no goal)',
     edge[1].lock==='2'&&edge[1].goal===1&&edge[1].done===0&&edge[1].cur===1&&edge[10].lock==='11'&&edge[11].lock===''&&edge[11].goal===1&&edge[12].lock===''&&edge[12].goal===0&&edge[12].cur===1,JSON.stringify(edge));
   await p.evaluate(()=>{window.OREN.save.mix={c:4,s:1};delete window.TAL.S().daily;});await home();await sleep(200);}
 // no math when all worlds are off
 await p.evaluate(()=>{const T=window.TAL,O=window.OREN;delete T.S().daily;O.WORLDS.forEach(w=>T.S().set.offW[w.id]=1);});await home();await sleep(200);
 await p.locator('#sHome .bigbtn.huge').click({force:true});await sleep(300);
 const d2=await p.evaluate(()=>window.TAL.S().daily.t);ok('#677 play builds no math when the worlds are off',d2.length>=3&&!d2.includes('math'),JSON.stringify(d2));
 // --- #1021 the weekly trip: one place a week (a fixed list of 6+), 3 spoken facts, one short game (the quiz); reached from the level map, no new home button ---
 {const NIK=/[ְ-ׇ]/,words=t=>String(t).replace(/<[^>]+>/g,' ').match(/[א-ת][א-ת֑-ׇ]*/g)||[];
  const trip=await p.evaluate(()=>{const R=window.TRIP;if(!R)return null;return {n:R.PLACES.length,ids:R.PLACES.map(x=>x.id),facts:R.PLACES.map(x=>x.facts.length),
    texts:R.PLACES.flatMap(x=>[x.n,x.hi,...x.facts.flatMap(f=>[f.t,f.q,f.a,...f.ds])]),dsOk:R.PLACES.every(x=>x.facts.every(f=>f.ds.length===2&&!f.ds.includes(f.a)))};});
  ok('#1021 a fixed list of at least 6 places with exactly 3 facts each, every fact has a question with 1 right + 2 wrong answers',!!trip&&trip.n>=6&&new Set(trip.ids).size===trip.n&&trip.facts.every(n=>n===3)&&trip.dsOk,JSON.stringify(trip&&{n:trip.n,facts:trip.facts}));
  ok('#1021 the list holds the desert, the forest and the poles',!!trip&&['desert','forest','poles'].every(x=>trip.ids.includes(x)),JSON.stringify(trip&&trip.ids));
  const bare=trip?trip.texts.flatMap(words).filter(w=>(w.match(/[א-ת]/g)||[]).length>=2&&!NIK.test(w)):['no TRIP'];
  ok('#1021 all kid text of the trip has nikud',!!trip&&!bare.length,bare.slice(0,5).join(','));
  const wk=await p.evaluate(()=>{const R=window.TRIP;if(!R)return null;const id=d=>R.at(d).id;/* 2026-12-06 is a Sunday: the week runs Sunday to Saturday */
    return {sun:id('2026-12-06'),sat:id('2026-12-12'),next:id('2026-12-13'),back:id('2026-12-05'),n:R.PLACES.length,cycle:Array.from({length:R.PLACES.length},(_,i)=>R.at(new Date(Date.UTC(2026,11,6+7*i)).toISOString().slice(0,10)).id)};});
  ok('#1021 one place per week (Sunday to Saturday), a new one every Sunday, all places in turn',!!wk&&wk.sun===wk.sat&&wk.next!==wk.sat&&wk.back!==wk.sun&&new Set(wk.cycle).size===wk.n,JSON.stringify(wk));
  await p.evaluate(()=>{const O=window.OREN,T=window.TAL;O.save.mix={c:4,s:2};delete T.S().daily;T.S().set.offW={};window.__st=undefined;});await home();await sleep(400);
  const m0=await p.evaluate(()=>{if(!window.TRIP)return {n:0};const q=s=>[...document.querySelectorAll('#sHome '+s)],e=q('.lmap .ltrip')[0],r=e&&e.getBoundingClientRect(),m=q('.lmap')[0].getBoundingClientRect();
    const hit=r?q('.lmap .lnode').filter(x=>x!==e).filter(x=>{const b=x.getBoundingClientRect();return !(b.right<=r.left||b.left>=r.right||b.bottom<=r.top||b.top>=r.bottom);}).length:-1;
    return {n:q('.lmap .ltrip').length,role:e&&e.getAttribute('role'),tab:e&&e.tabIndex,label:e&&e.getAttribute('aria-label'),w:r&&r.width,h:r&&r.height,inside:!!r&&r.left>=m.left-1&&r.right<=m.right+1,hit,
      btns:q('.lmap button:not(.sdoor)').length,home:q('.hbub2,.bigbtn.huge,.dmore,.dpick button').length,doors:q('.doors2 .door').length,cur:q('.lmap .lvl.cur').length,place:window.TRIP&&window.TRIP.at(window.OREN.today()).n};});
  ok('#1021 the level map has one trip node: a big (44+ px) round-ish button for screen readers, named, inside the map, touching no other node, no new <button> and no new home door',m0.n===1&&m0.role==='button'&&m0.tab===0&&/^טיול השבוע/.test(m0.label||'')&&m0.w>=44&&m0.h>=44&&m0.inside&&m0.hit===0&&m0.btns===0&&m0.doors===0&&m0.cur===1,JSON.stringify(m0));
  ok('#1021 the trip node says this week\'s place for screen readers',!!m0.place&&(m0.label||'').includes(String(m0.place).replace(/[֑-ׇ]/g,'')),JSON.stringify(m0));
  await L.shot(p,{path:L.SHOTDIR+`/trip-${L.variant}-map.png`});
  // tap it: the trip opens (intro, 3 fact cards, the game); every screen has a back control, a voice line and no picture files
  await p.evaluate(()=>{const O=window.OREN;window.__said=[];const s0=O.say;O.say=(t,...r)=>{window.__said.push(String(t));return s0.call(O,t,...r);};});
  await p.locator('#sHome .lmap .ltrip').click({timeout:5000});await sleep(500);
  const scr=()=>p.evaluate(()=>{const e=document.getElementById('btnBack'),r=e&&e.getBoundingClientRect(),t=r&&r.width?document.elementFromPoint(r.x+r.width/2,r.y+r.height/2):null;
    return {home:!document.querySelector('#sHome').hidden,tal:!document.querySelector('#sTal').hidden,back:!!t&&(t===e||e.contains(t)),say:window.OREN.sayNow||'',imgs:document.querySelectorAll('#sTal img,#sTal [style*="url("]').length,
      txt:(document.querySelector('#sTal').textContent||'').replace(/\s+/g,' ').trim(),sent:(document.querySelector('#sTal .sent')||{}).textContent||'',next:!!document.querySelector('#sTal .tr-next')};});
  const seen=[];for(let i=0;i<5;i++){const c=await scr();seen.push(c);await L.shot(p,{path:L.SHOTDIR+`/trip-${L.variant}-${i}.png`});if(!c.next)break;
    await p.locator('#sTal .tr-next').click();await sleep(450);}
  const place=await p.evaluate(()=>window.TRIP.at(window.OREN.today()));
  ok('#1021 a tap on the node leaves home and opens the trip: an intro with the place name, then 3 fact cards, each with a continue button',seen.length===5&&seen.slice(0,4).every(c=>!c.home&&c.tal&&c.next)&&seen[0].txt.includes(place.n)&&!seen[4].next&&seen[4].tal,JSON.stringify(seen.map(c=>c.txt.slice(0,40))));
  ok('#1021 every trip screen has a visible back control, says its line (voice) and shows no picture file (original inline art only)',seen.length>=5&&seen.every(c=>c.back&&/[א-ת]/.test(c.say)&&c.imgs===0),JSON.stringify(seen.map(c=>[c.back,c.say.slice(0,12),c.imgs])));
  ok('#1021 the 3 fact cards show and say the 3 checked facts of this week\'s place, in order',seen.slice(1,4).every((c,i)=>c.say.replace(/\s+/g,' ').includes(place.facts[i].t.replace(/\s+/g,' '))&&c.sent.length>0),JSON.stringify(seen.slice(1,4).map(c=>c.say.slice(0,30))));
  const said=await p.evaluate(()=>window.__said);ok('#1021 the facts are spoken aloud (each fact card says its fact)',place.facts.every(f=>said.some(x=>x.replace(/\s+/g,' ').includes(f.t.replace(/\s+/g,' ')))),JSON.stringify(said.map(x=>x.slice(0,20))));
  // the game: the quiz engine, 3 questions made from the 3 facts; right answers; the result card; back to home
  await sleep(300);const g0=await p.evaluate(()=>{const q=window.__quiz;return {n:q&&q.keys.length,wrap:!!document.querySelector('#sTal .tq'),opts:document.querySelectorAll('#sTal .chb').length,q:(document.querySelector('#sTal .qq,#sTal .tqc')||{}).textContent};});
  ok('#1021 the game is the quiz engine with 3 questions of 3 answers each, one per fact',g0.n===3&&g0.wrap&&g0.opts===3&&place.facts.some(f=>(g0.q||'').includes(f.q)),JSON.stringify(g0));
  const gs=await p.evaluate(async()=>{const out=[];for(let k=0;k<3;k++){const q=window.__quiz,w=q.wrap;out.push((w.querySelector('.qq')||{}).textContent||'');w.querySelectorAll('.chs button')[q.ans].click();await new Promise(r=>setTimeout(r,1300));}return out;});
  ok('#1021 the 3 questions are the 3 facts\' questions (each answered right)',place.facts.every(f=>gs.some(x=>x&&x.includes(f.q)))&&gs.length===3,JSON.stringify(gs));
  await sleep(500);const fin=await p.evaluate(()=>({tl:window.TAL.S().tl.trip,res:!!document.querySelector('#sTal .result,#sTal .rescard,#sTal .tres,#ov:not([hidden])')||/כָּל הַכָּבוֹד|כל הכבוד|⭐/.test(document.querySelector('#sTal').textContent+document.querySelector('#ov').textContent)}));
  ok('#1021 the finished game ends on the result card and counts as played',!!fin.tl&&fin.tl.s>=1&&fin.res,JSON.stringify(fin));
  await p.evaluate(()=>{document.querySelector('#ov').hidden=true;});await home();await sleep(300);
  // pregen: the facts, questions and answers are in the voice lists
  const pg=await p.evaluate(()=>{const L=window.TAL.choiceList(),sp=window.TAL.spk;return window.TRIP.PLACES.flatMap(x=>[x.hi,...x.facts.flatMap(f=>[f.t,f.q,f.a,...f.ds])]).filter(t=>!L.includes(sp(t))&&!L.includes(sp(t)+'.'));});
  ok('#1021 every sentence, question and answer of the trip is in the pregen voice list',pg.length===0,pg.slice(0,3).join('|'));
  ok('#1021 back from the trip comes home to the level map',await p.evaluate(async()=>{const O=window.OREN;window.TRIP.open(O.showMap);await new Promise(r=>setTimeout(r,300));document.getElementById('btnBack').click();await new Promise(r=>setTimeout(r,500));return !document.querySelector('#sHome').hidden&&!!document.querySelector('#sHome .lmap .ltrip');}));}
 // --- #677 an old save (made before the map: the story chapter + today's path half done) keeps its progress ---
 {const sv=await p.evaluate(()=>{const O=window.OREN,T=window.TAL;T.S().set.offW={};const ids=T.dailyPool().filter(x=>!/^(en-|read-pw)/.test(x)).slice(0,3);
    O.persist();const s=JSON.parse(localStorage.getItem('oren4-v1'));s.mix={c:5,s:3};s.daily={d:O.today(),t:ids,done:[1,1,0],claimed:0,ch:'plan',cr:[]};delete s.dom;return s;});
  const ctx2=await b.newContext(L.VIEWPORT);await L.fixedClock(ctx2);/* #5547 one pinned day: a run that crosses 00:00 must not start a new day on a reload */await ctx2.addInitScript(s=>{window.__fast=true;window.__noFamily=true;window.__moments=false;if(!sessionStorage.getItem('fx')){sessionStorage.setItem('fx',1);localStorage.clear();localStorage.setItem('oren4-v1',JSON.stringify(s));}},sv);
  const p2=await ctx2.newPage();p2.on('pageerror',e=>errs.push('old save: '+e.message));await p2.goto(L.URL);await L.noCoach(p2);
  await p2.evaluate(()=>{const F=window.FRIEND,f=F.stepStart;F.stepStart=i=>{window.__st=i;return f(i);};window.OREN.showMap();});await sleep(400);
  const o1=await p2.evaluate(()=>{const q=s=>document.querySelectorAll('#sHome '+s);const d=window.TAL.S().daily;return {mix:window.OREN.save.mix,done:d.done,map:q('.lmap').length,played:[...q('.lmap .lvl.done')].map(x=>x.dataset.ch).reverse().join(),cur:(q('.lmap .lvl.cur')[0]||{dataset:{}}).dataset.ch,big:q('.bigbtn.huge').length};});
  ok('#677 old save: the map shows its story progress (chapters 3 and 4 played, the 5th glowing) and today\'s path keeps its done missions',o1.map===1&&o1.played==='3,4'&&o1.cur==='5'&&o1.big===1&&o1.mix.c===5&&o1.mix.s===3&&o1.done.join()==='1,1,0',JSON.stringify(o1));
  await p2.locator('#sHome .bigbtn.huge').click({force:true});await sleep(400);
  const o2=await p2.evaluate(()=>({st:window.__st,home:!document.querySelector('#sHome').hidden,done:window.TAL.S().daily.done,mix:window.OREN.save.mix}));
  ok('#677 old save: play goes on with the next open mission of the path (no reset)',o2.st===2&&!o2.home&&o2.done.join()==='1,1,0'&&o2.mix.c===5,JSON.stringify(o2));
  await ctx2.close();}
 // --- something else (#677: one tap from the map) ---
 await p.evaluate(()=>{const T=window.TAL;delete T.S().daily;T.S().set.offW={};});await home();await sleep(200);
 await p.evaluate(()=>{window.TAL.dailyEnsure().f2=1;});/* #1019: the first tap of the day is two big pictures (choices.test.js); this checks the list */
 await p.locator('#sHome .dmore').click();await sleep(300);
 const o=await p.evaluate(()=>({names:[...document.querySelectorAll('#sTal .dall .dcard b')].map(x=>x.textContent)}));
 const exp=await p.evaluate(()=>{const T=window.TAL;return new Set(T.GROUPS.filter(g=>g.ids.some(id=>T.dailyPool().some(a=>T.ACT[a].b.id===id))).map(g=>g.id==='calm'?'create':g.id)).size+3;});/* #1002: math + together + the arcade; the calm door sits inside the create tile */
 ok('something else: math, the doors with something in them + together + the arcade (no building list, #1002)',o.names.length===exp&&o.names.length<=6&&!o.names.some(n=>/מַעְבָּדָה|אָמָּנוּת/.test(n))&&o.names.some(n=>n.includes('אַבָּא')),JSON.stringify(o.names));
 {/* #1528 (PR #750): no round doors on the something-else screen, a back arrow, and a sub-group screen says the same generic sentence (the group name is its title) */
  const top=await p.evaluate(()=>({doors:document.querySelectorAll('#sTal .door,#sTal .doors2').length,back:getComputedStyle(document.querySelector('#btnBack')).visibility!=='hidden',sub:(document.querySelector('#sTal .sub')||{}).textContent}));
  const gt=p.locator('#sTal .dall .dcard',{hasText:'יוֹצְרִים'});let sg={n:-1};
  if(await gt.count()){await gt.first().click();await sleep(300);sg=await p.evaluate(()=>({n:document.querySelectorAll('#sTal .door,#sTal .doors2').length,h1:(document.querySelector('#sTal .whead h1')||{}).textContent,sub:(document.querySelector('#sTal .sub')||{}).textContent,back:getComputedStyle(document.querySelector('#btnBack')).visibility!=='hidden'}));await p.evaluate(()=>window.TAL.otherDay());await sleep(300);}
  ok('#1528 something else: no round doors, a back arrow, and the sub-group screen says the same generic sentence under the group name',top.doors===0&&top.back&&sg.n===0&&sg.back&&sg.sub===top.sub&&/יוֹצְרִים/.test(sg.h1),JSON.stringify({top,sg}));}
 await p.locator('#sTal .dall .dcard',{hasText:'אַבָּא'}).click();await sleep(300);
 const d3=await p.evaluate(()=>{const d=window.TAL.S().daily;return {t:d.t,ch:d.ch,lead:window.TAL.TOG.find(a=>'tog:'+a.k===d.t[0]).lead};});
 ok('"together" from something else: a kid-led together step + 2 surprises + the English scene (#424)',d3.ch==='tog'&&/^tog:/.test(d3.t[0])&&d3.lead===1&&d3.t.length===4&&d3.t[3]==='en-day',JSON.stringify(d3));
 // --- together screen (#657: the pick opens it at once) ---
 ok('#657 something else: a pick opens that topic at once (the together screen, no home stop)',await p.locator('#sTal .tspec').count()===1&&await p.locator('#sHome').isHidden());
 const ts=await p.evaluate(()=>({kid:document.querySelector('#sTal .tspec .lsent').textContent,par:document.querySelector('#sTal .tpar').textContent,btn:[...document.querySelectorAll('#sTal .tspec .bigbtn')].map(b=>b.textContent)}));
 ok('together screen: kid text with nikud, parent line without nikud, one "we finished" button',/[ְ-ּ]/.test(ts.kid)&&ts.par.startsWith('להורה:')&&!/[ְ-ּ]/.test(ts.par)&&ts.btn.length===1&&ts.btn[0].includes('סִיַּמְנוּ'),JSON.stringify(ts));
 await p.locator('#sTal .tspec .bigbtn').click();await sleep(300);ok('finishing returns home with the step done',await p.evaluate(()=>window.TAL.S().daily.done[0]===1&&!document.querySelector('#sHome').hidden));
 // --- #657 something else: text + voice, pick -> open, close -> the pick is first on the path ---
 await home();await sleep(200);
 await p.evaluate(()=>window.TAL.otherDay());await sleep(300);
 const say=await p.evaluate(()=>{const t=(document.querySelector('#sTal .sub')||{}).textContent||'';return {t,nik:/[\u05B0-\u05BC]/.test(t),voice:String(window.OREN.sayNow||'').length>0};});
 ok('#657 the something-else screen says what happens (text + voice, nikud)',/מַתְחִילִים/.test(say.t)&&say.nik&&say.voice,JSON.stringify(say));
 const t0=await p.evaluate(()=>window.TAL.S().daily.t.length);
 await p.locator('#sTal .dall .dcard').nth(0).click();await sleep(400);
 const op=await p.evaluate(()=>{const d=window.TAL.S().daily,i=d.done.findIndex(x=>!x);return {home:!document.querySelector("#sHome").hidden,len:d.t.length,first:d.t[i]};});
 ok('#657 pick -> that topic is open at once (not home), its mission is the first open one',!op.home&&op.len>t0&&!!op.first,JSON.stringify(op));
 // #1506 (PR #750) the math tile: its pick puts the math step first among the open steps
 await home();await sleep(200);await p.evaluate(()=>{window.TAL.S().daily.t=['math'];window.TAL.S().daily.done=[0];});await p.evaluate(()=>window.TAL.otherDay());await sleep(300);
 const mt=p.locator('#sTal .dall .dcard',{hasText:'מַסַּע הַחֶשְׁבּוֹן'});
 ok('#1506 something else: the math tile is there',await mt.count()===1);{const m0=await p.evaluate(()=>window.TAL.S().daily.t.length);await mt.click();await sleep(400);
  const mo=await p.evaluate(()=>{const d=window.TAL.S().daily,i=d.done.findIndex(x=>!x);return {home:!document.querySelector('#sHome').hidden,len:d.t.length,first:d.t[i]};});
  ok('#1506 something else: the math tile opens a math step at once (not home)',!mo.home&&mo.first==='math'&&mo.len>=m0,JSON.stringify(mo));}
 await home();await sleep(300);
 const cl=await p.evaluate(()=>{const d=window.TAL.S().daily,i=d.done.findIndex(x=>!x);return {home:!document.querySelector('#sHome').hidden,first:d.t[i]};});
 ok('#657 pick -> close -> it stays the first mission of the path',cl.home&&cl.first===op.first,JSON.stringify({cl,op}));
 // --- parent: "I have time now" ---
 await L.parentLogin(p,()=>p.evaluate(()=>window.TAL_parentGate()),'.pchoice .ucard.tog');   /* #1736 wait for the screen, not a fixed sleep */
 await p.locator('.pchoice .ucard.tog').click();await sleep(200);
 const chips=await p.locator('#ov .togp .pchip').count();ok('parent sees ~10 joint activities + surprise',chips>=11,String(chips));
 const nx0=await p.evaluate(()=>window.TAL.S().daily.done.findIndex(x=>!x));
 await p.locator('#ov .togp .pchip',{hasText:'דו-קרב'}).click();await sleep(300);
 const d4=await p.evaluate(()=>{const d=window.TAL.S().daily;const nx=d.done.findIndex(x=>!x);return {next:d.t[nx],nx,home:!document.querySelector('#sHome').hidden,big:!!document.querySelector('#sHome .bigbtn.huge')};});
 ok('"I have time now" inserts 🤝 as the NEXT step and returns home',d4.next==='tog:duel'&&d4.nx===nx0&&d4.home&&d4.big,JSON.stringify(d4));
 // --- kid-initiated: after the path the friend suggests time together ---
 await p.evaluate(()=>{const d=window.TAL.S().daily;d.t=d.t.filter(x=>!/^tog:/.test(x));d.done=d.t.map(()=>1);d.claimed=0;d.sg=0;window.OREN.showMap();});await sleep(200);
 ok('end of path: the story ending, no prize',await p.locator('#sHome .bigbtn.huge',{hasText:'סוֹף הַסִּפּוּר'}).count()===1&&!/פְּרָס/.test(await p.textContent('#sHome')));
 const g0=await p.evaluate(()=>{window.OREN.save.gems=0;return 0;});/* #391: no gems, so no ship choice before the friend's suggestion */
 await p.locator('#sHome .bigbtn.huge').click({force:true});await sleep(300);
 ok('story finale, no gems',await p.locator('#ov .qwin').count()===1&&await p.locator('#ov .gain').count()===0&&await p.evaluate(g=>(window.OREN.save.gems|0)===g,g0));
 await p.locator('#ov .bigbtn').click();await sleep(300);
 ok('the friend suggests playing with a parent',(await p.textContent('#ov')).includes('רוֹצֶה לְשַׂחֵק עִם אַבָּא אוֹ אִמָּא'));
 await p.locator('#ov .bigbtn',{hasText:'זְמַן'}).click();await sleep(300);
 const d5=await p.evaluate(()=>{const T=window.TAL,d=T.S().daily;const nx=d.done.findIndex(x=>!x);const a=T.TOG.find(x=>'tog:'+x.k===d.t[nx]);return {id:d.t[nx],lead:a&&a.lead,go:!!document.querySelector('#sHome .bigbtn.huge')};});
 ok('yes adds a kid-led 🤝 step',/^tog:/.test(d5.id||'')&&d5.lead===1&&d5.go,JSON.stringify(d5));
 await p.evaluate(()=>{const d=window.TAL.S().daily;d.done=d.t.map(()=>1);window.OREN.showMap();});await sleep(200);
 await p.locator('#sHome .bigbtn.huge').click({force:true}).catch(()=>{});await sleep(200);ok('suggestion only once a day',!(await p.evaluate(()=>!!document.querySelector('#ov')&&!document.querySelector('#ov').hidden&&document.querySelector('#ov').textContent.includes('רוֹצֶה לְשַׂחֵק'))));
 await p.evaluate(()=>{document.querySelector('#ov').hidden=true;const d=window.TAL.S().daily;d.done=d.t.map(()=>1);window.OREN.showMap();});/* #677 that tap was play: it started the next path; put it aside */
 // --- real-world missions ---
 const r1=await p.evaluate(()=>{const O=window.OREN,T=window.TAL,d=T.S().daily;d.ch=d.ch||'plan';/* #634 home opened the next choice: play on in a path */d.t.push('math');d.done.push(0);const nx=d.t.length-1;
   const w=O.WORLDS.find(x=>x.id==='add');w.levels.forEach(l=>O.save.s[l.id]=2);O.emit('levelDone',w.levels[w.levels.length-1],2);return {nx,t:d.t.slice(),done:d.done.slice()};});
 {const nx=r1.done.findIndex(x=>!x);ok('finishing a math world adds its real-world mission as the next step',r1.done[r1.nx]===1&&r1.t[nx]==='rw:add',JSON.stringify(r1));}
 const r2=await p.evaluate(()=>{const T=window.TAL,b=T.BUILD.find(x=>x.id==='think');b.acts.forEach(a=>T.record(a.id,2));return T.S().daily.t.filter(x=>x==='rw:think').length;});
 ok('finishing a city building adds its mission (once)',r2===1);
 await p.evaluate(()=>{const T=window.TAL,b=T.BUILD.find(x=>x.id==='think');T.record(b.acts[0].id,3);});
 ok('no duplicate mission later',await p.evaluate(()=>window.TAL.S().daily.t.filter(x=>x==='rw:think').length===1));
 await p.evaluate(()=>{const d=window.TAL.S().daily;window.TAL_step(d.t.indexOf('rw:add'));});await sleep(300);
 const rw=await p.evaluate(()=>({t:document.querySelector('#sTal .tspec .lsent').textContent,b:document.querySelector('#sTal .tspec .bigbtn').textContent}));
 ok('mission screen: kid text + "I finished" (honor system)',rw.t.includes('מַזְלְגוֹת')&&rw.b.includes('סִיַּמְתִּי'),JSON.stringify(rw));
 await p.locator('#sTal .tspec .bigbtn').click();await sleep(200);ok('mission marked done',await p.evaluate(()=>{const d=window.TAL.S().daily;return d.done[d.t.indexOf('rw:add')]===1;}));
 ok('a mission before the choice waits for the path',await p.evaluate(()=>{const T=window.TAL,O=window.OREN;delete T.S().daily;const d=T.dailyEnsure();
   const w=O.WORLDS.find(x=>x.id==='sub');w.levels.forEach(l=>O.save.s[l.id]=2);O.emit('levelDone',w.levels[0],2);const wait=d.t.length===0&&d.cr.includes('rw:sub');T.chooseDay('math');return wait&&T.S().daily.t.includes('rw:sub');}));
 // --- #278 polish: parent missions go through vary(); the "continue" card stays the first step; the parent template's variety history counts math slots ---
 ok('#278 several parent real-world missions never sit side by side; the continue step stays first',await p.evaluate(()=>{const T=window.TAL;let bad=[];
   for(let i=0;i<15;i++){delete T.S().daily;const d=T.dailyEnsure();d.cr=['rw:add','rw:sub','rw:think'];T.chooseDay('math');const t=T.S().daily.t;
     t.forEach((x,j)=>{if(j>1&&[x,t[j-1],t[j-2]].every(y=>/^rw:/.test(y)))bad.push('3 rw in a row: '+t.join());});
     d.cr.length&&bad.push('cr not emptied');['rw:add','rw:sub','rw:think'].forEach(x=>{if(!t.includes(x))bad.push('lost '+x);});}
   for(let i=0;i<15;i++){delete T.S().daily;T.chooseDay('readg','story-3');const t=T.S().daily.t;if(t[0]!=='story-3')bad.push('first moved: '+t.join());}
   return bad.length?bad.slice(0,3).join(' | '):true;}));
 ok('#278 template plan: math slots count in the variety history (no 3rd same-topic math in a row)',await p.evaluate(()=>{const T=window.TAL;let bad=0;
   for(let i=0;i<30;i++){T.S().set.plan=['math','math','any'];delete T.S().daily;const t=T.dailyEnsure().t;if(t[2]!=='math'&&T.fits(['math','math'],t[2])===false)bad++;}delete T.S().set.plan;delete T.S().daily;return bad===0;}));
 // --- fewer rewards ---
 await p.evaluate(()=>{window.__toasts=0;new MutationObserver(m=>m.forEach(r=>r.addedNodes.forEach(n=>{if(n.classList&&n.classList.contains('toast'))window.__toasts++;}))).observe(document.body,{childList:true});window.OREN.showMap();});await sleep(4800);
 ok('#426 no badges earned, no toast',await p.evaluate(()=>window.__toasts===0&&!Object.keys(window.TAL.S().bdg||{}).length));
 await p.evaluate(()=>window.TAL_arcade(window.OREN.showMap));await sleep(200);
 ok('arcade has no tickets or prize shop',await p.locator('.prize,.tkbig').count()===0&&await p.evaluate(()=>window.__arc.state().tickets===undefined));
 // --- #424 one short English scene per daily path (5 cards, letters and sounds first), at most one a day unless the kid picks English himself ---
 {const en=await p.evaluate(()=>{const T=window.TAL,O=window.OREN,isEn=x=>T.ACT[x]&&T.ACT[x].b.id==='eng',r={};document.querySelector('#ov').hidden=true;delete T.S().set.plan;
    const day=dm=>{delete T.S().daily;T.chooseDay(dm);return T.S().daily.t.slice();};
    for(const dm of ['math','explore','readg','create']){const t=day(dm);r[dm]={sc:t.filter(x=>x==='en-day').length,en:t.filter(isEn).length};}
    const t1=T.S().daily.t.slice();T.chooseDay('math');const t2=T.S().daily.t;r.again={sc:t2.filter(x=>x==='en-day').length,en:t2.filter(isEn).length};
    T.dailyEnsure();r.kept=T.S().daily.t.includes('en-day');
    const own=day('b:eng');r.own={sc:own.filter(x=>x==='en-day').length,en:own.filter(isEn).length};
    T.S().set.hide.eng=1;const off=day('math');r.off=off.filter(isEn).length;delete T.S().set.hide.eng;
    r.name=T.ACT['en-day']&&T.ACT['en-day'].name;r.inBuilding=T.BUILD.find(b=>b.id==='eng').acts.some(a=>a.id==='en-day');r.inPool=T.dailyPool().includes('en-day');
    r.pregen=new Set(T.choiceList()).has(T.spk(r.name||''));return r;});
  const dms=['math','explore','readg','create'];
  ok('#424 every daily path has exactly one English step: the short English scene',dms.every(k=>en[k].sc===1&&en[k].en===1),JSON.stringify(en));
  ok('#424 a second path the same day adds no second English',en.again.sc===1&&en.again.en===1&&en.kept,JSON.stringify(en.again));
  ok('#424 when the kid picks English himself, his choice is the English (no extra scene)',en.own.sc===0&&en.own.en>=1,JSON.stringify(en.own));
  ok('#424 English off for the kid: no English scene',en.off===0,String(en.off));
  ok('#424 the scene is not a card in the English building, not a random pick; name with nikud, in pregen',!en.inBuilding&&!en.inPool&&/[ְ-ּ]/.test(en.name||'')&&en.pregen,JSON.stringify(en));
  // #1405 the noEn rule also holds for a replaced step (dailyEnsure) and for the parent's carried-over missions (d.cr)
  {const e2=await p.evaluate(()=>{const T=window.TAL,O=window.OREN,isEn=x=>T.ACT[x]&&T.ACT[x].b.id==='eng',r={},av={},set=T.S().set,off0=set.offA;Object.keys(T.ACT).filter(isEn).forEach(k=>{av[k]=T.ACT[k].avail;T.ACT[k].avail=()=>true;});
    /* every non-English mission is switched off but the one that gets replaced, so English is the ONLY possible replacement: without the rule the path would get a second English step */
    const non=T.dailyPool().filter(x=>!isEn(x)),y=non.find(x=>!(T.ACT[x].inPath&&T.ACT[x].inPath()));set.offA={};non.forEach(x=>{set.offA[x]=1;});
    r.pre=T.dailyPool().filter(isEn).length>1&&!T.dailyPool().includes(y);
    T.S().daily={d:O.today(),t:['math','eng-abc',y],done:[0,0,0],claimed:0,ch:'plan',cr:[]};
    r.t=T.dailyEnsure().t.slice();r.en=r.t.filter(isEn).length;set.offA=off0||{};
    delete T.S().daily;T.chooseDay('math');T.S().daily.cr=['eng-abc'];T.chooseDay('math');r.cr=T.S().daily.t.filter(isEn).length;
    Object.keys(av).forEach(k=>{T.ACT[k].avail=av[k];});return r;});
   ok('#1405 a replaced step is never a second English step (English is the only candidate)',e2.pre&&e2.en===1,JSON.stringify(e2));
   ok('#1405 an English id in the carried-over missions (cr) does not make a second English step',e2.cr<=1,JSON.stringify(e2));}
  // play the scene from the path: 5 cards, letters and sounds before words, then the step is done
  await p.evaluate(()=>{const T=window.TAL,O=window.OREN,E=window.ENGLISH2,s=O.save,d=E.day();s.en2={};E.LEVELS[1].units[0].items.forEach(k=>{E.st(s).i[k]=[2,d+3];});s.coach=Object.assign({},s.coach);
    if(window.LESSONS)window.LESSONS.mark('eng-abc',1);delete T.S().daily;T.chooseDay('math');O.showMap();window.TAL_step(T.S().daily.t.indexOf('en-day'));});await sleep(300);
  if(!(await p.locator('#sLearn').isHidden().catch(()=>true)))await L.doLesson(p);
  const sc=await p.evaluate(()=>{const st=window.__e2&&window.__e2.steps||[];const isL=x=>x.t==='teach'?x.c.kind==='letter':/^[ncs]:/.test(x.s.k);const k=st.map(isL);return {n:st.length,k,f:k.indexOf(false)};});
  ok('#424 the scene: 5 cards, letters and sounds first, then words',sc.n===5&&sc.k[0]===true&&(sc.f<0||sc.k.slice(sc.f).every(x=>!x))&&sc.f>0,JSON.stringify(sc));
  for(let k=0;k<40&&await p.evaluate(()=>document.querySelector('#ov').hidden);k++){await p.evaluate(()=>{const q=window.__quiz,c=q&&q.wrap.querySelector('.chs');const b=c&&c.children[window.__e2.step.t==='q'?q.ans:0];if(b&&!b.disabled)b.click();});await sleep(120);}
  ok('#424 finishing the scene marks the path step done',await p.evaluate(()=>{const d=window.TAL.S().daily;return d.done[d.t.indexOf('en-day')]===1&&((window.TAL.S().tl['en-day']||{}).n|0)>0;}));
  await p.evaluate(()=>{document.querySelector('#ov').hidden=true;window.OREN.showMap();});}
 // --- template and "no missions" still work ---
 ok('parent template builds the path (the map and play as usual)',await p.evaluate(()=>{const T=window.TAL;T.S().set.plan=['math','any'];delete T.S().daily;window.OREN.showMap();const r=!!document.querySelector('#sHome .lmap .lvl.cur')&&T.S().daily.ch==='plan'&&T.S().daily.t.length===2;delete T.S().set.plan;return r;}));
 ok('"no daily missions" shows the doors, no level map and no play',await p.evaluate(()=>{const T=window.TAL;T.S().set.noDaily=1;window.OREN.showMap();const r=!document.querySelector('#sHome .lmap')&&!document.querySelector('#sHome .bigbtn.huge')&&!!document.querySelector('#sHome .doors2');T.S().set.noDaily=0;return r;}));
 // --- family merge of the new keys ---
 const m=await p.evaluate(()=>{const O=window.OREN,s=O.save;s.dom={math:5,explore:9};s.rw={add:1};s.coach=Object.assign({},s.coach,{tour:0});
   O.mergeIn({v:4,t:1,dom:{math:7,calm:3},rw:{lab:1},coach:{tour:1}});return {dom:s.dom,rw:s.rw,tour:s.coach.tour};});
 ok('family merge: domains (newest day), missions (union), tour seen (union)',m.dom.math===7&&m.dom.explore===9&&m.dom.calm===3&&m.rw.add===1&&m.rw.lab===1&&m.tour===1,JSON.stringify(m));
 // --- #391 the ship: one place on home that grows by one piece per daily path; the day's gems buy one addition ---
 {const fs=require('fs'),path=require('path');
  const doc=fs.readFileSync(path.join(__dirname,'..','docs','story-mixer.md'),'utf8');
  const script=[...doc.matchAll(/^\| \d+\.\d+ \|.*\| ([^|(]+?) \([^|]*\) \|$/gm)].map(x=>x[1].trim());
  // #2942: the game text (story.js) and the story script (doc) must not drift apart: every open/close sentence of the doc table is in story.js
  {const js=fs.readFileSync(path.join(__dirname,'..','story.js'),'utf8');
   const miss=[...doc.matchAll(/^\| (\d+\.\d+) \| ([^|]+?) \| ([^|]+?) \| \w+ \|/gm)].filter(x=>!js.includes(x[2])||!js.includes(x[3])).map(x=>x[1]);
   ok('story script = story.js text (no drift)',miss.length===0,'differ: '+miss.join(','));}
  const sp=await p.evaluate(()=>({n:window.SHIP.PIECES.length,names:window.SHIP.PIECES.map(x=>x.n)}));
  ok('ship: 60 pieces in the order of the story script',script.length===60&&sp.n===60&&script.every((x,i)=>x===sp.names[i]),JSON.stringify(sp.names.slice(0,3))+' vs '+JSON.stringify(script.slice(0,3)));
  // old saves: no ship key, or a broken one -> an empty place, no crash
  const old=await p.evaluate(()=>{const O=window.OREN,r=[];for(const v of [undefined,'x',{n:'a',x:5},null]){if(v===undefined)delete O.save.ship;else O.save.ship=v;O.showMap();
    const el=document.querySelector('#sHome .hship');r.push(!!el&&el.querySelectorAll('.shp').length===0&&el.querySelectorAll('.shx').length===0);}return r;});
  ok('ship: an old or broken save shows an empty place on home',old.every(Boolean),JSON.stringify(old));
  // the end of a daily path adds the next piece (once a day), shown on the finale card
  const fin=async(gems)=>{await p.evaluate(g=>{const T=window.TAL,O=window.OREN;delete T.S().daily;T.chooseDay('math');const d=T.S().daily;d.done=d.t.map(()=>1);d.sg=1;O.save.gems=g;document.querySelector('#ov').hidden=true;O.showMap();},gems);await sleep(150);
    await p.locator('#sHome .bigbtn.huge',{hasText:'סוֹף הַסִּפּוּר'}).click({force:true});await sleep(250);};
  await p.evaluate(()=>{delete window.OREN.save.ship;});await fin(0);
  const f1=await p.evaluate(()=>({n:window.SHIP.get().n,card:document.querySelector('#ov .qwin').textContent,pic:!!document.querySelector('#ov .qwin .hship'),gems:window.OREN.save.gems|0}));
  ok('ship: the end of the path adds the first piece, named on the finale card',f1.n===1&&f1.card.includes('קֶרֶשׁ תַּחְתּוֹן')&&f1.pic&&f1.gems===0,JSON.stringify(f1));
  await p.locator('#ov .bigbtn').click();await sleep(250);
  ok('ship: no gems -> no choice, straight home with the piece on the ship',await p.evaluate(()=>document.querySelector('#ov').hidden&&!document.querySelector('#sHome').hidden&&document.querySelectorAll('#sHome .hship .shp').length===1));
  await fin(0);ok('ship: one piece per day only',await p.evaluate(()=>window.SHIP.get().n===1));await p.evaluate(()=>{document.querySelector('#ov').hidden=true;});
  // the next day: the next piece of the script, and the day's gems are spent with ONE tap on 1 of 2-3 additions
  await p.evaluate(()=>{window.OREN.save.ship.d='2000-01-01';});await fin(25);
  const f2=await p.evaluate(()=>({n:window.SHIP.get().n,card:document.querySelector('#ov .qwin').textContent}));
  ok('ship: the next day adds the next piece of the script',f2.n===2&&f2.card.includes('קֶרֶשׁ צַד'),JSON.stringify(f2));
  await p.locator('#ov .bigbtn').click();await sleep(250);
  const pk=await p.evaluate(()=>({btn:document.querySelectorAll('#ov .shpick .bigbtn').length,other:document.querySelectorAll('#ov .bigbtn:not(.shpick .bigbtn),#ov input,#ov select,#ov textarea').length,title:(document.querySelector('#ov h2')||{}).textContent}));
  ok('ship: gems -> one choice of 2-3 additions, nothing else on the card (no typing, no menu)',pk.btn>=2&&pk.btn<=3&&pk.other===0&&/[ְ-ּ]/.test(pk.title||''),JSON.stringify(pk));
  const pick=await p.evaluate(()=>document.querySelector('#ov .shpick .bigbtn').dataset.id);
  await p.locator('#ov .shpick .bigbtn').first().click();await sleep(250);
  await p.locator('#ov .bigbtn:not(.shundo)').click();await sleep(250);/* #3189 the bought addition shows with one undo, then 'go on' */
  const f3=await p.evaluate(()=>({x:window.SHIP.get().x,gems:window.OREN.save.gems|0,cost:window.SHIP.COST,home:!document.querySelector('#sHome').hidden&&document.querySelector('#ov').hidden,shown:document.querySelectorAll('#sHome .hship .shx').length}));
  ok('ship: one tap buys the addition with gems and it shows on the ship at home',f3.x.length===1&&f3.x[0]===pick&&f3.gems===25-f3.cost&&f3.cost>0&&f3.home&&f3.shown===1,JSON.stringify(f3));
  // kid text: nikud, every new sentence in the pregen list
  const kt=await p.evaluate(()=>{const S=window.SHIP,L=new Set(window.TAL.choiceList()),sp=window.TAL.spk;const all=S.says();return {n:all.length,miss:all.filter(x=>!L.has(sp(x))),nonik:all.filter(x=>!/[ְ-ּ]/.test(x))};});
  ok('ship: kid text has nikud and every sentence is in the pregen list',kt.n>=60&&!kt.miss.length&&!kt.nonik.length,JSON.stringify(kt).slice(0,300));
  // saved and restored: a fresh page with this save shows the same ship; family merge keeps the newest
  const saved=await p.evaluate(()=>{window.OREN.persist();return localStorage.getItem('oren4-v1');});
  const ctx2=await b.newContext(L.VIEWPORT);await L.fixedClock(ctx2);/* #5547 one pinned day: a run that crosses 00:00 must not start a new day on a reload */await ctx2.addInitScript(s=>{try{if(!sessionStorage.getItem('k')){localStorage.clear();localStorage.setItem('oren4-v1',s);sessionStorage.setItem('k','1');}}catch(e){};window.__fast=true;window.__noFamily=true;window.__moments=false;/* the friend moments (#572) have their own tests */},saved);
  const p2=await ctx2.newPage();p2.on('pageerror',e=>errs.push(e.message));await p2.goto(L.URL);await p2.waitForFunction(()=>window.TAL&&window.TAL.S&&window.SHIP);await sleep(300);
  const rs=await p2.evaluate(()=>{window.OREN.showMap();return {s:window.SHIP.get(),shp:document.querySelectorAll('#sHome .hship .shp').length,shx:document.querySelectorAll('#sHome .hship .shx').length};});
  ok('ship: saved and restored on reload',rs.s.n===2&&rs.s.x.length===1&&rs.shp===2&&rs.shx===1,JSON.stringify(rs));await ctx2.close();
  const mg=await p.evaluate(()=>{const O=window.OREN;O.mergeIn({v:4,t:(+O.save.t||0)+1e6,ship:{n:5,x:['fish'],d:'2000-01-02'}});return window.SHIP.get().n;});
  ok('ship: family merge takes the newest save',mg===5,String(mg));}
 // --- #1009 my garden: every finished mission adds one seed / plant / small animal to the ship's place on home (one place, no new button) ---
 {await p.evaluate(()=>{const O=window.OREN;delete O.save.garden;delete O.save.ship;document.querySelector('#ov').hidden=true;window.__said=[];if(!window.__garSay){window.__garSay=1;const sy=O.say;O.say=(t,...a)=>{window.__said.push(String(t||''));return sy.call(O,t,...a);};}O.showMap();});await sleep(200);
  const G=()=>p.evaluate(()=>({n:window.GARDEN.get().n,gi:document.querySelectorAll('#sHome .hship .gi').length,ships:document.querySelectorAll('#sHome .hship').length,btns:document.querySelectorAll('#sHome button').length,out:document.querySelectorAll('#sHome .gi').length-document.querySelectorAll('#sHome .hship .gi').length}));
  // old or broken saves: an empty garden, no crash, the ship alone as before
  const gold=await p.evaluate(()=>{const O=window.OREN,r=[];for(const v of [undefined,'x',{n:'a',c:5,s:'q'},null,[1,2],{n:-4,c:[1,'a']},{n:'7',s:99}]){if(v===undefined)delete O.save.garden;else O.save.garden=v;O.showMap();const g=window.GARDEN.get();
    r.push(Array.isArray(g.c)&&g.s<=g.n&&g.n>=0&&document.querySelectorAll('#sHome .hship .gi').length===Math.min(g.n,8*3)&&document.querySelectorAll('#sHome .hship').length===1);}delete O.save.garden;return r;});
  ok('garden: an old or broken save is an empty (or cleaned) garden on home, no crash',gold.every(Boolean),JSON.stringify(gold));
  // a finished mission adds ONE item; a redraw or a second look adds nothing; each item is counted once
  await p.evaluate(()=>{const T=window.TAL,O=window.OREN;delete O.save.garden;delete T.S().daily;T.chooseDay('math');window.__d=T.S().daily;O.showMap();});await sleep(150);
  const g0=await G();
  ok('garden: before any finished mission the garden is empty and home has the one ship picture',g0.n===0&&g0.gi===0&&g0.ships===1,JSON.stringify(g0));
  await p.evaluate(()=>{window.__d.done[0]=1;window.OREN.showMap();});await sleep(150);const g1=await G();
  await p.evaluate(()=>{window.OREN.showMap();window.OREN.showMap();});await sleep(100);const g1b=await G();
  ok('garden: one finished mission = one item, shown on home; drawing home again adds nothing',g1.n===1&&g1.gi===1&&g1b.n===1&&g1b.gi===1,JSON.stringify([g1,g1b]));
  await p.evaluate(()=>{window.__d.done[1]=1;window.__d.done[2]=1;window.OREN.showMap();});await sleep(150);const g3=await G();
  ok('garden: two more finished missions = two more items',g3.n===3&&g3.gi===3,JSON.stringify(g3));
  ok('garden: ONE place: the garden is inside the ship picture, no second panel, no new button on home',g3.ships===1&&g3.out===0&&g3.btns===g0.btns,JSON.stringify([g0,g3]));
  // the day rolls over: yesterday's finished steps that home never showed are still counted, today's path starts again
  await p.evaluate(()=>{const T=window.TAL,d=T.S().daily;d.done[3]=1;d.d='2000-01-01';window.OREN.save.garden.d='2000-01-01';window.OREN.save.garden.c=window.OREN.save.garden.c.slice(0,3);/* the 4th step was finished before the day ended */T.dailyEnsure();});
  const roll=await p.evaluate(()=>window.GARDEN.get().n);
  ok('garden: a new day counts the old path\'s last finished step first',roll===4,String(roll));
  // put aside is not finished (review of #1445): done=2 (the kid's skip, the parent's 'skip now' and 'new day') adds nothing; played later (1) it counts once
  const sk=await p.evaluate(()=>{const T=window.TAL,O=window.OREN,n=()=>window.GARDEN.get().n;delete T.S().daily;T.chooseDay('math');O.showMap();const n0=n();
    T.newDay();O.showMap();const d=T.S().daily,put=d.done.filter(x=>x===2).length,n1=n();   /* the parent's new day on a path with nothing played */
    d.done[d.bs]=2;d.done[d.bs+1]=2;O.showMap();const n2=n();   /* skips on the new path */
    d.done[0]=1;O.showMap();O.showMap();const n3=n();delete T.S().daily;T.dailyEnsure();O.showMap();/* a fresh path again: nothing finished leaks into the checks below */return {n0,put,n1,n2,n3};});
  ok('garden: put-aside steps (done=2: a skip, the parent\'s new day) add nothing; one played later adds one',sk.put>=3&&sk.n1===sk.n0&&sk.n2===sk.n0&&sk.n3===sk.n0+1,JSON.stringify(sk));
  // tap an item: the friend says what it is (spoken + in the bubble)
  await p.evaluate(()=>{window.__said=[];window.OREN.showMap();});await sleep(200);
  const tp=await p.evaluate(()=>{const it=document.querySelector('#sHome .hship .gi[data-g="2"]'),r=it.getBoundingClientRect(),e=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);e.dispatchEvent(new MouseEvent('click',{bubbles:true}));
    return {want:window.GARDEN.say(2),bub:(document.querySelector('#sHome .hbub2')||{}).textContent,said:window.__said.join('|'),hit:!!(e.closest&&e.closest('.gi'))};});
  ok('garden: a tap on an item says what it is (name + how it came), in the bubble and aloud',tp.hit&&tp.bub===tp.want&&tp.said.includes(tp.want)&&tp.want.includes('פֶּרַח'),JSON.stringify(tp));
  // #1023 week journey: one goal per week ('find 5 animals'), a small path of 5 stones in the same strip, a missed week costs nothing
  const wk=await p.evaluate(()=>{const T=window.TAL,O=window.OREN,G=window.GARDEN,W=()=>document.querySelectorAll('#sHome .hship .gw circle'),F=()=>document.querySelectorAll('#sHome .hship .gw circle.on').length;
    delete T.S().daily;T.chooseDay('math');const d=T.S().daily,wn=G.weekNo(d.d),r={};
    // kinds 4,6,7,9,10 of the 11 are animals; item 4 = butterfly, 5 = mushroom (not an animal)
    O.save.garden={n:4,d:'',c:[],s:4,w:wn,a:0};O.showMap();r.stones=W().length;r.f0=F();r.btns=document.querySelectorAll('#sHome button').length;
    d.done[0]=1;O.showMap();r.f1=F();                                   /* item 4 = butterfly: one animal */
    d.done[1]=1;O.showMap();r.f1b=F();                                  /* item 5 = mushroom: not an animal, the path stays */
    O.save.garden.n=6;O.save.garden.s=6;O.save.garden.c=[];d.done.fill(0);d.done[0]=1;d.done[1]=1;O.showMap();r.f3=F();  /* items 6,7 = snail, ladybug */
    r.say=G.weekSay();                                                  /* the goal sentence with the count so far */
    // a missed week: last week's progress is gone silently; this week starts at 0, nothing shows a failure
    O.save.garden={n:9,d:d.d,c:[],s:9,w:wn-1,a:3};d.done.fill(0);d.done[0]=1;O.showMap();const g=O.save.garden;r.newWeek=g.w===wn&&g.a===1;r.f4=F();
    r.btnsNow=document.querySelectorAll('#sHome button').length;   /* #4025 the same count as before: the journey adds no button */
    r.txt=document.querySelector('#sHome .hship svg').querySelectorAll('text').length;
    // done: all 5 on, more animals do not run over
    O.save.garden={n:10,d:'',c:[],s:10,w:wn,a:5};O.showMap();r.f5=F();O.save.garden.n=10;d.done.fill(0);d.done[0]=1;O.save.garden.c=[];O.showMap();r.cap=O.save.garden.a;r.f6=F();r.done=G.weekSay();
    // old / broken week fields are cleaned
    O.save.garden={n:3,w:'x',a:-2,c:[],s:0};G.get();r.clean=O.save.garden.w===0&&O.save.garden.a===0;
    // #4051 the daily path is off and the saved count is from another week: stones and sentence read 0
    O.save.garden={n:5,d:'',c:[],s:5,w:wn-1,a:3};delete T.S().daily;O.showMap();r.stale=F();r.staleSay=G.weekSay();
    O.save.garden={n:5,d:'',c:[],s:5,w:wn,a:0};r.zeroSay=G.weekSay();
    delete O.save.garden;return r;});
  ok('week journey: a count from another week reads 0 (stones and sentence) when the daily path is off',wk.stale===0&&wk.staleSay===wk.zeroSay&&wk.staleSay!==wk.say,JSON.stringify(wk));
  ok('week journey: a path of 5 stones in the garden strip of the same ship picture, none on yet, no new button',wk.stones===5&&wk.f0===0&&wk.btns>0&&wk.btnsNow===wk.btns,JSON.stringify(wk));
  ok('week journey: each animal found this week fills one stone; a plant does not',wk.f1===1&&wk.f1b===1&&wk.f3===3,JSON.stringify(wk));
  ok('week journey: a missed week costs nothing: the new week starts empty, last week\'s count is dropped, no failure text',wk.newWeek&&wk.f4===1&&wk.txt===0,JSON.stringify(wk));
  ok('week journey: 5 animals = the path is full and stays at 5; old or broken week fields are cleaned',wk.f5===5&&wk.f6===5&&wk.cap===5&&wk.clean,JSON.stringify(wk));
  ok('week journey: the goal sentences have nikud and name the goal (and the count) in Hebrew',/חַיּוֹת/.test(wk.say)&&/[ְ-ּ]/.test(wk.say)&&wk.say!==wk.done&&/[ְ-ּ]/.test(wk.done),JSON.stringify([wk.say,wk.done]));
  const wt=await p.evaluate(()=>{const O=window.OREN,G=window.GARDEN;delete window.TAL.S().daily;window.TAL.chooseDay('math');O.save.garden={n:4,d:'',c:[],s:4,w:G.weekNo(window.TAL.S().daily.d),a:2};window.__said=[];O.showMap();
    const st=document.querySelector('#sHome .hship .gw'),r=st.getBoundingClientRect(),e=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);e.dispatchEvent(new MouseEvent('click',{bubbles:true}));
    return {want:G.weekSay(),bub:(document.querySelector('#sHome .hbub2')||{}).textContent,said:window.__said.join('|'),hit:!!(e.closest&&e.closest('.gw'))};});
  ok('week journey: a tap on the path says the goal and how many are found, in the bubble and aloud',wt.hit&&wt.bub===wt.want&&wt.said.includes(wt.want),JSON.stringify(wt));
  // 60 items: it still fits (the newest are shown, all are kept); 5000 stays a number
  const big=await p.evaluate(()=>{const O=window.OREN;O.save.garden={n:60,d:'',c:[],s:60};O.showMap();const sv=document.querySelector('#sHome .hship svg'),vb=sv.getAttribute('viewBox').split(' ').map(Number);
    const items=[...document.querySelectorAll('#sHome .hship .gi')];return {n:items.length,kept:O.save.garden.n,vbh:vb[3],last:items[items.length-1].dataset.g,ok:items.every(x=>x.getBBox().x>=-0.5&&x.getBBox().x<=120)};});
  ok('garden: 60 items: the newest 48 are drawn inside the picture, all 60 stay saved',big.n===48&&big.kept===60&&big.last==='59'&&big.vbh>92&&big.vbh<150&&big.ok,JSON.stringify(big));
  // every kid sentence has nikud and is in the pregen list (voice)
  const kt=await p.evaluate(()=>{const S=window.GARDEN,L=new Set(window.TAL.choiceList()),sp=window.TAL.spk;const all=S.says();return {n:all.length,miss:all.filter(x=>!L.has(sp(x))),nonik:all.filter(x=>!/[ְ-ּ]/.test(x))};});
  ok('garden: kid text has nikud and every sentence is in the pregen list',kt.n===11+6&&!kt.miss.length&&!kt.nonik.length,JSON.stringify(kt));
  // saved and restored on reload; family merge takes the newest save
  await p.evaluate(()=>{const O=window.OREN;O.save.garden={n:5,d:'2026-11-30',c:['math#1'],s:5};O.persist();});
  const saved=await p.evaluate(()=>localStorage.getItem('oren4-v1'));
  const ctx3=await b.newContext(L.VIEWPORT);await L.fixedClock(ctx3);/* #5547 one pinned day: a run that crosses 00:00 must not start a new day on a reload */await ctx3.addInitScript(s=>{try{if(!sessionStorage.getItem('k')){localStorage.clear();localStorage.setItem('oren4-v1',s);sessionStorage.setItem('k','1');}}catch(e){};window.__fast=true;window.__noFamily=true;window.__moments=false;},saved);
  const p3=await ctx3.newPage();p3.on('pageerror',e=>errs.push(e.message));await p3.goto(L.URL);await p3.waitForFunction(()=>window.TAL&&window.TAL.S&&window.GARDEN);await sleep(300);
  const rs3=await p3.evaluate(()=>{window.OREN.showMap();return {n:window.GARDEN.get().n,gi:document.querySelectorAll('#sHome .hship .gi').length};});
  ok('garden: saved and restored on reload (old saves of other keys keep working)',rs3.n===5&&rs3.gi===5,JSON.stringify(rs3));await ctx3.close();
  const mg=await p.evaluate(()=>{const O=window.OREN;O.mergeIn({v:4,t:(+O.save.t||0)+1e6,garden:{n:9,d:'2026-12-01',c:[],s:0}});return window.GARDEN.get().n;});
  ok('garden: family merge takes the newest save',mg===9,String(mg));
  await p.evaluate(()=>{delete window.OREN.save.garden;delete window.OREN.save.ship;}); }
 // --- #1024 living sticker album: one original sticker at the end of each finished day; the album opens from the garden (no new home button) ---
 {const W=require('./walk');
  await p.evaluate(()=>{const O=window.OREN;delete O.save.garden;delete O.save.ship;delete O.save.bag;window.__said=[];document.querySelector('#ov').hidden=true;O.showMap();});await sleep(200);
  const kt=await p.evaluate(()=>{const S=window.GARDEN,L=new Set(window.TAL.choiceList()),sp=window.TAL.spk,all=S.albumSays();return {n:all.length,kinds:S.STICKERS.length,miss:all.filter(x=>!L.has(sp(x))),nonik:all.filter(x=>!/[ְ-ּ]/.test(x))};});
  ok('album: 12 original stickers; every kid sentence has nikud and is in the pregen list',kt.kinds===12&&kt.n>=12*2&&!kt.miss.length&&!kt.nonik.length,JSON.stringify(kt));
  const old=await p.evaluate(()=>{const O=window.OREN,r=[];for(const v of [undefined,'x',{n:3,k:'q',kd:7},{n:1,k:-5},{n:2,k:'4',kd:'2026-12-01'},null,[1]]){if(v===undefined)delete O.save.garden;else O.save.garden=v;O.showMap();const g=window.GARDEN.get();r.push(Number.isInteger(g.k)&&g.k>=0&&typeof g.kd==='string');}delete O.save.garden;return r;});
  ok('album: an old or broken save is an empty (or cleaned) album, no crash',old.every(Boolean),JSON.stringify(old));
  const fin=async()=>{await p.evaluate(()=>{const T=window.TAL,O=window.OREN;delete T.S().daily;T.chooseDay('math');const d=T.S().daily;d.done=d.t.map(()=>1);d.sg=1;O.save.gems=7;document.querySelector('#ov').hidden=true;O.showMap();});await sleep(150);
    await p.locator('#sHome .bigbtn.huge',{hasText:'סוֹף הַסִּפּוּר'}).click({force:true});await sleep(250);};
  const b0=await p.evaluate(()=>({btns:document.querySelectorAll('#sHome button:not(.bgbtn)').length,book:document.querySelectorAll('#sHome .hship .gbk').length}));
  ok('album: no sticker yet -> no album book on home',b0.book===0,JSON.stringify(b0));
  await fin();
  const f1=await p.evaluate(()=>({a:window.GARDEN.get().k,card:!!document.querySelector('#ov .qwin .stk svg'),txt:(document.querySelector('#ov .qwin .stkn')||{}).textContent,said:window.__said.join('|')}));
  ok('album: the first finished day gives sticker 1, shown on the day-end card and spoken',f1.a===1&&f1.card&&f1.txt.includes('מַדְבֵּקָה חֲדָשָׁה')&&f1.said.includes('מַדְבֵּקָה חֲדָשָׁה'),JSON.stringify(f1).slice(0,300));
  const card=await p.evaluate(()=>{const c=document.querySelector('#ov .qwin').getBoundingClientRect(),b=document.querySelector('#ov .qwin .bigbtn').getBoundingClientRect();return {btnIn:b.top>=0&&b.bottom<=innerHeight+1,cardW:c.width<=innerWidth+1,n:document.querySelectorAll('#ov .qwin .bigbtn').length};});
  ok('album: the day-end card keeps its one main button and it is on screen',card.btnIn&&card.cardW&&card.n===1,JSON.stringify(card));
  await p.locator('#ov .bigbtn').click();await sleep(250);
  ok('album: the sticker takes the place of a day-end diamond: finishing the day gives no diamonds, the diamonds he had stay',await p.evaluate(()=>window.OREN.save.gems===7),String(await p.evaluate(()=>window.OREN.save.gems)));
  await fin();
  ok('album: a second finished path the same day gives no second sticker and no card',await p.evaluate(()=>window.GARDEN.get().k===1&&!document.querySelector('#ov .qwin .stk')));
  await p.locator('#ov .bigbtn').click();await sleep(250);
  await p.evaluate(()=>{window.OREN.save.garden.kd='2000-01-01';});await fin();
  ok('album: the next day gives the next sticker (a different picture)',await p.evaluate(()=>window.GARDEN.get().k===2&&window.GARDEN.stk(0).k.id!==window.GARDEN.stk(1).k.id));
  await p.locator('#ov .bigbtn').click();await sleep(250);await p.evaluate(()=>{document.querySelector('#ov').hidden=true;window.OREN.showMap();});await sleep(150);
  const b1=await p.evaluate(()=>({btns:document.querySelectorAll('#sHome button:not(.bgbtn)').length,book:document.querySelectorAll('#sHome .hship .gbk').length,ships:document.querySelectorAll('#sHome .hship').length,out:document.querySelectorAll('#sHome .gbk').length}));
  ok('album: the album book is in the garden (inside the ship picture); no new home button, no second panel',b1.book===1&&b1.out===1&&b1.ships===1&&b1.btns===b0.btns,JSON.stringify([b0,b1]));
  const lay=await p.evaluate(()=>{const R=e=>e.getBoundingClientRect(),q=x=>[...document.querySelectorAll('#sHome .hship '+x)].map(R),bk=R(document.querySelector('#sHome .hship .gbk')),sv=R(document.querySelector('#sHome .hship svg')),
    ov=(a,b)=>a.left<b.right-.5&&b.left<a.right-.5&&a.top<b.bottom-.5&&b.top<a.bottom-.5,st=q('.gw circle'),pa=q('.gw'),it=q('.gi');
    return {stones:st.length,items:it.length,onStone:st.filter(x=>ov(bk,x)).length,onPath:pa.filter(x=>ov(bk,x)).length,onItem:it.filter(x=>ov(bk,x)).length,inside:bk.left>=sv.left-1&&bk.right<=sv.right+1&&bk.top>=sv.top-1&&bk.bottom<=sv.bottom+1};});
  ok('album: the book has its own row in the garden strip: it covers no stone of the week path, no garden item, and stays inside the ship picture',lay.stones===5&&lay.items>0&&!lay.onStone&&!lay.onPath&&!lay.onItem&&lay.inside,JSON.stringify(lay));
  const bsz=await p.evaluate(()=>{const r=document.querySelector('#sHome .hship .gbk').getBoundingClientRect();return {w:r.width,h:r.height};});
  ok('album: #4070 the book is big enough to tap (at least 30x26 px)',bsz.w>=30&&bsz.h>=26,JSON.stringify(bsz));
  await p.evaluate(()=>{window.__said=[];});
  const tp=await p.evaluate(()=>{const it=document.querySelector('#sHome .hship .gbk'),r=it.getBoundingClientRect(),e=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);e.dispatchEvent(new MouseEvent('click',{bubbles:true}));return {hit:!!(e.closest&&e.closest('.gbk')),open:!document.querySelector('#ov').hidden,n:document.querySelectorAll('#ov .alb .stk').length,x:!!document.querySelector('#ov .alb .albx'),other:document.querySelectorAll('#ov input,#ov select,#ov textarea').length,ttl:(document.querySelector('#ov .alb h2')||{}).textContent,said:window.__said.join('|')};});
  ok('album: a tap on the book in the garden opens the album: both stickers, a close button, a title with nikud, spoken',tp.hit&&tp.open&&tp.n===2&&tp.x&&tp.other===0&&/[ְ-ּ]/.test(tp.ttl)&&tp.said.includes(tp.ttl),JSON.stringify(tp));
  const fit=await p.evaluate(()=>{const c=document.querySelector('#ov .alb').getBoundingClientRect();return c.left>=0&&c.right<=innerWidth+1&&c.top>=0&&c.bottom<=innerHeight+1;});
  ok('album: the album card fits the screen',fit);
  await p.evaluate(()=>{window.__said=[];});await p.locator('#ov .alb .stk').first().click();await sleep(150);
  ok('album: a tap on a sticker says what it is; the album stays open',await p.evaluate(()=>!document.querySelector('#ov').hidden&&window.__said.some(x=>x.includes(window.GARDEN.stk(0).k.n))));
  await p.locator('#ov .albx').click();await sleep(100);
  ok('album: the close button closes it, home is still there',await p.evaluate(()=>document.querySelector('#ov').hidden&&!document.querySelector('#sHome').hidden));
  // #1023 + #1024: the week journey's animals (a, w) and the stickers (k, kd) are separate: a new week resets only the animals, a sticker adds no animal, the album keeps more than 5
  const ind=await p.evaluate(()=>{const O=window.OREN,G=window.GARDEN,wn=G.weekNo(window.TAL.S().daily.d),g=G.get();
    g.k=7;g.kd='2000-01-01';g.w=wn-1;g.a=3;O.showMap();const r={k1:G.get().k,a1:G.get().a,w1:G.get().w===wn};
    g.a=2;r.i=G.award();r.k2=G.get().k;r.a2=G.get().a;r.kd=G.get().kd===O.today();r.again=G.award();return r;});
  ok('album: stickers and the week journey keep separate counts: a new week resets only the animals, a sticker adds no animal, more than 5 stickers stay',ind.k1===7&&ind.a1===0&&ind.w1&&ind.i===7&&ind.k2===8&&ind.a2===2&&ind.kd&&ind.again===null,JSON.stringify(ind));
  // every sticker kind: shown in the album, tappable, spoken (walks all 12)
  await p.evaluate(()=>{window.OREN.save.garden.k=12;window.OREN.showMap();});
  const w=await W.walkScreens(await p.evaluate(()=>window.GARDEN.STICKERS.map((k,i)=>i)),async i=>{await p.evaluate(()=>{window.__said=[];window.OREN.showMap();});await p.locator('#sHome .hship .gbk').dispatchEvent('click');await sleep(80);await p.locator('#ov .alb .stk').nth(i).click();await sleep(100);},
    async i=>p.evaluate(i=>{const S=window.GARDEN,n=document.querySelectorAll('#ov .alb .stk').length,sv=document.querySelectorAll('#ov .alb .stk')[i].querySelector('svg');return n===12&&sv&&sv.innerHTML.length>80&&window.__said.some(x=>x.includes(S.STICKERS[i].n))?true:'no sticker or voice';},i));
  res.push(W.walkLine('album: every sticker is shown in the album and is spoken',w));
  const rs=await p.evaluate(()=>{const O=window.OREN;document.querySelector('#ov').hidden=true;O.save.garden.k=3;O.persist();return window.GARDEN.get().k;});
  const saved4=await p.evaluate(()=>localStorage.getItem('oren4-v1'));
  const ctx4=await b.newContext(L.VIEWPORT);await L.fixedClock(ctx4);/* #5547 one pinned day: a run that crosses 00:00 must not start a new day on a reload */await ctx4.addInitScript(s=>{try{if(!sessionStorage.getItem('k')){localStorage.clear();localStorage.setItem('oren4-v1',s);sessionStorage.setItem('k','1');}}catch(e){};window.__fast=true;window.__noFamily=true;window.__moments=false;},saved4);
  const p4=await ctx4.newPage();p4.on('pageerror',e=>errs.push(e.message));await p4.goto(L.URL);await p4.waitForFunction(()=>window.TAL&&window.TAL.S&&window.GARDEN);await sleep(300);
  const rs4=await p4.evaluate(()=>window.GARDEN.get().k);
  ok('album: saved and restored on reload',rs===3&&rs4===3,JSON.stringify([rs,rs4]));await ctx4.close();
  const mg=await p.evaluate(()=>{const O=window.OREN;O.mergeIn({v:4,t:(+O.save.t||0)+1e6,garden:{n:9,k:6,kd:'2026-12-01',d:'2026-12-01',c:[],s:0}});return window.GARDEN.get().k;});
  ok('album: family merge takes the newest save',mg===6,String(mg));
  await p.evaluate(()=>{delete window.OREN.save.garden;delete window.OREN.save.ship;delete window.OREN.save.bag;document.querySelector('#ov').hidden=true;}); }
 // --- #664 the bag: 12 artifacts won at the end of the path (one per two ship pieces), one tap uses one, the effect shows at once on home ---
 {const W=require('./walk');
  await p.evaluate(()=>{const O=window.OREN;delete O.save.bag;delete O.save.ship;window.__said=[];const sy=O.say;if(!window.__bagSay){window.__bagSay=1;O.say=(t,...a)=>{window.__said.push(String(t||''));return sy.call(O,t,...a);};}document.querySelector('#ov').hidden=true;O.showMap();});await sleep(200);
  ok('bag: 12 artifacts, each with a name, an effect and a line',await p.evaluate(()=>{const A=window.BAG.ARTS;return A.length===12&&new Set(A.map(a=>a.id)).size===12&&A.every(a=>a.e&&a.n&&a.t&&a.m);}));
  ok('bag: no artifact yet -> no bag button on home',await p.locator('#sHome .bgbtn').count()===0);
  const old=await p.evaluate(()=>{const O=window.OREN,r=[];for(const v of [undefined,'x',{h:'a',fx:5},null,{h:['nope','lamp','lamp'],fx:{id:'hat',d:'x'}}]){if(v===undefined)delete O.save.bag;else O.save.bag=v;O.showMap();r.push(Array.isArray(window.BAG.get().h)&&!window.BAG.fxNow());}return {r,h:window.BAG.get().h};});
  ok('bag: an old or broken save is an empty (or cleaned) bag, no crash',old.r.every(Boolean)&&old.h.length===1&&old.h[0]==='lamp',JSON.stringify(old));
  await p.evaluate(()=>{delete window.OREN.save.bag;delete window.OREN.save.ship;});
  const fin=async()=>{await p.evaluate(()=>{const T=window.TAL,O=window.OREN;delete T.S().daily;T.chooseDay('math');const d=T.S().daily;d.done=d.t.map(()=>1);d.sg=1;O.save.gems=0;document.querySelector('#ov').hidden=true;O.showMap();});await sleep(150);
    await p.locator('#sHome .bigbtn.huge',{hasText:'סוֹף הַסִּפּוּר'}).click({force:true});await sleep(250);};
  await fin();
  const w1=await p.evaluate(()=>({h:window.BAG.get().h,card:!!document.querySelector('#ov .qwin .bgnew'),txt:(document.querySelector('#ov .qwin .bgnew')||{}).textContent,said:window.__said.join('|')}));
  ok('bag: the first path wins artifact 1, shown with a small surprise (gift box + pop) and spoken',w1.h.join()==='lamp'&&w1.card&&w1.txt.includes('פָּנָס קֶסֶם')&&w1.said.includes('חֵפֶץ חָדָשׁ בַּתִּיק'),JSON.stringify(w1).slice(0,300));
  await p.locator('#ov .bigbtn').click();await sleep(250);
  await p.evaluate(()=>{window.OREN.save.ship.d='2000-01-01';});await fin();
  ok('bag: the second path (ship piece 2) wins nothing, no card',await p.evaluate(()=>window.BAG.get().h.length===1&&!document.querySelector('#ov .qwin .bgnew')));
  await p.locator('#ov .bigbtn').click();await sleep(250);
  await p.evaluate(()=>{window.OREN.save.ship.d='2000-01-01';});await fin();
  ok('bag: the third path (ship piece 3) wins artifact 2',await p.evaluate(()=>window.BAG.get().h.join()==='lamp,rainbow'));
  await p.locator('#ov .bigbtn').click();await sleep(250);await p.evaluate(()=>{document.querySelector('#ov').hidden=true;window.OREN.showMap();});await sleep(150);
  ok('bag: the bag button shows on home once he has an artifact',await p.locator('#sHome .bgbtn').count()===1);
  await p.locator('#sHome .bgbtn').click();await sleep(200);
  const bg=await p.evaluate(()=>({slots:document.querySelectorAll('#ov .bgs').length,won:document.querySelectorAll('#ov .bgs.won').length,other:document.querySelectorAll('#ov input,#ov select,#ov textarea').length,ttl:document.querySelector('#ov h2').textContent,x:!!document.querySelector('#ov .bgx')}));
  ok('bag: one bag screen, 12 slots (2 won), a close button, nothing else',bg.slots===12&&bg.won===2&&bg.other===0&&bg.x&&/[ְ-ּ]/.test(bg.ttl),JSON.stringify(bg));
  await p.evaluate(()=>{window.__said=[];});await p.locator('#ov .bgs.lock').first().click();await sleep(150);
  ok('bag: a slot not won yet says to keep going, the bag stays open',await p.evaluate(()=>!document.querySelector('#ov').hidden&&window.__said.some(x=>x.includes('עוֹד לֹא מָצָאנוּ'))));
  await p.evaluate(()=>{window.__said=[];});await p.locator('#ov .bgs.won[data-id="lamp"]').click();await sleep(250);
  const u1=await p.evaluate(()=>({ov:document.querySelector('#ov').hidden,home:!document.querySelector('#sHome').hidden,fx:!!document.querySelector('#sHome .bgfx.bgm-glow'),save:window.OREN.save.bag.fx,said:window.__said.join('|')}));
  ok('bag: one tap uses it at once: the bag closes, the effect shows on home, the friend says it',u1.ov&&u1.home&&u1.fx&&u1.save.id==='lamp'&&u1.said.includes('הַבַּיִת מֵאִיר'),JSON.stringify(u1));
  ok('bag: the effect never takes a tap (the path button still works under it)',await p.evaluate(()=>getComputedStyle(document.querySelector('#sHome .bgfx')).pointerEvents==='none'));
  // every artifact: usable, a visible effect, one at a time, spoken (walks all 12)
  await p.evaluate(()=>{window.OREN.save.bag.h=window.BAG.ARTS.map(a=>a.id);});
  const w=await W.walkScreens(await p.evaluate(()=>window.BAG.ARTS.map(a=>a.id)),async id=>{await p.evaluate(()=>{window.__said=[];window.OREN.showMap();});await p.locator('#sHome .bgbtn').click();await sleep(80);await p.locator('#ov .bgs.won[data-id="'+id+'"]').click();await sleep(120);},
    async id=>p.evaluate(id=>{const a=window.BAG.art(id),fx=document.querySelectorAll('#sHome .bgfx'),n=document.querySelectorAll('#sHome .bgfx .bgp').length;
      const shown=a.m==='hop'?!!document.querySelector('#sHome .bghop'):a.m==='pulse'?true:fx.length===1&&fx[0].dataset.id===id&&(a.m==='glow'||n>0);
      return shown&&window.OREN.save.bag.fx.id===id&&window.__said.some(x=>x.includes(a.t))?true:'no effect or voice';},id));
  res.push(W.walkLine('bag: every artifact can be used, shows an effect and is spoken',w));
  await sleep(100);ok('bag: the compass makes the big button pulse',await p.evaluate(()=>{window.BAG.use('compass');return new Promise(r=>setTimeout(()=>r(!!document.querySelector('#sHome .bgpulse')||!document.querySelector('#sHome .bigbtn.huge')),100));}));
  ok('bag: the effect lasts the day only, and the choice is saved',await p.evaluate(()=>{const O=window.OREN,s=window.BAG.get();const a=!!window.BAG.fxNow();s.fx.d='2000-01-01';const b=!!window.BAG.fxNow();return a&&!b;}));
  const kt=await p.evaluate(()=>{const B=window.BAG,L=new Set(window.TAL.choiceList()),sp=window.TAL.spk,all=B.says();return {n:all.length,miss:all.filter(x=>!L.has(sp(x))),nonik:all.filter(x=>!/[ְ-ּ]/.test(x)),names:B.ARTS.filter(a=>!L.has(window.TAL.lab?window.TAL.lab(a.n):a.n)).length};});
  ok('bag: kid text has nikud and every sentence is in the pregen list',kt.n>=27&&!kt.miss.length&&!kt.nonik.length,JSON.stringify(kt).slice(0,300));
  const saved=await p.evaluate(()=>{window.OREN.save.bag.h=['lamp','rainbow'];window.OREN.persist();return localStorage.getItem('oren4-v1');});
  const ctx3=await b.newContext(L.VIEWPORT);await L.fixedClock(ctx3);/* #5547 one pinned day: a run that crosses 00:00 must not start a new day on a reload */await ctx3.addInitScript(s=>{try{if(!sessionStorage.getItem('k')){localStorage.clear();localStorage.setItem('oren4-v1',s);sessionStorage.setItem('k','1');}}catch(e){};window.__fast=true;window.__noFamily=true;},saved);
  const p3=await ctx3.newPage();p3.on('pageerror',e=>errs.push(e.message));await p3.goto(L.URL);await p3.waitForFunction(()=>window.TAL&&window.TAL.S&&window.BAG);await sleep(300);
  ok('bag: saved and restored on reload',await p3.evaluate(()=>window.BAG.get().h.join()==='lamp,rainbow'),'');await ctx3.close();
  ok('bag: family merge takes the newest save',await p.evaluate(()=>{const O=window.OREN;O.mergeIn({v:4,t:(+O.save.t||0)+1e6,bag:{h:['lamp','rainbow','kite']}});return window.BAG.get().h.join()==='lamp,rainbow,kite';}));}
 // --- #392 tap a built piece on home: the friend says what it is and how he earned it; a story door shows the item that opens it ---
 {await p.evaluate(()=>{const O=window.OREN;O.save.ship={n:5,x:['fish'],d:'2000-01-02'};window.__said=[];const sy=O.say;O.say=(t,...a)=>{window.__said.push(String(t||''));return sy.call(O,t,...a);};document.querySelector('#ov').hidden=true;O.showMap();});await sleep(200);
  const ln=await p.evaluate(()=>{const S=window.SHIP,L=new Set(window.TAL.choiceList()),sp=window.TAL.spk,NK=/[ְ-ּ]/;
    const pc=S.PIECES.map((_,i)=>S.pieceSay(i)),ex=S.EXTRAS.map(e=>S.extraSay(e.id)),dr=S.PIECES.map((_,i)=>S.doorSay(i)),all=[...pc,...ex,...dr];
    return {n:all.length,what:S.PIECES.every((x,i)=>pc[i].includes(x.n)&&dr[i].includes(x.n))&&S.EXTRAS.every((e,i)=>ex[i].includes(e.n)),
      how:pc.every(x=>/כְּשֶׁ/.test(x))&&ex.every(x=>x.replace(/[\u0591-\u05C7]/g,"").includes("יהלומים")),miss:all.filter(x=>!L.has(sp(x))),nonik:all.filter(x=>!NK.test(x))};});
  ok('#392 every piece type (60 ship pieces + 9 additions) has a friend line: what it is + how he earned it; nikud; all in the pregen list',ln.n===129&&ln.what&&ln.how&&!ln.miss.length&&!ln.nonik.length,JSON.stringify(ln).slice(0,300));
  const tp=await p.evaluate(()=>{const S=window.SHIP,r=[];const els=[...document.querySelectorAll('#sHome .hship .shp,#sHome .hship .shx')];
    for(const el of els){window.__said=[];el.dispatchEvent(new MouseEvent('click',{bubbles:true}));const i=el.dataset.i,x=el.dataset.x,want=i!=null?S.pieceSay(+i):S.extraSay(x);
      const bub=document.querySelector('#sHome .hbub2');r.push({k:i!=null?'p'+i:x,bub:!!bub&&bub.textContent.includes(want),spoke:window.__said.some(t=>t.includes(window.TAL.spk(want)))});}return r;});
  ok('#392 tapping each built piece on home: the friend\'s bubble says its line, with audio',tp.length===6&&tp.every(x=>x.bub&&x.spoke),JSON.stringify(tp));
  // a real tap on the ship drawing always gets a line (the piece under the finger, or the newest one)
  await p.evaluate(()=>{window.__said=[];});await p.locator('#sHome .hship svg').click();await sleep(100);
  ok('#392 a real tap on the ship says a piece line',await p.evaluate(()=>{const S=window.SHIP,b=document.querySelector('#sHome .hbub2').textContent;return window.__said.length>0&&S.PIECES.some((_,i)=>i<5&&b.includes(S.pieceSay(i)))||['fish'].some(x=>b.includes(S.extraSay(x)));}));
  // the story door (#677: on the level map, right after the current level) shows the ship piece that opens it; tapping it says so
  await p.evaluate(()=>{const T=window.TAL,O=window.OREN;delete T.S().daily;T.chooseDay('math');document.querySelector('#ov').hidden=true;O.showMap();});await sleep(150);
  const dr=await p.evaluate(()=>{const S=window.SHIP,g=document.querySelector('#sHome .tgoal.sdoor');if(!g)return {g:0};window.__said=[];g.click();
    return {g:1,item:g.textContent.includes(S.PIECES[5].n),bub:document.querySelector('#sHome .hbub2').textContent.includes(S.doorSay(5)),spoke:window.__said.some(t=>t.includes(window.TAL.spk(S.doorSay(5))))};});
  ok('#392 a story door after the current level shows the item that opens it; a tap says it',dr.g&&dr.item&&dr.bub&&dr.spoke,JSON.stringify(dr));
  const nd=await p.evaluate(()=>{const O=window.OREN;O.save.ship.d=O.today();O.showMap();const a=!document.querySelector('#sHome .tgoal.sdoor')&&!!document.querySelector('#sHome .lmap .lvl.cur');O.save.ship.d='2000-01-02';return a;});
  ok('#392 no door when today\'s piece is already earned (the map as before)',nd);}
 // --- #388: inside the path, "continue" on the result card starts the next mission (no home in between) ---
 const W=await p.evaluate(()=>{const T=window.TAL,O=window.OREN;const st=T.S().set;delete st.plan;st.noDaily=0;O.WORLDS.forEach(w=>{O.save.story[w.id+'-in']=1;});const rw=T.S().rw=T.S().rw||{};O.WORLDS.concat(T.BUILD).forEach(x=>{rw[x.id]=1;});/* no real-world mission joins the path here */
   const acts=T.dailyPool().filter(id=>!/^(write-trace)$/.test(id)).slice(0,2);window.__started=[];
   acts.forEach(id=>{const r=T.ACT[id].run;T.ACT[id].run=bk=>{window.__back=bk;window.__started.push(id);return r(bk);};});
   T.S().daily={d:O.today(),t:[acts[0],'math',acts[1]],done:[0,0,0],claimed:0,ch:'plan',cr:[]};
   window.__scr=[];O.on('screen',id=>window.__scr.push(id));O.showMap();window.__scr=[];return acts;});
 await p.locator('#sHome .bigbtn.huge').click({force:true});await sleep(300);
 const fin=async id=>{await p.evaluate(id=>window.TAL.finishAct(id,0,5,0,window.__back),id);await sleep(200);await p.locator('#ov .bigbtn:not(.plain)').click();await sleep(500);};
 await fin(W[0]);
 if(!(await p.locator('#sLearn').isHidden()))await L.doLesson(p);
 const m1=await p.evaluate(()=>({play:!!window.__oren4.play,d:window.TAL.S().daily.done.slice()}));
 ok('#388 continue after mission 1 starts the math level (step 2) directly',m1.play&&m1.d[0]===1,JSON.stringify(m1));
 await p.evaluate(()=>window.__oren4.finishLevel());await sleep(700);await p.locator('#ov .bigbtn').last().click();await sleep(500);
 const m2=await p.evaluate(()=>({st:window.__started.slice(),d:window.TAL.S().daily.done.slice(),tal:!document.querySelector('#sTal').hidden}));
 ok('#388 continue after the math level starts mission 3 directly',m2.st.length===2&&m2.st[1]===W[1]&&m2.d[1]===1&&m2.tal,JSON.stringify(m2));
 await fin(W[1]);
 const m3=await p.evaluate(()=>({scr:window.__scr.slice(),home:!document.querySelector('#sHome').hidden,end:!!document.querySelector('#sHome .bigbtn.huge')&&document.querySelector('#sHome .bigbtn.huge').textContent}));
 ok('#388 a 3-mission path is walked without seeing home; home comes at the end with the story ending',m3.home&&m3.scr.indexOf('sHome')===m3.scr.length-1&&/סוֹף הַסִּפּוּר/.test(m3.end||''),JSON.stringify(m3));
 // --- #832: a story that is a path step: after its questions "continue" goes to the next path mission; from the building it goes to the stories list ---
 const answerStory=async()=>{await p.evaluate(()=>{document.getElementById('ov').hidden=true;});
   for(let c=0;c<4&&await p.evaluate(()=>!!document.querySelector('#sTal .stgo'));c++){await p.evaluate(()=>document.querySelector('#sTal .stgo').click());await sleep(200);}/* #731: a long story is read in chapters */
   for(let n=0;n<12&&await p.evaluate(()=>document.getElementById('ov').hidden&&!!window.__quiz&&!!window.__quiz.wrap.isConnected);n++){await sleep(60);await p.evaluate(()=>{const q=window.__quiz;q.wrap.querySelectorAll('.chs .chb')[q.ans].click();});await sleep(250);}
   await sleep(400);};
 await p.evaluate(()=>{const T=window.TAL,O=window.OREN;window.__started=[];const a=window.__nx=T.dailyPool().find(id=>!/^(write-trace|math)$/.test(id)&&!/^story-/.test(id));const r=T.ACT[a].run;T.ACT[a].run=bk=>{window.__started.push(a);return r(bk);};
   T.S().daily={d:O.today(),t:['story-0',a],done:[0,0],claimed:0,ch:'plan',cr:[]};O.showMap();window.TAL_step(0);});await sleep(400);
 await p.evaluate(()=>document.querySelector('#sTal .acts .actc[data-act="story-0"]').click());await sleep(300);/* #3396 a story step opens the shelf first: one tap on a story starts it */
 await answerStory();await p.evaluate(()=>{const b=document.querySelector('#ov .bigbtn:not(.plain)');if(b)b.click();});await sleep(600);
 await p.evaluate(()=>{const c=document.querySelector('#sTal .two .dcard[data-act="nx:'+window.__nx+'"]');if(c&&c.offsetParent)c.click();});await sleep(500);/* #678 two big pictures after a mission: the path mission is one of them */
 const s1=await p.evaluate(()=>({st:window.__started.slice(),nx:window.__nx,d:window.TAL.S().daily.done.slice(),list:!!document.querySelector('#sTal .acts .actc')&&/סִפּוּרֵי עֶרֶב/.test(document.querySelector('#hudT,.hudt')?.textContent||'')}));
 ok('#832 a path story: continue after its questions starts the next path mission (not the stories list)',s1.st[0]===s1.nx&&s1.d[0]===1&&!s1.list,JSON.stringify(s1));
 await p.evaluate(()=>{const O=window.OREN;document.getElementById('ov').hidden=true;O.showMap();window.TAL.ACT['story-0'].run(()=>window.OREN.showMap());});await sleep(400);
 await answerStory();await p.evaluate(()=>{const b=document.querySelector('#ov .bigbtn:not(.plain)');if(b)b.click();});await sleep(600);
 ok('#832 a story from the building: continue after its questions shows the stories list',await p.evaluate(()=>document.querySelectorAll('#sTal .acts .actc').length>=20));
 // --- #3396 a story step of the day path opens the story shelf (the existing stories list), unread stories first; the kid picks one; any one finished story counts the step; Back is "not now" (#3127) ---
 {await p.evaluate(()=>{window.__r0=Date.now;window.__o=0;Date.now=()=>window.__r0()+window.__o;});/* the page's clock: the quick-back window of #3127 */
  const shelf=()=>p.evaluate(()=>({h:(document.querySelector('#sTal .whead h1')||{}).textContent||'',acts:[...document.querySelectorAll('#sTal .acts .actc')].map(x=>x.dataset.act),reading:!!document.querySelector('#sTal .stgo')||!!window.__quiz&&!!window.__quiz.wrap.isConnected&&document.getElementById('ov').hidden}));
  const setup=()=>p.evaluate(()=>{const T=window.TAL,O=window.OREN;window.__o=0;document.getElementById('ov').hidden=true;
   if(!window.__s3396){window.__s3396=1;const a=window.__nx3396=T.dailyPool().find(id=>!/^(write-trace|math)$/.test(id)&&!/^story-/.test(id));const r=T.ACT[a].run;T.ACT[a].run=bk=>{window.__st3396=(window.__st3396||0)+1;return r(bk);};}
   window.__st3396=0;T.S().tl={};T.S().tl['story-0']={s:2,n:1,b:0};T.S().tl['story-2']={s:1,n:1,b:0};T.S().tl['story-5']={s:3,n:2,b:0};/* read before: stars */
   T.S().daily={d:O.today(),t:['story-0',window.__nx3396],done:[0,0],claimed:0,ch:'plan',cr:[]};O.showMap();window.TAL_step(0);});
  await setup();await sleep(400);
  const sh=await shelf();const nSt=await p.evaluate(()=>window.TAL.STORIES.length);
  const seen=sh.acts.map(x=>+x.slice(6)),firstRead=seen.findIndex(k=>[0,2,5].includes(k));
  ok('#3396 a story step opens the existing stories list (same screen as the building), all stories on it, no reading yet',sh.h==='סִפּוּרֵי עֶרֶב'&&sh.acts.length===nSt&&!sh.reading,JSON.stringify(sh));
  ok('#3396 unread stories first: the ones read before come after every unread one',firstRead===nSt-3&&seen.slice(firstRead).every(k=>[0,2,5].includes(k)),JSON.stringify(seen));
  // pick one (not the step's own story): one tap starts it, finishing it counts the step, continue goes on to the next path mission
  await p.evaluate(()=>document.querySelector('#sTal .acts .actc[data-act="story-3"]').click());await sleep(300);
  ok('#3396 one tap on a story starts reading it',await p.evaluate(()=>!!document.querySelector('#sTal .stgo')),'');
  await answerStory();await p.evaluate(()=>{const b=document.querySelector('#ov .bigbtn:not(.plain)');if(b)b.click();});await sleep(600);
  await p.evaluate(()=>{const c=document.querySelector('#sTal .two .dcard[data-act="nx:'+window.__nx3396+'"]');if(c&&c.offsetParent)c.click();});await sleep(500);/* #678 two big pictures after a mission: the path mission is one of them */
  const f1=await p.evaluate(()=>{const d=window.TAL.S().daily;return {t:d.t.slice(),done:d.done.slice(),st:window.__st3396,nx:window.__nx3396,list:document.querySelectorAll('#sTal .acts .actc').length>=20};});
  ok('#3396 finishing the picked story counts the step as done (the story the kid read is on the path) and continue starts the next path mission, not the list',f1.t[0]==='story-3'&&f1.done[0]===1&&f1.done[1]===0&&f1.t.length===2&&f1.st===1&&!f1.list,JSON.stringify(f1));
  // pick one story, Back to the shelf, pick another and finish it: the step still counts and continue goes on (a second pick is tied to the step too)
  await p.evaluate(()=>{const T=window.TAL,O=window.OREN;window.__o=0;window.__st3396=0;document.getElementById('ov').hidden=true;T.S().tl={};T.S().daily={d:O.today(),t:['story-0',window.__nx3396],done:[0,0],claimed:0,ch:'plan',cr:[]};O.showMap();window.TAL_step(0);});await sleep(300);
  await p.evaluate(()=>document.querySelector('#sTal .acts .actc[data-act="story-3"]').click());await sleep(300);
  await p.evaluate(()=>document.querySelector('#btnBack').click());await sleep(400);
  ok('#3396 Back from a picked story returns to the shelf',await p.evaluate(()=>document.querySelectorAll('#sTal .acts .actc').length>=20),'');
  await p.evaluate(()=>document.querySelector('#sTal .acts .actc[data-act="story-4"]').click());await sleep(300);
  await answerStory();await p.evaluate(()=>{const b=document.querySelector('#ov .bigbtn:not(.plain)');if(b)b.click();});await sleep(600);
  await p.evaluate(()=>{const c=document.querySelector('#sTal .two .dcard[data-act="nx:'+window.__nx3396+'"]');if(c&&c.offsetParent)c.click();});await sleep(500);
  const f3=await p.evaluate(()=>{const d=window.TAL.S().daily;return {t:d.t.slice(),done:d.done.slice(),st:window.__st3396,home:!document.querySelector('#sHome').hidden};});
  ok('#3396 pick, Back to the shelf, pick another and finish it: the step counts (the second story holds it) and continue starts the next path mission, not home',f3.t[0]==='story-4'&&f3.done[0]===1&&f3.done[1]===0&&f3.t.length===2&&f3.st===1&&!f3.home,JSON.stringify(f3));
  // the picked story is already another open step of the path: the two swap, the day does not hold it twice
  await p.evaluate(()=>{const T=window.TAL,O=window.OREN;window.__o=0;document.getElementById('ov').hidden=true;T.S().tl={};T.S().daily={d:O.today(),t:['story-0',window.__nx3396,'story-4'],done:[0,0,0],claimed:0,ch:'plan',cr:[]};O.showMap();window.TAL_step(0);});await sleep(300);
  await p.evaluate(()=>document.querySelector('#sTal .acts .actc[data-act="story-4"]').click());await sleep(300);await answerStory();await p.evaluate(()=>{const b=document.querySelector('#ov .bigbtn:not(.plain)');if(b)b.click();});await sleep(600);
  const f2=await p.evaluate(()=>{const d=window.TAL.S().daily;return {t:d.t.slice(),done:d.done.slice()};});
  ok('#3396 a picked story that is another open step swaps with the shelf step: one story done, the other still open, no duplicate',f2.t.length===3&&new Set(f2.t).size===3&&f2.done[0]===1&&f2.done.filter(x=>x===1).length===1&&f2.t.includes('story-0'),JSON.stringify(f2));
  // back from the shelf in under 5 s = not now (#3127): home, the step leaves the path and joins the deferred list; nothing is done
  await setup();await sleep(300);await p.evaluate(()=>document.querySelector('#btnBack').click());await sleep(500);
  const b1=await p.evaluate(()=>{const d=window.TAL.S().daily;return {home:!document.querySelector('#sHome').hidden,t:d.t.slice(),q:(d.q||[]).slice(),done:d.done.slice(),st:window.__st3396};});
  ok('#3396 back from the shelf within 5 s counts as not now: home, the story step is deferred for the day, nothing is done or started',b1.home&&!b1.t.includes('story-0')&&b1.q.includes('story-0')&&b1.done.every(x=>x===0)&&!b1.st,JSON.stringify(b1));
  // #3888 pick a story (it takes the slot), Back to the shelf, Back home within 5 s: the story now in the slot is deferred (not the original id, which left the path)
  await setup();await sleep(300);await p.evaluate(()=>document.querySelector('#sTal .acts .actc[data-act="story-3"]').click());await sleep(300);
  await p.evaluate(()=>document.querySelector('#btnBack').click());await sleep(400);await p.evaluate(()=>document.querySelector('#btnBack').click());await sleep(500);
  const b3=await p.evaluate(()=>{const d=window.TAL.S().daily;return {home:!document.querySelector('#sHome').hidden,t:d.t.slice(),q:(d.q||[]).slice(),done:d.done.slice()};});
  ok('#3888 pick, Back to the shelf, Back home within 5 s: the picked story that holds the slot is deferred (recorded, off the path), nothing is done',b3.home&&!b3.t.includes('story-3')&&b3.q.includes('story-3')&&b3.done.every(x=>x===0),JSON.stringify(b3));
  // back from the shelf after 5+ s: home, the step stays as it was
  await setup();await sleep(300);await p.evaluate(()=>{window.__o=20000;document.querySelector('#btnBack').click();});await sleep(500);
  const b2=await p.evaluate(()=>{const d=window.TAL.S().daily;return {home:!document.querySelector('#sHome').hidden,t:d.t.slice(),q:(d.q||[]).slice(),done:d.done.slice()};});
  ok('#3396 back from the shelf after 5+ s goes home and keeps the story step open',b2.home&&b2.t[0]==='story-0'&&!b2.q.length&&b2.done.every(x=>x===0),JSON.stringify(b2));
  // a story he picks himself (the building list, "something else": chosen) still opens that story directly
  await p.evaluate(()=>{const T=window.TAL,O=window.OREN;window.__o=0;T.S().daily={d:O.today(),t:[window.__nx3396],done:[0],claimed:0,ch:'plan',cr:[]};O.showMap();T.pathFirst('story-6');});await sleep(400);
  ok('#3396 a story picked from "something else" opens that story at once (no shelf)',await p.evaluate(()=>!!document.querySelector('#sTal .stgo')&&!document.querySelector('#sTal .acts .actc')),'');
  await p.evaluate(()=>{Date.now=window.__r0;document.getElementById('ov').hidden=true;window.OREN.showMap();});}
 await p.evaluate(()=>{const T=window.TAL,O=window.OREN;T.S().daily={d:O.today(),t:[window.__started[0],window.__started[1]],done:[0,0],claimed:0,ch:'plan',cr:[]};O.showMap();});
 await p.locator('#sHome .bigbtn.huge').click({force:true});await sleep(300);await p.click('#btnBack');await sleep(300);
 ok('#388 the back button in a mission still goes home (step not done)',await p.evaluate(()=>!document.querySelector('#sHome').hidden&&window.TAL.S().daily.done[0]===0));
 // --- #833: back (button and phone gesture) after a finished path mission goes home; only the result card's continue goes on
 const start833=async()=>{await p.evaluate(()=>{const T=window.TAL,O=window.OREN;
   if(!window.__w833){const a=window.__a833=window.__nx,b=window.__b833=T.dailyPool().find(id=>id!==a&&!/^(write-trace|math)$/.test(id)&&!/^story-/.test(id));
     [a,b].forEach(id=>{const r=T.ACT[id].run;T.ACT[id].run=bk=>{window.__back=bk;window.__n833=(window.__n833|0)+1;return r(bk);};});window.__w833=1;}
   window.__n833=0;T.S().daily={d:O.today(),t:[window.__a833,window.__b833],done:[0,0],claimed:0,ch:'plan',cr:[]};O.showMap();});
   await p.locator('#sHome .bigbtn.huge').click({force:true});await sleep(300);};
 const done833=async()=>{await p.evaluate(()=>window.TAL.finishAct(window.__a833,0,5,0,window.__back));await sleep(300);};
 const st833=()=>p.evaluate(()=>({home:!document.querySelector('#sHome').hidden,n:window.__n833,d:window.TAL.S().daily.done.slice()}));
 await start833();await done833();await p.evaluate(()=>document.querySelector('#btnBack').click());await sleep(500);
 const b1=await st833();
 ok('#833 back button after a finished path mission goes home (the next mission is not opened)',b1.home&&b1.n===1&&b1.d[0]===1,JSON.stringify(b1));
 await start833();await done833();await p.evaluate(()=>window.dispatchEvent(new PopStateEvent('popstate')));await sleep(500);
 const b2=await st833();
 ok('#833 the phone back gesture after a finished path mission goes home',b2.home&&b2.n===1&&b2.d[0]===1,JSON.stringify(b2));
 await start833();await done833();await p.locator('#ov .bigbtn:not(.plain)').click();await sleep(500);
 await p.evaluate(()=>{const c=document.querySelector('#sTal .two .dcard[data-act^="nx:"]');if(c&&c.offsetParent){const nx=window.TAL.S().daily;const own=[...document.querySelectorAll('#sTal .two .dcard')].find(x=>nx.t.includes(x.dataset.act.slice(3))&&!nx.done[nx.t.indexOf(x.dataset.act.slice(3))]);(own||c).click();}});await sleep(500);/* #678 two big pictures after a mission: the path mission is one of them */
 const b3=await st833();
 ok('#833 the result card continue still opens the next path mission',!b3.home&&b3.n===2&&b3.d[0]===1,JSON.stringify(b3));
 await start833();await p.evaluate(()=>window.dispatchEvent(new PopStateEvent('popstate')));await sleep(400);
 const b4=await st833();
 ok('#833 back before the mission is finished goes home (phone gesture too), step not done',b4.home&&b4.n===1&&b4.d[0]===0,JSON.stringify(b4));
 { const q4=await p.evaluate(()=>{const d=window.TAL.S().daily;return {t:d.t.includes(window.__a833),n:d.t.length};});/* #3127: the early leave moves the mission to the end of the path, it is not swapped out */
  ok('#833 #3182 back in under 5 s: the mission leaves the path (deferred for the day), the path keeps its length',!q4.t&&q4.n===2,JSON.stringify(q4)); }
 // the daily time limit still stops him: time is up -> continue does not start the next mission, the time-up screen comes
 await p.evaluate(()=>{const T=window.TAL,O=window.OREN,s=T.S();s.time=s.time||{};s.time[O.today()]=40*60;s.set.lim={daily:30,bed:0,today:null};});
 await p.locator('#sHome .bigbtn.huge').click({force:true});await sleep(300);const n0=await p.evaluate(()=>window.__started.length);
 await fin(await p.evaluate(()=>window.__started[window.__started.length-1]));await sleep(2600);
 const tl=await p.evaluate(n0=>({started:window.__started.length-n0,lock:!!document.querySelector('.tlock:not(.tyay)')}),n0);
 ok('#388 time limit: continue does not start the next mission, the time-up screen shows',tl.started===0&&tl.lock,JSON.stringify(tl));
 // --- #732 no repeats: a mission left in under 10 s is not offered again today; a due question asked today is not asked again
 await p.evaluate(()=>{const T=window.TAL,O=window.OREN,ids=T.dailyPool().slice(0,2);window.__ids=ids;window.__bk=[];const r=Date.now;window.__off=0;Date.now=()=>r()+window.__off;
  ids.forEach(id=>{T.ACT[id].run=back=>{window.__bk.push(back);};});T.S().daily={d:O.today(),t:ids.slice(),done:[0,0],claimed:0,ch:'plan',cr:[]};});
 await p.evaluate(()=>window.TAL_step(0));await p.evaluate(()=>window.__bk[0]());
 const q1=await p.evaluate(()=>{const d=window.TAL.S().daily;return {t:d.t,q:d.q,id:window.__ids[0],id1:window.__ids[1],done:d.done};});
 ok('#3182 a mission left in under 5 s leaves today\'s path and joins the deferred list (not done, not coming back today)',!q1.t.includes(q1.id)&&q1.t.includes(q1.id1)&&q1.t.length===2&&q1.done.every(x=>x===0)&&(q1.q||[]).includes(q1.id),JSON.stringify(q1));
 { // fake clock: two quick backs of one kind (two stories) hide the kind for the day
  const q3=await p.evaluate(()=>{const T=window.TAL,O=window.OREN,st=T.dailyPool().filter(x=>/^story-/.test(x)),o=T.dailyPool().filter(x=>!/^story-/.test(x));
   const s1=st[0],s2=st[1];T.S().daily={d:O.today(),t:[s1,o[0],s2,o[1]],done:[0,0,0,0],claimed:0,ch:'plan',cr:[]};
   T.quickBack(s1,1000);const mid=T.kindHidden(s1);T.quickBack(s2,1000);const d=T.S().daily;
   return {mid,hidden:T.kindHidden(s1),t:d.t.some(x=>/^story-/.test(x)),pool:T.pathPool().some(x=>/^story-/.test(x)),all:T.dailyPool().some(x=>/^story-/.test(x)),k:s1};});
  ok('#3127 two quick backs of one kind: the kind is hidden today and gone from the path and the path pool, but still in the full pool (something else)',!q3.mid&&q3.hidden&&!q3.t&&!q3.pool&&q3.all,JSON.stringify(q3)); }
 { // #3127 Acceptance 2: after two quick backs of a story the evening-stories building stays in "something else" and a story picked from there runs
  const r=await p.evaluate(()=>{const T=window.TAL,O=window.OREN,got=[];const ids=Object.keys(T.ACT).filter(i=>/^story-/.test(i));ids.forEach(i=>{T.ACT[i].run=()=>got.push(i);});
   const d=T.S().daily;d.quickKinds=['story'];d.quickN={story:2};
   const pool=T.dailyPool().filter(i=>T.ACT[i].b.id==='stories'),hid=T.pathPool().some(i=>/^story-/.test(i));
   T.otherDay();const tile=!![...document.querySelectorAll('#sTal .door,#sTal .doors2,#sTal button')].some(e=>(e.textContent||'').includes('סִפּוּרֵי עֶרֶב')||(e.textContent||'').includes('סיפורי ערב'));
   T.pathFirst(ids[0]);return {n:ids.length,pool:pool.length,hid,tile,got,first:ids[0],t:T.S().daily.t.includes(ids[0])};});
  ok('#3127 the stories building stays in something else after two quick story backs, the path does not offer a story, and a picked story runs (not a substitute)',r.pool>0&&!r.hid&&r.got[0]===r.first&&r.t,JSON.stringify(r)); }
 { // #3127 the math step and an ask: step (no mission runner): a quick leave to home moves them to the end too (fake clock)
  for(const first of ['math','ask:square']){
   const r=await p.evaluate(f=>{const T=window.TAL,O=window.OREN;window.__off=0;T.S().daily={d:O.today(),t:[f,window.__ids[0],window.__ids[1]],done:[0,0,0],claimed:0,ch:'plan',cr:[]};
    window.TAL_step(0);window.__off=1000;O.showMap();return T.S().daily.t.slice();},first);
   ok('#3127 a quick leave of the '+first+' step moves it to the end of the path',r[2]===first&&r[0]!==first,JSON.stringify(r));
   const r2=await p.evaluate(f=>{const T=window.TAL,O=window.OREN;window.__off=0;T.S().daily={d:O.today(),t:[f,window.__ids[0],window.__ids[1]],done:[0,0,0],claimed:0,ch:'plan',cr:[]};
    window.TAL_step(0);window.__off=20000;O.showMap();return T.S().daily.t.slice();},first);
   ok('#3127 a leave of the '+first+' step after 5+ s keeps it first',r2[0]===first,JSON.stringify(r2));
  } }
 { // #3127 two quick leaves of the same parent rw: step keep the step in the path (moved to the end, never counted, hidden or swapped) and it is offered again
  const r=await p.evaluate(()=>{const T=window.TAL,O=window.OREN,id='rw:0x';window.__off=0;
   T.S().daily={d:O.today(),t:[id,window.__ids[0],window.__ids[1]],done:[0,0,0],claimed:0,ch:'plan',cr:[]};
   const out=[];for(let n=0;n<2;n++){window.__off=0;window.TAL_step(T.S().daily.t.indexOf(id));window.__off=1000;O.showMap();out.push(T.S().daily.t.slice());}
   const d=T.S().daily;return {out,in:d.t.includes(id),n:d.t.length,qn:d.quickN||{},qk:d.quickKinds||[],q:d.q||[],hid:T.kindHidden(id)};});
  ok('#3127 two quick leaves of a parent rw: step keep it in the path (moved to the end, not counted, not hidden, not swapped) and it is offered again',r.in&&r.n===3&&!Object.keys(r.qn).length&&!r.qk.length&&!r.q.length&&!r.hid&&r.out.every(t=>t.includes('rw:0x')&&t.length===3),JSON.stringify(r)); }
 { // #3127 a kind quick-backed twice stays out of every NEW path of the day (newDay x30, every group via chooseDay, math too)
  const r=await p.evaluate(()=>{const T=window.TAL,O=window.OREN;const fresh=()=>{T.S().daily={d:O.today(),t:[],done:[],claimed:0,ch:'plan',cr:[],quickKinds:['story','math'],quickN:{story:2,math:2}};};
   const sanity=T.dailyPool().some(x=>/^story-/.test(x));let bad=0,badM=0;
   for(let i=0;i<30;i++){fresh();T.newDay();const d=T.S().daily;bad+=d.t.filter(x=>/^story-/.test(x)).length;badM+=d.t.filter(x=>x==='math').length;}
   (T.GROUPS||[]).forEach(g=>{for(let i=0;i<6;i++){fresh();T.chooseDay(g.id,null,1);const d=T.S().daily;bad+=d.t.filter(x=>/^story-/.test(x)).length;badM+=d.t.filter(x=>x==='math').length;}});
   return {sanity,bad,badM};});
  ok('#3127 after two quick backs of story (and math) no new path of the day holds that kind (newDay x30 + every group)',r.sanity&&r.bad===0&&r.badM===0,JSON.stringify(r)); }
 { // #3127 two stories in one path: the second quick back hides the kind and the OTHER open story is swapped out too (fake clock)
  const r=await p.evaluate(()=>{const T=window.TAL,O=window.OREN,st=T.dailyPool().filter(x=>/^story-/.test(x)),o=T.dailyPool().filter(x=>!/^story-/.test(x));
   const s1=st[0],s2=st[1],a=o[0],b=o[1];window.__off=0;T.S().daily={d:O.today(),t:[s1,a,s2,b],done:[0,0,0,0],claimed:0,ch:'plan',cr:[]};
   T.quickBack(s1,1000);T.quickBack(s2,1000);const d=T.S().daily;return {hidden:T.kindHidden(s1),t:d.t,stories:d.t.filter(x=>/^story-/.test(x)).length,len:d.t.length,two:!!s2};});
  ok('#3127 two stories in one path: after the second quick back no story is left in the path',r.two&&r.hidden&&r.stories===0&&r.len===4,JSON.stringify(r)); }
 await p.evaluate(()=>{const T=window.TAL,O=window.OREN,id=window.__ids[1];T.S().daily={d:O.today(),t:[id],done:[0],claimed:0,ch:'plan',cr:[]};window.__bk.length=0;window.TAL_step(0);window.__off=20000;});
 await p.evaluate(()=>window.__bk[0]());
 ok('#3127 a mission left after 5+ s stays on the path',await p.evaluate(()=>{const d=window.TAL.S().daily;return d.t[0]===window.__ids[1]&&!(d.q||[]).length;}));
 await p.evaluate(()=>{const T=window.TAL,L=window.LEARN;window.__off=0;const keys=['a','b','c'];L.pickItem=(bk,c)=>({item:c.slice().sort((x,y)=>x.k<y.k?-1:1)[0]});
  const mk=()=>{const k=keys[Math.floor(Math.random()*3)];return {pr:'q'+k,opts:['1','2'],ans:0,key:k};};
  const show=()=>{T.quiz({id:'t732',title:'t',n:2,pool:1,gen:mk,back(){}});return document.querySelector('#sTal .tqc').textContent;};
  window.__f=[show(),show()];});
 ok('#732 a due question asked today is not asked again while others exist',await p.evaluate(()=>window.__f[0]!==window.__f[1]),await p.evaluate(()=>window.__f.join()));
 ok('no errors',!errs.length,errs.join('|'));await b.close();L.finish('day-path-'+L.variant,res);})();
