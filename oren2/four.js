/* ===== FOUR IN A ROW (#3395): אַרְבַּע בְּשׁוּרָה =====
   Drop a piece into a column; four in a line wins. Against the friend (three strengths) or two players on one device.
   First time: three short steps teach it by doing (drop a piece, four across, a slanted four). The rules engine is pure (tested in node with synthetic positions).
   Roadmap: #2208 (thinking games); the games hub tile is in talents.js. Pieces: the sun (first player, the kid) and the moon (the friend / the second player). */
(()=>{'use strict';
/* ---------- rules engine: 7 columns x 6 rows, index = row*7+col, row 0 is the top; 's' sun (first), 'm' moon ---------- */
const COLS=7,ROWS=6;
const at=(r,c)=>r>=0&&r<ROWS&&c>=0&&c<COLS?r*COLS+c:-1;
const other=t=>t==='s'?'m':'s';
function fromRows(rows,t='s'){const b=[];rows.forEach(r=>[...r].forEach(c=>b.push(c==='.'?'':c)));return {b,t};}
const legal=p=>{const o=[];for(let c=0;c<COLS;c++)if(p.b[c]==='')o.push(c);return o;};
const rowOf=(b,c)=>{let r=ROWS-1;while(r>=0&&b[r*COLS+c]!=='')r--;return r;};
function drop(p,c){if(c<0||c>=COLS||p.b[c]!=='')return null;const r=rowOf(p.b,c),b=p.b.slice();b[r*COLS+c]=p.t;return {b,t:other(p.t),r,c,s:r*COLS+c};}
/* all 69 lines of four, and for each square the lines through it */
const LINES=[];for(let r=0;r<ROWS;r++)for(let c=0;c<COLS;c++)for(const [dr,dc] of [[0,1],[1,0],[1,1],[1,-1]]){const l=[0,1,2,3].map(k=>at(r+dr*k,c+dc*k));if(l.every(x=>x>=0))LINES.push(l);}
const LINES_AT=Array.from({length:ROWS*COLS},()=>[]);LINES.forEach(l=>l.forEach(s=>LINES_AT[s].push(l)));
const lineAt=(b,s,t)=>LINES_AT[s].some(l=>l.every(x=>b[x]===t));
function winner(b){for(const l of LINES){const t=b[l[0]];if(t&&l.every(x=>b[x]===t))return {t,cells:l.slice()};}return null;}
const full=b=>b.every(x=>x);
/* does dropping the side to move into column c win at once? */
const winsAt=(p,c)=>{const n=drop(p,c);return !!n&&lineAt(n.b,n.s,p.t);};
/* search: negamax with alpha-beta; a quick win scores more than a slow one; the score looks at every line (3 of mine with a gap beats 2) and likes the middle */
const ORDER=[3,2,4,1,5,0,6],WGT=[0,1,5,25,0];
function evalFor(b,t){let v=0;const o=other(t);for(const l of LINES){let a=0,z=0;for(const x of l){if(b[x]===t)a++;else if(b[x]===o)z++;}if(a&&!z)v+=WGT[a];else if(z&&!a)v-=WGT[z];}
  for(let r=0;r<ROWS;r++){const x=b[r*COLS+3];if(x===t)v+=3;else if(x===o)v-=3;}return v;}
function negamax(b,t,d,al,be){let any=false;
  for(const c of ORDER){if(b[c]!=='')continue;any=true;const r=rowOf(b,c),s=r*COLS+c;b[s]=t;let v;
    if(lineAt(b,s,t))v=1e6+d;else if(d<=1)v=-evalFor(b,other(t));else v=-negamax(b,other(t),d-1,-be,-al);
    b[s]='';if(v>al)al=v;if(al>=be)return al;}
  return any?al:0;}
function scores(p,depth){const o={};for(const c of ORDER){if(p.b[c]!=='')continue;const b=p.b.slice(),r=rowOf(b,c),s=r*COLS+c;b[s]=p.t;
  o[c]=lineAt(b,s,p.t)?1e6+depth:depth<=1?-evalFor(b,other(p.t)):-negamax(b,other(p.t),depth-1,-1e9,1e9);}return o;}
/* the friend, three strengths: 0 easy (random, sees its own win only half the time); 1 takes a win, stops the other's win, does not hand over a win above, likes the middle;
   2 searches five moves ahead. rnd = Math.random in the game; a fixed one in tests. */
function botPick(p,lv,rnd=Math.random){const cs=legal(p);if(!cs.length)return -1;const win=cs.find(c=>winsAt(p,c));
  if(lv<=0){if(win!==undefined&&rnd()<.5)return win;return cs[Math.floor(rnd()*cs.length)];}
  if(win!==undefined)return win;
  const blk=cs.find(c=>winsAt({b:p.b,t:other(p.t)},c));if(blk!==undefined)return blk;
  if(lv===1){const safe=cs.filter(c=>{const n=drop(p,c);return !(n.r>0&&winsAt(n,c));});const pool=safe.length?safe:cs;
    const w=pool.map(c=>4-Math.abs(c-3)),sum=w.reduce((a,x)=>a+x,0);let x=rnd()*sum;for(let i=0;i<pool.length;i++){x-=w[i];if(x<0)return pool[i];}return pool[pool.length-1];}
  const sc=scores(p,5);let best=-Infinity,bs=[];for(const c of cs){if(sc[c]>best){best=sc[c];bs=[c];}else if(sc[c]===best)bs.push(c);}
  return bs[Math.floor(rnd()*bs.length)];}
/* the hint: the strongest column, the same every time (ties go to the middle) */
function hintCol(p){const cs=legal(p);if(!cs.length)return -1;const sc=scores(p,5);let best=-Infinity,bc=cs[0];for(const c of ORDER){if(p.b[c]!==''||sc[c]===undefined)continue;if(sc[c]>best){best=sc[c];bc=c;}}return bc;}
/* the teaching positions (synthetic): step two = three across, one column finishes it; step three = a slanted line, one column finishes it */
const TUTOR={step2:{rows:['.......','.......','.......','.......','.......','mm..sss'],col:3},
  step3:{rows:['.......','.......','.......','..ss...','.sms...','smsm...'],col:3}};
const ENG={COLS,ROWS,fromRows,legal,drop,winner,full,botPick,hintCol,TUTOR};
if(typeof module!=='undefined'&&module.exports){module.exports=ENG;}
if(typeof window==='undefined')return;
const O=window.OREN,T=window.TAL;if(!O||!T){return;}
const {h,$}=O;const sfx=O.sfx,D=O.D;
const GAME_ID='fo-game',NAME='אַרְבַּע בְּשׁוּרָה';
/* ---------- kid text (Hebrew with nikud, no digits, no blame) ---------- */
const TEXT={
  s1:'לִחְצוּ עַל עַמּוּדָה, וְהַחֲתִיכָה תִּפֹּל לְמַטָּה!',
  s1ok:'יָפֶה! הַחֲתִיכָה נָפְלָה עַד הַסּוֹף.',
  s2:'שָׁלוֹשׁ בַּשּׁוּרָה! לִחְצוּ עַל הָעַמּוּדָה שֶׁמַּשְׁלִימָה אַרְבַּע.',
  s2ok:'אַרְבַּע בְּשׁוּרָה! זֶה נִצָּחוֹן!',
  s3:'גַּם בַּאֲלַכְסוֹן אֶפְשָׁר! הַשְׁלִימוּ אַרְבַּע.',
  s3ok:'לְמַעְלָה, לַצַּד וּבַאֲלַכְסוֹן – כָּל קַו שֶׁל אַרְבַּע מְנַצֵּחַ!',
  miss:'כִּמְעַט! חַפְּשׂוּ אֶת הָעַמּוּדָה הַמּוֹאֶרֶת.',
  menu:'עִם מִי מְשַׂחֲקִים?',
  friend:'עִם הֶחָבֵר',
  two:'שְׁנַיִם עַל מַכְשִׁיר אֶחָד',
  mine:'תּוֹרְךָ! לִחְצוּ עַל עַמּוּדָה.',
  wait:'הֶחָבֵר חוֹשֵׁב…',
  sunTurn:'תּוֹר הַשֶּׁמֶשׁ',
  moonTurn:'תּוֹר הַיָּרֵחַ',
  full:'הָעַמּוּדָה מְלֵאָה. בַּחֲרוּ עַמּוּדָה אַחֶרֶת.',
  hint:'רֶמֶז',
  hinted:'הָעַמּוּדָה הַמּוֹאֶרֶת יְכוֹלָה לַעֲזֹר.',
  win:'נִצַּחְתָּ! אַרְבַּע בְּשׁוּרָה!',
  winUp:'נִצַּחְתָּ! הֶחָבֵר מִתְאַמֵּן וְנַעֲשֶׂה חָזָק יוֹתֵר.',
  lose:'הֶחָבֵר הִצְלִיחַ הַפַּעַם. שִׂחַקְתָּ יָפֶה, אֶפְשָׁר לְנַסּוֹת שׁוּב!',
  draw:'תֵּיקוּ! הַלּוּחַ מָלֵא. שִׂחַקְתֶּם יָפֶה!',
  sunWins:'הַשֶּׁמֶשׁ נִצְּחָה! כָּל הַכָּבוֹד!',
  moonWins:'הַיָּרֵחַ נִצֵּחַ! כָּל הַכָּבוֹד!'};
T.addSay(Object.values(TEXT));
/* ---------- art (original): the sun has rays, the moon is a crescent; the board is a blue frame with round holes ---------- */
const piece=t=>t==='s'
  ?`<svg class="fp s" viewBox="0 0 100 100" aria-hidden="true"><g stroke="#e08a00" stroke-width="7" stroke-linecap="round">${[0,45,90,135,180,225,270,315].map(a=>`<line x1="50" y1="12" x2="50" y2="20" transform="rotate(${a} 50 50)"/>`).join('')}</g><circle cx="50" cy="50" r="30" fill="#ffc83d" stroke="#e08a00" stroke-width="5"/><circle cx="41" cy="44" r="4" fill="#7a4a00"/><circle cx="59" cy="44" r="4" fill="#7a4a00"/><path d="M38 58 Q50 69 62 58" fill="none" stroke="#7a4a00" stroke-width="4" stroke-linecap="round"/></svg>`
  :`<svg class="fp m" viewBox="0 0 100 100" aria-hidden="true"><circle cx="50" cy="50" r="40" fill="#e9eaff" stroke="#6a6fc4" stroke-width="5"/><path d="M62 18 A34 34 0 1 0 62 82 A27 27 0 1 1 62 18 Z" fill="#8f95e6" stroke="#5a60b8" stroke-width="3"/><circle cx="45" cy="52" r="3.5" fill="#3a3f8a"/><path d="M40 63 Q47 69 54 63" fill="none" stroke="#3a3f8a" stroke-width="3.5" stroke-linecap="round"/></svg>`;
const icon=()=>piece('s');
const say=t=>{O.sayNow=T.spk?T.spk(t):t;};
const ST=()=>T.S().fo||{};/* #6725 a read never writes: an empty record made by only opening the game would be the newest change and win the family sync */
const setST=x=>{T.S().fo=Object.assign({},ST(),x);};
const LV=()=>Math.max(0,Math.min(2,ST().lv|0));
/* ---------- play log (#3395, same shape as checkers #3131): one cgame event per game (a = start|end|leave; md = four (the friend) | four2 (two players); mv moves, hn hints, lv the friend's strength, sec); ids and numbers only ---------- */
const gev=(md,d)=>{try{if(O.track)O.track('cgame',Object.assign({md},d));}catch(e){}};
function gameLog(md,el,isOver,info){const t0=Date.now(),sec=()=>Math.round((Date.now()-t0)/1000);let told=0,un=null,t=null;gev(md,Object.assign({a:'start'},info(true)));if(O.leaveWhy)O.leaveWhy.reset();
  const send=why=>{told=1;gev(md,Object.assign({a:'leave',why,sec:sec()},info()));},stop=()=>{clearInterval(t);if(un)un();};
  t=setInterval(()=>{if(isOver()){stop();return;}const sc=document.getElementById('sTal');if(!el.isConnected||(sc&&sc.hidden)){stop();if(!told)send(O.leaveWhy?O.leaveWhy.take():'other');}},500);
  un=O.leaveWhy?O.leaveWhy.sub(w=>{if(isOver()||!el.isConnected)return;if(w==='visible')told=0;else if(!told)send(w);}):null;
  return res=>{stop();gev(md,Object.assign({a:'end',res,sec:sec()},info()));};}
let CUR=null;
/* one screen: a sentence, a board, at most one hint button. screen = step1 | step2 | step3 | menu | game (opt.mode friend|two; opt.rows/opt.t only for tests) */
function run(back,screen,opt){opt=opt||{};
  const id=screen||(ST().taught?'menu':'step1');const s=$('#sTal');O.setScreen('sTal','valley',back);T.hudT(NAME);s.innerHTML='';
  const sent=h('div','fosay',''),wrap=h('div',id==='menu'?'fo':'fo fog');const setText=t=>{sent.textContent=t;say(t);};
  if(id==='menu'){const m=h('div','fomenu');const f=h('button','bigbtn fofriend','<span>'+TEXT.friend+'</span>'),t2=h('button','bigbtn plain sm fotwo','<span>'+TEXT.two+'</span>');
    f.prepend(h('span','fomi',piece('m')));f.onclick=()=>{sfx.pop&&sfx.pop(2);run(back,'game',{mode:'friend'});};t2.onclick=()=>{sfx.pop&&sfx.pop(2);run(back,'game',{mode:'two'});};
    m.append(f,t2);wrap.append(sent,m);s.appendChild(wrap);setText(TEXT.menu);CUR={screen:'menu'};return;}
  const mode=id==='game'?(opt.mode==='two'?'two':'friend'):'tutor';
  const step=id==='step1'||id==='step2'||id==='step3';
  const bd=h('div','fob');for(let r=0;r<ROWS;r++)for(let c=0;c<COLS;c++){const q=h('div','fq');q.dataset.s=r*COLS+c;bd.appendChild(q);}
  bd.onclick=e=>{const q=e.target.closest('.fq');if(q)tapCol(+q.dataset.s%COLS);};
  wrap.append(sent,bd);let hb=null;
  if(id==='game'){hb=h('button','fohint','<span>💡</span><span>'+TEXT.hint+'</span>');hb.onclick=()=>hint();wrap.appendChild(hb);}
  s.appendChild(wrap);
  let p=step?fromRows(id==='step1'?['.......','.......','.......','.......','.......','.......']:TUTOR[id].rows,'s'):fromRows(opt.rows||['.......','.......','.......','.......','.......','.......'],opt.t||'s');
  let over=false,busy=false,hintUsed=false,hints=0,moves=0,kidMoves=0,glog=null;
  const friend=mode==='friend';const human=()=>mode==='two'||p.t==='s';
  const cells=c=>[...bd.querySelectorAll('.fq')].filter(q=>+q.dataset.s%COLS===c);
  const clearHint=()=>bd.querySelectorAll('.fq.hint').forEach(q=>q.classList.remove('hint'));
  const showHint=c=>{clearHint();cells(c).forEach(q=>q.classList.add('hint'));};
  const paintAll=()=>bd.querySelectorAll('.fq').forEach(q=>{const x=p.b[+q.dataset.s];q.innerHTML=x?piece(x):'';});
  const turnText=()=>friend?(p.t==='s'?TEXT.mine:TEXT.wait):mode==='two'?(p.t==='s'?TEXT.sunTurn:TEXT.moonTurn):'';
  const upd=()=>{if(hb)hb.disabled=over||busy||hintUsed||!human();};
  const st={screen:id,mode,turn:()=>p.t,tapCol,hints:()=>hints,hintCol:()=>hintCol(p),pos:()=>({b:p.b.slice(),t:p.t}),errs:()=>0,busy:()=>busy};CUR=st;
  function hint(){if(over||busy||hintUsed||!human())return;hintUsed=true;hints++;showHint(hintCol(p));setText(TEXT.hinted);sfx.pop&&sfx.pop(1);upd();}
  function tapCol(c){if(over||busy||!human())return;
    if(id==='step1'){const n=drop(p,c);if(!n)return;return place(n,()=>{setText(TEXT.s1ok);T.stay(bd,()=>run(back,'step2'),D(900));});}
    if(step){const want=TUTOR[id].col;if(c!==want){showHint(want);setText(TEXT.miss);return;}
      if(id==='step3'){setST({taught:1});O.persist&&O.persist();}
      return place(drop(p,c),()=>{const w=winner(p.b);markWin(w);sfx.build&&sfx.build();setText(id==='step2'?TEXT.s2ok:TEXT.s3ok);
        T.stay(bd,()=>run(back,id==='step2'?'step3':'menu'),D(1500));});}
    const n=drop(p,c);if(!n){setText(TEXT.full);const cs=cells(c);cs.forEach(q=>q.classList.add('bad'));setTimeout(()=>cs.forEach(q=>q.classList.remove('bad')),D(600));return;}
    clearHint();kidMoves++;place(n,after);}
  function markWin(w){if(w)w.cells.forEach(i=>{const q=bd.querySelector(`.fq[data-s="${i}"]`);q&&q.classList.add('win');});}
  /* put the piece in its square (it falls from the top), then continue */
  function place(n,next){busy=true;moves++;const t=p.t;p=n;const q=bd.querySelector(`.fq[data-s="${n.s}"]`);q.innerHTML=piece(t);
    const pc=q.firstChild;pc.style.setProperty('--fall',n.r+1);pc.style.animationDuration=D(120+n.r*70)+'ms';sfx.pop&&sfx.pop(2);upd();
    const delay=D(260+n.r*70);
    if(!step&&id!=='step1'){const w=winner(p.b);if(w||full(p.b))return finish(w?w.t:'d',delay,w);}
    T.stay(bd,()=>{busy=false;next();},delay);}
  function after(){
    hintUsed=false;clearHint();upd();setText(turnText());
    if(friend&&p.t==='m'){busy=true;upd();T.stay(bd,()=>{busy=false;if(over)return;const c=botPick(p,LV());if(c<0)return finish('d');const n=drop(p,c);place(n,after);},D(700));}}
  /* the end: a kind card for a win, a loss and a draw; no timer, no sad sound; adjust friend strength between games */
  function finish(who,delay=0,w=null){if(over)return;over=true;upd();const kidWon=friend&&who==='s';
    const res=who==='d'?'draw':friend?(who==='s'?'win':'lose'):(who==='s'?'p1':'p2');
    if(glog)glog(res);
    const lv=friend?LV():0,up=kidWon&&lv<2;
    if(kidWon)setST({lv:Math.min(2,lv+1),loss:0});
    else if(res==='lose')setST(ST().loss?{lv:Math.max(0,lv-1),loss:0}:{loss:1});
    O.persist&&O.persist();
    const title=who==='d'?TEXT.draw:friend?(kidWon?(up?TEXT.winUp:TEXT.win):TEXT.lose):(who==='s'?TEXT.sunWins:TEXT.moonWins);
    const err=who==='d'?2:friend&&!kidWon?4:0;
    if(who!=='d'&&(kidWon||!friend))sfx.build&&sfx.build();else sfx.pop&&sfx.pop(2);
    if(w)T.stay(bd,()=>markWin(w),delay);
    T.stay(bd,T.settleCard(GAME_ID,err,10,3,back,()=>run(back,'game',{mode}),title),delay+D(1100));}
  if(id==='step1'){setText(TEXT.s1);}
  else if(step){paintAll();setText(id==='step2'?TEXT.s2:TEXT.s3);}
  else{paintAll();setText(turnText());
    glog=gameLog(friend?'four':'four2',bd,()=>over,()=>Object.assign({mv:kidMoves,hn:hints},friend?{lv:LV()}:{}));
    upd();
    if(friend&&p.t==='m'&&!winner(p.b)){busy=true;upd();T.stay(bd,()=>{busy=false;if(over)return;const c=botPick(p,LV());if(c<0)return finish('d');place(drop(p,c),after);},D(700));}}
}
/* ---------- test hook: plays the right next move ---------- */
function solve(){const c=CUR;if(!c)return;
  if(c.screen==='menu'){const b=document.querySelector('#sTal .fofriend');if(b)b.click();return;}
  if(c.busy&&c.busy())return;
  if(c.screen==='step1'){c.tapCol(3);return;}
  if(c.screen==='step2'||c.screen==='step3'){c.tapCol(TUTOR[c.screen].col);return;}
  if(c.mode==='friend'&&c.turn()!=='s')return;c.tapCol(c.hintCol());}
window.FOUR={ENG,TEXT,NAME,run,solve,icon,get cur(){return CUR;}};
})();
