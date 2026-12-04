/* ===== MY GARDEN (#1009, idea 2 of #673): every finished mission adds one seed, plant or small animal to ONE lasting place =====
   No coins. It lives INSIDE the ship's picture on home (#391): the ship floats on the sea, the garden grows on the shore strip
   under it, in the same box, with the same tap (SHIP.el calls GARDEN.svg()). No second panel, no new button.
   save.garden = {n: items so far 0..9999, d: the day of the daily path counted, c: its steps already counted, s: items already seen,
                  w: the week number of the weekly goal, a: animals found that week 0..5};
   #1023 week journey (idea 22 of #673): ONE goal a week, 'find 5 animals' (the 5 animal kinds of the garden), a path of 5 stones on the shore strip
   (same picture, same tap, no new button). A new week starts at 0 without a word: no streak, no failure, nothing shown for a missed week.
   old or broken saves = an empty garden. Item i is always the same: kind KINDS[i % 11], colour variant floor(i/11) % 4.
   GARDEN.sync()  counts the finished steps of the daily path (a step counts once; home draw and the day roll-over call it)
   GARDEN.svg()   the shore strip (inside the ship svg) or ''     GARDEN.say(i)  what item i is     GARDEN.says()  every kid sentence (pregen) */
(()=>{'use strict';const O=window.OREN,T=window.TAL;if(!O||!T)return;
const G=window.GARDEN={};
const COL=['#e04848','#f2c230','#e86aa6','#7a6ae0'];
/* 11 kinds, 16x16 each, original drawings: seeds and plants first, then the small animals */
G.KINDS=[
 {id:'seed',n:'זֶרַע',d:v=>'<path d="M2 15Q8 9 14 15Z" fill="#7a5230"/><ellipse cx="8" cy="11" rx="3" ry="2" fill="#c08a4e" stroke="#5b3a1a" stroke-width=".8"/>'},
 {id:'sprout',n:'נֶבֶט',d:v=>'<path d="M2 15Q8 11 14 15Z" fill="#7a5230"/><path d="M8 14V8" stroke="#3f8f3f" stroke-width="1.6"/><path d="M8 9Q3 9 3 5Q8 5 8 9ZM8 8Q13 8 13 4Q8 4 8 8Z" fill="#5fc25f"/>'},
 {id:'flower',n:'פֶּרַח',d:v=>'<path d="M8 15V8" stroke="#3f8f3f" stroke-width="1.6"/><path d="M8 13Q4 12 4 10Q8 10 8 13Z" fill="#5fc25f"/><g fill="'+COL[v]+'"><circle cx="8" cy="4" r="2.4"/><circle cx="5" cy="7" r="2.4"/><circle cx="11" cy="7" r="2.4"/><circle cx="6" cy="9" r="2"/><circle cx="10" cy="9" r="2"/></g><circle cx="8" cy="7" r="2" fill="#ffe27a"/>'},
 {id:'bush',n:'שִׂיחַ',d:v=>'<circle cx="5" cy="10" r="4" fill="#4fae4f"/><circle cx="11" cy="10" r="4" fill="#5fc25f"/><circle cx="8" cy="7" r="4" fill="#3f9f3f"/><circle cx="6" cy="6" r="1" fill="'+COL[v]+'"/><circle cx="11" cy="9" r="1" fill="'+COL[v]+'"/><circle cx="7" cy="11" r="1" fill="'+COL[v]+'"/>'},
 {id:'butterfly',n:'פַּרְפָּר',d:v=>'<ellipse cx="4.5" cy="6" rx="3.6" ry="3" fill="'+COL[v]+'"/><ellipse cx="11.5" cy="6" rx="3.6" ry="3" fill="'+COL[v]+'"/><ellipse cx="5.5" cy="11" rx="2.6" ry="2.2" fill="'+COL[(v+1)%4]+'"/><ellipse cx="10.5" cy="11" rx="2.6" ry="2.2" fill="'+COL[(v+1)%4]+'"/><rect x="7.3" y="3" width="1.4" height="11" rx=".7" fill="#4a3a2a"/><path d="M7.5 3L5.5 1M8.5 3L10.5 1" stroke="#4a3a2a" stroke-width=".7"/>'},
 {id:'mushroom',n:'פִּטְרִיָּה',d:v=>'<rect x="6" y="9" width="4" height="6" rx="1.5" fill="#f5e9d3"/><path d="M1.5 10Q8 -1 14.5 10Z" fill="#d6453d"/><circle cx="5.5" cy="7.5" r="1" fill="#fff"/><circle cx="9.5" cy="5.5" r="1.2" fill="#fff"/><circle cx="11.5" cy="8.5" r=".8" fill="#fff"/>'},
 {id:'snail',n:'חִלָּזוֹן',d:v=>'<path d="M1.5 14Q1 11 4 11H12Q14 11 14.5 14Z" fill="#d9b58a"/><circle cx="9" cy="8.5" r="4.6" fill="#c0603b" stroke="#7a3a1f" stroke-width=".8"/><circle cx="9" cy="8.5" r="2.2" fill="none" stroke="#7a3a1f" stroke-width=".8"/><path d="M3 11L2 7M5 11L5.5 7" stroke="#8a6a44" stroke-width=".9"/>'},
 {id:'ladybug',n:'פָּרַת מֹשֶׁה רַבֵּנוּ',d:v=>'<circle cx="8" cy="3.5" r="2.4" fill="#2a2a2a"/><ellipse cx="8" cy="10" rx="5.6" ry="5" fill="#e03a3a"/><path d="M8 5V15" stroke="#2a2a2a" stroke-width=".9"/><circle cx="5.5" cy="9" r="1.1" fill="#2a2a2a"/><circle cx="10.5" cy="9" r="1.1" fill="#2a2a2a"/><circle cx="6" cy="12.5" r=".9" fill="#2a2a2a"/><circle cx="10" cy="12.5" r=".9" fill="#2a2a2a"/>'},
 {id:'tree',n:'עֵץ קָטָן',d:v=>'<rect x="6.8" y="9" width="2.4" height="6" fill="#7a5230"/><circle cx="8" cy="6" r="5.2" fill="#3f9f3f"/><circle cx="5.5" cy="7.5" r="3" fill="#4fae4f"/><circle cx="10.5" cy="4.5" r="1" fill="'+COL[v]+'"/><circle cx="6" cy="4" r="1" fill="'+COL[v]+'"/>'},
 {id:'bee',n:'דְּבוֹרָה',d:v=>'<ellipse cx="5" cy="5" rx="3" ry="2" fill="#dff1ff" stroke="#9cc5e6" stroke-width=".6"/><ellipse cx="10" cy="4.5" rx="3" ry="2" fill="#dff1ff" stroke="#9cc5e6" stroke-width=".6"/><ellipse cx="8" cy="10" rx="5.4" ry="3.8" fill="#f5c518"/><path d="M6 6.6V13.4M9 6.4V13.6M12 7.6V12.4" stroke="#2a2a2a" stroke-width="1.3"/><circle cx="3.2" cy="10" r=".8" fill="#2a2a2a"/>'},
 {id:'bird',n:'צִפּוֹר',d:v=>'<ellipse cx="8" cy="9" rx="5.4" ry="4.6" fill="#4aa3df"/><circle cx="11.5" cy="5.5" r="3" fill="#4aa3df"/><path d="M14 5.2L16 6L14 6.8Z" fill="#f5a623"/><circle cx="12" cy="5" r=".7" fill="#222"/><path d="M3 9Q1 8 1 6Q4 7 5 9Z" fill="#2f7fb8"/><path d="M6 8Q9 7 10 11Q7 12 6 8Z" fill="#7cc2ee"/><path d="M7 13.5V15M10 13.5V15" stroke="#f5a623" stroke-width="1"/>'}];
const NK=G.KINDS.length,MAXN=9999,SAY=k=>k.n+'! זֶה בָּא לַגַּן שֶׁלְּךָ כִּי סִיַּמְתָּ מְשִׂימָה.';
/* the week journey: Sunday to Saturday (as trip.js: 1970-01-01 was a Thursday); the goal is 5 animals */
const GOAL=5,ANIMALS=['butterfly','snail','ladybug','bee','bird'],FOUND=['','אַחַת','שְׁתַּיִם','שָׁלוֹשׁ','אַרְבַּע'];
G.weekNo=d=>{const [y,m,dd]=String(d).split('-').map(Number);return Math.floor((Date.UTC(y,m-1,dd)/864e5+4)/7);};
const WSAY=a=>a>=GOAL?'כָּל הַכָּבוֹד! מָצָאתָ חָמֵשׁ חַיּוֹת בַּגַּן הַשָּׁבוּעַ.':'הַמַּטָּרָה שֶׁל הַשָּׁבוּעַ: לִמְצֹא חָמֵשׁ חַיּוֹת בַּגַּן. '+(a>0?'מָצָאתָ כְּבָר '+FOUND[a]+'.':'בּוֹא נִמְצָא!');
G.says=()=>G.KINDS.map(SAY).concat([0,1,2,3,4,GOAL].map(WSAY));
T.addSay&&T.addSay(G.says());
G.weekSay=()=>WSAY(G.get().a);
G.animal=i=>ANIMALS.includes(G.kind(i).id);
G.kind=i=>G.KINDS[((i|0)%NK+NK)%NK];
G.say=i=>SAY(G.kind(i));
G.get=()=>{let g=O.save.garden;if(!g||typeof g!=='object'||Array.isArray(g))g=O.save.garden={n:0,d:'',c:[],s:0,w:0,a:0};
  g.w=Math.max(0,+g.w|0);g.a=Math.max(0,Math.min(GOAL,+g.a|0));g.n=Math.max(0,Math.min(MAXN,+g.n|0));g.s=Math.max(0,Math.min(g.n,+g.s|0));if(typeof g.d!=='string')g.d='';if(!Array.isArray(g.c))g.c=[];g.c=g.c.filter(x=>typeof x==='string').slice(-200);return g;};
/* count the finished steps of the daily path: a step is counted once (day + the mission id + its place among equal ids), also if the path later changes.
   Only done===1 is finished; done=2 is put aside (the parent's 'new day' and 'skip now', the kid's skip) and adds nothing, until it is really played (then 1) */
G.sync=()=>{const dl=T.S().daily;if(!dl||!Array.isArray(dl.t)||!Array.isArray(dl.done)||typeof dl.d!=='string')return 0;
  const g=G.get();if(dl.d<g.d)return 0;if(dl.d!==g.d){g.d=dl.d;g.c=[];}
  const wn=G.weekNo(dl.d);if(g.w!==wn){g.w=wn;g.a=0;}/* a new week starts empty, quietly */
  const seen={};let add=0;dl.t.forEach((id,j)=>{const k=id+'#'+(seen[id]=(seen[id]||0)+1);if(dl.done[j]===1&&!g.c.includes(k)&&g.n+add<MAXN){g.c.push(k);if(G.animal(g.n+add)&&g.a<GOAL)g.a++;add++;}});
  if(add){g.n+=add;O.persist();}return add;};
/* the shore strip: the newest items (up to 24 in 8 columns, then smaller and more); the new ones (not yet seen) pop */
const PH=11;/* the path row above the items */
G.H=(n)=>n?Math.ceil(n/G.cols(n))*G.cell(n)+6+PH:0;
G.cols=n=>n<=16?8:n<=36?12:16;G.cell=n=>120/G.cols(n);
G.shown=n=>Math.min(n,G.cols(n)*3);
/* the path: 5 stones in a row on the shore; a found animal turns its stone gold with a small foot-print dot */
G.path=a=>{let s='<g class="gw" data-w="1"><rect x="0" y="91" width="120" height="'+PH+'" fill="transparent"/><path d="M14 96.5H106" stroke="#c9a56b" stroke-width="1.4" stroke-dasharray="2 2"/>';
  for(let q=0;q<GOAL;q++){const on=q<a;s+='<circle class="'+(on?'on':'')+'" cx="'+(14+q*23)+'" cy="96.5" r="4.2" fill="'+(on?'#ffd34d':'#e9dcc0')+'" stroke="'+(on?'#b88a00':'#b79b6a')+'" stroke-width=".9"/>';}
  return s+'</g>';};
G.svg=()=>{const g=G.get(),n=g.n;if(!n)return {h:0,svg:''};const c=G.cols(n),w=G.cell(n),k=G.shown(n),from=n-k,sc=w/16;let s='<g class="gd">'+G.path(g.a);
  for(let q=0;q<k;q++){const i=from+q,r=Math.floor(q/c),x=(q%c)*w,y=92+3+PH+r*w,kd=G.kind(i);
    s+='<g class="gi'+(i>=g.s?' nw':'')+'" data-g="'+i+'" transform="translate('+x.toFixed(1)+' '+y.toFixed(1)+') scale('+sc.toFixed(3)+')"><rect width="16" height="16" fill="transparent"/><g class="gin">'+kd.d(Math.floor(i/NK)%4)+'</g></g>';}
  g.s=n;return {h:G.H(n)+3,svg:s+'</g>'};};
document.addEventListener('click',e=>{const w=e.target.closest&&e.target.closest('#sHome .hship .gw');if(w){e.stopPropagation();O.sfx&&O.sfx.pop&&O.sfx.pop(2);const t=G.weekSay();window.SHIP&&window.SHIP.talk?window.SHIP.talk(t):O.say(T.spk(t));return;}
  const it=e.target.closest&&e.target.closest('#sHome .hship .gi');if(!it)return;e.stopPropagation();
  O.sfx&&O.sfx.pop&&O.sfx.pop(2);const t=G.say(+it.dataset.g);window.SHIP&&window.SHIP.talk?window.SHIP.talk(t):O.say(T.spk(t));},true);
})();
