/* ===== BACKGAMMON: שֵׁשׁ-בֵּשׁ (#2393) =====
   Guided move allocation: how to split a dice roll between the pieces (four short lessons), then a short play against a gentle bot.
   The rules engine is pure (tested in node with synthetic positions and dice). Points are numbered 1..24: white moves DOWN (home = 1..6),
   black moves UP (home = 19..24). pts[p] > 0 = white checkers, < 0 = black checkers; bar / off are counted per side. */
(()=>{'use strict';
/* ---------- rules engine ---------- */
const OPP={w:'b',b:'w'};
const cnt=(st,p,s)=>s==='w'?Math.max(0,st.pts[p]):Math.max(0,-st.pts[p]);
const clone=st=>({pts:st.pts.slice(),bar:Object.assign({},st.bar),off:Object.assign({},st.off),t:st.t});
function mk(w,b,o){const pts=Array(25).fill(0);for(const p in w)pts[p]=w[p];for(const p in b)pts[p]=-b[p];return {pts,bar:Object.assign({w:0,b:0},o&&o.bar),off:Object.assign({w:0,b:0},o&&o.off),t:(o&&o.t)||'w'};}
const START=mk({24:2,13:5,8:3,6:5},{1:2,12:5,17:3,19:5});
/* the short play: 5 checkers each, they pass each other, so there is something to hit and to block */
const SHORT=mk({12:2,8:2,6:1},{13:2,17:2,19:1});
const homeOf=(st,s)=>{if(st.bar[s])return false;for(let p=1;p<=24;p++)if(cnt(st,p,s)&&(s==='w'?p>6:p<19))return false;return true;};
/* every single move one die allows for the side to move: {f:'bar'|point, t:point|'off', d:die, hit:bool} */
function singles(st,die){const s=st.t,o=OPP[s],out=[];
  const from=f=>{const t=f==='bar'?(s==='w'?25-die:die):(s==='w'?f-die:f+die);
    if(t<1||t>24){if(!homeOf(st,s))return;
      if(s==='w'?t<0:t>25){for(let q=1;q<=24;q++)if(cnt(st,q,s)&&(s==='w'?q>f:q<f))return;}   /* a bigger die bears off only from the farthest checker */
      out.push({f,t:'off',d:die,hit:false});return;}
    const n=cnt(st,t,o);if(n>=2)return;out.push({f,t,d:die,hit:n===1});};
  if(st.bar[s])from('bar');else for(let p=1;p<=24;p++)if(cnt(st,p,s))from(p);
  return out;}
function apply(st,m){const a=clone(st),s=st.t,o=OPP[s],g=s==='w'?1:-1;
  if(m.f==='bar')a.bar[s]--;else a.pts[m.f]-=g;
  if(m.t==='off')a.off[s]++;else{if(m.hit){a.pts[m.t]=0;a.bar[o]++;}a.pts[m.t]+=g;}
  return a;}
const endTurn=st=>{const a=clone(st);a.t=OPP[st.t];return a;};
const won=st=>['w','b'].find(s=>st.off[s]>0&&st.bar[s]===0&&homeOf(st,s)&&!Array.from({length:24},(_,i)=>cnt(st,i+1,s)).some(Boolean))||null;
/* all the full turns (lists of single moves) the roll allows: both dice (four for doubles) whenever that is possible, else the bigger die alone */
function turns(st,dice){const dbl=dice[0]===dice[1];const orders=dbl?[[dice[0],dice[0],dice[0],dice[0]]]:[[dice[0],dice[1]],[dice[1],dice[0]]];
  const seen=new Map();
  const rec=(s,seq,ds,i)=>{const ms=i<ds.length?singles(s,ds[i]):[];
    if(!ms.length){const k=JSON.stringify(seq);if(!seen.has(k))seen.set(k,seq);return;}
    for(const m of ms)rec(apply(s,m),seq.concat([m]),ds,i+1);};
  for(const ds of orders)rec(st,[],ds,0);
  let all=[...seen.values()];const best=Math.max(...all.map(t=>t.length));all=all.filter(t=>t.length===best);
  if(best===1&&!dbl){const big=Math.max(dice[0],dice[1]);const b=all.filter(t=>t[0].d===big);if(b.length)all=b;}
  return all;}
const finalOf=(st,t)=>t.reduce((a,m)=>apply(a,m),st);
const sameMove=(a,b)=>a.f===b.f&&a.t===b.t&&a.d===b.d;
/* the gentle bot: a turn with a little taste (hit, bear off, go forward) and a lot of noise */
function botPick(st,dice,rr){const ts=turns(st,dice);const s=st.t;let best=ts[0],bs=-1e9;
  for(const t of ts){let sc=rr()*7;for(const m of t){if(m.hit)sc+=2;if(m.t==='off')sc+=2;sc+=m.d*.2;}if(sc>bs){bs=sc;best=t;}}
  return best;}
/* ---------- kid text: every sentence of the pack (#6135: all of them are registered for the voice, T.addSay below) ---------- */
const TEXT={
  split:'לְכָל קֻבִּיָּה כְּלִי: אַרְבַּע וּשְׁתַּיִם. שִׁימוּ אֶת שְׁנֵי הַכֵּלִים עַל הַנְּקֻדָּה עִם הַכּוֹכָב.',
  splitWin:'חִלַּקְתָּ אֶת הַקֻּבִּיּוֹת בְּחָכְמָה!',
  hit:'אֶפְשָׁר לְהַזִּיז כְּלִי אֶחָד פַּעֲמַיִם: שָׁלוֹשׁ וְעוֹד שְׁתַּיִם. תִּפְסוּ אֶת הַכְּלִי הַשָּׁחֹר הַבּוֹדֵד, עִם הַכּוֹכָב.',
  hitWin:'תָּפַסְתָּ אוֹתוֹ!',
  blocked:'שְׁנֵי כֵּלִים שְׁחֹרִים סוֹגְרִים נְקֻדָּה, וְאִי אֶפְשָׁר לַעֲמֹד עָלֶיהָ. מַגִּיעִים לַכּוֹכָב בְּדֶרֶךְ אַחֶרֶת.',
  blockedWin:'מָצָאתָ אֶת הַדֶּרֶךְ!',
  doubles:'שְׁתֵּי קֻבִּיּוֹת שָׁווֹת: מְשַׂחֲקִים אַרְבַּע פְּעָמִים! הַגִּיעוּ עִם שְׁנֵי הַכֵּלִים אֶל הַכּוֹכָב.',
  doublesWin:'אַרְבַּע פְּעָמִים בְּדִיּוּק!',
  play:'מִשְׂחָק קָצָר! מִי שֶׁמּוֹצִיא אֶת כָּל הַכֵּלִים שֶׁלּוֹ רִאשׁוֹן, מְנַצֵּחַ.',
  again:'כִּמְעַט! נְנַסֶּה עוֹד פַּעַם.',
  hint:'הַכְּלִי הַמְּהַבְהֵב יָכוֹל לְהַתְחִיל.',
  turn:'עַכְשָׁו אַתָּה!',
  noMove:'אֵין מַהֲלָךְ שֶׁאֶפְשָׁר לַעֲשׂוֹת. עוֹבְרִים הָלְאָה.',
  black:'הַתּוֹר שֶׁל הַשָּׁחֹר',
  win:'נִצַּחְתָּ!',
  lose:'מִשְׂחָק יָפֶה!'};
/* ---------- the guided lessons: synthetic positions and rolls; goal(final position) says whether the allocation was the right one ---------- */
const STEPS=[
  {id:'split',pos:mk({10:1,8:1},{19:2}),dice:[4,2],star:6,goal:st=>st.pts[6]===2,
   cap:TEXT.split,win:TEXT.splitWin},
  {id:'hit',pos:mk({9:1,12:1},{4:1,20:2}),dice:[3,2],star:4,goal:st=>st.bar.b===1,
   cap:TEXT.hit,win:TEXT.hitWin},
  {id:'blocked',pos:mk({10:1,14:1},{6:2,20:2}),dice:[4,3],star:3,goal:st=>st.pts[3]>=1,
   cap:TEXT.blocked,win:TEXT.blockedWin},
  {id:'doubles',pos:mk({12:2},{19:2}),dice:[2,2],star:8,goal:st=>st.pts[8]===2,
   cap:TEXT.doubles,win:TEXT.doublesWin}];
/* the first move of a winning allocation (what the hint lights) */
function hintMove(step,from){const sp=from||step.pos;const t=turns(step.pos,step.dice).find(x=>step.goal(finalOf(step.pos,x)));return t?t[0]:null;}
const ENG={START,SHORT,mk,singles,apply,endTurn,won,turns,botPick,finalOf,STEPS,TEXT,hintMove,homeOf,cnt};
if(typeof module!=='undefined'&&module.exports){module.exports=ENG;}
if(typeof window==='undefined')return;
window.BGM=Object.assign({},ENG);
const O=window.OREN,T=window.TAL;if(!O||!T)return;
const {h,$}=O;const sfx=O.sfx,D=O.D;
const say=t=>{O.sayNow=T.spk?T.spk(t):t;};
T.addSay(Object.values(TEXT));
const ST=()=>{const s=T.S();s.bg=s.bg||{n:0,w:0};return s.bg;};
const TITLE='שֵׁשׁ-בֵּשׁ';
/* ---------- the board: two rows of 12 points, the middle strip has the bar and "out"; the page is RTL, the board is not ---------- */
function boardEl(onTap){const el=h('div','bgb');
  const row=(cls,ps)=>{const r=h('div','bgrow '+cls);ps.forEach(p=>{const c=h('button','bgm-pt '+(p%2?'od':'ev'),'<i class="bgt"></i><span class="bgm-st"></span>');c.dataset.p=p;c.setAttribute('aria-label','נְקֻדָּה '+p);r.appendChild(c);});return r;};
  const top=row('top',[13,14,15,16,17,18,19,20,21,22,23,24]),bot=row('bot',[12,11,10,9,8,7,6,5,4,3,2,1]);
  const mid=h('div','bgmid');
  const bar=h('button','bgbar','<span class="bgm-st"></span>');bar.dataset.p='bar';bar.setAttribute('aria-label','הַבָּר');
  const off=h('button','bgoff','<b>יְצִיאָה</b> <span class="bgn">0</span>');off.dataset.p='off';off.setAttribute('aria-label','יְצִיאָה');
  const info=h('span','bgk','');
  mid.append(bar,off,info);el.append(top,mid,bot);
  el.onclick=e=>{const c=e.target.closest('.bgm-pt,.bgbar,.bgoff');if(c&&onTap){const p=c.dataset.p;onTap(p==='bar'||p==='off'?p:+p);}};return el;}
const stack=(n,col)=>{let s='';for(let i=0;i<Math.min(n,5);i++)s+=`<i class="bgc ${col}">${i===4&&n>5?n:''}</i>`;return s;};
/* mk: {sel, dest:Set, src:Set, hint, star} */
function paint(el,st,mk){mk=mk||{};
  el.querySelectorAll('.bgm-pt').forEach(c=>{const p=+c.dataset.p,n=st.pts[p];
    c.className='bgm-pt '+(p%2?'od':'ev')+(mk.sel===p?' sel':'')+(mk.dest&&mk.dest.has(p)?' dest':'')+(mk.src&&mk.src.has(p)?' src':'')+(mk.hint===p?' hint':'')+(mk.star===p?' star':'');
    c.querySelector('.bgm-st').innerHTML=n?stack(Math.abs(n),n>0?'w':'b'):'';});
  const bar=el.querySelector('.bgbar'),off=el.querySelector('.bgoff');
  bar.hidden=!st.bar.w;bar.querySelector('.bgm-st').innerHTML=stack(st.bar.w,'w');bar.className='bgbar'+(mk.sel==='bar'?' sel':'')+(mk.src&&mk.src.has('bar')?' src':'')+(mk.hint==='bar'?' hint':'');
  off.className='bgoff'+(mk.dest&&mk.dest.has('off')?' dest':'');off.querySelector('.bgn').textContent=st.off.w;
  el.querySelector('.bgk').innerHTML=(st.bar.b?`<i class="bgc b"></i>×${st.bar.b} `:'')+(st.off.b?`<i class="bgc b o"></i>×${st.off.b}`:'');}
function diceEl(dice,used,col){const d=dice[0]===dice[1]?[dice[0],dice[0],dice[0],dice[0]]:dice;const u=used.slice();
  return d.map(x=>{const i=u.indexOf(x),isU=i>=0;if(isU)u.splice(i,1);return `<span class="bgd ${col}${isU?' used':''}">${x}</span>`;}).join('');}
/* ---------- one kid turn: tap a checker, tap where it goes; the engine's turn list decides what is allowed (bar first, blocked points, both dice) ---------- */
function screen(back,cap){O.setScreen('sTal','valley',back);T.hudT(TITLE);const s=$('#sTal');s.innerHTML='';
  const wrap=h('div','tq cz bgw'),capEl=h('div','bgcap',cap),dice=h('div','bgdice'),msg=h('div','bgmsg');let tapFn=null;
  const el=boardEl(x=>tapFn&&tapFn(x));wrap.append(capEl,dice,el,msg);s.appendChild(wrap);
  return {wrap,el,dice,msg,capEl,onTap:f=>{tapFn=f;}};}
function turnCtl(ui,st0,dice,o){const C={cands:turns(st0,dice),seq:[],cur:st0,sel:null,done:false};
  const nexts=()=>C.cands.filter(t=>t.length>C.seq.length&&C.seq.every((m,i)=>sameMove(m,t[i]))).map(t=>t[C.seq.length]);
  const repaint=()=>{const ns=nexts();const dest=new Set(C.sel==null?[]:ns.filter(m=>m.f===C.sel).map(m=>m.t));const src=new Set(ns.map(m=>m.f));
    paint(ui.el,C.cur,{sel:C.sel,dest,src,hint:C.hint,star:o.star});ui.dice.innerHTML=diceEl(dice,C.seq.map(m=>m.d),'w');};
  C.hint=null;
  C.tap=x=>{if(C.done)return;const ns=nexts();
    if(C.sel!=null){const m=ns.find(q=>q.f===C.sel&&q.t===x);if(m){C.seq.push(m);C.cur=apply(C.cur,m);C.sel=null;C.hint=null;sfx.pop&&sfx.pop(2);repaint();
      if(!nexts().length){C.done=true;o.done(C.cur,C.seq,400);}return;}}
    if(ns.some(m=>m.f===x)){C.sel=x;sfx.pop&&sfx.pop(1);}else C.sel=null;repaint();};
  C.auto=()=>{const t=C.cands[0]||[];let k=0;for(const m of t.slice(C.seq.length)){C.tap(m.f);C.tap(m.t);k++;}return k;};
  C.setHint=m=>{C.hint=m?m.f:null;repaint();};
  ui.onTap(C.tap);repaint();
  if(!C.cands[0].length){C.done=true;T.stay(ui.wrap,()=>o.done(C.cur,[],0),D(900));}
  return C;}
const CUR={};window.BGM.cur=CUR;
const setCur=(o)=>{for(const k of Object.keys(CUR))delete CUR[k];Object.defineProperties(CUR,Object.getOwnPropertyDescriptors(o));};
/* ---------- a lesson ---------- */
function lesson(i,back){const S=STEPS[i];let tries=0,C=null,gone=false;
  const ui=screen(back,S.cap);say(S.cap);
  const next=()=>i<STEPS.length-1?lesson(i+1,back):play(back);
  function start(){ui.msg.textContent='';C=turnCtl(ui,S.pos,S.dice,{star:S.star,done:(st,seq,delay)=>{if(!ui.wrap.isConnected)return;
      if(S.goal(st)){gone=true;sfx.build&&sfx.build();const g=ST();g.n=Math.max(g.n,i+1);O.persist();
        T.stay(ui.wrap,T.settleCard('bg-'+S.id,tries,1,2,next,()=>lesson(i,back),S.win),D(delay)+D(700));}
      else{tries++;sfx.hit&&sfx.hit();ui.msg.textContent=TEXT.again;if(tries<2)say(TEXT.again);   /* from the second wrong try the hint line is said instead */
        T.stay(ui.wrap,()=>{if(gone)return;start();if(tries>=2){C.setHint(hintMove(S));ui.msg.textContent=TEXT.hint;say(TEXT.hint);}else ui.msg.textContent=TEXT.again;},D(delay)+D(800));}}});}
  start();
  setCur({id:S.id,get tries(){return tries;},get seq(){return C.seq;},tap:x=>C.tap(x),kidTurn:true,auto:()=>C.auto(),restart:()=>lesson(i,back)});}
/* ---------- the short play: the kid is white, the bot is black; dice are random (tests queue synthetic ones in window.__bgmDice and start from window.__bgmPos) ---------- */
const roll=()=>{const q=window.__bgmDice;if(q&&q.length)return q.shift();return [1+Math.floor(Math.random()*6),1+Math.floor(Math.random()*6)];};
/* #3131 play log: one cgame event per game (a = start|end|leave; md names the game; mv kid moves, sec; ids and numbers only); a screen left before the end is one 'leave' */
const gev=(md,d)=>{try{if(O.track)O.track('cgame',Object.assign({md},d));}catch(e){}};
function gameLog(md,el,isOver,mv){const t0=Date.now(),sec=()=>Math.round((Date.now()-t0)/1000);let told=0,un=null,t=null;gev(md,{a:'start'});if(O.leaveWhy)O.leaveWhy.reset();
  const send=why=>{told=1;gev(md,{a:'leave',why,mv:mv(),sec:sec()});},stop=()=>{clearInterval(t);if(un)un();};
  t=setInterval(()=>{if(isOver()){stop();return;}const sc=document.getElementById('sTal');if(!el.isConnected||(sc&&sc.hidden)){stop();if(!told)send(O.leaveWhy?O.leaveWhy.take():'other');}},500);
  un=O.leaveWhy?O.leaveWhy.sub(w=>{if(isOver()||!el.isConnected)return;if(w==='visible')told=0;else if(!told)send(w);}):null;
  return res=>{stop();gev(md,{a:'end',res,mv:mv(),sec:sec()});};}
/* go on once the line t was heard: after 2.5 s and once the voice is done with it, 6 s at most; nothing if the kid left the screen */
function heard(el,t,f){const t0=Date.now(),go=()=>{const ms=Date.now()-t0,it=window.__sq&&window.__sq.cur;if(ms>=D(6000)||!it||it.t!==T.spk(t))f();else T.stay(el,go,Math.min(100,D(6000)-ms));};T.stay(el,go,D(2500));}
function play(back){const cap=TEXT.play;
  const ui=screen(back,cap);say(cap);let st=window.__bgmPos||SHORT,C=null,kid=false,over=false,kmv=0,first=true;
  const alive=()=>ui.wrap.isConnected&&!over;
  function finish(w,delay=0){over=true;kid=false;glog(w==='w'?'win':'lose');const g=ST();if(w==='w'){g.w++;O.persist();}
    T.stay(ui.wrap,w==='w'?T.settleCard('bg-play',0,1,3,back,()=>play(back),TEXT.win):T.settleCard('bg-play',5,1,1,back,()=>play(back),TEXT.lose),D(delay)+D(700));}
  function kidTurn(){if(!alive())return;const dice=roll();
    kid=true;C=turnCtl(ui,Object.assign(clone(st),{t:'w'}),dice,{done:(s2,seq,delay)=>{if(!alive())return;kid=false;kmv++;
      if(!seq.length){ui.msg.textContent=TEXT.noMove;say(TEXT.noMove);st=endTurn(s2);return heard(ui.wrap,TEXT.noMove,botTurn);}
      st=endTurn(s2);const w=won(s2);if(w)return finish(w,delay);T.stay(ui.wrap,botTurn,D(delay)+D(600));}});
    const canMove=C.cands[0].length>0;
    ui.msg.textContent=canMove?TEXT.turn:'';
    if(canMove&&!first)say(TEXT.turn);   /* the first turn: the game's opening sentence is being read */
    first=false;}
  function botTurn(){if(!alive())return;const dice=roll();ui.msg.textContent=TEXT.black;ui.dice.innerHTML=diceEl(dice,[],'b');
    let s2=Object.assign(clone(st),{t:'b'});const t=botPick(s2,dice,Math.random);let k=0;const used=[];
    const step=()=>{if(!alive())return;if(k<t.length){const m=t[k++];s2=apply(s2,m);used.push(m.d);paint(ui.el,s2,{});ui.dice.innerHTML=diceEl(dice,used,'b');sfx.pop&&sfx.pop(1);const w=won(s2);if(w)return finish(w,450);T.stay(ui.wrap,step,D(450));return;}
      const w=won(s2);st=endTurn(s2);if(w)return finish(w);T.stay(ui.wrap,kidTurn,D(500));};
    T.stay(ui.wrap,step,D(500));}
  paint(ui.el,st,{});const glog=gameLog('backgammon',ui.wrap,()=>over,()=>kmv);kidTurn();
  setCur({id:'play',get tries(){return 0;},get seq(){return C?C.seq:[];},tap:x=>C&&C.tap(x),get kidTurn(){return kid;},auto:()=>C?C.auto():0,restart:()=>play(back)});}
/* ---------- entry: the hub tile opens the next lesson straight away; after the four lessons, the short play ---------- */
function runMap(back){const n=ST().n|0;if(n<STEPS.length)lesson(n,back);else play(back);}
const piece=()=>'<span class="bgdie" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i></span>';
Object.assign(window.BGM,{runMap,piece,step:i=>i>=STEPS.length?play(()=>{}):lesson(i,()=>{}),ST});
})();
