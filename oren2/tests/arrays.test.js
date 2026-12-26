// #3184 rows and groups: array and share fixtures give the right count and picture; a remainder is "left over", not a failure; no failure sound; level via learn.js.
// Synthetic numbers only. Usage: node tests/arrays.test.js
const L = require('./lib');
const {chromium}=require('playwright');
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{const b=await chromium.launch();const ctx=await b.newContext(L.VIEWPORT);
 await ctx.addInitScript(()=>{try{localStorage.clear()}catch(e){};window.__fast=true;window.__noFamily=true;});
 const p=await ctx.newPage();const errs=[];p.on('pageerror',e=>errs.push(e.message));
 await p.goto(L.URL);await L.noCoach(p);
 await p.evaluate(()=>{const O=window.OREN;O.save.story.intro=1;O.save.set={brk:0,hide:{}};O.save.prof={an:'cat',col:'#3a8fc4',love:'art'};O.showMap();});
 const out=[];const ok=(n,c,d)=>out.push((c?'PASS ':'FAIL ')+n+(c||!d?'':' — '+d));
 const cnt=(html,cls)=>{const d=document.createElement('div');d.innerHTML=html;return d.querySelectorAll(cls).length;};
 // (a) pure fixtures
 const F=await p.evaluate(()=>{const A=window.ARR,c=(h,s)=>{const d=document.createElement('div');d.innerHTML=h;return d.querySelectorAll(s).length;};
  const m=A.stages('×',3,4),e=A.stages('÷',12,3),r=A.stages('÷',14,4);
  return {m,e,r,mDots:c(A.arrayH(3,4,12),'.ardot'),mRows:c(A.arrayH(3,4,12),'.arline'),mEmpty:c(A.arrayH(3,4,0),'.ardot.empty'),
   eGroups:c(A.shareH(e.groups,e.each,e.left),'.argroup'),eDots:c(A.shareH(e.groups,e.each,e.left),'.ardot'),eLeft:c(A.shareH(e.groups,e.each,e.left),'.ardot.left'),
   rGroups:c(A.shareH(r.groups,r.each,r.left),'.argroup'),rDots:c(A.shareH(r.groups,r.each,r.left),'.ardot'),rLeft:c(A.shareH(r.groups,r.each,r.left),'.ardot.left')};});
 ok('multiply 3x4: an array of 3 equal rows, 12 dots, the empty array has 12 empty slots',F.m.kind==='array'&&F.m.res===12&&F.mRows===3&&F.mDots===12&&F.mEmpty===12,JSON.stringify(F));
 ok('share 12 into 3: 3 equal groups of 4, nothing left over',F.e.kind==='share'&&F.e.each===4&&F.e.left===0&&F.eGroups===3&&F.eDots===12&&F.eLeft===0,JSON.stringify(F));
 ok('share 14 into 4: 4 groups of 3 and 2 left over beside them (14 stars in all)',F.r.each===3&&F.r.left===2&&F.rGroups===4&&F.rDots===14&&F.rLeft===2,JSON.stringify(F));
 // (b) every level, many samples
 const G=await p.evaluate(()=>{const A=window.ARR,bad=[];for(let lv=1;lv<=5;lv++)for(let t=0;t<200;t++){const s=A.gen(lv);if(s.length!==3||new Set(s.map(x=>x.a+x.op+x.b)).size!==3)bad.push('count '+lv);
   for(const x of s){const z=A.stages(x.op,x.a,x.b);if(x.op==='×'&&x.a*x.b>36)bad.push('range '+lv);if(x.op==='÷'&&(x.a>36||x.b<2||z.each<1))bad.push('range '+lv+' '+x.a+'÷'+x.b);
     if(lv<=2&&x.op!=='×')bad.push('l'+lv);if(lv===3&&(x.op!=='÷'||z.left!==0))bad.push('l3');if(lv===4&&(x.op!=='÷'||z.left<1))bad.push('l4');if(lv===5&&x.op==='÷'&&z.left<1)bad.push('l5');}}
   return [...new Set(bad)].slice(0,8);});
 ok('levels 1-5: facts within 6x6; 1-2 arrays, 3 exact sharing, 4-5 sharing with a left over',!G.length,G.join(','));
 // (c) play level 4 (share with a left over)
 const open=lv=>p.evaluate(lv=>{document.querySelector('#ov').hidden=true;window.LEARN.setLevel('a:array-share',lv);window.TAL.ACT['array-share'].run(()=>{});},lv);
 // #5963 the sharing question, shown and spoken, says "groups" once (every level that shares)
 for(const lv of [3,4]){await open(lv);await sleep(250);
  const Q=await p.evaluate(()=>{const n=s=>(s.match(/קְ?בוּצוֹת/g)||[]).length,t=document.querySelector('#sTal .arscr .arq').textContent,v=window.OREN.sayNow;return {shown:n(t),spoken:n(v),phrase:v.split('\u2063').map(x=>x.trim()).join(' ').includes('כּוֹכָבִים, מְחַלְּקִים בְּשָׁוֶה בֵּין '+window.__arr.b+'. קְבוּצוֹת'),t,v};});
  ok('level '+lv+': the sharing question says "groups" once on screen and once in the voice, with nikud',Q.shown===1&&Q.spoken===1&&Q.phrase,JSON.stringify(Q));}
 // #5966 the parts of the question and the message line read right to left, the sum stays left to right (phone and desktop)
 const order=()=>p.evaluate(()=>{const w=document.querySelector('#sTal .arscr'),bad=[];
  const ch=(el,i)=>{const r=document.createRange(),t=el.firstChild;r.setStart(t,i);r.setEnd(t,i+1);return r.getBoundingClientRect();};
  const after=(a,b)=>b.top>=a.bottom-1||b.right<=a.left+1;/* the next part: on a lower line, or to the left */
  const parts=[...w.querySelectorAll('.arq > *')],R=parts.map(x=>x.getBoundingClientRect());
  for(let i=1;i<R.length;i++)if(!after(R[i-1],R[i]))bad.push('question: "'+parts[i].textContent+'" is not after "'+parts[i-1].textContent+'"');
  const say=w.querySelector('.arsay'),t=say.textContent,z=window.__arr;
  if(!/[!.]$/.test(t)||!after(ch(say,0),ch(say,t.length-1)))bad.push('message: the end mark of "'+t+'" is not at its end');
  const q=w.querySelector('.areq'),e=q.textContent;
  if(e!==z.a+' '+z.op+' '+z.b)bad.push('sum text '+e);
  const x=[0,e.indexOf(z.op),e.length-1].map(i=>ch(q,i).left);if(!(x[0]<x[1]&&x[1]<x[2]))bad.push('sum: '+e+' is not left to right');
  return bad;});
 const vp0=p.viewportSize();
 for(const [width,height] of [[390,844],[1366,768]]){await p.setViewportSize({width,height});
  for(const lv of [2,3]){await open(lv);await sleep(250);const B=await order();
   ok(width+'x'+height+' level '+lv+': the question and the message line read right to left, the sum left to right',!B.length,B.join('; '));}}
 await p.setViewportSize(vp0);
 const setT=(k,n)=>p.evaluate(([k,n])=>{const st=document.querySelector('#sTal .arscr [data-k='+k+']');let c=+st.querySelector('.arnum').textContent;while(c<n){st.querySelector('.arplus').click();c++;}while(c>n){st.querySelector('.arminus').click();c--;}},[k,n]);
 const answer=z=>setT('t',z.op==='×'?z.res:z.res).then(()=>z.needLeft?setT('o',z.left):0);
 await open(4);await sleep(250);
 const A=await p.evaluate(()=>{const w=document.querySelector('#sTal .arscr'),z=window.__arr;return {z,checks:w.querySelectorAll('.archeck').length,pile:w.querySelectorAll('.arpile .ardot').length,groups:w.querySelectorAll('.arshow .argroup').length,timer:!!w.querySelector('.timer,[class*=timer]'),left:getComputedStyle(w.querySelector('[data-k=o]')).display};});
 ok('level 4 opens: a pile of stars and empty groups, a left-over counter, one check button, no timer',A.z.op==='÷'&&A.z.needLeft&&A.checks===1&&A.pile===A.z.a&&A.groups===A.z.b&&A.left!=='none'&&!A.timer,JSON.stringify(A));
 await p.evaluate(()=>{window.__no=0;const s=window.OREN.sfx;const n=s.no;s.no=function(){window.__no++;return n&&n.apply(this,arguments);};});
 const w0=await p.evaluate(()=>window.__arr);
 await setT('t',w0.res+1);await setT('o',w0.left);
 await p.evaluate(()=>document.querySelector('#sTal .arscr .archeck').click());
 const W=await p.evaluate(()=>{const w=document.querySelector('#sTal .arscr'),sh=w.querySelector('.arshow');return {no:window.__no,stage:sh.dataset.stage,groups:sh.querySelectorAll('.argroup').length,dots:sh.querySelectorAll('.ardot').length,h:window.LEARN.state().k['a:array-share'].h,dis:w.querySelector('.archeck').disabled,ov:!document.querySelector('#ov').hidden};});
 ok('a wrong answer: no failure sound, the shared picture shows, a miss is noted, he can try again',W.no===0&&W.stage==='1'&&W.groups===w0.b&&W.dots===w0.a&&/0$/.test(W.h)&&!W.dis&&!W.ov,JSON.stringify(W));
 await setT('t',w0.res);await setT('o',w0.left+1<9?(w0.left+1):0);
 await p.evaluate(()=>document.querySelector('#sTal .arscr .archeck').click());
 const W2=await p.evaluate(()=>document.querySelector('#sTal .arscr .archeck').disabled);
 ok('the right each but a wrong left over is not accepted',W2===false);
 await setT('o',w0.left);
 await p.evaluate(()=>document.querySelector('#sTal .arscr .archeck').click());
 const R1=await p.evaluate(()=>{const w=document.querySelector('#sTal .arscr'),sh=w.querySelector('.arshow');return {left:sh.querySelectorAll('.ardot.left').length,dis:w.querySelector('.archeck').disabled,txt:w.querySelector('.arsay').textContent.replace(/[֑-ׇ]/g,'')};});
 ok('the right answer locks the check, shows the left-over stars beside the groups and says it is fine',R1.left===w0.left&&R1.dis&&/בסדר גמור/.test(R1.txt),JSON.stringify(R1));
 // (d) multiply shows the filled array
 await open(2);await sleep(250);const m0=await p.evaluate(()=>window.__arr);await answer(m0);
 const M=await p.evaluate(()=>{document.querySelector('#sTal .arscr .archeck').click();const sh=document.querySelector('#sTal .arscr .arshow');return {rows:sh.querySelectorAll('.arline').length,dots:sh.querySelectorAll('.ardot:not(.empty)').length,steps:getComputedStyle(document.querySelector('#sTal .arscr [data-k=o]')).display};});
 ok('multiply: a right answer shows the full array of equal rows, no left-over counter',M.rows===m0.a&&M.dots===m0.res&&M.steps==='none',JSON.stringify(M));
 // #6049 the first help clue fits the sum on the screen: rows for multiplying, equal groups for sharing
 const clue=async lv=>{await open(lv);await sleep(250);return p.evaluate(()=>{const said=[],O=window.OREN,s0=O.say;O.say=t=>said.push(String(t));document.querySelector('#sTal .arscr .helpbtn').click();O.say=s0;
  const b=document.querySelector('#sTal .arscr .helpbox'),F=document.querySelector('.frb,.frbub,.fbub'),n=t=>String(t||'').replace(/[֑-ׇ]/g,'');return {op:window.__arr.op,t:n((b&&!b.hidden?b.textContent:'')+' '+(F?F.textContent:'')+' '+said.join(' '))};});};
 const cM=await clue(2),cS=await clue(3),cL=await clue(4);
 ok('#6049 multiply: the first help clue is about the rows',cM.op==='×'&&/שורה אחר שורה/.test(cM.t),JSON.stringify(cM));
 ok('#6049 sharing (nothing left, and with a left over): the first help clue is about equal groups, never about rows',[cS,cL].every(c=>c.op==='÷'&&/בכל קבוצה/.test(c.t)&&!/שורה/.test(c.t)),JSON.stringify([cS,cL]));
 // (e) adaptive: a perfect round levels up through learn.js
 await open(2);await sleep(250);
 for(let r=0;r<3;r++){const z=await p.evaluate(()=>window.__arr);await answer(z);await p.evaluate(()=>document.querySelector('#sTal .arscr .archeck').click());await sleep(3500);}
 const E=await p.evaluate(()=>{const k=window.LEARN.state().k['a:array-share'];return {h:k.h,l:k.l};});
 ok('the round is recorded by the adaptive engine and a perfect round levels up',/1{3}$/.test(E.h)&&E.l>=3,JSON.stringify(E));
 // #6029 the core block-array picture (times lesson) has the core look: no rows-screen width, padding, gap or centring on it. The expected values are the core's own.
 await p.evaluate(()=>{const O=window.OREN;document.querySelector('#ov').hidden=true;delete O.save.seen['mul-5'];O.startLevel(O.ALLLV.find(l=>l.id==='mul-5-0'));});await sleep(250);
 const K=await p.evaluate(()=>{const a=document.querySelector('#sLearn .lpanel .arr'),s=a&&getComputedStyle(a);return s&&{blocks:a.querySelectorAll('.r i').length,display:s.display,dir:s.flexDirection,direction:s.direction,gap:s.rowGap,padding:s.padding,align:s.alignItems,max:s.maxWidth};});
 const WANT={display:'flex',dir:'column',direction:'ltr',gap:'3px',padding:'0px',align:'normal',max:'none'};
 ok('#6029 the core block-array picture keeps the core style, the rows-screen rules do not apply to it',K&&K.blocks>0&&Object.keys(WANT).every(k=>K[k]===WANT[k]),JSON.stringify(K));
 const bare=require('fs').readFileSync(require('path').join(L.ROOT,'arrays.css'),'utf8').replace(/\/\*[\s\S]*?\*\//g,'').match(/\.arr(?![\w-])[^{]*/g)||[];
 ok('#6029 arrays.css has no rule on the bare .arr class of the core',!bare.length,bare.slice(0,3).join(' | '));
 // (f) nikud, errors
 const S=await p.evaluate(()=>window.ARR.says().filter(x=>/[א-ת]/.test(x)&&!/[֑-ׇ]/.test(x)));
 ok('every Hebrew sentence carries nikud',S.length===0,S.join('|'));
 ok('no page errors',errs.length===0,errs.join('|'));
 await b.close();L.finish('arrays',out);})();
