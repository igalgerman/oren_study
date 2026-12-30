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
await L.noCoach(p);
for (const id of ['num-cmp1-1','num-cmp1-2']) {
 const opened=await p.evaluate(id=>{
  const O=window.__oren4,lv=O.ALLLV.find(x=>x.id===id);
  O.save.story[lv.w.id+'-in']=1;
  O.startLevel(lv);
  const fresh=document.querySelectorAll('#qa .btwrap').length;
  document.querySelector('#btnBack').click();
  O.startLevel(lv);
  return {fresh, pictures:document.querySelectorAll('#qa .btwrap').length, later:O.play.qs.slice(1).map(O.qkey)};
 },id);
 if(opened.fresh)r.push(id+' a new round opened with the easy pair');
 if(opened.pictures!==2)r.push(id+' reopened without the learn-level pictures');
 await L.sleep(500);
 await p.evaluate(()=>{const c=window.__oren4.play.choice;c.row.children[c.ans].click();});
 await p.waitForFunction(()=>window.__oren4.play.i===1&&!window.__oren4.play.lock);
 const later=await p.evaluate(()=>{const O=window.__oren4;return {keys:O.play.qs.slice(1).map(O.qkey), pictures:document.querySelectorAll('#qa .btwrap').length};});
 if(later.pictures||JSON.stringify(later.keys)!==JSON.stringify(opened.later))r.push(id+' changed the later questions');
 const again=await p.evaluate(id=>{
  const O=window.__oren4;
  document.querySelector('#btnBack').click();
  O.startLevel(O.ALLLV.find(x=>x.id===id));
  return document.querySelectorAll('#qa .btwrap').length;
 },id);
 if(again)r.push(id+' played and left, then opened with the easy pair');
}
// The learn level played to the end, then continue: the game level opens with a regular comparison.
await p.evaluate(()=>{
 localStorage.removeItem('oren4-left');
 const O=window.__oren4,lv=O.ALLLV.find(x=>x.id==='num-cmp1-0');
 O.save.seen['num-cmp1']=1;
 O.setFast(true);
 O.startLevel(lv);
});
for(let k=0;k<12;k++){
 await p.waitForFunction(()=>{const pl=window.__oren4.play;return pl.finished||!pl.lock;});
 if(await p.evaluate(()=>window.__oren4.play.finished))break;
 await L.sleep(500);
 await p.evaluate(()=>{const c=window.__oren4.play.choice;c.row.children[c.ans].click();});
}
await p.locator('#ov .btnrow:not([hidden]) .bigbtn').filter({hasText:'הַמְשֵׁךְ'}).click();
await p.waitForFunction(()=>window.__oren4.play?.lv.id==='num-cmp1-1');
if(await p.evaluate(()=>document.querySelectorAll('#qa .btwrap').length))r.push('continue from the learn level opened the game level with the easy pair');
await p.evaluate(()=>{window.__oren4.setFast(false);document.querySelector('#btnBack').click();});
const priorLater=await p.evaluate(()=>{
 const O=window.__oren4,lv=O.ALLLV.find(x=>x.id==='num-cmp1-2');
 O.save.story.intro=1;
 window.TAL.S().prof={an:'cat',col:'#3a8fc4',love:'art'};
 window.OREN.persist();
 // Synthetic round saved by the old entry path, with the original first card and no answers.
 const qs=O.uniq(lv.gen,lv.n);
 O.playLevel(lv,qs);
 return qs.slice(1).map(O.qkey);
});
await p.reload();
await L.noCoach(p);
await p.locator('#btnStart').click();
const resumed=await p.evaluate(()=>{
 const O=window.__oren4;
 return {id:O.play?.lv.id, pictures:document.querySelectorAll('#qa .btwrap').length, later:O.play?.qs.slice(1).map(O.qkey)};
});
if(resumed.id!=='num-cmp1-2'||resumed.pictures!==2||JSON.stringify(resumed.later)!==JSON.stringify(priorLater))r.push('the saved opening was not updated in place');
await b.close();
if(errs.length)r.push(...errs);
L.finish('cmp-first',r.length?['FAIL '+r.slice(0,10).join(' | ')]:['PASS cmp-first: the opener card is one very easy pair with pictures']);})();
