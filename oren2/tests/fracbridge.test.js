// #3194 D1 fraction bridge: fill a gap of one whole with fraction pieces; a wrong piece is shown and swapped (no failure sound);
// a correct bridge opens the next area of the hub, saved once. Synthetic numbers only. Usage: node tests/fracbridge.test.js
const L = require('./lib');
const {chromium}=require('playwright');
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{const b=await chromium.launch();const ctx=await b.newContext(L.VIEWPORT);
 await ctx.addInitScript(()=>{try{localStorage.clear()}catch(e){};window.__fast=true;window.__noFamily=true;});
 const p=await ctx.newPage();const errs=[];p.on('pageerror',e=>errs.push(e.message));
 await p.goto(L.URL);await L.noCoach(p);
 await p.evaluate(()=>{const O=window.OREN;O.save.story.intro=1;O.save.set={brk:0,hide:{}};O.save.prof={an:'cat',col:'#3a8fc4',love:'art'};O.showMap();});
 const out=[];const ok=(n,c,d)=>out.push((c?'PASS ':'FAIL ')+n+(c||!d?'':' — '+d));
 // (a) fixtures: every generated bridge has a tray that can fill the gap exactly, and a decoy that cannot be part of it
 const G=await p.evaluate(()=>{const F=window.FB,bad=[];for(let t=0;t<300;t++){const g=F.gen();const sum=a=>a.reduce((s,x)=>s+F.units(x),0);
   if(sum(g.sol)!==F.WHOLE)bad.push('sol');if(g.tray.length<g.sol.length+1)bad.push('decoy');
   if(!g.sol.every(x=>g.tray.some(y=>y.n===x.n&&y.d===x.d)))bad.push('tray');}return [...new Set(bad)];});
 ok('every bridge: the right pieces add up to one whole, the tray holds them plus a decoy',!G.length,G.join(','));
 // (b) play: a wrong piece is shown in the gap and swapped back; no failure sound; the bridge is not built
 const open=()=>p.evaluate(()=>{document.querySelector('#ov').hidden=true;window.TAL.ACT['fraction-bridge'].run(()=>{});});
 await open();await sleep(250);
 await p.evaluate(()=>{window.__no=0;const s=window.OREN.sfx,n=s.no;s.no=function(){window.__no++;return n&&n.apply(this,arguments);};});
 const tap=i=>p.evaluate(i=>document.querySelectorAll('#sTal .fb .fbtray .fbp')[i].click(),i);
 const st=()=>p.evaluate(()=>{const w=document.querySelector('#sTal .fb');return {placed:w.querySelectorAll('.fbgap .fbp').length,tray:w.querySelectorAll('.fbtray .fbp').length,done:w.classList.contains('built'),checks:w.querySelectorAll('button.fbcheck').length};});
 // fixture: tray [1/2,1/2,3/4,1/4] with the gap of one whole; order fixed by the test hook
 await p.evaluate(()=>window.__fbSet([{n:1,d:2},{n:3,d:4},{n:1,d:2},{n:1,d:4}]));
 await sleep(100);
 const s0=await st();await tap(0);await tap(0);// 1/2 then 3/4 (does not fit)
 const wr=await p.evaluate(()=>{const w=document.querySelector('#sTal .fb');return {x:w.querySelectorAll('.fbp.fbx').length,no:window.__no};});
 await sleep(1500);const s1=await st();
 ok('a wrong piece is shown (marked), then swapped back to the tray; nothing is punished (no failure sound), no extra button',s0.checks===0&&wr.x===1&&wr.no===0&&s1.placed===1&&s1.tray===3&&!s1.done,JSON.stringify([s0,wr,s1]));
 const SY=await p.evaluate(()=>{const e=document.querySelector('#sTal .fb .fbtray .frsym'),i=e.querySelector('i');return {fd:getComputedStyle(e).flexDirection,disp:getComputedStyle(e).display,bar:i.getBoundingClientRect().height,top:e.children[0].getBoundingClientRect().bottom<=e.children[2].getBoundingClientRect().top};});
 ok('a piece shows a stacked fraction with a bar (not a flat row of digits)',SY.disp==='flex'&&SY.fd==='column'&&SY.bar>=2&&SY.top,JSON.stringify(SY));
 // #6047 nothing is closed (gradual opening is off): no building opens, so the one-time unlock is kept for later
 const N=await p.evaluate(()=>{const T=window.TAL,s=T.S().set,n=()=>T.BUILD.filter(b=>T.bState(b)==='on').length;delete s.grad.fbOpen;s.grad.on=0;s.grad.extra=0;const a=n(),r=T.openNextArea(),o={name:r||'',same:n()===a,used:s.grad.fbOpen|0,extra:s.grad.extra|0};
   Object.assign(s.grad,{on:1,every:99,base:0,extra:0,order:null});const c=n(),nm=T.openNextArea();return {...o,later:!!nm,more:n()-c,usedNow:s.grad.fbOpen|0};});
 ok('#6047 nothing closed: the unlock is not used, and it opens one building later, when one is closed',!N.name&&N.same&&!N.used&&!N.extra&&N.later&&N.more===1&&N.usedNow===1,JSON.stringify(N));
 // (c) the right pieces build the bridge once; the area opens once
 await p.evaluate(()=>{const s=window.TAL.S().set;s.grad={on:1,every:99,base:0,extra:0,order:null,seen:99};delete s.grad.fbOpen;});
 await tap(1);await sleep(50);// remaining tray: 3/4,1/2,1/4 -> the second 1/2
 const s2=await st();
 ok('the right pieces fill the gap: the bridge is built',s2.done&&s2.placed===2,JSON.stringify(s2));
 await sleep(4500);
 const U=await p.evaluate(()=>{const s=window.TAL.S().set;return {extra:s.grad.extra,flag:s.grad.fbOpen,open:window.TAL.BUILD.filter(b=>window.TAL.bState(b)==='on').length};});
 ok('the area opens: one more building is open and it is saved',U.flag===1&&U.extra===1,JSON.stringify(U));
 await p.evaluate(()=>{window.TAL.openNextArea();window.TAL.openNextArea();});
 const U2=await p.evaluate(()=>window.TAL.S().set.grad.extra);
 ok('the unlock is saved once: playing again opens nothing more',U2===1,String(U2));
 // (d) nikud, errors
 const S2=await p.evaluate(()=>window.FB.says().filter(x=>/[א-ת]/.test(x)&&!/[֑-ׇ]/.test(x)));
 ok('every Hebrew sentence carries nikud',S2.length===0,S2.join('|'));
 ok('no page errors',errs.length===0,errs.join('|'));
 await b.close();L.finish('fracbridge',out);})();
