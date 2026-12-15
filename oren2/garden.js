/* ===== MY GARDEN (#1009, idea 2 of #673): every finished mission adds one seed, plant or small animal to ONE lasting place =====
   No coins. It lives INSIDE the ship's picture on home (#391): the ship floats on the sea, the garden grows on the shore strip
   under it, in the same box, with the same tap (SHIP.el calls GARDEN.svg()). No second panel, no new button.
   save.garden = {n: items so far 0..9999, d: the day of the daily path counted, c: its steps already counted, s: items already seen,
                  w: the week number of the weekly goal, a: animals found that week 0..5, k: stickers so far 0..9999, kd: the day of the last sticker};
   #1023 week journey (idea 22 of #673): ONE goal a week, 'find 5 animals' (the 5 animal kinds of the garden), a path of 5 stones on the shore strip
   (same picture, same tap, no new button). A new week starts at 0 without a word: no streak, no failure, nothing shown for a missed week.
   old or broken saves = an empty garden. Item i is always the same: kind KINDS[i % 11], colour variant floor(i/11) % 4.
   #1024 living sticker album (idea 21): one original sticker per finished day (the day-end card), kept in save.garden.k (count) and .kd (the day of the last one),
   so it syncs and merges with the garden. Sticker i is always STICKERS[i % 12] with the border colour floor(i/12) % 4. The album is a small book in the garden strip
   (inside the ship's picture, its own thin row under the week path's stones, no new home button); a tap opens the album. No diamonds at the day's end: the sticker is the day-end reward.
   GARDEN.award() the day's sticker or null   GARDEN.open() the album   GARDEN.cardHTML/newSay  the day-end card   GARDEN.albumSays()  every kid sentence (pregen)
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
 {id:'butterfly',an:1,n:'פַּרְפָּר',d:v=>'<ellipse cx="4.5" cy="6" rx="3.6" ry="3" fill="'+COL[v]+'"/><ellipse cx="11.5" cy="6" rx="3.6" ry="3" fill="'+COL[v]+'"/><ellipse cx="5.5" cy="11" rx="2.6" ry="2.2" fill="'+COL[(v+1)%4]+'"/><ellipse cx="10.5" cy="11" rx="2.6" ry="2.2" fill="'+COL[(v+1)%4]+'"/><rect x="7.3" y="3" width="1.4" height="11" rx=".7" fill="#4a3a2a"/><path d="M7.5 3L5.5 1M8.5 3L10.5 1" stroke="#4a3a2a" stroke-width=".7"/>'},
 {id:'mushroom',n:'פִּטְרִיָּה',d:v=>'<rect x="6" y="9" width="4" height="6" rx="1.5" fill="#f5e9d3"/><path d="M1.5 10Q8 -1 14.5 10Z" fill="#d6453d"/><circle cx="5.5" cy="7.5" r="1" fill="#fff"/><circle cx="9.5" cy="5.5" r="1.2" fill="#fff"/><circle cx="11.5" cy="8.5" r=".8" fill="#fff"/>'},
 {id:'snail',an:1,n:'חִלָּזוֹן',d:v=>'<path d="M1.5 14Q1 11 4 11H12Q14 11 14.5 14Z" fill="#d9b58a"/><circle cx="9" cy="8.5" r="4.6" fill="#c0603b" stroke="#7a3a1f" stroke-width=".8"/><circle cx="9" cy="8.5" r="2.2" fill="none" stroke="#7a3a1f" stroke-width=".8"/><path d="M3 11L2 7M5 11L5.5 7" stroke="#8a6a44" stroke-width=".9"/>'},
 {id:'ladybug',an:1,n:'פָּרַת מֹשֶׁה רַבֵּנוּ',d:v=>'<circle cx="8" cy="3.5" r="2.4" fill="#2a2a2a"/><ellipse cx="8" cy="10" rx="5.6" ry="5" fill="#e03a3a"/><path d="M8 5V15" stroke="#2a2a2a" stroke-width=".9"/><circle cx="5.5" cy="9" r="1.1" fill="#2a2a2a"/><circle cx="10.5" cy="9" r="1.1" fill="#2a2a2a"/><circle cx="6" cy="12.5" r=".9" fill="#2a2a2a"/><circle cx="10" cy="12.5" r=".9" fill="#2a2a2a"/>'},
 {id:'tree',n:'עֵץ קָטָן',d:v=>'<rect x="6.8" y="9" width="2.4" height="6" fill="#7a5230"/><circle cx="8" cy="6" r="5.2" fill="#3f9f3f"/><circle cx="5.5" cy="7.5" r="3" fill="#4fae4f"/><circle cx="10.5" cy="4.5" r="1" fill="'+COL[v]+'"/><circle cx="6" cy="4" r="1" fill="'+COL[v]+'"/>'},
 {id:'bee',an:1,n:'דְּבוֹרָה',d:v=>'<ellipse cx="5" cy="5" rx="3" ry="2" fill="#dff1ff" stroke="#9cc5e6" stroke-width=".6"/><ellipse cx="10" cy="4.5" rx="3" ry="2" fill="#dff1ff" stroke="#9cc5e6" stroke-width=".6"/><ellipse cx="8" cy="10" rx="5.4" ry="3.8" fill="#f5c518"/><path d="M6 6.6V13.4M9 6.4V13.6M12 7.6V12.4" stroke="#2a2a2a" stroke-width="1.3"/><circle cx="3.2" cy="10" r=".8" fill="#2a2a2a"/>'},
 {id:'bird',an:1,n:'צִפּוֹר',d:v=>'<ellipse cx="8" cy="9" rx="5.4" ry="4.6" fill="#4aa3df"/><circle cx="11.5" cy="5.5" r="3" fill="#4aa3df"/><path d="M14 5.2L16 6L14 6.8Z" fill="#f5a623"/><circle cx="12" cy="5" r=".7" fill="#222"/><path d="M3 9Q1 8 1 6Q4 7 5 9Z" fill="#2f7fb8"/><path d="M6 8Q9 7 10 11Q7 12 6 8Z" fill="#7cc2ee"/><path d="M7 13.5V15M10 13.5V15" stroke="#f5a623" stroke-width="1"/>'}];
/* #1024 12 original stickers, 16x16 each, drawn inside a white card with a coloured border (the border changes on a second round) */
G.STICKERS=[
 {id:'moon',n:'יָרֵחַ',d:'<path d="M10 3Q4 4 4 9Q4 14 10 14Q6 11 6.5 8Q7 5 10 3Z" fill="#f2d24a" stroke="#c9a41f" stroke-width=".6"/><circle cx="11" cy="5" r=".8" fill="#f2d24a"/><circle cx="12.5" cy="9" r=".6" fill="#f2d24a"/>'},
 {id:'sun',n:'שֶׁמֶשׁ',d:'<g stroke="#f5a623" stroke-width="1.1"><path d="M8 1.5V3M8 13V14.5M1.5 8H3M13 8H14.5M3.4 3.4L4.4 4.4M11.6 11.6L12.6 12.6M3.4 12.6L4.4 11.6M11.6 4.4L12.6 3.4"/></g><circle cx="8" cy="8" r="3.4" fill="#ffd23f"/><circle cx="7" cy="7.5" r=".5" fill="#7a4a10"/><circle cx="9.2" cy="7.5" r=".5" fill="#7a4a10"/><path d="M6.8 9.3Q8 10.4 9.3 9.3" fill="none" stroke="#7a4a10" stroke-width=".6"/>'},
 {id:'star',n:'כּוֹכָב',d:'<path d="M8 2L9.6 6.2L14 6.4L10.5 9.2L11.7 13.5L8 11L4.3 13.5L5.5 9.2L2 6.4L6.4 6.2Z" fill="#ffd23f" stroke="#e0a21a" stroke-width=".7" stroke-linejoin="round"/>'},
 {id:'rocket',n:'טִיל',d:'<path d="M8 1.5Q11.5 4 11 10H5Q4.5 4 8 1.5Z" fill="#f2f2f2" stroke="#9aa5b1" stroke-width=".6"/><circle cx="8" cy="6" r="1.4" fill="#4aa3df"/><path d="M5 8L3 11L5.2 10.4ZM11 8L13 11L10.8 10.4Z" fill="#e04848"/><path d="M6.5 10.5Q8 14.5 9.5 10.5Z" fill="#f5a623"/>'},
 {id:'rainbow',n:'קֶשֶׁת בֶּעָנָן',d:'<path d="M2 11A6 6 0 0 1 14 11" fill="none" stroke="#e04848" stroke-width="1.4"/><path d="M3.4 11A4.6 4.6 0 0 1 12.6 11" fill="none" stroke="#f5c518" stroke-width="1.4"/><path d="M4.8 11A3.2 3.2 0 0 1 11.2 11" fill="none" stroke="#4fae4f" stroke-width="1.4"/><path d="M6.2 11A1.8 1.8 0 0 1 9.8 11" fill="none" stroke="#4aa3df" stroke-width="1.4"/><ellipse cx="3" cy="12" rx="2.4" ry="1.5" fill="#fff" stroke="#c9dcee" stroke-width=".5"/><ellipse cx="13" cy="12" rx="2.4" ry="1.5" fill="#fff" stroke="#c9dcee" stroke-width=".5"/>'},
 {id:'fish',n:'דָּג',d:'<path d="M3 8Q7 2.5 12 8Q7 13.5 3 8Z" fill="#f58a3a" stroke="#c25d1a" stroke-width=".6"/><path d="M11.5 8L14.5 5.2V10.8Z" fill="#f58a3a" stroke="#c25d1a" stroke-width=".6"/><circle cx="5.6" cy="7" r=".7" fill="#222"/><path d="M8 5.2Q9 8 8 10.8" fill="none" stroke="#fff" stroke-width=".8"/>'},
 {id:'whale',n:'לִוְיָתָן',d:'<path d="M2 9Q2 4.5 8 4.5Q13 4.5 14 8L15 6.5Q15 10 13 11.5Q9 13.5 4 12Q2 11 2 9Z" fill="#4a8fd6" stroke="#2f6aa8" stroke-width=".6"/><path d="M3 11Q8 13 12.5 11.4Q8 12 3 11Z" fill="#cfe6fb"/><circle cx="5" cy="8" r=".7" fill="#222"/><path d="M6.5 4.3Q6 2.5 4.8 2.2M6.5 4.3Q7.2 2.4 8.6 2.4" fill="none" stroke="#7cc2ee" stroke-width=".7"/>'},
 {id:'owl',n:'יַנְשׁוּף',d:'<path d="M4 3L6 4.6H10L12 3V9Q12 14 8 14Q4 14 4 9Z" fill="#a8764a" stroke="#6b4423" stroke-width=".6"/><circle cx="6.2" cy="7" r="2" fill="#fff"/><circle cx="9.8" cy="7" r="2" fill="#fff"/><circle cx="6.2" cy="7" r=".9" fill="#222"/><circle cx="9.8" cy="7" r=".9" fill="#222"/><path d="M7.2 8.6L8 10L8.8 8.6Z" fill="#f5a623"/><path d="M5.5 11.5Q8 13 10.5 11.5" fill="none" stroke="#d9b58a" stroke-width=".8"/>'},
 {id:'fox',n:'שׁוּעָל',d:'<path d="M2.5 2.5L6 5Q8 4.5 10 5L13.5 2.5Q14 7 12.6 10Q10.5 14 8 14Q5.5 14 3.4 10Q2 7 2.5 2.5Z" fill="#ee7d2d" stroke="#b0541a" stroke-width=".6"/><path d="M5 9Q8 8 11 9Q10 13.4 8 13.4Q6 13.4 5 9Z" fill="#fff"/><circle cx="5.7" cy="7.2" r=".7" fill="#222"/><circle cx="10.3" cy="7.2" r=".7" fill="#222"/><circle cx="8" cy="11" r=".9" fill="#222"/>'},
 {id:'frog',n:'צְפַרְדֵּעַ',d:'<ellipse cx="8" cy="10" rx="6" ry="4.4" fill="#5fc25f" stroke="#2f8f2f" stroke-width=".6"/><circle cx="4.8" cy="5.6" r="2.2" fill="#5fc25f" stroke="#2f8f2f" stroke-width=".6"/><circle cx="11.2" cy="5.6" r="2.2" fill="#5fc25f" stroke="#2f8f2f" stroke-width=".6"/><circle cx="4.8" cy="5.6" r="1" fill="#222"/><circle cx="11.2" cy="5.6" r="1" fill="#222"/><path d="M4.8 10.4Q8 13 11.2 10.4" fill="none" stroke="#2f6a2f" stroke-width=".8"/>'},
 {id:'turtle',n:'צָב',d:'<path d="M2.5 11Q2.5 4.5 8 4.5Q13.5 4.5 13.5 11Z" fill="#4fae4f" stroke="#2f7a2f" stroke-width=".6"/><path d="M8 4.7V11M5 6Q5.4 9 4.6 11M11 6Q10.6 9 11.4 11" stroke="#2f7a2f" stroke-width=".6" fill="none"/><circle cx="14" cy="8.6" r="1.6" fill="#8fd08f" stroke="#2f7a2f" stroke-width=".5"/><circle cx="14.4" cy="8.2" r=".4" fill="#222"/><path d="M4 11V13.2M7 11V13.2M10 11V13.2" stroke="#8fd08f" stroke-width="1.4"/>'},
 {id:'penguin',n:'פִּינְגְּוִין',d:'<ellipse cx="8" cy="9" rx="4.6" ry="5.4" fill="#2f3b4c"/><ellipse cx="8" cy="10" rx="3" ry="4" fill="#fff"/><circle cx="6.4" cy="6" r=".8" fill="#fff"/><circle cx="9.6" cy="6" r=".8" fill="#fff"/><circle cx="6.5" cy="6.1" r=".4" fill="#222"/><circle cx="9.5" cy="6.1" r=".4" fill="#222"/><path d="M7 7.2L8 8.6L9 7.2Z" fill="#f5a623"/><path d="M5.5 13.8H7.5M8.5 13.8H10.5" stroke="#f5a623" stroke-width="1.1"/>'}];
const NS=G.STICKERS.length,TITLE='אַלְבּוֹם הַמַּדְבֵּקוֹת',STK=k=>k.n+'! זֹאת הַמַּדְבֵּקָה שֶׁלְּךָ כִּי סִיַּמְתָּ יוֹם.',NEWS=k=>'מַדְבֵּקָה חֲדָשָׁה: '+k.n+'!';
G.stk=i=>({k:G.STICKERS[((i|0)%NS+NS)%NS],v:Math.floor(Math.max(0,i|0)/NS)%4});
G.stkSvg=i=>{const s=G.stk(i);return '<svg viewBox="0 0 16 16" aria-hidden="true"><rect x="1" y="1" width="14" height="14" rx="3.2" fill="#fff" stroke="'+COL[s.v]+'" stroke-width="1.6"/><g transform="translate(2.4 2.4) scale(.7)">'+s.k.d+'</g></svg>';};
G.stkSay=i=>STK(G.stk(i).k);
G.albumSays=()=>[TITLE,...G.STICKERS.map(STK),...G.STICKERS.map(NEWS)];
T.addSay&&T.addSay(G.albumSays());
const NK=G.KINDS.length,MAXN=9999,SAY=k=>k.n+'! זֶה בָּא לַגַּן שֶׁלְּךָ כִּי סִיַּמְתָּ מְשִׂימָה.';
/* the week journey: Sunday to Saturday (weekNo is trip.js's: 1970-01-01 was a Thursday); the goal is 5 animals */
const GOAL=5,FOUND=['','אַחַת','שְׁתַּיִם','שָׁלוֹשׁ','אַרְבַּע'];
G.weekNo=d=>window.TRIP.weekNo(d);/* #4025 one copy: trip.js (loaded before this file) */
const WSAY=a=>a>=GOAL?'כָּל הַכָּבוֹד! מָצָאתָ חָמֵשׁ חַיּוֹת בַּגַּן הַשָּׁבוּעַ.':'הַמַּטָּרָה שֶׁל הַשָּׁבוּעַ: לִמְצֹא חָמֵשׁ חַיּוֹת בַּגַּן. '+(a>0?'מָצָאתָ כְּבָר '+FOUND[a]+'.':'בּוֹא נִמְצָא!');
G.says=()=>G.KINDS.map(SAY).concat([0,1,2,3,4,GOAL].map(WSAY));
T.addSay&&T.addSay(G.says());
G.wk=()=>{const g=G.get();return g.w===G.weekNo(O.today())?g.a:0;};/* #4051 the week count, 0 when it is from another week (daily path off) */
G.weekSay=()=>WSAY(G.wk());
G.animal=i=>!!G.kind(i).an;
G.kind=i=>G.KINDS[((i|0)%NK+NK)%NK];
G.say=i=>SAY(G.kind(i));
G.get=()=>{let g=O.save.garden;if(!g||typeof g!=='object'||Array.isArray(g))g=O.save.garden={n:0,d:'',c:[],s:0,w:0,a:0,k:0,kd:''};
  g.w=Math.max(0,+g.w|0);g.a=Math.max(0,Math.min(GOAL,+g.a|0));g.n=Math.max(0,Math.min(MAXN,+g.n|0));g.s=Math.max(0,Math.min(g.n,+g.s|0));if(typeof g.d!=='string')g.d='';if(!Array.isArray(g.c))g.c=[];g.c=g.c.filter(x=>typeof x==='string').slice(-200);
  g.k=Math.max(0,Math.min(MAXN,+g.k|0));if(typeof g.kd!=='string')g.kd='';return g;};/* #1024 the stickers: k = how many, kd = the day of the last one (not a/w: those are the week journey) */
/* count the finished steps of the daily path: a step is counted once (day + the mission id + its place among equal ids), also if the path later changes.
   Only done===1 is finished; done=2 is put aside (the parent's 'new day' and 'skip now', the kid's skip) and adds nothing, until it is really played (then 1) */
G.sync=()=>{const dl=T.S().daily;if(!dl||!Array.isArray(dl.t)||!Array.isArray(dl.done)||typeof dl.d!=='string')return 0;
  const g=G.get();if(dl.d<g.d)return 0;if(dl.d!==g.d){g.d=dl.d;g.c=[];}
  const wn=G.weekNo(dl.d);if(g.w!==wn){g.w=wn;g.a=0;}/* a new week starts empty, quietly */
  const seen={};let add=0;dl.t.forEach((id,j)=>{const k=id+'#'+(seen[id]=(seen[id]||0)+1);if(dl.done[j]===1&&!g.c.includes(k)&&g.n+add<MAXN){g.c.push(k);if(G.animal(g.n+add)&&g.a<GOAL)g.a++;add++;}});
  if(add){g.n+=add;O.persist();}return add;};
/* the shore strip: the newest items (up to 24 in 8 columns, then smaller and more); the new ones (not yet seen) pop */
const PH=11,BH=19;/* the path row above the items; #1024 the album book's own row, under the path stones and above the items */
G.H=(n,k)=>(n?Math.ceil(n/G.cols(n))*G.cell(n)+6+PH:0)+(k?BH:0);
G.cols=n=>n<=16?8:n<=36?12:16;G.cell=n=>120/G.cols(n);
G.shown=n=>Math.min(n,G.cols(n)*3);
/* the path: 5 stones in a row on the shore; a found animal turns its stone gold */
G.path=a=>{let s='<g class="gw"><rect x="0" y="91" width="120" height="'+PH+'" fill="transparent"/><path d="M14 96.5H106" stroke="#c9a56b" stroke-width="1.4" stroke-dasharray="2 2"/>';
  for(let q=0;q<GOAL;q++){const on=q<a;s+='<circle class="'+(on?'on':'')+'" cx="'+(14+q*23)+'" cy="96.5" r="4.2" fill="'+(on?'#ffd34d':'#e9dcc0')+'" stroke="'+(on?'#b88a00':'#b79b6a')+'" stroke-width=".9"/>';}
  return s+'</g>';};
G.book=y=>'<g class="gbk" data-album="1" role="img" aria-label="'+TITLE+'" transform="translate(98 '+y+') scale(1.35)"><rect width="15" height="13" fill="transparent"/><path d="M1.5 2H13.5V11.5H1.5Z" fill="#d9534f" stroke="#8a2b27" stroke-width=".7"/><path d="M3 3.4H12.5V10.4H3Z" fill="#fff4d6"/><path d="M7.8 4.2L8.5 5.8L10.2 5.9L8.9 7L9.3 8.7L7.8 7.8L6.3 8.7L6.7 7L5.4 5.9L7.1 5.8Z" fill="#ffd23f" stroke="#e0a21a" stroke-width=".3"/></g>';
G.svg=()=>{const g=G.get(),n=g.n,st=g.k;if(!n&&!st)return {h:0,svg:''};const c=G.cols(n),w=G.cell(n),k=G.shown(n),from=n-k,sc=w/16,pt=n?PH:0,top=92+3+pt+(st?BH:0);
  let s='<g class="gd">'+(n?G.path(G.wk()):'')+(st?G.book(92+1+pt):'');
  for(let q=0;q<k;q++){const i=from+q,r=Math.floor(q/c),x=(q%c)*w,y=top+r*w,kd=G.kind(i);
    s+='<g class="gi'+(i>=g.s?' nw':'')+'" data-g="'+i+'" transform="translate('+x.toFixed(1)+' '+y.toFixed(1)+') scale('+sc.toFixed(3)+')"><rect width="16" height="16" fill="transparent"/><g class="gin">'+kd.d(Math.floor(i/NK)%4)+'</g></g>';}
  g.s=n;return {h:G.H(n,st)+3,svg:s+'</g>'};};
/* #1024 the day's sticker: one per finished day (the day-end card), then the album */
G.award=()=>{const g=G.get(),d=O.today();if(g.kd===d||g.k>=MAXN)return null;g.k++;g.kd=d;O.persist();return g.k-1;};
G.newSay=i=>i==null?'':NEWS(G.stk(i).k);
G.cardHTML=i=>i==null?'':'<div class="stknew"><span class="stk">'+G.stkSvg(i)+'</span><b class="stkn">'+NEWS(G.stk(i).k)+'</b></div>';
G.open=()=>{const g=G.get(),ov=O.$('#ov');ov.hidden=false;ov.innerHTML='<div class="card alb"><h2>'+TITLE+'</h2></div>';const c=ov.firstChild,gr=O.h('div','albg');
  for(let i=0;i<g.k;i++){const b=O.h('button','stk',G.stkSvg(i));b.dataset.i=i;b.setAttribute('aria-label',G.stk(i).k.n);
    b.onclick=()=>{O.sfx&&O.sfx.pop&&O.sfx.pop(2);O.say(T.spk(G.stkSay(i)));};gr.appendChild(b);}
  c.appendChild(gr);const x=O.h('button','albx','✕');x.setAttribute('aria-label','סגור');x.onclick=()=>{O.sfx&&O.sfx.pop&&O.sfx.pop(1);ov.hidden=true;ov.innerHTML='';};c.appendChild(x);
  O.say(T.spk(TITLE));};
document.addEventListener('click',e=>{const bk=e.target.closest&&e.target.closest('#sHome .hship .gbk');if(!bk)return;e.stopPropagation();O.sfx&&O.sfx.pop&&O.sfx.pop(2);G.open();},true);
document.addEventListener('click',e=>{const w=e.target.closest&&e.target.closest('#sHome .hship .gw');if(w){e.stopPropagation();O.sfx&&O.sfx.pop&&O.sfx.pop(2);const t=G.weekSay();window.SHIP&&window.SHIP.talk?window.SHIP.talk(t):O.say(T.spk(t));return;}
  const it=e.target.closest&&e.target.closest('#sHome .hship .gi');if(!it)return;e.stopPropagation();
  O.sfx&&O.sfx.pop&&O.sfx.pop(2);const t=G.say(+it.dataset.g);window.SHIP&&window.SHIP.talk?window.SHIP.talk(t):O.say(T.spk(t));},true);
})();
