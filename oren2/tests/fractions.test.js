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
 // #6200 measure before scrolling: even a partially clipped Check button can have a full DOM rect.
 const originalViewport=p.viewportSize();
 for(const [width,height] of [[1366,768],[390,844]]){
   await p.setViewportSize({width,height});
   await open(4);await sleep(250);
   const layout=await p.evaluate(isPhone=>{
     const screens=document.querySelector('#screens');
     const check=document.querySelector('#sTal .frcheck').getBoundingClientRect();
     const clip=screens.getBoundingClientRect();
     const visible=check.width>0&&check.height>0&&
       check.top>=Math.max(0,clip.top)&&check.bottom<=Math.min(innerHeight,clip.bottom)&&
       check.left>=Math.max(0,clip.left)&&check.right<=Math.min(innerWidth,clip.right);
     const taps=[];
     if(isPhone)for(let tap=1;tap<=2;tap++){
       document.querySelector('#sTal .helpbtn').click();
       const bubble=document.querySelector('.frc .frb');
       bubble?.getAnimations().forEach(animation=>animation.finish());
       const box=bubble?.getBoundingClientRect();
       const button=document.querySelector('#sTal .frcheck').getBoundingClientRect();
       const clear=box&&box.width>0&&box.height>0&&(
         box.bottom<=button.top||box.top>=button.bottom||box.right<=button.left||box.left>=button.right);
       taps.push({tap,clear,bubble:box?.toJSON(),check:button.toJSON()});
     }
     return {visible,check:check.toJSON(),clip:clip.toJSON(),taps};
   },width===390);
   ok('#6200 '+width+'x'+height+' equivalence: Check is fully visible',layout.visible,JSON.stringify(layout));
   for(const tap of layout.taps)ok('#6200 phone help tap '+tap.tap+': the visible bubble clears Check',tap.clear,JSON.stringify(tap));
 }
 await p.setViewportSize(originalViewport);
 // (d2) #6145 the two help lines match the pictures: every pair of the list itself (O.rand is steered so that pair k is the first task), through the help button
 const HL=await p.evaluate(async()=>{const O=window.OREN,F=window.FR,T=window.TAL,bad=[],more=new Set(),fewer=new Set(),r0=O.rand,sl=ms=>new Promise(r=>setTimeout(r,ms));
   const list=F.EQ||[],flat=t=>String(t||'').replace(/<b>.*?<\/b>\s*/,''),bare=t=>t.replace(/[\u0591-\u05c7]/g,'');
   const help=async(lv,k)=>{document.querySelector('#ov').hidden=true;window.LEARN.setLevel('a:fraction-forms',lv);let j=k;
     if(k!=null)O.rand=(a,b)=>a===0&&b===list.length-1?j++%list.length:r0(a,b);
     try{T.ACT['fraction-forms'].run(()=>{});}finally{O.rand=r0;}
     const w=document.querySelector('#sTal .fr'),out=[];for(let i=0;i<2;i++){window.FRIEND.hinted='';w.querySelector('.helpbtn').click();await sl(30);out.push(flat(window.FRIEND.hinted));}
     return {z:window.__fr,up:w.querySelectorAll('.frref .frpart').length,down:w.querySelectorAll('.frmine .frpart').length,out};};
   for(let k=0;k<list.length;k++){const x=list[k],q=x.join('/'),{z,up,down,out}=await help(5,k);
     if([z.n,z.d,z.n2,z.d2].join('/')!==q||up!==x[1]||down!==x[3]){bad.push(q+' not on screen');continue;}
     const [c,n]=out.map(bare),less=down<up;(less?fewer:more).add(out.join('|'));
     if(!(less?/גדולים יותר/:/קטנים יותר/).test(c)||!(less?/פחות חלקים/:/יותר חלקים/).test(n)||(less?/קטנים|יותר חלקים/:/גדולים|פחות/).test(c+' '+n))bad.push(q+': '+c+' | '+n);}
   const said=[...fewer,...more].flatMap(t=>t.split('|')),unlisted=said.filter(t=>!F.says().includes(t)||!(window.HELP_TEXTS||[]).includes(t));
   return {count:list.length,bad,more:[...more],fewer:[...fewer],unlisted,plain:(await help(2)).out.join('|')};});
 ok('#6145 every equivalence pair: both help lines match the pictures (fewer parts below = bigger and fewer, more parts below = smaller and more)',HL.count>0&&!HL.bad.length&&HL.fewer.length===1,HL.count+' pairs; wrong: '+HL.bad.join(' ; '));
 ok('#6145 the help lines for more parts below and for a plain fraction are unchanged',HL.more.length===1&&HL.more[0]==='הַחֲלָקִים לְמַטָּה קְטַנִּים יוֹתֵר. צְבַע עַד שֶׁהַצֶּבַע יַגִּיעַ לְאוֹתוֹ מָקוֹם כְּמוֹ לְמַעְלָה.|בַּצּוּרָה שֶׁלְּמַטָּה יֵשׁ יוֹתֵר חֲלָקִים. הַמִּסְפָּר לִצְבֹּעַ לֹא כְּמוֹ לְמַעְלָה, אֲבָל הַכַּמּוּת אוֹתָהּ כַּמּוּת.'
   &&HL.plain==='סְפֹר כַּמָּה חֲלָקִים יֵשׁ בַּצּוּרָה, וּצְבַע כַּמָּה שֶׁאוֹמֵר הַמִּסְפָּר שֶׁלְּמַעְלָה.|הַמִּסְפָּר שֶׁלְּמַטָּה אוֹמֵר כַּמָּה חֲלָקִים שָׁוִים יֵשׁ. הַמִּסְפָּר שֶׁלְּמַעְלָה אוֹמֵר כַּמָּה לִצְבֹּעַ.',JSON.stringify([HL.more,HL.plain]));
 ok('#6145 the equivalence help lines are in FR.says() and HELP_TEXTS (voice made in advance)',HL.fewer.length>0&&!HL.unlisted.length,HL.unlisted.join(' ; '));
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
