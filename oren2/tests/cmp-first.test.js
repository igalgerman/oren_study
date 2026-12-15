// #4065: the first card of the number comparison level (num-cmp1) is one very easy pair, shown with pictures.
const L = require('./lib');
const {chromium}=require('playwright');
(async()=>{const b=await chromium.launch();const p=await b.newPage();const errs=[];p.on('pageerror',e=>errs.push(e.message));
await p.goto(L.URL);
const r=await p.evaluate(()=>{const O=window.__oren4;const bad=[];
 const lv=O.ALLLV.find(x=>x.id==='num-cmp1-0');if(!lv||lv.type!=='learn')return ['no learn level num-cmp1-0'];
 const other=['num-cmp1-1','num-cmp1-2'].map(id=>O.ALLLV.find(x=>x.id===id));
 for(let t=0;t<80;t++){for(const o of other){const q=o.gen(0);if(q.say||/btwrap/.test(q.pr))bad.push('opener leaked into '+o.id+' (game/chal/speed use gen(0))');}
  const q=lv.gen(1);if(q.say)bad.push('opener on a later card');}
 const list=window.OREN.mathSpeechList();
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
 const seen=new Set();for(let t=0;t<4000;t++)seen.add(O.qSpeech(lv.gen(0)));
 if(seen.size!==30)bad.push('opener has '+seen.size+' distinct sentences, expected 30 (5 big x 3 small x 2 sides)');
 const miss=[...seen].filter(x=>!list.includes(x));if(miss.length)bad.push(miss.length+' opener sentences missing from the pregen list');
 return bad;});
await b.close();
if(errs.length)r.push(...errs);
L.finish('cmp-first',r.length?['FAIL '+r.slice(0,10).join(' | ')]:['PASS cmp-first: the opener card is one very easy pair with pictures']);})();
