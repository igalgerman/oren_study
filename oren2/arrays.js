/* ===== ROWS AND GROUPS (#3184, slice B2 of #3175): multiply as an array, divide as fair sharing, hands-on =====
   Multiply = an array of equal rows (a rows of b dots). Divide = fair sharing of a stars into b equal groups; what cannot be shared is
   "left over" (set aside, never a failure). The kid sets the answer with - / + (his own dots draw as he sets them) and presses "check".
   Right: the full picture shows (the array filled row by row, or the stars dealt into the groups, the left-over ones beside them).
   Wrong: no failure sound, the same picture is shown so he can count again, and he retries (no limit, only the first check is marked).
   Three sums = one mission (a mission of the thinking tower). Difficulty is the skill model (learn.js, skill 'a:array-share', levels 1-5):
   1 small arrays, 2 arrays to 5x5, 3 share with nothing left, 4 share with a left over, 5 an array then shares with a left over. Facts stay within 6x6. No timer.
     ARR.gen(l,rand)  three sums {op:'×'|'÷',a,b} of level l (rand(min,max) injectable: synthetic tests)
     ARR.stages(op,a,b)  the picture of a sum: {kind:'array'|'share',rows,cols | groups,each,left,items,res}
     ARR.says() every kid sentence (registered with T.addSay for the voice pregen) */
(()=>{'use strict';const O=window.OREN,T=window.TAL;if(!O||!T)return;const {h,$}=O;
const ID='array-share',SK='a:'+ID,N=3,SEP='⁣',LEVELS=5;
const INTRO='בּוֹא נְסַדֵּר בְּשׁוּרוֹת, וּנְחַלֵּק בְּשָׁוֶה!';
const ROWS='שׁוּרוֹת',EACHROW='בְּכָל שׁוּרָה',SHARE='כּוֹכָבִים, מְחַלְּקִים בְּשָׁוֶה בֵּין',GROUPS='קְבוּצוֹת';
const ASKM='כַּמָּה נְקֻדּוֹת יֵשׁ בְּסַךְ הַכֹּל?',ASKS='כַּמָּה כּוֹכָבִים בְּכָל קְבוּצָה?',ASKL='כַּמָּה כּוֹכָבִים בְּכָל קְבוּצָה, וְכַמָּה נִשְׁאֲרוּ בַּצַּד?',HOW='בְּחַר, וְאַחַר כָּךְ בְּדֹק.';
const LOOKM='כִּמְעַט! נִסְפֹּר שׁוּרָה אַחַר שׁוּרָה, וּנְנַסֶּה שׁוּב.',LOOKS='כִּמְעַט! נַחֲלֹק כּוֹכָב לְכָל קְבוּצָה, וּנְנַסֶּה שׁוּב.';
const OKM='יָפֶה! כָּל הַשּׁוּרוֹת שָׁווֹת.',OKS='יָפֶה! כָּל הַקְּבוּצוֹת שָׁווֹת.',OKL='מַה שֶּׁנִּשְׁאַר בַּצַּד, זֶה בְּסֵדֶר גָּמוּר!';
const DONE='כָּל הַתַּרְגִּילִים מְסֻדָּרִים! הַשּׁוּרוֹת וְהַקְּבוּצוֹת שָׁווֹת.',TITLE='שׁוּרוֹת וּקְבוּצוֹת',BTN='בְּדֹק';
const HC='סְפֹר שׁוּרָה אַחַר שׁוּרָה.',HCS='בְּכָל קְבוּצָה צָרִיךְ לִהְיוֹת אוֹתוֹ מִסְפַּר כּוֹכָבִים.',HNM='כָּל שׁוּרָה שָׁווָה, אֶפְשָׁר לִסְפֹּר בִּדְלוּגִים.',HNS='נוֹתְנִים כּוֹכָב לְכָל קְבוּצָה, שׁוּב וָשׁוּב, עַד שֶׁאִי אֶפְשָׁר.';
window.HELP_TEXTS=(window.HELP_TEXTS||[]).concat([HC,HCS,HNM,HNS]);
const TOT='בְּסַךְ הַכֹּל',EACHG='בְּכָל קְבוּצָה',LEFT='נִשְׁאֲרוּ';
const rand=(a,b)=>O.rand(a,b);
function one(lv,r,idx){
  if(lv===1)return {op:'×',a:r(2,3),b:r(2,4)};
  if(lv===2)return {op:'×',a:r(2,5),b:r(2,5)};
  if(lv===3){const g=r(2,5),e=r(2,5);return {op:'÷',a:g*e,b:g};}
  if(lv===4){const g=r(2,4),e=r(2,5);return {op:'÷',a:g*e+r(1,g-1),b:g};}
  if(idx===0)return {op:'×',a:r(3,6),b:r(3,6)};
  const g=r(3,5),e=r(3,6);return {op:'÷',a:g*e+r(1,g-1),b:g};}
const clamp=l=>Math.max(1,Math.min(LEVELS,l|0||1));
function gen(l,r){r=r||rand;const lv=clamp(l),out=[];
  for(let t=0;t<400&&out.length<N;t++){const s=one(lv,r,out.length);if(!out.some(q=>q.a===s.a&&q.b===s.b&&q.op===s.op))out.push(s);}
  return out;}
/* the picture of a sum: multiply = rows x cols; divide = items shared into groups, each gets `each`, `left` stay beside the groups */
function stages(op,a,b){
  if(op==='×')return {kind:'array',rows:a,cols:b,res:a*b,left:0};
  const each=Math.floor(a/b);return {kind:'share',groups:b,each,left:a%b,items:a,res:each};}
const dot=c=>`<i class="ardot${c||''}"></i>`;
/* array: rows of dots (filled = how many are drawn, the rest are empty slots) */
function arrayH(rows,cols,filled){let s='<span class="arrgrid">',k=0;
  for(let r=0;r<rows;r++){s+='<span class="arline">';for(let c=0;c<cols;c++){s+=dot(k<filled?'':' empty');k++;}s+='</span>';}return s+'</span>';}
/* groups: `groups` boxes each with `each` stars; `left` stars beside them */
function shareH(groups,each,left){let s='<span class="argroups">';
  for(let g=0;g<groups;g++){s+='<span class="argroup">';for(let k=0;k<each;k++)s+=dot('');s+='</span>';}
  s+='</span>';if(left){s+='<span class="arleft">';for(let k=0;k<left;k++)s+=dot(' left');s+='</span>';}return s;}
const sayN=n=>n+'.';
const says=()=>[INTRO,ROWS,EACHROW,SHARE,GROUPS,ASKM,ASKS,ASKL,HOW,LOOKM,LOOKS,OKM,OKS,OKL,DONE,TITLE,BTN,HC,HCS,HNM,HNS,TOT,EACHG,LEFT,...Array.from({length:100},(_,k)=>sayN(k))];
function run(back){const LN=window.LEARN;let lv=1;
  if(LN&&LN.start)try{LN.setMax(SK,LEVELS);lv=LN.start(SK,1)|0||1;}catch(e){lv=1;}
  let HB=null;const sums=gen(lv);let i=0,err=0,gems=0,lock=false,missed=false,misses=0,t0=Date.now(),tv=0,ov=0;
  O.setScreen('sTal','sea',back);const s=$('#sTal');s.innerHTML='';
  const wrap=h('div','arscr');s.appendChild(wrap);
  const stepper=(k,lab)=>`<div class="arstep" data-k="${k}"><span class="arlab">${lab}</span><button class="bigbtn arminus" aria-label="-">−</button><b class="arnum ltr">0</b><button class="bigbtn arplus" aria-label="+">+</button></div>`;
  wrap.innerHTML=`<div class="arq"></div><div class="arshow" data-stage="0"></div><div class="arsay"></div><div class="armine"></div><div class="arsteps">${stepper('t','')}${stepper('o',LEFT)}</div><button class="bigbtn archeck">${BTN}</button>`;
  const q=c=>wrap.querySelector(c),qq=q('.arq'),show=q('.arshow'),say=q('.arsay'),mine=q('.armine'),chk=q('.archeck');
  const cur=()=>sums[i],st=()=>stages(cur().op,cur().a,cur().b),needLeft=()=>cur().op==='÷'&&lv>=4;
  const MAXV=40;
  const paint=()=>{const c=cur();mine.innerHTML=c.op==='×'?`<span class="arflat">${Array.from({length:tv},()=>dot()).join('')}</span>`:shareH(c.b,tv,ov);
    q('[data-k=t] .arnum').textContent=tv;q('[data-k=o] .arnum').textContent=ov;};
  const setV=(t,o)=>{tv=Math.max(0,Math.min(MAXV,t));ov=Math.max(0,Math.min(9,o));paint();};
  const hook=()=>{const z=st();window.__arr={op:cur().op,a:cur().a,b:cur().b,res:z.res,left:z.left,kind:z.kind,needLeft:needLeft(),round:i,level:lv,sums:sums.map(x=>({op:x.op,a:x.a,b:x.b}))};};
  const sayLine=m=>{say.textContent=m;O.say(T.spk(m));};
  const note=ok=>{if(!ok){if(missed)return;missed=true;err++;}else if(missed)return;if(LN&&LN.record)try{(O.evAns&&O.evAns(ok?1:0,{m:ID,lv,tr:0}),LN.record(SK,!!ok,true,Date.now()-t0));}catch(x){}};
  const picture=z=>z.kind==='array'?arrayH(z.rows,z.cols,z.rows*z.cols):shareH(z.groups,z.each,z.left);
  const showQ=first=>{const c=cur(),z=st();lock=false;missed=false;misses=0;t0=Date.now();if(O.evQ)O.evQ(ID+'|'+i+':'+c.a+c.op+c.b,{m:ID,lv});
    qq.innerHTML=c.op==='×'?`<b class="arn">${c.a}</b><span class="arw">${ROWS}</span><b class="arn">${c.b}</b><span class="arw">${EACHROW}</span><span class="areq ltr">${c.a} × ${c.b}</span>`
      :`<b class="arn">${c.a}</b><span class="arw">${SHARE}</span><b class="arn">${c.b}</b><span class="arw">${GROUPS}</span><span class="areq ltr">${c.a} ÷ ${c.b}</span>`;
    show.dataset.stage='0';show.dataset.kind=z.kind;show.innerHTML=c.op==='×'?arrayH(c.a,c.b,0):`<span class="arpile">${Array.from({length:c.a},()=>dot()).join('')}</span>`+shareH(c.b,0,0);
    q('[data-k=o]').style.display=needLeft()?'':'none';q('[data-k=t] .arlab').textContent=c.op==='×'?TOT:EACHG;
    setV(0,0);say.textContent=first?INTRO:HOW;T.hudT(TITLE,T.progressBar(i,N));hook();chk.disabled=false;helpBtn();
    const ask=c.op==='×'?ASKM:needLeft()?ASKL:ASKS;
    O.sayNow=(first?INTRO+SEP:'')+sayN(c.a)+SEP+(c.op==='×'?ROWS+SEP+sayN(c.b)+SEP+EACHROW:SHARE+SEP+sayN(c.b)+SEP+GROUPS)+SEP+ask+SEP+HOW;};
  const stage=n=>{const z=st();show.dataset.stage=String(n);show.dataset.kind=z.kind;show.innerHTML=picture(z);};
  const helpBtn=()=>{if(window.HELP&&HELP.button){HB=HELP.button(wrap,{steps:3,clue:()=>cur().op==='×'?HC:HCS,narrow:()=>cur().op==='×'?HNM:HNS,answer:()=>{const z=st();if(!lock){note(false);setV(z.kind==='array'?z.res:z.each,z.left);}return `<b class="hq-a">${z.res}</b>`;}});}};
  const finish=result=>{sayLine(DONE);
    T.stay(wrap,result,O.D(1500));};
  wrap.querySelectorAll('.arstep').forEach(x=>{const d=x.dataset.k==='t'?(a=>setV(tv+a,ov)):(a=>setV(tv,ov+a));x.querySelector('.arminus').onclick=()=>{if(!lock)d(-1);};x.querySelector('.arplus').onclick=()=>{if(!lock)d(1);};});
  chk.onclick=()=>{if(lock||!wrap.isConnected)return;const z=st(),c=cur();
    const right=c.op==='×'?tv===z.res:tv===z.each&&(!needLeft()||ov===z.left);
    if(!right){note(false);O.sfx.pop&&O.sfx.pop(1);/* #3184 a wrong answer shows the picture, never a failure sound */
      if(HB&&HB.offer&&++misses>=2)HB.offer();stage(1);sayLine(c.op==='×'?LOOKM:LOOKS);return;}
    lock=true;chk.disabled=true;note(true);
    const g=missed?1:2;gems+=g;O.addGems(g,chk);O.sfx.ok(i);
    stage(1);sayLine((c.op==='×'?OKM:OKS)+(z.left?' '+OKL:''));
    T.stay(wrap,()=>stage(2),O.D(1300));
    let result;
    if(i===N-1){if(LN&&LN.done)try{LN.done(SK);}catch(e){}O.persist();result=T.settleCard(ID,err,N,gems,back,()=>run(back),TITLE);}
    T.stay(wrap,()=>{i++;if(result)finish(result);else showQ(false);},O.D(3200));};
  showQ(true);}
const act={id:ID,name:TITLE,icon:()=>'<span style="font-size:34px">🔢</span>',run};
const addAct=(bid,a)=>{const b=T.BUILD.find(x=>x.id===bid);if(!b||T.ACT[a.id])return;a.b=b;b.acts.push(a);T.ACT[a.id]=a;};
addAct('think',act);
T.addSay&&T.addSay(says());T.addChoices&&T.addChoices([TITLE]);
window.ARR={says,gen,stages,arrayH,shareH,LEVELS};
})();
