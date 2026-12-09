/* ===== CHECKERS (#2392): מִשְׂחַק הַדָּמָה =====
   A guided capture tutorial (a forced-capture demo, two guided captures), then a short game on a small 6x6 board.
   The rules engine is pure (tested in node with synthetic positions). Roadmap: issue 2265; the games hub tile is in talents.js. */
(()=>{'use strict';
/* ---------- rules engine: 6x6, men step/jump diagonally forward, kings both ways, a jump is a MUST ---------- */
const N=6;
const START_ROWS=['.b.b.b','b.b.b.','......','......','.w.w.w','w.w.w.'];
function fromRows(rows,t='w'){const b=[];rows.forEach(r=>[...r].forEach(c=>b.push(c==='.'?'':c)));return {b,t};}
const mine=(pc,t)=>!!pc&&pc.toLowerCase()===t;
const at=(r,c)=>r>=0&&r<N&&c>=0&&c<N?r*N+c:-1;
const isKing=pc=>pc==='W'||pc==='B';
const farRow=t=>t==='w'?0:N-1;
function dirs(pc){const t=pc.toLowerCase(),fw=t==='w'?-1:1;return isKing(pc)?[[1,1],[1,-1],[-1,1],[-1,-1]]:[[fw,1],[fw,-1]];}
function chains(b,s,pc,taken,start){const out=[],t=pc.toLowerCase(),r=Math.floor(s/N),c=s%N;
  for(const [dr,dc] of dirs(pc)){const o=at(r+dr,c+dc),l=at(r+2*dr,c+2*dc);if(o<0||l<0)continue;const ob=b[o];
    if(ob&&!mine(ob,t)&&!taken.includes(o)&&(b[l]===''||l===start)){const caps=[...taken,o];
      const promoted=!isKing(pc)&&Math.floor(l/N)===farRow(t);
      const deeper=promoted?[]:chains(b,l,pc,caps,start);
      if(deeper.length)out.push(...deeper);else out.push({f:start,t:l,caps});}}
  return out;}
function moves(p){const b=p.b,t=p.t,jumps=[],steps=[];
  b.forEach((pc,s)=>{if(!mine(pc,t))return;chains(b,s,pc,[],s).forEach(m=>jumps.push(m));
    const r=Math.floor(s/N),c=s%N;for(const [dr,dc] of dirs(pc)){const d=at(r+dr,c+dc);if(d>=0&&b[d]==='')steps.push({f:s,t:d,caps:[]});}});
  return jumps.length?jumps:steps;}
function make(p,m){const b=p.b.slice(),pc=b[m.f];b[m.f]='';m.caps.forEach(s=>{b[s]='';});
  b[m.t]=!isKing(pc)&&Math.floor(m.t/N)===farRow(pc.toLowerCase())?pc.toUpperCase():pc;return {b,t:p.t==='w'?'b':'w'};}
const status=p=>moves(p).length?'':'stuck';
/* the gentle bot: must jump when it can; otherwise avoids a step that is jumped right away; a little random */
function botPick(p,rnd=Math.random){const ms=moves(p);if(!ms.length)return null;let best=[],bs=-1e9;
  for(const m of ms){const a=make(p,m);const lost=moves(a).some(x=>x.caps.length);const s=m.caps.length*5-(lost?8:0)+rnd()*3;if(s>bs){bs=s;best=[m];}}
  return best[0];}
const ENG={N,START_ROWS,fromRows,moves,make,status,botPick};
if(typeof module!=='undefined'&&module.exports){module.exports=ENG;}
if(typeof window==='undefined')return;
const O=window.OREN,T=window.TAL;if(!O||!T){return;}
const {h,$}=O;const sfx=O.sfx,D=O.D;
const GAME_ID='ck-game';
/* ---------- kid text (Hebrew with nikud, no digits) ---------- */
const TEXT={
  demo:'אִם אֶפְשָׁר לִקְפֹּץ – חַיָּבִים לִקְפֹּץ!',
  demo2:'קָפַצְנוּ מֵעַל הַחַיָּל וְלָקַחְנוּ אוֹתוֹ!',
  cap1:'עַכְשָׁו אַתָּה! הַחַיָּל הַזּוֹהֵר חַיָּב לִקְפֹּץ. לִחְצוּ עָלָיו.',
  cap1b:'יָפֶה! עַכְשָׁו לִחְצוּ עַל הַמָּקוֹם שֶׁבּוֹ הוּא נוֹחֵת.',
  nope:'הַחַיָּל הַזֶּה לֹא יָכוֹל לָזוּז עַכְשָׁו. הַחַיָּל הַזּוֹהֵר חַיָּב לִקְפֹּץ.',
  cap2:'עוֹד קְפִיצָה, הַפַּעַם מִצַּד אַחֵר! לִחְצוּ עַל הַחַיָּל הַזּוֹהֵר.',
  game:'תּוֹרְךָ! זָזִים בַּאֲלַכְסוֹן קָדִימָה, צַעַד אֶחָד.',
  blocked:'הַחַיָּל הַזֶּה לֹא יָכוֹל לָזוּז. בַּחֲרוּ חַיָּל אַחֵר.',
  must:'יֵשׁ קְפִיצָה – חַיָּבִים לִקְפֹּץ!',
  wait:'תּוֹר הַמַּחְשֵׁב…',
  win:'נִצַּחְתָּ! כָּל הַכָּבוֹד!',
  end:'שִׂחַקְתָּ יָפֶה מְאֹד!'};
/* ---------- tutorial positions (synthetic) ---------- */
const POS={demo:{rows:['......','......','...b..','..w...','......','w.....'],jumper:3*N+2,landing:1*N+4,decoy:5*N},
  cap1:{rows:['.....b','......','......','..b...','...w..','....w.'],jumper:4*N+3,landing:2*N+1,decoy:5*N+4},
  cap2:{rows:['.b....','......','......','....b.','...w..','..w...'],jumper:4*N+3,landing:2*N+5,decoy:5*N+2}};
/* ---------- art ---------- */
const piece=pc=>{const w=pc.toLowerCase()==='w';return `<svg class="ckp ${w?'w':'b'}" viewBox="0 0 100 100" aria-hidden="true"><circle cx="50" cy="52" r="40" fill="${w?'#fff8ea':'#5a3a2a'}" stroke="${w?'#b9a074':'#2a1810'}" stroke-width="6"/><circle cx="50" cy="52" r="26" fill="none" stroke="${w?'#d8c79c':'#8a6048'}" stroke-width="5"/>${isKing(pc)?`<path d="M30 60 L34 38 L44 50 L50 34 L56 50 L66 38 L70 60 Z" fill="#f2b632" stroke="#8a5a00" stroke-width="3"/>`:''}</svg>`;};
const icon=()=>piece('w');
function boardEl(onTap){const el=h('div','ckb');for(let r=0;r<N;r++)for(let c=0;c<N;c++){const q=h('div','cq '+((r+c)%2?'dk':'lt'));q.dataset.s=r*N+c;el.appendChild(q);}
  el.onclick=e=>{const q=e.target.closest('.cq');if(q&&onTap)onTap(+q.dataset.s);};return el;}
function paint(el,b,mk={}){el.querySelectorAll('.cq').forEach(q=>{const s=+q.dataset.s,pc=b[s];
  q.className='cq '+(q.classList.contains('dk')?'dk':'lt')+(mk.sel===s?' sel':'')+(mk.must&&mk.must.has(s)?' must':'')+(mk.last&&mk.last.includes(s)?' last':'');
  q.innerHTML=(pc?piece(pc):'')+((mk.dots&&mk.dots.has(s))?'<i class="dot"></i>':'');});}
const say=t=>{O.sayNow=T.spk?T.spk(t):t;};
const ST=()=>{const s=T.S();s.ck=s.ck||{};return s.ck;};
/* ---------- one screen: a sentence, a board, at most one button ---------- */
/* #3131 play log: one cgame event per game (a = start|end|leave; md names the game; mv kid moves, sec; ids and numbers only); a screen left before the end is one 'leave' */
const gev=(md,d)=>{try{if(O.track)O.track('cgame',Object.assign({md},d));}catch(e){}};
function gameLog(md,el,isOver,mv){const t0=Date.now(),sec=()=>Math.round((Date.now()-t0)/1000);let told=0,un=null,t=null;gev(md,{a:'start'});if(O.leaveWhy)O.leaveWhy.reset();
  const send=why=>{told=1;gev(md,{a:'leave',why,mv:mv(),sec:sec()});},stop=()=>{clearInterval(t);if(un)un();};
  t=setInterval(()=>{if(isOver()){stop();return;}const sc=document.getElementById('sTal');if(!el.isConnected||(sc&&sc.hidden)){stop();if(!told)send(O.leaveWhy?O.leaveWhy.take():'other');}},500);
  un=O.leaveWhy?O.leaveWhy.sub(w=>{if(isOver()||!el.isConnected)return;if(w==='visible')told=0;else if(!told)send(w);}):null;
  return res=>{stop();gev(md,{a:'end',res,mv:mv(),sec:sec()});};}
let CUR=null;
function run(back,screen){
  const id=screen||'demo';const s=$('#sTal');O.setScreen('sTal','valley',back);T.hudT('מִשְׂחַק הַדָּמָה');s.innerHTML='';
  const sent=h('div','cksay',''),wrap=h('div','ck');let p,err=0,sel=null,over=false,kidMoves=0,glog=null;const guided=id==='cap1'||id==='cap2';
  const setText=t=>{sent.textContent=t;say(t);};
  const bd=boardEl(tap);wrap.append(sent,bd);s.appendChild(wrap);
  const st={screen:id,tapSq:tap,turn:()=>p.t,errs:()=>err,jumper:null,landing:null,decoy:null};CUR=st;
  const mustSet=()=>new Set(moves(p).filter(m=>m.caps.length).map(m=>m.f));
  const show=(mk={})=>paint(bd,p.b,Object.assign({must:p.t==='w'?mustSet():null},mk));
  function pickMoves(sq){return moves(p).filter(m=>m.f===sq);}
  function tap(sq){if(over||id==='demo'||p.t!=='w'||st.busy)return;const ms=moves(p);
    if(sel!==null){const m=ms.find(x=>x.f===sel&&x.t===sq);if(m){sel=null;return doMove(m);}}
    const mine1=pickMoves(sq);
    if(mine1.length){sel=sq;show({sel,dots:new Set(mine1.map(m=>m.t))});sfx.pop&&sfx.pop(1);if(id==='cap1')setText(TEXT.cap1b);return;}
    sel=null;show();if(p.b[sq]&&p.b[sq].toLowerCase()==='w'){const q=bd.querySelector(`.cq[data-s="${sq}"]`);q&&(q.classList.add('bad'),setTimeout(()=>q.classList.remove('bad'),D(600)));
      if(guided){err++;setText(TEXT.nope);}else if(mustSet().size){err++;setText(TEXT.must);}else setText(TEXT.blocked);}}
  function doMove(m){st.busy=true;p=make(p,m);show({last:[m.f,m.t]});sfx.pop&&sfx.pop(2);if(m.caps.length)sfx.ok&&sfx.ok(0);
    if(p.t==='b')kidMoves++;
    setTimeout(()=>{st.busy=false;after(m);},D(450));}
  function after(m){if(!bd.isConnected)return;
    if(guided){if(id==='cap1'){return setTimeout(()=>bd.isConnected&&run(back,'cap2'),D(500));}
      return setTimeout(()=>bd.isConnected&&run(back,'game'),D(500));}
    if(id==='demo')return;
    if(status(p)==='stuck'||kidMoves>=24)return finish(status(p)==='stuck'&&p.t==='b');
    if(p.t==='b'){setText(TEXT.wait);st.busy=true;setTimeout(()=>{st.busy=false;if(!bd.isConnected)return;const bm=botPick(p);if(!bm)return finish(true);doMove(bm);},D(700));}
    else{setText(mustSet().size?TEXT.must:TEXT.game);}}
  function finish(won){if(over)return;over=true;ST().done=1;if(glog)glog(won?'win':'lose');sfx.build&&sfx.build();
    setTimeout(()=>bd.isConnected&&T.finishAct(GAME_ID,err,10,3,back,()=>run(back,'game'),won?TEXT.win:TEXT.end),D(600));}
  if(id==='demo'){const P=POS.demo;p=fromRows(P.rows,'w');Object.assign(st,P);show();setText(TEXT.demo);
    const btn=h('button','ckn','הַמְשֵׁךְ');btn.hidden=true;btn.onclick=()=>run(back,'cap1');wrap.appendChild(btn);
    setTimeout(()=>{if(!bd.isConnected)return;const m=moves(p)[0];p=make(p,m);show({last:[m.f,m.t]});sfx.ok&&sfx.ok(0);setText(TEXT.demo2);btn.hidden=false;},D(1800));}
  else if(guided){const P=POS[id];p=fromRows(P.rows,'w');Object.assign(st,P);show();setText(id==='cap1'?TEXT.cap1:TEXT.cap2);}
  else{p=fromRows(START_ROWS,'w');show();setText(TEXT.game);glog=gameLog('checkers',bd,()=>over,()=>kidMoves);}
}
/* ---------- test hook: plays the right next move ---------- */
function solve(){const c=CUR;if(!c)return;
  if(c.screen==='demo'){const b=document.querySelector('#sTal .ckn');if(b&&!b.hidden)b.click();return;}
  if(c.screen==='cap1'||c.screen==='cap2'){c.tapSq(c.jumper);c.tapSq(c.landing);return;}
  if(c.busy||c.turn()!=='w')return;
  const bd=document.querySelector('#sTal .ckb');if(!bd)return;
  const must=[...bd.querySelectorAll('.cq.must')].map(q=>+q.dataset.s);
  const pcs=[...bd.querySelectorAll('.cq')].filter(q=>q.querySelector('.ckp.w')).map(q=>+q.dataset.s);
  for(const f of (must.length?must:pcs)){c.tapSq(f);const d=bd.querySelector('.cq .dot');if(d){c.tapSq(+d.parentElement.dataset.s);return;}}}
window.CHECKERS={ENG,TEXT,run,solve,icon,get cur(){return CUR;}};
})();
