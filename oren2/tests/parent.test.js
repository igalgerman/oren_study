// clock-ok: (#2661) dates here are relative to the same real clock the page uses (yesterday, tomorrow, now), so no calendar day is assumed
// Users, parent password, permissions, parts on/off, gradual unlock, skip/reset, messages, plan, reset.
const L = require('./lib');
const {chromium}=require('playwright');const URL=L.URL;const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const VP=process.argv[2]==='phone'?{viewport:{width:390,height:844},isMobile:true,hasTouch:true}:{viewport:{width:1366,height:720}};
const res=[];const ok=(n,c,i='')=>res.push((c?'PASS ':'FAIL ')+n+(i?' — '+i:''));
(async()=>{const b=await chromium.launch();const ctx=await b.newContext(VP);
 await ctx.addInitScript(()=>{try{localStorage.clear()}catch(e){};window.__fast=true;setInterval(()=>{const c=document.querySelector('#ov:not([hidden]) .pchoice .ucard.par');if(c)c.click();},80);window.__ps={dictation:'prompt',db:'granted',user:'granted'};
   window.claude={use:async n=>n==='permissions'?{state:async x=>x?(window.__ps[x]||'unavailable'):{...window.__ps},request:async()=>{window.__req=(window.__req||0)+1;for(const k in window.__ps)if(window.__ps[k]==='prompt')window.__ps[k]='granted';return {...window.__ps};},manage:async()=>{}}
     :n==='dictation'?{onFinal(){},onPartial(){},onState(){},start:async()=>{},stop(){}}:null};});
 const p=await ctx.newPage();const errs=[];p.on('pageerror',e=>errs.push(e.message));p.on('console',m=>{if(m.type()==='error'&&!/fonts|ERR_|Failed to load/.test(m.text()))errs.push('console: '+m.text());});
 const shot=n=>L.shot(p,{path:L.SHOTDIR+'/u-'+(process.argv[2]||'d')+'-'+n+'.png'});
 await p.goto(URL);await L.noCoach(p);await sleep(600);
 ok('start: two user cards',await p.locator('.users .ucard').count()===2);await shot('start');
 // first parent login = create password
 await p.click('.ucard.par');await sleep(150);ok('first time asks to create password',(await p.textContent('#ov h2')).includes('יצירת'));
 /* #1736 the login focuses the first field by itself, but not when the second one already has the focus (the typed text went to the wrong field under load) */
 { const f=await p.evaluate(async()=>{window.TAL_parentGate();document.querySelector('#pw2').focus();await new Promise(r=>setTimeout(r,300));return (document.activeElement||{}).id;});
   ok('#1736 login: the first field does not take the focus back from the second one',f==='pw2',f);}
 await p.fill('#pw1','ab');await p.fill('#pw2','ab');await p.keyboard.press('Enter');await sleep(100);ok('short password rejected',(await p.textContent('#pgErr')).length>0);
 await p.fill('#pw1','sod1234');await p.fill('#pw2','sod1234');await p.keyboard.press('Enter');await sleep(400);
 ok('panel opens after creating password',await p.evaluate(()=>!document.querySelector('#sPar').hidden));
 ok('password stored as hash',await p.evaluate(()=>/^[0-9a-f]{64}$/.test(window.TAL.S().set.pw)));
 await sleep(300);await p.evaluate(()=>window.TAL.parentPanel('more'));await sleep(300);ok('settings warn about pending permission (#359: on top of "הגדרות ועוד")',await p.locator('.pwarn',{hasText:'הרשאות'}).count()===1);await shot('sum');
 for(const t of ['perm','parts','prog','rem','set']){await p.evaluate(t=>window.TAL.parentPanel(t),t);await sleep(250);await shot(t);}
 // permissions
 await p.evaluate(()=>window.TAL.parentPanel('perm'));await sleep(300);const rows=await p.locator('#sPar .pst').allTextContents();ok('permission rows shown',rows.length>=3,rows.join(','));
 await p.locator('#sPar .bigbtn',{hasText:'אפשרו'}).click();await sleep(400);ok('request-all called and states refreshed',await p.evaluate(()=>window.__req===1&&window.__ps.dictation==='granted'));
 ok('after grant: all-approved note',(await p.textContent('#sPar')).includes('כל ההרשאות מאושרות'));
 // exit and wrong password
 await p.locator('#sPar .bigbtn',{hasText:'יציאה'}).click();await sleep(300);
 ok('#1005 exit lands on home, and the home has NO parent button (the parent enters from the first screen)',await p.evaluate(()=>!document.querySelector('#sHome').hidden)&&await p.locator('#sHome .parbtn').count()===0);
 await p.evaluate(()=>window.OREN.showJourney());ok('the math world screen has no reset button (#1003: no journey screen)',await p.locator('#sWorld .reset').count()===0&&await p.locator('#sMap').count()===0);await p.evaluate(()=>window.OREN.showMap());
 await p.evaluate(()=>window.TAL_parentGate());await sleep(150);await p.fill('#pw1','nope');await p.keyboard.press('Enter');await sleep(150);ok('wrong password refused',(await p.textContent('#pgErr')).includes('שגויה')&&await p.evaluate(()=>document.querySelector('#sPar').hidden));
 // forgot (#6142)
 const ask=async()=>{const m=(await p.textContent('#ov .sub')).match(/(\d+) × (\d+)/);return {q:m[0],a:String(m[1]*m[2])};};
 await p.click('.plink');await sleep(100);const q1=await ask();await p.fill('#fq',String(+q1.a+1));await p.keyboard.press('Enter');await sleep(100);
 ok('forgot: wrong answer refused and a new question shown',(await p.textContent('#pgErr')).includes('לא')&&(await ask()).q!==q1.q);
 await p.fill('#fq',(await ask()).a);await p.keyboard.press('Enter');await sleep(100);ok('forgot: on to a new password',(await p.textContent('#ov h2')).includes('יצירת'));
 await p.locator('#ov .bigbtn',{hasText:'ביטול'}).click();await p.evaluate(()=>window.TAL_parentGate());await sleep(150);
 ok('forgot: cancel keeps the old password',(await p.textContent('#ov h2')).includes('כניסת'));
 await p.fill('#pw1','sod1234');await p.keyboard.press('Enter');await sleep(400);ok('old password still works',await p.evaluate(()=>!document.querySelector('#sPar').hidden&&!window.TAL.S().set.pwReset));
 await p.locator('#sPar .bigbtn',{hasText:'יציאה'}).click();await sleep(300);await p.evaluate(()=>window.TAL_parentGate());await sleep(150);
 await p.click('.plink');await sleep(100);await p.fill('#fq',(await ask()).a);await p.keyboard.press('Enter');await sleep(100);
 await p.fill('#pw1','new123');await p.fill('#pw2','new123');await p.keyboard.press('Enter');await sleep(300);ok('new password works',await p.evaluate(()=>!document.querySelector('#sPar').hidden));
 ok('parent panel shows when the password was reset',await p.locator('#sPar .pwreset').count()===1);
 // #6142: three wrong answers close the reset, also after a reload (same page state, so the block is read from storage)
 await p.locator('#sPar .bigbtn',{hasText:'יציאה'}).click();await sleep(300);await p.evaluate(()=>window.TAL_parentGate());await sleep(150);await p.click('.plink');await sleep(100);
 for(let k=0;k<3;k++){await p.fill('#fq','1');await p.keyboard.press('Enter');await sleep(100);}
 ok('forgot: closed after three wrong answers',await p.locator('#fq').count()===0);
 {const c2=await b.newContext(VP);const p2=await c2.newPage();await c2.addInitScript(()=>{window.__fast=true;});await p2.goto(URL);await L.noCoach(p2);await sleep(600);
  await p2.evaluate(()=>{window.TAL.S().set.pw='x';localStorage.setItem('oren4-fg',JSON.stringify({until:Date.now()+600000}));});await p2.evaluate(()=>window.OREN.persist());await p2.reload();await sleep(600);
  await p2.evaluate(()=>window.TAL_parentGate());await sleep(150);await p2.click('.plink');await sleep(100);ok('forgot: still closed after a reload',await p2.locator('#fq').count()===0&&(await p2.textContent('#ov .sub')).includes('שוב בעוד'));await c2.close();}
 await p.locator('#ov .bigbtn',{hasText:'ביטול'}).click();await p.evaluate(()=>localStorage.removeItem('oren4-fg'));
 await p.evaluate(()=>window.TAL.parentPanel('day'));await sleep(300);
 // parts: disable building, activity, world
 const r1=await p.evaluate(async()=>{const T=window.TAL,O=window.OREN,st=T.S().set;st.hide.lab=1;st.offA['read-first']=1;st.offW.add=1;T.S().prof=null;
   T.openHub();await new Promise(r=>setTimeout(r,200));const wiz=!!document.querySelector('.profg');
   for(let k=0;k<2;k++){document.querySelector('.pfb').click();await new Promise(r=>setTimeout(r,80));}
   const prof=JSON.stringify(T.S().prof);document.querySelector('#sTal .bigbtn').click();await new Promise(r=>setTimeout(r,250));
   const head=!!document.querySelector('.hhead .hbub');const fav=!!document.querySelector('.gdoor.fav');const names=[];T.GROUPS.forEach(g=>{T.openGroup(g);document.querySelectorAll('#sTal .bld .nm').forEach(e=>names.push(e.textContent));});
   T.openBuilding(T.BUILD.find(b=>b.id==='read'));const acts=[...document.querySelectorAll('.actc .an')].map(e=>e.textContent);
   const s0=O.save.s;O.save.s={...s0};O.WORLDS.forEach(w=>{if(w.id!=='fin')O.save.s[w.levels[0].id]=1;});/* G5 (#98): 0-star worlds are hidden anyway: give each a star */O.WORLDS.forEach(w=>{O.save.story[w.id+'-in']=1;});O.showJourney();await new Promise(r=>setTimeout(r,200));/* #1003: a world the parent switched off is neither the entry world nor a tile on the world screen */const offName=O.WORLDS.find(w=>w.id==='add').name;const hiddenCards=(document.querySelector('#sWorld h1').textContent!==offName&&![...document.querySelectorAll('#sWorld .worlds > .wcard2 .nm')].some(n=>n.textContent===offName))?1:0;O.save.s=s0;
   const d=T.dailyEnsure();return {wiz,prof,lab:names.some(n=>n.replace(/[\u0591-\u05C7]/g,'')==='המעבדה'),head,fav,first:acts.some(a=>a.includes('אוֹת רִאשׁוֹנָה')),hiddenCards,daily:d.t.some(id=>id.startsWith('sci-')||id==='read-first')};});
 ok('profile wizard on first hub visit (no animal: the friend is the studio pet)',r1.wiz&&r1.prof.includes('love')&&!r1.prof.includes('"an"'),r1.prof);ok('favourite door marked',r1.fav);
 ok('disabled building hidden',!r1.lab);ok('disabled activity hidden',!r1.first);ok('disabled world hidden on map',r1.hiddenCards===1);ok('daily missions skip disabled parts',!r1.daily);
 await shot('hubp');
 // gradual
 const r2=await p.evaluate(async()=>{const T=window.TAL,st=T.S().set;st.hide={};st.offA={};st.grad={on:1,every:2,base:(window.OREN.save.days||[]).length,extra:0,seen:2};T.openHub();await new Promise(r=>setTimeout(r,150));
   const stt=T.BUILD.map(b=>T.bState(b));const locked=stt.filter(x=>x!=='on').length,open=stt.filter(x=>x==='on').length;const lb=T.BUILD.filter(b=>T.bState(b)!=='on');const lbl='🔒 '+T.bState(lb[0]).lock;
   window.TAL_locked(lb[3]);await new Promise(r=>setTimeout(r,100));const ov=!document.querySelector('#ov').hidden;return {locked,open,lbl,ov};});
 ok('gradual: 2 open, rest locked',r2.open===2&&r2.locked===12,JSON.stringify(r2));
 await shot('locked');await p.locator('#ov .bigbtn',{hasText:'פּוֹתֵחַ'}).click();await sleep(150);await p.fill('#pw1','new123');await p.keyboard.press('Enter');await sleep(300);
 ok('parent opens a locked building on request',await p.evaluate(()=>window.TAL.BUILD.filter(b=>window.TAL.bState(b)==='on').length)===3);
 ok('new building celebrated',await p.evaluate(()=>(window.TAL.S().set.grad.seen|0)===3));
 await p.evaluate(()=>{window.TAL.S().set.grad.on=0;});
 // progress: skip & reset world
 const r3=await p.evaluate(()=>{const T=window.TAL,O=window.OREN;T.parentPanel('skip');/* #720 the world skip lives in the one skip section */const ws=[...document.querySelectorAll('#sPar .psec')].find(x=>x.querySelector('h3').textContent==='דילוג על עולם בחשבון');const sk=ws.querySelectorAll('.prow')[1].querySelector('.pchip');sk.click();sk.click();
   const w=O.WORLDS[1];const done=w.levels.every(l=>O.stars(l.id)>0);T.parentPanel('prog');const row2=document.querySelectorAll('#sPar .psec')[0].querySelectorAll('.prow')[1];const rs=row2.querySelectorAll('.practs .pchip')[0];rs.click();rs.click();const cleared=w.levels.every(l=>!O.stars(l.id));return {done,cleared};});
 ok('skip world marks levels',r3.done);ok('reset world clears stars',r3.cleared);
 // #413: one way to message (the old 💌 tab is merged into "reminder and message")
 const m1=await p.evaluate(()=>{window.TAL.parentPanel('more');const sm=[...document.querySelectorAll('#sPar summary')].map(x=>x.textContent);return {sm,old:sm.filter(x=>/הודעה/.test(x)),chk:typeof window.TAL.checkMsg};});
 ok('#413 one message entry in the panel (old message tab gone)',m1.old.length===1&&/תזכורת/.test(m1.old[0])&&m1.chk==='undefined',JSON.stringify(m1));
 await p.evaluate(()=>{window.TAL.S().set.msg={text:'old',t:Date.now(),seen:0};});await p.locator('#sPar .bigbtn',{hasText:'יציאה'}).click();await sleep(1200);
 ok('#413 an old-style message is not shown a second way',await p.evaluate(()=>!document.querySelector('.pmsg')));
 await p.evaluate(()=>window.HEALTH.check());
 ok('#1366 the old set.msg key is deleted from the save',await p.evaluate(()=>window.TAL.S().set.msg===undefined));
 // daily swap
 ok('kid home has no swap buttons (simple)',await p.evaluate(()=>{window.OREN.showMap();return document.querySelectorAll('#sHome .dsw,#sHome .merow').length===0;}));
 // call parents when permission is not granted
 const r6=await p.evaluate(async()=>{window.__ps.dictation='prompt';window.TAL.ACT['read-voice'].run(()=>{});await new Promise(r=>setTimeout(r,400));return !document.querySelector('#ov').hidden&&document.querySelector('#ov h2').textContent;});
 ok('kid told to call parents for microphone',String(r6).includes('קְרָא'),String(r6));await shot('callp');
 await p.locator('#ov .bigbtn',{hasText:'הוֹרֶה'}).click();await sleep(100);await p.fill('#pw1','new123');await p.keyboard.press('Enter');await sleep(300);ok('parent approves → permission requested',await p.evaluate(()=>window.__ps.dictation==='granted'&&window.__req>=2));
 // reset keeps password & profile
 const r7=await p.evaluate(()=>{const pw=window.TAL.S().set.pw;window.TAL.parentPanel('prog');const b=[...document.querySelectorAll('#sPar .pchip')].find(x=>x.textContent.includes('איפוס כל'));b.click();b.click();const s=window.OREN.save;return {pw:s.set&&s.set.pw===pw,prof:!!s.prof,gems:s.gems|0,tl:Object.keys(s.tl||{}).length};});
 ok('full reset keeps password+profile, wipes progress',r7.pw&&r7.prof&&r7.gems===0&&r7.tl===0,JSON.stringify(r7));
 const r8=await p.evaluate(async()=>{const T=window.TAL,O=window.OREN;T.S().set.plan=['math','read','mind'];delete T.S().daily;O.showMap();await new Promise(r=>setTimeout(r,300));
   const steps=document.querySelector('.today .lmap .lvl.cur')?T.S().daily.t.length:0;/* #677 the map instead of step circles */const d=T.S().daily;const ok2=d.t[0]==='math'&&T.ACT[d.t[1]].b.id==='read'&&T.ACT[d.t[2]].b.id==='mind';
   const doors=document.querySelectorAll('#sHome .door').length;T.openHub();await new Promise(r=>setTimeout(r,200));const groups=document.querySelectorAll('.gdoor').length;
   const homeBtn=!document.querySelector('#btnHome').hidden;T.openBuilding(T.BUILD[0]);await new Promise(r=>setTimeout(r,100));const homeBtn2=!document.querySelector('#btnHome').hidden;document.querySelector('#btnHome').click();await new Promise(r=>setTimeout(r,200));
   const back=!document.querySelector('#sHome').hidden;document.querySelector('.today .bigbtn').click();await new Promise(r=>setTimeout(r,300));const math=!document.querySelector('#sPlay').hidden||!document.querySelector('#sLearn').hidden||!document.querySelector('#sWorld').hidden;
   window.TAL.parentPanel('voice');const v=document.querySelector('#sPar').textContent.includes('Kore');window.TAL.parentPanel('tmpl');const pl=document.querySelectorAll('#sPar .plrow').length;
   return {steps,ok2,doors,groups,homeBtn,homeBtn2,back,math,v,pl};});
 ok('home: plan respected, no doors on home (inside "something else"), grouped city, home button, continue starts math, voice+plan tabs',r8.steps===3&&r8.ok2&&r8.doors===0&&r8.groups===4&&!r8.homeBtn&&r8.homeBtn2&&r8.back&&r8.math&&r8.v&&r8.pl===3,JSON.stringify(r8));
 await p.evaluate(()=>{window.TAL.parentPanel('voice');});await sleep(200);await shot('voice');await p.evaluate(()=>{window.OREN.showMap();});await sleep(300);await shot('home');
 // #7 simplicity P2: the parent panel (G8: one action per row, details on tap, no prose by default, hide empty sections)
 const vis=e=>!!e&&e.checkVisibility();
 const s1=await p.evaluate(()=>{const T=window.TAL,O=window.OREN;T.S().time[O.today()]=1260;T.parentPanel('sum');const b=document.querySelector('#sPar .pbody');
   const tot=(b.querySelector('.pday .pdtot')||{}).textContent||'';const tiles=!!b.querySelector('.ptiles');T.parentPanel('more');const det=[...document.querySelectorAll('#sPar details.pdet')].find(d=>/פירוט מלא/.test(d.querySelector('summary').textContent));
   return {tot,tiles,det:!!det,open:det&&det.open};});
 ok('#359 the day view: today\'s minutes on top; the full detail is a closed section under "הגדרות ועוד"',/21 דק/.test(s1.tot)&&!s1.tiles&&s1.det&&!s1.open,JSON.stringify(s1));
 const s2=await p.evaluate(()=>{window.TAL.parentPanel('try');const d=document.querySelector('#sPar details[open] .pdin');const bs=[...d.querySelectorAll('button')].filter(x=>x.checkVisibility());return bs.map(x=>x.textContent.trim());});
 ok('P2 try: just 2 buttons "לשחק כהורה" / "להתחיל מחדש"',s2.length===2&&s2[0].includes('לשחק כהורה')&&s2[1].includes('להתחיל מחדש'),JSON.stringify(s2));
 const s2b=await p.evaluate(async()=>{const O=window.OREN;localStorage.setItem('oren4-v1-parent',JSON.stringify(Object.assign({},O.save,{gems:3})));
   [...document.querySelectorAll('#sPar .pdin button')].find(x=>x.textContent.includes('להתחיל מחדש'))?.click();await new Promise(r=>setTimeout(r,200));const r={pp:O.isParentPlay,gems:O.save.gems};O.parentPlay(false);return r;});
 ok('P2 try: "להתחיל מחדש" enters a fresh parent user',s2b.pp&&s2b.gems===500,JSON.stringify(s2b));
 const s3=await p.evaluate(()=>{const T=window.TAL;T.parentPanel('parts');const sec=[...document.querySelectorAll('#sPar .psec')].find(x=>x.querySelector('h3').textContent==='בניינים ופעילויות');
   const rows=[...sec.querySelectorAll('.pbld')];const chipsVis=[...sec.querySelectorAll('.pacts .pchip')].filter(x=>x.checkVisibility()).length;const togs=rows.map(r=>r.querySelectorAll(':scope > .pchip').length);
   rows[0]?.querySelector('.pbn')?.click();const sec2=[...document.querySelectorAll('#sPar .psec')].find(x=>x.querySelector('h3').textContent==='בניינים ופעילויות');
   const after=[...sec2.querySelectorAll('.pacts .pchip')].filter(x=>x.checkVisibility()).length;return {n:rows.length,b:T.BUILD.length,togs,chipsVis,after,first:T.BUILD[0].acts.length};});
 ok('P2 parts: one toggle per building, activity chips only after tapping the building',s3.n===s3.b&&s3.togs.every(x=>x===1)&&s3.chipsVis===0&&s3.after===s3.first,JSON.stringify(s3));
 const s3m=await p.evaluate(()=>{window.TAL.parentPanel('parts');const rows=[...document.querySelectorAll('#sPar .pbld')],i=window.TAL.BUILD.findIndex(b=>b.id==='music');const nt=rows[i]?[...rows[i].querySelectorAll('.pacts .pnote')].map(x=>x.textContent):[];
   return {i,nt,others:rows.filter((r,k)=>k!==i).reduce((n,r)=>n+r.querySelectorAll('.pacts .pnote').length,0)};});
 ok('#3054 parts: the music building says the theory opens after 3 good play rounds (and no other building has this note)',s3m.i>=0&&s3m.nt.length===1&&/3/.test(s3m.nt[0])&&s3m.others===0,JSON.stringify(s3m));
 const s4=await p.evaluate(()=>{window.TAL.parentPanel('prog');const rows=[...document.querySelectorAll('#sPar .psec .prow')].filter(r=>r.querySelector('.pmore'));const vis=rows.map(r=>[...r.querySelectorAll('button')].filter(x=>x.checkVisibility()).length);
   const resets=[...document.querySelectorAll('#sPar button')].filter(x=>x.checkVisibility()&&/איפוס/.test(x.textContent));const all=[...document.querySelectorAll('#sPar .pbody button')].filter(x=>x.checkVisibility());
   rows[0]?.querySelector('.pmore')?.click();const r0=[...document.querySelectorAll('#sPar .psec .prow')].filter(r=>r.querySelector('.pmore'))[0];
   return {rows:rows.length,vis,resets:resets.map(x=>x.textContent),last:(all[all.length-1]||{}).textContent||'',opened:[...(r0||document.createElement('i')).querySelectorAll('button')].filter(x=>x.checkVisibility()).map(x=>x.textContent)};});
 ok('P2 prog (#720: skip moved out): one "⋯" per row, the reset behind it, one reset at the bottom',s4.rows>=10&&s4.vis.every(x=>x===1)&&s4.resets.length===1&&s4.last.includes('איפוס כל')&&!s4.opened.some(t=>t.includes('דילוג'))&&s4.opened.some(t=>t.includes('איפוס')),JSON.stringify(s4));
 const s5=await p.evaluate(()=>{window.TAL.parentPanel('voice');const d=document.querySelector('#sPar details[open] .pdin');const help=d&&d.querySelector('details.pdet');const notes=[...(d||document).querySelectorAll('.pnote')].filter(x=>x.checkVisibility()).length;
   return {help:help&&help.querySelector('summary').textContent,open:help&&help.open,notes,inHelp:help&&help.querySelectorAll('.pnote').length};});
 ok('P2 voice: explanation in a closed "עזרה"',s5.help&&s5.help.includes('עזרה')&&!s5.open&&s5.notes===0&&s5.inHelp>=1,JSON.stringify(s5));
 const s6=await p.evaluate(()=>{const c=window.claude;window.__site=1;delete window.claude;window.TAL.parentPanel('more');const t=[...document.querySelectorAll('#sPar summary')].map(x=>x.textContent);window.claude=c;
   window.TAL.parentPanel('more');const t2=[...document.querySelectorAll('#sPar summary')].map(x=>x.textContent);delete window.__site;return {site:t.some(x=>x.includes('הרשאות')),app:t2.some(x=>x.includes('הרשאות'))};});
 ok('P2 perm: hidden on the website (nothing to approve), shown inside Claude',!s6.site&&s6.app,JSON.stringify(s6));
 const s7=await p.evaluate(()=>{const P=window.TAL.parentPanel;P('day');const day=document.querySelector('#sPar .pbody').textContent;P('more');const sm=[...document.querySelectorAll('#sPar summary')].map(x=>x.textContent).join('|');
   P('health');const hs=!!document.querySelector('#sPar details[open] .psec')&&/הפסקות, ארוחות/.test(document.querySelector('#sPar details[open]').textContent);P('read');const rd=/קורא לבד/.test((document.querySelector('#sPar details[open]')||{}).textContent||'');
   return {dayHealth:/הפסקות, ארוחות/.test(day),dayRead:/קורא לבד/.test(day),dayRem:/תזכורת לנועם/.test(day),sm,hs,rd};});
 ok('#359 day: break/meal settings, reading level and reminders are under settings, not on the day view',!s7.dayHealth&&!s7.dayRead&&!s7.dayRem&&/תזכורת/.test(s7.sm)&&s7.hs&&s7.rd,JSON.stringify(s7));
 // #61: suggestions from what the system learned (1-3 plain lines, hidden when there is nothing; one button where the action is obvious)
 const s9=await p.evaluate(()=>{const P=window.PDAY,T=window.TAL,pool=T.dailyPool();const by=t=>pool.find(id=>P.topOf(id)===t&&!/^ln-/.test(id));const ids={r:by('readg'),e:by('explore'),c:by('create')};
   const row=(id,ok,n)=>[600,id,1,ok,n,0,'c'];const tops=['math','readg','explore','create'];
   const kinds=(days,t)=>P.suggest(days,t||tops).map(x=>x.k+':'+x.tp);
   return {ids,none:kinds([]),hard:kinds([[row(ids.r,2,8),row('math',5,6),row(ids.e,3,4),row(ids.c,0,0)]]),easy:kinds([[row('lv:a1',10,10),row(ids.r,6,8)],[row('math',9,10),row(ids.e,4,6),row(ids.c,0,0)]]),
     miss:kinds([[row('math',6,8),row(ids.r,6,8)],[row(ids.e,0,0)]]),few:kinds([[row('math',1,1),row(ids.r,0,2),row(ids.e,0,0),row(ids.c,0,0)]]),
     max:P.suggest([[row('math',20,20),row(ids.r,1,8),row(ids.e,1,8)]],tops).length,skip:kinds([[row('math',6,8),row(ids.r,6,8),row(ids.e,0,0,),[600,ids.c,0,0,0,0,'p']]])};});
 ok('#61 no data: no suggestions',s9.none.length===0,JSON.stringify(s9.none));
 ok('#61 too hard: a topic under 60% (5+ answers this week)',s9.hard.join()==='hard:readg',JSON.stringify(s9.hard));
 ok('#61 too easy: a topic at 90%+ (10+ answers this week)',s9.easy.join()==='easy:math',JSON.stringify(s9.easy));
 ok('#61 not played: a topic with no play this week',s9.miss.join()==='miss:create',JSON.stringify(s9.miss));
 ok('#61 too few answers: no easy/hard guess',s9.few.length===0,JSON.stringify(s9.few));
 ok('#61 at most 3 suggestions',s9.max===3,String(s9.max));
 ok('#61 a parent skip is not play',s9.skip.join()==='miss:create',JSON.stringify(s9.skip));
 const s10=await p.evaluate(ids=>{const O=window.OREN,T=window.TAL,P=window.PDAY;const sv=O.realSave;const keep=JSON.stringify({a:sv.alog,d:T.S().daily,pc:(sv.set||{}).pc});
   const dk=b=>{const x=new Date();x.setDate(x.getDate()-b);return x.getFullYear()+'-'+String(x.getMonth()+1).padStart(2,'0')+'-'+String(x.getDate()).padStart(2,'0');};
   sv.alog={};T.S().daily={d:O.today(),t:['math',ids.r],done:[0,0],ch:'math',cr:[]};T.parentPanel('day');const empty=!document.querySelector('#sPar .pdsug');
   sv.alog[dk(1)]={a:{},s:0,k:{},e:[[600,'math',3,10,10,0,'c'],[620,ids.r,1,2,8,0,'c'],[640,ids.e,3,4,5,0,'c']]};sv.alog[O.today()]={a:{},s:0,k:{},e:[[600,'lv:x',3,5,5,0,'c']]};
   T.parentPanel('day');const el=document.querySelector('#sPar .pdsug');const its=el?[...el.querySelectorAll('.pdsugi')].map(x=>x.textContent):[];
   const btns=el?[...el.querySelectorAll('button')].map(x=>x.textContent):[];return {empty,its,btns,before:keep};},s9.ids);
 ok('#61 the block is hidden when there is nothing to suggest',s10.empty);
 ok('#61 the panel shows 1-3 plain lines: hard, easy, not played',s10.its.length===3&&/קשה לו/.test(s10.its[0])&&/קל לו/.test(s10.its[1])&&/לא שיחק/.test(s10.its[2])&&!s10.its.join('').match(/[ְ-ׇ]/),JSON.stringify(s10.its));
 ok('#61 one button where the action is obvious (easy -> he knows it, not played -> add today)',s10.btns.length===2&&/כבר יודע/.test(s10.btns[0])&&/להוסיף/.test(s10.btns[1]),JSON.stringify(s10.btns));
 await p.evaluate(()=>document.querySelector('#sPar .pdsug').scrollIntoView({block:'center'}));await shot('suggest');
 const s11=await p.evaluate(()=>{const P=window.PDAY;const b=[...document.querySelectorAll('#sPar .pdsug button')];b[0].click();const k1=P.cmds().slice(-1)[0];
   [...document.querySelectorAll('#sPar .pdsug button')].find(x=>/להוסיף/.test(x.textContent)).click();const k2=P.cmds().slice(-1)[0];return {k1:k1&&[k1.k,k1.a],k2:k2&&[k2.k,P.topOf(k2.a)]};});
 ok('#61 the buttons send the existing commands (know math, add a create mission)',JSON.stringify(s11.k1)==='["know","math"]'&&JSON.stringify(s11.k2)==='["add","create"]',JSON.stringify(s11));
 await p.evaluate(k=>{const O=window.OREN,T=window.TAL;const x=JSON.parse(k);O.realSave.alog=x.a||{};T.S().daily=x.d;O.realSave.set=O.realSave.set||{};O.realSave.set.pc=x.pc||[];O.persist();},s10.before);
 // #683 words from his own life + #1000: one row per word with a 🔊 (hear, fix the nikud by typing); stored only in the family save; delete removes them
 {const W={n:['דובדבנה','תפוחיה'],p:'נמרודון',f:'חמוצים'};const seen=[];p.on('request',r=>{try{seen.push(decodeURIComponent(r.url())+' '+(r.postData()||''));}catch(e){seen.push(r.url());}});
  const inputs=()=>p.evaluate(()=>[...document.querySelectorAll('#sPar details[open] input')].map(i=>i.value));
  const fill=(vals)=>p.evaluate(v=>{const d=document.querySelector('#sPar details[open]');const i=d.querySelectorAll('input');v.forEach((x,k)=>{if(x!=null)i[k].value=x;});[...d.querySelectorAll('button')].find(x=>/שמירה/.test(x.textContent)).click();},vals);
  const w1=await p.evaluate(()=>{window.TAL.parentPanel('words');const d=document.querySelector('#sPar details[open]');return {open:!!d,title:d&&d.querySelector('summary').textContent,inputs:d?d.querySelectorAll('input').length:0,hear:d?d.querySelectorAll('.pdhear').length:0,del:d?!![...d.querySelectorAll('button')].find(x=>/למחוק/.test(x.textContent)):false};});
  ok('#683 the panel has one optional words section: a name row, pet, food (each with a 🔊), no delete button while empty',w1.open&&w1.inputs===3&&w1.hear===3&&!w1.del,JSON.stringify(w1));
  await fill([W.n[0],W.p,W.f]);await sleep(300);
  const w2=await p.evaluate(()=>{const s=window.OREN.realSave.set.words;return {w:s,ls:localStorage.getItem('oren4-v1')};});
  ok('#683 saved in the family save (set.words): names list, pet, food',!!w2.w&&w2.w.n.join()===W.n[0]&&w2.w.p===W.p&&w2.w.f===W.f,JSON.stringify(w2.w));
  ok('#1000 after a save the form has one empty name row more (a second name)',(await inputs()).join('|')===[W.n[0],'',W.p,W.f].join('|'),JSON.stringify(await inputs()));
  await fill([null,W.n[1]]);await sleep(200);
  const w3=await p.evaluate(()=>{window.TAL.parentPanel('words');const d=document.querySelector('#sPar details[open]');return {v:[...d.querySelectorAll('input')].map(i=>i.value),txt:document.body.innerText,del:!![...d.querySelectorAll('button')].find(x=>/למחוק/.test(x.textContent))};});
  ok('#683 reopened: the inputs show the saved words (one per row) and a delete button appears',w3.v.join('|')===[W.n[0],W.n[1],'',W.p,W.f].join('|')&&w3.del,JSON.stringify(w3.v));
  ok('#683 the words are in input values only, never in page text (the problem report sends page text)',!w3.txt.includes(W.p)&&!w3.txt.includes(W.f)&&!w3.txt.includes('דובדבנה'));
  // #1000 hear each word; fix the nikud by typing it; an empty row says nothing
  const h1=await p.evaluate(()=>{const O=window.OREN,said=[],s0=O.say;O.say=t=>said.push(t);const d=document.querySelector('#sPar details[open]');const rows=[...d.querySelectorAll('.pdwl')];
    const hear=k=>rows[k].querySelector('.pdhear').click();let a;
    try{hear(0);hear(2);hear(3);hear(4);a=said.slice();const pet=rows[3].querySelector('input');pet.value='נִמְרוֹדוֹן';hear(3);}finally{O.say=s0;}return {a,b:said.slice(a.length)};});
  ok('#1000 🔊 says exactly that word, an empty row says nothing, a typed nikud is said as typed (no save needed)',h1.a.join('|')===[W.n[0],W.p].join('|')+'|'+W.f&&h1.b.join('|')==='נִמְרוֹדוֹן',JSON.stringify(h1));
  // #1000 tester: a nikud fix must change what the voice gets (it did not: every spelling of the same letters was sent plain). The real voice path, with the audio
  // player faked: two spellings give two different /api/tts texts, each the word exactly as typed (invented common words, not saved)
  const SP=['סֵפֶר','סַפָּר','שִׁירָה','שִׂירָה'];
  const tts=await p.evaluate(async SP=>{const O=window.OREN,A0=window.Audio,got=[];
    window.Audio=function(u){const a=this;a.src=u;if(/^\/api\/tts\?/.test(u||''))got.push(new URL(u,'https://x.invalid').searchParams.get('t'));a.pause=()=>{a.stop=1;};
      a.play=()=>{setTimeout(()=>{if(a.stop)return;a.onplay&&a.onplay();a.onplaying&&a.onplaying();setTimeout(()=>{if(!a.stop&&a.onended)a.onended();},5);},5);return Promise.resolve();};};
    window.__fast=false;window.__gv.ok=true;const row=[...document.querySelectorAll('#sPar details[open] .pdwl')].find(r=>/חיית/.test(r.textContent)),i=row.querySelector('input'),out=[];
    try{for(const w of SP){i.value=w;const n=got.length;row.querySelector('.pdhear').click();for(let k=0;k<80&&got.length===n;k++)await new Promise(r=>setTimeout(r,25));out.push(got[n]);}}
    finally{O.hush();window.Audio=A0;window.__fast=true;window.__gv.ok=false;}return out;},SP);
  ok('#1000 a nikud fix changes what the voice reads: סֵפֶר / סַפָּר and שִׁירָה / שִׂירָה give two different /api/tts texts, each the word as typed',
    tts.length===4&&tts[0]!==tts[1]&&tts[2]!==tts[3]&&tts.every((t,k)=>t===SP[k].normalize('NFC')),JSON.stringify(tts));
  await fill([null,null,null,'נִמְרוֹדוֹן']);await sleep(200);
  ok('#1000 the fixed nikud is saved and shown again next time',await p.evaluate(()=>window.OREN.realSave.set.words.p==='נִמְרוֹדוֹן'&&[...document.querySelectorAll('#sPar details[open] input')].some(i=>i.value==='נִמְרוֹדוֹן')));
  await p.evaluate(()=>{window.OREN.realSave.set.words={n:['א1','ב1','ג1','ד1','ה1'],p:'x'};window.OREN.persist();window.TAL.parentPanel('words');});
  ok('#1000 five names fill five rows and no empty sixth',(await inputs()).length===7,JSON.stringify(await inputs()));
  await fill(['א'.repeat(80),'  '+W.p+'  ','','','','','']);await sleep(200);
  const w4=await p.evaluate(()=>window.OREN.realSave.set.words);
  ok('#683 trimmed and capped: at most 5 names of 40 characters, an empty field is dropped',w4.n.length===2&&w4.n.every(x=>x.length<=40)&&w4.n[1]===W.p&&!w4.p&&!('f' in w4),JSON.stringify(w4));
  await p.evaluate(()=>{window.TAL.parentPanel('words');const b=[...document.querySelectorAll('#sPar details[open] button')].find(x=>/למחוק/.test(x.textContent));b.click();});await sleep(100);
  ok('#683 delete asks twice: after one tap the words are still there',await p.evaluate(()=>!!window.OREN.realSave.set.words));
  await p.evaluate(()=>{const b=[...document.querySelectorAll('#sPar details[open] button')].find(x=>/בטוחים/.test(x.textContent));b.click();});await sleep(300);
  const w5=await p.evaluate(()=>({w:window.OREN.realSave.set.words,ls:Object.keys(localStorage).map(k=>localStorage.getItem(k)).join('\n'),inputs:[...document.querySelectorAll('#sPar details[open] input')].map(i=>i.value).join('')}));
  ok('#683 delete removes the words: save, browser storage and the form are empty',w5.w===undefined&&!w5.ls.includes(W.p)&&!w5.ls.includes(W.f)&&!w5.ls.includes('דובדבנה')&&!w5.ls.includes('נִמְרוֹדוֹן')&&!w5.inputs);
  ok('#1000 no request carried a word (the voice is stubbed here; the only way out is the 🔊 sentence the voice reads)',!seen.some(x=>x.includes(W.p)||x.includes(W.f)||x.includes('דובדבנה')),seen.filter(x=>x.includes(W.p)).join(' | ').slice(0,200));}

 // ===== #720 the settings list: one skip section, each title once, the rarely used ones (password and backup, reset and diamonds) last
 const m720=await p.evaluate(()=>{window.TAL.parentPanel('more');const t=[...document.querySelectorAll('#sPar .pbody > details > summary')].map(x=>x.textContent.trim());return t;});
 ok('#720 the settings list shows each section title once',m720.length>=10&&new Set(m720).size===m720.length,m720.join(' | '));
 ok('#720 one skip section only (the kid\'s skip and skipping a math world are in it)',m720.filter(x=>x.includes('דילוג')).length===1,m720.join(' | '));
 ok('#720 the rarely used ones sit together at the bottom: password and backup, then reset and diamonds last',m720[m720.length-1].includes('איפוס ויהלומים')&&m720[m720.length-2].includes('סיסמה וגיבוי')&&m720.findIndex(x=>x.includes('דילוג'))<m720.findIndex(x=>x.includes('סיסמה')),m720.join(' | '));
 { const k=await p.evaluate(()=>{window.TAL.parentPanel('skip');const d=document.querySelector('#sPar details[open]');return {kid:!!d.querySelector('.skset'),world:[...d.querySelectorAll('.prow .pchip')].filter(x=>x.textContent.includes('דילוג')).length>=3};});
   ok('#720 inside it: the kid\'s skip setting and one skip button per math world',k.kid&&k.world,JSON.stringify(k)); }
 // ===== #1006 the 'voice not checked yet' warning: first visit at the top of the settings, then in the voice section until the voice is approved
 { const v=await p.evaluate(async()=>{const T=window.TAL,st=T.S().set;delete st.voiceOk;delete st.voiceWarned;const top=()=>[...document.querySelectorAll('#sPar .pbody > .pwarn')].filter(x=>x.textContent.includes('הקול')).length;
     T.parentPanel('more');const first=top();T.parentPanel('more');const second=top();T.parentPanel('voice');const inVoice=document.querySelectorAll('#sPar details[open] .pvwarn').length;
     const okb=[...document.querySelectorAll('#sPar details[open] .bigbtn')].find(x=>x.textContent.includes('אוקי'));okb.click();
     const after=document.querySelectorAll('#sPar .pvwarn').length;T.parentPanel('more');const topAfter=top();return {first,second,inVoice,after,topAfter,ok:!!st.voiceOk};});
   ok('#1006 first visit: the warning tops the settings; second visit: not at the top; the voice section shows it',v.first===1&&v.second===0&&v.inVoice===1,JSON.stringify(v));
   ok('#1006 approved voice: the warning is gone from the voice section and the top',v.ok&&v.after===0&&v.topAfter===0,JSON.stringify(v)); }
 // ===== #685 "ask Dad or Mom": a break from the screen, confirmed by the parent with one tap
 { const a0=await p.evaluate(()=>{const T=window.TAL;return {n:T.ASK.length,nikud:T.ASK.every(x=>/[ְ-ּ]/.test(x.t)&&!/[A-Za-z0-9]/.test(x.t)),uniq:new Set(T.ASK.map(x=>x.k)).size===T.ASK.length};});
   ok('#685 at least 15 at-home tasks, each Hebrew with nikud',a0.n>=15&&a0.nikud&&a0.uniq,JSON.stringify(a0));
   const r=await p.evaluate(async()=>{const T=window.TAL,O=window.OREN,sl=ms=>new Promise(r=>setTimeout(r,ms));localStorage.setItem('oren4-played',O.today());
     const d=T.dailyEnsure();d.t=['math','math'];d.done=[0,0];delete d.ask;d.cr=[];d.ch='math';O.persist();
     const first=T.askInsert(d,true),second=T.askInsert(d,true),n=d.t.filter(x=>/^ask:/.test(x)).length,at=d.t.indexOf(first);
     // one play day = at most one: a second path of the same day (bonus) and a forced second call add nothing
     const g0=O.save.gems|0;
     /* he skips it: no penalty, no reward, nothing waits for the parent */
     d.done=[1,1,0];window.TAL_step(2);await sl(150);const shown=document.querySelector('#sTal .tspec.task .lsent')&&document.querySelector('#sTal .tspec.task .lsent').textContent;
     [...document.querySelectorAll('#sTal .bigbtn')].find(x=>x.textContent.includes('אַחַר כָּךְ')).click();await sl(100);
     const skip={st:d.ask.st,dn:d.done[2],g:(O.save.gems|0)-g0,wait:!!T.askWaiting()};
     /* the next day-state: he does it */
     d.ask={k:d.ask.k,st:'o'};d.done[2]=0;window.TAL_step(2);await sl(150);
     [...document.querySelectorAll('#sTal .bigbtn')].find(x=>x.textContent.includes('סִיַּמְתִּי')).click();await sl(150);
     const done={st:d.ask.st,dn:d.done[2],g:(O.save.gems|0)-g0,wait:!!T.askWaiting(),txt:document.querySelector('#sTal').textContent.includes('כָּל הַכָּבוֹד')};
     return {first,second,n,at,shown,skip,done,len:d.t.length};});
   ok('#685 at most one per play day (a second insert adds nothing), two steps into the path',/^ask:/.test(r.first)&&r.second===null&&r.n===1&&r.at===2,JSON.stringify(r));
   ok('#685 the kid sees the task (nikud) and can skip it with "אחר כך": no reward, nothing waits, no penalty',r.shown&&/[ְ-ּ]/.test(r.shown)&&r.skip.st==='s'&&r.skip.dn===2&&r.skip.g===0&&!r.skip.wait,JSON.stringify(r.skip));
   ok('#685 "סיימתי": the step is done, no reward yet, it waits for the parent',r.done.st==='w'&&r.done.dn===1&&r.done.g===0&&r.done.wait&&r.done.txt,JSON.stringify(r.done));
   // the parent's day view: one tap confirms, then the gems arrive (once)
   const c=await p.evaluate(async()=>{const T=window.TAL,O=window.OREN,sl=ms=>new Promise(r=>setTimeout(r,ms));const g0=O.save.gems|0;T.parentPanel('day');await sl(150);
     const row=document.querySelector('#sPar .pdaskok'),btn=row&&row.querySelector('button');const had=!!btn,txt=row?row.textContent:'';btn.click();await sl(400);
     const st=T.S().daily.ask.st,g1=(O.save.gems|0)-g0;T.parentPanel('day');await sl(150);const gone=!document.querySelector('#sPar .pdaskok');
     window.PDAY.send('askok');await sl(300);const g2=(O.save.gems|0)-g0;return {had,txt,st,g1,gone,g2,gems:T.ASK_GEMS};});
   ok('#685 the parent\'s day view shows the break and one tap confirms it: small reward, once (a second confirm pays nothing)',c.had&&c.st==='ok'&&c.g1===c.gems&&c.g2===c.gems&&c.gone&&/אומר שסיים/.test(c.txt)&&/אדום|עגול|כיסאות|גרביים|מרובע|חלונות|דלתות|רך|ספרים|קטן|משולש|שרואים|קולות|כחולים|מספרים|קל/.test(c.txt),JSON.stringify(c));
   const t2=await p.evaluate(()=>{const T=window.TAL;return [T.stepName('ask:round'),T.stepName('ask:nope')];});
   ok('#685 the parent\'s plan names the break in plain Hebrew',/הפסקה מהמסך/.test(t2[0])&&!/[ְ-ּ]/.test(t2[0]),t2.join(' | '));
 }
 /* #1005 the parent comes in from the FIRST screen, also in the middle of a play day: same password, no button on the kid's home */
 { const c2=await b.newContext(VP);await c2.addInitScript(()=>{window.__fast=true;});   /* #2223 no storage clear here: the init script runs again on the reload, and when sessionStorage was not readable yet it wiped the saved password (the flake). A new context starts empty anyway */
   const q=await c2.newPage();const e2=[];q.on('pageerror',e=>e2.push(e.message));
   await q.goto(URL);await L.noCoach(q);await q.waitForSelector('#sStart .ucard.par');
   await q.click('.ucard.par');await q.waitForSelector('#pw1');await q.fill('#pw1','abcd');await q.fill('#pw2','abcd');await q.press('#pw2','Enter');await q.waitForSelector('.pchoice .ucard.par');await q.click('.pchoice .ucard.par');await q.waitForSelector('#sPar:not([hidden])');
   await q.locator('#sPar .bigbtn',{hasText:'יציאה'}).click();await q.waitForSelector('#sHome:not([hidden])');
   await q.evaluate(()=>window.OREN.showMap());await q.waitForSelector('#sHome [data-act=go]');
   ok('#1005 home of the kid: no parent button anywhere on the screen',await q.locator('#sHome .parbtn, #sHome [aria-label="כניסת הורים"]').count()===0);
   await q.locator('#sHome [data-act=go]').first().evaluate(e=>e.click());   /* mid-day: a mission of the day's path is open */
   await q.waitForFunction(()=>{const s=document.querySelector('.screen:not([hidden])');return s&&s.id!=='sHome'&&s.id!=='sStart';},null,{timeout:15000}).catch(()=>{});
   const mid=await q.evaluate(()=>({scr:(document.querySelector('.screen:not([hidden])')||{}).id,day:!!(window.TAL.S().daily&&window.TAL.S().daily.t)}));
   ok('#1005 a day mission was open before the reload (the middle of a play day)',mid.day&&mid.scr!=='sHome'&&mid.scr!=='sStart',JSON.stringify(mid));
   const saved=await q.waitForFunction(()=>/"pw":"/.test(localStorage.getItem('oren4-v1')||''),null,{timeout:15000}).then(()=>1).catch(()=>0);   /* #2223 the saved password is in the store before the reload */
   ok('#1005 the password is saved before the mid-day reload',saved===1);
   await q.reload();await q.waitForSelector('#sStart:not([hidden]) .ucard.par');
   ok('#1005 mid-day reload: the first screen shows the parent card',await q.locator('#sStart .ucard.par').count()===1,JSON.stringify(mid));
   await q.click('#sStart .ucard.par');await q.waitForSelector('#pw1');
   /* #2223 wait for the card to settle on its login heading (no fixed sleep); a create card never gets it, so the check below still fails then */
   const head=await q.waitForFunction(()=>{const h=document.querySelector('#ov .plog h2');return h&&/כניסת הורה|יצירת משתמש הורה/.test(h.textContent)?h.textContent:null;},null,{timeout:15000}).then(h=>h.jsonValue()).catch(()=>'no heading');
   ok('#1005 mid-day: the same password is asked (login, not create)',head==='כניסת הורה'&&await q.locator('#pw2').count()===0,'heading='+head);
   await L.parentLogin(q,()=>q.click('#sStart .ucard.par'),'.pchoice .ucard.par');   /* #1736 the shared login helper (waits for the screen, retries once, prints the state if it fails) */
   await q.locator('.pchoice .ucard.par').first().click();
   ok('#1005 mid-day: the parent panel opens from the first screen with the same password',await q.evaluate(()=>!document.querySelector('#sPar').hidden));
   ok('#1005 no JS errors on the first-screen entry',!e2.length,e2.slice(0,3).join(' | '));await c2.close(); }
 ok('no JS errors',!errs.length,errs.slice(0,5).join(' | '));
 await b.close();L.finish('parent-'+L.variant,res);})();
