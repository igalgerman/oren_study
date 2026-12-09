/* ===== TENS AND ONES BLOCKS (#3183, slice B1 of #3175): add and subtract with place value, hands-on =====
   A number is built from rods (a rod = ten) and cubes (a cube = one). The kid sees the two numbers as blocks, sets how many rods and cubes
   the answer has with - / + (his own blocks draw as he sets them) and presses "check".
   Right: the blocks MOVE and he sees why: when the cubes reach ten they join into a new rod (a ten forms), or a rod breaks into ten cubes
   (a ten breaks) when there are too few cubes to take away; then the result. Wrong: no failure sound, the same blocks are shown (the regrouped
   stage, the ten ringed) so he can count again, and he retries (no limit, only the first check is marked).
   Three sums = one mission (a mission of the thinking tower, so the day path can pick it). Difficulty is the skill model (learn.js, skill
   'a:place-blocks', levels 1-5, the #1081 band): 1 add to 19, 2 add two-digit no carry, 3 add with a carry, 4 subtract no borrow, 5 subtract with a borrow. No timer.
     PLACE.gen(l,rand)  three sums {op,a,b} of level l (rand(min,max) injectable: synthetic tests)
     PLACE.stages(op,a,b)  the block picture of a sum: {kind:'form'|'break'|'none', s1:{rods,cubes,ring,gone:{rods,cubes}}, s2:{rods,cubes,fresh}, res}
     PLACE.says() every kid sentence (registered with T.addSay for the voice pregen) */
(()=>{'use strict';const O=window.OREN,T=window.TAL;if(!O||!T)return;const {h,$}=O;
const ID='place-blocks',SK='a:'+ID,N=3,SEP='⁣',LEVELS=5;
const INTRO='בּוֹא נִבְנֶה מִסְפָּרִים מִקֻּבִּיּוֹת! מוֹט הוּא עֶשֶׂר, וְקֻבִּיָּה הִיא אַחַת.';
const PLUS='וְעוֹד',MINUS='פָּחוֹת',ASK='כַּמָּה מוֹטוֹת וְכַמָּה קֻבִּיּוֹת יֵשׁ בַּתְּשׁוּבָה?',HOW='בְּחַר, וְאַחַר כָּךְ בְּדֹק.';
const LOOK='כִּמְעַט! בּוֹא נִסְפֹּר בַּקֻּבִּיּוֹת וּנְנַסֶּה שׁוּב.',LOOKF='שִׂים לֵב: עֶשֶׂר קֻבִּיּוֹת הִצְטָרְפוּ לְמוֹט. נִסְפֹּר שׁוּב.',LOOKB='שִׂים לֵב: מוֹט אֶחָד נִפְרַד לְעֶשֶׂר קֻבִּיּוֹת. נִסְפֹּר שׁוּב.';
const OK='יָפֶה! הִנֵּה הַתְּשׁוּבָה.',OKF='עֶשֶׂר קֻבִּיּוֹת הִצְטָרְפוּ וְנַעֲשׂוּ מוֹט חָדָשׁ!',OKB='מוֹט נִפְרַד לְעֶשֶׂר קֻבִּיּוֹת, וְעַכְשָׁיו אֶפְשָׁר לְהוֹרִיד!';
const DONE='כָּל הַתַּרְגִּילִים בְּנוּיִים! הַמּוֹטוֹת וְהַקֻּבִּיּוֹת מְסֻדָּרִים.',TITLE='מוֹטוֹת וְקֻבִּיּוֹת',BTN='בְּדֹק';
const HC='סְפֹר אֶת הַמּוֹטוֹת, וְאַחַר כָּךְ אֶת הַקֻּבִּיּוֹת.',HNA='כְּשֶׁיֵּשׁ עֶשֶׂר קֻבִּיּוֹת, הֵן נַעֲשׂוֹת מוֹט אֶחָד.',HNS='כְּשֶׁאֵין מַסְפִּיק קֻבִּיּוֹת, מְפָרְקִים מוֹט לְעֶשֶׂר קֻבִּיּוֹת.';
window.HELP_TEXTS=(window.HELP_TEXTS||[]).concat([HC,HNA,HNS]);
const TENS='מוֹטוֹת',ONES='קֻבִּיּוֹת';
const rand=(a,b)=>O.rand(a,b);
/* one sum of a level; r(min,max) is the random source */
function one(lv,r){let a,b,op='+';
  if(lv===1){const ao=r(0,8);a=10+ao;b=r(1,9-ao);}
  else if(lv===2){const at=r(1,4),bt=r(1,4),ao=r(0,8),bo=r(1,9-ao);a=at*10+ao;b=bt*10+bo;}
  else if(lv===3){const at=r(1,4),bt=r(0,4),ao=r(3,9),bo=r(10-ao,9);a=at*10+ao;b=bt*10+bo;}
  else if(lv===4){op='−';const at=r(2,6),bt=r(0,at-1),bo=r(1,8),ao=r(bo,9);a=at*10+ao;b=bt*10+bo;}
  else{op='−';const at=r(2,6),bt=r(0,at-1),ao=r(0,8),bo=r(ao+1,9);a=at*10+ao;b=bt*10+bo;}
  return {op,a,b};}
const clamp=l=>Math.max(1,Math.min(LEVELS,l|0||1));
function gen(l,r){r=r||rand;const lv=clamp(l),out=[];
  for(let t=0;t<400&&out.length<N;t++){const s=one(lv,r);if(!out.some(q=>q.a===s.a&&q.b===s.b))out.push(s);}
  return out;}
const T10=n=>Math.floor(n/10),O10=n=>n%10;
/* the block picture of a sum: s1 = the regrouped stage (a ring of ten cubes that will join, or the ten cubes of a broken rod; b's blocks crossed out
   for a subtraction), s2 = the result (fresh = the rod that was just formed) */
function stages(op,a,b){const aT=T10(a),aO=O10(a),bT=T10(b),bO=O10(b);
  if(op==='+'){const res=a+b,over=aO+bO>=10;
    return {kind:over?'form':'none',res,s1:{rods:aT+bT,cubes:aO+bO,ring:over?10:0,gone:{rods:0,cubes:0}},s2:{rods:T10(res),cubes:O10(res),fresh:over?1:0}};}
  const res=a-b,under=bO>aO;
  return {kind:under?'break':'none',res,s1:{rods:under?aT-1:aT,cubes:under?aO+10:aO,ring:under?10:0,gone:{rods:bT,cubes:bO}},s2:{rods:T10(res),cubes:O10(res),fresh:0}};}
/* blocks as HTML: a rod = one tall bar (ten), a cube = one small square; ring = the LAST n cubes are ringed; gone = the first rods / cubes are crossed out */
const rodH=c=>`<i class="plrod${c}"></i>`,cubeH=c=>`<i class="plcube${c}"></i>`;
function blocks(rods,cubes,o){o=o||{};const g=o.gone||{rods:0,cubes:0},ring=o.ring||0,fresh=o.fresh||0;let s='<span class="plrods">';
  for(let k=0;k<rods;k++)s+=rodH((k<g.rods?' x':'')+(k>=rods-fresh?' new':''));
  s+='</span><span class="plcubes">';
  for(let k=0;k<cubes;k++)s+=cubeH((k<g.cubes?' x':'')+(k>=cubes-ring?' ring':''));
  return s+'</span>';}
const blockSet=(n,cls)=>`<span class="plset ${cls||''}" data-n="${n}">${blocks(T10(n),O10(n))}</span>`;
const sayN=n=>n+'.';
const says=()=>[INTRO,PLUS,MINUS,ASK,HOW,LOOK,LOOKF,LOOKB,OK,OKF,OKB,DONE,TITLE,BTN,HC,HNA,HNS,...Array.from({length:100},(_,k)=>sayN(k))];
function run(back){const LN=window.LEARN;let lv=1;
  if(LN&&LN.start)try{LN.setMax(SK,LEVELS);lv=LN.start(SK,1)|0||1;}catch(e){lv=1;}
  let HB=null;const sums=gen(lv);let i=0,err=0,gems=0,lock=false,missed=false,misses=0,t0=Date.now(),tv=0,ov=0;
  O.setScreen('sTal','sea',back);const s=$('#sTal');s.innerHTML='';
  const wrap=h('div','place');s.appendChild(wrap);
  const stepper=(k,lab)=>`<div class="plstep" data-k="${k}"><span class="pllab">${lab}</span><button class="bigbtn plminus" aria-label="-">−</button><b class="plnum ltr">0</b><button class="bigbtn plplus" aria-label="+">+</button></div>`;
  wrap.innerHTML=`<div class="plq"></div><div class="plshow" data-stage="0"></div><div class="plsay"></div><div class="plmine"></div><div class="plsteps">${stepper('t',TENS)}${stepper('o',ONES)}</div><button class="bigbtn plcheck">${BTN}</button>`;
  const q=c=>wrap.querySelector(c),qq=q('.plq'),show=q('.plshow'),say=q('.plsay'),mine=q('.plmine'),chk=q('.plcheck');
  const cur=()=>sums[i],res=()=>stages(cur().op,cur().a,cur().b).res;
  const paint=()=>{mine.innerHTML=blocks(tv,ov);q('[data-k=t] .plnum').textContent=tv;q('[data-k=o] .plnum').textContent=ov;};
  const setV=(t,o)=>{tv=Math.max(0,Math.min(9,t));ov=Math.max(0,Math.min(9,o));paint();};
  const hook=()=>{const st=stages(cur().op,cur().a,cur().b);window.__place={op:cur().op,a:cur().a,b:cur().b,res:st.res,kind:st.kind,round:i,level:lv,sums:sums.map(x=>({op:x.op,a:x.a,b:x.b}))};};
  const sayLine=m=>{say.textContent=m;O.say(T.spk(m));};
  const note=ok=>{if(!ok){if(missed)return;missed=true;err++;}else if(missed)return;if(LN&&LN.record)try{(O.evAns&&O.evAns(ok?1:0,{m:ID,lv,tr:0}),LN.record(SK,!!ok,true,Date.now()-t0));}catch(x){}};
  const showQ=first=>{const c=cur();lock=false;missed=false;misses=0;t0=Date.now();if(O.evQ)O.evQ(ID+'|'+i+':'+c.a+c.op+c.b,{m:ID,lv});
    qq.innerHTML=blockSet(c.a,'pla')+`<b class="plop">${c.op==='+'?'+':'−'}</b>`+blockSet(c.b,'plb')+`<span class="pleq ltr">${c.a} ${c.op==='+'?'+':'−'} ${c.b}</span>`;
    show.dataset.stage='0';show.dataset.kind='';show.innerHTML='';setV(0,0);say.textContent=first?INTRO:HOW;T.hudT(TITLE,T.progressBar(i,N));hook();chk.disabled=false;helpBtn();
    O.sayNow=(first?INTRO+SEP:'')+sayN(c.a)+SEP+(c.op==='+'?PLUS:MINUS)+SEP+sayN(c.b)+SEP+ASK+SEP+HOW;};
  const stage=n=>{const st=stages(cur().op,cur().a,cur().b),d=n===1?st.s1:st.s2;show.dataset.stage=String(n);show.dataset.kind=st.kind;
    show.innerHTML=blocks(d.rods,d.cubes,d);};
  const helpBtn=()=>{if(window.HELP&&HELP.button){HB=HELP.button(wrap,{steps:3,clue:()=>HC,narrow:()=>cur().op==='+'?HNA:HNS,answer:()=>{if(!lock){note(false);setV(T10(res()),O10(res()));}return `<b class="hq-a">${res()}</b>`;}});}};
  const finish=()=>{if(LN&&LN.done)try{LN.done(SK);}catch(e){}O.persist();sayLine(DONE);
    setTimeout(()=>{if(!wrap.isConnected)return;T.finishAct(ID,err,N,gems,back,()=>run(back),TITLE);},O.D(1500));};
  wrap.querySelectorAll('.plstep').forEach(x=>{const d=x.dataset.k==='t'?(a=>setV(tv+a,ov)):(a=>setV(tv,ov+a));x.querySelector('.plminus').onclick=()=>{if(!lock)d(-1);};x.querySelector('.plplus').onclick=()=>{if(!lock)d(1);};});
  chk.onclick=()=>{if(lock||!wrap.isConnected)return;const st=stages(cur().op,cur().a,cur().b);
    if(tv*10+ov!==st.res){note(false);O.sfx.pop&&O.sfx.pop(1);/* #3183 a wrong answer shows the blocks, never a failure sound */
      if(HB&&HB.offer&&++misses>=2)HB.offer();stage(1);sayLine(st.kind==='form'?LOOKF:st.kind==='break'?LOOKB:LOOK);return;}
    lock=true;chk.disabled=true;note(true);
    const g=missed?1:2;gems+=g;O.addGems(g,chk);O.sfx.ok(i);
    stage(1);sayLine(OK+(st.kind==='form'?' '+OKF:st.kind==='break'?' '+OKB:''));
    setTimeout(()=>{if(!wrap.isConnected)return;stage(2);},O.D(1300));
    setTimeout(()=>{if(!wrap.isConnected)return;i++;if(i>=N)finish();else showQ(false);},O.D(3200));};
  showQ(true);}
const act={id:ID,name:TITLE,icon:()=>'<span style="font-size:34px">🧱</span>',run};
const addAct=(bid,a)=>{const b=T.BUILD.find(x=>x.id===bid);if(!b||T.ACT[a.id])return;a.b=b;b.acts.push(a);T.ACT[a.id]=a;};
addAct('think',act);
T.addSay&&T.addSay(says());T.addChoices&&T.addChoices([TITLE]);
window.PLACE={says,gen,stages,blocks,LEVELS};
})();
