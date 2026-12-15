// #4065: the first card of the number comparison level (num-cmp1) is one very easy pair, shown with pictures.
const L = require('./lib');
const {chromium}=require('playwright');
(async()=>{const b=await chromium.launch();const p=await b.newPage();const errs=[];p.on('pageerror',e=>errs.push(e.message));
await p.goto(L.URL);
const r=await p.evaluate(()=>{const O=window.__oren4;const bad=[];
 const lv=O.ALLLV.find(x=>x.u&&x.u.id==='num-cmp1'&&x.type==='learn')||O.ALLLV.find(x=>x.u&&x.u.id==='num-cmp1');if(!lv)return ['no level num-cmp1'];
 for(let t=0;t<60;t++){
  const q=lv.gen(0);const {a,b}=q.chk||{};
  if(!q.chk||q.chk.t!=='cmp')bad.push('first card is not a plain comparison');
  else{
   if(a%10||b%10||Math.abs(a-b)<20||a>90||b>90||a<10||b<10)bad.push('first pair not very easy '+a+','+b);
   if((q.pr.match(/class="btwrap"/g)||[]).length!==2)bad.push('first card needs two pictures');
   if(!/[ְ-ׇ]/.test(q.pr.replace(/<[^>]*>/g,'')))bad.push('first card sentence has no nikud');
   if(q.opts.join('')!=='<=>')bad.push('options changed (no new button)');
   if(q.opts[q.ans]!==(a<b?'<':a>b?'>':'='))bad.push('wrong answer');
   if(!/[א-ת]/.test(O.qSpeech(q)))bad.push('no spoken Hebrew');
  }}
 return bad;});
await b.close();
if(errs.length)r.push(...errs);
if(r.length){console.log('FAIL',r.slice(0,10));process.exit(1);}console.log('ok cmp-first');})();
