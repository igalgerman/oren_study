/* ===== THE BROKEN BRIDGES (#998, slice 2 of #682): ONE story action where math moves the story =====
   The chaser (the Mixer) broke the bridges on the road to the tower. At each gap the kid MEASURES it: the gap is drawn as a row of
   unit squares (a ruler), he counts them, sets the number of planks with - / + and presses "check".
   Right: the planks lay down across the gap one by one and the hero walks over to the other side (the world changes), the next bridge is next.
   Wrong: nothing is built, one short line says too short / too long, he counts again and retries (no limit, only the first check is marked).
   Three bridges = one mission (a mission of the thinking tower, so the day path can pick it). The widths come from the skill model
   (learn.js, skill 'a:bridge-measure', levels 1-5): the first check of each bridge is recorded once, the round is closed at the end.
     BRIDGE.says()   every kid sentence (registered with T.addSay for the voice pregen)
     BRIDGE.range(l) [min, max] gap width (in squares) at skill level l */
(()=>{'use strict';const O=window.OREN,T=window.TAL;if(!O||!T)return;const {h,$}=O;
const ID='bridge-measure',SK='a:'+ID,N=3,SEP='⁣';
const RANGE=[[2,5],[4,8],[6,12],[8,16],[12,24]];
const ORD=[
 {say:'הַגֶּשֶׁר הָרִאשׁוֹן שָׁבוּר. כַּמָּה קְרָשִׁים צָרִיךְ?'},
 {say:'הַגֶּשֶׁר הַשֵּׁנִי שָׁבוּר. כַּמָּה קְרָשִׁים צָרִיךְ?'},
 {say:'הַגֶּשֶׁר הָאַחֲרוֹן שָׁבוּר. כַּמָּה קְרָשִׁים צָרִיךְ?'}];
const INTRO='הַמְּבַלְבֵּל שָׁבַר אֶת הַגְּשָׁרִים! בּוֹא נָמֹד כָּל רֶוַח וְנִבְנֶה גֶּשֶׁר.';
const HOW='סְפֹר אֶת הַמִּשְׁבְּצוֹת, בְּחַר מִסְפָּר, וְאַחַר כָּךְ בְּדֹק.';
const SHORT='הַגֶּשֶׁר קָצָר מִדַּי. נְנַסֶּה שׁוּב!',LONG='הַגֶּשֶׁר אָרֹךְ מִדַּי. נְנַסֶּה שׁוּב!';
const HC='סְפֹר אֶת הָרִבּוּעִים בָּרֶוַח, אֶחָד אֶחָד.',HN='כָּל רִבּוּעַ חֲמִישִׁי מְסֻמָּן. סְפֹר בַּחֲמִישִׁיּוֹת.';/* #3157 the help ladder */
window.HELP_TEXTS=(window.HELP_TEXTS||[]).concat([HC,HN]);/* #3157 pregen makes the friend's hint lines */
const OK='בָּנִינוּ גֶּשֶׁר! עָבַרְנוּ לַצַּד הַשֵּׁנִי.';
const DONE='כָּל הַגְּשָׁרִים בְּנוּיִים! הִגַּעְנוּ לַמִּגְדָּל.',TITLE='הַגְּשָׁרִים הַשְּׁבוּרִים',BTN='בְּדֹק';
const range=l=>RANGE[Math.max(1,Math.min(RANGE.length,l|0||1))-1];
const MAXV=RANGE[RANGE.length-1][1]+6;
const widthsFor=lv=>{const [a,b]=range(lv),out=[];for(let t=0;t<200&&out.length<N;t++){const w=O.rand(a,b);if(!out.includes(w))out.push(w);}while(out.length<N)out.push(a+out.length);return out;};
/* the hero (an original little explorer, viewBox 40x56) and the three bridge marks of the road */
const HERO='<svg class="brhero" viewBox="0 0 40 56" aria-hidden="true"><circle cx="20" cy="12" r="9" fill="#ffd9b0" stroke="#a8743c" stroke-width="2"/><path d="M10 9C12 1 28 1 30 9Z" fill="#2f8fb0"/><rect x="11" y="22" width="18" height="20" rx="6" fill="#e0453a" stroke="#a42a22" stroke-width="2"/><rect x="12" y="42" width="6" height="11" rx="3" fill="#6b4423"/><rect x="22" y="42" width="6" height="11" rx="3" fill="#6b4423"/><circle cx="17" cy="12" r="1.3" fill="#333"/><circle cx="23" cy="12" r="1.3" fill="#333"/></svg>';
const markSVG=f=>`<svg class="brmark${f?' full':''}" viewBox="0 0 40 24" aria-hidden="true"><path d="M2 18H38" stroke="#8a5a2b" stroke-width="3" stroke-linecap="round"/><path d="M6 18C10 4 30 4 34 18" fill="none" stroke="#8a5a2b" stroke-width="3" stroke-linecap="round" class="bra"/><path d="M8 18V22M16 18V22M24 18V22M32 18V22" stroke="#8a5a2b" stroke-width="2" class="brp"/></svg>`;
function run(back){const LN=window.LEARN;let lv=1;
  if(LN&&LN.start)try{LN.setMax(SK,RANGE.length);lv=LN.start(SK,1)|0||1;}catch(e){lv=1;}
  const widths=widthsFor(lv);let i=0,err=0,gems=0,lock=false,missed=false,misses=0,t0=Date.now(),val=0,HB=null;
  O.setScreen('sTal','sea',back);const s=$('#sTal');s.innerHTML='';
  const wrap=h('div','bridge');s.appendChild(wrap);
  wrap.innerHTML=`<div class="brroad">${[0,1,2].map(()=>markSVG(0)).join('')}</div>`+
   `<div class="brscene"><div class="brbank brl"></div><div class="brgap"></div><div class="brbank brr"></div>${HERO}</div>`+
   `<div class="brsay"></div><div class="brstep"><button class="bigbtn brminus" aria-label="-">−</button><b class="brnum ltr">0</b><button class="bigbtn brplus" aria-label="+">+</button></div><button class="bigbtn brcheck">${BTN}</button>`;
  const q=c=>wrap.querySelector(c),gap=q('.brgap'),say=q('.brsay'),num=q('.brnum'),chk=q('.brcheck'),hero=q('.brhero'),marks=wrap.querySelectorAll('.brmark');
  const setVal=v=>{val=Math.max(0,Math.min(MAXV,v));num.textContent=val;};
  const hook=()=>{window.__bridge={width:widths[i],round:i,level:lv,widths:widths.slice()};};
  const show=first=>{const w=widths[i];lock=false;missed=false;t0=Date.now();/* #1924 question event: ids and numbers only */if(O.evQ)O.evQ(ID+'|'+i+':'+(widths[i]),{m:ID,lv});setVal(0);
    gap.innerHTML=Array.from({length:w},(_,k)=>`<i class="brcell${(k+1)%5===0?' five':''}"></i>`).join('');gap.dataset.w=w;gap.classList.toggle('two',w>12);/* #3106 wide gaps wrap into two rows so each square stays countable */
    hero.style.transition='none';hero.classList.remove('over');void hero.offsetWidth;hero.style.transition='';
    say.textContent=first?INTRO:ORD[i].say;T.hudT(TITLE,T.progressBar(i,N));hook();chk.disabled=false;misses=0;
    if(window.HELP&&HELP.button)HB=HELP.button(wrap,{steps:3,clue:()=>HC,narrow:()=>HN,answer:()=>{if(!lock){/* #3157 the help answer is a miss, like a wrong check; #3180 hp:1 = not a wrong attempt for the topic rank */if(!missed){missed=true;err++;if(LN&&LN.record)try{(O.evAns&&O.evAns(0,{m:ID,lv,tr:0,hp:1}),LN.record(SK,false,true,Date.now()-t0));}catch(x){}}setVal(widths[i]);}return `<b class="hq-a">${widths[i]}</b>`;}});
    O.sayNow=(first?INTRO+SEP:'')+ORD[i].say+SEP+HOW;};
  const finish=()=>{if(LN&&LN.done)try{LN.done(SK);}catch(e){}O.persist();say.textContent=DONE;O.say(T.spk(DONE));
    setTimeout(()=>{if(!wrap.isConnected)return;T.finishAct(ID,err,N,gems,back,()=>run(back),TITLE);},O.D(1500));};
  q('.brminus').onclick=()=>{if(!lock)setVal(val-1);};q('.brplus').onclick=()=>{if(!lock)setVal(val+1);};
  chk.onclick=()=>{if(lock||!wrap.isConnected)return;const w=widths[i];
    if(val!==w){if(!missed){missed=true;err++;if(LN&&LN.record)try{(O.evAns&&O.evAns(0,{m:ID,lv,tr:0}),LN.record(SK,false,true,Date.now()-t0));}catch(e){}}
      O.sfx.no();if(HB&&HB.offer&&++misses>=2)HB.offer();const m=val<w?SHORT:LONG;say.textContent=m;O.say(T.spk(m));return;}
    lock=true;chk.disabled=true;
    if(!missed&&LN&&LN.record)try{(O.evAns&&O.evAns(1,{m:ID,lv,tr:0}),LN.record(SK,true,true,Date.now()-t0));}catch(e){}
    const g=missed?1:2;gems+=g;O.addGems(g,chk);O.sfx.ok(i);
    /* the world changes: the planks lay down across the gap, the hero walks over, the road mark is built */
    gap.querySelectorAll('.brcell').forEach((c,k)=>{c.style.transitionDelay=(k*60)+'ms';c.classList.add('plank');});
    gap.classList.add('built');hero.classList.add('over');if(marks[i])marks[i].classList.add('full');
    say.textContent=OK;O.say(T.spk(OK));
    setTimeout(()=>{if(!wrap.isConnected)return;i++;if(i>=N)finish();else show(false);},O.D(2400));};
  show(true);}
const act={id:ID,name:'הַגְּשָׁרִים הַשְּׁבוּרִים',icon:()=>'<span style="font-size:34px">🌉</span>',run};
const addAct=(bid,a)=>{const b=T.BUILD.find(x=>x.id===bid);if(!b||T.ACT[a.id])return;a.b=b;b.acts.push(a);T.ACT[a.id]=a;};
addAct('think',act);
const says=()=>[HC,HN,INTRO,HOW,SHORT,LONG,OK,DONE,TITLE,BTN,...ORD.map(o=>o.say)];
T.addSay&&T.addSay(says());T.addChoices&&T.addChoices([TITLE]);
window.BRIDGE={says,range,RANGE};
})();
