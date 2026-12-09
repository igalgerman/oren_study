// #3183 tens and ones blocks: carry and borrow fixtures show the block move; a wrong answer shows the blocks (no failure sound); the level goes through learn.js.
// Synthetic numbers only. Usage: node tests/place.test.js
const L = require('./lib');
const {chromium}=require('playwright');
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{const b=await chromium.launch();const ctx=await b.newContext(L.VIEWPORT);
 await ctx.addInitScript(()=>{try{localStorage.clear()}catch(e){};window.__fast=true;window.__noFamily=true;});
 const p=await ctx.newPage();const errs=[];p.on('pageerror',e=>errs.push(e.message));
 await p.goto(L.URL);await L.noCoach(p);
 await p.evaluate(()=>{const O=window.OREN;O.save.story.intro=1;O.save.set={brk:0,hide:{}};O.save.prof={an:'cat',col:'#3a8fc4',love:'art'};O.showMap();});
 const out=[];const ok=(n,c,d)=>out.push((c?'PASS ':'FAIL ')+n+(c||!d?'':' — '+d));
 // (a) pure fixtures: the block move of a carry and of a borrow
 const F=await p.evaluate(()=>{const P=window.PLACE;return {carry:P.stages('+',27,15),none:P.stages('+',23,14),borrow:P.stages('−',42,15),plain:P.stages('−',37,14),exact:P.stages('+',16,4)};});
 ok('carry 27+15: a ten forms (ten cubes ringed, a fresh rod in the result)',F.carry.kind==='form'&&F.carry.s1.ring===10&&F.carry.s1.cubes===12&&F.carry.s1.rods===3&&F.carry.s2.fresh===1&&F.carry.s2.rods===4&&F.carry.s2.cubes===2&&F.carry.res===42,JSON.stringify(F.carry));
 ok('no carry 23+14: nothing forms',F.none.kind==='none'&&F.none.s1.ring===0&&F.none.res===37);
 ok('exactly ten 16+4 also forms a ten',F.exact.kind==='form'&&F.exact.s2.rods===2&&F.exact.s2.cubes===0);
 ok('borrow 42-15: a rod breaks into ten cubes (3 rods, 12 cubes, ten ringed), 15 crossed out',F.borrow.kind==='break'&&F.borrow.s1.rods===3&&F.borrow.s1.cubes===12&&F.borrow.s1.ring===10&&F.borrow.s1.gone.rods===1&&F.borrow.s1.gone.cubes===5&&F.borrow.s2.rods===2&&F.borrow.s2.cubes===7,JSON.stringify(F.borrow));
 ok('no borrow 37-14: nothing breaks',F.plain.kind==='none'&&F.plain.s1.ring===0&&F.plain.res===23);
 // (b) every level, many samples: sums are valid and of the level's kind; 3 different sums
 const G=await p.evaluate(()=>{const P=window.PLACE,bad=[];const kinds={};for(let lv=1;lv<=5;lv++)for(let t=0;t<200;t++){const s=P.gen(lv);if(s.length!==3||new Set(s.map(x=>x.a+x.op+x.b)).size!==3)bad.push('count '+lv);
   for(const x of s){const st=P.stages(x.op,x.a,x.b);kinds[lv]=kinds[lv]||{};kinds[lv][st.kind]=1;if(x.a>99||x.b>99||st.res<0||st.res>99)bad.push('range '+lv+' '+x.a+x.op+x.b);
     if(lv<=2&&(x.op!=='+'||st.kind!=='none'))bad.push('l'+lv+' '+x.a+x.op+x.b);if(lv===3&&st.kind!=='form')bad.push('l3 '+x.a+'+'+x.b);if(lv===4&&(x.op!=='−'||st.kind!=='none'))bad.push('l4 '+x.a+'-'+x.b);if(lv===5&&st.kind!=='break')bad.push('l5 '+x.a+'-'+x.b);}}
   return {bad:[...new Set(bad)].slice(0,8),kinds};});
 ok('levels 1-5: valid sums (1-2 add no carry, 3 add with carry, 4 subtract no borrow, 5 subtract with borrow)',!G.bad.length,G.bad.join(','));
 // (c) play it: level 5 (borrow)
 const open=lv=>p.evaluate(lv=>{document.querySelector('#ov').hidden=true;const LN=window.LEARN;LN.setLevel('a:place-blocks',lv);window.TAL.ACT['place-blocks'].run(()=>{});},lv);
 const setT=(k,n)=>p.evaluate(([k,n])=>{const st=document.querySelector('#sTal .place [data-k='+k+']');let c=+st.querySelector('.plnum').textContent;while(c<n){st.querySelector('.plplus').click();c++;}while(c>n){st.querySelector('.plminus').click();c--;}},[k,n]);
 const answer=(t,o)=>setT('t',t).then(()=>setT('o',o));
 await open(5);await sleep(250);
 const A=await p.evaluate(()=>{const w=document.querySelector('#sTal .place'),z=window.__place;return {z,lv:z.level,rods:w.querySelectorAll('.plq .plrod').length,cubes:w.querySelectorAll('.plq .plcube').length,checks:w.querySelectorAll('.plcheck').length,steps:w.querySelectorAll('.plstep').length,timer:!!w.querySelector('.timer,[class*=timer]')};});
 ok('level 5 opens: a borrow sum, blocks of both numbers, one check button, two steppers, no timer',A.lv===5&&A.z.kind==='break'&&A.z.op==='−'&&A.checks===1&&A.steps===2&&A.rods===Math.floor(A.z.a/10)+Math.floor(A.z.b/10)&&A.cubes===A.z.a%10+A.z.b%10&&!A.timer,JSON.stringify(A));
 // spy: no failure sound on a wrong answer
 await p.evaluate(()=>{window.__no=0;const s=window.OREN.sfx;const n=s.no;s.no=function(){window.__no++;return n&&n.apply(this,arguments);};});
 const w0=await p.evaluate(()=>window.__place);const wrong=(w0.res+11)%100;await answer(Math.floor(wrong/10),wrong%10);
 await p.evaluate(()=>document.querySelector('#sTal .place .plcheck').click());
 const W=await p.evaluate(()=>{const w=document.querySelector('#sTal .place'),sh=w.querySelector('.plshow');return {no:window.__no,stage:sh.dataset.stage,kind:sh.dataset.kind,ring:sh.querySelectorAll('.ring').length,blocks:sh.querySelectorAll('.plrod,.plcube').length,ov:!document.querySelector('#ov').hidden,txt:w.querySelector('.plsay').textContent.replace(/[֑-ׇ]/g,''),h:window.LEARN.state().k['a:place-blocks'].h,dis:w.querySelector('.plcheck').disabled};});
 ok('a wrong answer: no failure sound, the regrouped blocks show with the broken ten ringed, one short retry line, a miss is noted, he can try again',W.no===0&&W.stage==='1'&&W.kind==='break'&&W.ring===10&&W.blocks>0&&/נפרד/.test(W.txt)&&/0$/.test(W.h)&&!W.dis&&!W.ov,JSON.stringify(W));
 await answer(Math.floor(w0.res/10),w0.res%10);
 await p.evaluate(()=>document.querySelector('#sTal .place .plcheck').click());
 const R1=await p.evaluate(()=>{const w=document.querySelector('#sTal .place'),sh=w.querySelector('.plshow');return {stage:sh.dataset.stage,ring:sh.querySelectorAll('.ring').length,dis:w.querySelector('.plcheck').disabled,txt:w.querySelector('.plsay').textContent.replace(/[֑-ׇ]/g,'')};});
 ok('the right answer shows the break (ring, then the result) and locks the check',R1.stage==='1'&&R1.ring===10&&R1.dis&&/מוט נפרד/.test(R1.txt),JSON.stringify(R1));
 await sleep(1700);
 const R2=await p.evaluate(()=>{const sh=document.querySelector('#sTal .place .plshow'),z=window.__place;return {stage:sh&&sh.dataset.stage,rods:sh&&sh.querySelectorAll('.plrod').length,cubes:sh&&sh.querySelectorAll('.plcube').length,round:z.round,res:window.__place.res};});
 ok('then the result blocks (or already the next sum)',(R2.stage==='2'&&R2.rods===Math.floor(w0.res/10)&&R2.cubes===w0.res%10)||R2.round===1,JSON.stringify(R2));
 // (d) the carry sum shows a fresh rod
 await open(3);await sleep(250);const c0=await p.evaluate(()=>window.__place);await answer(Math.floor(c0.res/10),c0.res%10);
 const C=await p.evaluate(()=>{document.querySelector('#sTal .place .plcheck').click();const sh=document.querySelector('#sTal .place .plshow');return {kind:sh.dataset.kind,ring:sh.querySelectorAll('.ring').length};});/* read in the same tick as the click (fast mode cuts the pause) */
 await sleep(1700);
 const C2=await p.evaluate(()=>{const sh=document.querySelector('#sTal .place .plshow');return {fresh:sh.querySelectorAll('.new').length,stage:sh.dataset.stage};});
 ok('carry: ten cubes ringed first, then a fresh rod appears in the result',c0.kind==='form'&&C.kind==='form'&&C.ring===10&&(C2.stage==='2'?C2.fresh===1:true),JSON.stringify([C,C2]));
 // (e) adaptive: the three sums are recorded in learn.js, a perfect round goes up a level (no own level logic)
 await open(2);await sleep(250);
 for(let r=0;r<3;r++){const z=await p.evaluate(()=>window.__place);await answer(Math.floor(z.res/10),z.res%10);await p.evaluate(()=>document.querySelector('#sTal .place .plcheck').click());await sleep(3500);}
 const E=await p.evaluate(()=>{const k=window.LEARN.state().k['a:place-blocks'];return {h:k.h,l:k.l,ov:!document.querySelector('#ov').hidden};});
 ok('the round is recorded by the adaptive engine and a perfect round levels up',/1{3}$/.test(E.h)&&E.l>=3,JSON.stringify(E));
 // (f) every kid sentence has nikud, no page errors
 const S=await p.evaluate(()=>window.PLACE.says().filter(x=>/[א-ת]/.test(x)&&!/[֑-ׇ]/.test(x)));
 ok('every Hebrew sentence carries nikud',S.length===0,S.join('|'));
 const SA=await p.evaluate(()=>window.PLACE.says().join('|'));
 ok('no wrong nikud (נִנַּסֶּה, וְנְנַסֶּה) in the sentences, the LOOK line says וּנְנַסֶּה',!SA.includes('נִנַּסֶּה')&&!SA.includes('וְנְנַסֶּה')&&SA.includes('וּנְנַסֶּה')&&!SA.includes('הַסִּכּוּמִים')&&SA.includes('הַתַּרְגִּילִים'),'');
 ok('no page errors',errs.length===0,errs.join('|'));
 await b.close();L.finish('place',out);})();
