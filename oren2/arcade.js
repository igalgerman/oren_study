/* ===== 🕹️ THE ARCADE: short, bright mini-games, just for fun (stars only, no currency or records, #426) ===== */
(()=>{'use strict';const O=window.OREN,T=window.TAL;if(!O||!T)return;const {h,$,rand,pick,shuffle,SPR}=O;const sfx=O.sfx,D=O.D;
const A=()=>{const s=T.S();s.arc=s.arc||{best:{},plays:0};s.arc.best=s.arc.best||{};delete s.arc.tickets;return s.arc;};
let back0=null;
const GAMES=[
 {id:'balloon',n:'בַּלּוֹנִים',e:'🎈',c:'#ff4fd8',d:'לוֹחֲצִים וּמְפוֹצְצִים'},
 {id:'soccer',n:'בְּעִיטוֹת לַשַּׁעַר',e:'⚽',c:'#3cf07a',d:'בּוֹעֲטִים לַתְּשׁוּבָה'},
 {id:'basket',n:'קְלִיעוֹת לַסַּל',e:'🏀',c:'#ff8a3d',d:'עוֹנִים וְזוֹרְקִים'},
 {id:'swim',n:'מֵרוֹץ שְׂחִיָּה',e:'🏊',c:'#36d6ff',d:'מְנַצְּחִים אֶת הַדּוֹלְפִין'},
 {id:'mole',n:'הַכֵּה בַּחֲפַרְפֶּרֶת',e:'🔨',c:'#ffd23f',d:'מְהִירוּת וְחֶשְׁבּוֹן'},
 {id:'frog',n:'קְפִיצַת צְפַרְדֵּעַ',e:'🐸',c:'#b48cff',d:'קַו הַמִּסְפָּרִים'},
 {id:'tower',n:'מִגְדַּל חֲבֵרִים',e:'🧍🐱',c:'#ffb000',d:'עוֹמְדִים אֶחָד עַל הַשֵּׁנִי'}];
const G=id=>GAMES.find(g=>g.id===id);
T.arcExtra=T.arcExtra||[];
T.addChoices&&T.addChoices(GAMES.map(g=>g.n));T.addSay&&T.addSay(['הָאַרְקֵייד. בְּחַר מִשְׂחָק.']);   /* #266 for pregen */
/* ---------- the hall ---------- */
function openArcade(back){if(back)back0=back;back0=back0||O.showMap;T.setKey(null);O.setScreen('sTal','final',back0);O.musicStart&&0;
  const a=A();T.hudT('הָאַרְקֵייד');
  const s=$('#sTal');s.innerHTML='';const hall=h('div','arc');
  hall.appendChild(h('div','arch',`<span class="neon">🕹️ הָאַרְקֵייד</span>`));
  const g=h('div','cabs');
  GAMES.forEach((gm,i)=>{/* #8: no "✨ new" on every cabinet; #426: no record tag */const c=h('button','cab',`<span class="scr"><span class="ce">${gm.e}</span></span><b>${gm.n}</b><small>${gm.d}</small>`);
    c.style.setProperty('--nc',gm.c);c.style.animationDelay=(i*.08)+'s';c.onclick=()=>{sfx.pop(3);start(gm.id);};g.appendChild(c);});
  /* #1002 a cabinet that is no scored game (the jump world): opens its own screen, back comes to this hall; never a break game */
  (T.arcExtra||[]).forEach((gm,i)=>{const c=h('button','cab',`<span class="scr"><span class="ce">${gm.e}</span></span><b>${gm.n}</b><small>${gm.d}</small>`);
    c.style.setProperty('--nc',gm.c);c.style.animationDelay=((GAMES.length+i)*.08)+'s';c.onclick=()=>{sfx.pop(3);T.setKey(null);gm.run(()=>openArcade());};g.appendChild(c);});
  hall.appendChild(g);O.sayNow='הָאַרְקֵייד. בְּחַר מִשְׂחָק.'+T.choiceSay(g,'.cab b');
  s.appendChild(hall);later(()=>{const c=g.querySelector('.cab');if(c&&T.intro)T.intro('i-arc',c,'זֶה הָאַרְקֵייד! מִשְׂחָקִים קְצָרִים וּמְהִירִים, סְתָם בִּשְׁבִיל הַכֵּיף. בְּחַר אֶחָד!');});}
const later=f=>setTimeout(f,D(700));
/* ---------- shared game frame ---------- */
let cur=null;
let brk=null, enteringBreak=null;
let AT=null;const atSec=a=>Math.min(7200,Math.max(0,Math.round((Date.now()-a.t-(a.hid||0)-(a.h0?Date.now()-a.h0:0)-(O.evPz?O.evPz()-(a.pz0||0):0))/1000)));/* paused time too *//* #3946 like #1528: not the time the tab was hidden *//* #1728 when the round on screen began: finish() reports the seconds */
/* #3122 a round left before its end writes one mleft with the seconds played and why (back; another screen, a hidden tab or the time limit are told apart by O.leaveWhy) */
function leaveRound(why,keep){if(!AT)return;const a=AT;if(!a.left&&O.track)O.track('mleft',{m:'arc-'+a.id,sec:atSec(a),why});if(keep){if(!a.left&&why==='hidden')a.h0=Date.now();a.left=1;}else AT=null;}
function stopRound(why){
  if(!AT)return;
  const box=AT.box;
  // Normal completion clears the round without logging a departure.
  if(why)leaveRound(why);else AT=null;
  if(cur)cur.stop();
  cur=null;
  T.setKey(null);
  box.remove(); // Invalidate pending callbacks that check whether the round is still connected.
}
O.on('screen',()=>{
  if(AT)stopRound(O.navBack?'back':'other');
  brk=null;
});
/* a hidden tab or the time limit is written at once (the round may go on later: it keeps one clock, a new start time when the tab comes back) */
let subbed=0;const subRound=()=>{if(subbed||!O.leaveWhy)return;subbed=1;O.leaveWhy.sub(w=>{if(!AT)return;if(w==='visible'){if(AT.left){AT.left=0;AT.hid=(AT.hid||0)+(AT.h0?Date.now()-AT.h0:0);AT.h0=0;/* #3946 the time away (hidden, paused) is not in the round's seconds, the time before it is */}}else leaveRound(w,1);});};
function frame(id,title){const gm=G(id);subRound();O.setScreen('sTal','final',()=>{stopRound('back');if(brk)return brkEnd();openArcade();});T.hudT(gm.n);if(O.hereBegin)O.hereBegin('arc:'+id);/* #44 the place + the pause button */
  const s=$('#sTal');s.innerHTML='';const box=h('div','arc game');box.style.setProperty('--nc',gm.c);
  brk=enteringBreak; // The screen event has discarded the previous round's break.
  AT={id,box,t:Date.now(),pz0:O.evPz?O.evPz():0};
  const top=h('div','gtop',`<div class="rule">${title||''}</div><div class="gstat"><span class="sc">⭐ <b>0</b></span><span class="tm"></span></div>`);
  const field=h('div','field');box.append(top,field);s.appendChild(box);
  return {box,top,field,complete:()=>{if(AT&&AT.box===box)stopRound();},rule:(html,say)=>{top.querySelector('.rule').innerHTML=html;top.querySelector('.rule').classList.remove('pulse');void top.offsetWidth;top.querySelector('.rule').classList.add('pulse');if(say)O.say(say);},
    score:v=>{top.querySelector('.sc b').textContent=v;},time:t=>{top.querySelector('.tm').textContent=t;}};}
function countdown(F,go){const c=h('div','cdown');F.field.appendChild(c);let n=3;const tick=()=>{if(!c.isConnected)return;if(n>0){c.textContent=n;c.classList.remove('pop');void c.offsetWidth;c.classList.add('pop');sfx.blip?sfx.blip():sfx.pop(1);n--;setTimeout(tick,D(650));}
  else{c.textContent='קָדִימָה!';c.classList.remove('pop');void c.offsetWidth;c.classList.add('pop');sfx.yes(2);setTimeout(()=>{if(!c.isConnected)return;c.remove();go();},D(550));}};tick();}
function finish(id,score,stars,extra){if(!AT||AT.id!==id)return;if(cur){cur.stop();cur=null;}T.setKey(null);const a=A();if(!brk)adapt(id,stars);/* #426: no records, the stars are the reward */
  a.plays=(a.plays|0)+1;const sec=atSec(AT);if(O.track)O.track('mend',{m:'arc-'+id,dur:sec,st:stars,sc:score|0});/* #1073 the end of the game: its length, stars, score */T.record('arc-'+id,stars,{b:score,sec});AT=null;
  if(brk){T.result({title:'כָּל הַכָּבוֹד!',sub:`נְקֻדּוֹת: ${score}${extra||''}`,stars,gems:0,back:brkEnd});return;}/* #428 a break: one round, then back to the story */
  /* #2391 practice is offered after a loss only (one star): "again" then starts an obstacles-only round, "continue" skips it (no new button) */
  const pr=PRACTICE[id]&&stars<=1;
  T.result({title:'כָּל הַכָּבוֹד!',sub:`נְקֻדּוֹת: ${score}${extra||''}`,extra:pr?`<div class="sub">${PRQ}</div>`:'',stars,gems:0,back:()=>openArcade(),again:()=>pr?PRACTICE[id]():start(id,true)});
  if(pr){try{O.say(PRQ);}catch(e){}}}   /* the offer is spoken too: a child who cannot read yet hears it */
const PRACTICE={};const PRQ='רוֹצֶה לְהִתְאַמֵּן עַל הַמִּכְשׁוֹלִים?';T.addSay&&T.addSay([PRQ]);
/* #351 difficulty: a level 0..CAP per game (not the record). 3 stars -> one step up, 1 star -> one step down; wider numbers (1-20) only after 3 good rounds in a row */
const CAP=4;
const tune=id=>{const a=A(),l=brk?0:Math.max(0,Math.min(CAP,(a.lv||{})[id]|0)),w=!brk&&((a.gr||{})[id]|0)>=3;/* #428 a break round: the calm base level */
  return {lv:l,wide:w,max:w?20:10,line:w?50:l>=2?20:10,sp:[.035*(1+l*.08),.056*(1+l*.08)],spawn:950-l*40,stay:2400-l*150,gap:1100-l*60,meter:.055*(1+l*.1),zone:34-l*2,rivalT:60000-l*3500,chT:16000-l*700,chGap:.3-l*.01,grav:.0003*(1+l*.08),vmax:.6*(1+l*.06),flip:.29-l*.01,pk:.5*(1+l*.1),ai:.06*(1+l*.7),rt:2000-l*350,gw:.6-l*.05};};/* pinball (#667): gravity + speed cap grow only up to CAP, bigger flippers when easier */
const adapt=(id,stars)=>{const a=A();a.lv=a.lv||{};a.gr=a.gr||{};const l=tune(id).lv;
  if(stars>=3){a.lv[id]=Math.min(CAP,l+1);a.gr[id]=(a.gr[id]|0)+1;}else{a.gr[id]=0;if(stars<=1)a.lv[id]=Math.max(0,l-1);}};
const COLS=[['#ff4b5c','אֲדֻמִּים'],['#3d8bff','כְּחֻלִּים'],['#ffd23f','צְהֻבִּים'],['#3cd070','יְרֻקִּים']];
/* ---------- a. balloons ---------- */
function balloon(){const F=frame('balloon','פּוֹצֵץ כַּמָּה שֶׁיּוֹתֵר בַּלּוֹנִים!');let score=0,alive=true,end=0,last=0,spawn=0,list=[],phase=0,want=null,pops=0;const t=tune('balloon');
  const H=()=>F.field.clientHeight||400;
  const rule=()=>{if(phase===0){want=null;F.rule('🎈 פּוֹצֵץ כַּמָּה שֶׁיּוֹתֵר בַּלּוֹנִים!','פּוֹצֵץ כַּמָּה שֶׁיּוֹתֵר בַּלּוֹנִים!');}
    else if(phase===1){want={k:'c',v:pick(COLS)};F.rule(`פּוֹצֵץ רַק בַּלּוֹנִים <span class="cw" style="color:${want.v[0]}">${want.v[1]}</span>!`,'פּוֹצֵץ רַק בַּלּוֹנִים '+want.v[1]);}
    else{want={k:'even'};F.rule('פּוֹצֵץ רַק בַּלּוֹנִים עִם מִסְפָּר <b>זוּגִי</b>! (2, 4, 6...)','פּוֹצֵץ רַק בַּלּוֹנִים עִם מִסְפָּר זוּגִי');}};
  const good=b=>!want||(want.k==='c'?b.col===want.v[0]:b.num%2===0);
  const mk=()=>{const col=pick(COLS)[0];const num=rand(1,t.max);const el=h('button','bal',phase===2?`<b>${num}</b>`:'');el.style.setProperty('--bc',col);el.style.left=rand(4,84)+'%';el.setAttribute('aria-label','בלון');
    const o={el,col,num,y:H()+10,sp:t.sp[0]+Math.random()*(t.sp[1]-t.sp[0])};el.onpointerdown=e=>{e.preventDefault();hit(o);};F.field.appendChild(el);list.push(o);};
  function hit(o){if(!alive||o.dead)return;o.dead=true;o.el.classList.add('boom');setTimeout(()=>o.el.remove(),D(260));list=list.filter(x=>x!==o);
    if(good(o)){score++;pops++;F.score(score);sfx.pop(score%8);O.floatText(o.el,'+1');if(phase===0&&pops>=8){phase=1;pops=0;rule();}else if(phase===1&&pops>=6&&t.wide){phase=2;pops=0;rule();}}
    else{sfx.no();o.el.classList.add('bad');}}
  const loop=now=>{if(!alive||!F.field.isConnected){alive=false;return;}if(O.paused){end+=now-last;last=now;requestAnimationFrame(loop);return;}/* #44 paused: frozen */const dt=Math.min(50,now-last);last=now;spawn-=dt;if(spawn<=0){mk();spawn=D(t.spawn);}
    list.forEach(o=>{o.y-=o.sp*dt;o.el.style.top=o.y+'px';});list.filter(o=>o.y<-90).forEach(o=>{o.el.remove();});list=list.filter(o=>o.y>=-90);
    const left=Math.max(0,Math.ceil((end-now)/1000));F.time('⏱️ '+left);if(now>=end){done();return;}requestAnimationFrame(loop);};
  function done(){if(!alive)return;alive=false;const st=score>=20?3:score>=12?2:1;finish('balloon',score,st);}
  cur={stop:()=>{alive=false;},finish:(sc)=>{if(sc!=null){score=sc;}done();},hit:()=>{const o=list.find(good);if(o)hit(o);else{score++;F.score(score);}},get score(){return score;}};
  rule();countdown(F,()=>{last=performance.now();end=last+D(45000);requestAnimationFrame(loop);});}
/* ---------- b. whack-a-mole ---------- */
function mole(){const F=frame('mole');let score=0,alive=true,end=0,tmr=0;const t=tune('mole');const R=t.max;
  const kind=t.lv>=3&&Math.random()<.4?'even':'eq';const T0=rand(5,R===20?15:9);
  const mkEx=goodOne=>{if(kind==='even'){let n=rand(1,R);if(goodOne!==(n%2===0))n+=1;return {t:String(n),ok:n%2===0};}
    let v=goodOne?T0:pick([...Array(R+1).keys()].filter(x=>x!==T0));const plus=v>=2&&(Math.random()<.6||v+1>R);let a,b,t;if(plus){a=rand(1,v-1);b=v-a;t=`${a}+${b}`;}else{b=rand(1,Math.min(9,R-v)||1);a=v+b;t=`${a}−${b}`;}return {t,ok:v===T0};};
  if(kind==='even')F.rule('🔨 הַכֵּה רַק בְּמִסְפָּרִים <b>זוּגִיִּים</b>! (2, 4, 6...)','הַכֵּה רַק בְּמִסְפָּרִים זוּגִיִּים');
  else F.rule(`🔨 הַכֵּה רַק כְּשֶׁהַתְּשׁוּבָה הִיא <span class="big">${T0}</span>`,'הַכֵּה רַק כְּשֶׁהַתְּשׁוּבָה הִיא '+T0);
  const g=h('div','holes');const holes=[];for(let i=0;i<9;i++){const hl=h('div','hole','<div class="mole"><i class="ey"></i><i class="ey r"></i><i class="ns"></i><b class="tag"></b></div>');g.appendChild(hl);holes.push(hl);
    const m=hl.querySelector('.mole');m.onpointerdown=e=>{e.preventDefault();whack(i);};}
  F.field.appendChild(g);F.field.classList.add('mf');
  const state=Array(9).fill(null);
  function pop(){if(!alive||!g.isConnected)return;if(O.paused){tmr=setTimeout(pop,250);return;}/* #44 */const free=[...Array(9).keys()].filter(i=>!state[i]);if(free.length){const i=pick(free);const ex=mkEx(Math.random()<.6);state[i]=ex;holes[i].querySelector('.tag').textContent=ex.t;holes[i].classList.add('up');
      const stay=D(t.stay);const hide=()=>{if(!alive)return;if(O.paused)return setTimeout(hide,250);if(state[i]===ex){state[i]=null;holes[i].classList.remove('up');}};setTimeout(hide,stay);}
    tmr=setTimeout(pop,D(t.gap));}
  function whack(i){const ex=state[i];if(!alive||!ex)return;state[i]=null;const hl=holes[i];hl.classList.remove('up');
    if(ex.ok){score++;F.score(score);sfx.hit?sfx.hit():sfx.pop(4);hl.classList.add('bonk');setTimeout(()=>hl.classList.remove('bonk'),D(300));O.floatText(hl,'+1');}else{sfx.no();hl.classList.add('wrong');setTimeout(()=>hl.classList.remove('wrong'),D(500));}}
  let tl=0;const tick=()=>{if(!alive||!g.isConnected){alive=false;return;}const tn=performance.now();if(O.paused&&tl)end+=tn-tl;tl=tn;if(O.paused){setTimeout(tick,250);return;}/* #44 paused: the clock waits */const left=Math.max(0,Math.ceil((end-performance.now())/1000));F.time('⏱️ '+left);if(left<=0)return done();setTimeout(tick,250);};
  function done(){if(!alive)return;alive=false;clearTimeout(tmr);const st=score>=12?3:score>=7?2:1;finish('mole',score,st);}
  T.setKey(e=>{const n=+e.key;if(n>=1&&n<=9)whack([6,7,8,3,4,5,0,1,2][n-1]);});
  cur={stop:()=>{alive=false;clearTimeout(tmr);},finish:(sc)=>{if(sc!=null)score=sc;done();},hit:()=>{const i=state.findIndex(x=>x&&x.ok);if(i>=0)whack(i);else{score++;F.score(score);}},get score(){return score;}};
  countdown(F,()=>{end=performance.now()+D(45000);pop();tick();});}
function qGen(g){const w=g.wide;const t=w&&g.lv>=2?pick(['+','-','x']):pick(['+','+','-']);let a,b,ans,txt;
  if(t==='x'){a=pick([2,5,10]);b=rand(1,5);ans=a*b;txt=`${b} × ${a}`;}else if(t==='-'){a=w?rand(5,18):rand(3,10);b=rand(1,Math.min(9,a));ans=a-b;txt=`${a} − ${b}`;}else{a=w?rand(1,10):rand(1,9);b=w?rand(1,10):rand(1,10-a);ans=a+b;txt=`${a} + ${b}`;}return {txt,ans};}
/* ---------- d. frog on the number line ---------- */
function frog(){const F=frame('frog');const MAX=tune('frog').line;const JUMPS=MAX>20?[1,2,5,10]:[1,2,5];const R=5;let r=0,pos=0,tgt=0,used=0,tk=0,busy=false;
  F.field.classList.add('ff');const line=h('div','nline');const fr=h('div','frogp','🐸');const lily=h('div','lily','🪷');line.append(lily,fr);
  for(let i=0;i<=MAX;i++){const t=h('i','tk'+(i%5===0?' big':''),(MAX<=20||i%5===0)?`<b>${i}</b>`:'');t.style.left=(i/MAX*100)+'%';line.appendChild(t);}
  const pad=h('div','jumps');JUMPS.forEach(j=>{const b=h('button','jb',`+${j}`);b.onclick=()=>jump(j);pad.appendChild(b);});const bk=h('button','jb back','−1');bk.onclick=()=>jump(-1);pad.appendChild(bk);
  const info=h('div','jinfo');F.field.append(line,info,pad);
  const opt=n=>{let c=0;for(const j of [...JUMPS].reverse()){c+=Math.floor(n/j);n%=j;}return c;};
  const put=(el,v)=>{el.style.left=(v/MAX*100)+'%';};
  const round=()=>{pos=0;used=0;tgt=rand(MAX>20?12:MAX>10?6:4,MAX);put(fr,0);put(lily,tgt);F.rule(`🐸 עֲזֹר לַצְּפַרְדֵּעַ לִנְחֹת עַל <span class="big">${tgt}</span>`,'עֲזֹר לַצְּפַרְדֵּעַ לִנְחֹת עַל '+tgt);
    info.innerHTML=`קְפִיצוֹת: <b>0</b>`;F.time(`🐸 ${r+1}/${R}`);F.score(tk);};
  function jump(j){if(busy)return;const np=Math.max(0,Math.min(MAX,pos+j));if(np===pos)return;pos=np;used++;put(fr,pos);fr.classList.remove('hop');void fr.offsetWidth;fr.classList.add('hop');sfx.jump?sfx.jump():sfx.pop(3);
    info.innerHTML=`קְפִיצוֹת: <b>${used}</b>`;
    if(pos===tgt){busy=true;const o=opt(tgt);const got=used<=o?3:used<=o+1?2:1;tk+=got;F.score(tk);sfx.ok(r);O.floatText(lily,'+'+got+' ⭐');lily.classList.add('win');
      setTimeout(()=>{if(!line.isConnected)return;lily.classList.remove('win');busy=false;r++;if(r>=R)done();else round();},D(1100));}
    else if(pos>tgt){info.innerHTML+=' · <span class="over">עָבַרְתָּ! קְפֹץ אֲחוֹרָה ↩</span>';}}
  T.setKey(e=>{const m={'1':1,'2':2,'5':5,'0':10};if(m[e.key]&&JUMPS.includes(m[e.key]))jump(m[e.key]);if(e.key==='Backspace'||e.key==='-'){e.preventDefault();jump(-1);}});
  function done(){const st=tk>=13?3:tk>=9?2:1;finish('frog',tk,st);}
  cur={stop:()=>{busy=true;},finish:(sc)=>{if(sc!=null)tk=sc;done();},hit:()=>{let n=tgt-pos;for(const j of [...JUMPS].reverse()){while(n>=j){jump(j);n-=j;}}},get score(){return tk;}};
  round();}
/* ---------- shared: three big answer buttons ---------- */
function answers(q,onPick){const opts=new Set([q.ans]);let g=0;while(opts.size<3&&g++<50){const d=pick([-3,-2,-1,1,2,3,10,-10]);const v=q.ans+d;if(v>=0)opts.add(v);}
  const arr=shuffle([...opts]);const row=h('div','ans3');arr.forEach((v,k)=>{const b=h('button','ab',String(v));b.onclick=()=>onPick(v===q.ans,b,row);row.appendChild(b);});
  T.setKey(e=>{const n=+e.key;if(n>=1&&n<=3&&row.isConnected)row.children[n-1].click();});return row;}
const sayQ=t=>t.replace('×',' כָּפוּל ').replace('−',' פָּחוֹת ').replace('+',' וְעוֹד ');
/* ---------- b. soccer: kick to the corner with the right answer ---------- */
function soccer(){const F=frame('soccer');const cfg=tune('soccer');const N=8;let k=0,goals=0,busy=false,q=null,right=-1;
  F.field.classList.add('pitch');
  const goal=h('div','goal','<div class="net"></div>');const corners=[0,1,2].map(i=>{const c=h('button','corner','');c.onclick=()=>kick(i);goal.appendChild(c);return c;});
  const keeper=h('div','keeper','<i class="kh"></i><i class="kb"></i><i class="kl l"></i><i class="kl r"></i><span class="gl l">🧤</span><span class="gl r">🧤</span>');goal.appendChild(keeper);
  const ball=h('div','sball','⚽');const msg=h('div','kmsg','');F.field.append(goal,ball,msg);
  const round=()=>{busy=false;q=qGen(cfg);const opts=new Set([q.ans]);while(opts.size<3){const v=q.ans+pick([-3,-2,-1,1,2,3]);if(v>=0)opts.add(v);}const arr=shuffle([...opts]);right=arr.indexOf(q.ans);
    corners.forEach((c,i)=>{c.textContent=arr[i];c.className='corner';});keeper.className='keeper';ball.className='sball';msg.textContent='';
    F.rule(`⚽ בְּעַט לַפִּנָּה עִם הַתְּשׁוּבָה: <span class="big ltr">${q.txt} = ?</span>`,'בְּעַט לַפִּנָּה עִם הַתְּשׁוּבָה. '+sayQ(q.txt));F.time(`⚽ ${k+1}/${N}`);};
  function kick(i){if(busy)return;busy=true;const ok=i===right;ball.className='sball to'+i;sfx.whoosh?sfx.whoosh():sfx.pop(2);
    const dive=ok?pick([0,1,2].filter(x=>x!==i)):i;setTimeout(()=>{keeper.className='keeper d'+dive;},D(120));
    setTimeout(()=>{if(!goal.isConnected)return;if(ok){goals++;F.score(goals);goal.classList.add('shake');msg.textContent='גּוֹל! 🎉';msg.className='kmsg win';sfx.win();setTimeout(()=>goal.classList.remove('shake'),D(500));}
      else{msg.textContent='כִּמְעַט! הַתְּשׁוּבָה: '+q.ans;msg.className='kmsg';corners[right].classList.add('show');sfx.no();}
      setTimeout(()=>{if(!goal.isConnected)return;k++;if(k>=N)done();else round();},D(ok?1100:1700));},D(520));}
  function done(){const st=goals>=7?3:goals>=4?2:1;finish('soccer',goals,st,` מִתּוֹךְ ${N}`);}
  T.setKey(e=>{const n=+e.key;if(n>=1&&n<=3)kick(n-1);});
  cur={stop:()=>{busy=true;},finish:sc=>{if(sc!=null)goals=sc;done();},hit:()=>kick(right),get score(){return goals;}};
  round();}
/* ---------- c. basketball: answer, then time the shot ---------- */
function basket(){const F=frame('basket');const cfg=tune('basket');const N=8;let k=0,made=0,q=null,phase='q',meter=0,dir=1,last=0,alive=true;const zone=cfg.zone;
  F.field.classList.add('court');
  const hoop=h('div','hoop','<div class="board"><i></i></div><div class="rim"></div><div class="netb"></div>');const ball=h('div','bball','🏀');
  const bar=h('div','pbar3',`<i class="zone" style="left:${50-zone/2}%;width:${zone}%"></i><i class="cur"></i>`);const shoot=h('button','bigbtn gold shoot','🏀 <span>זְרֹק!</span>');
  const area=h('div','barea');const msg=h('div','kmsg','');F.field.append(hoop,ball,msg,area);
  const ask=()=>{phase='q';q=qGen(cfg);area.innerHTML='';ball.className='bball';msg.textContent='';
    F.rule(`🏀 עֲנֵה נָכוֹן וּתְקַבֵּל זְרִיקָה: <span class="big ltr">${q.txt} = ?</span>`,'עֲנֵה נָכוֹן וּתְקַבֵּל זְרִיקָה. '+sayQ(q.txt));F.time(`🏀 ${k+1}/${N}`);
    area.appendChild(answers(q,(ok,b,row)=>{if(phase!=='q')return;if(ok){b.classList.add('ok');sfx.ok(k);setTimeout(()=>{if(alive)aim();},D(350));}else{b.classList.add('bad');b.disabled=true;sfx.no();phase='x';
      setTimeout(()=>{row.querySelectorAll('.ab').forEach(x=>{if(+x.textContent===q.ans)x.classList.add('ok');});msg.textContent='הַתְּשׁוּבָה: '+q.ans;setTimeout(next,D(1300));},D(300));}}));};
  const aim=()=>{phase='aim';area.innerHTML='';area.append(bar,shoot);F.rule('👆 לְחַץ "זְרֹק!" כְּשֶׁהַפַּס בַּיָּרֹק!','לְחַץ זְרֹק כְּשֶׁהַפַּס בַּיָּרֹק');meter=0;dir=1;last=performance.now();T.setKey(e=>{if(e.key===' '||e.key==='Enter'){e.preventDefault();throwIt();}});requestAnimationFrame(swing);};
  const swing=now=>{if(!alive||phase!=='aim'||!bar.isConnected)return;if(O.paused){last=now;requestAnimationFrame(swing);return;}const dt=now-last;last=now;meter+=dir*dt*cfg.meter;if(meter>=100){meter=100;dir=-1;}if(meter<=0){meter=0;dir=1;}bar.querySelector('.cur').style.left=meter+'%';requestAnimationFrame(swing);};
  shoot.onclick=()=>throwIt();
  function throwIt(force){if(phase!=='aim')return;phase='fly';const ok=force||Math.abs(meter-50)<=zone/2;ball.className='bball '+(ok?'swish':'miss');sfx.whoosh?sfx.whoosh():sfx.pop(2);
    setTimeout(()=>{if(!hoop.isConnected)return;if(ok){made++;F.score(made);msg.textContent='סַל! 🎉';msg.className='kmsg win';hoop.classList.add('shake');sfx.win();setTimeout(()=>hoop.classList.remove('shake'),D(500));}else{msg.textContent='כִּמְעַט! 💪';msg.className='kmsg';sfx.no();}setTimeout(next,D(1000));},D(650));}
  function next(){if(!alive||!hoop.isConnected)return;k++;if(k>=N)done();else ask();}
  function done(){if(!alive)return;alive=false;const st=made>=7?3:made>=4?2:1;finish('basket',made,st,` מִתּוֹךְ ${N}`);}
  cur={stop:()=>{alive=false;},finish:sc=>{if(sc!=null)made=sc;done();},hit:()=>{if(phase==='q'){const b=[...area.querySelectorAll('.ab')].find(x=>+x.textContent===q.ans);if(b)b.click();}else if(phase==='aim')throwIt(true);},get phase(){return phase;},get score(){return made;}};
  ask();}
/* ---------- d. swim race: each right answer is a stroke ---------- */
function swim(){const F=frame('swim');const cfg=tune('swim');const N=10;let you=0,rival=0,ok=0,q=null,alive=true,last=0;const rivalT=cfg.rivalT;
  F.field.classList.add('pool');
  const lanes=h('div','lanes',`<div class="lane"><span class="who">אַתָּה</span><span class="swr me">🏊</span><span class="fin">🏁</span></div><div class="lane"><span class="who">דּוֹלְפִין</span><span class="swr rv">🐬</span><span class="fin">🏁</span></div>`);
  const me=lanes.querySelector('.me'),rv=lanes.querySelector('.rv');const area=h('div','barea');F.field.append(lanes,area);
  const put=()=>{me.style.right=`calc(76px + ${you/N} * (100% - 140px))`;rv.style.right=`calc(76px + ${rival} * (100% - 140px))`;};
  const ask=()=>{q=qGen(cfg);area.innerHTML='';F.rule(`🏊 עֲנֵה מַהֵר כְּדֵי לִשְׂחוֹת: <span class="big ltr">${q.txt} = ?</span>`,'עֲנֵה מַהֵר כְּדֵי לִשְׂחוֹת. '+sayQ(q.txt));
    area.appendChild(answers(q,(good,b)=>{if(!alive)return;if(good){you++;ok++;F.score(ok);b.classList.add('ok');me.classList.remove('stroke');void me.offsetWidth;me.classList.add('stroke');sfx.pop(4);put();if(you>=N)return end(true);setTimeout(()=>{if(alive)ask();},D(250));}
      else{b.classList.add('bad');b.disabled=true;sfx.no();}}));};
  const loop=now=>{if(!alive||!lanes.isConnected){alive=false;return;}if(O.paused){last=now;requestAnimationFrame(loop);return;}/* #44 the dolphin waits too */const dt=Math.min(50,now-last);last=now;rival=Math.min(1,rival+dt/D(rivalT));put();F.time(rival>you/N?'🐬 מוֹבִיל':'🏊 מוֹבִיל');if(rival>=1)return end(false);requestAnimationFrame(loop);};
  function end(win){if(!alive)return;alive=false;const st=win?(rival<.75?3:2):1;finish('swim',ok,st,win?' · נִצַּחְתָּ! 🏆':' · הַדּוֹלְפִין נִצֵּחַ הַפַּעַם');}
  cur={stop:()=>{alive=false;},finish:sc=>{if(sc!=null)ok=sc;end(ok>=N);},hit:()=>{const b=[...area.querySelectorAll('.ab')].find(x=>+x.textContent===q.ans);if(b)b.click();},get score(){return ok;}};
  put();ask();countdown(F,()=>{last=performance.now();requestAnimationFrame(loop);});}
/* ---------- g. Friends tower (#1557): two block friends stack on each other's heads, take the key, both go through the door ---------- */
/* The world is a grid (x right, y down, in tiles). The engine is pure (no DOM) so the tests can play every level with a script. */
const TW={W:16,H:9,G:40,V0:10.5,SP:5,PW:.7,PH:.9,DT:1/60};   /* a solo jump rises 1.38 tiles; standing on a head (0.9) lifts it to 2.28 */
const TWL=[   /* A hero, B friend, K key, D door, # block, b plate, g gate (open while someone stands on a plate) */
 ['................','................','................','................','................','................','................','.AB.....K.....D.','################'],
 ['................','................','................','................','................','................','................','.AB.....#..K..D.','################'],
 ['................','................','................','................','................','..........K.....','........####....','.AB...........D.','################'],
 ['................','................','................','................','................','......K.........','....####........','....####...AB.D.','################'],
 ['................','................','................','................','................','.........g......','.........g......','.AB.bbb.Dg..K...','################'],
 ['................','................','................','................','.K..............','##..............','#####...........','#####...AB.#.D..','################'],
 ['................','................','................','................','................','..K.............','.###............','.###.AB..#...#D.','################'],
 ['................','................','................','................','................','...........g....','...........g....','.AB.bbb.#.Dg..#K','################']];
const twOver=(p,c,r)=>p.px+TW.PW/2>c&&p.px-TW.PW/2<c+1&&p.pf>r&&p.pf-TW.PH<r+1;
function twMake(i){const rows=TWL[i%TWL.length],s={i,rows,p:[null,null],key:null,held:-1,door:null,plates:[],gates:[],gateOpen:false,won:false,ev:[],t:0};
  rows.forEach((row,r)=>[...row].forEach((ch,c)=>{if(ch==='A'||ch==='B')s.p[ch==='A'?0:1]={x:c+.5,f:r+1,vx:0,vy:0,g:true,on:null,px:c+.5,pf:r+1,dx:0,face:ch==='A'?1:-1};
    if(ch==='K')s.key={x:c+.5,y:r+.5};if(ch==='D')s.door={c,r};if(ch==='b')s.plates.push({c,r});if(ch==='g')s.gates.push({c,r});}));return s;}
const twCh=(s,c,r)=>c<0||c>=TW.W?'#':r<0?'.':r>=TW.H?'#':s.rows[r][c];
const twSolid=(s,c,r,p)=>{const ch=twCh(s,c,r);return ch==='#'||(ch==='g'&&!s.gateOpen&&!twOver(p,c,r));};
function twPlate(s){return s.plates.some(b=>s.p.some(p=>p.x+TW.PW/2>b.c&&p.x-TW.PW/2<b.c+1&&p.f>=b.r+.6&&p.f<=b.r+1.001));}
function twStep(s,inp,dt){dt=dt||TW.DT;if(s.won)return;s.t+=dt;const P=s.p,W2=TW.PW/2,H=TW.PH;
  P.forEach(p=>{p.px=p.x;p.pf=p.f;p.dx=0;});s.gateOpen=twPlate(s);
  const order=P[0].on===P[1]?[1,0]:[0,1];
  for(const k of order){const p=P[k],q=P[1-k],i=inp[k]||{};
    let dx=((i.r?1:0)-(i.l?1:0))*TW.SP*dt;if(dx)p.face=dx>0?1:-1;
    if(p.on===q&&p.g)dx+=q.dx;   /* carried on the friend's head */
    let nx=p.x+dx;const r0=Math.floor(p.f-H+.001),r1=Math.floor(p.f-.001);
    if(dx>0){const c=Math.floor(nx+W2);for(let r=r0;r<=r1;r++)if(twSolid(s,c,r,p)){nx=Math.min(nx,c-W2-1e-4);break;}}
    else if(dx<0){const c=Math.floor(nx-W2);for(let r=r0;r<=r1;r++)if(twSolid(s,c,r,p)){nx=Math.max(nx,c+1+W2+1e-4);break;}}
    p.x=Math.max(W2,Math.min(TW.W-W2,nx));p.dx=p.x-p.px;
    if(i.j&&p.g){p.vy=-TW.V0;p.g=false;p.on=null;s.ev.push('jump');}
    p.vy=Math.min(16,p.vy+TW.G*dt);let nf=p.f+p.vy*dt,landed=false,on=null;
    const c0=Math.floor(p.x-W2+.001),c1=Math.floor(p.x+W2-.001);
    if(p.vy>=0){const row=Math.floor(nf);if(row<TW.H+1){for(let c=c0;c<=c1;c++)if(twSolid(s,c,row,p)&&p.f<=row+.001){nf=Math.min(nf,row);landed=true;}}
      const top=q.f-H;if(Math.abs(p.x-q.x)<W2*1.15&&p.f<=top+.3&&nf>=top&&!(q.on===p)){if(!landed||top<nf){nf=top;landed=true;on=q;}}
      if(landed&&!on){on=null;}}
    else{const row=Math.floor(nf-H);for(let c=c0;c<=c1;c++)if(row>=0&&twSolid(s,c,row,p)){nf=row+1+H+1e-4;p.vy=0;break;}}
    if(landed){if(!p.g&&p.vy>3)s.ev.push('land');p.vy=0;}p.g=landed;p.on=on;p.f=nf;}
  P.forEach((p,k)=>{if(s.held<0&&s.key&&Math.abs(p.x-s.key.x)<.6&&s.key.y>p.f-H-.3&&s.key.y<p.f+.2){s.held=k;s.ev.push('key');}});
  if(s.held>=0){const h=P[s.held];s.key.x=h.x;s.key.y=h.f-H-.35;}
  if(s.held>=0&&P.every(p=>Math.abs(p.x-(s.door.c+.5))<.55&&p.f>s.door.r+.5&&p.f<=s.door.r+1.001)){s.won=true;s.ev.push('win');}}
/* the friend of the solo game: follows the hero, jumps small blocks, stops while "עֲמֹד!" is on;
   when the hero holds the key at the door, the friend walks into the door too (#1557 review) */
function twFriend(s,stay){const a=s.p[0],b=s.p[1];if(stay)return {};
  const dc=s.door.c+.5,atDoor=s.held>=0&&Math.abs(a.x-dc)<.55,d=(atDoor?dc:a.x)-b.x,i={};
  if(Math.abs(d)>(atDoor?.1:1.15)){i[d>0?'r':'l']=true;const c=Math.floor(b.x+(d>0?.7:-.7)),r=Math.floor(b.f-.1);if(twSolid(s,c,r,b))i.j=true;}return i;}
const TW_RULE='🔑 עִמְדוּ אֶחָד עַל הָרֹאשׁ שֶׁל הַשֵּׁנִי, קְחוּ אֶת הַמַּפְתֵּחַ, וְהַגִּיעוּ יַחַד לַדֶּלֶת!';
const TW_SAY='עִמְדוּ אֶחָד עַל הָרֹאשׁ שֶׁל הַשֵּׁנִי, קְחוּ אֶת הַמַּפְתֵּחַ, וְהַגִּיעוּ יַחַד לַדֶּלֶת';
const TW_PICK='בַּחֲרוּ אֵיךְ לְשַׂחֵק: יַחַד אוֹ לְבַד.';
T.addSay&&T.addSay([TW_SAY+'.',TW_PICK]);   /* #266 for pregen */
const TWN=4;   /* levels in one round; the next round goes on with the next four (8 levels in all) */
function tower(){const F=frame('tower');const a=A();a.tw=a.tw||{next:0,said:0};const K={countdown,finish,setCur:c=>{cur=c;}};
  let alive=true,mode=null,s=null,r=0,done=0,restarts=0,stay=false,last=0,acc=0,ft=0,cv=null,cx=null,wonAt=0,pads=null;
  const keys={},tch=[{},{}],lvl=()=>((a.tw.next|0)+r)%TWL.length;
  F.field.classList.add('twf');
  const mkBtn=(cls,html,on)=>{const b=h('button','tw-b '+cls,html);b.onpointerdown=e=>{e.preventDefault();on(true,b);};['pointerup','pointerleave','pointercancel'].forEach(ev=>b.addEventListener(ev,()=>on(false,b)));return b;};
  const hold=(k,d)=>(v)=>{tch[k][d]=v;};
  function pick(m){if(mode||!alive)return;mode=m;sfx.pop(4);F.field.innerHTML='';build();
    if(!a.tw.said){a.tw.said=1;F.rule(TW_RULE,TW_SAY);}else F.rule(TW_RULE);
    load();draw();K.countdown(F,()=>{last=performance.now();requestAnimationFrame(loop);});}
  /* ---- the choice: one big picture each ---- */
  F.rule('👫 יַחַד אוֹ 🧍 לְבַד?',TW_PICK);
  const pickBox=h('div','tw-pick');
  [['together','👫','יַחַד','שְׁנַיִם עַל מָסָךְ אֶחָד'],['solo','🧍🐱','לְבַד','הֶחָבֵר הוֹלֵךְ אַחֲרֶיךָ']].forEach(([m,e,n,d])=>{const b=h('button','tw-m '+m,`<span class="te">${e}</span><b>${n}</b><small>${d}</small>`);b.onclick=()=>pick(m);pickBox.appendChild(b);});
  F.field.appendChild(pickBox);
  function build(){cv=h('canvas','tw-cv');cv.width=TW.W*40;cv.height=TW.H*40;cx=cv.getContext('2d');F.field.appendChild(cv);
    const pad=h('div','tw-pad '+mode);
    const grp=(k,cls)=>{const g=h('div','tw-g '+cls);g.append(mkBtn('l','◀',hold(k,'l')),mkBtn('r','▶',hold(k,'r')),mkBtn('j gold','⬆',hold(k,'j')));return g;};
    if(mode==='together'){pad.append(grp(0,'ga'),grp(1,'gb'));}
    else{const g1=h('div','tw-g ga');g1.append(mkBtn('l','◀',hold(0,'l')),mkBtn('r','▶',hold(0,'r')));
      const g2=h('div','tw-g gb');const st=mkBtn('stay','עֲמֹד!',v=>{if(v){stay=!stay;st.classList.toggle('on',stay);st.firstChild.nodeValue=stay?'בּוֹא!':'עֲמֹד!';sfx.pop(2);}});g2.append(st,mkBtn('j gold','⬆',hold(0,'j')));
      pad.append(g1,g2);}
    F.field.appendChild(mkBtn('rs','↺',v=>{if(v)restart();}));F.box.appendChild(pad);pads=pad;}
  function load(){s=twMake(lvl());stay=false;wonAt=0;acc=0;F.time('שָׁלָב '+(lvl()+1)+'/'+TWL.length);F.score(done);
    if(pads){const st=pads.querySelector('.stay');if(st){st.classList.remove('on');st.firstChild.nodeValue='עֲמֹד!';}}}
  function restart(){if(!alive||!s||s.won)return;restarts++;sfx.pop(1);load();}
  /* ---- keys: together = A on WASD, B on arrows; alone = both sets move the hero, space = "עֲמֹד!" ---- */
  const KM={KeyA:'a_l',KeyD:'a_r',KeyW:'a_j',ArrowLeft:'b_l',ArrowRight:'b_r',ArrowUp:'b_j'};
  const kd=e=>{if(!alive)return;if(e.code==='Space'&&mode==='solo'){e.preventDefault();if(!e.repeat){stay=!stay;const st=pads&&pads.querySelector('.stay');if(st){st.classList.toggle('on',stay);st.firstChild.nodeValue=stay?'בּוֹא!':'עֲמֹד!';}}return;}
    if(KM[e.code]){e.preventDefault();keys[KM[e.code]]=true;}};
  const ku=e=>{if(KM[e.code])keys[KM[e.code]]=false;};
  const release=()=>{
    for(const key of Object.keys(keys))delete keys[key];
    for(const pad of tch)for(const direction of Object.keys(pad))delete pad[direction];
  };
  window.addEventListener('keydown',kd);window.addEventListener('keyup',ku);window.addEventListener('blur',release);T.setKey(null);
  const inp=()=>{const k=(x,y)=>!!(keys[x]||tch[y]);
    if(mode==='together')return [{l:keys.a_l||tch[0].l,r:keys.a_r||tch[0].r,j:keys.a_j||tch[0].j},{l:keys.b_l||tch[1].l,r:keys.b_r||tch[1].r,j:keys.b_j||tch[1].j}];
    return [{l:keys.a_l||keys.b_l||tch[0].l,r:keys.a_r||keys.b_r||tch[0].r,j:keys.a_j||keys.b_j||tch[0].j},twFriend(s,stay)];};
  const sounds=()=>{s.ev.splice(0).forEach(e=>{if(e==='jump')sfx.jump?sfx.jump():sfx.pop(3);else if(e==='key')sfx.yes(1);else if(e==='land')sfx.pop(1);});};
  function loop(now){if(!alive||!F.field.isConnected){stop();return;}if(O.paused){last=now;requestAnimationFrame(loop);return;}
    const ms=Math.min(50,now-last)*(window.__fast?4:1);last=now;ft+=ms;acc+=ms/1000;
    while(acc>=TW.DT){if(!s.won)twStep(s,inp());acc-=TW.DT;}
    sounds();draw();
    if(s.won&&!wonAt){wonAt=now;done++;F.score(done);sfx.yes(3);O.floatText&&O.floatText(cv,'⭐');F.rule(r+1<TWN?'👏 יָפֶה! מַמְשִׁיכִים…':'🎉 כָּל הַכָּבוֹד!');}
    if(s.won&&now-wonAt>D(1500)){r++;if(r>=TWN)return end();F.rule(TW_RULE);load();}
    requestAnimationFrame(loop);}
  function end(){if(!alive)return;stop();a.tw.next=((a.tw.next|0)+TWN)%TWL.length;K.finish('tower',done,restarts===0?3:restarts<=2?2:1,` · שְׁלָבִים: ${done}`);}
  function stop(){alive=false;window.removeEventListener('keydown',kd);window.removeEventListener('keyup',ku);window.removeEventListener('blur',release);}
  /* ---- pixel drawing ---- */
  const U=40,R=(c,x,y,w,hh)=>{cx.fillStyle=c;cx.fillRect(Math.round(x),Math.round(y),Math.round(w),Math.round(hh));};
  function who(p,k){const x=(p.x-TW.PW/2)*U,y=(p.f-TW.PH)*U,w=TW.PW*U,hh=TW.PH*U,mv=Math.abs(p.dx)>.001,leg=mv&&((ft/110)|0)%2?4:0,f=p.face;
    if(k===0){R('#1d5f8f',x,y+8,w,hh-8);R('#3a8fc4',x+2,y+8,w-4,hh-14);R('#a8dcff',x+8,y+22,w-16,8);R('#5a3a22',x+3,y,w-6,10);R('#5a3a22',x+8,y-4,6,5);   /* the hero: blue, brown hair */
      R('#fff',x+6,y+12,7,7);R('#fff',x+w-13,y+12,7,7);R('#111',x+(f>0?9:6),y+14,4,4);R('#111',x+w-(f>0?10:13),y+14,4,4);R('#e0606a',x+11,y+23,w-22,2);R('#173f5f',x+3,y+hh-4,8,4+leg);R('#173f5f',x+w-11,y+hh-4,8,4);}
    else{R('#d9731a',x,y+8,w,hh-8);R('#ff9f43',x+2,y+8,w-4,hh-14);R('#ffe2b8',x+8,y+22,w-16,8);R('#ff9f43',x+2,y+2,w-4,8);R('#ff9f43',x+2,y-5,6,8);R('#ff9f43',x+w-8,y-5,6,8);R('#ffb0c0',x+4,y-2,2,4);R('#ffb0c0',x+w-6,y-2,2,4);   /* the friend: an orange cat with ears and a tail */
      R('#fff',x+6,y+12,7,7);R('#fff',x+w-13,y+12,7,7);R('#111',x+(f>0?9:6),y+14,4,4);R('#111',x+w-(f>0?10:13),y+14,4,4);R('#e0606a',x+w/2-2,y+20,4,3);R('#d9731a',f>0?x-6:x+w,y+hh-14,6,12);R('#a85a10',x+3,y+hh-4,8,4+leg);R('#a85a10',x+w-11,y+hh-4,8,4);}}
  function draw(){const S=s;R('#2a1566',0,0,cv.width,cv.height);R('#3b1f86',0,cv.height*.55,cv.width,cv.height);
    for(let i=0;i<14;i++)R('rgba(255,255,255,.35)',(i*97+30)%cv.width,(i*53)%140+8,3,3);
    for(let r2=0;r2<TW.H;r2++)for(let c=0;c<TW.W;c++){const ch=S.rows[r2][c],x=c*U,y=r2*U;
      if(ch==='#'){R('#6b4a2b',x,y,U,U);R('#855c36',x+2,y+2,U-4,U-4);R('#5a3c22',x,y+U/2-1,U,2);if(twCh(S,c,r2-1)!=='#')R('#3cd070',x,y,U,8);}
      else if(ch==='b'){const dn=S.gateOpen;R('#ff8a3d',x+2,y+(dn?U-6:U-12),U-4,dn?6:12);R('#ffd23f',x+4,y+(dn?U-6:U-12),U-8,3);}
      else if(ch==='g'&&!S.gateOpen){R('#b48cff',x+4,y,8,U);R('#b48cff',x+U-12,y,8,U);R('#7b4fd0',x+U/2-3,y,6,U);}
      else if(ch==='g'){R('rgba(180,140,255,.28)',x+4,y,6,U);R('rgba(180,140,255,.28)',x+U-10,y,6,U);}}
    const d=S.door,dx=d.c*U,dy=d.r*U-U*.4,open=S.held>=0,inn=S.p.filter(p=>Math.abs(p.x-(d.c+.5))<.55&&p.f>d.r+.5&&p.f<=d.r+1.001).length;
    if(open){R('rgba(255,210,63,.35)',dx-6,dy-6,U+12,U*1.4+6);}R('#8a4f1d',dx+3,dy,U-6,U*1.4);R(open?'#ffe27a':'#5a3010',dx+8,dy+6,U-16,U*1.4-6);R('#ffd23f',dx+U-14,dy+U*.75,4,4);
    cx.fillStyle='#fff';cx.font='bold 16px sans-serif';cx.textAlign='center';cx.fillText(inn+'/2',dx+U/2,dy-6);
    if(S.held<0){const k=S.key,kx=k.x*U,ky=k.y*U+Math.sin(ft/250)*3;R('#ffd23f',kx-8,ky-8,14,14);R('#7a5a00',kx-4,ky-4,6,6);R('#ffd23f',kx+5,ky-1,12,4);R('#ffd23f',kx+12,ky+2,3,6);}
    S.p.forEach((p,k)=>who(p,k));
    if(S.held>=0){const k=S.key,kx=k.x*U,ky=k.y*U;R('#ffd23f',kx-6,ky-6,12,12);R('#7a5a00',kx-3,ky-3,5,5);R('#ffd23f',kx+4,ky-1,10,3);}}
  K.setCur({stop,finish:sc=>{if(sc!=null)done=sc;end();},hit:()=>{if(!mode)pick('together');},get score(){return done;}});
  window.__tw={get s(){return s;},get mode(){return mode;},get stay(){return stay;},get lvl(){return s?lvl():-1;},get done(){return done;},press:(k,d,v)=>{tch[k][d]=v;},restart,pick};}
window.__tower={TW,TWL,twMake,twStep,twFriend};
/* ---------- wiring ---------- */
const RUN={balloon,soccer,basket,swim,mole,frog,tower};
/* #667 a game in its own pack file adds its cabinet here (pinball.js) */
T.arcAdd=(gm,fn)=>{if(G(gm.id))return;GAMES.push(gm);RUN[gm.id]=fn;T.addChoices&&T.addChoices([gm.n]);};
T.arcKit={frame,countdown,finish,tune,setCur:c=>{cur=c;},practice:PRACTICE};
function start(id,again){T.setKey(null);if(O.evMission)O.evMission('arc-'+id);/* #1073 an arcade game is its own mission in the log (it was filed under the previous one) */RUN[id](!!again);}
/* #428 a short break in the day's path: ONE round of the game the friend picked, then next() (back to the story) */
function brkEnd(){const n=brk&&brk.next;brk=null;if(n)n();}
function breakRound(id,next){id=G(id)?id:GAMES[0].id;enteringBreak={next:next||O.showMap,id};try{start(id);}finally{enteringBreak=null;}}
/* pack games (chase.js) join the hall through this small kit */
T.arcReg=(g,fn)=>{if(!G(g.id)){GAMES.push(g);RUN[g.id]=fn;}};T.arcKit={frame,countdown,finish,tune,setCur:c=>{cur=c;},practice:PRACTICE};
T.arcBreak=breakRound;T.arcGames=GAMES;
/* #668 a pack file adds its own cabinet: T.arcPack.add(gameInfo, run) (airhockey.js) */
T.arcPack={add:(gm,fn)=>{if(G(gm.id))return;GAMES.push(gm);RUN[gm.id]=fn;T.addChoices&&T.addChoices([gm.n]);},frame,countdown,finish,tune,setCur:c=>{cur=c;}};
window.TAL_arcade=openArcade;T.arcade=openArcade;
window.__arc={open:openArcade,start,brk:breakRound,get inBreak(){return !!brk;},get brkId(){return brk?brk.id:null;},get cur(){return cur;},finish:sc=>cur&&cur.finish(sc),hit:()=>cur&&cur.hit(),state:()=>A(),tune,q:id=>qGen(tune(id))};
})();
