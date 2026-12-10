// #3185 one fraction, three pictures: circle, bar and number line show the same amount; the symbol is linked to the picture; equivalence pairs match;
// no failure sound; level via learn.js. Synthetic numbers only. Usage: node tests/fractions.test.js
const L = require('./lib');
const {chromium}=require('playwright');
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{const b=await chromium.launch();const ctx=await b.newContext(L.VIEWPORT);
 await ctx.addInitScript(()=>{try{localStorage.clear()}catch(e){};window.__fast=true;window.__noFamily=true;});
 const p=await ctx.newPage();const errs=[];p.on('pageerror',e=>errs.push(e.message));
 await p.goto(L.URL);await L.noCoach(p);
 await p.evaluate(()=>{const O=window.OREN;O.save.story.intro=1;O.save.set={brk:0,hide:{}};O.save.prof={an:'cat',col:'#3a8fc4',love:'art'};O.showMap();});
 const out=[];const ok=(n,c,d)=>out.push((c?'PASS ':'FAIL ')+n+(c||!d?'':' — '+d));
 // (a) each form shows the same amount: read it back from the picture (coloured parts / all parts; the point's place on the line)
 const A=await p.evaluate(()=>{const F=window.FR,bad=[],amt=(form,n,d)=>{const w=document.createElement('div');w.innerHTML=F.picture(form,n,d);
   if(form==='line'){const pt=w.querySelector('.frpoint'),ticks=w.querySelectorAll('.frtick').length-1;return +pt.dataset.n/+pt.dataset.d+(ticks===d?0:99);}
   return w.querySelectorAll('.frpart.on').length/w.querySelectorAll('.frpart').length;};
  for(const d of [2,3,4,5,6,8])for(let n=0;n<=d;n++){const v=F.FORMS.map(f=>amt(f,n,d));if(v.some(x=>Math.abs(x-n/d)>1e-9))bad.push(n+'/'+d+':'+v);}
  return bad.slice(0,6);});
 ok('circle, bar and number line show the same amount for every fraction (n of d parts; the point sits on step n of d)',!A.length,A.join(' '));
 // (b) the equivalence pairs match; levels 1-3 are plain, 4-5 are equivalence
 const G=await p.evaluate(()=>{const F=window.FR,bad=[];for(let lv=1;lv<=5;lv++)for(let t=0;t<200;t++){const s=F.gen(lv);
   if(s.length!==3||new Set(s.map(x=>x.n+'/'+x.d+'>'+x.n2+'/'+x.d2)).size!==3)bad.push('count '+lv);
   for(const x of s){if(x.n*x.d2!==x.n2*x.d||x.n<1||x.n>=x.d)bad.push('amount '+lv+' '+x.n+'/'+x.d+'='+x.n2+'/'+x.d2);
     if(lv<=3&&(x.d!==x.d2))bad.push('plain '+lv);if(lv>=4&&x.d===x.d2)bad.push('eq '+lv);if(!['circle','bar','line'].includes(x.form))bad.push('form');}}
   return [...new Set(bad)].slice(0,6);});
 ok('levels 1-3: the fraction itself; 4-5: another number of parts with the same amount (one half = two quarters); three different tasks',!G.length,G.join(','));
 // (c) play a plain round: the symbol is linked to the picture, switching keeps the amount, a wrong answer has no failure sound
 const open=(lv)=>p.evaluate(lv=>{document.querySelector('#ov').hidden=true;window.LEARN.setLevel('a:fraction-forms',lv);window.TAL.ACT['fraction-forms'].run(()=>{});},lv);
 const setV=n=>p.evaluate(n=>{const w=document.querySelector('#sTal .fr');let c=+w.querySelector('.frnum').textContent;while(c<n){w.querySelector('.frplus').click();c++;}while(c>n){w.querySelector('.frminus').click();c--;}},n);
 await open(2);await sleep(250);
 const S=await p.evaluate(()=>{const w=document.querySelector('#sTal .fr'),z=window.__fr;return {z,sym:w.querySelector('.frsym').textContent,parts:w.querySelectorAll('.frmine .frpart').length,ref:getComputedStyle(w.querySelector('.frref')).display,checks:w.querySelectorAll('.frcheck').length};});
 ok('the written fraction n over d is shown and the picture has d parts; one check button; no reference picture on a plain round',S.sym.replace(/\s/g,'')===S.z.n+''+S.z.d&&S.parts===S.z.d&&S.checks===1&&S.ref==='none',JSON.stringify(S));
 await p.evaluate(()=>{window.__no=0;const s=window.OREN.sfx,n=s.no;s.no=function(){window.__no++;return n&&n.apply(this,arguments);};});
 const z0=S.z;await setV(z0.n===z0.d-1?z0.n-1:z0.n+1);
 await p.evaluate(()=>document.querySelector('#sTal .fr .frcheck').click());
 const W=await p.evaluate(()=>({no:window.__no,h:window.LEARN.state().k['a:fraction-forms'].h,dis:document.querySelector('#sTal .fr .frcheck').disabled}));
 ok('a wrong answer: no failure sound, a miss is noted, he can try again',W.no===0&&/0$/.test(W.h)&&!W.dis,JSON.stringify(W));
 await setV(z0.n);
 const SW=await p.evaluate(()=>{const w=document.querySelector('#sTal .fr'),on=()=>w.querySelectorAll('.frmine .frpart.on').length,r=[];const f0=w.querySelector('.frmine svg').getAttribute('class');
   for(let k=0;k<3;k++){w.querySelector('.frsw').click();const sv=w.querySelector('.frmine svg');r.push(sv.getAttribute('class')+':'+(sv.classList.contains('frline')?w.querySelector('.frpoint').dataset.n:on()));}
   return {f0,r,n:window.__fr.n};});
 ok('one button moves between the circle, the bar and the number line; the amount stays the same in each',new Set(SW.r.map(x=>x.split(':')[0])).size===3&&SW.r.every(x=>+x.split(':')[1]===SW.n)&&SW.r[2].startsWith(SW.f0),JSON.stringify(SW));
 await p.evaluate(()=>document.querySelector('#sTal .fr .frcheck').click());
 const R=await p.evaluate(()=>{const w=document.querySelector('#sTal .fr'),z=window.__fr;return {all:w.querySelectorAll('.frall svg').length,pts:[...w.querySelectorAll('.frall .frpoint')].map(x=>x.dataset.n+'/'+x.dataset.d),on:w.querySelectorAll('.frall .frcircle .frpart.on').length,dis:w.querySelector('.frcheck').disabled,z};});
 ok('the right answer locks the check and shows the circle, the bar and the point side by side with the same amount',R.all===3&&R.pts[0]===R.z.n+'/'+R.z.d&&R.on===R.z.n&&R.dis,JSON.stringify(R));
 // (d) an equivalence round: the given fraction is drawn above; an answer with the right amount is accepted, a different amount is not
 await open(4);await sleep(250);
 const E=await p.evaluate(()=>{const w=document.querySelector('#sTal .fr'),z=window.__fr;return {z,ref:getComputedStyle(w.querySelector('.frref')).display,refOn:w.querySelectorAll('.frref .frpart.on').length,refAll:w.querySelectorAll('.frref .frpart').length,mine:w.querySelectorAll('.frmine .frpart').length};});
 ok('equivalence: the given fraction is drawn above and the picture below has the other number of parts',E.z.eq&&E.ref!=='none'&&E.refOn===E.z.n&&E.refAll===E.z.d&&E.mine===E.z.d2,JSON.stringify(E));
 await setV(E.z.n2===1?2:E.z.n2-1);await p.evaluate(()=>document.querySelector('#sTal .fr .frcheck').click());
 const E1=await p.evaluate(()=>document.querySelector('#sTal .fr .frcheck').disabled);
 await setV(E.z.n2);await p.evaluate(()=>document.querySelector('#sTal .fr .frcheck').click());
 const E2=await p.evaluate(()=>({dis:document.querySelector('#sTal .fr .frcheck').disabled,all:document.querySelectorAll('#sTal .fr .frall svg').length}));
 ok('equivalence: a different amount is not accepted; the same amount (n2 of d2) is, and all three pictures show it',E1===false&&E2.dis&&E2.all===3,JSON.stringify([E1,E2]));
 // (e) adaptive: a perfect round levels up
 await open(2);await sleep(250);
 for(let r=0;r<3;r++){const z=await p.evaluate(()=>window.__fr);await setV(z.n2);await p.evaluate(()=>document.querySelector('#sTal .fr .frcheck').click());await sleep(3500);}
 const D=await p.evaluate(()=>{const k=window.LEARN.state().k['a:fraction-forms'];return {h:k.h,l:k.l};});
 ok('the round is recorded by the adaptive engine and a perfect round levels up',/1{3}$/.test(D.h)&&D.l>=3,JSON.stringify(D));
 // (f) nikud, errors
 const S2=await p.evaluate(()=>window.FR.says().filter(x=>/[א-ת]/.test(x)&&!/[֑-ׇ]/.test(x)));
 ok('every Hebrew sentence carries nikud',S2.length===0,S2.join('|'));
 ok('no page errors',errs.length===0,errs.join('|'));
 await b.close();L.finish('fractions',out);})();
