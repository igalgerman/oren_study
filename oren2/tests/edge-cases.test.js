// Edge cases of the math game: real-speed transitions, blocked storage, migration, merge rules, key spam, timers, reduced motion, cloud size.
const L = require('./lib');
const {chromium}=require('playwright');
const URL=L.URL;
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const results=[];const ok=(name,cond,info='')=>results.push((cond?'PASS ':'FAIL ')+name+(info?' — '+info:''));
async function page(b,opts={},init){const ctx=await b.newContext({viewport:{width:1366,height:650},...opts});await ctx.addInitScript(()=>{window.TAL_noHome=true;/* #89: the helper's random 'explain how you did it' card (HELP.teach) is held back, it is random and blocks the test */setInterval(()=>{try{const s=window.__oren4&&window.__oren4.save;if(s){s.help=s.help||{items:{},tb:[]};s.help.tday='9999-12-31';}}catch(e){}},100);});if(init)await ctx.addInitScript(init);const p=await ctx.newPage();p.errs=[];p.on('pageerror',e=>p.errs.push(e.message));p.on('console',m=>{if(m.type()==='error'&&!/fonts|ERR_/.test(m.text()))p.errs.push(m.text())});await p.goto(URL);await p.evaluate(()=>{if(window.HELP&&HELP.cfg){HELP.cfg.teachP=0;}});return p;}
const st=p=>p.evaluate(()=>{const P=window.__oren4.play;if(!P)return null;return {i:P.i,lock:P.lock,q:P.qs[P.i],ch:P.choice?P.choice.ans:null,mode:P.mode};});
async function answerOnce(p){const s=await st(p);if(!s||s.lock)return false;const q=s.q;
  if(s.ch!=null){await p.locator('#qa .chs button, #qa .bubs button').nth(s.ch).click({force:true});return true;}
  if(q.k==='col'){for(const d of String(q.res).split('').reverse())await p.keyboard.press(d);return true;}
  if(q.k==='rem'){for(const v of [q.qq,q.r]){for(const c of String(v))await p.keyboard.press(c);await p.keyboard.press('Enter');}return true;}
  for(const c of String(q.ans))await p.keyboard.press(c);await p.keyboard.press('Enter');return true;}
async function finishLevel(p,maxMs=60000){const t0=Date.now();while(Date.now()-t0<maxMs){if(!(await p.locator('#ov').isHidden()))return true;await answerOnce(p);await sleep(150);}return false;}
(async()=>{const b=await chromium.launch();
 // 1. real speed: intro, studio, first 3 levels incl. lesson, transitions, gem fly
 {const p=await page(b);await p.click('#btnStart');await sleep(700);let g=0;while(g++<10&&!(await p.locator('#dlg').isHidden())){await p.click('#dNext');await sleep(400);}
  await p.locator('#sStudio .bigbtn').last().click();await sleep(900);await p.evaluate(()=>window.OREN.showWorld(window.OREN.WORLDS[1]));/* #1003: no world tiles on a journey screen any more: open the 2nd world directly */await sleep(900);g=0;while(g++<10&&!(await p.locator('#dlg').isHidden())){await p.click('#dNext');await sleep(400);}
  let levels=0;for(let i=0;i<3;i++){await p.locator('.pnode').nth(i).click();await sleep(900);if(!(await p.locator('#sLearn').isHidden())){await L.doLesson(p);await sleep(900);}
    const done=await finishLevel(p);if(done)levels++;await sleep(2200);await L.shot(p,{path:L.SHOTDIR+'/real-res'+i+'.png'});await p.evaluate(()=>document.getElementById('btnBack').click());await sleep(1500);}
  const gems=await p.evaluate(()=>window.__oren4.save.gems);const gemc=await p.textContent('#gemc');
  ok('real-speed: 3 levels with transitions',levels===3&&!p.errs.length,`levels ${levels}, errors ${p.errs.join('; ')}`);ok('gem counter matches save',gemc.trim()===String(gems),`hud ${gemc} save ${gems}`);
  const wipeHidden=await p.locator('#wipe').isHidden();ok('wipe overlay hidden after transitions',wipeHidden);
  const flies=await p.locator('.gemfly').count();ok('no leftover flying gems',flies===0,String(flies));
  await p.context().close();}
 // 2. localStorage throwing (private mode)
 {const p=await page(b,{},()=>{Object.defineProperty(window,'localStorage',{get(){throw new Error('blocked')}});});
  await p.evaluate(()=>window.__oren4&&window.__oren4.setFast(true));const loaded=await p.evaluate(()=>!!window.__oren4);
  if(loaded){await p.click('#btnStart');await sleep(200);let g=0;while(g++<10&&!(await p.locator('#dlg').isHidden()))await p.click('#dNext');await p.locator('#sStudio .bigbtn').last().click();await p.evaluate(()=>window.OREN.showWorld(window.OREN.WORLDS[1]));/* #1003: no world tiles on a journey screen any more: open the 2nd world directly */g=0;while(g++<10&&!(await p.locator('#dlg').isHidden()))await p.click('#dNext');
    await p.locator('.pnode').nth(0).click();await sleep(100);if(!(await p.locator('#sLearn').isHidden()))await L.doLesson(p);await finishLevel(p,20000);}
  ok('works when browser storage is blocked',loaded&&!p.errs.length,p.errs.slice(0,2).join('; '));await p.context().close();}
 // 3. migration from previous version save
 {const p=await page(b,{},()=>{try{localStorage.clear();localStorage.setItem('oren3-v1',JSON.stringify({s:{'add-0':3,'add-5':2,'add-16':2,'mul-15':1,'word-3':1},m:{'3x4':1,'4x3':1},days:['2026-11-24'],ans:50,ok:40}));}catch(e){}});
  const s=await p.evaluate(()=>window.__oren4.save);
  ok('migration: unit stars → 3 levels',s.s['add-0-0']===3&&s.s['add-0-2']===3&&s.s['add-5-1']===2&&s.s['word-3-0']===1,JSON.stringify(s.s).slice(0,160));
  ok('migration: bosses',s.s['add-boss']===2&&s.s['mul-boss']===1);ok('migration: table + days + gems',s.m['3x4']===1&&s.days.length===1&&s.gems===40&&s.story.intro===1);
  const unl=await p.evaluate(()=>{const O=window.__oren4;const W=O.WORLDS.find(w=>w.id==='add');return W.levels.filter(l=>O.save.s[l.id]).length;});ok('migrated levels count',unl>=7,String(unl));
  await p.context().close();}
 // 4. mergeIn rules
 {const p=await page(b,{},()=>{try{localStorage.clear()}catch(e){}});const r=await p.evaluate(()=>{const O=window.__oren4,s=O.save;s.gems=100;s.s={'add-0-0':2};s.k={'1,1':'tree'};window.OREN.persist();const T0=+s.ft.gems;/* #1613 each field has its own change stamp: the change is saved first, the copies are older / newer than it */
    O.mergeIn({t:T0-1e6,gems:5,s:{'add-0-0':1,'add-0-1':3},k:{},m:{'2x2':1}});const a={g:s.gems,s0:s.s['add-0-0'],s1:s.s['add-0-1'],k:Object.keys(s.k).length,m:s.m['2x2']};
    O.mergeIn({t:T0+1e6,gems:7,k:{'2,2':'flower','3,3':'tree'}});a.g2=s.gems;a.k2=Object.keys(s.k).length;return a;});
  ok('merge: older cloud copy does not overwrite gems/kingdom',r.g===100&&r.k===1);ok('merge: stars take max, table OR',r.s0===2&&r.s1===3&&r.m===1);ok('merge: newer copy wins for gems/kingdom',r.g2===7&&r.k2===2);await p.context().close();}
 // 4b. #3053 the parent deleted the words, then a stale device pushes its old settings: the delete still wins
 {const p=await page(b,{},()=>{try{localStorage.clear()}catch(e){}});const r=await p.evaluate(()=>{const O=window.__oren4,s=O.save;s.set=s.set||{};s.set.words={p:'old'};window.OREN.persist();
    delete s.set.words;window.OREN.persist();const T1=+s.setT||0;
    O.mergeIn({t:Date.now()-1e6,set:{words:{p:'old'}},setT:T1-1e6});return {words:!!s.set.words,T1:T1>0};});
  ok('#3053 merge: a stale device pushing deleted words does not bring them back',r.T1&&!r.words,JSON.stringify(r));await p.context().close();}
 // 5. double submit / spam + leaving mid-delay + speed timer stop
 {const p=await page(b,{},()=>{try{localStorage.clear()}catch(e){}});await p.evaluate(()=>{const O=window.__oren4;O.save.story.intro=1;O.save.story['add-in']=1;O.save.seen['add-0']=1;});
  await p.click('#btnStart');await sleep(900);await p.evaluate(()=>window.OREN.showWorld(window.OREN.WORLDS[1]));/* #1003: no world tiles on a journey screen any more: open the 2nd world directly */await sleep(900);await p.locator('.pnode').nth(0).click();await sleep(900);
  const s=await st(p);for(const c of String(s.q.ans))await p.keyboard.press(c);await p.keyboard.press('Enter');await p.keyboard.press('Enter');await p.keyboard.press('Enter');await sleep(80);
  const s2=await st(p);ok('Enter spam counts one answer',s2.i===1,'i='+s2.i);
  await sleep(1300);const s3=await st(p);for(const c of String(s3.q.ans))await p.keyboard.press(c);await p.keyboard.press('Enter');await sleep(50);await p.click('#btnBack');await sleep(1800);
  ok('leaving during the success delay is safe',!p.errs.length&&!(await p.locator('#sWorld').isHidden()),p.errs.join('; '));
  // choices: keyboard digit selects option
  await p.evaluate(()=>{const O=window.__oren4;const lv=O.WORLDS[0].levels.find(l=>l.u.id==='num-eo'&&l.type==='learn');O.playLevel(lv,[{k:'ch',pr:'<div class="big">7</div>',opts:['זוּגִי','אִי-זוּגִי'],ans:1,h1:'x',h2:'y',ltr:false,cls:'tx',chk:{t:'eo',n:7}}]);});await sleep(900);
  await p.keyboard.press('2');await sleep(300);ok('digit key picks a choice',(await p.evaluate(()=>window.__oren4.play&&window.__oren4.play.i))===1);
  // #6115 keyboard.down again without an up sends an auto-repeat event (e.repeat).
  const quiz=async qs=>{await p.evaluate(qs=>{const O=window.__oren4;O.playLevel(O.WORLDS[1].levels[0],qs);},qs);await sleep(700);};
  const errs=()=>p.evaluate(()=>{const P=window.__oren4.play;if(!P)return {out:1};/* thrown out of the level (before the fix a held Enter ended on the ‹ button) */return {e:P.errors,t:P.tries,i:P.i,rv:!!P.revealed,v:(P.boxes||[]).map(b=>b.val).join(',')};});
  const cleared=()=>p.waitForFunction(()=>{const P=window.__oren4.play;return !P||(!P.bad&&!(P.boxes||[]).some(b=>b.val));},null,{timeout:5000});   /* the wrong answer is gone: he can type again */
  const bin=[{k:'bin',l:2,op:'+',r:3,res:5,miss:'res',ans:5},{k:'bin',l:3,op:'+',r:3,res:6,miss:'res',ans:6}];
  await quiz(bin);await p.keyboard.press('9');await p.keyboard.down('Enter');
  await cleared();await p.keyboard.press('8');await p.keyboard.down('Enter');await p.keyboard.up('Enter');
  const h1=await errs();ok('#6115 held Enter cannot submit a fresh answer after the wrong answer clears',h1.e===1&&h1.t===1&&!h1.rv&&h1.v==='8',JSON.stringify(h1));
  for(let k=0;k<6;k++)await p.keyboard.press('Enter');
  const h2=await errs();ok('#6115 6 separate Enter presses on the same wrong answer = 1 more error',h2.e===2&&!h2.rv,JSON.stringify(h2));
  await cleared();await p.keyboard.press('1');await p.keyboard.press('2');for(let k=0;k<4;k++)await p.keyboard.down('Backspace');await p.keyboard.up('Backspace');const h3=await errs();
  await p.keyboard.press('5');await p.keyboard.press('Enter');await sleep(100);const h4=await errs();
  ok('#6115 a held Backspace still deletes, and the right answer after it counts',h3.v===''&&h4.i===1&&h4.e===2,JSON.stringify([h3,h4]));
  await quiz([{k:'col',a:47,b:21,op:'+',res:68}]);for(let k=0;k<5;k++)await p.keyboard.down('1');await p.keyboard.up('1');
  const h5=await errs();ok('#6115 a held wrong digit in a column question = 1 error',h5.e===1&&!h5.rv,JSON.stringify(h5));
  // #6559 the next answer does not wait for the wrong one to fade (600 ms): the first digit or delete clears it at once, and the old timer does not wipe the new answer
  const val=()=>p.evaluate(()=>((window.__oren4.play||{}).boxes||[]).map(b=>b.val).join(','));
  for(const [name,keys] of [['Backspace, then the right digit',['Backspace','5']],['the right digit alone',['5']]]){
    await quiz(bin);for(const k of ['9','Enter',...keys])await p.keyboard.press(k);const v=await val();await p.keyboard.press('Enter');const h=await errs();
    ok('#6559 right after a wrong answer: '+name+' and Enter counts',v==='5'&&h.e===1&&await p.waitForFunction(()=>window.__oren4.play.i===1,null,{timeout:4000}).then(()=>true,()=>false),JSON.stringify([v,h]));}
  await quiz(bin);for(const k of ['9','Enter','4'])await p.keyboard.press(k);await sleep(900);
  const h6=await errs();ok('#6559 a digit typed at once stays on the screen after the wrong answer would have faded',h6.v==='4'&&h6.e===1,JSON.stringify(h6));
  // speed: leave mid-run → no result overlay later
  await sleep(1500);await p.evaluate(()=>{const O=window.__oren4;O.playSpeed(O.WORLDS[1]);});await sleep(800);await p.evaluate(()=>{window.__oren4.play.end=Date.now()+1500;});await p.click('#btnBack');await sleep(2500);
  ok('leaving speed challenge stops its timer',await p.locator('#ov').isHidden(),'overlay visible?');
  // kingdom (building world, #64): not enough gems -> nothing placed (the full rules are in tests/build.test.js)
  await p.evaluate(()=>{const O=window.__oren4;O.save.gems=1;O.save.bw={a:{},seen:window.BW.BLOCKS.concat(window.BW.AREAS).map(x=>x.id),first:1};O.kingdom();});await sleep(900);await p.locator('#sKing .bwb[data-b="wood"]').click();await p.locator('#sKing .bwc[data-x="0"][data-y="0"]').click();await sleep(100);
  ok('kingdom refuses a block without enough gems',await p.evaluate(()=>!window.__oren4.save.bw.a.meadow['0,0']&&window.__oren4.save.gems===1));
  ok('no errors in interaction tests',!p.errs.length,p.errs.join('; '));await p.context().close();}
 // 6. reduced motion + phone portrait sanity
 {const p=await page(b,{reducedMotion:'reduce'});await p.evaluate(()=>window.__oren4.setFast(true));await p.click('#btnStart');let g=0;while(g++<10&&!(await p.locator('#dlg').isHidden()))await p.click('#dNext');
  await p.locator('#sStudio .bigbtn').last().click();await p.evaluate(i=>window.OREN.showWorld(window.OREN.WORLDS[i]),6);/* #1003: no world tiles on a journey screen any more: open the world directly */g=0;while(g++<10&&!(await p.locator('#dlg').isHidden()))await p.click('#dNext');await p.locator('.pnode').nth(0).click();await sleep(100);
  if(!(await p.locator('#sLearn').isHidden()))await L.doLesson(p);const done=await finishLevel(p,20000);ok('reduced-motion mode playable',done&&!p.errs.length,p.errs.join('; '));await p.context().close();}
 // 7. cloud document size at full progress
 {const p=await page(b);const r=await p.evaluate(()=>{const O=window.__oren4,s=O.save;O.ALLLV.forEach(l=>s.s[l.id]=3);for(let a=1;a<=10;a++)for(let c=1;c<=10;c++)s.m[a+'x'+c]=3;
    const gens=O.ALLLV.map(l=>l.gen);s.rq=[];let t=0;while(s.rq.length<60&&t++<2000){const q=gens[t%gens.length](0);if(q.k==='ch'&&/<svg/.test(q.pr))continue;s.rq.push({q,u:'x'});}
    for(let i=0;i<30;i++)s.tc.push({op:'+',a:12,b:30,ans:42,tx:O.storyFor('+',O.HEROES[1],'תַּפּוּחִים',12,30),d:'2026-11-25',solved:0});for(let x=0;x<12;x++)for(let y=0;y<4;y++)s.k[x+','+y]='rainbow';
    for(let i=0;i<400;i++)s.days.push('2027-01-'+i);return JSON.stringify(s).length;});
  ok('cloud document stays under 256 KiB at full progress',r<200000,(r/1024).toFixed(1)+' KiB');await p.context().close();}
 // 8. #436: a tap in the first 400 ms of a new question is ignored: a double tap from the last question cannot answer the next one.
 // Fake clock: the page's Date.now is frozen at window.__t, the test moves it by hand.
 {const p=await page(b,{},()=>{try{localStorage.clear()}catch(e){}});
  await p.evaluate(()=>{const O=window.__oren4;O.save.story.intro=1;O.save.story['add-in']=1;O.save.seen['add-0']=1;window.__t=Date.now();Date.now=()=>window.__t;});
  const at=ms=>p.evaluate(ms=>{window.__t=window.__q0+ms;},ms);
  const tap=()=>p.locator('#qa .chs button').nth(1).click({force:true});   // the wrong answer for 8 (even)
  const s=()=>p.evaluate(()=>{const P=window.__oren4.play;return {i:P.i,tries:P.tries,lock:P.lock,bad:document.querySelectorAll('#qa .chs button.bad').length};});
  await p.evaluate(()=>{const O=window.__oren4;const lv=O.WORLDS[0].levels.find(l=>l.u.id==='num-eo'&&l.type==='learn');window.__q0=window.__t;
    O.playLevel(lv,[{k:'ch',pr:'<div class="big">8</div>',opts:['זוּגִי','אִי-זוּגִי'],ans:0,h1:'x',h2:'y',ltr:false,cls:'tx',chk:{t:'eo',n:8}}]);});await sleep(900);
  await at(100);await tap();const a1=await s();                     // 100 ms after the question appeared: ignored
  await at(399);await tap();const a2=await s();                     // still inside 400 ms: ignored
  await at(450);await tap();const a3=await s();                     // 450 ms: the tap counts (wrong answer)
  ok('#436 taps in the first 400 ms of a new question are ignored (not wrong)',a1.tries===0&&!a1.bad&&a2.tries===0&&!a2.bad&&a2.i===0,JSON.stringify([a1,a2]));
  ok('#436 a tap after 400 ms counts',a3.tries===1&&a3.bad===1,JSON.stringify(a3));
  ok('#436 no errors',!p.errs.length,p.errs.join('; '));await p.context().close();}
 await b.close();L.finish('edge-cases',results);})();
