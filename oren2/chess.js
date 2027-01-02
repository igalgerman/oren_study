/* ===== CHESS CLUB: מוֹעֲדוֹן הַשַּׁחְמָט =====
   Gradual: the board and the pieces -> how each piece moves (one at a time) -> what can you capture ->
   check and escaping it -> mate in one -> a small game against a very gentle computer.
   The rules engine (full legal moves: castling, en passant, promotion) is pure and is tested with perft. */
(()=>{'use strict';
/* ---------- rules engine ---------- */
const FILES='abcdefgh';
const sqName=s=>FILES[s&7]+((s>>3)+1);
const sqOf=n=>FILES.indexOf(n[0])+8*(+n[1]-1);
const isW=p=>p>='A'&&p<='Z';
const side=p=>!p?null:isW(p)?'w':'b';
const at=(f,r)=>f>=0&&f<8&&r>=0&&r<8?r*8+f:-1;
const KN=[[1,2],[2,1],[2,-1],[1,-2],[-1,-2],[-2,-1],[-2,1],[-1,2]];
const KG=[[1,0],[1,1],[0,1],[-1,1],[-1,0],[-1,-1],[0,-1],[1,-1]];
const RD=[[1,0],[-1,0],[0,1],[0,-1]],BD=[[1,1],[1,-1],[-1,1],[-1,-1]];
function fromFEN(fen){const [bd,t,c,ep]=fen.trim().split(/\s+/);const b=Array(64).fill('');let r=7,f=0;
  for(const ch of bd){if(ch==='/'){r--;f=0;}else if(/\d/.test(ch))f+=+ch;else{b[r*8+f]=ch;f++;}}
  return {b,t:t||'w',c:c&&c!=='-'?c:'',ep:ep&&ep!=='-'?sqOf(ep):-1};}
function toFEN(p){let s='';for(let r=7;r>=0;r--){let e=0;for(let f=0;f<8;f++){const x=p.b[r*8+f];if(!x)e++;else{if(e)s+=e;e=0;s+=x;}}if(e)s+=e;if(r)s+='/';}
  return `${s} ${p.t} ${p.c||'-'} ${p.ep>=0?sqName(p.ep):'-'}`;}
/* is square s attacked by colour `by`? */
function attacked(b,s,by){const f=s&7,r=s>>3,w=by==='w';
  const pr=w?r-1:r+1,P=w?'P':'p';for(const df of[-1,1]){const q=at(f+df,pr);if(q>=0&&b[q]===P)return true;}
  const N=w?'N':'n',K=w?'K':'k';for(const[df,dr]of KN){const q=at(f+df,r+dr);if(q>=0&&b[q]===N)return true;}
  for(const[df,dr]of KG){const q=at(f+df,r+dr);if(q>=0&&b[q]===K)return true;}
  const R=w?'R':'r',B=w?'B':'b',Q=w?'Q':'q';
  for(const[dirs,A]of[[RD,R],[BD,B]])for(const[df,dr]of dirs){let x=f+df,y=r+dr;while(x>=0&&x<8&&y>=0&&y<8){const p=b[y*8+x];if(p){if(p===A||p===Q)return true;break;}x+=df;y+=dr;}}
  return false;}
const kingSq=(b,c)=>b.indexOf(c==='w'?'K':'k');
const inCheck=(p,c=p.t)=>{const k=kingSq(p.b,c);return k>=0&&attacked(p.b,k,c==='w'?'b':'w');};
function pseudo(p,only){const out=[],b=p.b,me=p.t,op=me==='w'?'b':'w';
  for(let s=0;s<64;s++){const pc=b[s];if(!pc||side(pc)!==me||(only!=null&&s!==only))continue;const f=s&7,r=s>>3,u=pc.toUpperCase();
    const add=(t,x)=>out.push(Object.assign({f:s,t,pc,cap:b[t]||''},x||{}));
    if(u==='P'){const dir=me==='w'?1:-1,start=me==='w'?1:6,last=me==='w'?7:0;
      const push=(t,x)=>{if((t>>3)===last)for(const q of'QRBN')add(t,Object.assign({pr:me==='w'?q:q.toLowerCase()},x));else add(t,x);};
      const one=at(f,r+dir);if(one>=0&&!b[one]){push(one);const two=at(f,r+2*dir);if(r===start&&!b[two])add(two,{dbl:1});}
      for(const df of[-1,1]){const t=at(f+df,r+dir);if(t<0)continue;if(b[t]&&side(b[t])===op)push(t);else if(t===p.ep&&!b[t])add(t,{ep:1,cap:op==='w'?'P':'p'});}}
    else if(u==='N'||u==='K'){for(const[df,dr]of(u==='N'?KN:KG)){const t=at(f+df,r+dr);if(t>=0&&side(b[t])!==me)add(t);}
      if(u==='K'){const c=p.c||'';const home=me==='w'?4:60,R=me==='w'?'R':'r';
        if(s===home&&!attacked(b,home,op)){
          if(c.includes(me==='w'?'K':'k')&&!b[home+1]&&!b[home+2]&&b[home+3]===R&&!attacked(b,home+1,op)&&!attacked(b,home+2,op))add(home+2,{cs:'K'});
          if(c.includes(me==='w'?'Q':'q')&&!b[home-1]&&!b[home-2]&&!b[home-3]&&b[home-4]===R&&!attacked(b,home-1,op)&&!attacked(b,home-2,op))add(home-2,{cs:'Q'});}}}
    else{const dirs=u==='R'?RD:u==='B'?BD:RD.concat(BD);
      for(const[df,dr]of dirs){let x=f+df,y=r+dr;while(x>=0&&x<8&&y>=0&&y<8){const t=y*8+x;if(b[t]){if(side(b[t])===op)add(t);break;}add(t);x+=df;y+=dr;}}}}
  return out;}
const RIGHTS={0:'Q',7:'K',4:'KQ',56:'q',63:'k',60:'kq'};
function make(p,m){const b=p.b.slice();b[m.t]=m.pr||m.pc;b[m.f]='';
  if(m.ep)b[m.t+(p.t==='w'?-8:8)]='';
  if(m.cs){const home=p.t==='w'?4:60;if(m.cs==='K'){b[home+1]=b[home+3];b[home+3]='';}else{b[home-1]=b[home-4];b[home-4]='';}}
  let c=p.c||'';for(const s of[m.f,m.t])if(RIGHTS[s])for(const ch of RIGHTS[s])c=c.replace(ch,'');
  return {b,t:p.t==='w'?'b':'w',c,ep:m.dbl?(m.f+m.t)/2:-1,ply:(p.ply|0)+1};}
const legal=(p,only)=>pseudo(p,only).filter(m=>!inCheck(make(p,m),p.t));
function status(p){const ms=legal(p);if(!ms.length)return inCheck(p)?'mate':'stale';return inCheck(p)?'check':'';}
function perft(p,d){if(d===0)return 1;const ms=legal(p);if(d===1)return ms.length;let n=0;for(const m of ms)n+=perft(make(p,m),d-1);return n;}
const mates=p=>legal(p).filter(m=>status(make(p,m))==='mate');
/* ---- #1742 pure helpers: the shortest way for one piece alone on an empty board, a hint move, the gentle bot at levels, a "good move" kind ---- */
const VAL={p:1,n:3,b:3,r:5,q:9,k:0,'':0};
/* a lone piece collects every target square by LANDING on it: the fewest moves (a list of squares), or null when it cannot */
function solvePath(pc,start,targets){const n=targets.length,all=(1<<n)-1;if(!n)return [];const col=side(pc);
  const key=(s,m)=>s*256+m,seen=new Set([key(start,0)]);let fr=[{s:start,m:0,path:[]}];
  while(fr.length){const nx=[];for(const x of fr){const b=Array(64).fill('');b[x.s]=pc;
    for(const mv of pseudo({b,t:col,c:'',ep:-1})){let m=x.m;const i=targets.indexOf(mv.t);if(i>=0)m|=1<<i;const k=key(mv.t,m);if(seen.has(k))continue;seen.add(k);
      const path=x.path.concat(mv.t);if(m===all)return path;nx.push({s:mv.t,m,path});}}fr=nx;}
  return null;}
const minMoves=(pc,start,targets)=>{const r=solvePath(pc,start,targets);return r?r.length:-1;};
/* how good is a move (a number): mate, a capture that does not lose the piece, a check, castling, bringing a knight or bishop out, the centre */
function moveScore(p,m){const a=make(p,m),u=m.pc.toLowerCase(),me=p.t,op=me==='w'?'b':'w';let s=0;const st=status(a);
  if(st==='mate')return 1000;if(st==='stale')return -50;
  const hang=attacked(a.b,m.t,op)&&!attacked(a.b,m.t,me);   /* the piece lands where it can be taken and nothing guards it */
  const cv=VAL[(m.cap||'').toLowerCase()];
  if(m.cap)s+=cv*10-(attacked(a.b,m.t,op)?VAL[u]*10:0)+1;
  if(hang&&!m.cap)s-=VAL[u]*10+1;
  if(st==='check')s+=3;if(m.pr)s+=80;if(m.cs)s+=6;
  if((u==='n'||u==='b')&&(m.f>>3)===(me==='w'?0:7)&&(p.ply|0)<16)s+=3;
  if(u==='p'&&m.dbl&&((m.f&7)===3||(m.f&7)===4)&&(p.ply|0)<6)s+=4;
  return s;}
const queenOnly=ms=>ms.filter(m=>!m.pr||m.pr.toUpperCase()==='Q');
/* the friend's hint: the best move by moveScore (first one wins a tie). It is a move to POINT at; nothing is played with it. */
function suggest(p){const ms=queenOnly(legal(p));if(!ms.length)return null;let best=ms[0],bs=-1e9;for(const m of ms){const s=moveScore(p,m);if(s>bs){bs=s;best=m;}}return best;}
/* the gentle bot: 1 = random, takes when it can; 2 = takes what is free, avoids hanging a piece; 3 = also mates, develops, castles */
function botPick(p,lvl=1,rnd=Math.random){const all=legal(p),ms=queenOnly(all);if(!ms.length)return null;const pk=a=>a[Math.floor(rnd()*a.length)];
  const fix=m=>{if(!m.pr)return m;return Object.assign({},m,{pr:m.pc==='p'?'q':'Q'});};
  if(lvl<=1){const caps=ms.filter(m=>m.cap);return fix(pk(caps.length?caps:ms));}
  if(lvl>=4)return fix(searchPick(p,Math.min(2,lvl-4),()=>rnd()*.5));
  const sc=ms.map(m=>[m,moveScore(p,m)]);const top=Math.max(...sc.map(x=>x[1]));
  const slack=lvl===2?4:1;const pool=sc.filter(x=>x[1]>=top-slack).map(x=>x[0]);return fix(pk(pool));}
/* the kind of a good move, for one positive line from the friend ('' = nothing special) */
function goodKind(p,m){const a=make(p,m),st=status(a);if(st==='mate')return 'mate';if(m.cs)return 'castle';
  if(m.cap&&moveScore(p,m)>0)return 'cap';if(st==='check')return 'check';
  const u=m.pc.toLowerCase();if((u==='n'||u==='b')&&(m.f>>3)===(p.t==='w'?0:7)&&(p.ply|0)<16)return 'dev';
  if(u==='p'&&m.dbl&&((m.f&7)===3||(m.f&7)===4)&&(p.ply|0)<6)return 'center';return '';}
/* ---- #1748 tactics: the rules engine judges a puzzle. Material (white minus black, coins) after a 5-ply search (the root move + TDEPTH=4) plus captures only; a mate counts +-100 ---- */
const mat=b=>{let s=0;for(const x of b)if(x)s+=isW(x)?VAL[x.toLowerCase()]:-VAL[x.toLowerCase()];return s;};
/* #6726 two players at the move limit: the side ahead by at least a rook's worth ('w'/'b') wins on points; '' = even */
const duoLead=b=>{const m=mat(b);return m>=VAL.r?'w':m<=-VAL.r?'b':'';};
function qs(p,al=-1e9,be=1e9){const sp=mat(p.b);const w=p.t==='w';if(w){if(sp>=be)return sp;if(sp>al)al=sp;}else{if(sp<=al)return sp;if(sp<be)be=sp;}let best=sp;
  const caps=legal(p).filter(m=>m.cap).sort((x,y)=>VAL[y.cap.toLowerCase()]-VAL[x.cap.toLowerCase()]);
  for(const m of caps){const v=qs(make(p,m),al,be);if(w){if(v>best)best=v;if(best>al)al=best;}else{if(v<best)best=v;if(best<be)be=best;}if(al>=be)break;}return best;}
/* alpha-beta, captures first; d plies, then captures only. Mate is +-100 (a slightly smaller number the later it comes is not needed here) */
function tsearch(p,d,al=-1e9,be=1e9){const ms=legal(p);if(!ms.length)return inCheck(p)?(p.t==='w'?-100:100):0;if(d===0)return qs(p,al,be);const w=p.t==='w';let best=w?-1e9:1e9;
  ms.sort((x,y)=>VAL[(y.cap||'').toLowerCase()]-VAL[(x.cap||'').toLowerCase()]);
  for(const m of ms){const v=tsearch(make(p,m),d-1,al,be);if(w){if(v>best)best=v;if(best>al)al=best;}else{if(v<best)best=v;if(best<be)be=best;}if(al>=be)break;}return best;}
const TC=new Map(),TDEPTH=4;
/* white to move: every legal move (queen promotions only) with its score; good = the moves that win what the best one wins (or at least a piece = 3 coins),
   so a different winning move is accepted too. base = the material now. */
function tactGood(p){const k=toFEN(p);if(TC.has(k))return TC.get(k);const sc=legal(p).filter(m=>!m.pr||m.pr==='Q').map(m=>({m,v:tsearch(make(p,m),TDEPTH)}));const base=mat(p.b),best=Math.max(...sc.map(x=>x.v));
  const th=best>base?Math.min(best,base+3):best;let good=sc.filter(x=>x.v>=th);
  const now=good.filter(x=>qs(make(p,x.m))>=th);if(now.length)good=now;   /* a capture that wins at once beats waiting moves that win later */
  const r={base,best,gain:best-base,good:good.map(x=>x.m),scores:sc};TC.set(k,r);return r;}
/* ---- #1749 endgames: "can white force the goal within n of its moves?" (goal 'mate', or 'queen' = a promotion whose queen is not lost at once) and the defending bot ---- */
const goalMet=(p,m,a,goal)=>goal==='mate'?status(a)==='mate':(m.pr==='Q'&&!(attacked(a.b,m.t,'b')&&!attacked(a.b,m.t,'w')));
const WC=new Map();
function winMoves(p,n,goal){const key=toFEN(p)+goal+n;if(WC.has(key))return WC.get(key);if(WC.size>150000)WC.clear();const out=[];for(const m of legal(p)){if(m.pr&&m.pr!=='Q')continue;const a=make(p,m);if(goalMet(p,m,a,goal)){out.push(m);continue;}
  if(n>1){const bl=legal(a);if(bl.length&&bl.every(r=>winMoves(make(a,r),n-1,goal).length))out.push(m);}}WC.set(key,out);return out;}
const wins=(p,n,goal)=>winMoves(p,n,goal).length>0;
/* the fewest white moves that force the goal (up to max), or 0 when it cannot be forced that fast */
const winIn=(p,max,goal)=>{for(let k=1;k<=max;k++)if(wins(p,k,goal))return k;return 0;};
/* the defender (black): the reply that keeps the win furthest away (looks max moves ahead); among equal replies it takes a free piece, then stays near the centre of the board; never stalemates itself by choice (it has no choice then) */
function defend(p,goal='mate',max=3,rnd=Math.random){const ms=legal(p).filter(m=>!m.pr||m.pr==='q');if(!ms.length)return null;
  const centre=s=>{const f=s&7,r=s>>3;return -(Math.abs(f-3.5)+Math.abs(r-3.5));};
  let best=null,bs=-1e9;for(const m of ms){const a=make(p,m);const k=winIn(a,max,goal);const v=(k?k:max+1)*1000+(m.cap?VAL[m.cap.toLowerCase()]*10:0)+centre(m.t)*2+rnd();if(v>bs){bs=v;best=m;}}
  return best&&best.pr?Object.assign({},best,{pr:'q'}):best;}
/* ---- #1750 the friend at 6 levels: 1-3 = the gentle bot above; 4 sees the captures that answer its move, 5 also looks one of the kid's replies ahead, 6 two (material + captures, a mate counts +-100),
   moveScore breaks a tie, a tiny random keeps the games different ---- */
const BOT_MAX=6;
/* #2686 K1: a game against the friend ends as a friendly draw after 20 moves each (#3698: 30 was still too long; children left long games midway) */
const GAME_MAX_PLY=40,PRAC_MAX_PLY=200;
function searchPick(p,d,rnd){const ms=queenOnly(legal(p));if(!ms.length)return null;const w=p.t==='w';let best=null,bs=-1e9;
  for(const m of ms){const a=make(p,m),st=status(a);const v=st==='mate'?(w?100:-100):st==='stale'?0:tsearch(a,d);const sc=(w?v:-v)*100+moveScore(p,m)+rnd();if(sc>bs){bs=sc;best=m;}}
  return best;}
/* the level after a game: up after 2 wins at this level, down after 2 losses at this level (#2686: the kids gave up, so the friend eases off sooner) (a draw changes nothing); the counts start again at every change */
function levelAfter(z,res){let gl=Math.max(1,Math.min(BOT_MAX,(z&&z.gl)|0||1)),gw=(z&&z.gw)|0,gls=(z&&z.gls)|0;
  if(res==='win'){gw++;if(gw>=2){if(gl<BOT_MAX)gl++;gw=0;gls=0;}}
  else if(res==='lose'){gls++;if(gls>=2){if(gl>1)gl--;gw=0;gls=0;}}
  return {gl,gw,gls};}
/* after a game: the kid's best move (one good moment, always one when he moved) and one "next time try ..." (the move where the friend's hint was much better) */
function gameReview(rec){let best=null,bs=-1e9,next=null,gap=4;
  for(const r of rec){const sc=moveScore(r.p,r.m);if(sc>bs){bs=sc;best=r;}
    const s=suggest(r.p);if(!s)continue;const g=moveScore(r.p,s)-sc;if(g>gap){gap=g;next={r,better:s};}}
  let tip='dev';if(next){const p=next.r.p,m=next.r.m,a=make(p,m),op=p.t==='w'?'b':'w';
    if(status(make(p,next.better))==='mate')tip='mate';else if(!m.cap&&attacked(a.b,m.t,op)&&!attacked(a.b,m.t,p.t))tip='guard';else if(next.better.cap)tip='cap';else tip='dev';}
  return {best,next,tip};}
/* #2390 compare two boards that differ by one piece; replay one teachable position (the start of the move a game review would improve) */
const diffSquares=(x,y)=>{const o=[];for(let i=0;i<64;i++)if((x.b[i]||'')!==(y.b[i]||''))o.push(i);return o;};
const COMPARE=[{a:'r3k3/ppp2ppp/8/8/8/2N2N2/PPP2PPP/R3K3 w - -',b:'r3k3/ppp2ppp/8/8/8/2N5/PPP2PPP/R3K3 w - -',sq:'f3'},
  {a:'4k3/8/8/3q4/8/8/3R4/4K3 w - -',b:'4k3/8/8/3r4/8/8/3R4/4K3 w - -',sq:'d5'},
  {a:'4k3/pppp4/8/8/8/8/PPPP4/4K3 w - -',b:'4k3/pp1p4/8/8/8/8/PPPP4/4K3 w - -',sq:'c7'}];
const teachOf=rv=>rv&&rv.next?{fen:toFEN(rv.next.r.p),f:rv.next.better.f,t:rv.next.better.t}:null;
const START='rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq -';
/* hand-made mate-in-one puzzles (white to move), easy -> harder; verified by the tests */
const PUZ=['6k1/5ppp/8/8/8/8/8/R5K1 w - -','6k1/5ppp/8/8/8/8/5PPP/3Q2K1 w - -','3k4/8/3K4/8/8/8/8/7R w - -','k7/7R/8/8/8/8/8/6RK w - -',
  '4k3/8/4K3/8/8/8/8/7Q w - -','k7/8/1K6/8/8/8/7Q/8 w - -','6rk/6pp/8/6N1/8/8/8/6K1 w - -','7k/8/6K1/8/8/8/8/1Q6 w - -'];
/* #3195 rescue: white to move, one white piece can be taken (a pawn, a bishop, a knight); every position has several rescues and several moves that do not rescue */
const RESCUE=['4k3/8/8/8/4p3/3N4/8/4K3 w - -','4k3/8/8/2b5/8/8/5Q2/4K3 w - -','7k/8/8/8/8/2n5/4R3/4K3 w - -'];
/* #2382 small practice positions (white to move), by endgame chapter: king+pawn vs king, rook vs pawn, an extra queen. A test loads every one. */
const ENDG_IDS=['chess-backrank','chess-qmate','chess-ladder','chess-rmate','chess-pawn','chess-stale'];
const PRACTICE=[
  {ch:'chess-pawn',fen:'8/8/8/8/4k3/8/4P3/4K3 w - -'},{ch:'chess-pawn',fen:'8/8/4k3/8/3K4/3P4/8/8 w - -'},
  {ch:'chess-rmate',fen:'8/8/8/4k3/8/8/8/R3K3 w - -'},{ch:'chess-rmate',fen:'8/8/8/8/8/2k5/2p5/R3K3 w - -'},
  {ch:'chess-qmate',fen:'8/8/8/4k3/8/8/8/3QK3 w - -'},{ch:'chess-qmate',fen:'4k3/5ppp/8/8/8/8/5PPP/3QK3 w - -'},
  {ch:'chess-ladder',fen:'7k/8/8/8/8/8/1R6/R5K1 w - -'},{ch:'chess-stale',fen:'8/8/8/8/8/1k6/p7/2Q1K3 w - -'}];
/* the position for a chapter (an unknown chapter: any position of the bank) */
function practicePick(ch,rnd=Math.random){const a=PRACTICE.filter(z=>z.ch===ch),l=a.length?a:PRACTICE;return l[Math.floor(rnd()*l.length)];}
/* #2382 a game in progress: a save is the FEN and the move count and nothing else */
const toSave=p=>({fen:toFEN(p),n:p.ply|0});
function loadSave(rs){if(!rs||typeof rs.fen!=='string'||!Number.isInteger(rs.n)||rs.n<0||rs.n>400)return null;try{const p=fromFEN(rs.fen);if(p.b.filter(x=>x==='K').length!==1||p.b.filter(x=>x==='k').length!==1||toFEN(p)!==rs.fen.trim())return null;p.ply=rs.n;return p;}catch(e){return null;}}
/* ---- #2381 "is my piece safe?": a piece is in danger when the other side can take it for free, or with a cheaper piece than itself ---- */
const lowest=(b,s,by)=>{let m=1e9;for(let t=0;t<64;t++){const x=b[t];if(!x||side(x)!==by)continue;if(attacked(b.map((y,i)=>y&&side(y)===by&&i!==t?'':y),s,by))m=Math.min(m,x.toLowerCase()==='k'?100:VAL[x.toLowerCase()]);}return m;};
const threatened=(p,c)=>{const op=c==='w'?'b':'w',out=[];for(let s=0;s<64;s++){const x=p.b[s];if(!x||side(x)!==c||x.toLowerCase()==='k'||!attacked(p.b,s,op))continue;
  if(!attacked(p.b,s,c)||lowest(p.b,s,op)<VAL[x.toLowerCase()])out.push(s);}return out;};
const safeMoves=p=>legal(p).filter(m=>!threatened(make(p,m),p.t).length).sort((a,b)=>moveScore(p,b)-moveScore(p,a));
/* the hint ladder (a button only): 1 the piece in danger is marked, 2 two safe moves (never in duo mode), 3 an explanation AFTER the kid moved */
function safeHint(p,rung,mode='bot'){if(rung===1)return {rung,sqs:threatened(p,p.t)};if(rung===2)return mode==='duo'?null:{rung,moves:safeMoves(p).slice(0,2)};return rung===3?{rung,explain:true}:null;}
/* #2463 the map moves on after a few honest tries: FAIL_MAX weak finishes (under 2 stars) of one lesson put it aside for that day (profile pf.fl = tries, pf.sk = the day), the map offers the next lesson, and on a later day the lesson is back with fresh tries */
const FAIL_MAX=3;
const easedOn=(pf,id,day)=>!!(pf.sk&&pf.sk[id]===day);
function tryNote(pf,id,st,day){const fl=pf.fl||(pf.fl={}),sk=pf.sk||(pf.sk={}),R=id==='chess-rmate';if(R&&leadsTo(pf))pf.rms=1;/* #6724 earned is kept before the counts reset */
  if(sk[id]&&sk[id]!==day){delete sk[id];fl[id]=0;}
  if(st>=2){fl[id]=0;return;}if(sk[id]===day)return;fl[id]=(fl[id]|0)+1;if(R&&leadsTo(pf))pf.rms=1;if(fl[id]>=FAIL_MAX){sk[id]=day;fl[id]=0;}}
/* #3128 two weak finishes of the rook mate lead to the small step before it; #6724 once earned it stays, also when the rook mate itself is passed, until the small step is finished (pf.rms, not pf.rs: that is the saved friend game; pf.sk = a profile already put aside) */
const leadsTo=pf=>pf.rms||((pf.fl||{})['chess-rmate']|0)>=2||(pf.sk||{})['chess-rmate']?'chess-rstep':null;
const ENG={FAIL_MAX,easedOn,tryNote,leadsTo,ENDG_IDS,PRACTICE,practicePick,toSave,loadSave,fromFEN,toFEN,attacked,inCheck,pseudo,legal,make,status,perft,mates,sqName,sqOf,START,PUZ,RESCUE,solvePath,minMoves,moveScore,suggest,botPick,goodKind,mat,duoLead,tactGood,wins,winMoves,winIn,defend,BOT_MAX,levelAfter,gameReview,threatened,safeMoves,safeHint,diffSquares,COMPARE,teachOf};
if(typeof module!=='undefined'&&module.exports){module.exports=ENG;}
if(typeof window==='undefined')return;
window.CHESS={ENG};
const O=window.OREN,T=window.TAL;if(!O||!T)return;
const {h,$,pick,shuffle,ICON}=O;const sfx=O.sfx,D=O.D;

/* ---------- original piece art (simple shapes) ---------- */
const SHAPE={
  P:'<circle cx="50" cy="30" r="13"/><path d="M38 45 H62 L68 77 H32 Z"/><rect x="24" y="76" width="52" height="12" rx="4"/>',
  R:'<path d="M24 88 H76 V77 H69 L65 44 H72 V20 H62 V29 H55 V20 H45 V29 H38 V20 H28 V44 H35 L31 77 H24 Z"/>',
  B:'<circle cx="50" cy="15" r="6"/><path d="M50 23 C30 38 32 60 39 70 H61 C68 60 70 38 50 23 Z"/><path class="dt" d="M57 37 L45 52" fill="none"/><rect x="34" y="70" width="32" height="7" rx="2"/><rect x="24" y="77" width="52" height="11" rx="4"/>',
  N:'<path d="M30 88 H74 C74 66 72 48 64 37 C59 28 52 22 45 19 L44 10 L37 19 C29 25 21 37 19 47 C17 54 22 59 29 56 L39 50 C41 57 34 65 30 74 Z"/><circle class="dt" cx="40" cy="31" r="3"/><rect x="24" y="78" width="56" height="10" rx="4"/>',
  Q:'<path d="M26 75 L19 33 L32 57 L35 25 L44 54 L50 19 L56 54 L65 25 L68 57 L81 33 L74 75 Z"/><circle cx="19" cy="31" r="5"/><circle cx="35" cy="23" r="5"/><circle cx="50" cy="16" r="5"/><circle cx="65" cy="23" r="5"/><circle cx="81" cy="31" r="5"/><rect x="22" y="75" width="56" height="13" rx="4"/>',
  K:'<path d="M46 8 H54 V17 H63 V25 H54 V33 H46 V25 H37 V17 H46 Z"/><path d="M28 75 C17 58 22 39 37 41 C44 42 48 47 50 53 C52 47 56 42 63 41 C78 39 83 58 72 75 Z"/><path d="M44 47 C44 38 56 38 56 47" /><rect x="24" y="75" width="52" height="13" rx="4"/>'};
const piece=pc=>{const w=isW(pc),u=pc.toUpperCase();return `<svg class="czp ${w?'w':'b'}" viewBox="0 0 100 100" aria-hidden="true"><g fill="${w?'#fff8ea':'#2f3640'}" stroke="${w?'#2b2b2b':'#0f1416'}" stroke-width="4" stroke-linejoin="round">${SHAPE[u].replace(/class="dt"/g,`stroke="${w?'#2b2b2b':'#c9d1d9'}" fill="${w?'#2b2b2b':'#c9d1d9'}"`)}</g></svg>`;};
/* names: [indefinite, definite, feminine] */
const NM={K:['מֶלֶךְ','הַמֶּלֶךְ',0],Q:['מַלְכָּה','הַמַּלְכָּה',1],R:['צְרִיחַ','הַצְּרִיחַ',0],B:['רָץ','הָרָץ',0],N:['פָּרָשׁ','הַפָּרָשׁ',0],P:['רַגְלִי','הָרַגְלִי',0]};
const COL={w:[['לָבָן','לְבָנָה'],['הַלָּבָן','הַלְּבָנָה']],b:[['שָׁחֹר','שְׁחֹרָה'],['הַשָּׁחֹר','הַשְּׁחֹרָה']]};
const ORDER=['R','B','Q','K','N','P'];
const RULE={R:'הַצְּרִיחַ הוֹלֵךְ יָשָׁר: קָדִימָה, אָחוֹרָה וְלַצְּדָדִים, כַּמָּה מִשְׁבָּצוֹת שֶׁהוּא רוֹצֶה.',
  B:'הָרָץ הוֹלֵךְ בַּאֲלַכְסוֹן, כַּמָּה מִשְׁבָּצוֹת שֶׁהוּא רוֹצֶה. הוּא תָּמִיד נִשְׁאָר עַל אוֹתוֹ צֶבַע.',
  Q:'הַמַּלְכָּה הֲכִי חֲזָקָה! הִיא הוֹלֶכֶת יָשָׁר וְגַם בַּאֲלַכְסוֹן, כַּמָּה מִשְׁבָּצוֹת שֶׁהִיא רוֹצָה.',
  K:'הַמֶּלֶךְ הוֹלֵךְ רַק מִשְׁבֶּצֶת אַחַת, לְכָל כִּוּוּן. צָרִיךְ לִשְׁמֹר עָלָיו!',
  N:'הַפָּרָשׁ קוֹפֵץ: שְׁתַּיִם יָשָׁר וְאַחַת הַצִּדָּה, כְּמוֹ הָאוֹת ר. הוּא יָכוֹל לִקְפֹּץ מֵעַל כֵּלִים.',
  P:'הָרַגְלִי הוֹלֵךְ קָדִימָה מִשְׁבֶּצֶת אַחַת. בַּצַּעַד הָרִאשׁוֹן שֶׁלּוֹ מֻתָּר לוֹ שְׁתַּיִם. הוּא אוֹכֵל בַּאֲלַכְסוֹן, קָדִימָה.'};

/* ---------- the board ---------- */
function boardEl(onTap){const el=h('div','czb');for(let row=0;row<8;row++)for(let col=0;col<8;col++){const s=(7-row)*8+col;const c=h('div','cq '+((row+col)%2?'dk':'lt'));c.dataset.s=s;el.appendChild(c);}
  el.onclick=e=>{const c=e.target.closest('.cq');if(c&&onTap)onTap(+c.dataset.s,c);};return el;}
/* mk: {dots:Set, caps:Set, good:Set, sel, chk, last:[from,to], hint} */
function paint(el,b,mk={}){el.querySelectorAll('.cq').forEach(c=>{const s=+c.dataset.s,pc=b[s];
  c.className='cq '+(c.classList.contains('dk')?'dk':'lt')+(mk.sel===s?' sel':'')+(mk.chk===s?' chk':'')+(mk.last&&mk.last.includes(s)?' last':'')+(mk.good&&mk.good.has(s)?' good':'')+(mk.hint===s?' hint':'');
  c.innerHTML=(pc?piece(pc):'')+((mk.dots&&mk.dots.has(s))?`<i class="${pc?'ring':'dot'}"></i>`:'');});}
const flashSq=(el,s,cls='bad')=>{const c=el.querySelector(`.cq[data-s="${s}"]`);if(!c)return;c.classList.remove(cls);void c.offsetWidth;c.classList.add(cls);setTimeout(()=>c.classList.remove(cls),D(600));};
/* A revealed answer can be tapped while the lesson's existing advance timer runs. */
function pressAnswer(el){sfx.pop(1);el.classList.remove('cz-answer-press');void el.offsetWidth;el.classList.add('cz-answer-press');}
function revealBoard(el,b,marks){paint(el,b,marks);
  el.onclick=e=>{const c=e.target.closest('.cq.good');if(c)pressAnswer(c);};}
const say=t=>{O.sayNow=T.spk?T.spk(t):t;};

/* ---------- state ---------- */
const ST=()=>{const s=T.S();s.cz=s.cz||{mv:0,mate:1};return s.cz;};
const stars=id=>((T.S().tl[id]||{}).s|0);

/* ---------- #1742 the friend is the coach: every lesson opens with his tiny story (his bubble and his voice), then "עַכְשָׁו אַתָּה!" ---------- */
const COACH={
  board:'הַלּוּחַ הוּא כְּמוֹ עִיר קְטַנָּה, עִם שׁוּרוֹת וְעַמּוּדִים. הַמִּשְׁבָּצוֹת בְּהִירוֹת וְכֵהוֹת, וְכָל כְּלִי גָּר בְּמִשְׁבֶּצֶת.',
  R:'הַצְּרִיחַ הוֹלֵךְ רַק יָשָׁר, כְּמוֹ רַכֶּבֶת עַל מְסִלָּה.',
  B:'הָרָץ מַחֲלִיק בַּאֲלַכְסוֹן, כְּמוֹ עַל מַגְלֵשָׁה, וְתָמִיד נִשְׁאָר עַל אוֹתוֹ צֶבַע.',
  Q:'הַמַּלְכָּה הִיא הַכִּי חֲזָקָה: הִיא הוֹלֶכֶת כְּמוֹ צְרִיחַ וְגַם כְּמוֹ רָץ!',
  K:'הַמֶּלֶךְ חָשׁוּב מְאֹד, אֲבָל הוּא קְצָת עָצֵל: הוּא זָז רַק צַעַד אֶחָד.',
  N:'הַפָּרָשׁ קוֹפֵץ כְּמוֹ סוּס, וְהוּא יָכוֹל לִקְפֹּץ מֵעַל כֵּלִים!',
  P:'הָרַגְלִי הוֹלֵךְ קָדִימָה, צַעַד קָטָן אַחַר צַעַד.',
  mini:'בּוֹא נְשַׂחֵק! נֶאֱסֹף אֶת הַכּוֹכָבִים בְּכַמָּה שֶׁפָּחוֹת מַהֲלָכִים.',
  capture:'כְּלִי יָכוֹל לֶאֱכֹל כְּלִי שֶׁל הַצַּד הַשֵּׁנִי, אִם הוּא מַגִּיעַ אֵלָיו. הֲכִי טוֹב לֶאֱכֹל כְּלִי שֶׁאַף אֶחָד לֹא שׁוֹמֵר עָלָיו.',
  check:'כְּשֶׁמְּאַיְּמִים עַל הַמֶּלֶךְ, אוֹמְרִים שַׁח. צָרִיךְ לְהַצִּיל אוֹתוֹ!',
  mate:'כְּשֶׁהַמֶּלֶךְ בְּשַׁח וְאֵין לוֹ לְאָן לִבְרֹחַ, זֶה מָט, וְהַמִּשְׂחָק נִגְמַר.',
  open:'בִּתְחִלַּת הַמִּשְׂחָק: שׁוֹלְטִים בָּאֶמְצַע, מוֹצִיאִים פָּרָשִׁים וְרָצִים, וְעוֹשִׂים צְרִיחָה.',
  game:'עַכְשָׁו מְשַׂחֲקִים בֶּאֱמֶת! אֲנִי כָּאן אִם תִּרְצֶה רֶמֶז.'};
const NOW='עַכְשָׁו אַתָּה!';
/* the friend says a line in his bubble and voice; with no friend on the screen it is only spoken as the screen's line */
const coachSay=t=>{const F=window.FRIEND;let ok=false;try{ok=!!(F&&F.hint&&F.hint(t));}catch(e){}if(!ok)say(t);return t;};
const COACHED=[];   /* the lines the coach said on this page (the tests read it) */
const coach=t=>{COACHED.push(t);if(COACHED.length>40)COACHED.shift();return coachSay(t);};
/* #1742 the coach shows it on the board: the squares light up one after the other, then he says "עַכְשָׁו אַתָּה!" (every lesson, the game too) */
const SHOW={n:0,shown:0,said:false,hold:0,quiet:false,id:0};
/* #1765 the screen's auto-read (#398) must not cut the coach's story: while he talks the auto-read is held (__autoSaid in the future); the hold ends with the show, or on a tap (then the show ends quietly, no "now you") */
function holdAuto(ms,wrap){const id=++SHOW.id;SHOW.quiet=false;SHOW.hold=Date.now()+ms;window.__autoSaid=SHOW.hold;
  const rel=()=>{if(SHOW.id===id&&SHOW.hold){SHOW.hold=0;window.__autoSaid=Date.now();}};
  SHOW.release=rel;T.stay(wrap,rel,ms);
  if(wrap)wrap.addEventListener('pointerdown',()=>{if(SHOW.hold){SHOW.quiet=true;rel();}},{once:true});}
function litShow(el,sqs,then){SHOW.n=sqs.length;SHOW.shown=0;SHOW.said=false;let k=0;const id=SHOW.id;
  const last=()=>{SHOW.said=true;if(SHOW.id!==id||SHOW.quiet){if(then)then();return;}if(SHOW.release)SHOW.release();coachSay(NOW);if(then)then();setTimeout(()=>el.querySelectorAll('.cq.lit').forEach(c=>c.classList.remove('lit')),D(1200));};
  const step=()=>{if(SHOW.quiet||SHOW.id!==id)return;if(k>=sqs.length)return last();const c=el.querySelector(`.cq[data-s="${sqs[k++]}"]`);if(c)c.classList.add('lit');SHOW.shown=k;T.stay(el,step,D(450));};
  T.stay(el,step,D(600));}

/* ---------- a short lesson = a few tasks; each task calls done(errors) once ---------- */
let CUR=null,LIVE=null;
/* #6724 a rook-mate run left after the third help step is one weak try: the step is noted in the save (czl = the day; a field of this device only: a family sync neither drops it nor lets another device count it), and counted once that run is gone (another screen, another run, a reload) */
function flushLeft(){const s=T.S(),sc=$('#sTal');if(!s.czl||(LIVE&&LIVE.isConnected&&sc&&!sc.hidden))return;tryNote(ST(),'chess-rmate',1,s.czl);delete s.czl;LIVE=null;O.persist();}
function lesson(id,title,tasks,back,opts={}){let i=0,err=0,gems=0;EVM.md='lesson';EVM.ls=id;O.setScreen('sTal','valley',back);const s=$('#sTal');s.innerHTML='';flushLeft();const wrap=h('div','tq cz');s.appendChild(wrap);LIVE=id==='chess-rmate'?wrap:null;if(opts.coach)coach(opts.coach);
  const show=()=>{T.hudT(title,T.progressBar(i,tasks.length));wrap.innerHTML='';EVM.po='';EVM.t0=Date.now();CUR=tasks[i](wrap,done);};
  function done(e,el){err+=e;if(e>0)ev('cwrong',{q:i,n:e});const g=e?(e>=2?0:1):2;if(g){gems+=g;O.addGems(g,el||wrap);O.floatText(el||wrap,'+'+g);}
    const result=i===tasks.length-1?settle():null;
    T.stay(wrap,()=>{i++;if(result){CUR=null;result();}else show();},D(e>=2?2200:1400));}
  function settle(){const n=tasks.length;const st=err<=Math.max(1,n*.1)?3:err<=Math.max(3,n*.3)?2:1;const bonus=5+st*2;O.addGems(bonus);
    const was=fin0(id);let sub=opts.onEnd?opts.onEnd(st)||'':'';T.record(id,st);if(id==='chess-rmate')delete T.S().czl;if(id!=='chess-moves'&&ACTS.some(a=>a.id===id&&!a.long)){tryNote(ST(),id,st,O.today());O.persist();}
    if(!was&&STICK[id]&&fin0(id)){const sl=stickLine(id);sub=sub?sub+' '+sl:sl;}   /* #1750 a new sticker the first time a chapter is done */
    return ()=>T.result({title:opts.done||'כָּל הַכָּבוֹד!',sub,stars:st,gems:gems+bonus,back,again:opts.again});}
  window.__quiz={get ans(){return CUR&&CUR.ans?CUR.ans():undefined;},get i(){return i;},get wrap(){return wrap;}};
  show();if(opts.coach){if(CUR&&CUR.el&&CUR.lit&&CUR.lit.length){holdAuto(8000+CUR.lit.length*D(450)+D(1200),wrap);litShow(CUR.el,CUR.lit);}else{holdAuto(8000,wrap);SHOW.n=0;SHOW.said=true;coachSay(NOW);}}}
const prompt=(wrap,html,sub)=>{const c=h('div','prq tqc czq',`<div class="qq">${html}</div>${sub?`<div class="czsub">${sub}</div>`:''}`);wrap.appendChild(c);say(html+(sub?' '+sub:''));return c;};
const note=(wrap)=>{const n=h('div','lcap czmsg','');wrap.appendChild(n);return n;};
/* multiple choice (same look as the game's quizzes; .chs children so the shared test loop can answer) */
/* #54 hp = {clue, explain} for the one help button (#1561 ladder: 1 clue, 2 one wrong option goes away, 3 a similar one, 4 the answer); after(card,quiet) */
function choiceTask(pr,opts,ans,after,hp={}){return (wrap,done)=>{let tries=0,lock=false;const card=h('div','prq tqc',pr);wrap.appendChild(card);say(T.plainHe(pr));if(T.rdQ)T.rdQ({pr},card);
  const row=h('div','chs');
  const reveal=quiet=>{if(lock)return;lock=true;const answer=row.children[ans];answer.classList.add('show');
    answer.onclick=()=>pressAnswer(answer);if(after)after(card,quiet);done(2,null);};
  opts.forEach((op,k)=>{const b=h('button','chb tx',op);b.onclick=()=>{if(lock||b.disabled)return;
    if(k===ans){lock=true;b.classList.add('ok');sfx.ok(tries);if(after)after(card);done(Math.max(tries,HB&&HB.step?1:0),b);return;}
    tries++;b.disabled=true;b.classList.add('bad');sfx.no();if(tries>=2||opts.length<=2){if(tries>=2&&HB&&HB.el.isConnected)return HB.step>=2?HB.answer():HB.tap();/* #1734, #2464 one rung per miss */reveal();}};row.appendChild(b);});
  wrap.appendChild(row);
  unfit(wrap);const HB=window.HELP&&HELP.mc?HELP.mc(wrap,{steps:3,onStep:chessStep,row,ans,clue:hp.clue||(()=>LOOK_Q),explain:hp.explain,reveal:()=>reveal(true)}):null;
  return {ans:()=>ans,solve:()=>row.children[ans].click()};};}

/* #1561 the help ladder on a board: 1-2 the generic hints, 3 o.clue() marks the moving piece (never a target square) and returns the text
   (o.sim: a similar one solved together instead, under that header), 4 answer() shows the move and ends the task */
let HAUTO=0;/* #2464 the help ladder of every chess lesson, 3 taps: 1 what to look at, 2 the idea, 3 the exact move (last, once). Each tap is recorded by id only (l, i, a/u) */
const LOOK_Q='קְרָא שׁוּב אֶת הַשְּׁאֵלָה לְאַט, וְהַבֵּט הֵיטֵב בַּמָּסָךְ.';/* a screen with no board (the reviewer, #2464) */
const LOOK_BOARD='תִּסְתַּכֵּל עַל כָּל הַלּוּחַ לְאַט. אֵילוּ כֵּלִים קְרוֹבִים זֶה לָזֶה?';
const chessStep=(n,auto)=>{if(n===3&&EVM.ls==='chess-rmate'&&LIVE&&LIVE.isConnected){T.S().czl=O.today();O.persist();}ev('chint',{hk:n===1?'l':n===2?'i':(auto&&HAUTO?'u':'a'),n,sec:evSec(),po:EVM.po});queueMicrotask(()=>{fitBoard();window.FRIEND&&FRIEND.clearHelp();});/* the step's text is on the page by then */};
/* #6740 after a help step the whole board and the help text are on screen below the top bar: the board gets smaller when they do not fit, then the screen
   scrolls just enough. The text is the box under the board, or the friend's bubble (fixed: where it lies over the board's columns, the room ends at its top).
   A short window is scaled as a whole (fitshort), so nothing is done there. Sizes are layout sizes (offsetTop): a running animation does not count. */
const FIT_GAP=6,FIT_MIN=180;
function fitBoard(){const sc=$('#screens'),help=$('#sTal .helpq');if(!sc||!help||document.documentElement.classList.contains('fitshort'))return;
  const boards=[...help.closest('.cz').querySelectorAll('.czb:not(.mini)')];if(!boards.length)return;
  const y=e=>{let t=0;for(;e&&e!==sc;e=e.offsetParent)t+=e.offsetTop;return t;};
  const wrap=help.closest('.cz'),msg=wrap.querySelector('.czmsg');let line=msg;
  if(msg)wrap.classList.add('fitline');/* #6863 the message line keeps its room while still empty: the success line then appears on screen */
  const measure=()=>{const box=help.querySelector('.helpbox'),bub=$('.frb');
    const top=Math.min(...boards.map(y),...(line?[y(line)]:[])),board=Math.max(...boards.map(b=>y(b)+b.offsetHeight));
    const bottom=box&&!box.hidden?Math.max(board,y(box)+box.offsetHeight):board;
    let room=sc.clientHeight;
    const pb=$('.pbar2');if(pb&&!pb.hidden&&pb.offsetHeight)room=Math.min(room,pb.getBoundingClientRect().top-sc.getBoundingClientRect().top);/* the try-out bar covers the bottom */
    if(bub&&!bub.hidden){const f=bub.getBoundingClientRect(),under=f.bottom-bub.offsetHeight-sc.getBoundingClientRect().top;
      if(under>=FIT_MIN+2*FIT_GAP&&/* a bubble above the board is not a floor */boards.some(b=>{const r=b.getBoundingClientRect();return f.left<r.right&&f.right>r.left;}))room=Math.min(room,under);}
    return {top,bottom,room};};
  let m=measure();const over=()=>m.bottom-m.top+2*FIT_GAP-m.room;
  const shrink=()=>{for(let k=0;k<4&&over()>0;k++){const cut=over()/new Set(boards.map(y)).size;/* two boards one above the other share the cut */
    boards.forEach(b=>{const w=Math.floor(b.clientWidth-cut),keep=w>=FIT_MIN;/* read before min-width is cleared: in a short window the CSS width is tiny, so the width is set too */
      b.style.minWidth='0';b.style.width=keep?w+'px':'';b.style.maxWidth=Math.max(FIT_MIN,w)+'px';/* the width inside the frame */});m=measure();}};
  shrink();
  if(line&&over()>0&&boards.some(b=>b.clientWidth<FIT_MIN)){line=null;wrap.classList.remove('fitline');/* a phone held sideways, where the board gets tiny and still no room: fit without the message line */
    boards.forEach(b=>{b.style.minWidth=b.style.width=b.style.maxWidth='';});m=measure();shrink();}
  const to=Math.min(Math.max(sc.scrollTop,m.bottom+FIT_GAP-m.room),m.top-FIT_GAP);
  if(to>sc.scrollHeight-sc.clientHeight){wrap.style.minHeight=Math.ceil(to+sc.clientHeight-y(wrap))+'px';wrap.dataset.fit=1;}/* a screen too short to scroll that far: make the room */
  if(to!==sc.scrollTop){sc.scrollTop=to;wrap.dataset.fit=1;}}
/* the next question starts from the top again, with its own room */
function unfit(wrap){wrap.classList.remove('fitline');if(!wrap.dataset.fit)return;delete wrap.dataset.fit;wrap.style.minHeight='';$('#screens').scrollTop=0;}
const boardHelp=(wrap,o)=>{unfit(wrap);const a=window.HELP&&HELP.button?HELP.button(wrap,{topic:'know',steps:3,replaceClue:o.sim,head2:o.sim?HELP.BT.same:HELP.BT.idea,clue:()=>o.look||LOOK_BOARD,narrow:o.clue,answer:o.answer,onStep:chessStep}):null;if(a)a.wrong=o.wrong;return a;};
/* the same piece on ANOTHER square of a small empty board, with every square it reaches */
function moveSim(u,s){const b=empty();let s2=sqOf(u==='P'?'d2':'d4');if(s2===s)s2=sqOf(u==='P'?'e2':'e5');b[s2]=u;
  const el=boardEl(null);el.classList.add('mini');paint(el,b,{sel:s2,dots:reach(b,s2)});return el.outerHTML;}
/* after a wrong try: the 2nd one offers the help by itself, the last one shows the answer */
const helpAfter=(hb,errs,max,end)=>{if(errs>=max){if(hb&&hb.el.isConnected){/* #2464 one rung per miss; the exact move only after look and idea */if(hb.step>=2){HAUTO=1;try{hb.answer();}finally{HAUTO=0;}}else hb.tap();}else end();}else if(errs===2&&hb)hb.offer();};
const helped=hb=>hb&&hb.step?1:0;
/* how each piece looks (a clue for finding it) */
const LOOKS={K:'לַמֶּלֶךְ יֵשׁ צְלָב קָטָן לְמַעְלָה.',Q:'לַמַּלְכָּה יֵשׁ כֶּתֶר עִם כַּדּוּרִים קְטַנִּים.',R:'הַצְּרִיחַ נִרְאֶה כְּמוֹ מִגְדָּל.',B:'לָרָץ יֵשׁ כּוֹבַע מְחֻדָּד.',
  N:'הַפָּרָשׁ נִרְאֶה כְּמוֹ רֹאשׁ שֶׁל סוּס.',P:'הָרַגְלִי הוּא הַכְּלִי הַקָּטָן, וְיֵשׁ הַרְבֵּה כְּמוֹתוֹ.'};

/* random helpers */
const empty=()=>Array(64).fill('');
const freeSq=(b,ok=()=>true)=>{const c=[];for(let s=0;s<64;s++)if(!b[s]&&ok(s))c.push(s);return pick(c);};
const posOf=(b,t='w')=>({b,t,c:'',ep:-1});
const reach=(b,s)=>new Set(legal(posOf(b,side(b[s])),s).map(m=>m.t));
const mid=s=>(s>>3)>0&&(s>>3)<7;   /* pawns never stand on the first or last rank */
const near=(a,b)=>Math.max(Math.abs((a&7)-(b&7)),Math.abs((a>>3)-(b>>3)));

/* ---------- 1. the board and the pieces ---------- */
const NAME_CLUE='הִסְתַּכֵּל עַל הַצּוּרָה שֶׁל הַכְּלִי. מָה יֵשׁ לוֹ לְמַעְלָה?';
function nameTask(u){const opts=shuffle([u,...shuffle(ORDER.filter(x=>x!==u)).slice(0,2)]);
  return choiceTask(`<div class="czbig">${piece(Math.random()<.5?u:u.toLowerCase())}</div><div class="qq">אֵיזֶה כְּלִי זֶה?</div>`,opts.map(x=>NM[x][0]),opts.indexOf(u),null,{clue:()=>NAME_CLUE,explain:LOOKS[u]});}
const BOARD_FINDS=['K','Q','R','B','N','P','k','q','r','n'];
const findClue=pc=>`${isW(pc)?'הַכֵּלִים הַלְּבָנִים לְמַטָּה.':'הַכֵּלִים הַשְּׁחֹרִים לְמַעְלָה.'} ${LOOKS[pc.toUpperCase()]}`;
function findTask(pc){return (wrap,done)=>{const u=pc.toUpperCase(),c=side(pc),[ind,def,fem]=NM[u];const uniq=u==='K'||u==='Q';
  const txt=uniq?`אֵיפֹה ${def} ${COL[c][1][fem]}? גַּע ${fem?'בָּהּ':'בּוֹ'}.`:`אֵיפֹה יֵשׁ ${ind} ${COL[c][0][fem]}? גַּע בּוֹ.`;
  prompt(wrap,txt);const b=fromFEN(START).b;let tries=0,lock=false;
  const end=()=>{if(lock)return;lock=true;revealBoard(el,b,{good:new Set(b.map((x,k)=>x===pc?k:-1).filter(k=>k>=0))});done(2,null);};
  const miss=s=>{tries++;sfx.no();flashSq(el,s);helpAfter(hb,tries,3,end);};
  const el=boardEl((s)=>{if(lock)return;if(b[s]===pc){lock=true;paint(el,b,{good:new Set([s])});sfx.ok(tries);done(Math.max(tries,helped(hb)),el.querySelector(`[data-s="${s}"]`));return;}miss(s);});
  paint(el,b);wrap.appendChild(el);
  const hb=boardHelp(wrap,{clue:()=>findClue(pc),
    answer:()=>{end();return `הִנֵּה ${def} ${COL[c][1][fem]}, בַּמִּשְׁבֶּצֶת הַיְּרֻקָּה. ${LOOKS[u]}`;},wrong:()=>{if(!lock)miss(b.findIndex(x=>x!==pc));}});
  return {solve:()=>el.querySelector(`[data-s="${b.indexOf(pc)}"]`).click()};};}
const ROW_CLUE='שׁוּרָה: מִשְּׁמֹאל לַמֶּלֶךְ וּמִיָּמִין לוֹ, עַד הַקָּצֶה.', COL_CLUE='עַמּוּד: יָשָׁר מֵעַל הַמֶּלֶךְ וּמִתַּחְתָּיו, עַד הַקָּצֶה.';
/* #1742 the board itself: a row goes side to side, a column up and down (tap every square of the king's row / column) */
function lineTask(col){return (wrap,done)=>{const b=empty();const s=at(1+Math.floor(Math.random()*6),1+Math.floor(Math.random()*6));b[s]='K';
  const tgt=new Set([...Array(8).keys()].map(j=>col?at(s&7,j):at(j,s>>3)).filter(x=>x!==s));
  prompt(wrap,col?'עַמּוּד הוֹלֵךְ לְמַעְלָה וּלְמַטָּה. גַּע בְּכָל הַמִּשְׁבָּצוֹת בָּעַמּוּד שֶׁל הַמֶּלֶךְ.':'שׁוּרָה הוֹלֶכֶת מִצַּד לְצַד. גַּע בְּכָל הַמִּשְׁבָּצוֹת בַּשּׁוּרָה שֶׁל הַמֶּלֶךְ.');
  const got=new Set();let errs=0,lock=false;const msg=note(wrap);
  const end=()=>{if(lock)return;lock=true;revealBoard(el,b,{sel:s,good:tgt});msg.textContent=col?'הִנֵּה הָעַמּוּד.':'הִנֵּה הַשּׁוּרָה.';done(2,null);};
  const miss=t=>{errs++;sfx.no();flashSq(el,t);helpAfter(hb,errs,4,end);};
  const el=boardEl(t=>{if(lock||t===s||got.has(t))return;if(tgt.has(t)){got.add(t);sfx.pop(2);paint(el,b,{sel:s,good:got});
    if(got.size===tgt.size){lock=true;msg.textContent=col?'מְצֻיָּן! זֶה עַמּוּד!':'מְצֻיָּן! זוֹ שׁוּרָה!';sfx.ok(errs);done(Math.max(errs>3?2:errs>1?1:0,helped(hb)),el);}return;}miss(t);});
  paint(el,b,{sel:s});wrap.appendChild(el);
  const hb=boardHelp(wrap,{clue:()=>col?COL_CLUE:ROW_CLUE,
    answer:()=>{end();return col?'הִנֵּה כָּל הַמִּשְׁבָּצוֹת בָּעַמּוּד שֶׁל הַמֶּלֶךְ.':'הִנֵּה כָּל הַמִּשְׁבָּצוֹת בַּשּׁוּרָה שֶׁל הַמֶּלֶךְ.';},wrong:()=>{if(!lock)miss([...Array(64).keys()].find(x=>x!==s&&!tgt.has(x)));}});
  return {el,col,sq:s,target:tgt,lit:[...tgt],get got(){return got;},solve:()=>[...tgt].forEach(t=>{if(!lock&&!got.has(t))el.querySelector(`[data-s="${t}"]`).click();})};};}
/* light or dark: the colour of the king's square (a1 is dark) */
const isDark=s=>((s>>3)+(s&7))%2===0;
const COLOR_CLUE='הִסְתַּכֵּל עַל הַצֶּבַע מִסָּבִיב לַמֶּלֶךְ.';
function colorTask(){return (wrap,done)=>{const b=empty();const s=Math.floor(Math.random()*64);b[s]='K';const dark=isDark(s);const el=boardEl(null);el.classList.add('clr');paint(el,b);
  const t=choiceTask('<div class="qq">הַמֶּלֶךְ עוֹמֵד עַל מִשְׁבֶּצֶת בְּהִירָה אוֹ כֵּהָה?</div>',['בְּהִירָה','כֵּהָה'],dark?1:0,null,
    {clue:()=>COLOR_CLUE,explain:`הַמִּשְׁבֶּצֶת שֶׁל הַמֶּלֶךְ ${dark?'כֵּהָה':'בְּהִירָה'}.`})(wrap,done);
  wrap.insertBefore(el,wrap.querySelector('.chs'));t.el=el;t.sq=s;t.dark=dark;return t;};}
const boardHelpVoiceList=bt=>[
  ...[bt.clue,bt.offer].flatMap(head=>[LOOK_BOARD,COLOR_CLUE,NAME_CLUE].map(line=>head+': '+line)),
  ...[ROW_CLUE,COL_CLUE,...BOARD_FINDS.map(findClue)].map(line=>bt.idea+': '+line)
];
function runBoard(back){const finds=shuffle(BOARD_FINDS).slice(0,2);   /* #59 at most 6 tasks: row, light/dark, name, 2 x find, column */
  const tasks=[lineTask(0),colorTask(),nameTask(pick(ORDER)),findTask(finds[0]),findTask(finds[1]),lineTask(1)];
  lesson('chess-board','הַלּוּחַ וְהַכֵּלִים',tasks,back,{coach:COACH.board,done:'מַכִּיר אֶת הַכֵּלִים!',again:()=>runBoard(back)});}

/* ---------- 2. how each piece moves: tap every square it can reach ---------- */
function moveBoard(u,k){const b=empty();const W=u;let s;
  if(u==='P'){s=k===0?at(pick([1,2,3,4,5,6]),1):k===1?at(pick([1,2,3,4,5,6]),pick([2,3,4])):at(pick([1,2,3,4,5,6]),pick([1,2,3]));}
  else s=k===1?pick([0,7,56,63,3,24,39,60]):at(pick([2,3,4,5]),pick([2,3,4,5]));
  b[s]=W;const others=sq=>sq!==s;
  if(k>=2){ /* own pieces block the way; later also black pieces to capture */
    const r=[...reach(b,s)];const block=u==='K'||u==='N'?1:2;
    for(let j=0;j<block&&r.length;j++){const t=r.splice(Math.floor(Math.random()*r.length),1)[0];b[t]=mid(t)?pick(['P','N','B']):pick(['N','B']);}
    if(k===3||u==='P'){const r2=u==='P'?[at((s&7)-1,(s>>3)+1),at((s&7)+1,(s>>3)+1)].filter(x=>x>=0&&!b[x]):[...reach(b,s)].filter(x=>!b[x]);
      const n=u==='P'?Math.min(r2.length,1+Math.floor(Math.random()*2)):u==='K'?0:2;for(let j=0;j<n&&r2.length;j++){const t=r2.splice(Math.floor(Math.random()*r2.length),1)[0];b[t]=mid(t)?pick(['p','n','b','r']):pick(['n','b','r']);}
      if(u==='P'&&Math.random()<.5){const fr=at(s&7,(s>>3)+1);if(fr>=0&&!b[fr]&&k===3)b[fr]='p';}}}
  return {b,s};}
function moveTask(u,k){return (wrap,done)=>{let su=moveBoard(u,k);while(!reach(su.b,su.s).size)su=moveBoard(u,k);const {b,s}=su;const tgt=reach(b,s);const [ind,def,fem]=NM[u];
  prompt(wrap,`לְאָן ${def} ${fem?'יְכוֹלָה':'יָכוֹל'} לָלֶכֶת? גַּע בְּכָל הַמִּשְׁבָּצוֹת.`);
  const got=new Set();let errs=0,lock=false;const msg=note(wrap);
  const end=()=>{if(lock)return;lock=true;revealBoard(el,b,{sel:s,dots:tgt,good:new Set([...tgt].filter(x=>!got.has(x)))});msg.textContent='הִנֵּה כָּל הַמִּשְׁבָּצוֹת.';done(2,null);};
  const miss=t=>{errs++;sfx.no();flashSq(el,t);helpAfter(hb,errs,5,end);};
  const el=boardEl(t=>{if(lock||t===s||got.has(t))return;if(tgt.has(t)){got.add(t);sfx.pop(2);paint(el,b,{sel:s,dots:got});if(got.size===tgt.size){lock=true;msg.textContent='מָצָאתָ אֶת כֻּלָּן!';sfx.ok(errs);done(Math.max(errs>3?2:errs>1?1:0,helped(hb)),el);}return;}miss(t);});
  paint(el,b,{sel:s});wrap.appendChild(el);
  /* #1561 help step 3: the same piece on another square solved together, never a square of this board */
  const hb=boardHelp(wrap,{sim:1,clue:()=>`${RULE[u]} כָּךְ ${def} ${fem?'זָזָה':'זָז'} מִמִּשְׁבֶּצֶת אַחֶרֶת:${moveSim(u,s)}`,
    answer:()=>{end();return `הִנֵּה כָּל הַמִּשְׁבָּצוֹת שֶׁ${def} ${fem?'יְכוֹלָה':'יָכוֹל'} לְהַגִּיעַ אֲלֵיהֶן.`;},wrong:()=>{if(!lock)miss([...Array(64).keys()].find(x=>x!==s&&!tgt.has(x)));}});
  return {target:tgt,solve:()=>[...tgt].forEach(t=>{if(!lock&&!got.has(t))el.querySelector(`[data-s="${t}"]`).click();})};};}
function demo(u,back,go){O.setScreen('sTal','valley',back);T.hudT(NM[u][0]);const s=$('#sTal');s.innerHTML='';const wrap=h('div','tq cz');s.appendChild(wrap);
  const b=empty();const sq=u==='P'?sqOf('d2'):sqOf('d4');b[sq]=u;const card=h('div','prq tqc czq',`<div class="czhead">${piece(u)}<b>${NM[u][1]}</b></div><div class="qq">${RULE[u]}</div>`);wrap.appendChild(card);
  const el=boardEl(null);el.classList.add('sm');paint(el,b,{sel:sq});wrap.appendChild(el);say(RULE[u]);coach(COACH[u]);
  /* the move is shown on the board: the squares light up one after the other, then the friend says "now you" */
  const sqs=[...reach(b,sq)];const shown=new Set();let k=0;const step=()=>{if(!el.isConnected)return;if(k<sqs.length){shown.add(sqs[k++]);paint(el,b,{sel:sq,dots:shown});T.stay(el,step,D(220));}else coachSay(NOW);};
  paint(el,b,{sel:sq});T.stay(el,step,D(500));
  const bt=h('button','bigbtn',ICON.play+'<span>הַמְשֵׁךְ</span>');bt.onclick=()=>{sfx.pop(2);go();};wrap.appendChild(bt);CUR={solve:()=>bt.click(),shown:()=>shown,total:sqs.length};}
function runMoves(back){const cz=ST();const k=Math.min(cz.mv,ORDER.length-1);const u=ORDER[k];
  demo(u,back,()=>lesson('chess-moves',`אֵיךְ ${NM[u][1]} ${NM[u][2]?'זָזָה':'זָז'}`,[0,1,2,3].map(j=>moveTask(u,j)),back,{done:`עַכְשָׁו אַתָּה מַכִּיר אֶת ${NM[u][1]}!`,again:()=>runMoves(back),
    onEnd:st=>{if(st>=2&&cz.mv===k&&k<ORDER.length){cz.mv=k+1;O.persist();const nx=ORDER[k+1];return nx?`בַּפַּעַם הַבָּאָה: ${NM[nx][1]}`:'לָמַדְתָּ אֶת כָּל הַכֵּלִים!';}return '';}}));}

/* ---------- 3. what can you capture? exactly one black piece can be taken ---------- */
/* #1742 tasks 4-5: two black pieces can be taken but a black piece guards one of them; the answer is the one nobody guards */
const guarded=(b,m)=>attacked(make(posOf(b,'w'),m).b,m.t,'b');
function captureSetup(n){const kinds=ORDER.slice(0,Math.max(1,Math.min(6,ST().mv)));const guard=n>=4&&kinds.length>1;
  for(let t=0;t<(guard?4000:500);t++){const b=empty();const whites=[];const nw=!guard&&n>=3&&kinds.length>1?2:1;
    for(let j=0;j<nw;j++){const u=pick(kinds);const s=freeSq(b,x=>u!=='P'||((x>>3)>0&&(x>>3)<6));b[s]=u;whites.push(s);}
    const hasK=whites.some(s=>b[s]==='K');
    for(let j=0;j<3;j++){const pc=pick(['p','n','b','r','q']);const s=freeSq(b,x=>pc!=='p'||mid(x));b[s]=pc;}
    if(hasK)continue; /* no king here: a king may only take an undefended piece, too hard for now */
    const caps=new Set();whites.forEach(s=>legal(posOf(b,'w'),s).forEach(m=>{if(m.cap)caps.add(m.t);}));
    const mvTo=x=>legal(posOf(b,'w')).find(m=>m.t===x&&m.cap);
    if(!guard&&caps.size===1)return {b,target:[...caps][0],from:mvTo([...caps][0])};
    if(guard&&caps.size===2){const [x,y]=[...caps];const gx=guarded(b,mvTo(x)),gy=guarded(b,mvTo(y));
      if(gx!==gy){const target=gx?y:x;return {b,target,other:gx?x:y,from:mvTo(target),guard:1};}}}
  return null;}
function captureTask(n){return (wrap,done)=>{let su=captureSetup(n);while(!su)su=captureSetup(n);const {b,target,from,guard,other}=su;
  prompt(wrap,guard?'אֶפְשָׁר לֶאֱכֹל שְׁנֵי כֵּלִים שְׁחֹרִים. עַל אֵיזֶה מֵהֶם אַף אֶחָד לֹא שׁוֹמֵר? גַּע בּוֹ.':'אֵיזֶה כְּלִי שָׁחֹר אֶפְשָׁר לֶאֱכֹל? גַּע בּוֹ.');const msg=note(wrap);let tries=0,lock=false;
  const [,def,fem]=NM[from.pc];
  const end=()=>{if(lock)return;lock=true;revealBoard(el,b,{good:new Set([target]),sel:from.f});msg.textContent=`${def} ${fem?'יְכוֹלָה':'יָכוֹל'} לֶאֱכֹל כָּאן.`;done(2,null);};
  const miss=s=>{tries++;sfx.no();flashSq(el,s);if(guard&&s===other)msg.textContent='עַל הַכְּלִי הַזֶּה שׁוֹמְרִים: אִם תֹּאכַל אוֹתוֹ, יֹאכְלוּ אוֹתְךָ.';helpAfter(hb,tries,2,end);};
  const el=boardEl(s=>{if(lock||side(b[s])!=='b')return;if(s===target){lock=true;const nb=make(posOf(b,'w'),from).b;paint(el,nb,{last:[from.f,from.t]});msg.textContent='יָפֶה! אָכַלְתָּ!';sfx.ok(tries);done(Math.max(tries,helped(hb)),el);return;}miss(s);});
  paint(el,b);wrap.appendChild(el);
  const hb=boardHelp(wrap,{clue:()=>{paint(el,b,{hint:from.f});return guard?`סִמַּנְתִּי אֶת ${def}. ${fem?'הִיא מַגִּיעָה':'הוּא מַגִּיעַ'} לִשְׁנֵי כֵּלִים. אֵיזֶה כְּלִי שָׁחֹר יָכוֹל לֶאֱכֹל ${fem?'אוֹתָהּ':'אוֹתוֹ'} בַּחֲזָרָה?`:`סִמַּנְתִּי אֶת ${def}. ${fem?'הִיא':'הוּא'} ${fem?'יְכוֹלָה':'יָכוֹל'} לֶאֱכֹל. לְאָן ${fem?'הִיא מַגִּיעָה':'הוּא מַגִּיעַ'}?`;},
    answer:()=>{end();return `${def} ${fem?'אוֹכֶלֶת':'אוֹכֵל'} אֶת הַכְּלִי בַּמִּשְׁבֶּצֶת הַיְּרֻקָּה. ${guard?'עַל הַכְּלִי הַשֵּׁנִי שׁוֹמְרִים.':RULE[from.pc]}`;},wrong:()=>{if(!lock)miss(guard?other:b.findIndex((x,k)=>side(x)==='b'&&k!==target));}});
  return {b,el,target,other,guard:!!guard,lit:[from.f,target],solve:()=>el.querySelector(`[data-s="${target}"]`).click()};};}
function runCapture(back){lesson('chess-capture','מָה אֶפְשָׁר לֶאֱכֹל?',[0,1,2,3,4,5].map(n=>captureTask(n)),back,{coach:COACH.capture,done:'צַיָּד אַלּוּף!',again:()=>runCapture(back)});}

/* ---------- move input shared by check / mate / game: tap a piece, then a square ---------- */
/* #2268 play events (ids and numbers only, never kid text): cshow = a position shown (po), cmove = a tap that makes (or tries) a move: ok legal or not, by k kid / a adult / f friend, pc piece, fr/to squares, po position;
   cwrong = a wrong answer for a question (q, n); chint = a hint asked (hk = l|i|a|u|g, sec since the position or last move); cgame = a=start|end|leave of a game (lv level, of/ch/st = start offered/chosen/kind, dr = end reason st|fp|ml (a draw, or a win on points at the move limit), mt = material white minus black, res, mv kid moves, hn hints, sec). md = lesson|game|duo, ls = lesson id. */
const EVM={md:'lesson',ls:'',po:'',t0:0};
const ev=(k,d)=>{try{if(O.track)O.track(k,Object.assign({md:EVM.md,ls:EVM.ls},d));}catch(e){}};
const evSec=()=>Math.max(0,Math.round((Date.now()-(EVM.t0||Date.now()))/1000));
const evShow=po=>{EVM.po=po;EVM.t0=Date.now();ev('cshow',{po});};
/* a game screen left before its end: one 'leave' event (the screen is gone or hidden) */
function evLeave(el,over,d){if(O.leaveWhy)O.leaveWhy.reset();let told=0,un=null;const send=why=>{told=1;ev('cgame',Object.assign({a:'leave',why},d()));};const stop=()=>{clearInterval(t);if(un)un();};
  /* #3122 a hidden tab or the time limit is written at once (no screen change may follow); when the game goes on after it, a later real leave is written once more */
  const t=setInterval(()=>{if(over()){stop();return;}const sc=document.getElementById('sTal');if(!el.isConnected||(sc&&sc.hidden)){stop();if(!told)send(O.leaveWhy?O.leaveWhy.take():'other');}},500);
  un=O.leaveWhy?O.leaveWhy.sub(w=>{if(over()||!el.isConnected)return;if(w==='visible')told=0;else if(!told)send(w);}):null;}
/* o.shown() = a move the help showed while the question stays open: its square stays green and one tap on it plays it */
function mover(el,getPos,o){let sel=null;const draw=extra=>{const a=o.shown&&o.shown();paint(el,getPos().b,Object.assign({sel,dots:sel!=null&&o.dots?new Set(legal(getPos(),sel).map(m=>m.t)):null,chk:inCheck(getPos())?kingSq(getPos().b,getPos().t):null,last:o.last&&o.last(),hint:o.hint&&o.hint(),good:a?new Set([a.t]):null},extra||{}));};
  el.onclick=e=>{const c=e.target.closest('.cq');if(!c||o.locked())return;const s=+c.dataset.s,p=getPos();
    if(side(p.b[s])===p.t){sel=s;sfx.pop(1);draw();return;}
    const a=o.shown&&o.shown();if(a&&s===a.t&&(sel==null||!legal(p,sel).some(m=>m.t===s)))sel=a.f;
    if(sel==null){if(o.dead)o.dead(s);return;}const ps=pseudo(p,sel).filter(m=>m.t===s);const lg=legal(p,sel).filter(m=>m.t===s);
    const m=lg.find(x=>!x.pr||x.pr.toUpperCase()==='Q');const from=sel;sel=null;ev('cmove',{ok:m?1:0,by:EVM.md==='duo'&&p.t!=='w'?'a':'k',pc:(p.b[from]||'').toLowerCase(),fr:sqName(from),to:sqName(s),po:EVM.po});EVM.t0=Date.now();o.onMove(m||null,ps.length>0,from,s);};
  return {draw,select:s=>{sel=s;draw();},get sel(){return sel;}};}

/* ---------- 4. check: is the king attacked? then: save him ---------- */
function checkSetup(want){for(let t=0;t<800;t++){const b=empty();const K=freeSq(b);b[K]='K';const a=pick(['r','b','q','n']);const as=freeSq(b,x=>near(x,K)>1);b[as]=a;
    const k=freeSq(b,x=>near(x,K)>1&&near(x,as)>0);b[k]='k';const p=posOf(b,'w');if(inCheck(posOf(b,'b')))continue;
    if(want==null)return {p,K};const chk=inCheck(p);if(want==='yes'&&!chk||want==='no'&&chk)continue;
    if(want==='esc'&&(!chk||legal(p).length<2))continue;if(want==='no'&&!legal(p).length)continue;return {p,K,a,as};}return null;}
function isCheckTask(){return (wrap,done)=>{const yes=Math.random()<.5;const {p,as}=checkSetup(yes?'yes':'no');const el=boardEl(null);paint(el,p.b);
  const [ind,def,fem]=NM[p.b[as].toUpperCase()];
  const why=yes?`כֵּן! ${def} ${COL.b[1][fem]} ${fem?'תּוֹקֶפֶת':'תּוֹקֵף'} אֶת הַמֶּלֶךְ.`:'לֹא, אַף כְּלִי לֹא תּוֹקֵף אֶת הַמֶּלֶךְ.';
  const t=choiceTask(`<div class="qq">הַאִם הַמֶּלֶךְ הַלָּבָן בְּשַׁח?</div>`,['כֵּן','לֹא'],yes?0:1,(card,quiet)=>{
    if(!quiet)card.insertAdjacentHTML('beforeend',`<div class="czsub">${why}</div>`);
    paint(el,p.b,{chk:yes?kingSq(p.b,'w'):null,sel:yes?as:null});},
    {clue:()=>{paint(el,p.b,{hint:as});return `סִמַּנְתִּי אֶת ${def} ${COL.b[1][fem]}. ${fem?'הִיא יְכוֹלָה':'הוּא יָכוֹל'} לְהַגִּיעַ לַמֶּלֶךְ הַלָּבָן?`;},explain:why})(wrap,done);wrap.insertBefore(el,wrap.querySelector('.chs'));t.pos=p;t.el=el;t.lit=[as,...reach(p.b,as)];return t;};}
function escapeTask(withHelp){return (wrap,done)=>{let su=null;for(let t=0;t<50&&!su;t++){su=checkSetup('esc');if(su&&withHelp){const b=su.p.b;const r=freeSq(b,x=>{const bb=b.slice();bb[x]='R';return legal(posOf(bb,'w'),x).some(m=>m.t===su.as)&&near(x,su.K)>1;});if(r==null){su=null;continue;}b[r]='R';}}
  let p=su.p;prompt(wrap,'הַמֶּלֶךְ שֶׁלְּךָ בְּשַׁח! הַצֵּל אוֹתוֹ.');const msg=note(wrap);let errs=0,lock=false,hs=null;
  const ms0=legal(p);const best=ms0.find(m=>withHelp&&m.t===su.as&&m.pc==='R')||ms0.find(m=>m.pc==='K')||ms0[0];const [,bdef,bfem]=NM[best.pc];
  const end=()=>{if(lock)return;lock=true;revealBoard(el,p.b,{dots:new Set(legal(p).map(x=>x.t)),sel:best.f,good:new Set([best.t])});msg.textContent='לְכָאן אֶפְשָׁר לָלֶכֶת.';done(2,null);};
  const miss=pseudoOk=>{errs++;sfx.no();msg.textContent=pseudoOk?'עֲדַיִן שַׁח! נַסֵּה מִשְׁבֶּצֶת אַחֶרֶת.':'הַכְּלִי לֹא זָז כָּכָה.';if(!withHelp)mv.select(su.K);else mv.draw();helpAfter(hb,errs,4,end);};
  const el=boardEl(null);const mv=mover(el,()=>p,{dots:false,locked:()=>lock,hint:()=>hs,onMove:(m,pseudoOk,from)=>{
    if(m){lock=true;p=make(p,m);paint(el,p.b,{last:[m.f,m.t]});msg.textContent='הַמֶּלֶךְ בָּטוּחַ!';sfx.ok(errs);done(Math.max(errs>2?2:errs,helped(hb)),el);return;}miss(pseudoOk);}});
  if(withHelp)mv.draw();else mv.select(su.K);wrap.appendChild(el);
  const hb=boardHelp(wrap,{clue:()=>{hs=best.f;mv.draw();return best.pc==='K'?'הַמֶּלֶךְ צָרִיךְ לָזוּז לְמִשְׁבֶּצֶת שֶׁאַף כְּלִי שָׁחֹר לֹא תּוֹקֵף.':`סִמַּנְתִּי אֶת ${bdef}. ${bfem?'הִיא יְכוֹלָה':'הוּא יָכוֹל'} לֶאֱכֹל אֶת הַכְּלִי שֶׁתּוֹקֵף!`;},
    answer:()=>{end();return `${bdef} ${bfem?'זָזָה':'זָז'} לַמִּשְׁבֶּצֶת הַיְּרֻקָּה, וְהַמֶּלֶךְ בָּטוּחַ.`;},wrong:()=>{if(!lock)miss(true);}});
  return {get pos(){return p;},K:su.K,solve:()=>{const m=legal(p)[0];if(withHelp||mv.sel!==m.f)el.querySelector(`[data-s="${m.f}"]`).click();el.querySelector(`[data-s="${m.t}"]`).click();}};};}
function runCheck(back){lesson('chess-check','שַׁח!',[isCheckTask(),isCheckTask(),escapeTask(0),escapeTask(0),escapeTask(1)],back,{coach:COACH.check,done:'שׁוֹמֵר הַמֶּלֶךְ!',again:()=>runCheck(back)});}

/* ---------- 5. mate in one (hand-made puzzles) ---------- */
function mateTask(fen){return (wrap,done)=>{evShow(fen);let p=fromFEN(fen);const sol=mates(p);prompt(wrap,'תֵּן מָט בְּמַהֲלָךְ אֶחָד!');const msg=note(wrap);let errs=0,lock=false,hs=null;
  const [,def,fem]=NM[sol[0].pc];
  const end=()=>{if(lock)return;lock=true;revealBoard(el,p.b,{sel:sol[0].f,good:new Set([sol[0].t])});msg.textContent='הִנֵּה הַמָּט.';done(2,null);};
  const miss=m=>{errs++;sfx.no();msg.textContent=m&&status(make(p,m))==='check'?'זֶה שַׁח, אֲבָל לֹא מָט. נַסֵּה שׁוּב.':m?'זֶה לֹא מָט. נַסֵּה שׁוּב.':'הַכְּלִי לֹא זָז כָּכָה.';mv.draw();helpAfter(hb,errs,4,end);};
  const el=boardEl(null);const mv=mover(el,()=>p,{dots:true,locked:()=>lock,hint:()=>hs,onMove:(m,pseudoOk)=>{
    if(m&&status(make(p,m))==='mate'){lock=true;p=make(p,m);paint(el,p.b,{last:[m.f,m.t],chk:kingSq(p.b,'b')});msg.textContent='מָט! כָּל הַכָּבוֹד!';sfx.ok(errs);done(Math.max(errs>2?2:errs,helped(hb)),el);return;}miss(m);}});
  mv.draw();wrap.appendChild(el);
  const hb=boardHelp(wrap,{clue:()=>{hs=sol[0].f;mv.draw();return `סִמַּנְתִּי אֶת ${def}. ${fem?'הִיא נוֹתֶנֶת':'הוּא נוֹתֵן'} אֶת הַמָּט. לְאָן?`;},
    answer:()=>{end();return `${def} ${fem?'הוֹלֶכֶת':'הוֹלֵךְ'} לַמִּשְׁבֶּצֶת הַיְּרֻקָּה. הַמֶּלֶךְ הַשָּׁחֹר בְּשַׁח, וְאֵין לוֹ לְאָן לִבְרֹחַ. זֶה מָט!`;},wrong:()=>{if(!lock)miss(null);}});return {el,lit:[sol[0].f,sol[0].t],solve:()=>{el.querySelector(`[data-s="${sol[0].f}"]`).click();el.querySelector(`[data-s="${sol[0].t}"]`).click();}};};}
function runMate(back){const cz=ST();const lv=cz.mate===2?2:1;const set=lv===1?PUZ.slice(0,4):PUZ.slice(4);
  lesson('chess-mate','מָט בְּמַהֲלָךְ אֶחָד',set.map(mateTask),back,{coach:COACH.mate,done:'אַלּוּף הַמָּט!',again:()=>runMate(back),onEnd:st=>{if(st>=2&&lv===1){cz.mate=2;O.persist();return 'עָלִיתָ לְשָׁלָב הַבָּא!';}return '';}});}

/* ---------- #1742 each piece alone, as a mini game on an almost empty board ---------- */
/* stars (or an apple) on the board: a small mark on each square, drawn after every paint */
const markT=(el,set,ch)=>set.forEach(t=>{const c=el.querySelector(`.cq[data-s="${t}"]`);if(c&&!c.querySelector('.czst'))c.insertAdjacentHTML('beforeend',`<b class="czst" aria-hidden="true">${ch}</b>`);});
/* one piece, n targets reached by a short random walk of its own moves (so every game can be solved); the fewest moves comes from solvePath */
function miniSetup(u,n,minAtLeast,walk){for(let t=0;t<400;t++){const start=freeSq(empty());let b=empty();b[start]=u;const land=[];let cur=start;
    for(let j=0;j<(walk||n);j++){const r=[...reach(b,cur)].filter(x=>x!==start&&!land.includes(x));if(!r.length)break;const nx=pick(r);b[cur]='';b[nx]=u;cur=nx;land.push(nx);}
    if(land.length<(walk||n))continue;const tg=land.slice(-n);const path=solvePath(u,start,tg);if(path&&path.length>=minAtLeast)return {start,tg,min:path.length};}
  return null;}
const MINI=[{u:'R',n:2,ch:'★',txt:'הַצְּרִיחַ אוֹסֵף כּוֹכָבִים!'},{u:'B',n:2,ch:'★',txt:'הָרָץ אוֹסֵף כּוֹכָבִים! הוּא נִשְׁאָר עַל הַצֶּבַע שֶׁלּוֹ.'},
  {u:'N',n:1,ch:'🍎',txt:'הַפָּרָשׁ רוֹצֶה אֶת הַתַּפּוּחַ! קְפֹץ אֵלָיו.',min2:2},{u:'R',n:3,ch:'★',txt:'הַצְּרִיחַ אוֹסֵף שְׁלוֹשָׁה כּוֹכָבִים!'},
  {u:'N',n:1,ch:'🍎',txt:'הַפָּרָשׁ קוֹפֵץ אֶל הַתַּפּוּחַ!',min2:3},{u:'B',n:2,ch:'★',txt:'הָרָץ אוֹסֵף עוֹד כּוֹכָבִים!'}];
/* #1742 "in N moves" in words (never a digit in kid text) */
const IN_MOVES=['','בְּמַהֲלָךְ אֶחָד','בִּשְׁנֵי מַהֲלָכִים','בִּשְׁלוֹשָׁה מַהֲלָכִים','בְּאַרְבָּעָה מַהֲלָכִים','בַּחֲמִשָּׁה מַהֲלָכִים','בְּשִׁשָּׁה מַהֲלָכִים'];
const inMoves=n=>IN_MOVES[n]||'בְּכַמָּה שֶׁפָּחוֹת מַהֲלָכִים';
/* the lines of one mini game: stars (plural) or the one apple */
function miniWords(sp,min){const ap=sp.ch!=='★',def=NM[sp.u][1];
  return {goal:`נַסֵּה ${inMoves(min)}.`,end:ap?'הִנֵּה הַתַּפּוּחַ. נְנַסֶּה שׁוּב בַּפַּעַם הַבָּאָה!':'הִנֵּה הַכּוֹכָבִים. נְנַסֶּה שׁוּב בַּפַּעַם הַבָּאָה!',
    clue:ap?`סִמַּנְתִּי אֶת ${def}. אֵיזוֹ קְפִיצָה מְקָרֶבֶת אוֹתוֹ לַתַּפּוּחַ?`:`סִמַּנְתִּי אֶת ${def}. אֵיזֶה כּוֹכָב הֲכִי קָרוֹב אֵלָיו?`,
    answer:ap?`הִנֵּה הַתַּפּוּחַ. ${def} יָכוֹל לְהַגִּיעַ אֵלָיו ${inMoves(min)}.`:`אֵלֶּה הַכּוֹכָבִים. ${def} יָכוֹל לְהַגִּיעַ אֲלֵיהֶם ${inMoves(min)}.`};}
function miniTask(sp){return (wrap,done)=>{const u=sp.u;const wk=sp.min2?sp.min2+1:0;let su=miniSetup(u,sp.n,sp.min2||sp.n,wk);while(!su)su=miniSetup(u,sp.n,sp.min2||sp.n,wk);
  const {start,tg,min}=su;let cur=start,moves=0,lock=false,hs=null;const got=new Set();const left=()=>tg.filter(x=>!got.has(x));
  const W=miniWords(sp,min);prompt(wrap,`${sp.txt} ${W.goal}`);const msg=note(wrap);   /* the goal is part of the spoken instruction */
  const bd=()=>{const b=empty();b[cur]=u;return b;};
  const draw=()=>{paint(el,bd(),{dots:reach(bd(),cur),sel:cur,hint:hs});markT(el,left(),sp.ch);};
  const end=()=>{if(lock)return;lock=true;revealBoard(el,bd(),{good:new Set(left()),sel:cur});markT(el,left(),sp.ch);msg.textContent=W.end;done(2,null);};
  let errs=0;const miss=t=>{errs++;sfx.no();flashSq(el,t);helpAfter(hb,errs,5,end);};
  const el=boardEl(t=>{if(lock||t===cur)return;if(!reach(bd(),cur).has(t)){miss(t);return;}
    cur=t;moves++;hs=null;if(tg.includes(t)&&!got.has(t)){got.add(t);sfx.ok(0);}else sfx.pop(2);draw();
    if(!left().length){lock=true;const e=moves>min?1:0;msg.textContent=e?'מְצֻיָּן! אֶפְשָׁר אֲפִלּוּ בְּפָחוֹת מַהֲלָכִים.':'מְצֻיָּן! הַכִּי מְעַט מַהֲלָכִים!';done(Math.max(e,helped(hb)),el);}});
  draw();wrap.appendChild(el);
  const hb=boardHelp(wrap,{clue:()=>{const pth=solvePath(u,cur,left());hs=pth&&pth[0]!=null?cur:null;draw();return W.clue;},
    answer:()=>{end();return W.answer;},wrong:()=>{if(!lock)miss([...Array(64).keys()].find(x=>x!==cur&&!reach(bd(),cur).has(x)));}});
  return {el,lit:solvePath(u,start,tg)||[],words:W,tg,min,pc:u,get moves(){return moves;},get cur(){return cur;},left,
    solve:()=>{const pth=solvePath(u,cur,left());if(pth)for(const t of pth){if(lock)break;el.querySelector(`[data-s="${t}"]`).click();}}};};}
function runMini(back){lesson('chess-mini','מִשְׂחָקֵי הַכֵּלִים',MINI.map(miniTask),back,{coach:COACH.mini,done:'אוֹסֵף כּוֹכָבִים אַלּוּף!',again:()=>runMini(back)});}

/* ---------- #1742 the opening ideas in kid words: the centre, bring out the horses and bishops, the castle ---------- */
function goalTask(fen,txt,okPred,wrongTxt,helpTxt,po){return (wrap,done)=>{evShow(po||fen);let p=fromFEN(fen);prompt(wrap,txt);const msg=note(wrap);let errs=0,lock=false,hs=null;
  const goods=legal(p).filter(okPred);const g0=goods[0];const [,def,fem]=NM[g0.pc.toUpperCase()];
  const end=()=>{if(lock)return;lock=true;revealBoard(el,p.b,{sel:g0.f,good:new Set([g0.t])});msg.textContent='הִנֵּה מַהֲלָךְ טוֹב.';done(2,null);};
  const miss=()=>{errs++;sfx.no();msg.textContent=wrongTxt;mv.draw();helpAfter(hb,errs,3,end);};
  const el=boardEl(null);const mv=mover(el,()=>p,{dots:true,locked:()=>lock,hint:()=>hs,onMove:(m)=>{
    if(m&&okPred(m)){lock=true;p=make(p,m);paint(el,p.b,{last:[m.f,m.t]});msg.textContent='מְצֻיָּן! זֶה רַעְיוֹן טוֹב.';sfx.ok(errs);done(Math.max(errs>2?2:errs,helped(hb)),el);return;}miss();}});
  mv.draw();wrap.appendChild(el);
  const hb=boardHelp(wrap,{clue:()=>{hs=g0.f;mv.draw();return helpTxt;},answer:()=>{end();return `${def} ${fem?'הוֹלֶכֶת':'הוֹלֵךְ'} לַמִּשְׁבֶּצֶת הַיְּרֻקָּה.`;},wrong:()=>{if(!lock)miss();}});
  return {goods,el,lit:[g0.f,g0.t],solve:()=>{el.querySelector(`[data-s="${g0.f}"]`).click();el.querySelector(`[data-s="${g0.t}"]`).click();}};};}
const OPEN_FENS={e4:'rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq -',nc6:'r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq -',
  castle:'r1bqk1nr/pppp1ppp/2n5/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq -'};
const OPEN=[[START,'הַתְחֵל בָּאֶמְצַע! הָזֵז אֶת הָרַגְלִי שֶׁלִּפְנֵי הַמֶּלֶךְ אוֹ הַמַּלְכָּה, שְׁתַּיִם קָדִימָה.',m=>m.pc==='P'&&!!m.dbl&&((m.f&7)===3||(m.f&7)===4),'נַסֵּה אֶת הָרַגְלִי שֶׁלִּפְנֵי הַמֶּלֶךְ אוֹ הַמַּלְכָּה, שְׁתַּיִם קָדִימָה.','סִמַּנְתִּי רַגְלִי מִן הָאֶמְצַע. הוּא הוֹלֵךְ שְׁתַּיִם קָדִימָה.'],
  [OPEN_FENS.e4,'הוֹצֵא פָּרָשׁ לַמִּשְׂחָק! הוּא קוֹפֵץ מֵעַל הָרַגְלִיִּים.',m=>m.pc==='N','נַסֵּה אֶת אֶחָד הַפָּרָשִׁים.','סִמַּנְתִּי פָּרָשׁ. הוּא יָכוֹל לִקְפֹּץ אֶל הַחוּץ.'],
  [OPEN_FENS.nc6,'עַכְשָׁו הוֹצֵא רָץ! הוּא צָרִיךְ מָקוֹם לְהַחְלִיק.',m=>m.pc==='B','נַסֵּה אֶת אֶחָד הָרָצִים.','סִמַּנְתִּי רָץ. הָרַגְלִי זָז, אָז יֵשׁ לוֹ דֶּרֶךְ.'],
  [OPEN_FENS.castle,'עֲשֵׂה צְרִיחָה! הַמֶּלֶךְ זָז שְׁתַּיִם הַצִּדָּה, וְהַצְּרִיחַ קוֹפֵץ מֵעָלָיו, וְכָךְ הוּא מוּגָן.',m=>!!m.cs,'הַמֶּלֶךְ צָרִיךְ לָזוּז שְׁתַּיִם הַצִּדָּה, לְכִוּוּן הַצְּרִיחַ.','סִמַּנְתִּי אֶת הַמֶּלֶךְ. הוּא זָז שְׁתַּיִם הַצִּדָּה.']];
function runOpen(back){lesson('chess-open','אֵיךְ מַתְחִילִים מִשְׂחָק',OPEN.map((o,i)=>goalTask(...o,'o'+i)),back,{coach:COACH.open,done:'יוֹדֵעַ לְהַתְחִיל!',again:()=>runOpen(back)});}

/* ---------- 6. a game against the friend's gentle bot, at levels (#1742) ---------- */
const botMove=(p,lvl=1)=>botPick(p,lvl);
const PRAISE={mate:'מָט! כָּל הַכָּבוֹד!',cap:'יָפֶה! אָכַלְתָּ כְּלִי!',check:'שַׁח! רַעְיוֹן יָפֶה!',castle:'צְרִיחָה! הַמֶּלֶךְ מוּגָן!',dev:'יָפֶה! הוֹצֵאתָ כְּלִי לַמִּשְׂחָק!',center:'יָפֶה! אַתָּה שׁוֹלֵט בָּאֶמְצַע!'};
const hintLine=pc=>`אוּלַי תִּסְתַּכֵּל עַל ${NM[pc.toUpperCase()][1]} שֶׁלְּךָ?`;
/* #1750 the level line on the result card, and the games vs the friend per day (the parent day view): {day: [games, wins]}, the last 40 days */
const LVL_UP='עָלִיתָ שָׁלָב! הֶחָבֵר יְשַׂחֵק קְצָת יוֹתֵר חָזָק.',LVL_DOWN='בַּפַּעַם הַבָּאָה הֶחָבֵר יְשַׂחֵק קְצָת יוֹתֵר בְּנַחַת.';
function countGame(cz,res){const g=cz.gd||(cz.gd={}),k=O.today(),x=g[k]||(g[k]=[0,0]);x[0]++;if(res==='win')x[1]++;const ks=Object.keys(g).sort();while(ks.length>40)delete g[ks.shift()];}
/* "next time try ...": one tip after the game, by the kind of the better move (positive words, never what went wrong) */
const TIP={mate:'בַּפַּעַם הַבָּאָה נַסֵּה לְחַפֵּשׂ שַׁח שֶׁהוּא גַּם מָט.',guard:'בַּפַּעַם הַבָּאָה נַסֵּה לִבְדֹּק, לִפְנֵי שֶׁאַתָּה זָז, אִם מִישֶׁהוּ יָכוֹל לֶאֱכֹל אֶת הַכְּלִי שֶׁלְּךָ.',
  cap:'בַּפַּעַם הַבָּאָה נַסֵּה לְחַפֵּשׂ כְּלִי שֶׁאֶפְשָׁר לֶאֱכֹל בְּחִנָּם.',dev:'בַּפַּעַם הַבָּאָה נַסֵּה לְהוֹצִיא אֶת הַפָּרָשִׁים וְהָרָצִים, וְלַעֲשׂוֹת צְרִיחָה.'};
function runGame(back,o={}){const cz0=ST(),sv=!o.fen&&!o.fresh?loadSave(cz0.rs):null;if(!o.fen&&!o.fresh&&cz0.rs&&!sv)delete cz0.rs;if(sv&&!o.resume)return resumeOffer(back);if(!o.fen&&!o.resume&&!o.go)return gameStart(back,o);O.setScreen('sTal','valley',back);T.hudT('מְשַׂחֲקִים!');const s=$('#sTal');s.innerHTML='';const wrap=h('div','tq cz');s.appendChild(wrap);
  const cz=ST(),lvl=Math.max(1,Math.min(BOT_MAX,cz.gl|0||1));coach(COACH.game);
  const prac=!!o.fen,std=!prac&&!o.resume;let p=o.resume?loadSave(cz.rs):fromFEN(o.fen||START),last=null,lock=false,over=false,hs=null,hints=0;const rec=[];EVM.md='game';EVM.ls='';EVM.po='';EVM.t0=Date.now();const gT=Date.now(),gd=()=>({md:'game',lv:lvl,mv:rec.length,hn:hints,mt:mat(p.b),sec:Math.round((Date.now()-gT)/1000)});ev('cgame',{a:'start',lv:lvl,of:'w',ch:'w',st:prac?'p':o.resume?'r':'n'});const msg=h('div','lcap czmsg',prac?PRACTICE_TXT[0]:o.resume?PRACTICE_TXT[1]:'הָזֵז כְּלִי, כְּמוֹ הַחֵץ!');say(msg.textContent);O.say(T.spk?T.spk(msg.textContent):msg.textContent);
  const el=boardEl(null);const hb=h('button','bigbtn plain sm czhint','רֶמֶז');wrap.append(msg,el,hb);const arrow=std?hintArrow(el,sqOf('e2'),sqOf('e4')):{remove(){}};if(std)litShow(el,[sqOf('e2'),sqOf('e4')]);
  const end=(res,why)=>{if(over)return;over=true;lock=true;CUR=null;ev('cgame',Object.assign({a:'end',res},gd(),res==='draw'&&why?{dr:why}:{}));const st=res==='win'?3:res==='draw'?2:1;const g=res==='win'?10:3;O.addGems(g);T.record(prac?'chess-practice':'chess-play',st);
    if(!prac){Object.assign(cz,levelAfter(cz,res));countGame(cz,res);clearSave(cz);}O.persist();   /* #2382 finished: the save is gone (on every device); a practice game never moves the level */
    const lv=cz.gl>lvl?LVL_UP:cz.gl<lvl?LVL_DOWN:'';
    const result=()=>T.result({title:res==='win'?'מָט! נִצַּחְתָּ!':res==='draw'?'תֵּיקוּ!':'הֶחָבֵר נִצֵּחַ הַפַּעַם.',sub:lv||(res==='lose'?'נְשַׂחֵק שׁוּב?':''),stars:st,gems:g,back,again:()=>prac?runPractice(back):runGame(back,{fresh:1,go:1})});
    const rv=gameReview(rec);const tp=teachOf(rv);if(tp){cz.tp=tp;O.persist();}T.stay(wrap,()=>{if(rv.best)showBest(back,rv,result);else result();},D(900));};
  const after=()=>{const st=status(p);if(st==='mate')return end(p.t==='b'?'win':'lose'),true;if(st==='stale'||(p.ply|0)>=(prac?PRAC_MAX_PLY:GAME_MAX_PLY)||onlyKings(p.b))return end('draw',st==='stale'?'st':onlyKings(p.b)?'fp':'ml'),true;return false;};
  const mv=mover(el,()=>p,{dots:true,locked:()=>lock||p.t!=='w',last:()=>last,hint:()=>hs,onMove:(m)=>{if(!m){sfx.no();mv.draw();return;}
    const p0=p,kind=goodKind(p0,m);rec.push({p:p0,m});hs=null;
    p=make(p,m);last=[m.f,m.t];arrow.remove();sfx.pop(m.cap?4:2);mv.draw();if(kind)coachSay(PRAISE[kind]);if(after())return;lock=true;msg.textContent='הֶחָבֵר חוֹשֵׁב…';
    T.stay(el,()=>{if(over)return;const b=botMove(p,lvl);p=make(p,b);last=[b.f,b.t];sfx.pop(b.cap?1:0);lock=false;ev('cmove',{ok:1,by:'f',pc:b.pc.toLowerCase(),fr:sqName(b.f),to:sqName(b.t),po:''});EVM.t0=Date.now();mv.draw();if(after())return;msg.textContent=inCheck(p)?'שַׁח! הַצֵּל אֶת הַמֶּלֶךְ.':'תּוֹרְךָ.';if(!prac){cz.rs=toSave(p);O.persist();}},D(700));}});   /* #2382 saved after every full move: FEN + move count only */
  /* the hint: the friend points at ONE of the kid's pieces ("maybe look at your knight?"); it never plays the move */
  const giveHint=()=>{if(lock||over||p.t!=='w')return null;const m=suggest(p);if(!m)return null;hints++;ev('chint',{hk:'g',sec:evSec(),n:hints});hs=m.f;arrow.remove();mv.draw();coachSay(hintLine(m.pc));return m;};
  hb.onclick=()=>{sfx.pop(1);giveHint();};
  evLeave(el,()=>over,gd);mv.draw();
  CUR={get pos(){return p;},get lvl(){return lvl;},get hints(){return hints;},get rec(){return rec;},hint:giveHint,play:m=>{el.querySelector(`[data-s="${m.f}"]`).click();el.querySelector(`[data-s="${m.t}"]`).click();},end};}
/* #2466 the start of a game against the friend: one picture (your colour against his), one spoken line (once), one big start button; a leave in the first seconds is one cgame leave event (ids and numbers only) */
const START_TXT='אַתָּה הַלְּבָנִים וְהֶחָבֵר הַשְּׁחוֹרִים. לוֹחֲצִים עַל הַכַּפְתּוֹר וּמַתְחִילִים!';
function gameStart(back,o){O.setScreen('sTal','valley',back);T.hudT('מְשַׂחֲקִים!');const s=$('#sTal');s.innerHTML='';const wrap=h('div','tq cz czstart');s.appendChild(wrap);
  const lvl=Math.max(1,Math.min(BOT_MAX,ST().gl|0||1));EVM.md='game';EVM.ls='';EVM.po='';EVM.t0=Date.now();const t0=Date.now();
  wrap.innerHTML=`<div class="czvs"><span class="czvk">${piece('K')}<i>אַתָּה</i></span><b>נֶגֶד</b><span class="czvk">${piece('k')}<i>הֶחָבֵר</i></span></div>`;
  const go=h('button','bigbtn',piece('N')+'<span>מַתְחִילִים!</span>');wrap.appendChild(go);say(START_TXT);O.say(T.spk?T.spk(START_TXT):START_TXT);
  let left=false;evLeave(wrap,()=>left,()=>({at:'start',md:'game',lv:lvl,sec:Math.round((Date.now()-t0)/1000)}));
  go.onclick=()=>{left=true;sfx.pop(2);runGame(back,Object.assign({},o,{go:1}));};}
/* #2382 a game in progress: offered once (continue is the one main action); "new game" or finishing clears the save */
const PRACTICE_TXT=['תִּרְגּוּל קָטָן! אַתָּה הַלְּבָנִים. נַסֵּה לְנַצֵּחַ.','הַמִּשְׂחָק חוֹזֵר! אַתָּה הַלְּבָנִים, וְזֶה תּוֹרְךָ.','יֵשׁ מִשְׂחָק שֶׁלֹּא סִיַּמְנוּ. רוֹצֶה לְהַמְשִׁיךְ?'];
function resumeOffer(back){O.setScreen('sTal','valley',back);T.hudT('מְשַׂחֲקִים!');const s=$('#sTal');s.innerHTML='';const wrap=h('div','tq cz czresume');s.appendChild(wrap);
  const t=h('div','lcap czmsg',PRACTICE_TXT[2]);const go=h('button','bigbtn',ICON.play+'<span>לְהַמְשִׁיךְ</span>'),nw=h('button','bigbtn plain sm','מִשְׂחָק חָדָשׁ');wrap.append(t,go,nw);say(t.textContent);O.say(T.spk?T.spk(t.textContent):t.textContent);
  go.onclick=()=>{sfx.pop(2);runGame(back,{resume:1});};nw.onclick=()=>{sfx.pop(1);clearSave(ST());O.persist();runGame(back,{fresh:1,go:1});};}
/* the save is cleared and the cleared-games count goes up, so the family sync never brings an older copy back from another device */
function clearSave(cz){delete cz.rs;cz.rg=(cz.rg|0)+1;}
/* the practice game: a small position of the latest finished endgame chapter (none finished: king+pawn vs king) */
const practiceCh=()=>{const ids=ENDG.map(t=>t.id).filter(id=>PRACTICE.some(z=>z.ch===id)&&fin0(id));return ids.length?ids[ids.length-1]:'chess-pawn';};
function runPractice(back){runGame(back,{fen:practicePick(practiceCh()).fen});}
/* after the game: the kid's best move of the game on its board, with the friend's one positive line */
const bestLine=pc=>{const [,def,fem]=NM[pc.toUpperCase()];return `זֶה הַמַּהֲלָךְ הַכִּי יָפֶה שֶׁלְּךָ: ${def} שֶׁלְּךָ ${fem?'הָלְכָה':'הָלַךְ'} לַמִּשְׁבֶּצֶת הַיְּרֻקָּה!`;};
/* #1750 one good moment (the board) and one "next time try ..." line under it */
function showBest(back,rv,next){const r=rv.best;O.setScreen('sTal','valley',back);T.hudT('הַמַּהֲלָךְ הַיָּפֶה שֶׁלְּךָ');const s=$('#sTal');s.innerHTML='';const wrap=h('div','tq cz');s.appendChild(wrap);
  const t=bestLine(r.m.pc),tip=TIP[rv.tip]||TIP.dev;
  prompt(wrap,t,tip);coach(t+' '+tip);const el=boardEl(null);paint(el,r.p.b,{sel:r.m.f,good:new Set([r.m.t])});wrap.appendChild(el);
  const bt=h('button','bigbtn',ICON.play+'<span>הַמְשֵׁךְ</span>');bt.onclick=()=>{sfx.pop(2);next();};wrap.appendChild(bt);CUR={best:r,tip,solve:()=>bt.click()};}
/* a big arrow over the board (first-move hint); squares in board % coordinates */
function hintArrow(el,a,b){const c=s=>[(s&7)*12.5+6.25,(7-(s>>3))*12.5+6.25];const [x1,y1]=c(a),[x2,y2]=c(b);
  const g=h('div','czarrow',`<svg viewBox="0 0 100 100" aria-hidden="true"><defs><marker id="czah" markerWidth="4" markerHeight="4" refX="2" refY="2" orient="auto"><path d="M0 0 L4 2 L0 4 Z" fill="#2f9e44"/></marker></defs><line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2+4}" stroke="#2f9e44" stroke-width="4.5" stroke-linecap="round" marker-end="url(#czah)" opacity=".85"/></svg>`);el.appendChild(g);return g;}
const onlyKings=b=>b.every(x=>!x||x==='K'||x==='k');

/* ---------- #1748 part 2: tactics with the friend coach, 6 chapters of graded puzzles (a story + 6 puzzles, easy -> harder) ----------
   Every puzzle is checked by the rules engine (tactGood): the intended move is legal and wins material or mates; any other move that wins the same is accepted. */
const TP=a=>a.map(([f,m,save])=>({fen:f+' w - -',sol:m,save:!!save}));   /* save=1: a "save your piece" puzzle (nothing to win, a careless move loses a piece) */
const sqPair=m=>sqName(m.f)+sqName(m.t);
const G2=(fem,a,b)=>fem?a:b;
const TACT=[
 {id:'chess-fork',name:'הַתְקָפָה כְּפוּלָה',icon:'N',done:'אַלּוּף הַהַתְקָפָה הַכְּפוּלָה!',
  story:'הַפָּרָשׁ תּוֹקֵף שְׁנַיִם בְּבַת אַחַת! הַיָּרִיב יָכוֹל לְהַצִּיל רַק אֶחָד, וַאֲנִי אוֹכֵל אֶת הַשֵּׁנִי.',
  ask:'מְצָא מַהֲלָךְ שֶׁתּוֹקֵף שְׁנֵי כֵּלִים בְּבַת אַחַת!',right:'כָּל הַכָּבוֹד! זוֹ הַתְקָפָה כְּפוּלָה!',
  clue:(d,f)=>`סִמַּנְתִּי אֶת ${d}. לְאָן ${G2(f,'הִיא יְכוֹלָה','הוּא יָכוֹל')} לָלֶכֶת כְּדֵי לִתְקֹף שְׁנַיִם?`,
  ans:(d,f)=>`${d} ${G2(f,'הוֹלֶכֶת','הוֹלֵךְ')} לַמִּשְׁבֶּצֶת הַיְּרֻקָּה ${G2(f,'וְתוֹקֶפֶת','וְתוֹקֵף')} שְׁנֵי כֵּלִים בְּבַת אַחַת.`,
  demo:{fen:'r3k3/8/8/3N4/8/8/8/4K3',sol:'d5c7'},
  puz:[['q3k3/8/8/3N4/8/8/8/4K3','d5c7'],['3k3r/8/8/4N3/8/8/8/3K4','e5f7'],['3q3k/8/8/4N3/8/8/8/4K3','e5f7'],['4k3/8/8/3n1n2/8/4P3/8/4K3','e3e4'],['6k1/3q4/8/8/4N3/8/8/4K3','e4f6'],['r5k1/8/8/8/8/8/8/3QK3','d1d5']]},
 {id:'chess-pin',name:'כְּלִי תָּקוּעַ',icon:'B',done:'אַלּוּף הַכֵּלִים הַתְּקוּעִים!',
  story:'כְּלִי תָּקוּעַ לֹא יָכוֹל לָזוּז, כִּי מֵאֲחוֹרָיו עוֹמֵד כְּלִי חָשׁוּב. אִם יָזוּז, יֹאכְלוּ אֶת הַכְּלִי הֶחָשׁוּב.',
  ask:'כְּלִי שָׁחֹר אֶחָד תָּקוּעַ וְלֹא יָכוֹל לִבְרֹחַ. מָה אֶפְשָׁר לֶאֱכֹל?',right:'מְצֻיָּן! הַכְּלִי הַתָּקוּעַ לֹא יָכוֹל לִבְרֹחַ!',
  clue:(d,f)=>`סִמַּנְתִּי אֶת ${d}. הִסְתַּכֵּל: אֵיזֶה כְּלִי שָׁחֹר תָּקוּעַ, וּמָה ${G2(f,'הִיא יְכוֹלָה','הוּא יָכוֹל')} לֶאֱכֹל?`,
  ans:(d,f)=>`${d} ${G2(f,'אוֹכֶלֶת','אוֹכֵל')} בַּמִּשְׁבֶּצֶת הַיְּרֻקָּה, וְהַכְּלִי הַתָּקוּעַ לֹא יָכוֹל לִבְרֹחַ.`,
  demo:{fen:'4k3/4b3/8/8/8/8/4R3/4R1K1',sol:'e2e7'},
  puz:[['4k3/8/2n5/1B6/8/8/8/R3K3','b5c6'],['8/8/8/R3n2k/8/8/8/6K1','a5e5'],['4k3/8/8/4n3/3P4/8/8/4R1K1','d4e5'],['3k4/3b4/8/8/8/8/3R4/1K1R4','d2d7'],['3q2k1/8/8/3n4/4P3/8/8/3RK3','e4d5'],['4k3/4q3/8/8/8/8/4R3/4R1K1','e2e7']]},
 {id:'chess-skewer',name:'שִׁפּוּד',icon:'R',done:'אַלּוּף הַשִּׁפּוּד!',
  story:'בְּשִׁפּוּד תּוֹקְפִים כְּלִי חָשׁוּב. הוּא בּוֹרֵחַ, וַאֲנִי אוֹכֵל אֶת הַכְּלִי שֶׁעוֹמֵד מֵאֲחוֹרָיו.',
  ask:'תְּקֹף אֶת הַכְּלִי הֶחָשׁוּב, וְאָז תֹּאכַל אֶת הַכְּלִי שֶׁמֵּאֲחוֹרָיו!',right:'שִׁפּוּד מְצֻיָּן!',
  clue:(d,f)=>`סִמַּנְתִּי אֶת ${d}. לְאָן ${G2(f,'הִיא יְכוֹלָה','הוּא יָכוֹל')} לָלֶכֶת כְּדֵי לְאַיֵּם עַל הַכְּלִי הֶחָשׁוּב, כְּשֶׁכְּלִי אַחֵר עוֹמֵד מֵאֲחוֹרָיו?`,
  ans:(d,f)=>`${d} ${G2(f,'הוֹלֶכֶת','הוֹלֵךְ')} לַמִּשְׁבֶּצֶת הַיְּרֻקָּה. הַכְּלִי הֶחָשׁוּב בּוֹרֵחַ, וְאוֹכְלִים אֶת הַכְּלִי שֶׁמֵּאֲחוֹרָיו.`,
  demo:{fen:'3kq3/8/8/8/8/8/8/R5K1',sol:'a1a8'},
  puz:[['4r3/8/8/4k3/8/8/R7/6K1','a2e2'],['8/8/8/8/r3k3/6K1/8/7R','h1h4'],['8/8/8/8/8/3k3r/8/R3K3','a1a3'],['8/8/1r6/8/3k3B/8/8/7K','h4f2'],['8/8/4q3/8/4k3/8/8/R5K1','a1e1'],['8/8/6q1/8/B3k3/8/8/K7','a4c2']]},
 {id:'chess-disc',name:'הַתְקָפָה מְגֻלָּה',icon:'Q',done:'אַלּוּף הַהַתְקָפָה הַמְּגֻלָּה!',
  story:'כְּשֶׁכְּלִי זָז, הוּא פּוֹתֵחַ דֶּרֶךְ לַכְּלִי שֶׁמֵּאֲחוֹרָיו, וּפִתְאוֹם שְׁנֵיהֶם תּוֹקְפִים!',
  ask:'הָזֵז כְּלִי כָּךְ שֶׁהַכְּלִי שֶׁמֵּאֲחוֹרָיו יִתְקֹף!',right:'הַתְקָפָה מְגֻלָּה! כָּל הַכָּבוֹד!',
  clue:(d,f)=>`סִמַּנְתִּי אֶת ${d}. מָה יִקְרֶה אִם ${G2(f,'הִיא תָּזוּז','הוּא יָזוּז')}?`,
  ans:(d,f)=>`${d} ${G2(f,'זָזָה','זָז')} לַמִּשְׁבֶּצֶת הַיְּרֻקָּה, וְהַכְּלִי שֶׁמֵּאֲחוֹרָיו תּוֹקֵף.`,
  demo:{fen:'4k3/8/2q5/4N3/8/8/8/4R1K1',sol:'e5c6'},
  puz:[['1r1k4/8/8/8/1N6/8/8/1R2K3','b4c6'],['4k1r1/8/8/8/6N1/8/8/3K2R1','g4f6'],['1k1q4/8/8/8/3B4/8/8/3RK3','d4e5'],['4q1k1/8/8/8/4B3/8/8/3KR3','e4d5'],['7k/8/3q4/8/3N4/8/8/B3K3','d4f5'],['3k4/8/6q1/3N4/8/8/8/2KR4','d5f4']]},
 {id:'chess-guard',name:'לִשְׁמֹר וְלִסְפֹּר',icon:'P',done:'אַלּוּף הַשְּׁמִירָה וְהַסְּפִירָה!',
  story:'כְּשֶׁמְּאַיְּמִים עַל כְּלִי שֶׁלִּי, אֲנִי שׁוֹמֵר עָלָיו אוֹ מַזִּיז אוֹתוֹ. וְסוֹפְרִים: כַּמָּה תּוֹקְפִים, וְכַמָּה שׁוֹמְרִים?',
  ask:'מָה כְּדַאי לֶאֱכֹל? סְפֹר מִי תּוֹקֵף וּמִי שׁוֹמֵר.',askSave:'הַכְּלִי שֶׁלְּךָ בְּסַכָּנָה! הַצֵּל אוֹתוֹ.',right:'יָפֶה! סָפַרְתָּ נָכוֹן!',rightSave:'הַכְּלִי בָּטוּחַ! יָפֶה!',
  clue:(d,f)=>`סִמַּנְתִּי אֶת ${d}. מִי תּוֹקֵף וּמִי שׁוֹמֵר?`,clueSave:'סִמַּנְתִּי אֶת הַכְּלִי שֶׁבְּסַכָּנָה. אֶפְשָׁר לִשְׁמֹר עָלָיו אוֹ לְהַזִּיז אוֹתוֹ.',
  ans:(d,f)=>`${d} ${G2(f,'הוֹלֶכֶת','הוֹלֵךְ')} לַמִּשְׁבֶּצֶת הַיְּרֻקָּה, וְהַכֹּל נִשְׁאָר בָּטוּחַ.`,
  demo:{fen:'4k3/8/8/4p3/3p4/2N5/8/4K3',sol:'c3e2',lit:['d4','c3','e2']},
  puz:[['3rk3/8/8/8/8/3B4/8/4K3','e1e2',1],['4k3/8/8/5p2/4p3/3B4/8/4K3','d3c4',1],['4k3/8/4p3/3b4/4P3/2N5/8/4K3','e4d5'],['3rk3/8/8/3n4/8/8/3R4/3RK3','d2d5'],['3rk3/8/8/3b4/8/2N5/8/3RK3','c3d5'],['8/8/8/8/5k2/4n3/8/3QK3','d1a4',1]]},
 {id:'chess-trade',name:'כַּמָּה שָׁוֶה כָּל כְּלִי?',icon:'K',done:'אַלּוּף הַהֶחְלֵפוֹת!',
  story:'לְכָל כְּלִי יֵשׁ מְחִיר, כְּמוֹ מַטְבְּעוֹת: רַגְלִי שָׁוֶה מַטְבֵּעַ אֶחָד, פָּרָשׁ וְרָץ שְׁלוֹשָׁה, צְרִיחַ חֲמִשָּׁה, וּמַלְכָּה תִּשְׁעָה. כְּדַאי לְהַחֲלִיף כְּלִי קָטָן בִּכְלִי גָּדוֹל!',
  ask:'הַחֲלֵף נָכוֹן! אֱכֹל אֶת הַכְּלִי הֲכִי שָׁוֶה.',right:'עֲסָקָה מְצֻיֶּנֶת!',
  clue:(d,f)=>`סִמַּנְתִּי אֶת ${d}. אֵיזֶה כְּלִי שָׁחֹר שָׁוֶה הֲכִי הַרְבֵּה מַטְבְּעוֹת?`,
  ans:(d,f)=>`${d} ${G2(f,'אוֹכֶלֶת','אוֹכֵל')} בַּמִּשְׁבֶּצֶת הַיְּרֻקָּה: זֶה הַכְּלִי שֶׁשָּׁוֶה הֲכִי הַרְבֵּה.`,
  demo:{fen:'4k3/8/8/3q4/4P3/8/8/4K3',sol:'e4d5',lit:['e4','d5']},
  values:[['מִי שָׁוֶה יוֹתֵר: פָּרָשׁ אוֹ רַגְלִי?',['הַפָּרָשׁ','הָרַגְלִי'],0,'פָּרָשׁ שָׁוֶה שְׁלוֹשָׁה מַטְבְּעוֹת, וְרַגְלִי רַק מַטְבֵּעַ אֶחָד.','פָּרָשׁ שָׁוֶה כְּמוֹ שְׁלוֹשָׁה רַגְלִיִּים.'],
    ['מִי שָׁוֶה יוֹתֵר: צְרִיחַ אוֹ רָץ?',['הַצְּרִיחַ','הָרָץ'],0,'צְרִיחַ שָׁוֶה חֲמִשָּׁה מַטְבְּעוֹת, וְרָץ שְׁלוֹשָׁה.','הַצְּרִיחַ חָזָק יוֹתֵר מֵהָרָץ.'],
    ['כַּמָּה מַטְבְּעוֹת שָׁוָה הַמַּלְכָּה?',['תִּשְׁעָה','שְׁלוֹשָׁה','אֶחָד'],0,'הַמַּלְכָּה שָׁוָה תִּשְׁעָה מַטְבְּעוֹת, הֲכִי הַרְבֵּה!','הַמַּלְכָּה הִיא הַכְּלִי הֲכִי חָזָק.']],
  puz:[['4k3/8/8/3r4/4P3/8/8/4K3','e4d5'],['4k3/8/5p2/4q3/8/3N4/8/6K1','d3e5'],['4k3/8/2p5/n2p4/8/8/3Q4/4K3','d2a5']]}];
TACT.forEach(t=>{COACH[t.id]=t.story;t.puz=TP(t.puz);t.demo.fen+=' w - -';});
/* the engine's lit squares for the coach's demo: the move, then every black piece it newly attacks */
function litFor(p,m){const a=make(p,m),sq=[m.f,m.t];for(let s=0;s<64;s++){const x=a.b[s];if(x&&!isW(x)&&attacked(a.b,s,'w')&&!attacked(p.b,s,'w')&&!sq.includes(s))sq.push(s);}return sq;}
/* the coach shows one move on the board (squares light up one after the other, the move is played), then "עַכְשָׁו אַתָּה!" */
function tdemo(ch,back,go){O.setScreen('sTal','valley',back);T.hudT(ch.name);const sc=$('#sTal');sc.innerHTML='';const wrap=h('div','tq cz');sc.appendChild(wrap);
  const p=fromFEN(ch.demo.fen),m=legal(p).find(x=>sqPair(x)===ch.demo.sol);
  wrap.appendChild(h('div','prq tqc czq',`<div class="qq">${ch.story}</div>`));coach(ch.story);
  const el=boardEl(null);el.classList.add('sm');paint(el,p.b);wrap.appendChild(el);
  const sqs=ch.demo.lit?ch.demo.lit.map(sqOf):litFor(p,m);
  litShow(el,sqs,()=>T.stay(el,()=>{const a=make(p,m);paint(el,a.b,{last:[m.f,m.t],chk:inCheck(a)?kingSq(a.b,a.t):null});},D(300)));
  const bt=h('button','bigbtn',ICON.play+'<span>הַמְשֵׁךְ</span>');bt.onclick=()=>{sfx.pop(2);go();};wrap.appendChild(bt);CUR={solve:()=>bt.click(),demo:{p,m,sqs},coached:ch.id};}
/* #2465 the hidden line of a discovered attack: a white rook/bishop/queen behind the moving piece (mv.f) that, once it moves, looks at a black piece. Returns [from,to] squares or null. */
function hiddenLine(b,f){const D=[[1,0],[-1,0],[0,1],[0,-1],[1,1],[1,-1],[-1,1],[-1,-1]];
  for(let s=0;s<64;s++){const x=b[s];if(!x||s===f||!isW(x))continue;const t=x.toLowerCase();if(t!=='r'&&t!=='b'&&t!=='q')continue;
    for(const [dx,dy] of D){const diag=dx&&dy;if(t==='r'&&diag||t==='b'&&!diag)continue;let c=s&7,r=s>>3,hit=-1;
      for(;;){c+=dx;r+=dy;if(c<0||c>7||r<0||r>7)break;const q=r*8+c;if(!b[q])continue;if(hit<0){if(q!==f)break;hit=q;continue;}if(!isW(b[q]))return [s,q];break;}}}
  return null;}
/* the arrow over the hidden line fades with each try: 1st 1, 2nd .6, 3rd .3, then gone */
const ARROW_OP=[1,.6,.3];
/* one puzzle: tap a piece, then a square. The engine decides: the intended move or any move that wins the same is right; a puzzle flagged save is "save your piece" (the prompt comes from the data, not from the engine) */
function tactTask(ch,pz){return (wrap,done)=>{evShow(pz.fen);const p0=fromFEN(pz.fen);let p=p0;const G=tactGood(p0);const g0=G.good.find(g=>sqPair(g)===pz.sol)||G.good[0];const win=!pz.save;const [,def,fem]=NM[g0.pc.toUpperCase()];
  const dang=win?-1:p0.b.findIndex((x,k)=>x&&x!=='K'&&isW(x)&&attacked(p0.b,k,'b'));
  prompt(wrap,win?ch.ask:(ch.askSave||ch.ask));const msg=note(wrap);let errs=0,lock=false,hs=null,arrow=null;
  const okM=m=>!!m&&G.good.some(g=>g.f===m.f&&g.t===m.t);
  const end=()=>{if(lock)return;lock=true;hs=null;revealBoard(el,p.b,{sel:g0.f,good:new Set([g0.t])});msg.textContent='הִנֵּה מַהֲלָךְ טוֹב.';done(2,null);};
  const fade=()=>{if(!arrow)return;const o=ARROW_OP[errs];if(o==null){arrow.el.remove();arrow=null;return;}arrow.el.style.opacity=o;};
  const miss=m=>{errs++;sfx.no();fade();msg.textContent=m?'כִּמְעַט! נַסֵּה מַהֲלָךְ אַחֵר.':'הַכְּלִי לֹא זָז כָּכָה.';mv.draw();helpAfter(hb,errs,4,end);};
  const el=boardEl(null);const mv=mover(el,()=>p,{dots:true,locked:()=>lock,hint:()=>hs,onMove:m=>{
    if(okM(m)){lock=true;hs=null;if(arrow){arrow.el.remove();arrow=null;}p=make(p,m);paint(el,p.b,{last:[m.f,m.t],chk:inCheck(p)?kingSq(p.b,p.t):null});msg.textContent=win?ch.right:(ch.rightSave||ch.right);sfx.ok(errs);done(Math.max(errs>2?2:errs,helped(hb)),el);return;}miss(m);}});
  mv.draw();wrap.appendChild(el);
  if(win&&ch.id==='chess-disc'){const ln=hiddenLine(p0.b,g0.f);if(ln){const a=hintArrow(el,ln[0],ln[1]);a.style.animation='none';a.style.opacity=ARROW_OP[0];arrow={el:a,line:sqName(ln[0])+sqName(ln[1])};}}
  const hb=boardHelp(wrap,{clue:()=>{hs=win?g0.f:dang>=0?dang:g0.f;mv.draw();return win?ch.clue(def,fem):(ch.clueSave||ch.clue(def,fem));},answer:()=>{end();return ch.ans(def,fem);},wrong:()=>{if(!lock)miss(null);}});
  return {el,pz,G,win,hb,lit:[g0.f,g0.t],sol:g0,get arrow(){return arrow;},get pos(){return p;},get hs(){return hs;},
    solve:()=>{el.querySelector(`[data-s="${g0.f}"]`).click();el.querySelector(`[data-s="${g0.t}"]`).click();}};};}
/* the piece values as coins: a multiple choice with the help ladder */
function valueTask(v){return (wrap,done)=>{const opts=shuffle(v[1].slice()),ans=opts.indexOf(v[1][v[2]]);
  return choiceTask(`<div class="qq">${v[0]}</div>`,opts,ans,(card,quiet)=>{if(!quiet)card.insertAdjacentHTML('beforeend',`<div class="czsub">${v[3]}</div>`);},{clue:()=>v[4],explain:v[3]})(wrap,done);};}
function runTact(ch,back){tdemo(ch,back,()=>lesson(ch.id,ch.name,(ch.values?ch.values.map(valueTask):[]).concat(ch.puz.map(z=>tactTask(ch,z))),back,{done:ch.done,again:()=>runTact(ch,back)}));}
const TACT_ACTS=TACT.map((t,i)=>({id:t.id,name:t.name,icon:()=>piece(t.icon),run:b=>runTact(t,b),avail:()=>ok2(i?TACT[i-1].id:'chess-open')}));

/* ---------- #1749 part 3: checkmate patterns and simple endgames with the friend coach (6 chapters). The kid plays white against the defending bot (defend()); only moves that keep a forced win are accepted ---------- */
const EP=a=>a.map(([f,m,tip])=>({fen:f+' w - -',sol:m,tip:tip||''}));
const OPP='שְׁנֵי הַמְּלָכִים עוֹמְדִים פָּנִים אֶל פָּנִים. הַמֶּלֶךְ שֶׁלִּי צָרִיךְ לָלֶכֶת לִפְנֵי הָרַגְלִי, וְרַק אַחַר כָּךְ הָרַגְלִי רָץ.';
/* #2275 a tap on an empty or black square before any piece is chosen is not silent any more (chess-qmate) */
const DEAD_MSG='בְּחַר קֹדֶם כְּלִי לָבָן.';
const STALE_MSG='הוֹפּ! לַמֶּלֶךְ הַשָּׁחֹר אֵין שׁוּם מַהֲלָךְ, וְזֶה פָּט: תֵּיקוּ. זֶה בְּסֵדֶר, כָּל אֶחָד לוֹמֵד כָּךְ! נַחְזֹר אָחוֹרָה וְנִמְצָא מַהֲלָךְ אַחֵר.';
const ENDG=[
 {id:'chess-backrank',name:'מָט בַּשּׁוּרָה הָאַחֲרוֹנָה',icon:'R',done:'אַלּוּף הַמָּט בַּשּׁוּרָה הָאַחֲרוֹנָה!',
  story:'הַמֶּלֶךְ הַשָּׁחֹר תָּקוּעַ בַּשּׁוּרָה הָאַחֲרוֹנָה, כִּי הָרַגְלִיִּים שֶׁלּוֹ סוֹגְרִים לוֹ אֶת הַדֶּרֶךְ. צְרִיחַ אוֹ מַלְכָּה שֶׁנִּכְנָסִים לַשּׁוּרָה הַזֹּאת נוֹתְנִים מָט!',
  ask:'תֵּן מָט! הַמֶּלֶךְ הַשָּׁחֹר תָּקוּעַ בַּשּׁוּרָה הָאַחֲרוֹנָה.',right:'מָט! כָּל הַכָּבוֹד!',
  clue:(d,f)=>`סִמַּנְתִּי אֶת ${d}. לְאָן ${G2(f,'הִיא יְכוֹלָה','הוּא יָכוֹל')} לָלֶכֶת כְּדֵי לְתֵת שַׁח בַּשּׁוּרָה הָאַחֲרוֹנָה, שָׁם הַמֶּלֶךְ לֹא יָכוֹל לִבְרֹחַ?`,
  ans:(d,f)=>`${d} ${G2(f,'הוֹלֶכֶת','הוֹלֵךְ')} לַמִּשְׁבֶּצֶת הַיְּרֻקָּה ${G2(f,'וְנוֹתֶנֶת','וְנוֹתֵן')} מָט.`,
  demo:{fen:'6k1/5ppp/8/8/8/8/8/R5K1',sol:'a1a8',lit:['f7','g7','h7','a1','a8']},
  puz:[['6k1/5ppp/8/8/8/8/8/3R2K1','d1d8'],['7k/6pp/8/8/8/8/8/1R4K1','b1b8'],['6k1/5ppp/8/8/8/8/5PPP/3Q2K1','d1d8'],['3r2k1/5ppp/8/8/8/8/5PPP/3RR1K1','d1d8'],['6k1/4pppp/8/8/8/8/8/R3R1K1','a1a8']]},
 {id:'chess-qmate',name:'מַלְכָּה וּמֶלֶךְ',icon:'Q',done:'אַלּוּף הַמַּלְכָּה וְהַמֶּלֶךְ!',
  story:'הַמַּלְכָּה סוֹגֶרֶת אֶת הַמֶּלֶךְ הַשָּׁחֹר בַּפִּנָּה, וְהַמֶּלֶךְ שֶׁלִּי בָּא לַעֲזֹר. לְבַד הַמַּלְכָּה לֹא יְכוֹלָה לָתֵת מָט, אֲבָל יַחַד אֲנַחְנוּ חֲזָקִים!',
  ask:'תֵּן מָט! הַמֶּלֶךְ שֶׁלְּךָ עוֹזֵר לַמַּלְכָּה.',right:'מָט! הַמַּלְכָּה וְהַמֶּלֶךְ עָבְדוּ יַחַד!',
  clue:(d,f)=>`סִמַּנְתִּי אֶת ${d}. הַמֶּלֶךְ הַשָּׁחֹר בַּקָּצֶה: אֵיךְ ${G2(f,'הִיא יְכוֹלָה','הוּא יָכוֹל')} לַעֲזֹר לַמַּלְכָּה לִסְגֹּר לוֹ אֶת כָּל הַדְּרָכִים?`,
  ans:(d,f)=>`${d} ${G2(f,'הוֹלֶכֶת','הוֹלֵךְ')} לַמִּשְׁבֶּצֶת הַיְּרֻקָּה, וְכָךְ מַמְשִׁיכִים לְמָט.`,
  demo:{fen:'4k3/8/4K3/8/8/8/8/7Q',sol:'h1h8',lit:['e6','e8','h1','h8']},
  puz:[['4k3/8/4K3/8/8/8/8/7Q','h1h8'],['k7/8/1K6/8/8/8/7Q/8','h2h8'],['8/8/2K5/8/k7/3Q4/8/8','c6c5'],['7k/8/8/8/6K1/8/8/6Q1','g4f5'],['4k3/8/8/4K3/8/8/8/7Q','e5e6']]},
 {id:'chess-ladder',name:'הַסֻּלָּם',icon:'R',done:'אַלּוּף הַסֻּלָּם!',
  story:'שְׁנֵי צְרִיחִים עוֹלִים כְּמוֹ בְּסֻלָּם. הָרִאשׁוֹן סוֹגֵר שׁוּרָה, הַשֵּׁנִי נוֹתֵן שַׁח, וְהַמֶּלֶךְ נִדְחָף לַקָּצֶה. כָּךְ מַגִּיעִים לְמָט!',
  ask:'עֲלֵה בַּסֻּלָּם עִם שְׁנֵי הַצְּרִיחִים עַד הַמָּט!',right:'מָט! הַסֻּלָּם עָבַד מְצֻיָּן!',
  clue:(d,f)=>`סִמַּנְתִּי אֶת ${d}. ${G2(f,'הִיא יְכוֹלָה','הוּא יָכוֹל')} לִסְגֹּר שׁוּרָה שְׁלֵמָה, כְּדֵי שֶׁהַמֶּלֶךְ הַשָּׁחֹר לֹא יוּכַל לַעֲבֹר.`,
  ans:(d,f)=>`${d} ${G2(f,'הוֹלֶכֶת','הוֹלֵךְ')} לַמִּשְׁבֶּצֶת הַיְּרֻקָּה, וְהַצְּרִיחַ הַשֵּׁנִי נוֹתֵן מָט.`,
  demo:{fen:'4k3/8/8/8/8/8/R7/1R4K1',sol:'a2a7',lit:['a2','a7','b1','e8']},
  puz:[['k7/7R/8/8/8/8/8/6RK','g1g8'],['4k3/8/8/8/8/8/R7/1R4K1','a2a7'],['5k2/8/8/8/8/8/R7/1R4K1','a2a7'],['k7/8/3R4/8/4R3/8/8/3K4','d6d7'],['k7/8/8/5K2/5R2/5R2/8/8','f3b3'],['3k4/8/8/8/8/8/1R6/R5K1','a1a7']]},
 {id:'chess-rmate',name:'הַקֻּפְסָה הַמִּתְכַּוֶּצֶת',icon:'K',done:'אַלּוּף הַקֻּפְסָה!',
  story:'הַצְּרִיחַ בּוֹנֶה קֻפְסָה סְבִיב הַמֶּלֶךְ הַשָּׁחֹר, וְהַמֶּלֶךְ שֶׁלִּי עוֹזֵר. כָּל פַּעַם הַקֻּפְסָה נַעֲשֵׂית קְטַנָּה יוֹתֵר, עַד הַמָּט.',
  ask:'הַקְטֵן אֶת הַקֻּפְסָה עַד הַמָּט!',right:'מָט! הַקֻּפְסָה הִתְכַּוְּצָה בְּדִיּוּק!',
  clue:(d,f)=>`סִמַּנְתִּי אֶת ${d}. ${G2(f,'הִיא יְכוֹלָה','הוּא יָכוֹל')} לְהַקְטִין אֶת הַקֻּפְסָה שֶׁל הַמֶּלֶךְ הַשָּׁחֹר, בְּלִי לָתֵת לוֹ לִבְרֹחַ.`,
  ans:(d,f)=>`${d} ${G2(f,'הוֹלֶכֶת','הוֹלֵךְ')} לַמִּשְׁבֶּצֶת הַיְּרֻקָּה, וְהַקֻּפְסָה נַעֲשֵׂית קְטַנָּה יוֹתֵר.`,
  demo:{fen:'k7/8/1K6/8/8/8/8/7R',sol:'h1h8',lit:['b6','a8','h1','h8']},
  puz:[['k7/8/1K6/8/8/8/8/7R','h1h8'],['7k/8/5K2/8/8/8/8/R7','f6g6'],['7k/8/8/6K1/8/8/8/R7','g5g6'],['4k3/8/4K3/8/8/8/8/3R4','e6f6'],['4k3/8/8/4K3/8/8/8/R7','e5e6'],['8/8/2R5/8/8/8/k7/3K4','d1c2']]},
 {id:'chess-pawn',name:'מִי יַגִּיעַ רִאשׁוֹן לַסּוֹף?',icon:'P',goal:'queen',done:'אַלּוּף הָרַגְלִי הָרָץ!',
  story:'הָרַגְלִי רוֹצֶה לָרוּץ עַד סוֹף הַלּוּחַ וְלִהְיוֹת מַלְכָּה! אִם הַמֶּלֶךְ הַשָּׁחֹר רָחוֹק מִדַּי, הוּא לֹא יַשִּׂיג אוֹתוֹ. אִם הוּא קָרוֹב, הַמֶּלֶךְ שֶׁלִּי הוֹלֵךְ לִפְנֵי הָרַגְלִי וְשׁוֹמֵר עָלָיו.',
  ask:'הַבֵּא אֶת הָרַגְלִי לְסוֹף הַלּוּחַ, וְתַהֲפֹךְ אוֹתוֹ לְמַלְכָּה!',right:'יָפֶה! הָרַגְלִי נַעֲשָׂה מַלְכָּה!',
  clue:(d,f)=>`סִמַּנְתִּי אֶת ${d}. מִי יַגִּיעַ רִאשׁוֹן לַסּוֹף, הָרַגְלִי אוֹ הַמֶּלֶךְ הַשָּׁחֹר?`,
  ans:(d,f)=>`${d} ${G2(f,'הוֹלֶכֶת','הוֹלֵךְ')} לַמִּשְׁבֶּצֶת הַיְּרֻקָּה, וְכָךְ הָרַגְלִי מַגִּיעַ לַסּוֹף.`,
  demo:{fen:'8/8/8/P7/7k/8/8/K7',sol:'a5a6',lit:['a5','a8','h4','h1']},
  puz:EP([['8/1P6/8/8/8/6k1/8/6K1','b7b8'],['7k/8/8/P7/8/8/8/K7','a5a6'],['4k3/8/8/P6p/8/8/8/4K3','a5a6'],['8/8/8/4P3/8/8/6k1/K7','e5e6'],['8/8/8/3K4/3P1k2/8/8/8','d5e6',OPP],['3k4/8/3K4/3P4/8/8/8/8','d6e6',OPP]])},
 {id:'chess-stale',name:'פָּט: תֵּיקוּ בְּטָעוּת',icon:'N',done:'אַלּוּף הַנִּצָּחוֹן בְּלִי פָּט!',
  story:'לִפְעָמִים הַמֶּלֶךְ הַשָּׁחֹר לֹא בְּשַׁח, אֲבָל גַּם אֵין לוֹ שׁוּם מַהֲלָךְ. זֶה נִקְרָא ״פָּט״, וְהַמִּשְׂחָק נִגְמָר בְּתֵיקוּ. כְּדֵי לְנַצֵּחַ, אוֹ נוֹתְנִים מָט, אוֹ מַשְׁאִירִים לַמֶּלֶךְ מַהֲלָךְ.',
  ask:'תֵּן מָט, וְאַל תַּשְׁאִיר אֶת הַמֶּלֶךְ הַשָּׁחֹר בְּלִי שׁוּם מַהֲלָךְ!',right:'מָט! נִצַּחְתָּ, וְלֹא הָיָה פָּט!',
  clue:(d,f)=>`סִמַּנְתִּי אֶת ${d}. מָט צָרִיךְ שַׁח, וְלַמֶּלֶךְ הַשָּׁחֹר לֹא נִשְׁאָר מַהֲלָךְ. הִזָּהֵר מִפָּט!`,
  ans:(d,f)=>`${d} ${G2(f,'הוֹלֶכֶת','הוֹלֵךְ')} לַמִּשְׁבֶּצֶת הַיְּרֻקָּה, וְזֶה מָט, לֹא פָּט.`,
  demo:{fen:'7k/8/5K2/8/8/8/8/6Q1',sol:'g1g6',lit:['g1','g6','h8'],stale:1},
  puz:[['7k/8/5K2/8/8/8/8/6Q1','g1g7'],['k7/8/2K5/8/8/8/8/1Q6','b1b7'],['8/8/8/8/8/2K5/3Q4/k7','d2b2'],['8/8/2K5/8/k7/3Q4/8/8','c6c5'],['8/8/k1K5/6Q1/8/8/8/8','g5b5']]}];
ENDG.forEach(t=>{COACH[t.id]=t.story;t.puz=(t.puz[0]&&t.puz[0].fen?t.puz:EP(t.puz));t.demo.fen+=' w - -';});
/* one practice position against the defending bot: the kid moves white; only a move that still forces the goal in the moves left is accepted (so the technique is needed); a stalemate is shown and explained gently, then the move is taken back */
function endTask(ch,pz){return (wrap,done)=>{evShow(pz.fen);const p0=fromFEN(pz.fen),goal=ch.goal||'mate',K=winIn(p0,6,goal);let p=p0,moves=0,errs=0,tried=0,lock=false,hs=null,lastM=null,nst=0;
  const left=()=>Math.max(1,K-moves),good=()=>winMoves(p,left(),goal);
  const hintM=()=>{const g=good();return (moves===0&&g.find(x=>sqPair(x)===pz.sol))||g[0];};
  prompt(wrap,ch.ask);const msg=note(wrap);const el=boardEl(null);
  const end=()=>{if(lock)return;lock=true;hs=null;const g=hintM();revealBoard(el,p.b,{sel:g.f,good:new Set([g.t])});msg.textContent='הִנֵּה מַהֲלָךְ טוֹב.';done(2,null);};
  const mv=mover(el,()=>p,{dots:true,locked:()=>lock,hint:()=>hs,last:()=>lastM,dead:ch.id==='chess-qmate'||ch.id==='chess-qstep'?()=>{sfx.no();msg.textContent=DEAD_MSG;}:null,onMove:m=>{
    tried++;if(!m){errs++;sfx.no();msg.textContent='הַכְּלִי לֹא זָז כָּכָה.';mv.draw();helpAfter(hb,errs,4,end);return;}
    const a=make(p,m);
    if(status(a)==='stale'){errs++;nst++;lock=true;sfx.no();hs=null;paint(el,a.b,{last:[m.f,m.t]});msg.textContent=STALE_MSG;ev('cstale',{po:EVM.po,n:nst});if(!ch.once)coachSay(STALE_MSG);else if(!STALE_SAID){STALE_SAID=1;coach(STALE_MSG);}
      T.stay(el,()=>{lock=false;mv.draw();helpAfter(hb,errs,4,end);},D(2200));return;}
    if(!good().some(g=>g.f===m.f&&g.t===m.t)){errs++;sfx.no();msg.textContent='כִּמְעַט! נַסֵּה מַהֲלָךְ אַחֵר.';mv.draw();helpAfter(hb,errs,4,end);return;}
    hs=null;const was=p;p=a;moves++;lastM=[m.f,m.t];sfx.pop(m.cap?4:2);
    if(goalMet(was,m,a,goal)){lock=true;paint(el,p.b,{last:lastM,chk:inCheck(p)?kingSq(p.b,p.t):null});msg.textContent=ch.right;sfx.ok(errs);done(Math.max(errs>2?2:errs,helped(hb)),el);return;}
    lock=true;mv.draw();msg.textContent='הַמֶּלֶךְ הַשָּׁחֹר חוֹשֵׁב…';
    T.stay(el,()=>{const b=defend(p,goal,left());if(!b)return;p=make(p,b);lastM=[b.f,b.t];sfx.pop(b.cap?1:0);lock=false;mv.draw();msg.textContent=inCheck(p)?'שַׁח! הַמֶּלֶךְ שֶׁלְּךָ בְּסַכָּנָה, הַצֵּל אוֹתוֹ.':'תּוֹרְךָ.';},D(600));}});
  mv.draw();wrap.appendChild(el);msg.textContent='תּוֹרְךָ.';
  const hb=boardHelp(wrap,{clue:()=>{const g=hintM();hs=g.f;mv.draw();const [,def,fem]=NM[g.pc.toUpperCase()];return pz.tip||ch.clue(def,fem);},answer:()=>{const g=hintM();const [,def,fem]=NM[g.pc.toUpperCase()];end();return ch.ans(def,fem);},wrong:()=>{if(!lock){if(ch.id!=='chess-rmate'||tried)errs++;/* #3128 no automatic exact move before a try of his own */msg.textContent='כִּמְעַט! נַסֵּה מַהֲלָךְ אַחֵר.';helpAfter(hb,errs,4,end);}}});
  return {el,pz,hb,K,goal,lit:[],get pos(){return p;},get hs(){return hs;},get moves(){return moves;},get stales(){return nst;},
    solve:()=>{if(lock)return;const g=hintM();el.querySelector(`[data-s="${g.f}"]`).click();el.querySelector(`[data-s="${g.t}"]`).click();}};};}
let STALE_SAID=0;
function runEnd(ch,back){STALE_SAID=0;tdemo(ch,back,()=>lesson(ch.id,ch.name,ch.puz.map(z=>endTask(ch,z)),back,{done:ch.done,again:()=>runEnd(ch,back)}));}
/* #2462 two small lessons beside the chapters (they do not change the chain): a short step before the queen mate (the queen next to the friend king, one move to mate, nothing else on the board), and the stalemate trap taught alone (the friend explains it once; each stalemate is the event cstale, ids only) */
const QSTEP={id:'chess-qstep',name:'מַלְכָּה וּמֶלֶךְ: צַעַד קָטָן',icon:'Q',done:'מוּכָן לְמָט עִם הַמַּלְכָּה!',
  story:'הַמַּלְכָּה לְבַד לֹא יְכוֹלָה לָתֵת מָט, אֲבָל כְּשֶׁהַמֶּלֶךְ שֶׁלִּי עוֹמֵד לְיָדָהּ, הַמֶּלֶךְ הַשָּׁחֹר לֹא יָכוֹל לֶאֱכֹל אוֹתָהּ. הַצַּעַד הַקָּטָן: הַמַּלְכָּה נִכְנֶסֶת לְיַד הַמֶּלֶךְ הַשָּׁחֹר, וְהַמֶּלֶךְ שֶׁלִּי שׁוֹמֵר עָלֶיהָ.',
  ask:'תֵּן מָט בְּמַהֲלָךְ אֶחָד עִם הַמַּלְכָּה!',right:'מָט! הַמַּלְכָּה וְהַמֶּלֶךְ עָבְדוּ יַחַד!',
  clue:(d,f)=>`סִמַּנְתִּי אֶת ${d}. ${G2(f,'הִיא יְכוֹלָה','הוּא יָכוֹל')} לָלֶכֶת לְמִשְׁבֶּצֶת שֶׁלְּיַד הַמֶּלֶךְ הַשָּׁחֹר, וְהַמֶּלֶךְ שֶׁלָּנוּ שׁוֹמֵר עָלֶיהָ.`,
  ans:(d,f)=>`${d} ${G2(f,'הוֹלֶכֶת','הוֹלֵךְ')} לַמִּשְׁבֶּצֶת הַיְּרֻקָּה, וְזֶה מָט.`,
  demo:{fen:'k7/8/2K5/8/8/8/8/1Q6',sol:'b1b7',lit:['b1','b7','c6','a8']},
  puz:[['7k/8/5K2/8/8/8/8/6Q1','g1g7'],['k7/8/1K6/8/8/8/8/7Q','h1h8'],['7k/5K2/8/8/8/8/8/6Q1','g1g7']]};
const RSTEP={id:'chess-rstep',name:'הַקֻּפְסָה: צַעַד קָטָן',icon:'K',done:'מוּכָן לַקֻּפְסָה הַמִּתְכַּוֶּצֶת!',
  story:'הַצְּרִיחַ וְהַמֶּלֶךְ שֶׁלִּי עוֹבְדִים יַחַד. הַמֶּלֶךְ סוֹגֵר לַמֶּלֶךְ הַשָּׁחֹר אֶת הַדֶּרֶךְ, וְהַצְּרִיחַ נִכְנָס לַשּׁוּרָה הָאַחֲרוֹנָה וְנוֹתֵן מָט. הַצַּעַד הַקָּטָן: מַהֲלָךְ אֶחָד לַמָּט.',
  ask:'תֵּן מָט בְּמַהֲלָךְ אֶחָד עִם הַצְּרִיחַ!',right:'מָט! הַצְּרִיחַ וְהַמֶּלֶךְ עָבְדוּ יַחַד!',
  clue:(d,f)=>`סִמַּנְתִּי אֶת ${d}. ${G2(f,'הִיא יְכוֹלָה','הוּא יָכוֹל')} לָלֶכֶת לַשּׁוּרָה הָאַחֲרוֹנָה, וְהַמֶּלֶךְ שֶׁלָּנוּ סוֹגֵר אֶת שְׁאָר הַדְּרָכִים.`,
  ans:(d,f)=>`${d} ${G2(f,'הוֹלֶכֶת','הוֹלֵךְ')} לַמִּשְׁבֶּצֶת הַיְּרֻקָּה, וְזֶה מָט.`,
  demo:{fen:'k7/8/1K6/8/8/8/8/7R',sol:'h1h8',lit:['b6','a8','h1','h8']},
  puz:[['k7/8/1K6/8/8/8/8/3R4','d1d8'],['7k/8/6K1/8/8/8/8/R7','a1a8'],['7k/8/6K1/8/8/8/8/3R4','d1d8']]};
const STALETRAP={id:'chess-staletrap',name:'הַמַּלְכָּה וְהַפָּט',icon:'N',once:1,done:'מַכִּיר אֶת מַלְכֹּדֶת הַפָּט!',
  story:'שִׂימוּ לֵב: כְּשֶׁלַּמֶּלֶךְ הַשָּׁחֹר אֵין שׁוּם מַהֲלָךְ, אֲבָל אֵין שַׁח, זֶה פָּט, וְהַמִּשְׂחָק נִגְמָר בְּתֵיקוּ. תֵּן מָט, וְלֹא פָּט!',
  ask:'תֵּן מָט, וְאַל תַּשְׁאִיר לַמֶּלֶךְ הַשָּׁחֹר אֶת הָאֶפְשָׁרוּת הָאַחֲרוֹנָה!',right:'מָט! נִצַּחְתָּ, וְלֹא הָיָה פָּט!',
  clue:(d,f)=>`סִמַּנְתִּי אֶת ${d}. מָט צָרִיךְ שַׁח, וְלַמֶּלֶךְ הַשָּׁחֹר לֹא נִשְׁאָר מַהֲלָךְ. הִזָּהֵר מִפָּט!`,
  ans:(d,f)=>`${d} ${G2(f,'הוֹלֶכֶת','הוֹלֵךְ')} לַמִּשְׁבֶּצֶת הַיְּרֻקָּה, וְזֶה מָט, לֹא פָּט.`,
  demo:{fen:'7k/8/5K2/8/8/8/8/6Q1',sol:'g1g6',lit:['g1','g6','h8'],stale:1},
  puz:[['7k/8/5K2/8/8/8/8/6Q1','g1g7'],['k7/8/2K5/8/8/8/8/1Q6','b1b7']]};
[QSTEP,RSTEP,STALETRAP].forEach(t=>{COACH[t.id]=t.story;t.puz=EP(t.puz);t.demo.fen+=' w - -';});
const QSTEPACT={id:QSTEP.id,name:QSTEP.name,icon:()=>piece('Q'),noMenu:1,run:b=>runEnd(QSTEP,b),avail:()=>ok2('chess-backrank')};
const RSTEPACT={id:RSTEP.id,name:RSTEP.name,icon:()=>piece('K'),noMenu:1,run:b=>runEnd(RSTEP,b),avail:()=>ok2('chess-ladder')};
const TRAPACT={id:STALETRAP.id,name:STALETRAP.name,icon:()=>piece('N'),noMenu:1,run:b=>runEnd(STALETRAP,b),avail:()=>ok2('chess-qmate')};
const ENDG_ACTS=ENDG.map((t,i)=>({id:t.id,name:t.name,icon:()=>piece(t.icon),run:b=>runEnd(t,b),avail:()=>ok2(i?ENDG[i-1].id:TACT[TACT.length-1].id)}));

/* ---------- #1750 part 4: the chess world (a map of islands), the daily puzzle, playing with Dad/Mom ---------- */
/* an original sticker per chapter: earned the first time the chapter is done (2+ stars) */
const STICK={'chess-board':'🗺️','chess-moves':'👣','chess-mini':'⭐','chess-capture':'🍒','chess-check':'🛡️','chess-mate':'👑','chess-open':'🚪',
  'chess-fork':'🍴','chess-pin':'📌','chess-skewer':'🍢','chess-disc':'🔦','chess-guard':'🧮','chess-trade':'🪙',
  'chess-backrank':'🧱','chess-qmate':'💎','chess-ladder':'🪜','chess-rmate':'📦','chess-pawn':'🏁','chess-stale':'🤝'};
const stickLine=id=>`קִבַּלְתָּ מַדְבֵּקָה חֲדָשָׁה! ${STICK[id]}`;
const stickers=()=>Object.keys(STICK).map(id=>({id,s:STICK[id],got:fin0(id)}));
/* ---- the daily puzzle: one puzzle a day from the chapters he finished (the task pool #360: a puzzle he missed or left comes back on a later day) ---- */
const DBANK='chess-daily';
const dayNo=()=>window.LEARN&&LEARN.dayNum?LEARN.dayNum():Math.floor(Date.now()/864e5);
/* every puzzle of a finished chapter: mate in one, the tactics, the endgames (key = chapter:index) */
function dailyItems(){const out=[];const add=(id,n)=>{if(fin0(id))for(let i=0;i<n;i++)out.push({k:id+':'+i,id,i});};
  add('chess-mate',PUZ.length);TACT.forEach(t=>add(t.id,t.puz.length));ENDG.forEach(t=>add(t.id,t.puz.length));return out;}
function dailyTask(it){if(it.id==='chess-mate')return mateTask(PUZ[it.i]);const t=TACT.find(x=>x.id===it.id);if(t)return tactTask(t,t.puz[it.i]);const e=ENDG.find(x=>x.id===it.id);return endTask(e,e.puz[it.i]);}
/* today's puzzle: the same one all day; a new day first puts yesterday's unsolved one back in the pool (missed), then the pool picks (missed ones that are due first) */
function dailyPick(){const cz=ST(),day=dayNo(),items=dailyItems();if(!items.length)return null;const L=window.LEARN;
  if(cz.dp&&cz.dp.d===day){const x=items.find(y=>y.k===cz.dp.k);if(x)return x;}
  if(cz.dp&&cz.dp.d<day&&!cz.dp.r&&L&&L.seen)L.seen(DBANK,cz.dp.k,false);
  const r=L&&L.pickItem?L.pickItem(DBANK,items):null;const it=r?items.find(y=>y.k===r.item.k):pick(items);cz.dp={d:day,k:it.k};O.persist();return it;}
const dailyDone=()=>{const dp=ST().dp;return !!(dp&&dp.d===dayNo()&&dp.r);};
function runDaily(back){const it=dailyPick();if(!it){back();return;}EVM.md='lesson';EVM.ls='chess-daily';let e0=0;const inner=dailyTask(it);
  const task=(wrap,done)=>inner(wrap,(e,el)=>{e0=e;done(e,el);});
  lesson('chess-daily','הַחִידָה הַיּוֹמִית',[task],back,{coach:'הַחִידָה שֶׁל הַיּוֹם! הִיא מִפֶּרֶק שֶׁכְּבָר סִיַּמְתָּ.',done:'פָּתַרְתָּ אֶת הַחִידָה הַיּוֹמִית!',
    onEnd:()=>{const cz=ST();if(window.LEARN&&LEARN.seen)LEARN.seen(DBANK,it.k,e0===0,false);cz.dp={d:dayNo(),k:it.k,r:1};O.persist();return e0?'נִפְגֹּשׁ אֶת הַחִידָה הַזֹּאת שׁוּב בְּיוֹם אַחֵר.':'';}});
  if(CUR)CUR.daily=it;}
/* ---- two players on one device: the kid (white) and Dad or Mom (black); no bot. The friend gives a hint only when the kid asks, only on his turn ---- */
const DUO_HI='מְשַׂחֲקִים בִּשְׁנַיִם! אַתָּה הַלְּבָנִים, וְאַבָּא אוֹ אִמָּא הַשְּׁחֹרִים. רוֹצֶה רֶמֶז? לְחַץ עַל ״רֶמֶז״.';
/* a shorter game: after 30 moves each it ends (children gave up on long games); #6726 then a clear lead wins on points (duoLead), and the card says why, aloud */
const DUO_MAX_PLY=60;
const DUO_END={w:'הַמַּהֲלָכִים נִגְמְרוּ, וּלְךָ יֵשׁ כֵּלִים חֲזָקִים יוֹתֵר.',b:'הַמַּהֲלָכִים נִגְמְרוּ, וּלְאַבָּא אוֹ אִמָּא יֵשׁ כֵּלִים חֲזָקִים יוֹתֵר.','':'הַמַּהֲלָכִים נִגְמְרוּ, וְהַכֵּלִים שָׁוִים בְּעֵרֶךְ.'};
function runDuo(back){O.setScreen('sTal','valley',back);T.hudT('מְשַׂחֲקִים בִּשְׁנַיִם');const s=$('#sTal');s.innerHTML='';const wrap=h('div','tq cz');s.appendChild(wrap);
  coach(DUO_HI);let p=fromFEN(START),last=null,over=false,hs=null,hints=0,kmv=0;EVM.md='duo';EVM.ls='';EVM.po='';EVM.t0=Date.now();const gT=Date.now(),gd=()=>({md:'duo',mv:kmv,hn:hints,mt:mat(p.b),sec:Math.round((Date.now()-gT)/1000)});ev('cgame',{a:'start',of:'w',ch:'w'});
  const msg=h('div','lcap czmsg','');const el=boardEl(null);const hb=h('button','bigbtn plain sm czhint','רֶמֶז');wrap.append(msg,el,hb);
  const turn=()=>{hb.hidden=p.t!=='w';msg.textContent=(inCheck(p)?'שַׁח! ':'')+(p.t==='w'?'תּוֹרְךָ! אַתָּה הַלְּבָנִים.':'עַכְשָׁו תּוֹר אַבָּא אוֹ אִמָּא.');say(msg.textContent);};
  const end=(res,why)=>{if(over)return;over=true;const lim=why==='ml';ev('cgame',Object.assign({a:'end',res},gd(),why?{dr:why}:{}));hb.hidden=true;const st=res==='w'?3:2;const g=res==='w'?6:4;O.addGems(g);T.record('chess-duo',st);O.persist();
    const mate=lim?'':'מָט! ',line=lim?DUO_END[res==='draw'?'':res]:'';   /* the move-limit line, '' for any other end */
    T.stay(wrap,()=>{CUR=null;T.result({title:res==='w'?mate+'נִצַּחְתָּ!':res==='b'?mate+'הַפַּעַם אַבָּא אוֹ אִמָּא נִצְּחוּ.':'תֵּיקוּ!',sub:line||'מִשְׂחָק יָפֶה! נְשַׂחֵק שׁוּב?',stars:st,gems:g,back,again:()=>runDuo(back)});
      if(line){O.sayNow=T.spk(line);O.say(T.spk(line));}},D(900));};
  const mv=mover(el,()=>p,{dots:true,locked:()=>over,last:()=>last,hint:()=>hs,onMove:m=>{if(!m){sfx.no();mv.draw();return;}
    if(p.t==='w')kmv++;p=make(p,m);last=[m.f,m.t];hs=null;sfx.pop(m.cap?4:2);mv.draw();const st=status(p);
    if(st==='mate')return end(p.t==='b'?'w':'b');if(st==='stale'||onlyKings(p.b))return end('draw',st==='stale'?'st':'fp');if((p.ply|0)>=DUO_MAX_PLY)return end(duoLead(p.b)||'draw','ml');turn();}});
  const giveHint=()=>{if(over||p.t!=='w')return null;const m=suggest(p);if(!m)return null;hints++;ev('chint',{hk:'g',sec:evSec(),n:hints});hs=m.f;mv.draw();coachSay(hintLine(m.pc));return m;};
  hb.onclick=()=>{sfx.pop(1);giveHint();};evLeave(el,()=>over,gd);mv.draw();turn();
  CUR={duo:true,get pos(){return p;},get hints(){return hints;},get over(){return over;},hint:giveHint,tap:sq=>el.querySelector(`[data-s="${sq}"]`).click(),
    play:m=>{el.querySelector(`[data-s="${m.f}"]`).click();el.querySelector(`[data-s="${m.t}"]`).click();}};}
/* ---- the chess world: the course as a path of islands; each stone = a step with its stars and sticker; the next step glows ---- */
const ISL=[{n:'אִי הַיְּסוֹדוֹת',e:'🏝️',ids:['chess-board','chess-moves','chess-mini','chess-capture','chess-check','chess-mate','chess-open']},
  {n:'אִי הַתַּכְסִיסִים',e:'🌋',ids:TACT.map(t=>t.id)},{n:'אִי הַסִּיּוּמִים',e:'🏔️',ids:ENDG.map(t=>t.id).flatMap(id=>id==='chess-qmate'?['chess-qstep',id,'chess-staletrap']:id==='chess-rmate'?['chess-rstep',id]:[id])},{n:'אִי הַמִּשְׂחָקִים',e:'🏰',ids:['chess-play','chess-practice','chess-duo','chess-safe','chess-rescue','chess-compare','chess-replay']}];
const LOCKED='הַשָּׁלָב הַזֶּה עוֹד סָגוּר. קֹדֶם נְסַיֵּם אֶת הַשְּׁלַבִּים שֶׁלְּפָנָיו.';
const actOf=id=>ACTS.find(a=>a.id===id)||(id==='chess-duo'?DUO:id==='chess-safe'?SAFEACT:id==='chess-rescue'?RESCUEACT:id==='chess-practice'?PRACT:id==='chess-compare'?CMPACT:id==='chess-replay'?RPLACT:id==='chess-qstep'?QSTEPACT:id==='chess-rstep'?RSTEPACT:id==='chess-staletrap'?TRAPACT:null);
const isOpen=id=>{const a=actOf(id);return !!a&&(!a.avail||a.avail());};
function runMap(back){O.setScreen('sTal','valley',back);T.hudT('עוֹלַם הַשַּׁחְמָט');const s=$('#sTal');s.innerHTML='';const wrap=h('div','tq cz czmap');s.appendChild(wrap);
  const me=()=>runMap(back);const nx=dayStep()||'chess-play';let nb=null;
  ISL.forEach(isl=>{const box=h('div','czisl'+(isl.ids.some(isOpen)?'':' shut'));box.appendChild(h('div','czih',`<span class="czie" aria-hidden="true">${isl.e}</span><b>${isl.n}</b>`));
    const row=h('div','czstones');isl.ids.filter(id=>id!=='chess-replay'||isOpen(id)).forEach(id=>{const a=actOf(id),op=isOpen(id),st=stars(id);
      const b=h('button','czstone'+(op?'':' shut')+(id===nx?' next':''),`<span class="czsi">${a.icon()}</span><span class="czsn">${a.name}</span>${a.nostar?'':`<span class="czss">${[0,1,2].map(k=>`<i class="${k<st?'on':''}">★</i>`).join('')}</span>`}${STICK[id]&&fin0(id)?`<span class="czsk" aria-hidden="true">${STICK[id]}</span>`:''}${op?'':'<span class="czlk" aria-hidden="true">🔒</span>'}`);
      b.dataset.id=id;b.onclick=()=>{if(!op){sfx.no();say(LOCKED);O.say&&O.say(T.spk?T.spk(LOCKED):LOCKED);return;}sfx.pop(2);a.run(me);};if(id===nx)nb=b;row.appendChild(b);});
    box.appendChild(row);wrap.appendChild(box);});
  const nm=(actOf(nx)||{}).name||'';say(`עוֹלַם הַשַּׁחְמָט! הַשָּׁלָב הַבָּא מְחַכֶּה לְךָ: ${nm}.`);
  if(nb&&nb.scrollIntoView)setTimeout(()=>{if(nb.isConnected)nb.scrollIntoView({block:'center'});},D(200));
  CUR={map:true,next:nx,stone:id=>wrap.querySelector(`.czstone[data-id="${id}"]`),solve:()=>nb&&nb.click()};}
/* ---------- registration + parent info ---------- */
/* #1742 a step opens after 2+ stars on the one before it (a piece lesson also needs its pieces learned) */
const done2=id=>stars(id)>=2;
const easedNow=id=>easedOn(ST(),id,O.today());   /* #2463 aside for today only */
const ok2=id=>done2(id)||easedNow(id);
/* a step is done: 2+ stars, and for the piece lessons all six pieces learned (until then the path offers it again) */
const fin0=id=>done2(id)&&(id!=='chess-moves'||ST().mv>=ORDER.length);   /* really done (stickers, daily puzzles) */
/* fin = done, or set aside for today (#2463): only dayStep and the unlocking use it; fin0 = really passed */
const fin=id=>ok2(id)&&(id!=='chess-moves'||ST().mv>=ORDER.length);
const ACTS=[
  {id:'chess-board',name:'הַלּוּחַ וְהַכֵּלִים',icon:()=>piece('K'),run:runBoard},
  {id:'chess-moves',name:'אֵיךְ הַכֵּלִים זָזִים',icon:()=>piece('R'),run:runMoves,avail:()=>ok2('chess-board')},
  {id:'chess-mini',name:'מִשְׂחָקֵי הַכֵּלִים',icon:()=>piece('B'),run:runMini,avail:()=>fin('chess-moves')},
  {id:'chess-capture',name:'מָה אֶפְשָׁר לֶאֱכֹל?',icon:()=>piece('p'),run:runCapture,avail:()=>ST().mv>=2&&ok2('chess-mini')},
  {id:'chess-check',name:'שַׁח!',icon:()=>piece('k'),run:runCheck,avail:()=>ST().mv>=5&&ok2('chess-capture')},
  {id:'chess-mate',name:'מָט בְּמַהֲלָךְ אֶחָד',icon:()=>piece('Q'),run:runMate,avail:()=>ok2('chess-check')},
  {id:'chess-open',name:'אֵיךְ מַתְחִילִים מִשְׂחָק',icon:()=>piece('P'),run:runOpen,avail:()=>ok2('chess-mate')},
  ...TACT_ACTS,
  ...ENDG_ACTS,
  {id:'chess-play',name:'מְשַׂחֲקִים!',icon:()=>piece('N'),long:1,run:runGame,avail:()=>ok2('chess-open')}];
/* #1750 the map is the one entry in the building; the course steps open from the map (noMenu), the daily puzzle only from the day's path */
ACTS.forEach(a=>{a.noMenu=1;});
const DUO={id:'chess-duo',name:'מְשַׂחֲקִים עִם אַבָּא אוֹ אִמָּא',icon:()=>piece('k'),long:1,noMenu:1,run:runDuo,avail:()=>ok2('chess-open')};
const PRACT={id:'chess-practice',name:'תִּרְגּוּל קָטָן',icon:()=>piece('P'),long:1,noMenu:1,run:runPractice,avail:()=>ok2('chess-open')};
/* ---------- #2381 the loop "is my piece safe?": the friend's demo, two "save your piece" puzzles, a short practice game, the normal review ---------- */
const SAFE_TRACE=[];let safeN=0;
const SAFE_TXT={game:'עַכְשָׁו מִשְׂחָק קָצָר! שְׁמֹר עַל הַכֵּלִים שֶׁלְּךָ.',none:'אֵין עַכְשָׁו כְּלִי בְּסַכָּנָה. אֶפְשָׁר לְהַמְשִׁיךְ בְּרוֹגַע.',h1:'הַכְּלִי הַמְסֻמָּן בְּסַכָּנָה. מִישֶׁהוּ יָכוֹל לֶאֱכֹל אוֹתוֹ.',
  h2:'הִנֵּה שְׁנֵי מַהֲלָכִים שֶׁשּׁוֹמְרִים עַל הַכֵּלִים שֶׁלְּךָ. בְּחַר אֶחָד, אוֹ מַהֲלָךְ אַחֵר.',h2none:'אֶפְשָׁר לִבְחֹר כָּל מַהֲלָךְ. הַכֵּלִים שֶׁלְּךָ בְּטוּחִים.',
  h3:'עֲשֵׂה מַהֲלָךְ, וְאַחַר כָּךְ אֲסַבֵּר לְךָ אִם הַכְּלִי בָּטוּחַ.',safe:'יָפֶה! אַחֲרֵי הַמַּהֲלָךְ הַזֶּה אַף כְּלִי שֶׁלְּךָ לֹא בְּסַכָּנָה.',
  risk:'שִׂים לֵב: אַחֲרֵי הַמַּהֲלָךְ הַזֶּה הַכְּלִי הַמְסֻמָּן בְּסַכָּנָה, כִּי מִישֶׁהוּ יָכוֹל לֶאֱכֹל אוֹתוֹ. בַּפַּעַם הַבָּאָה נִבְדֹּק קֹדֶם.',end:'סִיַּמְנוּ אֶת הַמִּשְׂחָק הַקָּצָר!'};
const SAFE={id:'chess-safe',name:'הַכְּלִי שֶׁלִּי בָּטוּחַ?',icon:'N',done:'אַלּוּף הַכֵּלִים הַבְּטוּחִים!',
  story:'לִפְנֵי כָּל מַהֲלָךְ שׁוֹאֲלִים: הֲאִם מִישֶׁהוּ יָכוֹל לֶאֱכֹל אֶת הַכְּלִי שֶׁלִּי? אִם כֵּן, מַזִּיזִים אוֹתוֹ אוֹ שׁוֹמְרִים עָלָיו.',
  ask:'הַכְּלִי שֶׁלְּךָ בְּסַכָּנָה! הַצֵּל אוֹתוֹ.',askSave:'הַכְּלִי שֶׁלְּךָ בְּסַכָּנָה! הַצֵּל אוֹתוֹ.',right:'הַכְּלִי בָּטוּחַ! יָפֶה!',rightSave:'הַכְּלִי בָּטוּחַ! יָפֶה!',
  clue:(d,f)=>'סִמַּנְתִּי אֶת הַכְּלִי שֶׁבְּסַכָּנָה. אֶפְשָׁר לִשְׁמֹר עָלָיו אוֹ לְהַזִּיז אוֹתוֹ.',clueSave:'סִמַּנְתִּי אֶת הַכְּלִי שֶׁבְּסַכָּנָה. אֶפְשָׁר לִשְׁמֹר עָלָיו אוֹ לְהַזִּיז אוֹתוֹ.',
  ans:(d,f)=>`${d} ${G2(f,'הוֹלֶכֶת','הוֹלֵךְ')} לַמִּשְׁבֶּצֶת הַיְּרֻקָּה, וְהַכֹּל נִשְׁאָר בָּטוּחַ.`,
  demo:{fen:'4k3/8/8/8/3p4/2N5/8/4K3 w - -',sol:'c3e2',lit:['d4','c3','e2']}};
/* the two puzzles are the 2nd and 3rd "save your piece" puzzles of the guard chapter */
const SAFE_PUZ=()=>TACT.find(t=>t.id==='chess-guard').puz.filter(z=>z.save).slice(1,3);
const SAFEPOS='r3k3/ppp2ppp/8/8/3p4/2N2N2/PPP2PPP/R3K3 w - -',SAFE_MOVES=10;
/* the practice game: the kid moves white against the friend (a gentle level), at most SAFE_MOVES moves; the hint is a button only (3 rungs); then the normal review inside the same screen */
function safeGameTask(){return (wrap,done)=>{SAFE_TRACE.push('game');safeN=0;let p=fromFEN(SAFEPOS),last=null,lock=false,over=false,hs=null,hints=0,rung=0,explain=false;const rec=[],arrows=[],lvl=Math.min(2,Math.max(1,ST().gl|0||1));
  prompt(wrap,SAFE_TXT.game);const msg=note(wrap);msg.textContent='תּוֹרְךָ.';const el=boardEl(null);const hb=h('button','bigbtn plain sm czhint','רֶמֶז');wrap.append(el,hb);
  const clear=()=>{hs=null;rung=0;explain=false;arrows.splice(0).forEach(a=>a.remove());};
  const tell=t=>{msg.textContent=t;coachSay(t);};
  const after=()=>{const st=status(p);if(st==='mate'||st==='stale'||onlyKings(p.b)||safeN>=SAFE_MOVES){finish();return true;}return false;};
  const mv=mover(el,()=>p,{dots:true,locked:()=>lock||over||p.t!=='w',last:()=>last,hint:()=>hs,onMove:m=>{if(!m){sfx.no();mv.draw();return;}
    rec.push({p,m});const ex=explain;clear();p=make(p,m);safeN++;last=[m.f,m.t];sfx.pop(m.cap?4:2);mv.draw();
    if(ex){const th=threatened(p,'w');if(th.length){hs=th[0];mv.draw();tell(SAFE_TXT.risk);}else tell(SAFE_TXT.safe);}
    if(after())return;lock=true;if(!ex)msg.textContent='הֶחָבֵר חוֹשֵׁב…';
    T.stay(el,()=>{if(over)return;const b=botMove(p,lvl);if(!b)return finish();hs=null;p=make(p,b);last=[b.f,b.t];sfx.pop(b.cap?1:0);lock=false;mv.draw();const st=status(p);if(st==='mate'||st==='stale'||onlyKings(p.b))return finish();if(!ex)msg.textContent=inCheck(p)?'שַׁח! הַצֵּל אֶת הַמֶּלֶךְ.':'תּוֹרְךָ.';},D(700));}});
  function finish(){if(over)return;over=true;lock=true;clear();hb.hidden=true;const rv=gameReview(rec);msg.textContent=SAFE_TXT.end;
    T.stay(wrap,()=>{if(!rv.best){done(0);return;}SAFE_TRACE.push('review');wrap.innerHTML='';const r=rv.best,tip=TIP[rv.tip]||TIP.dev,t=bestLine(r.m.pc);
      prompt(wrap,t,tip);coach(t+' '+tip);const b=boardEl(null);paint(b,r.p.b,{sel:r.m.f,good:new Set([r.m.t])});wrap.appendChild(b);
      const bt=h('button','bigbtn',ICON.play+'<span>הַמְשֵׁךְ</span>');bt.onclick=()=>{sfx.pop(2);done(0,b);};wrap.appendChild(bt);Object.assign(api,{safe:'review',best:r,tip,solve:()=>bt.click()});},D(900));}
  const giveHint=()=>{if(lock||over||p.t!=='w'||rung>=3)return null;rung++;hints++;const r=safeHint(p,rung,'bot');
    if(rung===1){const th=r.sqs;hs=th.length?th[0]:null;mv.draw();tell(th.length?SAFE_TXT.h1:SAFE_TXT.none);}
    else if(rung===2){r.moves.forEach(m=>arrows.push(hintArrow(el,m.f,m.t)));tell(r.moves.length?SAFE_TXT.h2:SAFE_TXT.h2none);}
    else{explain=true;arrows.splice(0).forEach(a=>a.remove());tell(SAFE_TXT.h3);}return r;};
  hb.onclick=()=>{sfx.pop(1);giveHint();};mv.draw();
  const api={safe:'game',el,get pos(){return p;},get hints(){return hints;},get rung(){return rung;},get over(){return over;},hint:giveHint,play:m=>{el.querySelector(`[data-s="${m.f}"]`).click();el.querySelector(`[data-s="${m.t}"]`).click();},
    solve:()=>{if(over||lock||p.t!=='w')return;const m=safeMoves(p)[0]||suggest(p);if(m)api.play(m);}};
  return api;};}
/* the order: demo, puzzle, puzzle, practice game (+ the review), then the result card */
function runSafe(back){SAFE_TRACE.length=0;SAFE_TRACE.push('demo');
  const pz=SAFE_PUZ().map(z=>{const t=tactTask(SAFE,z);return (wrap,done)=>{SAFE_TRACE.push('puzzle');return t(wrap,done);};});
  tdemo(SAFE,back,()=>lesson(SAFE.id,SAFE.name,pz.concat([safeGameTask()]),back,{done:SAFE.done,again:()=>runSafe(back)}));}
const SAFEACT={id:SAFE.id,name:SAFE.name,icon:()=>piece('N'),long:1,noMenu:1,run:runSafe,avail:()=>ok2('chess-guard')};
/* ---------- #3195 rescue: three "save your piece" boards. Hints are optional and never change the reward; a wrong move is a retry (nothing is lost, no timer, no speed) ---------- */
const RESCUE_TXT={name:'הַצָּלָה בַּלּוּחַ',story:'הַכֵּלִים שֶׁלְּךָ בְּסַכָּנָה! נַצִּיל אוֹתָם, בְּלִי לְמַהֵר.',ask:'הַכְּלִי הַמְסֻמָּן בְּסַכָּנָה! הַצֵּל אוֹתוֹ.',right:'הִצַּלְתָּ אֶת הַכְּלִי! כָּל הַכָּבוֹד!',
  retry:'עֲדַיִן הַכְּלִי בְּסַכָּנָה. אֵין בְּעָיָה, נַסֵּה שׁוּב!',clue:'סִמַּנְתִּי אֶת הַכְּלִי שֶׁבְּסַכָּנָה. אֶפְשָׁר לְהַזִּיז אוֹתוֹ לְמָקוֹם בָּטוּחַ, אוֹ לֶאֱכֹל אֶת מִי שֶׁמְּאַיֵּם עָלָיו.',
  ans:'הִנֵּה מַהֲלָךְ שֶׁמַּצִּיל אֶת הַכְּלִי: הַמִּשְׁבֶּצֶת הַיְּרֻקָּה.',done:'מַצִּיל הַכֵּלִים!'};
function rescueTask(fen){return (wrap,done)=>{evShow(fen);let p=fromFEN(fen);const danger=threatened(p,'w'),saves=legal(p).filter(m=>!threatened(make(p,m),'w').length);
  const same=(x,y)=>x.f===y.f&&x.t===y.t,isSave=m=>saves.some(x=>same(x,m));const best=safeMoves(p).find(isSave)||saves[0];let lock=false,hs=danger[0],errs=0,shown=null;
  const miss=()=>{errs++;sfx.no();msg.textContent=RESCUE_TXT.retry;mv.draw();if(errs===2&&hb)hb.offer();};
  prompt(wrap,RESCUE_TXT.ask);const msg=note(wrap);
  const el=boardEl(null);const mv=mover(el,()=>p,{dots:true,locked:()=>lock,hint:()=>hs,shown:()=>shown,onMove:(m,pseudoOk)=>{
    if(m&&isSave(m)){lock=true;p=make(p,m);paint(el,p.b,{last:[m.f,m.t]});msg.textContent=RESCUE_TXT.right;sfx.ok(0);done(0,el);return;}
    miss();}});
  mv.draw();wrap.appendChild(el);
  const hb=boardHelp(wrap,{clue:()=>{hs=danger[0];mv.draw();return RESCUE_TXT.clue;},answer:()=>{if(!lock){shown=best;mv.select(best.f);}return RESCUE_TXT.ans;},wrong:()=>{if(!lock)miss();}});
  const click=m=>{el.querySelector(`[data-s="${m.f}"]`).click();el.querySelector(`[data-s="${m.t}"]`).click();};
  return {el,lit:danger,fen:()=>toFEN(p),bad:()=>{const m=legal(p).find(x=>!isSave(x));if(m)click(m);},solve:()=>click(best)};};}
function runRescue(back){lesson('chess-rescue',RESCUE_TXT.name,RESCUE.map(rescueTask),back,{done:RESCUE_TXT.done,again:()=>runRescue(back),coach:RESCUE_TXT.story});}
const RESCUEACT={id:'chess-rescue',name:RESCUE_TXT.name,icon:()=>piece('N'),noMenu:1,run:runRescue,avail:()=>ok2('chess-guard')};
/* ---------- #2390 thinking games: compare two boards, replay one position ---------- */
const CMP_TXT={ask:'שְׁנֵי הַלּוּחוֹת כִּמְעַט אוֹתוֹ דָּבָר. מָה הִשְׁתַּנָּה? לִחְצוּ עַל הַמִּשְׁבֶּצֶת שֶׁשּׁוֹנָה.',right:'כֵּן! מָצָאתָ אֶת הַהֶבְדֵּל!',wrong:'כִּמְעַט. הִסְתַּכֵּל שׁוּב עַל שְׁנֵי הַלּוּחוֹת.',story:'מִסְתַּכְּלִים עַל שְׁנֵי לוּחוֹת וּמוֹצְאִים מָה שׁוֹנֶה.'};
const CMP={id:'chess-compare',name:'מָה הִשְׁתַּנָּה?',done:'מוֹצֵא הַהֶבְדֵּלִים!'};
function cmpTask(z){return (wrap,done)=>{const x=fromFEN(z.a),y=fromFEN(z.b),sq=sqOf(z.sq);let err=0,fin=false;
  prompt(wrap,CMP_TXT.ask);const msg=note(wrap);const pair=h('div','czpair');const l=boardEl(null),r=boardEl(null);l.classList.add('cmp');r.classList.add('cmp');paint(l,x.b);paint(r,y.b);pair.append(l,r);wrap.appendChild(pair);
  r.onclick=e=>{const c=e.target.closest('.cq');if(!c||fin)return;const s=+c.dataset.s;
    if(s===sq){fin=true;sfx.pop(2);paint(r,y.b,{good:new Set([sq])});msg.textContent=CMP_TXT.right;coachSay(CMP_TXT.right);done(err,r);}
    else{err++;sfx.no();flashSq(r,s);msg.textContent=CMP_TXT.wrong;coachSay(CMP_TXT.wrong);}};
  return {cmp:'compare',el:r,right:r,sq,get err(){return err;},solve:()=>r.querySelector(`.cq[data-s="${sq}"]`).click()};};}
function runCompare(back){lesson(CMP.id,CMP.name,COMPARE.map(cmpTask),back,{done:CMP.done,again:()=>runCompare(back),coach:CMP_TXT.story});}
const CMPACT={id:CMP.id,name:CMP.name,icon:()=>piece('B'),noMenu:1,run:runCompare,avail:()=>ok2('chess-open')};
const RPL_TXT={name:'נְנַסֶּה שׁוּב',ask:'הִנֵּה מָקוֹם מֵהַמִּשְׂחָק שֶׁלְּךָ. אֵיזֶה מַהֲלָךְ אַתָּה בּוֹחֵר עַכְשָׁו?',same:'יָפֶה! זֶה בְּדִיּוּק הָרַעְיוֹן שֶׁל הֶחָבֵר.',other:'רַעְיוֹן טוֹב! הֶחָבֵר חָשַׁב עַל מַהֲלָךְ אַחֵר. הוּא מְסֻמָּן בְּחֵץ יָרֹק.'};
function runReplay(back){const tp=ST().tp;O.setScreen('sTal','valley',back);T.hudT(RPL_TXT.name);const sc=$('#sTal');sc.innerHTML='';const wrap=h('div','tq cz');sc.appendChild(wrap);
  if(!tp){const t='אֵין עֲדַיִן מָקוֹם לְנַסּוֹת שׁוּב. נְשַׂחֵק מִשְׂחָק וְנִרְאֶה!';prompt(wrap,t);coach(t);const bt=h('button','bigbtn',ICON.play+'<span>הַמְשֵׁךְ</span>');bt.onclick=()=>{sfx.pop(2);back&&back();};wrap.appendChild(bt);CUR={replay:true,none:true,el:wrap,solve:()=>{}};return;}
  const p=fromFEN(tp.fen);let moved=false;prompt(wrap,RPL_TXT.ask);coach(RPL_TXT.ask);const msg=note(wrap);const el=boardEl(null);wrap.appendChild(el);
  const mv=mover(el,()=>p,{dots:true,locked:()=>moved,onMove:m=>{if(!m){sfx.no();mv.draw();return;}moved=true;sfx.pop(2);const same=m.f===tp.f&&m.t===tp.t;mv.draw();
    msg.textContent=same?RPL_TXT.same:RPL_TXT.other;coachSay(msg.textContent);if(!same)hintArrow(el,tp.f,tp.t);
    const bt=h('button','bigbtn',ICON.play+'<span>הַמְשֵׁךְ</span>');bt.onclick=()=>{sfx.pop(2);delete ST().tp;O.persist();back&&back();};wrap.appendChild(bt);}});
  mv.draw();CUR={replay:true,el,get pos(){return p;},play:m=>{el.querySelector(`[data-s="${m.f}"]`).click();el.querySelector(`[data-s="${m.t}"]`).click();},solve:()=>CUR.play(legal(p).find(m=>m.f===tp.f&&m.t===tp.t))};}
const RPLACT={id:'chess-replay',name:RPL_TXT.name,icon:()=>piece('N'),noMenu:1,nostar:1,run:runReplay,avail:()=>!!ST().tp};
const DAILY={id:'chess-daily',name:'הַחִידָה הַיּוֹמִית',icon:()=>piece('Q'),noMenu:1,noDaily:1,run:runDaily,avail:()=>dailyItems().length>0};
const WORLD={id:'chess-world',name:'עוֹלַם הַשַּׁחְמָט',icon:()=>piece('N'),noDaily:1,run:runMap};
const SKILLS={'שחמט':ACTS.map(a=>a.id)};
let reg=false;
function register(building){if(reg)return;reg=true;(building||T.building)({id:'chess',name:'מוֹעֲדוֹן הַשַּׁחְמָט',color:'#6b4f3a',bg:'valley',icon:()=>piece('N'),blurb:'לוֹמְדִים לְשַׂחֵק שַׁחְמָט, צַעַד אַחַר צַעַד.',acts:[WORLD,...ACTS,PRACT,DUO,DAILY,SAFEACT,RESCUEACT,CMPACT,RPLACT,QSTEPACT,RSTEPACT,TRAPACT]});
  const g=(T.GROUPS||[]).find(x=>x.id==='explore');if(g&&!g.ids.includes('chess'))g.ids.push('chess');}
function skills(){const tl=T.S().tl;return Object.entries(SKILLS).map(([name,ids])=>({name,ids,stars:ids.reduce((a,id)=>a+((tl[id]||{}).s|0),0),max:ids.length*3,plays:ids.reduce((a,id)=>a+((tl[id]||{}).n|0),0),level:ST().mv}));}
/* the course step the kid reached (the parent day view), and the one chess lesson the day's path offers while the course is not finished */
function progress(){const ids=ACTS.map(a=>a.id);let k=0;while(k<ids.length&&fin0(ids[k]))k++;const a=ACTS[Math.min(k,ids.length-1)];
  return {step:Math.min(k+1,ids.length),done:k,total:ids.length,name:a.name,played:ids.some(id=>stars(id)>0),finished:k>=ids.length};}
function dayStep(){flushLeft();const a=ACTS.find(x=>!x.long&&(!fin(x.id)||lead(x.id)!==x.id)&&(!x.avail||x.avail()));return a?lead(a.id):null;}/* #6724 the earned small step holds its place also on the day the rook mate is put aside */
/* #3128 the rook mate step is offered first after two weak runs of the rook mate */
const stepWaits=()=>{const l=leadsTo(ST());return l&&!fin0(l)&&isOpen(l)?l:null;};
function lead(id){if(id!=='chess-rmate')return id;flushLeft();return stepWaits()||id;}
/* #6724 is this path slot the waiting small step (or the rook mate it stands before)? Only reads: the family merge asks it (core dailyApply) */
const holds=id=>{const l=stepWaits();return !!l&&(id===l||id==='chess-rmate');};
/* #1750 the day's chess steps: the next course lesson (while the course is not finished) and the daily puzzle (once a chapter with puzzles is done, until solved today) */
function daySteps(){const out=[];const a=dayStep();if(a)out.push(a);if(DAILY.avail()&&!dailyDone())out.push('chess-daily');return out;}
/* the parent day view: the level vs the friend, the games vs the friend on day d [games, wins], the chapters done (with a sticker) */
function parentInfo(d){const cz=ST(),g=(cz.gd||{})[d]||[0,0];const st=stickers();return {lvl:Math.max(1,Math.min(BOT_MAX,cz.gl|0||1)),max:BOT_MAX,games:g[0],wins:g[1],played:stars('chess-play')>0||!!cz.gd,chapters:st.filter(x=>x.got).length,total:st.length};}
Object.assign(window.CHESS,{GAME_MAX_PLY,PRAC_MAX_PLY,DUO_MAX_PLY,START_TXT,boardHelpVoiceList,speakList:()=>[START_TXT,...Object.values(DUO_END)],tryNote,easedOn,FAIL_MAX,CMP_TXT,RPL_TXT,teachOf,PRACTICE,PRACTICE_TXT,practiceCh,SAFE,SAFE_TXT,SAFE_TRACE,RESCUE_TXT,STICK,stickers,ISL,dailyItems,dailyPick,dailyDone,daySteps,parentInfo,TIP,LVL_UP,LVL_DOWN,DUO_HI,LOCKED,runMap,TACT,ENDG,DEAD_MSG,STALE_MSG,QSTEP,RSTEP,STALETRAP,endTask,tdemo,tactTask,register,skills,SKILLS,ST,piece,NM,ORDER,botMove,progress,dayStep,lead,holds,COACH,COACHED,NOW,hintLine,SHOW,MINI,miniWords,bestLine,
  unlockAll:()=>{const cz=ST();cz.mv=6;cz.mate=1;['chess-board','chess-moves','chess-mini','chess-capture','chess-check','chess-mate','chess-open',...TACT.map(t=>t.id),...ENDG.map(t=>t.id)].forEach(id=>{if(stars(id)<2)T.record(id,2);});},
  solve:()=>CUR&&CUR.solve&&CUR.solve()});
Object.defineProperty(window.CHESS,'SAFE_N',{get:()=>safeN});
Object.defineProperty(window.CHESS,'cur',{get:()=>CUR});
})();
