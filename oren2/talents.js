/* ===== עִיר הַכִּשְׁרוֹנוֹת — talents city (injected into index.html by build) ===== */
(()=>{'use strict';
const O=window.OREN;if(!O)return;
const {h,$,pick,shuffle,ICON,SPR,sprite}=O;
const HARD_MS=10000;/* a right answer slower than this counts as "hard" for the friend */
const sfx=O.sfx;const D=O.D;
/* #432 a missing field or one of the wrong type (an old or damaged save) gets its blank value */
const isObj=x=>!!x&&typeof x==='object'&&!Array.isArray(x);
const S=()=>{const s=O.save;for(const k of ['tl','time'])if(!isObj(s[k]))s[k]={};for(const k of ['mood','jar','art','tunes'])if(!Array.isArray(s[k]))s[k]=[];if(!isObj(s.set))s.set={hide:{}};if(!isObj(s.set.hide))s.set.hide={};if(!isObj(s.typ))s.typ={best:{},c:{}};if(!isObj(s.bd)||!Array.isArray(s.bd.ids))s.bd={d:'',ids:[]};return s;};/* #3190 bd = the quests finished today (their gems are paid once a day) */
const paid=id=>{const b=S().bd;return b.d===O.today()&&b.ids.includes(id);};
const today=O.today;
/* #634 a path mission has its full length (the #394 short scenes of 4 questions are gone: "too short") */
const L_=t=>`<span class="ltr">${t}</span>`;
const nb=n=>`<b>${n}</b>`;
const nk=(out,src,how)=>window.__nikKeep?window.__nikKeep(out,src,how):out;   /* #5760 */
const plainHe=s=>nk(String(s).replace(/<[^>]+>/g,' ').replace(/[֑-ׇ]/g,'').replace(/\s+/g,' ').trim(),s,'\u2062');
/* what the voice says: full spelling (מִלָּה → מילה), not nikud just stripped (מלה), #405 */
/* spoken(), not spk(): spk() only strips tags and keeps the nikud; a quiz prompt must be spelled out in full for the voice (__fullSpell), digits kept as digits (#544) */
const spoken=s=>window.__fullSpell?nk(window.__fullSpell(String(s).replace(/\d/g,d=>String.fromCharCode(0xE000+ +d))).replace(/[\uE000-\uE009]/g,c=>c.charCodeAt(0)-0xE000),s,'\u2064'):plainHe(s);   /* digits stay digits: the voice worker reads them (gender, + − ×) */
/* text for the voice: keep the nikud (the voice layer turns it into full spelling) */
const spk=s=>String(s).replace(/<[^>]+>/g,' ').replace(/\s+/g,' ').trim();
/* #266 on a screen where the kid chooses, the voice names the choices: "א, ב, אוֹ ג." (the labels as shown, with nikud) */
/* The opening and every choice are separate clips (SEP, split by the core's ttsParts), each a fixed text,
   so pregen makes them all in advance: T.choiceList() is every such clip (talents' own + what each module registers). */
const SEP='\u2063',CHOICES=new Set(),lab=x=>spk(x).replace(/[.!?…:]+$/,'');
const addChoices=a=>a.forEach(x=>{x=lab(x);if(x){CHOICES.add(x);CHOICES.add('אוֹ '+x);}});
const addSay=a=>a.forEach(x=>{x=spk(x);if(x)CHOICES.add(x);});
const orList=a=>{a=[...new Set(a.map(lab).filter(Boolean))];if(a.length>1)a[a.length-1]='אוֹ '+a[a.length-1];return a.length?SEP+a.join(SEP):'';};
const choiceList=()=>{addChoices(BUILD.map(b=>b.name).concat(Object.values(ACT).map(a=>a.name),GROUPS.map(g=>g.n)));
  addSay(GROUPS.map(g=>g.n+'.').concat(BUILD.map(b=>b.name+(b.blurb?'. '+b.blurb:''))));return [...CHOICES];};
const choiceSay=(root,sel)=>root?orList([...root.querySelectorAll(sel)].filter(x=>!x.closest('[hidden]')).map(x=>x.textContent)):'';
/* #435 a question that does not test reading (a flag per activity: T.quiz o.readAns, default: not a reading id): after the question the
   voice reads the answers one by one ("א, ב, אוֹ ג", each its own clip, as on the choice screens), the answer being said is lit (.rdlit).
   ansSay(row,labels) marks the row (data-ra) and returns the clips to put after the question; '' when an answer has no word or number
   (a picture): then nothing is read or lit. The light follows the voice (the core's 'vpart' at each clip) and goes out when it ends or is hushed. */
const READ_ACT=/^(read-|story-|rb2-|nik-|snd-|eng-)/;
const raN=s=>spk(s).replace(/[\u0591-\u05C7]/g,'').replace(/^או\s+/,'').replace(/[^\p{L}\p{N}]+/gu,'');
const ansSay=(row,a)=>{a=(a||[]).map(lab);if(O.readHelp&&!O.readHelp().ans)return '';/* #613 the parent may turn it off */if(!row||a.length<2||!a.every(x=>/[א-ת0-9]/.test(x)))return '';row.dataset.ra=1;return orList(a);};
let raRow=null,raPtr=0;
const unlit=()=>{raPtr=0;document.querySelectorAll('.chb.rdlit').forEach(b=>b.classList.remove('rdlit'));};
/* #1412 the answers are read in order, so a clip lights only the answer that is NEXT in the row: a question clip equal to a later answer's label
   no longer lights it. A clip equal to the first answer restarts the order (the question could be that word; the real first answer then relights it). */
O.on('vpart',t=>{const k=raN(t);if(!k)return unlit();const bs=[...document.querySelectorAll('.chs[data-ra] .chb')];if(!bs.length)return unlit();
  const row=bs[0].parentNode;if(row!==raRow){raRow=row;raPtr=0;}
  let i=-1;if(raN(bs[0].textContent)===k)i=0;else if(bs[raPtr]&&raN(bs[raPtr].textContent)===k)i=raPtr;
  if(i<0)return unlit();raPtr=i+1;bs.forEach((b,j)=>b.classList.toggle('rdlit',j===i));});
O.on('voice',on=>{if(!on)unlit();});
addChoices([...Array(101).keys()].map(String));   /* number answers (word math, number series): every clip in pregen */

/* ---------- extra pixel sprites ---------- */
const P=(rows,pal)=>sprite(rows,pal);
const X={
  sun:P(['Y...Y...Y','.Y.YYY.Y.','..YYYYY..','.YYOOOYY.','YYOOOOOYY','.YYOOOYY.','..YYYYY..','.Y.YYY.Y.','Y...Y...Y'],{Y:'#ffcf4d',O:'#ffe27a'}),
  moon:P(['..MMMM..','.MMMM...','MMMM....','MMM.....','MMM.....','MMMM....','.MMMM...','..MMMM..'],{M:'#fff1a8'}),
  ball:P(['..BBRR..','.BBBRRR.','BBBWWRRR','BBWWWWRR','YYWWWWGG','YYYWWGGG','.YYYGGG.','..YYGG..'],{B:'#3a8fc4',R:'#e4572e',Y:'#ffd166',G:'#4fae4f',W:'#ffffff'}),
  car:P(['...RRRRR....','..RWWRWWR...','.RRRRRRRRRR.','RRRRRRRRRRRR','RRRRRRRRRRRY','.KK.....KK..','.KK.....KK..'],{R:'#e4572e',W:'#bfe6f5',K:'#2b2b2b',Y:'#ffd166'}),
  bird:P(['....BB...','...BBBB..','..BBKBBOO','BBBBBBB..','.BBBBBB..','..BBBB...','...O.O...'],{B:'#3a8fc4',K:'#1d2631',O:'#f28c28'}),
  cake:P(['...RR...','.IIIIII.','IIPIIPII','BBBBBBBB','PPPPPPPP','BBBBBBBB','BBBBBBBB'],{R:'#e63946',I:'#ffffff',P:'#ff9cc2',B:'#c68b59'}),
  apple:P(['....S...','...SGG..','.RRRRRR.','RrRRRRRR','RrRRRRRR','RRRRRRRR','.RRRRRR.','..RR.RR.'],{S:'#6b4423',G:'#52b788',R:'#e63946',r:'#ff9a9a'}),
  fish:P(['..BBBB..B','.BbbbbBBB','BEbbbbbB.','BbbbbbbB.','.BbbbbBBB','..BBBB..B'],{B:'#3d8fd1',b:'#8cc8f2',E:'#1b1b1b'}),
  bookS:P(['.RRRRRR.','RRRRRRRW','RRYYRRRW','RRRRRRRW','RRRRRRRW','RRRRRRRW','RRRRRRRW','.RRRRRRW'],{R:'#c0392b',Y:'#ffd166',W:'#fffaf0'}),
  hat:P(['...BBBB...','...BBBB...','...BBBB...','...RRRR...','BBBBBBBBBB','.BBBBBBBB.'],{B:'#2b2b3a',R:'#e4572e'}),
  boat:P(['.....W......','.....WW.....','.....WWW....','.....WWWW...','.....P......','BBBBBBBBBBBB','.BBBBBBBBBB.','..BBBBBBBB..'],{W:'#ffffff',P:'#5a5f66',B:'#94613a'}),
  key:P(['.YYY......','Y...Y.....','Y...YYYYYY','Y...Y..Y.Y','.YYY......'],{Y:'#e9b949'}),
  heart:P(['.RR.RR.','RRRRRRR','RRRRRRR','.RRRRR.','..RRR..','...R...'],{R:'#e4572e'}),
  cup:P(['BBBBBB..','BBBBBBBB','BBBBBB.B','BBBBBB.B','BBBBBBBB','BBBBBB..','.BBBB...'],{B:'#3a8fc4'}),
  egg:P(['..WW..','.WWWW.','.WWWW.','WWWWWW','WWWWWW','WWWWWW','.WWWW.','..WW..'],{W:'#fffaf0'}),
  shoe:P(['..RR......','..RRR.....','..RRRRRR..','RRRRRRRRRR','WWWWWWWWWW'],{R:'#e4572e',W:'#ffffff'}),
  cloud:P(['...WWW....','..WWWWW.W.','..WWWWWWW.','.WWWWWWWWW','WWWWWWWWWW','.WWWWWWWW.'],{W:'#ffffff'}),
  log:P(['.BBBBBBBB.','BbBBBBBBRR','BBBBBBBBRr','BbBBBBBBRR','.BBBBBBBB.'],{B:'#94613a',b:'#6b4423',R:'#e9c8a0',r:'#c8925a'}),
  stone:P(['..SSSS..','.SSsSSS.','SSSSSSsS','SsSSSSSS','.SSSSSS.'],{S:'#8d939a',s:'#b9bfc5'}),
  leaf:P(['.....GG','...GGGG','..GGgGG','.GGgGG.','GGgGG..','.GG....','G......'],{G:'#4fae4f',g:'#8acb68'}),
  coin:P(['.YYYY.','YYyyYY','YyYYyY','YyYYyY','YYyyYY','.YYYY.'],{Y:'#e9b949',y:'#fff1a8'}),
  nail:P(['SSSSS','..S..','..S..','..S..','..S..','..S..','...S.'],{S:'#6b737a'}),
  cork:P(['.CCCC.','CcCCcC','CCCCCC','CcCCcC','.CCCC.'],{C:'#c8925a',c:'#94613a'}),
  clip:P(['.SSSS.','S....S','S.SS.S','S.S..S','S.S..S','S.SSSS','S.....','.SSSSS'],{S:'#9aa1a8'}),
  screw:P(['SSSSS','SKSKS','.SSS.','.SKS.','.SSS.','.SKS.','..S..'],{S:'#9aa1a8',K:'#5a5f66'}),
  pencil:P(['......Pk','.....PPP','....YYP.','...YYY..','..YYY...','.WYY....','WW......'],{P:'#ff9cc2',k:'#a24b6e',Y:'#ffd166',W:'#e9c8a0'}),
  magnet:P(['RR..BB','RR..BB','RR..BB','RR..BB','RRRRBB','.RRRB.'],{R:'#e4572e',B:'#3a8fc4'}),
  note:P(['....KKK','....K.K','....K..','....K..','.KKKK..','KKKKK..','.KKK...'],{K:'#23303b'}),
  flask:P(['..GG..','..GG..','..GG..','.GGGG.','GGLLGG','GLLLLG','GLLLLG','.GGGG.'],{G:'#9aa1a8',L:'#7cc35f'}),
  palette:P(['..WWWW..','.WRWWBW.','WWWWWWWW','WYWWWWW.','WWWGW...','.WWWW...'],{W:'#e9c8a0',R:'#e4572e',B:'#3a8fc4',Y:'#ffd166',G:'#4fae4f'}),
  puzzle:P(['..PP....','PPPPPP..','PPPPPPGG','.PPPPGGG','.PPPGGGG','..PPGGG.','....GG..'],{P:'#8e6fd1',G:'#3cc8bb'}),
  globe:P(['..BBBB..','.BGGBBB.','BGGGBBGB','BBGBBGGB','BBBBGGBB','BGBBBGBB','.BBGBBB.','..BBBB..'],{B:'#3a8fc4',G:'#4fae4f'}),
  keys:P(['KKKKKKKKKK','KWKWKWKWKK','KKKKKKKKKK','KWKWKWKWKK','KKKKKKKKKK','KWWWWWWWKK','KKKKKKKKKK'],{K:'#5a5f66',W:'#f4e4c1'}),
  abc:P(['.RR.BBB..GG','R..RB..BG..','RRRRBBB.G..','R..RB..BG..','R..RBBB..GG'],{R:'#e4572e',B:'#3a8fc4',G:'#4fae4f'}),
  jar:P(['.KKKKKK.','KCCCCCCK','.K....K.','K......K','K......K','K......K','K......K','.KKKKKK.'],{K:'#5a7f9a',C:'#c8925a'}),
  pen:P(['......K','.....KY','....KYY','...KYY.','..KYY..','.PYY...','PP.....'],{K:'#23303b',Y:'#3a8fc4',P:'#23303b'}),
  portal:P(['..PPPPPP..','.PppppppP.','PpPPPPPPpP','PpPyyyyPpP','PpPyYYyPpP','PpPyYYyPpP','PpPyyyyPpP','PpPPPPPPpP','.PppppppP.','..PPPPPP..'],{P:'#6c4fc1',p:'#b48cf2',y:'#ffd166',Y:'#fff1a8'})
};
const ALLSPR=k=>X[k]||SPR[k]||'';
const FACE=(rows,col)=>sprite(rows,{Y:col||'#ffd166',K:'#1d2631',R:'#e4572e',B:'#3a8fc4'});
const FACES={
  happy:{n:'שָׂמֵחַ',s:FACE(['...YYYY...','.YYYYYYYY.','.YYYYYYYY.','YYYKYYKYYY','YYYKYYKYYY','YYYYYYYYYY','YYKYYYYKYY','.YYKKKKYY.','.YYYYYYYY.','...YYYY...'])},
  calm:{n:'רָגוּעַ',s:FACE(['...YYYY...','.YYYYYYYY.','.YYYYYYYY.','YYYYYYYYYY','YYKKYYKKYY','YYYYYYYYYY','YYYYYYYYYY','.YYKKKKYY.','.YYYYYYYY.','...YYYY...'],'#a8e0c0')},
  excited:{n:'נִרְגָּשׁ',s:FACE(['...YYYY...','.YYYYYYYY.','.YKKYYKKY.','YYKKYYKKYY','YYYYYYYYYY','YYYKKKKYYY','YYYKRRKYYY','.YYKKKKYY.','.YYYYYYYY.','...YYYY...'],'#ffcf4d')},
  tired:{n:'עָיֵף',s:FACE(['...YYYY...','.YYYYYYYY.','.YYYYYYYY.','YYYYYYYYYY','YKKKYYKKKY','YYYYYYYYYY','YYYYYYYYYY','.YYYKKYYY.','.YYYYYYYY.','...YYYY...'],'#c9c3e6')},
  sad:{n:'עָצוּב',s:FACE(['...YYYY...','.YYYYYYYY.','.YYYYYYYY.','YYYKYYKYYY','YYYKYYKYYY','YYBYYYYYYY','YYYKKKKYYY','.YKYYYYKY.','.YYYYYYYY.','...YYYY...'],'#9ccdf5')},
  angry:{n:'כּוֹעֵס',s:FACE(['...YYYY...','.YYYYYYYY.','.YKYYYYKY.','YYYKYYKYYY','YYYKYYKYYY','YYYYYYYYYY','YYYKKKKYYY','.YKYYYYKY.','.YYYYYYYY.','...YYYY...'],'#ff8a5c')}
};

/* ---------- shared UI ---------- */
let KEY=null;
addEventListener('keydown',e=>{if($('#sTal').hidden||!KEY||!$('#ov').hidden||!$('#dlg').hidden)return;KEY(e);});
const hudT=(title,extra='')=>O.hud(`<div class="chip">${title}</div>${extra}`);
const progressBar=(i,n)=>`<div class="progress">${Array.from({length:n},(_,k)=>`<i class="pb${k<i?' on':k===i?' cur':''}"></i>`).join('')}</div>`;
const starsHTML=st=>`<div class="stars">${[0,1,2].map(k=>`<span style="animation-delay:${.3+k*.35}s">${k<st?SPR.star:SPR.starOff}</span>`).join('')}</div>`;
let JUST=null,QCUR=null,QDRY=false,RDRY=false;O.on('screen',()=>{JUST=null;RDRY=false;});/* #3190 QCUR = the running quest, QDRY = it was already paid today when it started, RDRY = the last finish was a same-day repeat *//* #2387 the mission recorded just now: the end card names only this one */
function record(id,st,extra){JUST=id;const s=S();{const was=paid(id);RDRY=was;const b=s.bd;if(b.d!==O.today()){b.d=O.today();b.ids=[];}if(!b.ids.includes(id))b.ids.push(id);if(id===QCUR&&!was)setTimeout(()=>{if(QCUR===id)QDRY=true;},0);}/* #3190 the first finish today: its own end payment right after record() still pays; from the next step on (a replay through 'again') it is dry */const c=s.tl[id]||{s:0,n:0,b:0};c.s=Math.max(c.s|0,st|0);c.n=(c.n|0)+1;if(extra&&extra.b!=null)c.b=Math.max(c.b|0,extra.b|0);s.tl[id]=c;dailyMark(id);O.persist();O.emit('tlDone',id,st|0,extra&&extra.sec!=null?{sec:extra.sec|0,sc:extra.b|0}:null);}
/* #2387 end card: ONE skill practiced (the mission just played); the one next action is the big continue button */
function skillLine(){const id=JUST;JUST=null;const n=id&&window.TAL&&window.TAL.actName?window.TAL.actName(id):'';return n?`<div class="rskill">תִּרְגַּלְתָּ: <b>${n}</b></div>`:'';}
function result(o){const ov=$('#ov');ov.hidden=false;const rdry=RDRY;RDRY=false;/* #3190 one result card per finish */
  ov.innerHTML=`<div class="card">${winHTML(o.pic)}<h2>${o.title||'כָּל הַכָּבוֹד!'}</h2>${o.sub?`<div class="sub">${o.sub}</div>`:''}${o.stars!=null?starsHTML(o.stars):''}${o.gems&&!rdry?`<div class="gain">+${o.gems} ${SPR.gem}</div>`:''}${o.extra||''}${skillLine()}</div>`;
  O.track&&O.track('res',{st:o.stars==null?-1:o.stars,gm:rdry?0:o.gems|0,ag:o.again?1:0});/* #1073 the result card: stars, gems, whether it offers "again" */
  const row=h('div','btnrow');if(o.again){const a=h('button','bigbtn plain sm',ICON.redo+'<span>שׁוּב</span>');a.dataset.act='again';a.onclick=()=>{ov.hidden=true;o.again();};row.appendChild(a);}
  const b=h('button','bigbtn',ICON.play+'<span>הַמְשֵׁךְ</span>');b.dataset.act='next';b.onclick=()=>{ov.hidden=true;if(window.TRIO)TRIO.visit(o.back);else o.back();};row.appendChild(b);ov.firstChild.appendChild(row);/* #1558 the trio may visit here */
  winRun(ov.firstChild);O.celebrate(ov.firstChild,!!(window.FRIEND&&FRIEND.chapterEnd&&FRIEND.chapterEnd()));/* #1010 the small win; #427 one fixed 2 s celebration; the big one only at a chapter end (story.js) */if(window.FRIEND)setTimeout(()=>window.FRIEND.stepCheck(),0);setTimeout(()=>b.focus(),300);}
/* #1924 one question + one answer event for a round of an activity that is not a quiz: ids and numbers only (the key is hashed by evQ; lv = the difficulty used) */
const evq=(id,key,lv)=>{try{if(O.evQ)O.evQ(id+'|'+key,{m:id,lv:lv|0});}catch(e){}};
const eva=(id,ok,lv,tr)=>{try{if(O.evAns)O.evAns(ok,{m:id,lv:lv|0,tr:tr|0});}catch(e){}};
function settleAct(id,errors,n){const st=errors<=Math.max(1,n*.1)?3:errors<=Math.max(3,n*.3)?2:1;const bonus=paid(id)?0:5+st*2;/* #3190 a repeat the same day pays nothing more */O.addGems(bonus);record(id,st);return {st,bonus};}/* #2969 the mission counts at once; the result card can come later */
function finishAct(...a){settleCard(...a)();}
/* #5928 the last round is done: the mission counts now, the returned function shows its result card (for a card that comes a moment later: he may leave before it) */
function settleCard(id,errors,n,gems,back,again,title,pic){const dry=paid(id),{st,bonus}=settleAct(id,errors,n);return ()=>result({title,stars:st,gems:dry?0:gems+bonus,back,again,pic});}
/* #5928 a delayed step (next round, card, screen, line) runs only while the kid is still on the screen it was set on. isConnected alone is not enough: setScreen only hides #sTal, its
   content stays connected after he went home; it still guards against a step whose round was already replaced on the same screen */
function stay(el,f,ms){const on=O.sameScr();return setTimeout(()=>{if(on()&&el.isConnected)f();},ms);}
/* generic multiple-choice quiz: q = {pr, opts, ans, cls, ltr, play, auto, reveal(el), explain, key, bank, bkey}
   q.bank: the item comes from a finite bank — its first answer is recorded there (LEARN.seen, key q.bkey or q.key; #360).
   o.pool: the generator draws from a finite list — the quiz keeps its own bank 'tq-<id>' and lets the learning engine choose (wrong ones back on schedule).
   o.end(err): called once after the last question, before the result.
   o.redo: a function that plays a NEW round drawn from the activity's bank (#1618): "again" calls it and the quiz is not a fixed set.
   o.lesson: lesson card id(s) (lessoncard.js, #258) shown before the first questions, once; a "show me again" button on the screen. */
/* #395 quiet adaptive difficulty: these path missions use the skill model (learn.js, skill 'a:<id>'). The level is the number of
   answer choices minus 1; its top is today's difficulty. Two wrong first answers in a row → the next questions have one choice less
   (never below 2), with no message or sound. Each first answer is recorded; the end of the round sets the level for next time. */
/* #634 no question twice in a day while new ones exist: the keys each quiz asked today (this device; a new day starts empty) */
const DAYQ={d:'',m:{}},DQK='oren-dayq';
/* per device: the 'asked today' set lives in this device's localStorage, not in the family save */
const dayQ=id=>{const d=today();if(DAYQ.d!==d){DAYQ.d=d;DAYQ.m={};try{const x=JSON.parse(localStorage.getItem(DQK)||'null');if(x&&x.d===d&&x.m)DAYQ.m=x.m;}catch(e){}}return DAYQ.m[id]=DAYQ.m[id]||[];};
const dayQAdd=(id,k)=>{const a=dayQ(id);if(a.includes(k))return;a.push(k);if(a.length>300)a.shift();try{localStorage.setItem(DQK,JSON.stringify(DAYQ));}catch(e){}};
const ADAPT={'world-flag':2,'world-ani':2,'world-il':2,'sci-body':2,'sci-animals':3};
/* #1008 'What is hiding?': an original picture (own drawing, 120x90) under one cover piece per question; a right answer opens one piece, a miss changes nothing.
   After the last question the pieces that are still shut open together, so the kid always sees the whole picture and hears what it is. */
const HK='#2b2b3a',HID=[
{n:'שׁוּעָל',s:`<path d="M92 62Q120 44 112 80Q100 82 90 72Z" fill="#f08a3c" stroke="${HK}" stroke-width="3" stroke-linejoin="round"/><path d="M110 70Q112 80 100 81Q106 76 110 70Z" fill="#fff"/><ellipse cx="62" cy="64" rx="32" ry="18" fill="#f08a3c" stroke="${HK}" stroke-width="3"/><rect x="40" y="72" width="8" height="12" fill="#8a4a1c" stroke="${HK}" stroke-width="2"/><rect x="74" y="72" width="8" height="12" fill="#8a4a1c" stroke="${HK}" stroke-width="2"/><path d="M22 34L20 8L38 24ZM44 24L58 8L56 36Z" fill="#f08a3c" stroke="${HK}" stroke-width="3" stroke-linejoin="round"/><path d="M26 28L25 16L33 25ZM48 25L54 16L53 31Z" fill="#8a4a1c"/><circle cx="40" cy="44" r="19" fill="#f08a3c" stroke="${HK}" stroke-width="3"/><ellipse cx="30" cy="52" rx="12" ry="8" fill="#fff" stroke="${HK}" stroke-width="2"/><circle cx="21" cy="51" r="3.5" fill="${HK}"/><circle cx="38" cy="40" r="3" fill="${HK}"/><circle cx="50" cy="42" r="3" fill="${HK}"/>`},
{n:'לִוְיָתָן',s:`<path d="M10 70Q60 16 108 56L118 40L114 70Q112 82 96 80Q50 92 10 70Z" fill="#4a90c9" stroke="${HK}" stroke-width="3" stroke-linejoin="round"/><path d="M16 72Q60 88 100 78Q60 80 16 72Z" fill="#cfe8f7"/><circle cx="30" cy="58" r="3.5" fill="${HK}"/><path d="M20 66Q28 70 36 66" fill="none" stroke="${HK}" stroke-width="2.5" stroke-linecap="round"/><path d="M44 28Q42 18 36 14M44 28Q48 18 56 15" fill="none" stroke="#8ccbea" stroke-width="4" stroke-linecap="round"/><path d="M0 84Q10 78 20 84T40 84T60 84T80 84T100 84T120 84V90H0Z" fill="#2e6fa8" opacity=".85"/>`},
{n:'סִירָה',s:`<path d="M60 8V66" stroke="${HK}" stroke-width="4" stroke-linecap="round"/><path d="M60 10L100 60H60Z" fill="#fff" stroke="${HK}" stroke-width="3" stroke-linejoin="round"/><path d="M56 22L26 60H56Z" fill="#ffd166" stroke="${HK}" stroke-width="3" stroke-linejoin="round"/><path d="M60 8L74 12L60 16Z" fill="#e4572e" stroke="${HK}" stroke-width="2"/><path d="M14 64H106L94 80H28Z" fill="#b5543c" stroke="${HK}" stroke-width="3" stroke-linejoin="round"/><circle cx="46" cy="72" r="3" fill="#ffd166"/><circle cx="62" cy="72" r="3" fill="#ffd166"/><circle cx="78" cy="72" r="3" fill="#ffd166"/><path d="M0 84Q10 78 20 84T40 84T60 84T80 84T100 84T120 84V90H0Z" fill="#3a8fc4" opacity=".9"/>`},
{n:'יַנְשׁוּף',s:`<path d="M6 80H114" stroke="#6b4423" stroke-width="6" stroke-linecap="round"/><path d="M34 22L30 6L46 16ZM86 22L90 6L74 16Z" fill="#8a5a33" stroke="${HK}" stroke-width="3" stroke-linejoin="round"/><ellipse cx="60" cy="48" rx="32" ry="34" fill="#a8703d" stroke="${HK}" stroke-width="3"/><ellipse cx="60" cy="58" rx="18" ry="20" fill="#f0d9b0"/><path d="M52 52L56 56M60 56L64 60M68 52L64 56M54 64L58 68M62 66L66 70" stroke="#a8703d" stroke-width="2.5" stroke-linecap="round"/><circle cx="46" cy="34" r="12" fill="#fff" stroke="${HK}" stroke-width="3"/><circle cx="74" cy="34" r="12" fill="#fff" stroke="${HK}" stroke-width="3"/><circle cx="47" cy="35" r="5.5" fill="${HK}"/><circle cx="73" cy="35" r="5.5" fill="${HK}"/><path d="M54 42L66 42L60 52Z" fill="#f0a030" stroke="${HK}" stroke-width="2.5" stroke-linejoin="round"/><path d="M52 80V76M58 80V76M62 80V76M68 80V76" stroke="#f0a030" stroke-width="4" stroke-linecap="round"/>`},
{n:'צָב',s:`<path d="M96 66L114 70L98 74Z" fill="#8bc34a" stroke="${HK}" stroke-width="3" stroke-linejoin="round"/><rect x="30" y="68" width="14" height="14" rx="4" fill="#8bc34a" stroke="${HK}" stroke-width="3"/><rect x="74" y="68" width="14" height="14" rx="4" fill="#8bc34a" stroke="${HK}" stroke-width="3"/><path d="M20 72Q20 20 62 20Q104 20 104 72Z" fill="#4f9d4a" stroke="${HK}" stroke-width="3" stroke-linejoin="round"/><path d="M62 22V72M40 34L50 50H74L84 34M34 58L50 50M90 58L74 50" fill="none" stroke="#2f6b34" stroke-width="3" stroke-linecap="round"/><ellipse cx="16" cy="56" rx="13" ry="12" fill="#8bc34a" stroke="${HK}" stroke-width="3"/><circle cx="11" cy="52" r="2.6" fill="${HK}"/><path d="M6 61Q11 64 16 61" fill="none" stroke="${HK}" stroke-width="2" stroke-linecap="round"/>`},
{n:'פִּיל',s:`<rect x="30" y="64" width="14" height="22" rx="4" fill="#8f9bb3" stroke="${HK}" stroke-width="3"/><rect x="70" y="64" width="14" height="22" rx="4" fill="#8f9bb3" stroke="${HK}" stroke-width="3"/><ellipse cx="62" cy="52" rx="38" ry="26" fill="#a3aec6" stroke="${HK}" stroke-width="3"/><path d="M98 48Q112 52 108 66" fill="none" stroke="${HK}" stroke-width="3" stroke-linecap="round"/><circle cx="34" cy="38" r="20" fill="#a3aec6" stroke="${HK}" stroke-width="3"/><ellipse cx="50" cy="40" rx="13" ry="18" fill="#c3cbdc" stroke="${HK}" stroke-width="3"/><path d="M22 46Q10 52 12 68Q14 78 22 76" fill="none" stroke="${HK}" stroke-width="12" stroke-linecap="round"/><path d="M22 46Q10 52 12 68Q14 78 22 76" fill="none" stroke="#a3aec6" stroke-width="7" stroke-linecap="round"/><path d="M26 56Q32 62 38 58" fill="none" stroke="#fff" stroke-width="5" stroke-linecap="round"/><circle cx="30" cy="34" r="3" fill="${HK}"/>`}];
let hidLast=-1;
const hideList=()=>HID.map(x=>'זֶה '+x.n+'!');
function hidePic(n,keep){const pi=keep&&HID[keep.p]?keep.p:(()=>{let k;do{k=Math.floor(Math.random()*HID.length);}while(k===hidLast&&HID.length>1);return k;})();hidLast=pi;
  const P=HID[pi],rows=n<=3?1:2,cols=Math.ceil(n/rows),order=keep&&keep.o&&keep.o.length===n?keep.o.slice():shuffle(Array.from({length:n},(_,k)=>k));
  const el=h('div','hid');el.setAttribute('aria-hidden','true');el.style.setProperty('--c',cols);el.style.setProperty('--r',rows);
  el.innerHTML=`<svg viewBox="0 0 120 90" aria-hidden="true">${P.s}</svg><div class="hg">${Array.from({length:n},(_,k)=>`<i class="hp"${rows===2&&n%2&&k===n-1?' style="grid-column:span 2"':''}>?</i>`).join('')}</div>`;
  const ps=el.querySelectorAll('.hp');let open=0;const shut=k=>ps[k].classList.add('gone');
  for(let k=0;k<Math.min(keep&&keep.c|0,n);k++){shut(order[k]);open++;}
  const o={el,total:n,say:'זֶה '+P.n+'!',get open(){return open;},get name(){return this.say;},
    take(){if(open>=n)return;shut(order[open++]);if(open>=n)el.classList.add('whole');},
    all(){while(open<n)shut(order[open++]);el.classList.add('whole');},
    get pi(){return pi;},/* #1010 the result card shows this same picture */
    snap(){return {p:pi,o:order,c:open};}};
  if(open>=n)el.classList.add('whole');return o;}
/* #1010 the small win: at the end of every mission the result card opens with the same 2 s moment (the friend dances, a picture is revealed),
   then the kid goes on with the one 'continue' tap. It is the card itself, not a screen added before it. A quiz mission shows the picture it uncovered
   (#1008, already whole: it only pops); any other mission opens a random original picture piece by piece. */
const WIN={MS:2000,n:0,last:-1};window.__win=WIN;
function winHTML(pi,noPic){if(noPic)return `<div class="win" aria-hidden="true"><span class="wf">${window.TAL&&window.TAL.friend?window.TAL.friend():O.PET().s()}</span></div>`;/* #3247 a card that already shows the castle piece keeps only the dancing friend */const quiz=pi!=null&&HID[pi],i=quiz?pi:(()=>{let k;do{k=Math.floor(Math.random()*HID.length);}while(k===WIN.last&&HID.length>1);return k;})();WIN.last=i;WIN.pic=i;
  return `<div class="win" aria-hidden="true"><span class="wf">${window.TAL&&window.TAL.friend?window.TAL.friend():O.PET().s()}</span><div class="hid win-pic${quiz?' whole':''}" style="--c:3;--r:2"><svg viewBox="0 0 120 90">${HID[i].s}</svg>${quiz?'':'<div class="hg">'+'<i class="hp">?</i>'.repeat(6)+'</div>'}</div></div>`;}
function winRun(card){const w=card&&card.querySelector('.win');if(!w)return;WIN.n++;const pic=w.querySelector('.hid'),ps=shuffle([...w.querySelectorAll('.hp')]);
  ps.forEach((p,k)=>setTimeout(()=>{if(!w.isConnected)return;p.classList.add('gone');if(k===ps.length-1)pic.classList.add('whole');},D(300+k*220)));}
function quiz(o){if(o.lesson&&window.LESSONS&&!o._ls){o._ls=1;return window.LESSONS.first(o.lesson,o.back,()=>quiz(o));}const qs=[],seen=new Set();let t=0;const LN=window.LEARN,pb=o.pool&&LN&&LN.pickItem?'tq-'+o.id:null;
  const ask=ADAPT[o.id]&&LN&&LN.state?'a:'+o.id:null;let lv=0,wr=0;
  /* the first adaptive round starts at the top: an older star level in the same skill (noteAct, 1..5) is ignored (q = adaptive since) */
  if(ask)try{const mx=ADAPT[o.id],k0=LN.state().k[ask],first=!k0||!k0.q;LN.setMax(ask,mx);lv=LN.start(ask,first?mx:1);const k=LN.state().k[ask];
    if(first&&!k.lk)lv=mx;lv=Math.max(1,Math.min(mx,lv|0));k.l=lv;k.q=1;}catch(e){lv=0;}
  /* fewer choices: keep the right one and the first lv distractors of a fixed random order (so each step down removes one more) */
  const fit=q=>{if(!lv)return q;if(!q._all){const ds=q.opts.map((_,k)=>k).filter(k=>k!==q.ans);q._all={opts:q.opts.slice(),ans:q.ans,ds:shuffle(ds)};}
    const A=q._all,keep=new Set([A.ans,...A.ds.slice(0,lv)]);q.opts=A.opts.filter((_,k)=>keep.has(k));q.ans=q.opts.indexOf(A.opts[A.ans]);return q;};
  const note=(q,ok)=>{if(!ask||q._n)return;q._n=1;try{LN.record(ask,ok,true,Date.now()-(q._t||Date.now()));}catch(e){}
    if(ok){wr=0;return;}if(++wr>=2&&lv>1){lv--;wr=0;for(let j=i+1;j<qs.length;j++)fit(qs[j]);}};
  /* #1733 o.adj={key,base:()=>star level,max,act,lv,again}: the round's first-try answers and times decide a same-day level change (LEARN.bandRound);
     lv = the level played; again = re-runs the activity (its lesson card and questions at the new level) when this round moved the level */
  const rd=[];let b0=0,moved=0;const adj0=()=>{if(o.adj)try{b0=o.adj.base();}catch(e){}};
  const adj1=()=>{if(!o.adj||!LN||!LN.bandRound||!rd.length)return;try{const r=LN.bandRound(o.adj.key,{n:rd.length,ok:rd.filter(x=>x[0]).length,ms:rd.map(x=>x[1]),max:o.adj.max,base0:b0,base1:o.adj.base(),lv:o.adj.lv,bonus:heroWin});
    if(r&&r.to!==r.from){moved=1;const D=window.DAYLOG,d=new Date();if(D&&D.add)D.add(O.today(),[d.getHours()*60+d.getMinutes(),o.adj.act||o.id,0,0,0,0,'l',{lc:r.to>r.from?'u':'d',lv:r.to}]);O.persist();}}catch(e){}};
  const roundKey=q=>q.key||(q.pr+'|'+q.ans);
  const resumeId='tq:'+o.id,bk=O.hereTake&&O.hereTake(resumeId);
  let i=bk?Math.min(Math.max(0,bk.i|0),o.n-1)+(bk.answered?1:0):0;
  let err=bk?bk.err|0:0,gems=bk?bk.gems|0:0,lock=false,tries=0,HB=null;
  /* Retain the completed slots and their keys without generating questions to fill them. */
  const shown=bk&&Array.isArray(bk.ks)?bk.ks.slice(0,i):[];
  shown.forEach(k=>seen.add(k));qs.length=i;
  const savedKey=bk&&!bk.answered&&Array.isArray(bk.ks)?bk.ks[i]:null;
  const restored=savedKey&&o.restore?o.restore(savedKey):null;
  if(restored&&!seen.has(roundKey(restored))){seen.add(roundKey(restored));qs.push(fit(restored));}
  const asked=new Set(dayQ(o.id));/* #732 the engine's due item is not asked again today while the bank has others */
  const gen=index=>{const q=o.gen(index);if(!pb||q.bank||q.key==null)return q;const c=[q];/* #1736 draw until 60 draws in a row bring nothing new (a fixed 24 draws missed a flag of a 10+ bank now and then, so another one was repeated early) */for(let j=0,m=0;j<400&&m<60;j++){const x=o.gen(index);if(x.key!=null&&!c.some(y=>y.key===x.key)){c.push(x);m=0;}else m++;}
    try{const fr=c.filter(x=>!seen.has(x.key)),nw=fr.filter(x=>!asked.has(x.key));const r=LN.pickItem(pb,(nw.length?nw:fr).map(x=>({k:x.key})));const x=r&&c.find(y=>y.key===r.item.k);if(x)return Object.assign(x,{bank:pb});}catch(e){}return q;};
  /* #1000 the parent's-words questions (keys own-*) come back every round: they are never skipped as 'asked today', so they do not use up the tries of the others */
  const nQ=bk&&bk.answered&&bk.last?i:o.n;
  let retry=0;
  while(qs.length<nQ&&t++<400){
    /* A shuffled list can put a completed question at this position after reopening. */
    const index=bk?(qs.length+retry)%o.n:qs.length;
    const q=gen(index),k=roundKey(q);
    if(seen.has(k)||(asked.has(k)&&t<300&&!/^own-/.test(k))){retry++;continue;}
    seen.add(k);qs.push(fit(q));retry=0;
  }
  /* #1601 "again" only when a new round would draw other questions: a probe draw of the whole round; a fixed set (a story's questions, a lesson's list) gives the same ones, so no "again" is offered on it */
  const replayKey=q=>q.key!=null?String(q.key):plainHe(String(q.pr));
  const otherQs=()=>{try{const mine=new Set(Array.from(qs,(q,j)=>q?replayKey(q):shown[j]));for(let j=0;j<o.n*6;j++){const q=o.gen(j%o.n);if(q&&!mine.has(replayKey(q)))return true;}return false;/* #1618 6 probe rounds (a fixed set repeats itself): with n draws from a small random bank all could hit this round by chance and the button vanished */}catch(e){return true;}};
  /* #681 hero challenge (friend.js HERO): fast = right answers in a row on the first try in under 8 s; hero 0 not yet, 1 asked, 2 playing, 3 over; once per mission */
  let fast=0,hero=0,hLeft=0,hok=0,hn=0,lv0=lv,heroWin=0;const HR=()=>window.FRIEND&&window.FRIEND.HERO&&(window.__hero===true||(window.__hero!==false&&!navigator.webdriver))?window.FRIEND.HERO:null;/* off in automated browsers (suites answer fast) unless a test sets __hero=true */
  const heroLog=y=>{try{const D=window.DAYLOG,d=new Date();if(D&&D.add)D.add(O.today(),[d.getHours()*60+d.getMinutes(),o.id,0,0,0,0,'h',y?{hr:'y',ok:hok,n:hn}:{hr:'n'}]);if(O.track)O.track('hero',{m:o.id,y:y?1:0,ok:hok,n:hn});O.persist();}catch(e){}};
  /* #1926 the offer evaluation, once per rule per quiz, at the moment the streak is reached: offered or not and the rule that decided */
  const heroEvd={};const heroEv=ok=>{try{const why=ok?'streak':!HR()||!(window.FRIEND&&window.FRIEND.heroOffer)?'off':'few-left';if(!heroEvd[why]){heroEvd[why]=1;if(O.track)O.track('heroev',{m:o.id,off:ok?1:0,why});}}catch(e){}return ok;};
  const heroEnd=()=>{if(hero!==2)return;hero=3;window.__heroLeave=null;/* #3394 an accepted bonus question answered all right: the level goes one up (the band level of o.adj missions in adj1, the skill level of the quiet adaptive ones here) */const win=hLeft<=0&&hok>0&&hok===hn;if(win)heroWin=1;if(ask){lv=lv0;let lk=0;try{lk=(LN.state().k[ask]||{}).lk;}catch(e){}/* #6047 a missing or broken record = not locked */if(win&&!lk&&lv0<ADAPT[o.id]){lv=lv0+1;try{LN.setLevel(ask,lv);}catch(e){}}for(let j=i+1;j<qs.length;j++)fit(qs[j]);}heroLog(1);wrap.classList.remove('hero');};
  const heroStart=()=>{hero=2;window.__heroLeave=()=>heroEnd();/* #1550 the kid leaves midway: the round is logged with what was done so far */hLeft=Math.min(HR().LEN,qs.length-i);if(ask){lv0=lv;lv=ADAPT[o.id];for(let j=i;j<qs.length;j++)fit(qs[j]);}};
  const RA=o.readAns!=null?!!o.readAns:!READ_ACT.test(o.id);O.setScreen('sTal',o.bg||'valley',o.back);const onQ=O.sameScr();/* #1444 the kid left the quiz: its next question is not drawn (and not said) on the screen he went to */
  const s=$('#sTal');s.innerHTML='';const wrap=h('div','tq');s.appendChild(wrap);const hd=hidePic(qs.length,bk&&bk.hd);window.__hide=hd;/* #1008 */if(o.lesson&&window.LESSONS)s.appendChild(window.LESSONS.againBtn(o.lesson,o.back,()=>quiz(o)));
  const savePlace=answered=>{if(O.hereProg)O.hereProg(resumeId,{i,err,gems,hd:hd.snap(),ks:shown,answered,last:answered&&i===qs.length-1});};
  const render=()=>{const q=qs[i];q._t=Date.now();wrap.classList.toggle('hero',hero===2);dayQAdd(o.id,roundKey(q));shown[i]=roundKey(q);tries=0;lock=false;savePlace(false);if(O.evQ)O.evQ(q.key||(plainHe(String(q.pr))+'|'+q.ans),{m:o.id,lv:lv|0});hudT(o.title,progressBar(i,qs.length));const tOps=q.opts.map(x=>plainHe(String(x))).filter(x=>/[א-ת]/.test(x));const row=h('div','chs'+(q.ltr?' ltr':''));const ra=RA?ansSay(row,q.opts):'';
    O.sayNow=(q.say||spoken(q.pr))+(ra||(!q.say&&tOps.length===q.opts.length&&!(O.readHelp&&!O.readHelp().ans)?'. '+tOps.join(', '):''));
    wrap.innerHTML='';wrap.appendChild(hd.el);const card=h('div','prq tqc',q.pr);if(q.play){const pb=h('button','hintbtn',ICON.say+`<span>${q.playLbl||'הַשְׁמַע'}</span>`);pb.onclick=q.play;card.appendChild(pb);}
    wrap.appendChild(card);window.__noAuto=0;if(window.FRIEND)window.FRIEND.question(q,card,{id:o.id,i});if(window.TAL.rdQ)window.TAL.rdQ(q,card,{read:/^(read-|story-|rb2-)/.test(o.id)});q.opts.forEach((op,k)=>{const b=h('button','chb '+(q.cls||''),op);b.onclick=()=>{if(!(O.tapTooSoon&&O.tapTooSoon()))pickA(k,b);};row.appendChild(b);});wrap.appendChild(row);
    const ex=h('div','hintbox');ex.hidden=true;wrap.appendChild(ex);card.classList.add('flashin');
    /* #54 one help button: clue, then the answer with its explanation (the question ends like after two mistakes) */
    HB=hero!==2&&window.HELP&&HELP.mc?HELP.mc(wrap,{row,ans:q.ans,clue:q.clue,explain:q.explain,before:ex,skip:()=>skipQ(q),first:()=>i===0,reveal:()=>{if(lock)return;lock=true;err++;note(qs[i],false);if(window.FRIEND)window.FRIEND.onWrong({final:true,m:o.id});if(q.reveal)q.reveal(wrap.querySelector('.tqc'));savePlace(true);setTimeout(next,D(4200));}}):null;if(o.side){const sb=h('button','bigbtn plain sm qside',o.side.lbl);sb.onclick=()=>o.side.open(wrap,q);wrap.appendChild(sb);}if(q.auto&&q.play)O.later(D(350),()=>{if(qs[i]===q)q.play();},'word');};/* #1444 not after the kid left this screen */
  /* #616 the kid skipped this question: not a failure (no wrong count, no level note, no gems); a bank item is due again in 1 day (#360), and it was asked today (dayQ) */
  const skipQ=q=>{if(lock||qs[i]!==q||!wrap.isConnected)return false;lock=true;if(q.bank&&window.LEARN)try{window.LEARN.seen(q.bank,q.bkey!=null?q.bkey:q.key,false,false);}catch(e){}if(window.HELP&&HELP.stop)HELP.stop();next();};
  const resolve=(q)=>{const ex=wrap.querySelector('.hintbox');if(q.explain){ex.hidden=false;ex.innerHTML=`<div class="cap">${q.explain}</div>`;}if(q.reveal)q.reveal(wrap.querySelector('.tqc'));};
  function pickA(k,b){if(lock||b.disabled)return;const q=qs[i];if(O.evAns)O.evAns(k===q.ans,{m:o.id,lv:lv|0,tr:tries,x:k});if(!tries)fast=(k===q.ans&&Date.now()-q._t<(HR()?HR().FAST:8000))?fast+1:0;
    if(hero===2&&k!==q.ans){/* a miss in the hero round: no loss (no wrong count, no level note), the round ends, the answer is shown */hn++;lock=true;if(window.FRIEND)window.FRIEND.onWrong({final:true,m:o.id});b.classList.add('bad');sfx.no();wrap.querySelector('.chs').children[q.ans].classList.add('show');resolve(q);heroEnd();savePlace(true);setTimeout(next,D(2600));return;}
    if(!tries&&hero!==2&&o.adj)rd.push([k===q.ans,Date.now()-q._t]);
    if(!tries){if(hero!==2)note(q,k===q.ans);O.emit('tq',o.id,k===q.ans);if(q.bank&&window.LEARN)try{window.LEARN.seen(q.bank,q.bkey!=null?q.bkey:q.key,k===q.ans,false);}catch(e){}}
    if(k===q.ans){if(window.TAL.rdA)window.TAL.rdA(q,tries,b);lock=true;if(window.FRIEND)window.FRIEND.onCorrect({tries,m:o.id,hard:!tries&&!(HB&&HB.step)&&Date.now()-q._t>=HARD_MS});b.classList.add('ok');sfx.ok(i);hd.take();const g=hero===2?3:tries||(HB&&HB.step)?1:2;if(hero===2){hok++;hn++;if(--hLeft<=0)setTimeout(heroEnd,0);}gems+=g;O.addGems(g,b);O.floatText(b,'+'+g);resolve(q);savePlace(true);setTimeout(next,D(q.explain||q.reveal?2300:1000));return;}
    tries++;err++;b.classList.add('bad');b.disabled=true;sfx.no();if(o.onWrong)o.onWrong();const fin=tries>=2||q.opts.length<=2;if(window.FRIEND)window.FRIEND.onWrong({final:fin,m:o.id,tries});
    if(fin){lock=true;const c=wrap.querySelector('.chs').children[q.ans];c.classList.add('show');const hp=HB&&HB.el.isConnected&&tries>=2;/* #1734 the help pops up by itself only after 2 wrong answers; a 2-option question ends on the first */if(hp){HB.answer();if(q.reveal)q.reveal(wrap.querySelector('.tqc'));}else resolve(q);savePlace(true);setTimeout(next,D(hp?4200:2600));}}
  function next(){if(!wrap.isConnected||!onQ())return;i++;if(i>=qs.length){heroEnd();KEY=null;if(ask)try{LN.done(ask);}catch(e){}adj0();if(o.end)try{o.end(err);}catch(e){}hd.all();sfx.gem();O.say(hd.say);const oq=o.redo?true:otherQs();{const tl=S().tl,r=tl[o.id]||(tl[o.id]={s:0,n:0,b:0});if(oq)delete r.fx;else r.fx=1;}/* #1601 fx: a fixed set, never a review pick; #1618 o.redo = the lesson quiz draws a new round from its bank (seen items tracked), so it is never fixed */const ag=o.redo||(()=>quiz(o));finishAct(o.id,err,qs.length,gems,o.back,oq?(()=>moved&&o.adj&&o.adj.again?o.adj.again():ag()):null,o.doneTitle,hd.pi);adj1();}else if(!hero&&fast>=(HR()?HR().STREAK:3)&&heroEv(qs.length-i>=2&&HR()&&window.FRIEND.heroOffer)){hero=1;lock=true;window.FRIEND.heroOffer(wrap,y=>{if(!wrap.isConnected)return;lock=false;if(y)heroStart();else heroLog(0);render();});}else render();}
  KEY=e=>{if(wrap.hidden)return;if(/^[1-9]$/.test(e.key)){const b=wrap.querySelector('.chs')&&wrap.querySelector('.chs').children[+e.key-1];if(b)b.click();}};
  window.__quiz={get keys(){return Array.from(qs,(q,j)=>q?roundKey(q):shown[j]);},get ans(){return qs[i]&&qs[i].ans;},get i(){return i;},get wrap(){return wrap;}};
  if(i>=qs.length){i--;next();}else render();}

/* ---------- buildings & activities registry ---------- */
const BUILD=[];const ACT={};
function building(b){BUILD.push(b);b.acts.forEach(a=>{ACT[a.id]=a;a.b=b;});}
const dry=()=>!!QCUR&&QDRY,endQ=()=>{QCUR=null;QDRY=false;},setQ=id=>{QCUR=id;QDRY=paid(id);RDRY=false;};/* the running quest was already finished today: its gems are not paid again */
const touchOnly=()=>matchMedia('(pointer:coarse)').matches&&!matchMedia('(any-pointer:fine)').matches;
const bState=b=>(b.needsKeys&&touchOnly())?'off':window.TAL_bState?window.TAL_bState(b):(S().set.hide[b.id]?'off':'on');
const actOff=id=>!!(S().set.offA||{})[id];
function actStars(id){return (S().tl[id]||{}).s|0;}
/* #1017 a small 'new' dot (no text) on a building or activity he has not tried. A visit is saved as a mark in save.seen ('v:<activity>' / 'v:b:<building>', the synced union map);
   what an old save already played (a record in save.tl) counts as tried, so old saves mark nothing already played as new. */
const seenMap=()=>{const s=O.save;if(!s.seen||typeof s.seen!=='object')s.seen={};return s.seen;};
const actTried=id=>{const r=S().tl[id]||{};return !!(seenMap()['v:'+id]||(r.n|0)||(r.s|0));};
const bldTried=b=>!!seenMap()['v:b:'+b.id]||b.acts.some(a=>actTried(a.id));
function markVisit(k){const m=seenMap();if(m[k])return;m[k]=1;O.persist();}
function newDot(el,tried){if(!tried){const d=h('i','newdot','');d.setAttribute('aria-hidden','true');el.appendChild(d);}return el;}
const GROUPS=[{id:'readg',n:'קוֹרְאִים וְכוֹתְבִים',e:'📖',c:'#c0392b',ids:['read','write','stories','eng']},{id:'explore',n:'חוֹקְרִים וְחוֹשְׁבִים',e:'🔬',c:'#3cb371',ids:['lab','world','think','games','code']},{id:'create',n:'יוֹצְרִים',e:'🎨',c:'#ff7eb6',ids:['art','music','type']},{id:'calm',n:'נִרְגָּעִים',e:'🍃',c:'#7cc3a0',ids:['mind']}];
const groupOf=b=>GROUPS.find(g=>g.ids.includes(b.id))||GROUPS[GROUPS.length-1];
const visB=g=>g.ids.map(id=>BUILD.find(b=>b.id===id)).filter(b=>b&&bState(b)!=='off');
const bStars=b=>[b.acts.reduce((a,x)=>a+actStars(x.id),0),b.acts.length*3];
/* #1077 the log says which choices are on screen ('ch': n and o = the labels, comma separated) and which was tapped (the tap event carries @label from data-act, not just the class) */
function chLog(root){try{if(!O.track)return;const a=[...root.querySelectorAll('[data-act]')].map(x=>x.dataset.act).filter(Boolean);if(a.length)O.track('ch',{n:a.length,o:a.join(',')});}catch(e){}}
function bldCard(b,back){const bs=bState(b);const [got,max]=bStars(b);
  const c=h('button','wcard2 bld',`<span class="ico">${b.icon()}</span><span class="nm">${b.name}</span><span class="bar"><i style="width:${got/max*100}%"></i></span>`);c.style.setProperty('--lc',b.color);c.dataset.act='b:'+b.id;
  if(bs!=='on'){c.classList.add('lockb');c.appendChild(h('span','cnt','🔒 '+bs.lock));c.onclick=()=>{sfx.no();window.TAL_locked&&window.TAL_locked(b);};}else{newDot(c,bldTried(b));c.onclick=()=>{sfx.pop(2);openBuilding(b);};}return c;}
/* level 1: four big doors */
function openHub(){KEY=null;O.setScreen('sTal','valley',O.showMap);O.hud(`<div class="starcount">${SPR.star}<span>${Object.values(S().tl).reduce((a,c)=>a+(c.s|0),0)}</span></div>`);
  const s=$('#sTal');s.innerHTML='';
  s.appendChild(h('div','whead',`<span class="gd bob">${X.portal}</span><h1>עִיר הַכִּשְׁרוֹנוֹת</h1>`));
  const g4=h('div','gdoors');
  GROUPS.forEach(g=>{const bs=visB(g);if(!bs.length)return;const anyNew=bs.some(b=>bState(b)==='on');
    const c=h('button','gdoor'+(anyNew?'':' lockb'),`<span class="gem2">${g.e}</span><b>${g.n}</b>`);
    c.style.setProperty('--gc',g.c);c.dataset.act='g:'+g.id;c.onclick=()=>{sfx.pop(3);const on=bs.filter(b=>bState(b)==='on');if(bs.length===1&&on.length===1)openBuilding(bs[0]);else openGroup(g);};g4.appendChild(c);});
  s.appendChild(g4);O.sayNow='עִיר הַכִּשְׁרוֹנוֹת. מָה נְשַׂחֵק?'+choiceSay(g4,'.gdoor b');chLog(s);O.emit('hub',s);
  /* #2216 K3: a tap on the picture, the title or the empty space did nothing; now the doors wiggle and the question is said again: "tap a door" */
  s.onclick=e=>{if(!g4.isConnected||e.target.closest('button'))return;/* the handler stays on the shared #sTal: only the hub (its doors on screen) answers */sfx.pop(1);g4.classList.remove('nudge');void g4.offsetWidth;g4.classList.add('nudge');O.say('מָה נְשַׂחֵק?');};}
/* level 2: just the buildings of one door */
function openGroup(g){KEY=null;O.setScreen('sTal','valley',openHub);O.hud('');const s=$('#sTal');s.innerHTML='';
  s.appendChild(h('div','whead',`<span class="gd">${g.e}</span><h1>${g.n}</h1>`));const grid=h('div','hub gsub');visB(g).forEach(b=>grid.appendChild(bldCard(b)));s.appendChild(grid);O.sayNow=spk(g.n)+'.'+choiceSay(grid,'.nm');chLog(s);O.emit('group',s,g);}
/* the activities a building shows: the ones already tried + new ones up to 4 (at least one new), so the rest open gradually; the parent's "all open" shows them all */
const FREE_B=['art','blocks'];/* #3241 buildings whose menu holds free activities outside the daily pool (free drawing, gallery, free build): always listed there */
function menuActs(b){const list=b.acts.filter(a=>(!a.avail||a.avail())&&!actOff(a.id)&&!a.noMenu);if(S().set.all)return list;
  const tried=a=>!!(S().tl[a.id]||{}).n;let k=Math.max(1,4-list.filter(tried).length);const fr=a=>FREE_B.includes(b.id)&&!dailyPool().includes(a.id);return list.filter(a=>tried(a)||fr(a)||k-->0);}
function openBuilding(b,back){KEY=null;const gg=groupOf(b);const up=back||(visB(gg).length>1?()=>openGroup(gg):openHub);const ma=menuActs(b);markVisit('v:b:'+b.id);
  if(ma.length===1){markVisit('v:'+ma[0].id);ma[0].run(up);return;}/* #8: a building with one activity opens it straight away (no extra tap) */
  O.setScreen('sTal',b.bg,up);O.hud('');const s=$('#sTal');s.innerHTML='';
  s.appendChild(h('div','whead',`<span class="gd">${b.icon()}</span><h1>${b.name}</h1>`));
  const grid=h('div','acts');
  ma.forEach(a=>{const st=actStars(a.id);const c=h('button','actc',`<span class="ai">${a.icon()}</span><span class="an">${a.name}</span><span class="st">${[0,1,2].map(k=>k<st?SPR.star:SPR.starOff).join('')}</span>`);newDot(c,actTried(a.id));c.dataset.act='a:'+a.id;
    c.onclick=()=>{sfx.pop(2);markVisit('v:'+a.id);a.run(()=>openBuilding(b,back));};grid.appendChild(c);});
  s.appendChild(grid);const say=spk(b.name+(b.blurb?'. '+b.blurb:''))+choiceSay(grid,'.an');O.sayNow=say;chLog(s);if(b.blurb)O.later(D(400),()=>{if(grid.isConnected)O.say(say);},'q');}

/* ---------- daily missions ---------- */
/* #358 variety: all stories are one activity; the topic is the building (the journey and the math drills are 'math', together/home missions their kind) */
const kindOf=id=>/^story-/.test(id)?'story':id;
const topicOf=id=>id==='math'||/^ln-/.test(id)?'math':ACT[id]?ACT[id].b.id:String(id).split(':')[0];
/* may mission id come after seq (the day's missions so far)? not the same activity as the last one, not a 3rd of one topic in a row, not a 3rd of one activity today */
function fits(seq,id){const n=seq.length,k=kindOf(id),tp=topicOf(id);
  if(n&&kindOf(seq[n-1])===k)return false;
  if(n>=2&&topicOf(seq[n-1])===tp&&topicOf(seq[n-2])===tp)return false;
  return seq.filter(x=>kindOf(x)===k).length<2;}
/* the new missions st after seq, in their order where they fit; a mission that does not fit is swapped for one from more() that does; nothing fits → it stays (repeat only when nothing else) */
function vary(seq,st,more){const out=[],left=st.slice();let extra=null;
  while(left.length){const cur=seq.concat(out);const j=left.findIndex(x=>fits(cur,x));if(j>=0){out.push(left.splice(j,1)[0]);continue;}
    extra=extra||(more?more():[]).slice();const k=extra.findIndex(x=>!cur.includes(x)&&!left.includes(x)&&fits(cur,x));
    out.push(k>=0?extra.splice(k,1)[0]:left[0]);left.shift();}
  return out;}
/* #3127 a step he backs out of within QUICK_BACK_MS counts as not now: it moves to the end of today's path; after two such quick backs of one kind, that kind is not offered by the path again today */
const QUICK_BACK_MS=5000;
const kindHidden=id=>{const c=S().daily;return !!(c&&c.d===today()&&(c.quickKinds||[]).includes(kindOf(id)));};
/* step i of the path is swapped for one of alt that fits, or dropped when alt is empty */
const swapOut=(dd,i,alt)=>{if(alt.length)dd.t[i]=fitPick(dd.t.slice(0,i),alt);else{dd.t.splice(i,1);dd.done.splice(i,1);}};
function quickBack(id,ms){const dd=dailyEnsure(),j=dd.t.indexOf(id);if(j<0||dd.done[j]||ms>=QUICK_BACK_MS)return false;
  if(/:/.test(id)){dd.t.push(dd.t.splice(j,1)[0]);dd.done.push(dd.done.splice(j,1)[0]);return true;}/* a parent step (rw:, tog:, ask:) only moves to the end: never counted, never hidden, never swapped against a mission (twoNext rule) */
  const k=kindOf(id);dd.quickN=dd.quickN||{};dd.quickN[k]=(dd.quickN[k]|0)+1;
  if(dd.quickN[k]>=2){dd.quickKinds=dd.quickKinds||[];if(!dd.quickKinds.includes(k))dd.quickKinds.push(k);dd.q=dd.q||[];if(!dd.q.includes(id))dd.q.push(id);
    /* every open step of the hidden kind goes, not only this one (a second story already in the path is swapped too) */
    for(let i=dd.t.length-1;i>=0;i--){if(dd.done[i]||kindOf(dd.t[i])!==k||/:/.test(dd.t[i]))continue;if(dd.t[i]!==id&&!dd.q.includes(dd.t[i]))dd.q.push(dd.t[i]);
      const alt=pathPool().filter(x=>!dd.t.includes(x)&&!dd.q.includes(x));swapOut(dd,i,alt);}}
  else if(id==='math'){dd.t.push(dd.t.splice(j,1)[0]);dd.done.push(dd.done.splice(j,1)[0]);}/* the journey's own math step is no mission: it only moves to the end (#3127) */
  else{/* #3182 one quick Back = a deferral: the step leaves today's path (another step takes its place) and joins q, so nothing offers it again today; a replay he picks himself (chosen) never gets here */
    dd.q=dd.q||[];if(!dd.q.includes(id))dd.q.push(id);
    const alt=pathPool().filter(x=>!dd.t.includes(x)&&!dd.q.includes(x)&&!kindHidden(x));swapOut(dd,j,alt);}
  return true;}
/* #2214 a swap (left fast, limit hit, parent plan slot) takes a never-played mission before a finished one (like the path engine, #1601); only finished ones left: one of them */
const fitPick=(seq,pool)=>{const tl=S().tl||{},fresh=pool.filter(x=>!((tl[x]||{}).n|0)),ff=fresh.filter(x=>fits(seq,x));if(ff.length)return pick(ff);/* the variety rule (#358) still goes before "new" */const f=pool.filter(x=>fits(seq,x));return pick(f.length?f:fresh.length?fresh:pool);};
/* #3127 what the path picks by itself: the pool minus a kind he backed out of twice; "something else" and a step he picked himself keep the full dailyPool */
const pathPool=()=>dailyPool().filter(id=>!kindHidden(id));
/* #394 long: open-ended, can't be a short scene (free drawing, a full chess game): building only, never on the path */
const dailyPool=()=>Object.keys(ACT).filter(id=>bState(ACT[id].b)==='on'&&!actOff(id)&&!ACT[id].noDaily&&!ACT[id].long&&(!ACT[id].avail||ACT[id].avail())&&!(ACT[id].offPath&&ACT[id].offPath()));/* offPath: kept in his own menu, only the path does not offer it (#1729) */
/* the day's path: t = steps ('math', an activity id, 'tog:<k>' together, 'rw:<k>' real-world), ch = how it was formed (a domain the kid chose, or 'plan').
   No path until the kid answers "what do you feel like today?" (or the parent's template builds it). cr = real-world missions waiting for the path. */
function dailyEnsure(){const s=S();if(s.daily&&s.daily.d===today()){const d=s.daily,pool=dailyPool();d.cr=d.cr||[];for(let i=0;i<d.t.length;i++)if(d.t[i]!=='math'&&!/:/.test(d.t[i])&&!d.done[i]&&!pool.includes(d.t[i])&&!(ACT[d.t[i]]&&ACT[d.t[i]].inPath&&ACT[d.t[i]].inPath())){const hasEn=d.t.some(x=>ACT[x]&&ACT[x].b&&ACT[x].b.id==='eng'),alt=pool.filter(x=>!kindHidden(x)&&!d.t.includes(x)&&!(hasEn&&ACT[x]&&ACT[x].b&&ACT[x].b.id==='eng'));if(alt.length)d.t[i]=fitPick(d.t.slice(0,i),alt);}return d;}
  window.GARDEN&&window.GARDEN.sync();/* #1009 the old path's finished steps count before it is replaced */
  const prev=s.daily;const cr=prev?[...(prev.cr||[]),...prev.t.filter((x,i)=>/^rw:/.test(x)&&!prev.done[i]),...(prev.tm||[]).filter(x=>x==='math'||ACT[x])]:[];   /* #359: tm = missions of a topic the parent put off to tomorrow */
  const plan=S().set.plan;let t=[];
  if(plan&&plan.length){const used=new Set(),hist=[];const slot=sp=>{if(sp==='math'&&!kindHidden('math'))return 'math';if(sp==='math')sp='any';if(String(sp).startsWith('act:')){const aid=sp.slice(4);if(ACT[aid]&&pathPool().includes(aid)&&!used.has(aid)){used.add(aid);return aid;}sp='any';}const pool=pathPool().filter(id=>!used.has(id)&&(sp==='any'||ACT[id].b.id===sp));const id=pool.length?fitPick(hist,pool):pick(pathPool().filter(x=>!used.has(x)));used.add(id);return id||'math';};/* the history of the variety rule holds every earlier slot, 'math' too */t=plan.map(sp=>{const r=slot(sp);hist.push(r);return r;}).concat(cr);}
  s.daily={d:today(),t,done:t.map(()=>0),claimed:0,ch:t.length?'plan':0,cr:t.length?[]:cr};O.persist();return s.daily;}
/* the finished mission is marked first: dailyEnsure may swap an open mission whose domain just hit its limit, and a played one must not be swapped out (it would repeat) */
/* #3396 the story shelf of a path step: the story he picks takes the step's place (one that is another open step swaps with it), so finishing it counts the step */
function storyStepPick(step,id){const d=dailyEnsure(),j=d.t.findIndex((x,i)=>x===step&&!d.done[i]);if(j<0||step===id)return;const j2=d.t.findIndex((x,i)=>x===id&&!d.done[i]);if(j2>=0)d.t[j2]=step;d.t[j]=id;O.persist();}
function dailyMark(id){const c=S().daily;if(c&&c.d===today()){const j=c.t.findIndex((x,i)=>x===id&&!c.done[i]);if(j>=0)c.done[j]=1;}/* #3396 the open step of that id (the same story may also stand finished or put aside earlier in the path) */const d=dailyEnsure();(d.q=d.q||[]).includes(id)||d.q.push(id);/* #634 #811 q = missions not to offer again today: played (also outside the path) or quit fast */const i=d.t.indexOf(id);if(i>=0&&!d.done[i]){d.done[i]=1;}}
O.on('levelDone',(lv)=>{if(!lv||lv.type==='train')return;S().last={id:'math',d:today()};const d=dailyEnsure();const i=d.t.findIndex((x,k)=>x==='math'&&!d.done[k]);if(i>=0){d.done[i]=1;O.persist();}});
/* ---------- map integration ---------- */
O.on('kingdomScene',sc=>{if(!window.TAL_noHome&&!sc.querySelector('.kmine')){const r=h('div','kmine');const a=h('button','tool',`<span class="ti">${O.AV()}</span><span>הַגִּבּוֹר שֶׁלִּי</span>`);a.onclick=()=>O.studio(false,O.kingdom);r.append(a);sc.prepend(r);}const s=S();if(s.kpic!=null&&s.art[s.kpic]){const f=h('div','kpic',artSVG(s.art[s.kpic]));(sc.querySelector('.kmine')||sc).appendChild(f);}});

/* ---------- time tracking (body breaks, meals and topic switching live in health.js) ---------- */
let lastAct=Date.now(),session=0;
['pointerdown','keydown'].forEach(ev=>addEventListener(ev,()=>{lastAct=Date.now();},true));
/* every tick is saved (and so sent to the family save): the phone shows the full play time (#41) */
function timeTick(){if(O.paused||document.hidden||Date.now()-lastAct>60000||$('#hud').hidden)return;const s=S();const d=today();s.time[d]=(s.time[d]|0)+15;session+=15;if(window.DAYLOG&&window.DAYLOG.beat)window.DAYLOG.beat();O.persist();}
O.timeTick=timeTick;setInterval(timeTick,15000);
const breakTime=()=>window.HEALTH&&window.HEALTH.breakNow();

/* exports for other chunks */
window.TAL={actOff,FREE_B,storyStepPick,dry,endQ,setQ,kindOf,quickBack,QUICK_BACK_MS,kindHidden,chLog,evq,eva,hideList,winHTML,winRun,fitPick,ADAPT,ansSay,READ_ACT,fits,vary,spk,orList,choiceSay,choiceList,addChoices,addSay,openGroup,GROUPS,bState,dailyPool,pathPool,S,X,ALLSPR,FACES,quiz,result,record,finishAct,settleCard,stay,settleAct,building,ACT,BUILD,openHub,openBuilding,hudT,progressBar,starsHTML,plainHe,L_,nb,dailyEnsure,setKey:f=>{KEY=f;},get key(){return KEY;},breakTime,artSVG:(...a)=>artSVG(...a)};Object.assign(window.TAL,{actTried,newDot,markVisit});/* #1017 the stories list uses them */
function artSVG(str){return window.TAL_artSVG?window.TAL_artSVG(str):'';}

})();

/* ===== READING · ENGLISH · WORLD · STORIES ===== */
(()=>{'use strict';const O=window.OREN,T=window.TAL;if(!O||!T)return;const {h,$,pick,shuffle,ICON,SPR}=O;const {X,ALLSPR,quiz,building}=T;const sfx=O.sfx,D=O.D;
const WORDS=[['חָתוּל',['חָ','תוּל'],'cat','cat'],['כֶּלֶב',['כֶּ','לֶב'],'dog','dog'],['דָּג',['דָּג'],'fish','fish'],['עֵץ',['עֵץ'],'tree','tree'],['פֶּרַח',['פֶּ','רַח'],'flower','flower'],
 ['שֶׁמֶשׁ',['שֶׁ','מֶשׁ'],'sun','sun'],['יָרֵחַ',['יָ','רֵחַ'],'moon','moon'],['כּוֹכָב',['כּוֹ','כָב'],'star','star'],['בַּיִת',['בַּ','יִת'],'hut','house'],['כַּדּוּר',['כַּ','דּוּר'],'ball','ball'],
 ['תַּפּוּחַ',['תַּ','פּוּחַ'],'apple','apple'],['מְכוֹנִית',['מְ','כוֹ','נִית'],'car','car'],['צִפּוֹר',['צִ','פּוֹר'],'bird','bird'],['עוּגָה',['עוּ','גָה'],'cake','cake'],['סֵפֶר',['סֵ','פֶר'],'bookS','book'],
 ['כּוֹבַע',['כּוֹ','בַע'],'hat','hat'],['סִירָה',['סִי','רָה'],'boat','boat'],['מַפְתֵּחַ',['מַפְ','תֵּחַ'],'key','key'],['לֵב',['לֵב'],'heart','heart'],['כּוֹס',['כּוֹס'],'cup','cup'],
 ['בֵּיצָה',['בֵּי','צָה'],'egg','egg'],['נַעַל',['נַ','עַל'],'shoe','shoe'],['דֶּגֶל',['דֶּ','גֶל'],'flag','flag'],['כִּבְשָׂה',['כִּבְ','שָׂה'],'sheep','sheep'],['דְּרָקוֹן',['דְּ','רָ','קוֹן'],'dragon','dragon'],
 ['קֶשֶׁת',['קֶ','שֶׁת'],'rainbow','rainbow'],['פָּנָס',['פָּ','נָס'],'lantern','lantern'],['עָנָן',['עָ','נָן'],'cloud','cloud'],['יַהֲלוֹם',['יַ','הֲ','לוֹם'],'gem','diamond']].map(([w,syl,spr,en])=>({w,syl,spr,en}));
T.WORDS=WORDS;
const pic=w=>`<span class="pic">${ALLSPR(w.spr)}</span>`;
const first=w=>w.w.replace(/[֑-ׇ]/g,'')[0];
const others=(w,n,f)=>shuffle(WORDS.filter(x=>x!==w&&(!f||f(x)))).slice(0,n);
const sayEn=t=>O.sayLang(t,'en');
/* sentences */
const SENT=[['הֶחָתוּל יָשֵׁן עַל הַכִּיסֵּא.','מִי יָשֵׁן?','cat',['dog','bird']],['הַכֶּלֶב רָץ אַחֲרֵי הַכַּדּוּר.','אַחֲרֵי מָה הַכֶּלֶב רָץ?','ball',['apple','car']],
 ['הַצִּפּוֹר עָפָה אֶל הָעֵץ.','לְאָן עָפָה הַצִּפּוֹר?','tree',['hut','boat']],['{{KID_NAME_NIKUD}} אוֹכֵל תַּפּוּחַ אָדֹם.','מָה {{KID_NAME_NIKUD}} אוֹכֵל?','apple',['cake','egg']],
 ['בַּלַּיְלָה רוֹאִים אֶת הַיָּרֵחַ.','מָה רוֹאִים בַּלַּיְלָה?','moon',['sun','rainbow']],['הַדָּג שׂוֹחֶה בַּיָּם.','מִי שׂוֹחֶה?','fish',['sheep','dragon']],
 ['אַבָּא קָנָה עוּגָה לְיוֹם הַהֻלֶּדֶת.','מָה אַבָּא קָנָה?','cake',['shoe','key']],['הַסִּירָה שָׁטָה עַל הַמַּיִם.','מָה שָׁט עַל הַמַּיִם?','boat',['car','ball']],
 ['בַּבֹּקֶר הַשֶּׁמֶשׁ זוֹרַחַת.','מָה זוֹרֵחַ בַּבֹּקֶר?','sun',['moon','cloud']],['נוֹעָה שָׂמָה כּוֹבַע עַל הָרֹאשׁ.','מָה נוֹעָה שָׂמָה עַל הָרֹאשׁ?','hat',['shoe','cup']],
 ['אַבָּא פָּתַח אֶת הַדֶּלֶת בְּמַפְתֵּחַ.','בַּמֶּה אַבָּא פָּתַח אֶת הַדֶּלֶת?','key',['flag','heart']],['הַכִּבְשָׂה אוֹכֶלֶת דֶּשֶׁא בַּשָּׂדֶה.','מִי אוֹכֵל דֶּשֶׁא?','sheep',['fish','bird']]];
function buildWord(back){const pool=shuffle(WORDS.filter(w=>w.syl.length>1)).slice(0,6);let i=0,err=0,gems=0;O.setScreen('sTal','city',back);
  const s=$('#sTal');const run=()=>{const w=pool[i];let k=0,we=0;T.evq('read-build','w'+i+':'+w.syl.length,w.syl.length);T.hudT('בּוֹנִים מִלָּה',T.progressBar(i,pool.length));O.sayNow=T.spk(w.w);
    s.innerHTML='';const card=h('div','prq tqc',`${pic(w)}<div class="slots">${w.syl.map(()=>'<span class="slot2"></span>').join('')}</div>`);s.appendChild(card);
    const row=h('div','chs');shuffle(w.syl.map((x,ix)=>[x,ix])).forEach(([sy,ix])=>{const b=h('button','chb tx',sy);b.onclick=()=>{if(b.disabled)return;
      if(w.syl[k]===sy){const sl=card.querySelectorAll('.slot2')[k];sl.textContent=sy;sl.classList.add('on');b.disabled=true;b.classList.add('ok');k++;sfx.pop(k);
        if(k===w.syl.length){T.eva('read-build',!we,w.syl.length,we);const g=2;gems+=g;O.addGems(g,card);sfx.ok(i);O.floatText(card,'+2');card.querySelector('.slots').classList.add('flash');O.say(T.spk(w.w));const card1=i+1<pool.length?null:T.settleCard('read-build',err,pool.length,gems,back,()=>buildWord(back));T.stay(card,()=>{i++;if(card1)card1();else run();},D(1400));}}
      else{err++;we++;sfx.no();b.classList.remove('shake');void b.offsetWidth;b.classList.add('shake');}};row.appendChild(b);});
    s.appendChild(row);s.appendChild(h('div','lsent','לוֹחֲצִים עַל הַהֲבָרוֹת לְפִי הַסֵּדֶר, מִיָּמִין לִשְׂמֹאל'));};run();}
let dict=null,dictChecked=false;
async function checkDict(){if(dictChecked)return dict;dictChecked=true;try{for(let i=0;i<20&&!(window.claude&&window.claude.use);i++)await new Promise(r=>setTimeout(r,100));if(window.claude&&window.claude.use)dict=await window.claude.use('dictation');}catch(e){dict=null;}return dict;}
checkDict();
function readAloud(back){T.needPerm&&T.needPerm('dictation','כְּדֵי לִקְרֹא בְּקוֹל צָרִיךְ אִשּׁוּר שֶׁל הוֹרֶה לַמִּיקְרוֹפוֹן.');const pool=shuffle(WORDS.slice()).slice(0,6);let i=0,ok=0;O.setScreen('sTal','city',back);const s=$('#sTal'),on=O.sameScr();
  const run=()=>{const w=pool[i];T.hudT('קוֹרְאִים בְּקוֹל',T.progressBar(i,pool.length));O.sayNow='לְחַץ עַל הַמִּיקְרוֹפוֹן וּקְרָא אֶת הַמִּלָּה.';s.innerHTML='';
    const card=h('div','prq tqc',`${pic(w)}<div class="bigw">${w.w}</div><div class="heard" id="heard">לְחַץ עַל הַמִּיקְרוֹפוֹן וּקְרָא אֶת הַמִּלָּה</div>`);s.appendChild(card);
    const row=h('div','btnrow');const mic=h('button','bigbtn blue','🎤 <span>אֲנִי קוֹרֵא</span>');const skip=h('button','bigbtn plain sm',ICON.skip+'<span>דַּלֵּג</span>');row.append(mic,skip);s.appendChild(row);
    const done=good=>{if(good){ok++;O.addGems(2,card);sfx.ok(i);O.floatText(card,'+2');}const st=ok>=5?3:ok>=3?2:1,last=i+1>=pool.length;if(last)T.record('read-voice',st);T.stay(card,()=>{i++;if(!last)run();else T.result({title:'קָרָאתָ יָפֶה!',sub:`קָרָאתָ נָכוֹן ${ok} מִתּוֹךְ ${pool.length}`,stars:st,back,again:()=>readAloud(back)});},D(1300));};
    skip.onclick=()=>done(false);
    mic.onclick=()=>{const d=dict;if(!d){$('#heard').textContent='הַמִּיקְרוֹפוֹן לֹא זָמִין כָּאן';return;}let fin='';
      try{d.onFinal(({text})=>{fin+=' '+text;});d.onPartial(({text})=>{$('#heard').textContent=text;});d.onState(({state})=>{if(state==='idle'&&on()&&card.isConnected){/* #5928 the listening ends by itself, also after he left */const said=T.plainHe(fin).replace(/[^א-ת]/g,''),want=T.plainHe(w.w).replace(/[^א-ת]/g,'');
          const good=said.includes(want);$('#heard').innerHTML=good?'✓ נָכוֹן!':`שָׁמַעְתִּי: ${T.plainHe(fin)||'...'} · נַסֵּה שׁוּב`;if(good)done(true);else sfx.no();}});
        d.start().catch(e=>{if(!on())return;const c=String(e&&(e.code||e.reason||e.message)||e);$('#heard').textContent='הַמִּיקְרוֹפוֹן לֹא אֻשַּׁר';if(/not_granted|dismissed/.test(c)&&T.callParents)T.callParents('הַמִּיקְרוֹפוֹן צָרִיךְ אִשּׁוּר שֶׁל הוֹרֶה.');});$('#heard').textContent='מַקְשִׁיב...';setTimeout(()=>{try{d.stop();}catch(e){}},3500);}catch(e){$('#heard').textContent='הַמִּיקְרוֹפוֹן לֹא זָמִין כָּאן';}};};run();}
building({id:'read',name:'הַסִּפְרִיָּה',color:'#c0392b',bg:'city',icon:()=>X.bookS,blurb:'קוֹרְאִים מִלִּים וּמִשְׁפָּטִים עִם נִקּוּד.',acts:[
  {id:'read-first',name:'אוֹת רִאשׁוֹנָה',icon:()=>X.apple,run:back=>quiz({id:'read-first',title:'אוֹת רִאשׁוֹנָה',bg:'city',back,n:5,gen:()=>{const w=pick(WORDS);const f=first(w);const opts=shuffle([f,...shuffle([...new Set(WORDS.map(first))].filter(x=>x!==f)).slice(0,2)]);
     return {pr:`${pic(w)}<div class="qq">בְּאֵיזוֹ אוֹת מַתְחִילָה הַמִּלָּה?</div>`,opts,ans:opts.indexOf(f),cls:'tx big2',say:'בְּאֵיזוֹ אוֹת מַתְחִילָה הַמִּלָּה?',word:w.w,explain:`<span class="bigw">${w.w}</span>`,key:w.w};}})},
  {id:'read-pw',name:'מִלָּה וּתְמוּנָה',icon:()=>X.cat||SPR.cat,run:back=>quiz({id:'read-pw',title:'אֵיזוֹ מִלָּה?',bg:'city',back,n:5,gen:()=>{const w=pick(WORDS);const opts=shuffle([w,...others(w,2)]);return {pr:`${pic(w)}<div class="qq">אֵיזוֹ מִלָּה מַתְאִימָה לַתְּמוּנָה?</div>`,opts:opts.map(x=>x.w),ans:opts.indexOf(w),cls:'tx',key:w.w};}})},
  {id:'read-wp',name:'תְּמוּנָה לַמִּלָּה',icon:()=>X.sun,run:back=>quiz({id:'read-wp',title:'אֵיזוֹ תְּמוּנָה?',bg:'city',back,n:5,gen:()=>{const w=pick(WORDS);const opts=shuffle([w,...others(w,3)]);return {pr:`<div class="bigw">${w.w}</div><div class="qq">אֵיזוֹ תְּמוּנָה מַתְאִימָה לַמִּלָּה?</div>`,opts:opts.map(pic),ans:opts.indexOf(w),cls:'picb',key:w.w};}})},
  {id:'read-build',name:'בּוֹנִים מִלָּה',icon:()=>X.puzzle,run:buildWord},
  {id:'read-sent',name:'קוֹרְאִים מִשְׁפָּט',icon:()=>X.bookS,run:back=>quiz({id:'read-sent',title:'קוֹרְאִים מִשְׁפָּט',bg:'city',back,n:5,gen:()=>{const [t,qq,a,ds]=pick(SENT);const opts=shuffle([a,...ds]);return {pr:`<div class="sent">${t}</div><div class="qq">${qq}</div>`,opts:opts.map(k=>`<span class="pic">${ALLSPR(k)}</span>`),ans:opts.indexOf(a),cls:'picb',key:t};}})},
  {id:'read-voice',name:'קוֹרְאִים בְּקוֹל',icon:()=>'<span style="font-size:34px">🎤</span>',avail:()=>!!dict,noDaily:true,run:readAloud}]});
/* English */
const EW=WORDS.filter(w=>w.en);
building({id:'eng',name:'אַנְגְּלִית',color:'#3a8fc4',bg:'sea',icon:()=>X.abc,blurb:'מִלִּים רִאשׁוֹנוֹת בְּאַנְגְּלִית. לוֹחֲצִים עַל הָרַמְקוֹל כְּדֵי לִשְׁמֹעַ.',acts:[
  {id:'eng-letter',name:'אוֹתִיּוֹת',icon:()=>X.abc,run:back=>quiz({id:'eng-letter',title:'אַנְגְּלִית: אוֹתִיּוֹת',bg:'sea',back,n:5,gen:()=>{const w=pick(EW);const L=w.en[0].toUpperCase();const opts=shuffle([w,...shuffle(EW.filter(x=>x.en[0]!==w.en[0])).slice(0,2)]);
     return {pr:`<div class="bigw ltr">${L} ${L.toLowerCase()}</div><div class="qq">אֵיזוֹ תְּמוּנָה מַתְחִילָה בָּאוֹת הַזֹּאת?</div>`,opts:opts.map(pic),ans:opts.indexOf(w),cls:'picb',play:()=>sayEn(L+'. '+w.en),auto:1,explain:`<span class="ltr bigw">${w.en}</span>`,key:L};}})},
  {id:'eng-word',name:'מִלִּים',icon:()=>X.ball,run:back=>quiz({id:'eng-word',title:'אַנְגְּלִית: מִלִּים',bg:'sea',back,n:5,gen:()=>{const w=pick(EW);const opts=shuffle([w,...others(w,2,x=>!!x.en)]);
     return {pr:`${pic(w)}<div class="qq">אֵיךְ אוֹמְרִים בְּאַנְגְּלִית?</div>`,opts:opts.map(x=>x.en),ans:opts.indexOf(w),cls:'en',ltr:1,play:()=>sayEn(w.en),explain:`<span class="ltr bigw">${w.en}</span> = ${w.w}`,key:w.en};}})},
  {id:'eng-listen',name:'מַקְשִׁיבִים',icon:()=>'<span style="font-size:34px">👂</span>',run:back=>quiz({id:'eng-listen',title:'אַנְגְּלִית: מַקְשִׁיבִים',bg:'sea',back,n:5,gen:()=>{const w=pick(EW);const opts=shuffle([w,...others(w,3,x=>!!x.en)]);
     return {pr:`<div class="qq">הַקְשֵׁב לַמִּלָּה וּבְחַר תְּמוּנָה</div>`,opts:opts.map(pic),ans:opts.indexOf(w),cls:'picb',play:()=>sayEn(w.en),auto:1,playLbl:'שׁוּב',explain:`<span class="ltr bigw">${w.en}</span> = ${w.w}`,key:w.en};}})}]});
/* World & Israel */
const FL={il:['יִשְׂרָאֵל','<rect width="60" height="40" fill="#fff"/><rect y="4" width="60" height="5" fill="#0038b8"/><rect y="31" width="60" height="5" fill="#0038b8"/><path d="M30 12 L37 24 L23 24Z M30 28 L23 16 L37 16Z" fill="none" stroke="#0038b8" stroke-width="1.8"/>'],
 jp:['יַפָּן','<rect width="60" height="40" fill="#fff"/><circle cx="30" cy="20" r="11" fill="#bc002d"/>'],fr:['צָרְפַת','<rect width="20" height="40" fill="#0055a4"/><rect x="20" width="20" height="40" fill="#fff"/><rect x="40" width="20" height="40" fill="#ef4135"/>'],
 it:['אִיטַלְיָה','<rect width="20" height="40" fill="#009246"/><rect x="20" width="20" height="40" fill="#fff"/><rect x="40" width="20" height="40" fill="#ce2b37"/>'],de:['גֶּרְמַנְיָה','<rect width="60" height="14" fill="#000"/><rect y="13" width="60" height="14" fill="#dd0000"/><rect y="26" width="60" height="14" fill="#ffce00"/>'],
 nl:['הוֹלַנְד','<rect width="60" height="14" fill="#ae1c28"/><rect y="13" width="60" height="14" fill="#fff"/><rect y="26" width="60" height="14" fill="#21468b"/>'],se:['שְׁוֶדְיָה','<rect width="60" height="40" fill="#006aa7"/><rect x="18" width="7" height="40" fill="#fecc00"/><rect y="16" width="60" height="7" fill="#fecc00"/>'],
 ch:['שְׁוַיְץ','<rect width="60" height="40" fill="#da291c"/><rect x="26" y="9" width="8" height="22" fill="#fff"/><rect x="19" y="16" width="22" height="8" fill="#fff"/>'],ua:['אוּקְרַאִינָה','<rect width="60" height="20" fill="#0057b7"/><rect y="20" width="60" height="20" fill="#ffd700"/>'],
 ie:['אִירְלַנְד','<rect width="20" height="40" fill="#169b62"/><rect x="20" width="20" height="40" fill="#fff"/><rect x="40" width="20" height="40" fill="#ff883e"/>']};
const flag=k=>`<svg class="flagsvg" viewBox="0 0 60 40" aria-hidden="true">${FL[k][1]}</svg>`;
const ANI=[['קֶנְגּוּרוּ','אוֹסְטְרַלְיָה',['אֵירוֹפָּה','אַפְרִיקָה']],['קוֹאָלָה','אוֹסְטְרַלְיָה',['אַסְיָה','אֵירוֹפָּה']],['אַרְיֵה','אַפְרִיקָה',['אוֹסְטְרַלְיָה','אֵירוֹפָּה']],['גִ׳ירָפָה','אַפְרִיקָה',['אוֹסְטְרַלְיָה','אַנְטַארְקְטִיקָה']],
 ['פַּנְדָּה','אַסְיָה',['אַפְרִיקָה','אוֹסְטְרַלְיָה']],['טִיגְרִיס','אַסְיָה',['אוֹסְטְרַלְיָה','אֵירוֹפָּה']],['פִּינְגְּוִין קֵיסָרִי','אַנְטַארְקְטִיקָה',['אַסְיָה','אֵירוֹפָּה']],['לָאמָה','דְּרוֹם אֲמֶרִיקָה',['אַפְרִיקָה','אוֹסְטְרַלְיָה']],['עַצְלָן','דְּרוֹם אֲמֶרִיקָה',['אֵירוֹפָּה','אַסְיָה']]];
const ISR=[['מָה הָעִיר הַבִּירָה שֶׁל יִשְׂרָאֵל?','יְרוּשָׁלַיִם',['חֵיפָה','אֵילַת']],['אֵיזֶה יָם יֵשׁ בְּאֵילַת?','הַיָּם הָאָדֹם',['הַיָּם הַתִּיכוֹן','יָם הַמֶּלַח']],
 ['בְּאֵיזֶה יָם הַמַּיִם כָּל כָּךְ מְלוּחִים שֶׁאֶפְשָׁר לָצוּף בְּקַלּוּת?','יָם הַמֶּלַח',['הַיָּם הָאָדֹם','הַכִּנֶּרֶת']],['מָה הַצְּבָעִים שֶׁל דֶּגֶל יִשְׂרָאֵל?','כָּחֹל וְלָבָן',['אָדֹם וְלָבָן','יָרֹק וְצָהֹב']],
 ['הַכִּנֶּרֶת הִיא...','אֲגַם',['הַר','מִדְבָּר']],['אֵיזֶה מִדְבָּר יֵשׁ בִּדְרוֹם יִשְׂרָאֵל?','הַנֶּגֶב',['הַגָּלִיל','הַגּוֹלָן']],['הַחֶרְמוֹן הוּא...','הַר',['יָם','עִיר']]];T.ISR=ISR;
/* #1412 the answer words of these fixed banks (flags, continents, our country) go to the pregen list from the banks, not only from the sweep sample */
TAL.addChoices([...Object.values(FL).map(x=>x[0]),...ANI.flatMap(x=>[x[1],...x[2]]),...ISR.flatMap(x=>[x[1],...x[2]])]);
building({id:'world',name:'הָעוֹלָם וְיִשְׂרָאֵל',color:'#4fae4f',bg:'valley',icon:()=>X.globe,blurb:'דְּגָלִים, יַבָּשׁוֹת וְהָאָרֶץ שֶׁלָּנוּ.',acts:[
  {id:'world-flag',name:'דְּגָלִים',icon:()=>flag('il'),run:back=>quiz({id:'world-flag',pool:1,title:'דְּגָלִים',bg:'valley',back,n:5,gen:()=>{const ks=Object.keys(FL);const k=pick(ks);const opts=shuffle([k,...shuffle(ks.filter(x=>x!==k)).slice(0,2)]);return {pr:`${flag(k)}<div class="qq">שֶׁל אֵיזוֹ מְדִינָה הַדֶּגֶל?</div>`,opts:opts.map(x=>FL[x][0]),ans:opts.indexOf(k),cls:'tx',key:k};}})},
  {id:'world-ani',name:'אֵיפֹה הֵם גָּרִים?',icon:()=>X.globe,run:back=>quiz({id:'world-ani',lesson:'world-cont',pool:1,title:'אֵיפֹה הֵם גָּרִים?',bg:'valley',back,n:5,gen:()=>{const [a,c,ds]=pick(ANI);const opts=shuffle([c,...ds]);return {pr:`<div class="bigw">${a}</div><div class="qq">בְּאֵיזוֹ יַבֶּשֶׁת חַי בַּעַל הַחַיִּים הַזֶּה בַּטֶּבַע?</div>`,opts,ans:opts.indexOf(c),cls:'tx',key:a};}})},
  {id:'world-il',name:'הָאָרֶץ שֶׁלָּנוּ',icon:()=>flag('il'),run:back=>quiz({id:'world-il',pool:1,title:'הָאָרֶץ שֶׁלָּנוּ',bg:'valley',back,n:5,gen:()=>{const [q,a,ds]=pick(ISR);const opts=shuffle([a,...ds]);return {pr:`<div class="sent">${q}</div>`,opts,ans:opts.indexOf(a),cls:'tx',key:q};}})}]});
/* Bedtime stories */
const STORIES=[
 {t:'הַחֲתוּלָה וְהַכַּדּוּר הָאָדֹם',hw:[['הִתְגַּלְגֵּל','🌀'],['פָּנָס','🔦'],['חֹשֶׁךְ','🌑']],spr:['cat','ball'],gk:'sci',goal:'כדי לראות צריך אור',s:['לְנוֹעָה יֵשׁ חֲתוּלָה קְטַנָּה בְּשֵׁם מִיצִי.','מִיצִי אוֹהֶבֶת לְשַׂחֵק בְּכַדּוּר אָדֹם.','יוֹם אֶחָד הַכַּדּוּר הִתְגַּלְגֵּל מִתַּחַת לַמִּטָּה.','מִתַּחַת לַמִּטָּה הָיָה חֹשֶׁךְ, וּמִיצִי לֹא מָצְאָה אוֹתוֹ.','נוֹעָה הֵבִיאָה פָּנָס, וְהָאוֹר הֵאִיר מִתַּחַת לַמִּטָּה.','עִם אוֹר רוֹאִים! הִנֵּה הַכַּדּוּר! מִיצִי קָפְצָה מִשִּׂמְחָה.'],
  q:[['אֵיזֶה צֶבַע הַכַּדּוּר?','אָדֹם',['כָּחֹל','יָרֹק']],['מָה עָזַר לְנוֹעָה לִמְצֹא אֶת הַכַּדּוּר?','פָּנָס',['מַפְתֵּחַ','סֵפֶר']],['לָמָּה הַפָּנָס עָזַר?','כִּי צָרִיךְ אוֹר כְּדֵי לִרְאוֹת',['כִּי הַפָּנָס כָּבֵד','כִּי הַפָּנָס עוֹשֶׂה רַעַשׁ']]],les:2},
 {t:'הַזֶּרַע שֶׁל {{KID_NAME_NIKUD}}',hw:[['הָעָצִיץ','🪴'],['נֶבֶט','🌱'],['הִשְׁקָה','💧']],spr:['flower','sun'],gk:'sci',goal:'צמח צריך מים ואור',s:['{{KID_NAME_NIKUD}} שָׁתַל זֶרַע קָטָן בְּעָצִיץ.','כָּל בֹּקֶר הוּא הִשְׁקָה אוֹתוֹ בְּמַיִם.','הוּא שָׂם אֶת הָעָצִיץ לְיַד הַחַלּוֹן, בַּשֶּׁמֶשׁ, כִּי צֶמַח צָרִיךְ אוֹר.','אַחֲרֵי שָׁבוּעַ יָצָא נֶבֶט יָרֹק.','אַחֲרֵי חֹדֶשׁ פָּרַח פֶּרַח צָהֹב וְיָפֶה.','{{KID_NAME_NIKUD}} הָיָה גֵּאֶה מְאוֹד.'],
  q:[['אֵיזֶה צֶבַע הָיָה הַפֶּרַח?','צָהֹב',['אָדֹם','סָגֹל']],['מָה יָצָא מֵהַזֶּרַע אַחֲרֵי שָׁבוּעַ?','נֶבֶט יָרֹק',['תַּפּוּחַ','אֶבֶן']],['מָה צָרִיךְ צֶמַח כְּדֵי לִגְדֹּל?','מַיִם וְאוֹר שֶׁמֶשׁ',['חֹשֶׁךְ וְשֶׁקֶט','מוּזִיקָה וְעוּגָה']]],les:2},
 {t:'הַדְּרָקוֹן שֶׁפָּחַד מֵהַחֹשֶׁךְ',hw:[['דְּרָקוֹן','🐉'],['כּוֹכָבִים','⭐'],['נוֹצְצִים','✨']],spr:['dragon','moon'],gk:'sci',goal:'למה רואים כוכבים רק בלילה',s:['נִיצוֹץ הָיָה דְּרָקוֹן קָטָן וְאַמִּיץ.','הוּא לֹא פָּחַד מִשּׁוּם דָּבָר, חוּץ מֵהַחֹשֶׁךְ.','פִּיקְסֶל הֶחָתוּל אָמַר: "בּוֹא נִסְתַּכֵּל עַל הַשָּׁמַיִם."','הֵם יָצְאוּ הַחוּצָה, וְהַשָּׁמַיִם הָיוּ מְלֵאִים כּוֹכָבִים נוֹצְצִים.','פִּיקְסֶל אָמַר: "הַכּוֹכָבִים שָׁם גַּם בַּיּוֹם, אֲבָל אוֹר הַשֶּׁמֶשׁ חָזָק מְאוֹד, וְלָכֵן לֹא רוֹאִים אוֹתָם."','"רַק בַּחֹשֶׁךְ רוֹאִים כּוֹכָבִים!" אָמַר נִיצוֹץ. מֵאָז הוּא אוֹהֵב אֶת הַלַּיְלָה.'],
  q:[['מִמָּה פָּחַד נִיצוֹץ?','מֵהַחֹשֶׁךְ',['מִכְּלָבִים','מִמַּיִם']],['מָה הֵם רָאוּ בַּשָּׁמַיִם?','כּוֹכָבִים',['שֶׁמֶשׁ','גֶּשֶׁם']],['לָמָּה לֹא רוֹאִים כּוֹכָבִים בַּיּוֹם?','כִּי אוֹר הַשֶּׁמֶשׁ חָזָק מְאוֹד',['כִּי הַכּוֹכָבִים יְשֵׁנִים','כִּי הַכּוֹכָבִים נוֹפְלִים']]],les:2},
 {t:'יוֹם הַהֻלֶּדֶת שֶׁל סַבְתָּא',hw:[['הַהֻלֶּדֶת','🎂'],['נֵרוֹת','🕯️'],['בַּעֲשָׂרוֹת','🔟']],spr:['cake','heart'],gk:'math',goal:'ספירה בעשרות: 7 נרות של 10 שנים = 70',s:['הַיּוֹם יוֹם הַהֻלֶּדֶת שֶׁל סַבְתָּא. הִיא בַּת שִׁבְעִים!','{{KID_NAME_NIKUD}} וְאַבָּא אָפוּ עוּגַת שׁוֹקוֹלָד.','עַל הָעוּגָה הֵם שָׂמוּ שִׁבְעָה נֵרוֹת: נֵר אֶחָד לְכָל עֶשֶׂר שָׁנִים.','{{KID_NAME_NIKUD}} סָפַר בַּעֲשָׂרוֹת: עֶשֶׂר, עֶשְׂרִים, שְׁלוֹשִׁים, אַרְבָּעִים, חֲמִשִּׁים, שִׁשִּׁים, שִׁבְעִים!','כָּל הַמִּשְׁפָּחָה שָׁרָה לָהּ שִׁיר, וְסַבְתָּא כִּבְּתָה אֶת הַנֵּרוֹת.','הִיא חִבְּקָה אֶת {{KID_NAME_NIKUD}} וְאָמְרָה: "אַתָּה יוֹדֵעַ לִסְפֹּר בַּעֲשָׂרוֹת!"'],
  q:[['אֵיזוֹ עוּגָה הֵם אָפוּ?','שׁוֹקוֹלָד',['גְּבִינָה','תַּפּוּחִים']],['כַּמָּה נֵרוֹת הָיוּ עַל הָעוּגָה?','7',['70','10']],['כָּל נֵר הוּא עֶשֶׂר שָׁנִים. לְסָבָא יֵשׁ שִׁשָּׁה נֵרוֹת. בֶּן כַּמָּה סָבָא?','60',['6','16']]],les:2},
 {t:'הַסִּירָה שֶׁל דָּנִי',hw:[['סִירָה','⛵'],['בַּשְּׁלוּלִית','💦'],['סָפַג','🧽']],spr:['boat','cloud'],gk:'sci',goal:'נייר סופג מים ונהיה רך, עץ צף ונשאר חזק',s:['דָּנִי בָּנָה סִירָה מִנְּיָר.','הוּא שָׂם אוֹתָהּ בַּשְּׁלוּלִית שֶׁלְּיַד הַבַּיִת.','רוּחַ נָשְׁבָה, וְהַסִּירָה שָׁטָה מַהֵר.','פִּתְאוֹם הִתְחִיל גֶּשֶׁם. הַנְּיָר סָפַג מַיִם, נִהְיָה רַךְ וְשָׁקַע.','דָּנִי הֵבִין: נְיָר סוֹפֵג מַיִם, אֲבָל עֵץ צָף וְנִשְׁאָר חָזָק.','בַּפַּעַם הַבָּאָה הוּא יִבְנֶה סִירָה מֵעֵץ!'],
  q:[['מִמָּה הָיְתָה הַסִּירָה?','מִנְּיָר',['מֵעֵץ','מִבַּרְזֶל']],['מָה קָרָה כְּשֶׁהִתְחִיל גֶּשֶׁם?','הַנְּיָר סָפַג מַיִם',['הַסִּירָה עָפָה','הַשֶּׁמֶשׁ זָרְחָה']],['לָמָּה כְּדַאי לִבְנוֹת סִירָה מֵעֵץ?','כִּי עֵץ צָף וְלֹא נִהְיָה רַךְ בַּמַּיִם',['כִּי עֵץ יָפֶה יוֹתֵר','כִּי עֵץ שָׁט גַּם בְּלִי מַיִם']]],les:2},
 {t:'חָכָם הַיַּנְשׁוּף סוֹפֵר כּוֹכָבִים',hw:[['יַנְשׁוּף','🦉'],['כּוֹכָבִים','⭐'],['חֶשְׁבּוֹן','➕']],spr:['owl','star'],gk:'math',goal:'חיבור: 10 ועוד 5 הם 15',s:['בַּיַּעַר גָּר יַנְשׁוּף חָכָם.','בַּיּוֹם הוּא יָשֵׁן, וּבַלַּיְלָה הוּא עֵר וְסוֹפֵר אֶת הַכּוֹכָבִים.','בַּלַּיְלָה הָרִאשׁוֹן הוּא סָפַר עֲשָׂרָה כּוֹכָבִים.','בַּלַּיְלָה הַשֵּׁנִי הוּא סָפַר עוֹד חֲמִשָּׁה.','"עֲשָׂרָה וְעוֹד חֲמִשָּׁה, כַּמָּה זֶה בְּיַחַד?" שָׁאַל חָכָם.','חָכָם חִיֵּךְ: "חֶשְׁבּוֹן זֶה כֵּיף!"'],
  q:[['אֵיפֹה גָּר הַיַּנְשׁוּף?','בַּיַּעַר',['בַּיָּם','בָּעִיר']],['כַּמָּה כּוֹכָבִים הוּא סָפַר בַּלַּיְלָה הָרִאשׁוֹן?','10',['5','15']],['כַּמָּה כּוֹכָבִים הוּא סָפַר בְּסַךְ הַכֹּל?','15',['10','5']]],les:2}];
/* ---------- a story screen (#355): the bedtime stories here and the story bank (read-bank2.js) ----------
   Read first, listen later: the read-aloud help follows the kid's story level (READBANK2.level('story'), 1-5).
   line / all = seconds until the per-line 🔊 / the whole-story "read to me" show (null = never); wrong = what a wrong answer shows at once.
   Every question has one "📖 to the story" button; the story opens over the question (its state is kept) with one button back. */
const READ_HELP=[{band:'low',to:2,line:0,all:10,wrong:['line','all']},{band:'mid',to:4,line:25,all:25,wrong:['line','all']},{band:'top',to:5,line:null,all:null,wrong:['line']}];
const helpOf=lv=>READ_HELP.find(b=>lv<=b.to)||READ_HELP[READ_HELP.length-1];
/* #613 the parent's one "reading help" setting (O.readHelp) picks the rule: read to him = the line taps and "read to me" at once;
   tries first = the level table above, its wait from the setting (the lowest level keeps about half: 10 s of 25); reads alone = both only after a wrong answer */
const storyHelp=lv=>{const r=O.readHelp?O.readHelp():{m:'try',w:25};
  if(r.m==='read')return {band:'read',line:0,all:0,wrong:['line','all']};
  if(r.m==='alone')return {band:'alone',line:null,all:null,wrong:['line','all']};
  const b=helpOf(lv);return b.all==null?b:Object.assign({},b,{line:b.line&&r.w,all:b.band==='low'?Math.round(r.w*.4):r.w});};
/* #731 story chapters: n lines -> [[from,to],...]; up to 4 lines stay one chapter, longer ones are cut in pieces of at most 3 lines */
/* #2389 the sentence of a story that answers a why-question: the line sharing the most words with the right answer (nikud, tags and a one-letter prefix ignored); -1 = none shares a word */
const WPL=s=>String(s).replace(/<[^>]*>/g,' ').replace(/[\u0591-\u05C7]/g,'');
T.isWhy=pr=>/^\s*(לָמָּה|מַדּוּעַ|מדוע)(\s|$)/.test(String(pr).replace(/<[^>]*>/g,' '));
T.whyJump=(lines,ans)=>{const W=s=>WPL(s).split(/[^א-ת]+/).filter(x=>x.length>1),pre=w=>w.length>3&&/^[הובכלמש]/.test(w)?w.slice(1):w,STOP=new Set(['כי','של','עם','את','לא','על','אל','הוא','היא','הם','גם','כדי']);
  const aw=new Set(W(ans).filter(x=>!STOP.has(x)).flatMap(x=>[x,pre(x)]));let best=-1,bs=0;lines.forEach((l,i)=>{const s=[...new Set(W(l).map(pre))].filter(x=>aw.has(x)).length;if(s>bs){bs=s;best=i;}});return best;};
T.storyChapters=n=>{if(n<=4)return [[0,n]];const k=Math.ceil(n/3),out=[];let a=0;for(let i=0;i<k;i++){const b=a+Math.ceil((n-a)/(k-i));out.push([a,b]);a=b;}return out;};
const STORY_SAY='קְרָא אֶת הַסִּפּוּר, וְאַחַר כָּךְ עוֹנִים עַל שְׁאֵלוֹת.';
const storyLv=()=>{try{const R=window.READBANK2;return R&&R.level?R.level('story')|0||1:1;}catch(e){return 1;}};
let SS=null;   /* the story being played: {id, t0, lv, help, wrong, heard, log} */
/* a story he listened to (whole or a line) is marked: only stories read alone move the story level up (read-bank2.js) */
O.on('tlDone',id=>{if(SS&&SS.id===id){const c=T.S().tl[id];if(c){c.l=SS.heard?1:0;O.persist();}}});
/* #420: a story word as said and stored: letters and nikud only (no punctuation, no markup) */
const HW_T='מִלִּים שֶׁנִּפְגֹּשׁ בַּסִּפּוּר';
const swd=t=>String(t||'').replace(/[^\u0591-\u05C7\u05D0-\u05EA]/g,'');
const stoks=line=>String(line||'').replace(/<[^>]+>/g,' ').split(/\s+/).map(swd).filter(Boolean);
/* every word of every story (bedtime + the story bank), for the voice pregen: a tapped word is said alone */
T.storyWordList=()=>{const out=new Set([HW_T]);const R=window.READBANK2;[...STORIES,...((R&&R.stories)||[])].forEach(st=>{st.s.forEach(l=>stoks(l).forEach(w=>out.add(w)));(st.hw||[]).forEach(x=>out.add(x[0]));});return [...out];};
T.HW_T=HW_T;
function storyScreen(o){/* o: {act (activity id for the day log), id (quiz id), title (html), name (quiz title), tp (plain title), goal, spr:[html,html], lines:[html], vl:[vocalized lines, when lines may lack nikud], hw:[[word, picture]] (#420), q:[{pr, say, a, ds}], back, qback, end(err, heard): after the last question (#360)} */
  const lv=storyLv(),help=storyHelp(lv);const ss=SS={id:o.id,t0:Date.now(),lv,help,wrong:false,heard:false,log:{t:o.tp,g:o.goal||'',lv,r:'a'}};
  if(window.DAYLOG&&DAYLOG.note)DAYLOG.note(o.act,ss.log);
  const shows=k=>(ss.wrong&&help.wrong.includes(k))||(help[k]!=null&&Date.now()-ss.t0>=D(help[k]*1000));
  const heard=()=>{ss.heard=true;ss.log.r='l';};
  /* the story and, under its last line (normal flow, never over the text), one row: one 🔊 "read to me" (when allowed) and one forward "▶ הַמְשֵׁךְ" (G2/G4: no per-line 🔊, a tap on a line reads it) */
  function page(box,fwd,r){const pg=h('div','story');r=r||[0,o.lines.length];pg.innerHTML=`<div class="sth"><span>${o.spr[0]}</span><h2>${o.title}</h2><span>${o.spr[1]}</span></div>`+o.lines.map((x,i)=>i>=r[0]&&i<r[1]?`<p class="sl" data-i="${i}">${x}</p>`:'').join('');box.appendChild(pg);
    const row=h('div','btnrow strow');const rd=h('button','bigbtn blue sm strd',ICON.say);rd.setAttribute('aria-label','הַקְרֵא לִי');row.append(rd,fwd);box.appendChild(row);
    const mark=i=>pg.querySelectorAll('.sl').forEach(p=>p.classList.toggle('cur',+p.dataset.i===i));
    pg.addEventListener('click',e=>{if(e.target.closest('.rdb'))heard();},true);
    /* a tap on a word says just that word (with nikud) and keeps it for word practice the next day (#420); 🔊 reads the line */
    const vl=(o.vl||o.lines).map(stoks);if(T.rdWords)pg.querySelectorAll('.sl').forEach(p=>T.rdWords(p));
    const tapWord=(p,w)=>{const ws=T.rdWords?T.rdWords(p):[],j=ws.indexOf(w),v=vl[+p.dataset.i]||[];const wd=v.length===ws.length&&v[j]?v[j]:swd(w.textContent);if(!wd)return false;
      if(T.readStop)T.readStop();ws.forEach(x=>x.classList.toggle('on',x===w));setTimeout(()=>w.classList.remove('on'),D(1200));O.say(wd);
      const R=window.READBANK2;if(R&&R.ask)R.ask(wd);return true;};
    pg.querySelectorAll('.sl').forEach(p=>p.onclick=e=>{if(pg.classList.contains('noline'))return;heard();const w=e&&e.target&&e.target.closest&&e.target.closest('.rw');if(w&&p.contains(w)&&tapWord(p,w))return;mark(+p.dataset.i);if(T.readEl)T.readEl(p);else O.say(T.spk(p.textContent));});
    rd.onclick=()=>{heard();const els=[...pg.querySelectorAll('.sl')];T.readSeq(els,mark);};/* the game voice, never the browser voice directly (#36) */
    const upd=()=>{if(!pg.isConnected)return;pg.classList.toggle('noline',!shows('line'));rd.hidden=!shows('all');};
    upd();[help.line,help.all].forEach(sec=>{if(sec==null)return;const left=D(sec*1000)-(Date.now()-ss.t0);if(left>0)setTimeout(upd,left+30);});
    return pg;}
  /* #2389 the story's why-question (the first "why?", once per story): the 📖 opens the story with the sentence that answers it lit and in view (no new button); other questions open the story as before */
  const peek=(wrap,qq)=>{const s=wrap.parentNode,say0=O.sayNow;try{O.track&&O.track('peek',{m:o.id});}catch(e){}/* #1926 */O.hush();wrap.hidden=true;const box=h('div','stpeek');s.appendChild(box);O.sayNow='';
    const bk=h('button','bigbtn stback',ICON.play+'<span>הַמְשֵׁךְ</span>');bk.onclick=()=>{T.readStop&&T.readStop();box.remove();wrap.hidden=false;O.sayNow=say0;};
    const pg=page(box,bk);s.scrollTop=0;
    if(qq&&qq.jump>=0){const ln=pg.querySelector('.sl[data-i="'+qq.jump+'"]');if(ln){ln.classList.add('cur');pg.dataset.jump=qq.jump;try{ln.scrollIntoView({block:'center'});}catch(e){}}}};
  const wj=o.q.findIndex(q=>T.isWhy(q.pr)),wjLine=wj<0?-1:o.q[wj].ev>=0?o.q[wj].ev:T.whyJump(o.vl||o.lines,o.q[wj].a);
  const questions=()=>{O.hush();T.readStop&&T.readStop();quiz({id:o.id,title:o.name,bg:'final',back:o.qback||o.back,n:o.q.length,
    gen:i=>{const q=o.q[i];/* the index, not a counter: "again" restarts at 0 (#350) */const opts=shuffle([q.a,...q.ds]);return {pr:`<div class="sent">${q.pr}</div>`,opts,ans:opts.indexOf(q.a),cls:'tx',say:q.say,key:q.pr,jump:wj===i?wjLine:-1};},
    onWrong:()=>{ss.wrong=true;},end:err=>{if(o.end)o.end(err,ss.heard);},side:{lbl:'📖 <span>לַסִּפּוּר</span>',open:peek}});};
  O.setScreen('sTal','final',o.back);T.hudT('סִפּוּר');const s=$('#sTal');s.innerHTML='';
  /* #420: "words we will meet": 2-3 hard words of the story with a picture, a tap says the word */
  if(o.hw&&o.hw.length){const c=h('div','sthw',`<div class="sthwt">${HW_T}</div>`);const r=h('div','sthwr');
    o.hw.forEach(([w,pic])=>{const b=h('button','hwt',`<span class="hwp">${pic}</span><span class="hww">${w}</span>`);b.type='button';b.onclick=()=>{O.sfx.pop(1);O.say(w);};r.appendChild(b);});c.appendChild(r);s.appendChild(c);}
  /* #731 chapters: a long story is read in chapters of about 3 lines; the one button of a chapter is "continue", the last one leads to the questions */
  const ch=T.storyChapters(o.lines.length);
  const chapter=k=>{if(k){s.querySelectorAll('.story,.strow,.sthw').forEach(x=>x.remove());T.readStop&&T.readStop();O.hush();}
    const go=h('button','bigbtn stgo',ICON.play+'<span>הַמְשֵׁךְ</span>');const c0=Date.now(),nx=k<ch.length-1?()=>chapter(k+1):questions;go.onclick=()=>{try{O.track&&O.track('chap',{m:o.id,c:k,ms:Date.now()-c0});}catch(e){}nx();};/* #1926 chapter reading time, numbers only */
    /* #1075 light read gate: the way to the questions opens only after a short reading time of the last chapter (about 1 s a line, at least 3 s); until then the story is the only thing on the screen. Tests (__fast) skip it unless __storyGate is set; #1082 trial 'story-gate': the gate is off on the trial's off days */
    if(k===ch.length-1&&(!window.__fast||window.__storyGate)&&window.TAL_trial('story-gate')){const lines=ch[k][1]-ch[k][0];go.hidden=true;go.classList.add('gated');ss.gate=1;setTimeout(()=>{go.hidden=false;go.classList.remove('gated');ss.gate=0;},D(Math.max(3000,lines*1000)));}
    page(s,go,ch[k]);s.scrollTop=0;};
  chapter(0);
  if(help.band!=='read'&&window.FRIEND&&FRIEND.readFirst){O.sayNow=T.spk(FRIEND.READFIRST);FRIEND.readFirst();}else O.sayNow=STORY_SAY;}   /* read to him: no "try alone first" */
T.addSay([STORY_SAY]);T.storyScreen=storyScreen;T.READ_HELP=READ_HELP;T.helpOf=helpOf;T.storyHelp=storyHelp;window.__story={get ss(){return SS;}};
function readStory(k,back,qb){const st=STORIES[k];storyScreen({act:'story-'+k,id:'story-'+k,title:st.t,name:st.t,tp:T.plainHe(st.t),goal:st.goal,spr:st.spr.map(x=>ALLSPR(x)),lines:st.s,hw:st.hw,
  q:st.q.map(([pr,a,ds])=>({pr,a,ds})),back,qback:qb||(back&&back.home?back:()=>openStories(back))});}/* #832: a story that is a path step goes on along the path; from the building or 'something else' it goes to the list; #3396 qb: from the shelf of a path step the questions' end goes on along the path too */
/* #3396 step = the story step of the day path that opened the shelf: unread stories first, the picked story takes the step's place, its finish goes on along the path (back = the path's back) */
function openStories(back,step){O.setScreen('sTal','final',back);T.hudT('סִפּוּרֵי עֶרֶב');const s=$('#sTal');s.innerHTML='';s.appendChild(h('div','whead',`<span class="gd">${X.moon}</span><h1>סִפּוּרֵי עֶרֶב</h1>`));
  const g=h('div','acts');const ord=STORIES.map((x,k)=>k);if(step)ord.sort((a,b)=>T.actTried('story-'+a)-T.actTried('story-'+b));/* stable: the unread ones first, each group in the list's order */ord.forEach(k=>{const st=STORIES[k];const n=(T.S().tl['story-'+k]||{}).s|0;const c=h('button','actc',`<span class="ai">${ALLSPR(st.spr[0])}</span><span class="an">${st.t}</span><span class="st">${[0,1,2].map(j=>j<n?SPR.star:SPR.starOff).join('')}</span>`);c.dataset.act='story-'+k;T.newDot(c,T.actTried('story-'+k));c.onclick=()=>{T.markVisit('v:story-'+k);O.evVia&&O.evVia('stories-list');O.evMission&&O.evMission('story-'+k);if(step){T.storyStepPick(step,'story-'+k);step='story-'+k;}/* the story now holds the step's slot: Back to the shelf and a second pick swap from there */readStory(k,()=>openStories(back,step),step?back:undefined);};g.appendChild(c);});s.appendChild(g);}
T.STORIES=STORIES;T.readStory=readStory;
building({id:'stories',name:'סִפּוּרֵי עֶרֶב',color:'#6c4fc1',bg:'clock',icon:()=>X.moon,blurb:'סִפּוּרִים קְצָרִים לִקְרִיאָה, עִם שְׁאֵלוֹת בַּסּוֹף.',acts:STORIES.map((st,k)=>({id:'story-'+k,name:st.t,icon:()=>ALLSPR(st.spr[0]),run:back=>readStory(k,back)}))});
T.openStories=openStories;
})();

/* ===== TYPING (Hebrew keyboard) ===== */
(()=>{'use strict';const O=window.OREN,T=window.TAL;if(!O||!T)return;const {h,$,rand,pick,SPR,ICON}=O;const {X,building}=T;const sfx=O.sfx;
const CODE={KeyE:'ק',KeyR:'ר',KeyT:'א',KeyY:'ט',KeyU:'ו',KeyI:'ן',KeyO:'ם',KeyP:'פ',KeyA:'ש',KeyS:'ד',KeyD:'ג',KeyF:'כ',KeyG:'ע',KeyH:'י',KeyJ:'ח',KeyK:'ל',KeyL:'ך',Semicolon:'ף',KeyZ:'ז',KeyX:'ס',KeyC:'ב',KeyV:'ה',KeyB:'נ',KeyN:'מ',KeyM:'צ',Comma:'ת',Period:'ץ',Space:' '};
const ROWS=[['ק','ר','א','ט','ו','ן','ם','פ'],['ש','ד','ג','כ','ע','י','ח','ל','ך','ף'],['ז','ס','ב','ה','נ','מ','צ','ת','ץ']];
const FINGER={'ש':0,'ז':0,'ד':1,'ס':1,'ק':2,'ג':2,'ב':2,'ר':3,'כ':3,'ע':3,'ה':3,'נ':3,'א':3,'ט':4,'י':4,'ח':4,'מ':4,'צ':4,'ו':4,'ן':5,'ל':5,'ת':5,'ם':6,'ך':6,'ץ':6,'פ':7,'ף':7};
const FCOL=['#e4572e','#f28c28','#e9b949','#4fae4f','#3cb371','#3a8fc4','#6c6fd1','#b065c9'];
const LESSONS=[['כ','ח'],['ג','ל'],['ד','ך'],['ש','ף'],['ע','י'],['ר','א'],['ק','ט'],['ו','ן'],['ם','פ'],['ה','נ'],['ב','מ'],['ס','צ'],['ז','ת','ץ']];
const learned=n=>LESSONS.slice(0,n+1).flat();
const WL='חתול כלב דג עץ פרח שמש ירח כוכב בית כדור ספר כובע סירה לב כוס נעל דגל ענן ים גל חול יד רגל אף פה עין שיר גן אור חג חלב לחם כד דלי גדי חיל לך כך לכל יחד חלל גלגל דלעת מלך ילד ילדה אבא אמא סבא דוד עוגה מים שלום טוב יום לילה בוקר ערב אוכל משחק חבר חברה צבע אדום כחול ירוק צהוב לבן שחור ספרים מחברת עיפרון'.split(' ');
/* #1666 keyOf: the label the kid sees wins (a Hebrew layout sends the letter in e.key, whatever the code); else the physical key (English layout); else the Latin label when the code is missing or unknown */
const LAT=Object.create(null);Object.keys(CODE).forEach(c=>{const m=/^Key([A-Z])$/.exec(c);if(m)LAT[m[1].toLowerCase()]=CODE[c];});LAT[';']=CODE.Semicolon;LAT[',']=CODE.Comma;LAT['.']=CODE.Period;
const keyOf=e=>/^[א-ת ]$/.test(e.key)?e.key:CODE[e.code]||LAT[String(e.key).toLowerCase()]||null;
/* #1666 the keys must reach the game with no click first: take the focus from whatever held it (an input that eats keys, a button) */
const takeFocus=()=>{try{window.focus();const a=document.activeElement;if(a&&a!==document.body&&a.blur)a.blur();}catch(e){}};
function lessonText(n){const al=learned(n);const words=WL.filter(w=>[...w].every(c=>al.includes(c)));const parts=[];
  while(parts.join(' ').length<34){if(words.length>=3&&Math.random()<.6)parts.push(pick(words));else{let s='';const L=rand(2,4);for(let i=0;i<L;i++)s+=pick(i===0&&n>0&&Math.random()<.5?LESSONS[n]:al);parts.push(s);}}
  return parts.join(' ');}
/* #1729 the typing course: one big start, 11 short levels (keyboard, home row, rows, words, his name, sentences), each a mini game.
   Letters: one big block drops and rests (never lost, no clock); words: a boat sails with each right key. Accuracy counts, not speed. */
const SPN={' ':'רֶוַח','Enter':'אֵנְטֶר','Backspace':'מוֹחֵק'},SPL={' ':' ','Enter':'↵','Backspace':'⌫'};
const KEYS_ROW=['Backspace',' ','Enter'];
const COURSE_LINE='{{KID_NAME_NIKUD}}, בּוֹא נִלְמַד לְהַקְלִיד!',START_LINE='בּוֹא נִלְמַד לְהַקְלִיד!',NOTNOW='לֹא עַכְשָׁו';
const HOME=['ש','ד','ג','כ','ע','י','ח','ל','ך','ף'];
const plainK=s=>String(s).replace(/[֑-ׇ]/g,'').replace(/[^א-ת ]/g,' ').replace(/\s+/g,' ').trim();
const mixSet=(set,n,rev)=>{const out=[];let pool=[];while(out.length<n){if(!pool.length)pool=O.shuffle(set.concat(set,set));let c=pool.pop();if(rev&&rev.length&&out.length>2&&Math.random()<.25)c=pick(rev);if(c===out[out.length-1])continue;out.push(c);}return out;};
const wordsFrom=n=>O.shuffle(WL.filter(x=>x.length<=4)).slice(0,n).join(' ').split('');
const sentences=(n=3)=>{let out=[];try{(T.STORIES||[]).forEach(st=>(st.s||[]).forEach(l=>{if(typeof l!=='string')return;const p=plainK(l);const wc=p.split(' ').length;if(p.length>=8&&p.length<=22&&wc>=2&&wc<=4)out.push(p);}));}catch(e){}
  if(out.length<3)out=['הכלב רץ בגן','אני אוהב ספרים','השמש עולה בבוקר'];return O.shuffle(out).slice(0,n).join(' ').split('');};
const nameSeq=(n=3)=>{const nm=plainK('{{KID_NAME}}')||'ילד';return Array(n).fill(nm).join(' ').split('');};
const C=(t,set,extra)=>Object.assign({t,k:'blocks',set,mk:()=>mixSet(set,12,extra&&extra.rev)},extra||{});
const COURSE=[
  {t:'הַמִּקְלֶדֶת',k:'keys',mk:()=>[' ','Enter','Backspace','כ','ח']},   /* the big keys, then the two bumps: on a Hebrew layout they are on כ and ח (the F and J keys) */
  C('ש ד ג כ',['ש','ד','ג','כ']),C('ע י ח ל',['ע','י','ח','ל'],{rev:['ש','ד','ג','כ']}),C('ך ף',['ך','ף','כ','ח','ל'],{rev:HOME}),
  C('ק ר א ט',['ק','ר','א','ט'],{rev:HOME}),C('ו ן ם פ',['ו','ן','ם','פ'],{rev:HOME}),
  C('ז ס ב ה',['ז','ס','ב','ה'],{rev:HOME}),C('נ מ צ ת ץ',['נ','מ','צ','ת','ץ'],{rev:HOME}),
  {t:'מִלִּים',k:'words',mk:()=>wordsFrom(5)},{t:'הַשֵּׁם שֶׁלִּי',k:'words',mk:nameSeq,mk1:()=>nameSeq(1)},{t:'מִשְׁפָּטִים',k:'words',mk:sentences,mk1:()=>sentences(1)}];
const learnedAt=n=>{const s=new Set();COURSE.slice(0,n+1).forEach(L=>(L.set||[]).forEach(c=>s.add(c)));if(n>=8)ROWS.flat().forEach(c=>s.add(c));return [...s];};
const tySt=()=>{const ty=T.S().typ;if(!ty.c||typeof ty.c!=='object')ty.c={};if(!ty.days||typeof ty.days!=='object')ty.days={};return ty;};
const curLevel=()=>{const c=tySt().c;const n=COURSE.findIndex((_,k)=>(c[k]|0)<2);return n<0?COURSE.length-1:n;};   /* level-up after 2+ stars */
const courseDone=()=>COURSE.every((_,k)=>(tySt().c[k]|0)>=2);
const leftTwice=()=>{const l=tySt().lv;return !!(l&&l.d===O.today()&&l.n>=2);};   /* left a level early twice today: not offered again today */
const noteLeave=()=>{const ty=tySt();if(!ty.lv||ty.lv.d!==O.today())ty.lv={d:O.today(),n:0};ty.lv.n++;O.persist();};
const keyOf2=e=>e.key==='Enter'?'Enter':e.key==='Backspace'?'Backspace':keyOf(e);
const say1=t=>/^[א-ת]$/.test(t)?t:SPN[t]||t;
function kbHTML(target,allowed){const dim=k=>allowed&&!allowed.includes(k);
  return `<div class="kb">${ROWS.map(r=>`<div class="kr">${r.map(k=>`<span class="kk${k===target?' tgt':''}${dim(k)?' dim':''}${k==='כ'||k==='ח'?' bump':''}" data-k="${k}" style="--f:${FCOL[FINGER[k]]}">${k}</span>`).join('')}</div>`).join('')}<div class="kr">${KEYS_ROW.map(k=>`<span class="kk ${k===' '?'sp':'wk'}${k===target?' tgt':''}${dim(k)?' dim':''}" data-k="${k}">${k===' '?'רֶוַח':SPL[k]}</span>`).join('')}</div></div>`;}
/* the hand: one bar per finger (left pinky .. right pinky; the two thumbs are the space bar), the finger to use is lit in the colour of the key */
const fingerOf=t=>t===' '?8:(t==='Enter'||t==='Backspace')?7:FINGER[t];
function handHTML(t){const f=fingerOf(t),H=[34,44,50,44,44,50,44,34];const fg=(k,hh)=>`<i class="fg${k===f?' on':''}" data-f="${k}" style="height:${hh}px;--f:${FCOL[k%8]}"></i>`;
  return `<div class="thand">${[0,1,2,3].map(k=>fg(k,H[k])).join('')}${fg(8,26)}<b></b>${fg(8,26)}${[4,5,6,7].map(k=>fg(k,H[k])).join('')}</div>`;}
function playLevel(n,back){const L=COURSE[n],seq=L.mk(),allow=learnedAt(n).concat(KEYS_ROW);let i=0,err=0,t0=0,done=0;
  /* #2254 the level's real start goes to the play log and the day log (also from the invite and "again", which skip run()); leaving before the end ends the line as an exit, never a finish */
  {const D=window.DAYLOG;if(D&&D.start('type-lessons')&&O.evMission)O.evMission('type-lessons');}
  /* #3176 counts: open (entered), start (first real key), finish (real finish only), each once per run id; kind, time and run id only, never a key or typed text */
  const rid=Math.random().toString(36).slice(2,8);let tyS=0,tyF=0;O.track('tyopen',{rid});
  const leave=()=>{if(!done){noteLeave();T.setKey(null);const D=window.DAYLOG;if(D&&D.cur()&&D.cur().id==='type-lessons')D.end('q',0,O.navBack?'back':'screen');}back();};
  O.setScreen('sTal','city',leave);T.hudT(`שָׁלָב ${n+1}: ${L.t}`);const s=$('#sTal');s.innerHTML='';
  const stage=h('div','tstage'),hand=h('div',''),kb=h('div','');s.append(stage,hand,kb);
  const draw=()=>{const t=seq[i];
    if(L.k==='words'){stage.innerHTML=`<div class="tline">${seq.map((c,k)=>`<span class="tc${k<i?' ok':k===i?' cur':''}" data-k="${c}">${c===' '?'&nbsp;':c}</span>`).join('')}</div><div class="tsea"><span class="tboat" style="inset-inline-start:${Math.round(i/seq.length*88)}%">⛵</span></div>`;}
    else{stage.innerHTML=`<div class="tfield"><div class="tc cur tblk" data-k="${t}">${t===' '?'רֶוַח':SPL[t]||t}</div></div><div class="tdots">${seq.map((_,k)=>`<i class="${k<i?'ok':''}"></i>`).join('')}</div>`;}
    hand.innerHTML=handHTML(t);kb.innerHTML=kbHTML(t,L.k==='keys'?null:allow);};
  draw();O.sayNow=say1(seq[0]);takeFocus();
  window.__type={get cur(){return seq[i];},get seq(){return seq;},get i(){return i;},get err(){return err;},get level(){return n;}};
  const finish=()=>{T.setKey(null);if(done)return;done=1;if(!tyF){tyF=1;O.track('tyfin',{rid});}const acc=Math.round(100*seq.length/(seq.length+err)),st=acc>=95?3:acc>=85?2:1;
    const ty=tySt();ty.c[n]=Math.max(ty.c[n]|0,st);ty.acc=acc;const dd=ty.days[O.today()]=ty.days[O.today()]||{};dd.l=n+1;dd.a=acc;dd.n=(dd.n|0)+1;
    Object.keys(ty.days).sort().slice(0,-14).forEach(k=>delete ty.days[k]);O.addGems(5+st*2);T.record('type-lessons',st);
    const up=st>=2&&n+1<COURSE.length;
    T.result({title:up?'עָלִינוּ שָׁלָב!':'כׇּל הַכָּבוֹד!',sub:`דִּיּוּק ${acc}%`,stars:st,gems:5+st*2,back,again:()=>playLevel(up?n+1:n,back)});};
  T.setKey(e=>{const k=keyOf2(e);if(!k)return;e.preventDefault();if(!t0)t0=Date.now();if(!tyS){tyS=1;O.track('tystart',{rid});}
    if(k===seq[i]){i++;sfx.key();if(i%4===0&&O.floatText)O.floatText(stage,pick(['יוֹפִי!','מְצֻיָּן!','כׇּל הַכָּבוֹד!']));if(i>=seq.length){finish();return;}draw();O.say&&O.say(say1(seq[i]));}
    else{err++;const t=kb.querySelector('.tgt');if(t){t.classList.remove('again');void t.offsetWidth;t.classList.add('again');}}});}   /* a mistake is soft: the key lights up again, no buzz */
/* #3198 the typing workshop: a broken kite (original art); each right key of the ladder step he is on (keys, words or a short sentence, #3187) mends the next piece.
   Accuracy decides, never speed: a wrong key mends nothing and the same key stays; a try with too many wrong keys quietly starts again (no stars lost, no card). Nothing typed is stored. */
const SHOP_PARTS=['#e4572e','#f28c28','#e9b949','#4fae4f','#3a8fc4','#b065c9'],SHOP_AGAIN='נְנַסֶּה עוֹד פַּעַם, לְאַט וּבְדִיּוּק!',SHOP_WIN='תִּקַּנְתָּ אֶת הָעֲפִיפוֹן!';
const SHOP_PATHS=['M100 10 L100 100 L30 100 Z','M100 10 L170 100 L100 100 Z','M30 100 L100 100 L100 150 Z','M100 100 L170 100 L100 150 Z','M100 150 C80 170 120 180 100 200 L106 200 C124 180 84 170 106 150 Z','M92 188 L72 180 L72 200 Z M108 188 L128 180 L128 200 Z'];
const shopSvg=f=>`<svg class="wkite" viewBox="0 0 200 210" aria-hidden="true">${SHOP_PATHS.map((d,k)=>`<path class="wpart${k<f?' fixed':''}" d="${d}" fill="${SHOP_PARTS[k]}"/>`).join('')}</svg>`;
/* #3198 a words step gives whole words only: the name or one sentence (mk1), else whole words up to 12 letters; never a word cut in the middle */
const wholeWords=(seq,max)=>{if(seq.length<=max)return seq;const cut=seq.slice(0,max+1).lastIndexOf(' ');return cut>0?seq.slice(0,cut):seq.slice(0,max);};
function shopSeq(L){return L.k!=='words'?L.mk().slice(0,8):L.mk1?L.mk1():wholeWords(L.mk(),12);}
/* #3198 how many wrong keys a try may have and still mend the kite: about 15%, but always at least one, so one slip on a short step (the 5 big keys, the name) never undoes it */
const shopSlack=len=>Math.max(1,Math.ceil(len*0.15));
function shopLevel(n){n=n==null?curLevel():n;return {n,seq:shopSeq(COURSE[n])};}
function workshop(back){const {n,seq}=shopLevel(),L=COURSE[n],allow=learnedAt(n).concat(KEYS_ROW);let i=0,err=0,done=0;
  O.setScreen('sTal','city',()=>{T.setKey(null);back();});T.hudT('סַדְנַת הַתִּקּוּנִים');const s=$('#sTal');s.innerHTML='';
  const stage=h('div','tstage'),hand=h('div',''),kb=h('div','');s.append(stage,hand,kb);
  const fixedN=()=>Math.floor(i*SHOP_PARTS.length/seq.length);
  const draw=()=>{const t=seq[i];stage.innerHTML=`<div class="wshop">${shopSvg(fixedN())}</div><div class="tfield"><div class="tc cur tblk" data-k="${t}">${t===' '?'רֶוַח':SPL[t]||t}</div></div>`;hand.innerHTML=handHTML(t);kb.innerHTML=kbHTML(t,L.k==='keys'?null:allow);};
  draw();O.sayNow=say1(seq[0]);takeFocus();
  const W=window.__shop={get cur(){return seq[i];},get seq(){return seq;},get i(){return i;},fixed:false};
  T.setKey(e=>{const k=keyOf2(e);if(!k||done)return;e.preventDefault();
    if(k===seq[i]){i++;sfx.key();if(i>=seq.length){done=1;T.setKey(null);const acc=Math.round(100*seq.length/(seq.length+err));
      if(err>shopSlack(seq.length)){stage.innerHTML=`<div class="wshop">${shopSvg(0)}</div><div class="lsent">${SHOP_AGAIN}</div>`;O.say&&O.say(SHOP_AGAIN);T.stay(stage,()=>workshop(back),O.D?O.D(1500):1500);return;}
      W.fixed=true;stage.innerHTML=`<div class="wshop">${shopSvg(SHOP_PARTS.length)}</div>`;const st=acc>=95?3:2;O.addGems(5+st*2);T.record('type-workshop',st);
      T.result({title:SHOP_WIN,stars:st,gems:5+st*2,back,again:()=>workshop(back)});return;}
      draw();O.say&&O.say(say1(seq[i]));}
    else{err++;const t=kb.querySelector('.tgt');if(t){t.classList.remove('again');void t.offsetWidth;t.classList.add('again');}}});}   /* a mistake is soft: the key lights up again, no buzz */
/* one big button: the course level he is on (level-up after 2+ stars) */
function lessonsMenu(back){O.setScreen('sTal','city',back);T.hudT('לוֹמְדִים לְהַקְלִיד');O.sayNow=START_LINE;const s=$('#sTal');s.innerHTML='';const n=curLevel();
  const b=h('button','bigbtn lvgo',ICON.play+`<span>${START_LINE}</span>`);b.onclick=()=>playLevel(n,()=>lessonsMenu(back));s.appendChild(b);}
/* #1729 the friend invites him often, with no 'continue': a big keyboard for ~2 s and the level starts by itself; one small 'not now' goes on with the path */
const INV_MAX=3,INV_GAP=15*60000;
const invOf=()=>{const ty=tySt();return ty.inv&&ty.inv.d===O.today()?ty.inv:{d:O.today(),n:0,t:0};};
function inviteDue(){if(!T.ACT['type-lessons']||T.bState(T.ACT['type-lessons'].b)!=='on'||T.S().set.noDaily||courseDone()||leftTwice())return false;
  if(navigator.webdriver&&!window.__typeInvite)return false;const v=invOf();return v.n<INV_MAX&&Date.now()-v.t>=INV_GAP;}
function typeInvite(onward){const v=invOf();v.n++;v.t=Date.now();tySt().inv=v;O.persist();
  let go=1;const back=()=>{go=0;O.track('tyinv',{a:'back'});O.showMap();};back.home=true;/* #4060 Back never starts a mission: it stops the auto start and goes home (not 'onward') */
  O.setScreen('sTal','city',back);O.hud('');const s=$('#sTal');s.innerHTML='';const n=curLevel();
  const box=h('div','tinv',`<h1>${COURSE_LINE}</h1>${kbHTML(null,null)}`);const no=h('button','bigbtn plain sm',`<span>${NOTNOW}</span>`);
  no.onclick=()=>{go=0;O.track('tyinv',{a:'no'});noteLeave();onward();};box.appendChild(no);s.appendChild(box);O.track('tyinv',{a:'show'});/* #4064 shown / answered, no text */O.sayNow=COURSE_LINE;O.say&&O.say(COURSE_LINE);
  T.stay(box,()=>{if(go){go=0;O.track('tyinv',{a:'go'});playLevel(n,onward);}},O.D?O.D(2000):2000);}
T.typeInviteDue=inviteDue;T.typeInvite=typeInvite;T.addSay([COURSE_LINE,START_LINE,SHOP_AGAIN,SHOP_WIN,...Object.values(SPN),...ROWS.flat()]);
function rainGame(back){const ty=T.S().typ;let top=0;Object.keys(ty.best).forEach(k=>{top=Math.max(top,+k);});const cl=new Set(learned(Math.max(1,top)));Object.keys(ty.c||{}).forEach(k=>{if((ty.c[k]|0)>=1)learnedAt(+k).forEach(c=>cl.add(c));});const al=[...cl];
  O.setScreen('sTal','city',back);T.hudT('גֶּשֶׁם אוֹתִיּוֹת');O.sayNow='לְחַץ בַּמִּקְלֶדֶת עַל הָאוֹת שֶׁנּוֹפֶלֶת, לִפְנֵי שֶׁהִיא נוֹגַעַת בַּדֶּשֶׁא!';const s=$('#sTal');s.innerHTML='';const field=h('div','rainf');const sc=h('div','score','⭐ 0');s.append(h('div','lsent','לְחַץ בַּמִּקְלֶדֶת עַל הָאוֹת שֶׁנּוֹפֶלֶת, לִפְנֵי שֶׁהִיא נוֹגַעַת בַּדֶּשֶׁא!'),sc,field);
  let score=0,blocks=[],t0=performance.now(),last=t0,spawn=0,alive=true,end=t0+60000;const H=()=>field.clientHeight;
  const mk=()=>{const ch=pick(al);const b=h('div','rb',ch);b.style.left=rand(4,90)+'%';field.appendChild(b);blocks.push({b,ch,y:-40});};
  const loop=now=>{if(!alive||$('#sTal').hidden||!field.isConnected){alive=false;return;}if(O.paused||!$('#ov').hidden||!$('#dlg').hidden){end+=now-last;last=now;requestAnimationFrame(loop);return;}/* #44 paused: the clock and the letters stand still; #1666 also while an overlay or dialog is open: the key handler drops every key then, so the letters must not fall unseen */const dt=now-last;last=now;const sp=(28+score*1.2)/1000;spawn-=dt;if(spawn<=0){mk();spawn=Math.max(500,1500-score*25);}
    blocks.forEach(o=>{o.y+=sp*dt;o.b.style.top=o.y+'px';});const fallen=blocks.filter(o=>o.y>H()-30);fallen.forEach(o=>{o.b.remove();sfx.no();});blocks=blocks.filter(o=>o.y<=H()-30);
    if(now>=end){alive=false;T.setKey(null);const st=score>=40?3:score>=20?2:1;const g=Math.min(25,Math.floor(score/2));O.addGems(g);T.record('type-rain',st,{b:score});T.result({title:'הַזְּמַן הִסְתַּיֵּם, כָּל הַכָּבוֹד!',sub:`פּוֹצַצְתָּ ${score} אוֹתִיּוֹת`,stars:st,gems:g,back,again:()=>rainGame(back)});return;}
    sc.textContent=`⭐ ${score}   ⏱️ ${Math.ceil((end-now)/1000)}`;requestAnimationFrame(loop);};
  takeFocus();T.setKey(e=>{const k=keyOf(e);if(!k||k===' ')return;e.preventDefault();const o=blocks.filter(x=>x.ch===k).sort((a,b)=>b.y-a.y)[0];if(o){o.b.classList.add('boom');setTimeout(()=>o.b.remove(),250);blocks=blocks.filter(x=>x!==o);score++;sfx.pop(score%10);}else sfx.no();});
  window.__rain={get blocks(){return blocks;},hit:k=>{const o=blocks.find(x=>x.ch===k);if(o){blocks=blocks.filter(x=>x!==o);o.b.remove();score++;}},finish:()=>{end=0;}};
  requestAnimationFrame(loop);}
building({id:'type',needsKeys:true,name:'מִגְדַּל הַמִּקְלֶדֶת',color:'#5a5f66',bg:'city',icon:()=>X.keys,blurb:'לוֹמְדִים לְהַקְלִיד בְּעִבְרִית בְּעֶשֶׂר אֶצְבָּעוֹת.',acts:[
  {id:'type-lessons',name:'לוֹמְדִים לְהַקְלִיד',icon:()=>X.keys,run:lessonsMenu,offPath:leftTwice},
  {id:'type-workshop',name:'סַדְנַת הַתִּקּוּנִים',icon:()=>X.keys,run:workshop},
  {id:'type-rain',name:'גֶּשֶׁם אוֹתִיּוֹת',icon:()=>X.cloud,run:rainGame}]});
T.TYPE={shopLevel,shopSlack,WL,CODE,LESSONS,lessonText,learned,keyOf,COURSE,FINGER,curLevel,leftTwice};
})();

/* ===== MUSIC: notes, durations, ear, rhythm, piano ===== */
(()=>{'use strict';const O=window.OREN,T=window.TAL;if(!O||!T)return;const {h,$,rand,pick,shuffle,ICON}=O;const {X,building,quiz}=T;const sfx=O.sfx,D=O.D;
const SOL=['דּוֹ','רֶה','מִי','פָה','סוֹל','לָה','סִי'];const SC=[0,2,4,5,7,9,11];
const midiOf=i=>60+SC[((i%7)+7)%7]+12*Math.floor(i/7);
function playMidi(m,dur=.7,vol=1,at=0){if((O.save.snd|0)<1||!O.audio())return;const t=O.A.ctx.currentTime+at;const f=O.NT(m);
  O.tone(f,t,dur,{type:'triangle',vol:.2*vol,rel:.35,lp:3200});O.tone(f*2,t,dur*.5,{type:'sine',vol:.05*vol,rel:.2});O.tone(f*3,t,.08,{type:'square',vol:.01*vol});}
T.playMidi=playMidi;
const CLEF='<path d="M44 104 C36 108 28 100 32 92 C36 84 48 86 47 96 C46 104 34 104 33 94 M43 112 C40 80 50 58 48 30 C47 14 36 16 37 30 C39 48 58 58 56 78 C54 92 40 96 34 86" fill="none" stroke="#23303b" stroke-width="3.2" stroke-linecap="round"/>';
function staff(idx,opts={}){const y=i=>90-(i-2)*6;let s=`<svg class="staff" viewBox="0 0 240 130" aria-hidden="true">`;for(let k=0;k<5;k++)s+=`<line x1="10" x2="230" y1="${90-k*12}" y2="${90-k*12}" stroke="#23303b" stroke-width="2"/>`;
  s+=`<g transform="translate(0,-8)">${CLEF}</g>`;const x=140,yy=y(idx);if(idx<=0)s+=`<line x1="${x-14}" x2="${x+14}" y1="102" y2="102" stroke="#23303b" stroke-width="2"/>`;if(idx>=12)s+=`<line x1="${x-14}" x2="${x+14}" y1="18" y2="18" stroke="#23303b" stroke-width="2"/>`;
  s+=`<ellipse cx="${x}" cy="${yy}" rx="9" ry="6.5" transform="rotate(-20 ${x} ${yy})" fill="${opts.col||'#23303b'}"/>`;s+=idx<6?`<line x1="${x+8}" x2="${x+8}" y1="${yy}" y2="${yy-38}" stroke="#23303b" stroke-width="2.5"/>`:`<line x1="${x-8}" x2="${x-8}" y1="${yy}" y2="${yy+38}" stroke="#23303b" stroke-width="2.5"/>`;return s+'</svg>';}
const DUR=[['שָׁלֵם',4,'w'],['חֲצִי',2,'h'],['רֶבַע',1,'q'],['שְׁמִינִית','½','e']];
TAL.addChoices([...SOL,...DUR.map(x=>x[0]),'גָּבוֹהַּ יוֹתֵר','נָמוּךְ יוֹתֵר','אוֹתוֹ צְלִיל']);   /* #1412 music answers */
function durSVG(k){const filled=k!=='w'&&k!=='h';let s=`<svg class="dur" viewBox="0 0 60 90" aria-hidden="true"><ellipse cx="26" cy="70" rx="11" ry="8" transform="rotate(-20 26 70)" fill="${filled?'#23303b':'#fff'}" stroke="#23303b" stroke-width="3"/>`;
  if(k!=='w')s+=`<line x1="36" y1="68" x2="36" y2="12" stroke="#23303b" stroke-width="3"/>`;if(k==='e')s+=`<path d="M36 12 C46 22 52 28 46 44" fill="none" stroke="#23303b" stroke-width="3"/>`;return s+'</svg>';}
/* rhythm */
const PATS=[['q','q','q','q'],['q','e','q','q'],['e','e','q','e','q'].slice(0,4),['q','r','q','q'],['e','q','e','q'],['q','q','e','e'],['e','e','e','e'],['q','e','r','q']];
function patOnsets(p){const out=[];p.forEach((b,i)=>{if(b==='q')out.push(i);if(b==='e'){out.push(i,i+.5);}});return out;}
const beatSVG=b=>b==='r'?'<svg class="beat" viewBox="0 0 40 60"><path d="M14 10 L26 22 L16 32 L26 44 C18 40 12 46 20 54" fill="none" stroke="#23303b" stroke-width="3.5"/></svg>':b==='q'?durSVG('q').replace('class="dur"','class="beat"'):`<svg class="beat" viewBox="0 0 70 90"><ellipse cx="18" cy="70" rx="10" ry="7" fill="#23303b"/><ellipse cx="50" cy="70" rx="10" ry="7" fill="#23303b"/><line x1="27" y1="68" x2="27" y2="14" stroke="#23303b" stroke-width="3"/><line x1="59" y1="68" x2="59" y2="14" stroke="#23303b" stroke-width="3"/><rect x="26" y="12" width="35" height="7" fill="#23303b"/></svg>`;
function rhythm(back){const rounds=shuffle(PATS.slice()).slice(0,4);let r=0,total=0,good=0;O.setScreen('sTal','final',back);const s=$('#sTal');
  const run=()=>{const p=rounds[r];T.evq('mus-rhythm','r'+r+':'+p.join(''),patOnsets(p).length);T.hudT('קֶצֶב',T.progressBar(r,rounds.length));O.sayNow='לְחַץ הַתְחֵל, וְהַקֵּשׁ עַל הַתֹּף בַּקֶּצֶב.';s.innerHTML='';const bar=h('div','rbar',p.map((b,i)=>`<span class="rb2" data-i="${i}">${beatSVG(b)}</span>`).join(''));
    const msg=h('div','lcap','לְחַץ הַתְחֵל, וְהַקֵּשׁ עַל הַתֹּף בַּקֶּצֶב.');const drum=h('button','drum','🥁');const go=h('button','bigbtn',ICON.play+'<span>הַתְחֵל</span>');s.append(bar,msg,drum,go);
    let taps=[],t0=0,running=false;const beat=60/80;const tap=()=>{if(!running)return;taps.push(performance.now());drum.classList.remove('hit');void drum.offsetWidth;drum.classList.add('hit');if(O.audio()&&(O.save.snd|0)>=1)O.noise(O.A.ctx.currentTime,.12,{ft:'lowpass',f:600,vol:.5});};
    drum.onclick=tap;T.setKey(e=>{if(e.code==='Space'||e.key===' '){e.preventDefault();if(!e.repeat)tap();}else if(e.key==='Enter'&&e.repeat)e.preventDefault();});/* #6205 a held Space is one tap; #6233 also a held Enter (the browser clicks the drum again on every repeat) */
    go.onclick=()=>{go.disabled=true;running=true;taps=[];const now=performance.now();for(let k=0;k<4;k++){T.stay(bar,()=>{sfx.key();msg.textContent=['1','2','3','4'][k];},D(k*beat*1000));}
      t0=now+4*beat*1000*(window.__fast?1/15:1);
      p.forEach((b,i)=>setTimeout(()=>{const el=bar.querySelector(`[data-i="${i}"]`);if(el){el.classList.add('now');setTimeout(()=>el.classList.remove('now'),D(beat*900));}},D((4+i)*beat*1000)));
      setTimeout(()=>{msg.textContent='עַכְשָׁו!';},D(4*beat*1000));
      T.stay(bar,()=>{/* left the drum mid-round: its timers must not take the screen back */running=false;const on=patOnsets(p).map(x=>t0+x*beat*1000*(window.__fast?1/15:1));const tol=window.__fast?60:170;let hit=0;const used=new Set();
        on.forEach(o=>{const k=taps.findIndex((t,j)=>!used.has(j)&&Math.abs(t-o)<tol);if(k>=0){used.add(k);hit++;}});const extra=taps.length-used.size;const sc=Math.max(0,hit-extra);
        total+=on.length;good+=sc;T.eva('mus-rhythm',sc===on.length,on.length,on.length-sc);msg.innerHTML=sc===on.length?'מְעֻלֶּה! בְּדִיּוּק בַּקֶּצֶב.':`פָּגַעְתָּ בְּ-${sc} מִתּוֹךְ ${on.length}`;if(sc===on.length)sfx.ok(r);else sfx.no();
        const last=r+1>=rounds.length,pc=good/total,st=pc>=.85?3:pc>=.6?2:1;if(last){T.setKey(null);O.addGems(5+st*2);T.record('mus-rhythm',st);}
        T.stay(bar,()=>{r++;if(!last)run();else T.result({title:'מְתוֹפֵף אַלּוּף!',stars:st,gems:5+st*2,back,again:()=>rhythm(back)});},D(1800));},D((4+4+.6)*beat*1000));};
    window.__rhythm={get t0(){return t0;},onsets:()=>patOnsets(p).map(x=>t0+x*beat*1000*(window.__fast?1/15:1)),tap};};run();}
/* piano */
const WHITE=[60,62,64,65,67,69,71,72,74,76],BLACK={61:0,63:1,66:3,68:4,70:5,73:7,75:8};
const KMAP={KeyA:60,KeyS:62,KeyD:64,KeyF:65,KeyG:67,KeyH:69,KeyJ:71,KeyK:72,KeyL:74,Semicolon:76,KeyW:61,KeyE:63,KeyT:66,KeyY:68,KeyU:70,KeyO:73,KeyP:75};
const SONGS=[['נַצְנְצִי כּוֹכָב',[60,60,67,67,69,69,67,65,65,64,64,62,62,60,67,67,65,65,64,64,62,67,67,65,65,64,64,62,60,60,67,67,69,69,67,65,65,64,64,62,62,60]],
 ['שִׁיר הַשִּׂמְחָה',[64,64,65,67,67,65,64,62,60,60,62,64,64,62,62,64,64,65,67,67,65,64,62,60,60,62,64,62,60,60]],
 ['יוֹנָתָן הַקָּטָן',[67,64,64,65,62,62,60,62,64,65,67,67,67,67,64,64,65,62,62,60,64,67,67,60]],
 ['אָחִי יַעֲקֹב',[67,69,71,67,67,69,71,67,71,72,74,71,72,74,74,76,74,72,71,67,74,76,74,72,71,67,67,62,67,67,62,67]]];
/* first a choice: 🎹 free play or 🎵 a song (the next one in turn) */
function pianoMenu(back){O.setScreen('sTal','final',back);T.hudT('פְּסַנְתֵּר');O.sayNow='מָה נְנַגֵּן?';const s=$('#sTal');s.innerHTML='';
  const me=()=>pianoMenu(back);const k=((T.S().tl['mus-piano']||{}).n|0)%SONGS.length;const row=h('div','pmodes');
  const f=h('button','bigbtn pmode','<span class="pme">🎹</span><span>נְגִינָה חָפְשִׁית</span>');f.onclick=()=>piano(me);
  const g=h('button','bigbtn blue pmode','<span class="pme">🎵</span><span>שִׁיר</span>');g.onclick=()=>piano(me,k);row.append(f,g);s.appendChild(row);O.sayNow='מָה נְנַגֵּן?'+T.choiceSay(row,'.pmode span:last-child');}
function piano(back,songIdx){O.setScreen('sTal','final',back);const s=$('#sTal');s.innerHTML='';const song=songIdx!=null?SONGS[songIdx]:null;
  T.hudT(song?song[0]:'פְּסַנְתֵּר',song?T.progressBar(0,song[1].length):'');O.sayNow=song?'לְחַץ עַל הַמַּקָּשׁ שֶׁדּוֹלֵק.':'נַגֵּן עַל הַפְּסַנְתֵּר מָה שֶׁבָּא לְךָ.';let pos=0,err=0;
  const kb=h('div','piano');s.append(kb);
  /* #1022 free play: the first TUNE_NOTES notes are kept; one tap on שְׁמֹר puts them in the gallery (at most TUNE_MAX tunes, the oldest goes) */
  const rec=[];let sv=null;
  if(!song){const row=h('div','btnrow');sv=h('button','bigbtn','<span>שְׁמֹר</span>');row.append(sv);window.TAL_showBtn(row,()=>{const m=rec.length>=2?rec.slice():(T.S().tunes.slice(-1)[0]||[]);return m.length>=2?{k:'tune',m}:null;});s.append(row);
    sv.onclick=()=>{if(rec.length<2){O.floatText(sv,'עוֹד רֵיק!');sfx.no();return;}const L=T.S().tunes;L.push(rec.splice(0));while(L.length>T.TUNE_MAX)L.shift();O.persist();sfx.build&&sfx.build();O.floatText(sv,'נִשְׁמַר!');};}
  WHITE.forEach(m=>{const k=h('button','pw','');k.dataset.m=m;k.onpointerdown=e=>{e.preventDefault();press(m);};kb.appendChild(k);});
  Object.entries(BLACK).forEach(([m,i])=>{const k=h('button','pb2','');k.dataset.m=m;k.style.left=`calc(${(i+1)*10}% - 3%)`;k.onpointerdown=e=>{e.preventDefault();press(+m);};kb.appendChild(k);});
  const glow=()=>{kb.querySelectorAll('[data-m]').forEach(k=>k.classList.toggle('next',!!song&&+k.dataset.m===song[1][pos]));if(song)T.hudT(song[0],T.progressBar(pos,song[1].length));};
  function press(m){playMidi(m);if(!song&&rec.length<T.TUNE_NOTES)rec.push(m);const k=kb.querySelector(`[data-m="${m}"]`);if(k){k.classList.add('dn');setTimeout(()=>k.classList.remove('dn'),180);}
    if(song){if(m===song[1][pos]){pos++;if(pos>=song[1].length){T.setKey(null);const st=err<=2?3:err<=6?2:1;O.addGems(5+st*2);T.record('mus-piano',st);T.stay(kb,()=>T.result({title:'נִגַּנְתָּ אֶת הַשִּׁיר!',sub:song[0],stars:st,gems:5+st*2,back,again:()=>piano(back,songIdx)}),D(700));return;}}else err++;glow();}}
  T.setKey(e=>{const m=KMAP[e.code];if(m&&!e.repeat){e.preventDefault();press(m);}});
  glow();window.__piano={press,get pos(){return pos;},song};}
building({id:'music',name:'אוּלַם הַמּוּזִיקָה',color:'#b8860b',bg:'final',icon:()=>X.note,blurb:'תָּוִים, קֶצֶב וּנְגִינָה. אֶפְשָׁר לְנַגֵּן גַּם בַּמִּקְלֶדֶת.',acts:[
  {id:'mus-notes',name:'שְׁמוֹת הַתָּוִים',icon:()=>X.note,run:back=>quiz({id:'mus-notes',title:'שְׁמוֹת הַתָּוִים',bg:'final',back,n:5,gen:i=>{const lvl=i<3?[0,2,4]:i<6?[0,1,2,3,4,5,6]:[0,1,2,3,4,5,6,7];const idx=pick(lvl);const right=SOL[idx%7];const opts=shuffle([right,...shuffle(SOL.filter(x=>x!==right)).slice(0,2)]);
     return {pr:`${staff(idx)}<div class="qq">אֵיזֶה תָּו זֶה?</div>`,opts,ans:opts.indexOf(right),cls:'tx',play:()=>playMidi(midiOf(idx)),auto:1,key:'n'+idx+'-'+i};}})},
  {id:'mus-dur',name:'אֹרֶךְ הַתָּוִים',icon:()=>durSVG('h'),run:back=>quiz({id:'mus-dur',title:'אֹרֶךְ הַתָּוִים',bg:'final',back,n:5,gen:i=>{const d=pick(DUR);if(i%2){const opts=shuffle(DUR.map(x=>String(x[1])));return {pr:`${durSVG(d[2])}<div class="qq">כַּמָּה פְּעָמוֹת נִמְשָׁךְ תָּו ${d[0]}?</div>`,opts,ans:opts.indexOf(String(d[1])),cls:'',ltr:1,key:'b'+d[2]+i};}
     const opts=shuffle(DUR.map(x=>x[0]));return {pr:`${durSVG(d[2])}<div class="qq">אֵיזֶה תָּו זֶה?</div>`,opts,ans:opts.indexOf(d[0]),cls:'tx',key:'n'+d[2]+i};}})},
  {id:'mus-ear',name:'אֹזֶן מוּזִיקָלִית',icon:()=>'<span style="font-size:34px">👂</span>',run:back=>quiz({id:'mus-ear',title:'אֹזֶן מוּזִיקָלִית',bg:'final',back,n:5,gen:i=>{const a=rand(60,72);const same=i%4===3;const b=same?a:a+(Math.random()<.5?-1:1)*rand(3,7);const opts=['גָּבוֹהַּ יוֹתֵר','נָמוּךְ יוֹתֵר','אוֹתוֹ צְלִיל'];const ans=same?2:b>a?0:1;
     return {pr:`<div class="qq">הַקְשֵׁב לִשְׁנֵי צְלִילִים. הַשֵּׁנִי...</div>`,opts,ans,cls:'tx',play:()=>{playMidi(a,.5);playMidi(b,.5,1,.6);},auto:1,playLbl:'שׁוּב',key:a+'-'+b+'-'+i};}})},
  {id:'mus-rhythm',name:'קֶצֶב',icon:()=>'<span style="font-size:34px">🥁</span>',run:rhythm},
  {id:'mus-piano',name:'פְּסַנְתֵּר',icon:()=>X.keys,run:pianoMenu}]});
T.MUSIC={SONGS,staff,midiOf,piano,pianoMenu};
T.TUNE_NOTES=24;T.TUNE_MAX=6;/* #1022 caps of the saved piano tunes */
})();

/* ===== SCIENCE LAB ===== */
(()=>{'use strict';const O=window.OREN,T=window.TAL;if(!O||!T)return;const {h,$,pick,shuffle,ICON,SPR}=O;const {X,ALLSPR,building,quiz}=T;const sfx=O.sfx,D=O.D;
const FLOAT=[['בּוּל עֵץ','log',1,'m'],['אֶבֶן','stone',0,'f'],['מַפְתֵּחַ','key',0,'m'],['עָלֶה','leaf',1,'m'],['כַּדּוּר','ball',1,'m'],['מַטְבֵּעַ','coin',0,'m'],['תַּפּוּחַ','apple',1,'m'],['סִירָה','boat',1,'f'],['מַסְמֵר','nail',0,'m'],['פְּקָק','cork',1,'m']];
const tank=k=>`<div class="tank"><span class="item" id="itm">${ALLSPR(k)}</span><div class="water"></div></div>`;
const MAG=[['הַמַּסְמֵר','nail',1],['הַמְּהַדֵּק','clip',1],['הַבֹּרֶג','screw',1],['הָעִפָּרוֹן','pencil',0],['הֶעָלֶה','leaf',0],['הַכַּדּוּר','ball',0],['הָאֶבֶן','stone',0],['הַפְּקָק','cork',0],['הַתַּפּוּחַ','apple',0]];
const ANIMALS=[['הַכֶּלֶב','dog','יוֹנֵק'],['הֶחָתוּל','cat','יוֹנֵק'],['הַכִּבְשָׂה','sheep','יוֹנֵק','',1],['הַלִּוְיָתָן','whale','יוֹנֵק','הַלִּוְיָתָן חַי בַּיָּם, אֲבָל הוּא יוֹנֵק: הוּא נוֹשֵׁם אֲוִיר וּמֵינִיק אֶת הַגּוּרִים.'],['הַצִּפּוֹר','bird','עוֹף','',1],['הַנֶּשֶׁר','eagle','עוֹף'],['הַיַּנְשׁוּף','owl','עוֹף'],['הַדָּג','fish','דָּג'],['הַצָּב','turtle','זוֹחֵל','לַצָּב יֵשׁ שִׁרְיוֹן וְקַשְׂקַשִּׂים. הוּא זוֹחֵל.']];
const CLASSES=['יוֹנֵק','עוֹף','דָּג','זוֹחֵל'];
TAL.addChoices(CLASSES);   /* #1412 */
const BODY=[['רֹאשׁ',[50,34]],['שֵׂעָר',[50,19]],['עֵינַיִם',[36,42]],['פֶּה',[50,55]],['יָד',[5,76]],['בֶּטֶן',[50,72]],['רֶגֶל',[30,92]]];
TAL.addChoices([...BODY.map(b=>b[0]),'תָּצוּף','תִּשְׁקַע','יָצוּף','יִשְׁקַע','כֵּן','לֹא']);   /* #1412 science answers (float, magnet, body) */
/* plant simulator */
const Q_PLANT=[['מָה צָרִיךְ צֶמַח כְּדֵי לִגְדֹּל?','מַיִם וְאוֹר',['רַק חֹשֶׁךְ','מוּזִיקָה']],['מָה קוֹרֶה לְצֶמַח בְּלִי מַיִם?','הוּא נוֹבֵל',['הוּא גָּדֵל מַהֵר','הוּא עָף']],['מֵאַיִן הַצֶּמַח מְקַבֵּל אוֹר?','מֵהַשֶּׁמֶשׁ',['מֵהָאֲדָמָה','מֵהַגֶּשֶׁם']]];
const PLANT_SAY='הַשְׁקֵה אֶת הַצֶּמַח, וּלְחַץ הַיּוֹם הַבָּא.',PLANT_DRY='הַצֶּמַח צָמֵא! צָרִיךְ מַיִם.',PLANT_DARK='בְּלִי שֶׁמֶשׁ הַצֶּמַח לֹא גָּדֵל.';TAL.addSay([PLANT_DRY,PLANT_DARK]);   /* #6205 for pregen */
function plant(back){let day=1,stage=0,water=false,sun=true,told=false;O.setScreen('sTal','forest',back);T.hudT('מָה צָרִיךְ צֶמַח?');O.sayNow=PLANT_SAY;const s=$('#sTal');s.innerHTML='';
  const view=h('div','plantv');const info=h('div','lcap');const row=h('div','btnrow');const wb=h('button','bigbtn blue sm','💧 <span>לְהַשְׁקוֹת</span>');const sb=h('button','bigbtn gold sm','☀️ <span>שֶׁמֶשׁ</span>');const nb2=h('button','bigbtn',ICON.play+'<span>הַיּוֹם הַבָּא</span>');row.append(wb,sb,nb2);s.append(view,info,row);
  const draw=()=>{const st=['🌰','🌱','🌿','🪴','🌷'][stage];view.innerHTML=`<div class="sky ${sun?'sunny':'dark'}">${sun?X.sun:X.cloud}</div><div class="pot"><span class="pl s${stage}">${st}</span><div class="soil ${water?'wet':''}"></div></div><div class="day">יוֹם ${day}</div>`;
    info.innerHTML=stage>=4?'הַצֶּמַח פָּרַח! 🌷':water?'הָאֲדָמָה רְטֻבָּה':'הָאֲדָמָה יְבֵשָׁה';sb.classList.toggle('plain',!sun);
    if(told){told=false;O.quiet(()=>{O.sayNow=PLANT_SAY;});}};/* #6205 the reason left the screen: the voice button has the instruction again, nothing is said by itself */
  wb.onclick=()=>{water=true;sfx.pop(2);draw();};sb.onclick=()=>{sun=!sun;sfx.pop(3);draw();};
  nb2.onclick=()=>{day++;let why='';if(water&&sun){stage=Math.min(4,stage+1);sfx.ok(stage);}else{sfx.no();why=!water?PLANT_DRY:PLANT_DARK;}water=false;draw();if(why){info.innerHTML=why;O.sayNow=why;told=true;}/* #6117 after draw(), which writes the soil line; #6205 a new sayNow is said once by itself */
    if(stage>=4){nb2.disabled=true;T.stay(view,()=>{const Q=Q_PLANT;
      quiz({id:'sci-plant',title:'מָה צָרִיךְ צֶמַח?',bg:'forest',back,n:3,gen:i=>{const [q,a,ds]=Q[i];const opts=shuffle([a,...ds]);return {pr:`<div class="sent">${q}</div>`,opts,ans:opts.indexOf(a),cls:'tx',key:q};}});},D(1400));}};
  draw();window.__plant={water:()=>wb.click(),next:()=>nb2.click(),get stage(){return stage;}};}
/* circuit */
const Q_CIRC=[['מָתַי הַנּוּרָה דּוֹלֶקֶת?','כְּשֶׁהַמַּעְגָּל סָגוּר',['כְּשֶׁיֵּשׁ פֶּתַח בַּחוּט','כְּשֶׁאֵין סוֹלְלָה']],['מָה נוֹתֵן אֶת הַחַשְׁמַל?','הַסּוֹלְלָה',['הַנּוּרָה','הַמֶּתֶג']],['מָה עוֹשֶׂה הַמֶּתֶג?','פּוֹתֵחַ וְסוֹגֵר אֶת הַמַּעְגָּל',['מְחַמֵּם אֶת הַחֶדֶר','מַשְׁמִיעַ מוּזִיקָה']]];
function circuit(back){let wire=false,sw=false;O.setScreen('sTal','city',back);T.hudT('מַעְגָּל חַשְׁמַלִּי');O.sayNow='סִגְרוּ אֶת הַמַּעְגָּל כְּדֵי שֶׁהַנּוּרָה תִּדָּלֵק.';const s=$('#sTal');s.innerHTML='';
  const v=h('div','circ');const info=h('div','lcap','סִגְרוּ אֶת הַמַּעְגָּל כְּדֵי שֶׁהַנּוּרָה תִּדָּלֵק');const row=h('div','btnrow');const wb=h('button','bigbtn sm','🔌 <span>לְחַבֵּר חוּט</span>');const sb=h('button','bigbtn blue sm','🔘 <span>מֶתֶג</span>');row.append(wb,sb);s.append(v,info,row);
  const draw=()=>{const on=wire&&sw;v.innerHTML=`<svg viewBox="0 0 320 200" class="csvg" aria-hidden="true"><rect x="20" y="70" width="40" height="70" rx="4" fill="#3a3f45"/><rect x="30" y="62" width="20" height="10" fill="#9aa1a8"/><text x="40" y="112" text-anchor="middle" fill="#ffd166" font-weight="900" font-size="22">+</text>
    <path d="M40 62 V30 H140" stroke="#e4572e" stroke-width="6" fill="none"/>${wire?'<path d="M140 30 H200" stroke="#e4572e" stroke-width="6"/>':'<path d="M140 30 H200" stroke="#e4572e" stroke-width="3" stroke-dasharray="6 6" opacity=".35"/>'}
    <path d="M200 30 H280 V90" stroke="#e4572e" stroke-width="6" fill="none"/><circle cx="280" cy="110" r="22" fill="${on?'#ffe27a':'#e8eef2'}" stroke="#23303b" stroke-width="3"/>${on?'<circle cx="280" cy="110" r="38" fill="#ffe27a" opacity=".35"/>':''}<rect x="270" y="130" width="20" height="14" fill="#9aa1a8"/>
    <path d="M280 144 V175 H200" stroke="#3a8fc4" stroke-width="6" fill="none"/><line x1="200" y1="175" x2="${sw?140:150}" y2="${sw?175:150}" stroke="#23303b" stroke-width="6" stroke-linecap="round"/><circle cx="200" cy="175" r="6" fill="#23303b"/><circle cx="140" cy="175" r="6" fill="#23303b"/>
    <path d="M140 175 H40 V140" stroke="#3a8fc4" stroke-width="6" fill="none"/></svg>`;info.innerHTML=on?'💡 הַנּוּרָה דּוֹלֶקֶת! הַמַּעְגָּל סָגוּר.':!wire?'חָסֵר חוּט בַּמַּעְגָּל':'הַמֶּתֶג פָּתוּחַ';
    if(on){sfx.ok(2);row.querySelectorAll('button').forEach(b=>b.disabled=true);T.stay(v,()=>{const Q=Q_CIRC;
      quiz({id:'sci-circ',title:'מַעְגָּל חַשְׁמַלִּי',bg:'city',back,n:3,gen:i=>{const [q,a,ds]=Q[i];const opts=shuffle([a,...ds]);return {pr:`<div class="sent">${q}</div>`,opts,ans:opts.indexOf(a),cls:'tx',key:q};}});},D(1600));}};
  wb.onclick=()=>{wire=!wire;sfx.pop(2);draw();};sb.onclick=()=>{sw=!sw;sfx.key();draw();};draw();}
/* ice-water-steam */
const Q_STATES=[['מָה קוֹרֶה לְקֶרַח בַּשֶּׁמֶשׁ?','הוּא נָמֵס לְמַיִם',['הוּא נִהְיֶה אֶבֶן','הוּא נִהְיֶה גָּדוֹל']],['מָה קוֹרֶה לְמַיִם בַּמַּקְפִּיא?','הֵם קוֹפְאִים לְקֶרַח',['הֵם רוֹתְחִים','הֵם נֶעֱלָמִים']],['מָה יוֹצֵא מִקֻּמְקוּם רוֹתֵחַ?','אֵדִים',['קֶרַח','חוֹל']],['קֶרַח, מַיִם וְאֵדִים הֵם...','אוֹתוֹ חֹמֶר',['שְׁלוֹשָׁה דְּבָרִים שׁוֹנִים לְגַמְרֵי','סוּגִים שֶׁל אֶבֶן']]];
function states(back){let temp=1;O.setScreen('sTal','mount',back);T.hudT('קֶרַח, מַיִם וְאֵדִים');O.sayNow='גְּרֹר אֶת הָעִגּוּל כְּדֵי לְקָרֵר אוֹ לְחַמֵּם.';const s=$('#sTal');s.innerHTML='';
  const v=h('div','statev');const rng=h('input','');rng.type='range';rng.min=0;rng.max=2;rng.value=1;rng.id='tempR';rng.className='trng';rng.setAttribute('aria-label','חום');
  const lab=h('div','lcap');const go=h('button','bigbtn',ICON.play+'<span>הַמְשֵׁךְ</span>');const rw=h('div','trw');rw.append(h('span','tre','❄️'),rng,h('span','tre','🔥'));go.hidden=true;const hint=h('div','lcap dnh','👆 גְּרֹר אֶת הָעִגּוּל ↔ לְקַר וּלְחַם');const seen=new Set([1]);s.append(v,rw,hint,lab,go);
  const draw=()=>{temp=+rng.value;v.innerHTML=temp===0?'<div class="ice">🧊</div>':temp===1?'<div class="wat">💧💧💧</div>':'<div class="steam">♨️</div>';lab.innerHTML=['קַר מְאוֹד: הַמַּיִם קוֹפְאִים לְקֶרַח','חַמִּים: מַיִם נוֹזְלִים','חַם מְאוֹד: הַמַּיִם רוֹתְחִים וְהוֹפְכִים לְאֵדִים'][temp];};
  rng.oninput=()=>{draw();sfx.pop(temp+1);seen.add(temp);if(seen.size>=3){go.hidden=false;hint.hidden=true;}};draw();
  go.onclick=()=>{const Q=Q_STATES;
    quiz({id:'sci-states',title:'קֶרַח, מַיִם וְאֵדִים',bg:'mount',back,n:4,gen:i=>{const [q,a,ds]=Q[i];const opts=shuffle([a,...ds]);return {pr:`<div class="sent">${q}</div>`,opts,ans:opts.indexOf(a),cls:'tx',key:q};}});};}
/* day & night */
const Q_DAY=[['לָמָּה יֵשׁ יוֹם וְלַיְלָה?','כַּדּוּר הָאָרֶץ מִסְתּוֹבֵב',['הַשֶּׁמֶשׁ הוֹלֶכֶת לִישֹׁן','הָעֲנָנִים מַסְתִּירִים']],['כְּשֶׁאֶצְלֵנוּ יוֹם, בַּצַּד הַשֵּׁנִי שֶׁל כַּדּוּר הָאָרֶץ...','לַיְלָה',['גַּם יוֹם','שֶׁלֶג']],['מָה מֵאִיר לָנוּ בַּיּוֹם?','הַשֶּׁמֶשׁ',['הַיָּרֵחַ','הַכּוֹכָבִים']]];
TAL.addChoices([Q_PLANT,Q_CIRC,Q_STATES,Q_DAY].flatMap(bank=>bank.flatMap(([q,a,ds])=>[a,...ds])));   /* #1412 */
function dayNight(back){O.setScreen('sTal','final',back);T.hudT('יוֹם וְלַיְלָה');O.sayNow='גְּרֹר אֶת הָעִגּוּל וְסוֹבֵב אֶת כַּדּוּר הָאָרֶץ.';const s=$('#sTal');s.innerHTML='';let ang=0;
  const v=h('div','dnv');const lab=h('div','lcap');const rng=h('input','trng');rng.type='range';rng.min=0;rng.max=359;rng.value=0;rng.id='earthR';rng.setAttribute('aria-label','סיבוב');const go=h('button','bigbtn',ICON.play+'<span>הַמְשֵׁךְ</span>');go.hidden=true;const hint=h('div','lcap dnh','👆 גְּרֹר אֶת הָעִגּוּל ↔ וְסוֹבֵב אֶת כַּדּוּר הָאָרֶץ');s.append(v,rng,hint,lab,go);
  const draw=()=>{ang=+rng.value;const day=Math.cos(ang*Math.PI/180)>0;v.innerHTML=`<svg viewBox="0 0 320 180" class="csvg" aria-hidden="true"><circle cx="40" cy="90" r="30" fill="#ffcf4d"/><g stroke="#ffcf4d" stroke-width="4">${[0,1,2,3,4,5,6,7].map(k=>`<line x1="${40+38*Math.cos(k*Math.PI/4)}" y1="${90+38*Math.sin(k*Math.PI/4)}" x2="${40+46*Math.cos(k*Math.PI/4)}" y2="${90+46*Math.sin(k*Math.PI/4)}"/>`).join('')}</g>
    <circle cx="220" cy="90" r="60" fill="#3a8fc4"/><path d="M220 30 A60 60 0 0 1 220 150 Z" fill="rgba(10,15,40,.55)"/><g transform="rotate(${-ang} 220 90)"><rect x="152" y="80" width="14" height="14" fill="#e4572e"/><path d="M150 80 L159 70 L168 80Z" fill="#94613a"/></g></svg>`;
    lab.innerHTML=day?'☀️ בַּבַּיִת שֶׁל {{KID_NAME_NIKUD}} עַכְשָׁו יוֹם':'🌙 בַּבַּיִת שֶׁל {{KID_NAME_NIKUD}} עַכְשָׁו לַיְלָה';};
  rng.oninput=()=>{draw();if(Math.cos(ang*Math.PI/180)<0){go.hidden=false;hint.hidden=true;}};draw();
  go.onclick=()=>{const Q=Q_DAY;
    quiz({id:'sci-day',title:'יוֹם וְלַיְלָה',bg:'final',back,n:3,gen:i=>{const [q,a,ds]=Q[i];const opts=shuffle([a,...ds]);return {pr:`<div class="sent">${q}</div>`,opts,ans:opts.indexOf(a),cls:'tx',key:q};}});};}
const bodyFig=(x,y)=>`<div class="bodyf">${O.AV()}<span class="arrow" style="left:${x}%;top:${y}%"></span></div>`;
building({id:'lab',name:'הַמַּעְבָּדָה',color:'#3cb371',bg:'mount',icon:()=>X.flask,blurb:'נִסּוּיִים קְטַנִּים: מְנַחֲשִׁים, בּוֹדְקִים וְלוֹמְדִים.',acts:[
  {id:'sci-float',name:'צָף אוֹ שׁוֹקֵעַ?',icon:()=>X.boat,run:back=>quiz({id:'sci-float',pool:1,title:'צָף אוֹ שׁוֹקֵעַ?',bg:'sea',back,n:5,gen:()=>{const [n,k,f,g]=pick(FLOAT);const fm=g==='f';return {pr:`${tank(k)}<div class="qq">${n}: ${fm?'תָּצוּף אוֹ תִּשְׁקַע?':'יָצוּף אוֹ יִשְׁקַע?'}</div>`,opts:fm?['תָּצוּף','תִּשְׁקַע']:['יָצוּף','יִשְׁקַע'],ans:f?0:1,cls:'tx',key:n,reveal:el=>{const it=el.querySelector('#itm');if(it)it.classList.add(f?'floats':'sinks');sfx.plank();},explain:`${n} ${f?(fm?'צָפָה':'צָף'):(fm?'שׁוֹקַעַת':'שׁוֹקֵעַ')}!`};}})},
  {id:'sci-mag',name:'מַגְנֵטִים',icon:()=>X.magnet,run:back=>quiz({id:'sci-mag',lesson:'sci-mag',pool:1,title:'מַגְנֵטִים',bg:'city',back,n:5,gen:()=>{const [n,k,m]=pick(MAG);return {pr:`<div class="magv"><span class="mg">${X.magnet}</span><span class="item" id="itm">${ALLSPR(k)}</span></div><div class="qq">הַאִם הַמַּגְנֵט יִמְשֹׁךְ אֶת ${n}?</div>`,opts:['כֵּן','לֹא'],ans:m?0:1,cls:'tx',key:n,reveal:el=>{const it=el.querySelector('#itm');if(it&&m)it.classList.add('pulled');},explain:m?'מַגְנֵט מוֹשֵׁךְ בַּרְזֶל וּפְלָדָה.':'מַגְנֵט לֹא מוֹשֵׁךְ עֵץ, אֶבֶן, פְּלַסְטִיק אוֹ אֹכֶל.'};}})},
  {id:'sci-animals',name:'מִיּוּן בַּעֲלֵי חַיִּים',icon:()=>SPR.owl,run:back=>quiz({id:'sci-animals',lesson:'sci-groups',pool:1,title:'מִיּוּן בַּעֲלֵי חַיִּים',bg:'forest',back,n:5,gen:()=>{const [n,k,c,ex,fm]=pick(ANIMALS);return {pr:`<span class="pic">${ALLSPR(k)}</span><div class="qq">${n} ${fm?'הִיא':'הוּא'}...</div>`,opts:CLASSES,ans:CLASSES.indexOf(c),cls:'tx',key:n,explain:ex||''};}})},
  {id:'sci-body',name:'גּוּף הָאָדָם',icon:()=>O.AV(),run:back=>quiz({id:'sci-body',pool:1,title:'גּוּף הָאָדָם',bg:'valley',back,n:5,gen:()=>{const [n,[x,y]]=pick(BODY);const opts=shuffle([n,...shuffle(BODY.filter(b=>b[0]!==n)).slice(0,2).map(b=>b[0])]);return {pr:`${bodyFig(x,y)}<div class="qq">מָה מְסֻמָּן בַּחֵץ?</div>`,opts,ans:opts.indexOf(n),cls:'tx',key:n};}})},
  {id:'sci-plant',name:'מָה צָרִיךְ צֶמַח?',icon:()=>SPR.flower,run:plant},
  {id:'sci-states',name:'קֶרַח, מַיִם וְאֵדִים',icon:()=>'<span style="font-size:34px">🧊</span>',run:states},
  {id:'sci-day',name:'יוֹם וְלַיְלָה',icon:()=>X.moon,run:dayNight},
  {id:'sci-circ',name:'מַעְגָּל חַשְׁמַלִּי',icon:()=>'<span style="font-size:34px">💡</span>',run:circuit}]});
})();

/* ===== ART STUDIO ===== */
(()=>{'use strict';const O=window.OREN,T=window.TAL;if(!O||!T)return;const {h,$,rand,pick,shuffle,ICON,SPR}=O;const {X,building,quiz}=T;const sfx=O.sfx,D=O.D;
const PAL=['#1d2631','#ffffff','#e63946','#ff8a3d','#ffd166','#4fae4f','#2d6a4f','#7fd6f5','#3a8fc4','#24467a','#8e6fd1','#ff9cc2','#94613a','#e9c8a0','#8d939a','#c9e86a'];
const HEX='0123456789abcdef';const N=16;
function artSVG(str,cls){if(!str)return '';let r='';for(let i=0;i<N*N;i++){const c=str[i];if(c&&c!=='.')r+=`<rect x="${i%N}" y="${(i/N)|0}" width="1.05" height="1.05" fill="${PAL[HEX.indexOf(c)]}"/>`;}
  return `<svg class="${cls||'artsvg'}" viewBox="0 0 16 16" shape-rendering="crispEdges" aria-hidden="true"><rect width="16" height="16" fill="#fffaf0"/>${r}</svg>`;}
window.TAL_artSVG=s=>artSVG(s,'artsvg framed');
const okArt=a=>typeof a==='string'&&/^[0-9a-f.]{256}$/.test(a);
/* #2243 the show button on the draw and compose screens (same #679 flow as the building game): saves a copy for the parent panel; over the size cap the kid is told */
function showBtn(row,make){const B=window.BW;if(!B||!B.send||O.isParentPlay)return null;const b=h('button','bigbtn blue bwshow',`<span aria-hidden="true">📤</span><span>${B.SHOWB}</span>`);
  b.onclick=()=>{const it=make();if(!it){O.floatText(b,'עוֹד רֵיק!');sfx.no();return;}B.reply(b,B.send(it),m=>{O.sayNow=m;});};row.append(b);return b;}
window.TAL_showBtn=showBtn;
/* --- pixel editor: 8 colours, 3 tools, one save (the saved picture hangs in the kingdom) --- */
const EDPAL=[0,2,3,4,5,8,10,12];
function editor(back){let cells='.'.repeat(N*N).split('');let col=2,tool='brush',editing=null;
  O.setScreen('sTal','valley',back);T.hudT('סְטוּדְיוֹ פִּיקְסֶלִים');O.sayNow='צַיְּרוּ צִיּוּר מִשֶּׁלָּכֶם.';const s=$('#sTal');s.innerHTML='';
  const wrap=h('div','pxed');const grid=h('div','pxg');grid.style.setProperty('--n',N);
  for(let i=0;i<N*N;i++){const c=h('i','px');c.dataset.i=i;grid.appendChild(c);}
  const pal=h('div','pxpal');EDPAL.forEach((k,j)=>{const b=h('button','sw'+(k===col?' on':''));b.style.background=PAL[k];b.setAttribute('aria-label','צבע '+(j+1));b.onclick=()=>{col=k;if(tool==='erase')setTool('brush');pal.querySelectorAll('.sw').forEach((x,q)=>x.classList.toggle('on',q===j));sfx.pop(2);};pal.appendChild(b);});
  const tools=h('div','pxtools');const TB={};
  [['brush','🖌️','מִכְחוֹל'],['fill','🪣','דְּלִי'],['erase','🧽','מַחַק']].forEach(([id,ic,nm])=>{const b=h('button','tbtn'+(id===tool?' on':''),`<span>${ic}</span><small>${nm}</small>`);b.onclick=()=>setTool(id);TB[id]=b;tools.appendChild(b);});
  function setTool(t){tool=t;Object.entries(TB).forEach(([k,b])=>b.classList.toggle('on',k===t));sfx.pop(1);}
  function draw(){const ch=grid.children;for(let i=0;i<N*N;i++){const c=cells[i];ch[i].style.background=c==='.'?'':PAL[HEX.indexOf(c)];}}
  function paint(i){const v=tool==='erase'?'.':HEX[col];if(tool==='fill'){flood(i,v);draw();sfx.pop(4);return;}
    if(cells[i]!==v){cells[i]=v;draw();sfx.key&&sfx.key();}}
  function flood(i,v){const from=cells[i];if(from===v)return;const st=[i];while(st.length){const j=st.pop();if(cells[j]!==from)continue;cells[j]=v;const x=j%N,y=(j/N)|0;if(x>0)st.push(j-1);if(x<N-1)st.push(j+1);if(y>0)st.push(j-N);if(y<N-1)st.push(j+N);}}
  let down=false;const at=e=>{const r=grid.getBoundingClientRect();const x=Math.floor((e.clientX-r.left)/r.width*N),y=Math.floor((e.clientY-r.top)/r.height*N);return x>=0&&y>=0&&x<N&&y<N?y*N+x:-1;};
  grid.onpointerdown=e=>{e.preventDefault();down=true;try{grid.setPointerCapture(e.pointerId);}catch(_){}const i=at(e);if(i>=0)paint(i);};
  grid.onpointermove=e=>{if(!down||tool==='fill')return;const i=at(e);if(i>=0)paint(i);};
  grid.onpointerup=grid.onpointercancel=()=>{down=false;};
  const row=h('div','btnrow');const sv=h('button','bigbtn','<span>שְׁמֹר</span>');row.append(sv);showBtn(row,()=>{const str=cells.join('');return /[^.]/.test(str)?{k:'art',p:str}:null;});
  sv.onclick=()=>{const str=cells.join('');if(!/[^.]/.test(str)){O.floatText(sv,'עוֹד רֵיק!');sfx.no();return;}const s=T.S();
    if(editing!=null&&s.art[editing]!=null)s.art[editing]=str;else{if(s.art.length>=12){s.art.shift();if(s.kpic!=null)s.kpic=s.kpic>0?s.kpic-1:null;}s.art.push(str);editing=s.art.length-1;}
    s.kpic=editing;s.artT=s.kpicT=Date.now();const first=!(s.tl['art-draw']);T.record('art-draw',3);if(first)O.addGems(10,sv);sfx.build&&sfx.build();O.burst(...O.center(grid),30);O.floatText(sv,'נִשְׁמַר!');};
  wrap.append(grid,h('div','pxside'));wrap.lastChild.append(pal,tools);s.append(wrap,row);draw();
  T.setKey(null);
  window.__art={paint:(i,c)=>{col=c;tool='brush';paint(i);},fill:(i,c)=>{col=c;tool='fill';paint(i);setTool('brush');},save:()=>sv.click(),get cells(){return cells.join('');}};}
/* --- #1022 the gallery: every saved drawing is seen, every saved tune is heard again (one screen; sending to the parent stays the #679 button in the building game) --- */
function gallery(back){O.setScreen('sTal','valley',back);T.hudT('הַגָּלֶרְיָה שֶׁלִּי');const s=$('#sTal');s.innerHTML='';const st=T.S();
  const pics=st.art.filter(okArt),tunes=st.tunes.filter(t=>Array.isArray(t)&&t.length>0&&t.length<=T.TUNE_NOTES&&t.every(m=>Number.isInteger(m)&&m>=48&&m<=96)).slice(-T.TUNE_MAX);
  if(!pics.length&&!tunes.length){O.sayNow='עוֹד אֵין כְּלוּם. צַיֵּר אוֹ נַגֵּן, וּשְׁמֹר.';s.appendChild(h('div','lsent','עוֹד אֵין כְּלוּם. צַיֵּר אוֹ נַגֵּן, וּשְׁמֹר.'));window.__gal={pics:0,tunes:0};return;}
  O.sayNow='אֵלֶּה הַצִּיּוּרִים וְהַשִּׁירִים שֶׁלְּךָ.'+(tunes.length?' לְחַץ עַל שִׁיר כְּדֵי לִשְׁמֹעַ אוֹתוֹ.':'');
  if(pics.length){s.appendChild(h('div','lcap','הַצִּיּוּרִים שֶׁלִּי'));const g=h('div','glrow');pics.forEach(a=>g.appendChild(h('div','glpic',artSVG(a))));s.appendChild(g);}
  let tok=0;
  if(tunes.length){s.appendChild(h('div','lcap','הַשִּׁירִים שֶׁלִּי'));const g=h('div','glrow');
    tunes.forEach((t,i)=>{const w=96/t.length,b=h('button','gltune',`<span class="gln">🎵 ${i+1}</span><svg viewBox="0 0 96 30" aria-hidden="true">${t.map((m,k)=>`<rect x="${(k*w).toFixed(1)}" y="${(28-(m-48)*.55).toFixed(1)}" width="${Math.min(w*.8,5).toFixed(1)}" height="2.5" fill="#23303b"/>`).join('')}</svg>`);
      b.onclick=()=>{const my=++tok;g.querySelectorAll('.gltune').forEach(x=>x.classList.remove('on'));b.classList.add('on');t.forEach((m,k)=>T.stay(b,()=>{if(my!==tok)return;T.playMidi(m,.5);if(k===t.length-1)setTimeout(()=>b.classList.remove('on'),D(500));},D(k*380)));};g.appendChild(b);});s.appendChild(g);}
  T.setKey(null);window.__gal={pics:pics.length,tunes:tunes.length};}
/* --- colour mixing --- */
const CN={red:['אָדֹם','#e63946'],yellow:['צָהֹב','#ffd166'],blue:['כָּחֹל','#3a8fc4'],white:['לָבָן','#ffffff'],black:['שָׁחֹר','#1d2631'],orange:['כָּתֹם','#ff8a3d'],green:['יָרֹק','#4fae4f'],purple:['סָגֹל','#8e6fd1'],pink:['וָרֹד','#ff9cc2'],sky:['תְּכֵלֶת','#9ad8f5'],gray:['אָפֹר','#8d939a'],brown:['חוּם','#94613a']};
T.addChoices(Object.values(CN).map(c=>c[0]));const MIX=[['red','yellow','orange'],['blue','yellow','green'],['blue','red','purple'],['red','white','pink'],['blue','white','sky'],['black','white','gray']];
const blob=k=>`<span class="blob" style="--c:${CN[k][1]}"></span>`;
const swatch=k=>`<span class="swc" style="--c:${CN[k][1]}"></span><span>${CN[k][0]}</span>`;
function mixLab(back){O.setScreen('sTal','valley',back);T.hudT('מְעַרְבְּבִים צְבָעִים');O.sayNow='בַּחֲרוּ שְׁנֵי צְבָעִים וְעַרְבְּבוּ.';const s=$('#sTal');s.innerHTML='';const base=['red','yellow','blue','white','black'];let sel=[];
  const pot=h('div','mixpot','<div class="potc"></div>');const lab=h('div','lcap','בַּחֲרוּ שְׁנֵי צְבָעִים וְעַרְבְּבוּ');const row=h('div','mixrow');
  base.forEach(k=>{const b=h('button','mixb',blob(k)+`<span>${CN[k][0]}</span>`);b.onclick=()=>{sel.push(k);if(sel.length>2)sel=sel.slice(-2);sfx.pop(2);show();};row.appendChild(b);});O.sayNow='בַּחֲרוּ שְׁנֵי צְבָעִים וְעַרְבְּבוּ.'+T.choiceSay(row,'.mixb span');
  const show=()=>{const p=pot.firstChild;if(sel.length<2){p.style.background=sel[0]?CN[sel[0]][1]:'#e8eef2';lab.innerHTML=sel.length?`${CN[sel[0]][0]} + ...`:'בַּחֲרוּ שְׁנֵי צְבָעִים וְעַרְבְּבוּ';return;}
    const m=MIX.find(x=>(x[0]===sel[0]&&x[1]===sel[1])||(x[0]===sel[1]&&x[1]===sel[0]));p.classList.remove('swirl');void p.offsetWidth;p.classList.add('swirl');
    if(sel[0]===sel[1]){p.style.background=CN[sel[0]][1];lab.innerHTML=`${CN[sel[0]][0]} + ${CN[sel[0]][0]} = ${CN[sel[0]][0]}`;}
    else if(m){p.style.background=CN[m[2]][1];lab.innerHTML=`${CN[sel[0]][0]} + ${CN[sel[1]][0]} = <b>${CN[m[2]][0]}</b>!`;sfx.ok(2);tried.add(m[2]);go.hidden=false;}
    else{const wk=sel.includes('white')?'white':'black',oth=sel[0]===wk?sel[1]:sel[0];const hx=c=>[1,3,5].map(k=>parseInt(c.slice(k,k+2),16));const a=hx(CN[oth][1]),b=hx(CN[wk][1]);const m=a.map((v,k)=>Math.round(v*.6+b[k]*.4));
      p.style.background=`rgb(${m.join(',')})`;lab.innerHTML=`${CN[sel[0]][0]} + ${CN[sel[1]][0]} = ${CN[oth][0]} ${wk==='white'?'בָּהִיר':'כֵּהֶה'}`;sfx.ok(1);}
    sel=[];};
  const tried=new Set();const go=h('button','bigbtn',ICON.play+'<span>הַמְשֵׁךְ</span>');go.hidden=true;go.onclick=()=>mixQuiz(back);const r2=h('div','btnrow');r2.appendChild(go);
  s.append(pot,lab,row,r2);show();}
function mixQuiz(back){quiz({id:'art-mix',title:'מְעַרְבְּבִים צְבָעִים',bg:'valley',back,n:6,gen:i=>{const m=MIX[i%MIX.length];const rev=Math.random()<.35&&i>2;
  if(rev){const opts=shuffle([m[1],...shuffle(['red','blue','yellow','white','black'].filter(x=>x!==m[0]&&x!==m[1])).slice(0,2)]);return {pr:`<div class="mixq">${blob(m[0])}<b>+</b><span class="blob q">?</span><b>=</b>${blob(m[2])}</div><div class="qq">${CN[m[0]][0]} וְעוֹד אֵיזֶה צֶבַע נוֹתְנִים ${CN[m[2]][0]}?</div>`,opts:opts.map(swatch),ans:opts.indexOf(m[1]),cls:'tx sw2',key:'r'+m[2]};}
  const opts=shuffle([m[2],...shuffle(['orange','green','purple','pink','sky','gray','brown'].filter(x=>x!==m[2])).slice(0,2)]);
  return {pr:`<div class="mixq">${blob(m[0])}<b>+</b>${blob(m[1])}<b>=</b><span class="blob q">?</span></div><div class="qq">${CN[m[0]][0]} וְ${CN[m[1]][0]} נוֹתְנִים...</div>`,opts:opts.map(swatch),ans:opts.indexOf(m[2]),cls:'tx sw2',key:m[2],
    reveal:el=>{const q=el.querySelector('.blob.q');if(q){q.textContent='';q.style.setProperty('--c',CN[m[2]][1]);q.classList.remove('q');}}};}});}
/* --- symmetry --- */
function symmetry(back){const R=5,M=8;let r=0,err=0,gems=0;O.setScreen('sTal','valley',back);const s=$('#sTal');
  const run=()=>{T.evq('art-sym','r'+r,r);T.hudT('סִימֶטְרִיָּה',T.progressBar(r,R));O.sayNow='הַשְׁלִימוּ אֶת הַצַּד הַשֵּׁנִי כְּמוֹ בַּמַּרְאָה';
    const colr=pick([2,8,5,10,3]);const tgt=[];for(let y=0;y<M;y++)for(let x=0;x<M/2;x++)tgt[y*M+x]=Math.random()<.34+r*.05?1:0;
    for(let y=0;y<M;y++){let any=0;for(let x=0;x<M/2;x++)any|=tgt[y*M+x];if(!any&&y%2===0)tgt[y*M+rand(0,M/2-1)]=1;}
    const cur=Array(M*M).fill(0);s.innerHTML='';s.appendChild(h('div','lsent','הַשְׁלִימוּ אֶת הַצַּד הַשֵּׁנִי — כְּמוֹ בַּמַּרְאָה 🦋'));
    const g=h('div','symg');g.style.setProperty('--n',M);
    for(let i=0;i<M*M;i++){const x=i%M;const c=h('button','sc'+(x<M/2?' given':'')+(x===M/2-1?' edge':''));if(x<M/2){if(tgt[i])c.style.background=PAL[colr];c.disabled=true;c.tabIndex=-1;}
      else c.onclick=()=>{cur[i]^=1;c.style.background=cur[i]?PAL[colr]:'';c.classList.remove('bad');sfx.key&&sfx.key();};c.dataset.i=i;g.appendChild(c);}
    const row=h('div','btnrow');const chk=h('button','bigbtn',SPR.star+'<span>בְּדִיקָה</span>');row.appendChild(chk);s.append(g,row);if(window.LESSONS)s.appendChild(window.LESSONS.againBtn('art-sym',back,()=>symmetry(back)));let tries=0;
    chk.onclick=()=>{let bad=0;for(let y=0;y<M;y++)for(let x=M/2;x<M;x++){const i=y*M+x;const want=tgt[y*M+(M-1-x)];if(cur[i]!==want){bad++;g.children[i].classList.add('bad');}}
      if(!bad){T.eva('art-sym',1,r,tries);sfx.ok(r);const gg=tries?1:3;gems+=gg;O.addGems(gg,chk);chk.disabled=true;g.classList.add('done');const card=r+1>=R?T.settleCard('art-sym',err,R,gems,back,()=>symmetry(back)):null;T.stay(g,()=>{r++;if(card){T.setKey(null);card();}else run();},D(1100));}
      else{T.eva('art-sym',0,r,tries);tries++;err++;sfx.no();setTimeout(()=>g.querySelectorAll('.bad').forEach(c=>c.classList.remove('bad')),D(1200));
        if(tries>=3){for(let y=0;y<M;y++)for(let x=M/2;x<M;x++){const i=y*M+x;cur[i]=tgt[y*M+(M-1-x)];g.children[i].style.background=cur[i]?PAL[colr]:'';}O.floatText(chk,'כָּךְ זֶה נִרְאֶה');}}};
    window.__sym={solve:()=>{for(let y=0;y<M;y++)for(let x=M/2;x<M;x++){const i=y*M+x;cur[i]=tgt[y*M+(M-1-x)];}chk.click();}};};
  run();}
/* --- colour by number (each cell = exercise) --- */
/* 6x6 pictures, 2-3 colours each; every answer is one digit */
const PICS=[
 {n:'לֵב',p:['RR..RR','RPRRRR','RRRRRR','RRRRRR','.RRRR.','..RR..'],c:{R:2,P:11}},
 {n:'עֵץ',p:['..GG..','.GGGG.','GGGGGG','.GGGG.','..BB..','..BB..'],c:{G:5,B:12}},
 {n:'בַּיִת',p:['..RR..','.RRRR.','RRRRRR','.WWWW.','.WBWW.','.WBWW.'],c:{R:2,W:13,B:12}},
 {n:'דָּג',p:['..OO..','.OOO.O','OEOOOO','OOOOOO','.OOO.O','..OO..'],c:{O:3,E:0}},
 {n:'פִּטְרִיָּה',p:['.RRRR.','RWRRWR','RRRRRR','..WW..','..WW..','.WWWW.'],c:{R:2,W:13}},
 {n:'כּוֹכָב',p:['..YY..','..YY..','YYOOYY','.YOOY.','.YYYY.','YY..YY'],c:{Y:4,O:3}}];
function exFor(ans,lvl){const t=lvl===0?pick(['+','-']):lvl===1?pick(['+','-','+']):pick(['×','+','-']);
  if(t==='×'){const f=[];for(let a=2;a<=ans/2;a++)if(ans%a===0)f.push(a);if(f.length){const a=pick(f);return `${a}×${ans/a}`;}}
  if(t==='-'&&ans<9){const b=rand(1,9-ans);return `${ans+b}-${b}`;}const a=rand(1,ans-1);return `${a}+${ans-a}`;}
function colorByNum(back,pi){const lvl=Math.min(2,((T.S().tl['art-cbn']||{}).n|0)>>1);pi=pi==null?((T.S().tl['art-cbn']||{}).n|0)%PICS.length:pi;const P=PICS[pi];const M=6;
  O.setScreen('sTal','valley',back);T.hudT('צְבִיעָה לְפִי מִסְפָּרִים');O.sayNow='פִּתְרוּ אֶת הַתַּרְגִּיל, וְצִבְעוּ בַּצֶּבַע שֶׁל הַתְּשׁוּבָה.';const s=$('#sTal');s.innerHTML='';
  const keys=Object.keys(P.c);const nums=shuffle([2,3,4,5,6,7,8,9]).slice(0,keys.length);const ansOf={};keys.forEach((k,j)=>ansOf[k]=nums[j]);
  let sel=0,err=0,left=0;T.evq('art-cbn','p'+pi,lvl);const legend=h('div','cleg');
  keys.forEach((k,j)=>{const b=h('button','lg'+(j===0?' on':''),`<span class="swc" style="--c:${PAL[P.c[k]]}"></span><b>${ansOf[k]}</b>`);b.onclick=()=>{sel=j;legend.querySelectorAll('.lg').forEach((x,q)=>x.classList.toggle('on',q===j));sfx.pop(2);};legend.appendChild(b);});
  const g=h('div','cbn');g.style.setProperty('--n',M);
  P.p.forEach((row,y)=>[...row].forEach((ch,x)=>{const c=h('button','cbc');if(ch==='.'){c.classList.add('bg');c.disabled=true;c.tabIndex=-1;}
    else{left++;c.textContent=exFor(ansOf[ch],lvl);c.onclick=()=>{if(c.classList.contains('done'))return;const k=keys[sel];
      if(k===ch){T.eva('art-cbn',1,lvl,0);c.classList.add('done');c.style.background=PAL[P.c[ch]];c.textContent='';sfx.pop(3+((left%4)));left--;if(left===0)win();}
      else{T.eva('art-cbn',0,lvl,0);err++;c.classList.add('bad');sfx.no();setTimeout(()=>c.classList.remove('bad'),D(500));}};c.dataset.k=ch;}
    g.appendChild(c);}));
  s.append(legend,g);
  function win(){g.classList.add('done');sfx.build&&sfx.build();const card=T.settleCard('art-cbn',Math.floor(err/2),12,4,back,()=>colorByNum(back),`גִּלִּיתָ: ${P.n}!`);T.stay(g,()=>{T.setKey(null);card();},D(900));}
  T.setKey(e=>{const n=+e.key;if(n>=1&&n<=keys.length)legend.children[n-1].click();});
  window.__cbn={solve:()=>{[...g.children].forEach(c=>{if(c.dataset.k&&!c.classList.contains('done')){sel=keys.indexOf(c.dataset.k);c.click();}});},ans:ansOf,get left(){return left;}};}
building({id:'art',name:'סְטוּדְיוֹ הָאָמָּנוּת',color:'#ff7eb6',bg:'valley',icon:()=>X.palette,blurb:'מְצַיְּרִים, מְעַרְבְּבִים צְבָעִים וּמְגַלִּים תְּמוּנוֹת.',acts:[
  {id:'art-draw',name:'סְטוּדְיוֹ פִּיקְסֶלִים',icon:()=>X.pencil,long:1,run:back=>editor(back)},
  {id:'art-gal',name:'הַגָּלֶרְיָה שֶׁלִּי',icon:()=>X.palette,long:1,run:back=>gallery(back)},
  {id:'art-cbn',name:'צְבִיעָה לְפִי מִסְפָּרִים',icon:()=>X.palette,run:back=>colorByNum(back)},
  {id:'art-mix',name:'מְעַרְבְּבִים צְבָעִים',icon:()=>X.flask,run:mixLab},
  {id:'art-sym',name:'סִימֶטְרִיָּה',icon:()=>'<span style="font-size:34px">🦋</span>',run:back=>window.LESSONS?window.LESSONS.first('art-sym',back,()=>symmetry(back)):symmetry(back)}]});
})();

/* ===== MINDFULNESS GROVE ===== */
(()=>{'use strict';const O=window.OREN,T=window.TAL;if(!O||!T)return;const {h,$,rand,ICON,SPR}=O;const {X,FACES,building}=T;const sfx=O.sfx,D=O.D;
let amb=null,timers=[];
const clearT=()=>{timers.forEach(t=>{clearTimeout(t);clearInterval(t);});timers=[];};
let guard=null;const later=(f,ms)=>{const t=T.stay(guard,f,ms);timers.push(t);return t;};
function stopAmb(){if(amb){try{amb.stop();}catch(e){}amb=null;}}
/* quiet() only stops music and speech (and the screen-cut side effects of those); it does not skip any other redraw work */
const quiet=()=>{O.musicStop();O.hush&&O.hush();};
const leave=back=>()=>{clearT();stopAmb();if((O.save.snd|0)>=2)O.musicStart();back();};
function soft(f,dur,vol){const a=O.audio();if(!a||(O.save.snd|0)<1)return;O.tone(f,a.ctx.currentTime+.02,dur,{type:'sine',vol:vol||.12,rel:dur*.6,bus:a.sfxBus});}
const DONE_SAY='יָפֶה מְאוֹד! אֵיךְ אַתָּה מַרְגִּישׁ עַכְשָׁו?';/* #3938 one faces row for the breath and sounds done screens; the screen's spoken line now matches what is shown */
function moodRow(s,bk){O.sayNow=DONE_SAY;const row=h('div','faces sm');['calm','happy','tired','sad'].forEach(k=>{const b=h('button','face',`${FACES[k].s}<span>${FACES[k].n}</span>`);b.onclick=()=>{logMood(k);sfx.pop(3);bk();};row.appendChild(b);});s.appendChild(row);}
/* --- breathing --- */
function breath(back,cycles){cycles=cycles||5;clearT();const bk=leave(back);O.setScreen('sTal','forest',bk);quiet();T.hudT('נְשִׁימַת בּוּעָה');O.sayNow='נוֹשְׁמִים יַחַד עִם הַבּוּעָה.';const s=$('#sTal');s.innerHTML='';
  const v=h('div','breathv','<div class="bub"><span class="bt"></span></div><div class="bc"></div>');const lab=h('div','lsent blab','נוֹשְׁמִים יַחַד עִם הַבּוּעָה');s.append(v,lab);
  const bub=v.querySelector('.bub'),bt=v.querySelector('.bt'),bc=v.querySelector('.bc');let c=0;guard=v;
  const IN=D(4000),HOLD=D(2000),OUT=D(5000);
  const step=()=>{if($('#sTal').hidden)return clearT();if(c>=cycles){done();return;}bc.innerHTML=Array.from({length:cycles},(_,k)=>`<i class="${k<c?'on':''}"></i>`).join('');
    bub.style.transitionDuration=IN+'ms';bub.className='bub grow';bt.textContent='';lab.textContent='שְׁאַף...';soft(262,IN/1000,.07);
    later(()=>{bub.className='bub grow hold';lab.textContent='הַחְזֵק';later(()=>{bub.style.transitionDuration=OUT+'ms';bub.className='bub';lab.textContent='נְשֹׁף...';soft(196,OUT/1000,.06);later(()=>{c++;step();},OUT);},HOLD);},IN);};
  later(step,D(600));
  function done(){bc.innerHTML='';bt.textContent='😊';lab.innerHTML='יָפֶה מְאוֹד! אֵיךְ אַתָּה מַרְגִּישׁ עַכְשָׁו?';sfx.star(0);T.record('mind-breath',3);O.addGems(4);
    moodRow(s,bk);}
  window.__breath={finish:()=>{clearT();c=cycles;done();}};}
/* --- calm sounds --- */
const AMB={rain:['גֶּשֶׁם','🌧️'],waves:['גַּלִּים','🌊'],wind:['רוּחַ','🍃'],birds:['צִפּוֹרִים','🐦']};
function makeAmb(kind){const a=O.audio();if(!a)return null;const c=a.ctx,out=c.createGain();out.gain.value=0;out.connect(a.master);out.gain.setTargetAtTime(.9,c.currentTime,.8);
  const len=c.sampleRate*3,buf=c.createBuffer(1,len,c.sampleRate),d=buf.getChannelData(0);let last=0;for(let i=0;i<len;i++){const w=Math.random()*2-1;last=(last+.02*w)/1.02;d[i]=kind==='waves'||kind==='wind'?last*3.5:w;}
  const nodes=[],ivs=[];const src=c.createBufferSource();src.buffer=buf;src.loop=true;const f=c.createBiquadFilter();const g=c.createGain();src.connect(f).connect(g).connect(out);nodes.push(src);
  if(kind==='rain'){f.type='lowpass';f.frequency.value=2200;g.gain.value=.16;ivs.push(setInterval(()=>{const t=c.currentTime;for(let k=0;k<3;k++)O.noise(t+Math.random()*.3,.03,{ft:'bandpass',f:2500+Math.random()*3000,q:6,vol:.05,bus:out});},300));}
  else if(kind==='waves'){f.type='lowpass';f.frequency.value=700;g.gain.value=.0;const lfo=c.createOscillator(),lg=c.createGain();lfo.frequency.value=.11;lg.gain.value=.5;lfo.connect(lg).connect(g.gain);const off=c.createConstantSource?c.createConstantSource():null;if(off){off.offset.value=.55;off.connect(g.gain);off.start();nodes.push(off);}else g.gain.value=.5;lfo.start();nodes.push(lfo);}
  else if(kind==='wind'){f.type='bandpass';f.Q.value=1.2;f.frequency.value=500;g.gain.value=.9;const lfo=c.createOscillator(),lg=c.createGain();lfo.frequency.value=.07;lg.gain.value=300;lfo.connect(lg).connect(f.frequency);lfo.start();nodes.push(lfo);}
  else if(kind==='birds'){f.type='lowpass';f.frequency.value=500;g.gain.value=.03;const chirp=()=>{const t=c.currentTime+Math.random()*.4,b=2000+Math.random()*1800,n=rand(2,5);for(let k=0;k<n;k++)O.tone(b,t+k*.11,.08,{type:'sine',vol:.05,slide:b*(1.2+Math.random()*.3),bus:out});};ivs.push(setInterval(()=>{if(Math.random()<.6)chirp();},900));}
  src.start();
  return {stop:()=>{ivs.forEach(clearInterval);out.gain.setTargetAtTime(0,c.currentTime,.3);setTimeout(()=>{nodes.forEach(n=>{try{n.stop();}catch(e){}});out.disconnect();},1500);}};}
const SOUND_SEC=60,SOUND_PICK='בְּחַר צְלִיל, עֲצֹם עֵינַיִם וְהַקְשֵׁב',SOUND_OFF='הַצְּלִילִים כְּבוּיִים. לְחַץ עַל הָרַמְקוֹל לְמַעְלָה.';
function sounds(back){clearT();stopAmb();const bk=leave(back);O.setScreen('sTal','forest',bk);quiet();T.hudT('צְלִילִים מַרְגִּיעִים');const s=$('#sTal');s.innerHTML='';let cur=null,used=0,since=0,fin=false,off=false,pickSay='';
  const line=h('div','lsent',`<span>${SOUND_PICK} 🎧</span>`),words=line.firstChild;/* the words are their own node: the read-aloud button added to the line stays */s.appendChild(line);const g=h('div','ambg');
  /* #6132 a button is marked only while its sound is heard, and only those seconds count down */
  const silent=()=>(O.save.snd|0)<1;
  const left=()=>Math.max(0,SOUND_SEC-(((used+(since?Date.now()-since:0))/1000)|0));
  const show=()=>{const r=left();tm.textContent=`🕰️ ${Math.floor(r/60)}:${String(r%60).padStart(2,'0')}`;};
  const halt=()=>{if(since){used+=Date.now()-since;since=0;}cur=null;stopAmb();g.querySelectorAll('.ambb').forEach(x=>x.classList.remove('on'));};
  const setOff=v=>{if(v===off)return;off=v;words.textContent=v?SOUND_OFF:SOUND_PICK+' 🎧';O.sayNow=v?SOUND_OFF:pickSay;};
  Object.entries(AMB).forEach(([k,[n,e]])=>{const b=h('button','ambb',`<span class="ae">${e}</span><span>${n}</span>`);b.onclick=()=>{if(fin)return;const was=cur;halt();show();if(was===k)return;if(silent()){setOff(true);return;}setOff(false);if(O.ambLocked())return;amb=makeAmb(k);if(!amb)return;cur=k;since=Date.now();b.classList.add('on');};g.appendChild(b);});
  pickSay=SOUND_PICK+'.'+T.choiceSay(g,'.ambb span:last-child');O.sayNow=pickSay;const tm=h('div','lcap');tm.textContent='🕰️ 1:00';s.append(g,tm);
  const done=()=>{if(fin)return;fin=true;stopAmb();clearInterval(iv);tm.textContent='🕰️ 0:00';sfx.star(0);{const first=!(T.S().tl['mind-sounds']||{}).n;T.record('mind-sounds',3);if(first)O.addGems(3);}/* #2728 every play is recorded (so today's list d.q has it and the feel offer does not repeat it); gems only the first time */
    line.innerHTML='יָפֶה מְאוֹד! אֵיךְ אַתָּה מַרְגִּישׁ עַכְשָׁו?';g.remove();
    moodRow(s,bk);};
  const on=O.sameScr(),iv=setInterval(()=>{if(!on()){clearInterval(iv);stopAmb();return;}if(fin)return;if(off&&!silent())setOff(false);if(cur){if(silent()||O.ambLocked())halt();show();if(left()<=0)done();}},250);timers.push(iv);
  window.__sounds={sec:SOUND_SEC,get left(){return left();},get text(){return tm.textContent;},get fin(){return fin;},finish:done};}
/* --- feelings check-in --- */
/* #836 each face: its calm line + the missions that fit it, best first; the offer skips what he already played today (path d.t, quick exits d.q) */
const REPLY={happy:['אֵיזֶה כֵּיף! 🌞',['mind-jar','mind-sounds','mind-breath']],calm:['נִפְלָא. רֹגַע זֶה כֹּחַ.',['mind-sounds','mind-breath','mind-scan']],excited:['וָאוּ, יֵשׁ לְךָ הַרְבֵּה אֵנֶרְגִּיָּה!',['mind-breath','mind-scan','mind-sounds']],
  tired:['זֶה בְּסֵדֶר לִהְיוֹת עָיֵף.',['mind-scan','mind-sounds','mind-breath']],sad:['זֶה בְּסֵדֶר לִהְיוֹת עָצוּב. כָּל רֶגֶשׁ עוֹבֵר.',['mind-breath','mind-sounds','mind-scan']],angry:['גַּם כַּעַס הוּא רֶגֶשׁ רָגִיל.',['mind-breath','mind-sounds','mind-scan']]};
const OFFER={'mind-jar':'רוֹצֶה לְהוֹסִיף מַשֶּׁהוּ לְצִנְצֶנֶת הַתּוֹדָה?','mind-sounds':'אֶפְשָׁר לְהַקְשִׁיב לִצְלִילִים מַרְגִּיעִים.','mind-breath':'בּוֹא נִנְשֹׁם לְאַט כְּמוֹ בּוּעָה.','mind-scan':'אוּלַי סְרִיקַת גּוּף קְטַנָּה, שֶׁהַגּוּף יָנוּחַ?'};
function feelPick(k){const d=T.S().daily,played=d&&d.d===O.today()?[].concat(d.t||[],d.q||[]):[];return (REPLY[k][1]).find(id=>!T.actOff(id)&&!played.includes(id))||null;/* #6131 never offer a switched-off activity */}
function logMood(k){const s=T.S();s.mood.push({d:O.today(),f:k,t:Date.now()});if(s.mood.length>120)s.mood=s.mood.slice(-120);s.moodT=Date.now();O.persist();}
function feel(back){clearT();O.setScreen('sTal','forest',back);T.hudT('אֵיךְ אֲנִי מַרְגִּישׁ?');O.sayNow='אֵיךְ אַתָּה מַרְגִּישׁ הַיּוֹם?';const s=$('#sTal');s.innerHTML='';
  s.appendChild(h('div','whead',`<h1>אֵיךְ אַתָּה מַרְגִּישׁ עַכְשָׁו?</h1>`));const g=h('div','faces');
  Object.entries(FACES).forEach(([k,f])=>{const b=h('button','face',`${f.s}<span>${f.n}</span>`);b.onclick=()=>{logMood(k);T.record('mind-feel',3);sfx.yes(1);const a=REPLY[k][0],act=feelPick(k),b2=act?OFFER[act]:'';s.innerHTML='';
    s.appendChild(h('div','fresp',`<div class="fbig">${f.s}</div><h2>${a}</h2>${b2?`<div class="lsent">${b2}</div>`:''}`));O.say(a+(b2?' '+b2:''));const row=h('div','btnrow');
    const no=h('button','bigbtn plain sm','<span>לֹא עַכְשָׁו</span>');no.onclick=back;row.appendChild(no);if(act){const go=h('button','bigbtn',ICON.play+'<span>בּוֹא נְנַסֶּה</span>');go.onclick=()=>{O.evVia&&O.evVia('feel');T.ACT[act].run(back);};row.appendChild(go);}s.appendChild(row);};g.appendChild(b);});
  s.appendChild(g);O.sayNow='אֵיךְ אַתָּה מַרְגִּישׁ הַיּוֹם?'+T.choiceSay(g,'.face span');const hist=T.S().mood.slice(-7);if(hist.length)s.appendChild(h('div','mhist',`<span>הָרְגָשׁוֹת הָאַחֲרוֹנִים שֶׁלִּי:</span>${hist.map(m=>FACES[m.f]?`<i>${FACES[m.f].s}</i>`:'').join('')}`));}
/* --- gratitude jar --- */
const THX=[['🏠','הַמִּשְׁפָּחָה שֶׁלִּי'],['🧑‍🤝‍🧑','חֲבֵרִים'],['🐱','חַיּוֹת'],['🍎','אֹכֶל טָעִים'],['☀️','מֶזֶג אֲוִיר יָפֶה'],['⚽','מִשְׂחָק בַּחוּץ'],['📚','סִפּוּר טוֹב'],['🎨','צִיּוּר'],['🛏️','מִטָּה חַמָּה'],['🎵','מוּזִיקָה'],['🤗','חִבּוּק'],['🏫','מַשֶּׁהוּ שֶׁלָּמַדְתִּי']];
/* the kid sees 6 of them (saved days keep the index into THX) */
const JAR6=[0,1,2,3,5,10];T.addChoices(Object.values(FACES).map(f=>f.n).concat(JAR6.map(k=>THX[k][1]),Object.values(AMB).map(a=>a[0]),['נְגִינָה חָפְשִׁית','שִׁיר']));T.addSay(Object.values(REPLY).map(r=>r[0]).concat(Object.values(OFFER)));T.addSay([SOUND_OFF,'מָה נְנַגֵּן?','בַּחֲרוּ שְׁנֵי צְבָעִים וְעַרְבְּבוּ.','בְּחַר צְלִיל, עֲצֹם עֵינַיִם וְהַקְשֵׁב.','אֵיךְ אַתָּה מַרְגִּישׁ הַיּוֹם?','עַל מָה אַתָּה מוֹדֶה הַיּוֹם? בְּחַר שְׁלוֹשָׁה דְּבָרִים.']);
const BALL=['#e63946','#ffd166','#4fae4f','#3a8fc4','#8e6fd1','#ff9cc2','#ff8a3d','#7fd6f5'];
function jarSVG(n){const k=Math.min(n,40);let b='';for(let i=0;i<k;i++){const x=24+((i*37)%5)*14+(i%2)*5,y=150-Math.floor(i/5)*12;b+=`<circle cx="${x}" cy="${y}" r="7" fill="${BALL[i%BALL.length]}"/>`;}
  return `<svg viewBox="0 0 120 170" class="jarsvg" aria-hidden="true"><rect x="30" y="4" width="60" height="14" rx="4" fill="#c8925a"/><path d="M28 20 H92 Q100 24 100 34 V156 Q100 166 90 166 H30 Q20 166 20 156 V34 Q20 24 28 20Z" fill="rgba(200,235,255,.35)" stroke="#5a7f9a" stroke-width="3"/>${b}<path d="M30 34 V150" stroke="#fff" stroke-opacity=".6" stroke-width="4" stroke-linecap="round"/></svg>`;}
function jar(back){clearT();O.setScreen('sTal','forest',back);T.hudT('צִנְצֶנֶת הַתּוֹדָה');O.sayNow='עַל מָה אַתָּה מוֹדֶה הַיּוֹם? בְּחַר שְׁלוֹשָׁה דְּבָרִים';const s=$('#sTal');s.innerHTML='';const sel=new Set();
  const total=()=>T.S().jar.reduce((a,j)=>a+(j.i?j.i.length:0),0);
  const top=h('div','jartop',`<div class="jarw">${jarSVG(total())}</div><div class="lsent">עַל מָה אַתָּה מוֹדֶה הַיּוֹם? בְּחַר 3 דְּבָרִים 💛</div>`);const g=h('div','thx');
  JAR6.forEach(k=>{const [e,n]=THX[k];const b=h('button','thb',`<span class="ae">${e}</span><span>${n}</span>`);b.onclick=()=>{if(sel.has(k)){sel.delete(k);b.classList.remove('on');}else if(sel.size<3){sel.add(k);b.classList.add('on');sfx.pop(sel.size+1);}upd();};g.appendChild(b);});
  O.sayNow='עַל מָה אַתָּה מוֹדֶה הַיּוֹם? בְּחַר שְׁלוֹשָׁה דְּבָרִים.'+T.choiceSay(g,'.thb span:last-child');
  const row=h('div','btnrow');const ok=h('button','bigbtn',SPR.heart?SPR.heart:'💛');ok.innerHTML='💛 <span>לְהַכְנִיס לַצִּנְצֶנֶת</span>';ok.disabled=true;row.appendChild(ok);
  const upd=()=>{ok.disabled=sel.size<1;};
  ok.onclick=()=>{const s0=T.S();const d=O.today();const ex=s0.jar.find(j=>j.d===d);if(ex)ex.i=[...new Set([...ex.i,...sel])];else s0.jar.push({d,i:[...sel]});if(s0.jar.length>200)s0.jar=s0.jar.slice(-200);s0.jarT=Date.now();
    const first=!ex;T.record('mind-jar',3);if(first)O.addGems(4,ok);top.querySelector('.jarw').innerHTML=jarSVG(total());top.querySelector('.jarw').classList.add('pop');sfx.build&&sfx.build();
    g.remove();ok.remove();top.querySelector('.lsent').innerHTML=`תּוֹדָה! בַּצִּנְצֶנֶת יֵשׁ ${total()===1?'דָּבָר טוֹב אֶחָד':`כְּבָר ${total()} דְּבָרִים טוֹבִים`}. 💛`;const b=h('button','bigbtn',ICON.play+'<span>הַמְשֵׁךְ</span>');b.onclick=back;row.appendChild(b);};
  s.append(top,g,row);}
/* --- body scan --- */
const SCAN=[['שְׁבוּ בְּנוֹחוּת וְעִצְמוּ עֵינַיִם.',null],['שִׂימוּ לֵב לְכַפּוֹת הָרַגְלַיִם. הֵן נוֹגְעוֹת בָּרִצְפָּה.',92],['עַכְשָׁו הָרַגְלַיִם. הֵן כְּבֵדוֹת וּרְגוּעוֹת.',80],['הַבֶּטֶן עוֹלָה וְיוֹרֶדֶת עִם הַנְּשִׁימָה.',62],['הַיָּדַיִם. סִגְרוּ אֶגְרוֹף חָזָק... וְשַׁחְרְרוּ.',66],['הַכְּתֵפַיִם. הָרִימוּ אוֹתָן לָאָזְנַיִם... וְהוֹרִידוּ.',46],['הַפָּנִים. חַיְּכוּ חִיּוּךְ קָטָן.',30],['כָּל הַגּוּף רָגוּעַ. פִּקְחוּ עֵינַיִם לְאַט.',null]];
function scan(back){clearT();const bk=leave(back);O.setScreen('sTal','forest',bk);quiet();T.hudT('סְרִיקַת גּוּף');const s=$('#sTal');s.innerHTML='';let i=0;
  const fig=h('div','scanf',`${O.AV()}<span class="glow"></span>`);guard=fig;const txt=h('div','lsent big2');const row=h('div','btnrow');const nx=h('button','bigbtn',ICON.play+'<span>הַמְשֵׁךְ</span>');row.appendChild(nx);s.append(fig,txt,row);
  const show=()=>{clearT();const [t,y]=SCAN[i];txt.innerHTML=t;const gl=fig.querySelector('.glow');gl.style.opacity=y==null?0:1;if(y!=null)gl.style.top=y+'%';O.say(t);soft(220,1.5,.05);
    T.hudT('סְרִיקַת גּוּף',T.progressBar(i,SCAN.length));later(()=>nx.click(),D(9000));};
  nx.onclick=()=>{i++;if(i>=SCAN.length){clearT();T.record('mind-scan',3);O.addGems(4);T.result({title:'כָּל הַכָּבוֹד!',sub:'הַגּוּף וְהָרֹאשׁ נָחִים.',gems:4,back:bk});return;}show();};show();}
building({id:'mind',name:'חֻרְשַׁת הַשֶּׁקֶט',color:'#7cc3a0',bg:'forest',icon:()=>FACES.calm.s,blurb:'מָקוֹם שָׁקֵט לִנְשֹׁם, לְהַרְגִּישׁ וּלְהַקְשִׁיב.',acts:[
  {id:'mind-breath',name:'נְשִׁימַת בּוּעָה',icon:()=>'<span style="font-size:34px">🫧</span>',run:back=>breath(back)},
  {id:'mind-feel',name:'אֵיךְ אֲנִי מַרְגִּישׁ?',icon:()=>FACES.happy.s,run:feel},
  {id:'mind-jar',name:'צִנְצֶנֶת הַתּוֹדָה',icon:()=>X.jar,run:jar},
  {id:'mind-sounds',name:'צְלִילִים מַרְגִּיעִים',icon:()=>'<span style="font-size:34px">🎧</span>',run:sounds,noDaily:true},
  {id:'mind-scan',name:'סְרִיקַת גּוּף',icon:()=>O.AV(),run:scan,noDaily:1/* #634 no questions: not a path mission (its building has it) */}]});
})();

/* ===== CODE ROBOT ===== */
(()=>{'use strict';const O=window.OREN,T=window.TAL;if(!O||!T)return;const {h,$,ICON,SPR}=O;const {X,building}=T;const sfx=O.sfx,D=O.D;
const NL=15;const DIRS={U:[0,-1,'⬆'],D:[0,1,'⬇'],L:[-1,0,'⬅'],R:[1,0,'➡']};
const rng=seed=>()=>{seed|=0;seed=seed+0x6D2B79F5|0;let t=Math.imul(seed^seed>>>15,1|seed);t=t+Math.imul(t^t>>>7,61|t)^t;return ((t^t>>>14)>>>0)/4294967296;};
function bfs(L,maxRun){const {n,w,s,g}=L;const dist=new Map([[s,0]]);const q=[s];while(q.length){const c=q.shift();if(c===g)return dist.get(c);const x=c%n,y=(c/n)|0;
  for(const [dx,dy] of Object.values(DIRS))for(let k=1;k<=maxRun;k++){const nx=x+dx*k,ny=y+dy*k;if(nx<0||ny<0||nx>=n||ny>=n||w.has(ny*n+nx))break;const id=ny*n+nx;if(!dist.has(id)){dist.set(id,dist.get(c)+1);q.push(id);}}}return -1;}
function level(i){const n=i<3?4:i<8?5:6;const r=rng(1000+i*77);const dens=.12+Math.min(.18,i*.015);const minLen=Math.min(3+i,n+5);
  for(let t=0;t<4000;t++){const w=new Set();for(let c=0;c<n*n;c++)if(r()<dens)w.add(c);const s=Math.floor(r()*n*n),g=Math.floor(r()*n*n);if(s===g||w.has(s)||w.has(g))continue;
    const L={n,w,s,g,rep:i>=6};const len=bfs(L,1);if(len<minLen)continue;L.len=len;L.opt=L.rep?bfs(L,3):len;return L;}
  return {n:4,w:new Set(),s:0,g:15,len:6,opt:6,rep:i>=6};}
const LV=Array.from({length:NL},(_,i)=>level(i));
const C=()=>{const s=T.S();s.code=s.code||{};return s.code;};
/* one big button: the next level (the first one not done yet) */
function menu(back){O.setScreen('sTal','city',back);T.hudT('רוֹבּוֹט הַקּוֹד');O.sayNow='תַּכְנְתוּ אֶת הָרוֹבּוֹט: סַדְּרוּ חִצִּים כְּדֵי שֶׁיַּגִּיעַ לַיַּהֲלוֹם.';const s=$('#sTal');s.innerHTML='';const cs=C();
  let i=LV.findIndex((_,k)=>!(cs[k]|0));if(i<0)i=NL-1;
  const LS=window.LESSONS,go=()=>play(i,back);
  const b=h('button','bigbtn lvgo',ICON.play+`<span>שָׁלָב ${i+1}</span>`);b.onclick=()=>LS&&LV[i].rep?LS.first('code-rep',back,go):go();s.appendChild(b);
  if(LS)s.appendChild(LS.againBtn(LV[i].rep?['code-prog','code-rep']:'code-prog',back,()=>menu(back)));}
function play(li,back){const L=LV[li];const n=L.n;let prog=[],running=false;const mback=()=>menu(back);O.setScreen('sTal','city',mback);T.hudT(`רוֹבּוֹט הַקּוֹד · שָׁלָב ${li+1}`);O.sayNow='סַדֵּר חִצִּים כְּדֵי שֶׁהָרוֹבּוֹט יַגִּיעַ לַיַּהֲלוֹם, וּלְחַץ הַפְעֵל.';
  const s=$('#sTal');s.innerHTML='';const maxB=L.opt+4;let tries=0;T.evq('code-maze','l'+li,li);/* #4064 the level is a question: ids and counts only */
  const board=h('div','cboard');board.style.setProperty('--n',n);for(let c=0;c<n*n;c++){const d=h('i','ct'+(L.w.has(c)?' wall':''));if(L.w.has(c))d.innerHTML=X.stone;if(c===L.g)d.innerHTML=`<span class="cg bob">${SPR.gem}</span>`;board.appendChild(d);}
  const bot=h('div','cbot','🤖');board.appendChild(bot);
  const place=(c,anim)=>{bot.style.transitionDuration=anim?'':'0s';bot.style.left=(c%n)/n*100+'%';bot.style.top=((c/n)|0)/n*100+'%';};
  const info=h('div','lcap',L.rep?`טִיפּ: לְחִיצָה עַל בְּלוֹק מַגְדִּילָה אוֹתוֹ פִּי 2 אוֹ פִּי 3!`:`הַדֶּרֶךְ הַקְּצָרָה בְּיוֹתֵר: ${L.opt} צְעָדִים`);
  const prow=h('div','prog');const pad=h('div','cpad');
  ['U','L','R','D'].forEach(k=>{const b=h('button','cdir d'+k,DIRS[k][2]);b.setAttribute('aria-label',{U:'למעלה',D:'למטה',L:'שמאלה',R:'ימינה'}[k]);b.onclick=()=>add(k);pad.appendChild(b);});
  const row=h('div','btnrow');const undo=h('button','bigbtn plain sm','↩️ <span>מְחַק</span>');const run=h('button','bigbtn',ICON.play+'<span>הַפְעֵל!</span>');row.append(undo,run);
  s.append(board,info,prow,pad,row);place(L.s);
  function drawP(){prow.innerHTML='';prog.forEach((p,j)=>{const b=h('button','cblk',`${DIRS[p.d][2]}${p.k>1?`<sub>×${p.k}</sub>`:''}`);b.onclick=()=>{if(running)return;if(L.rep){p.k=p.k%3+1;sfx.pop(p.k+1);}else{prog.splice(j,1);sfx.pop(1);}drawP();};prow.appendChild(b);});
    for(let j=prog.length;j<maxB;j++)prow.appendChild(h('i','cslot'));}
  function add(k){if(running||prog.length>=maxB)return;prog.push({d:k,k:1});sfx.key&&sfx.key();drawP();}
  undo.onclick=()=>{if(running)return;prog.pop();drawP();};
  run.onclick=()=>{if(running||!prog.length)return;running=true;tries++;run.disabled=true;let c=L.s;place(c);const steps=[];prog.forEach((p,j)=>{for(let k=0;k<p.k;k++)steps.push([p.d,j]);});let i=0;
    const tick=()=>{prow.querySelectorAll('.cblk').forEach((b,j)=>b.classList.toggle('now',steps[i]&&steps[i][1]===j));
      if(i>=steps.length){fail('הָרוֹבּוֹט לֹא הִגִּיעַ לַיַּהֲלוֹם. נְנַסֶּה שׁוּב?');return;}
      const [dx,dy]=DIRS[steps[i][0]];const x=c%n+dx,y=((c/n)|0)+dy;if(x<0||y<0||x>=n||y>=n||L.w.has(y*n+x)){bot.classList.add('bump');sfx.hit&&sfx.hit();setTimeout(()=>bot.classList.remove('bump'),400);fail('אוּפְּס! הָרוֹבּוֹט נִתְקַע. תַּקְּנוּ אֶת הַקּוֹד.');return;}
      c=y*n+x;place(c,1);sfx.jump?sfx.jump():sfx.pop(2);i++;if(c===L.g){T.stay(board,win(),D(400));return;}T.stay(board,tick,D(380));};T.stay(board,tick,D(200));};
  function fail(msg){T.eva('code-maze',0,li,tries-1);sfx.no();info.innerHTML=msg;setTimeout(()=>{place(L.s);running=false;run.disabled=false;prow.querySelectorAll('.now').forEach(b=>b.classList.remove('now'));},D(900));}
  /* the level counts now; the returned function shows its card */
  function win(){T.eva('code-maze',1,li,tries-1);const used=prog.length;const st=used<=L.opt?3:used<=L.opt+2?2:1;const cs=C();const prev=cs[li]|0;cs[li]=Math.max(prev,st);
    const doneN=Object.values(cs).filter(v=>v>0).length;const tot=Object.values(cs).reduce((a,v)=>a+(v|0),0);T.record('code-maze',Math.min(3,Math.round(tot/NL)),{b:doneN});
    const g=prev?1:5+st;O.addGems(g);return ()=>T.result({title:st===3?'קוֹד מֻשְׁלָם!':'הָרוֹבּוֹט הִגִּיעַ!',sub:`הִשְׁתַּמַּשְׁתָּ בְּ-${used} בְּלוֹקִים${st<3?` · אֶפְשָׁר גַּם בְּ-${L.opt}`:''}`,stars:st,gems:g,back:li+1<NL?()=>play(li+1,back):mback,again:()=>play(li,back)});}
  drawP();
  window.__code={L,add,run:()=>run.click(),solve:()=>{prog=solution(L);drawP();run.click();}};}
function solution(L){const {n,w,s,g}=L;const maxRun=L.rep?3:1;const prev=new Map([[s,null]]);const q=[s];while(q.length){const c=q.shift();if(c===g)break;const x=c%n,y=(c/n)|0;
  for(const [d,[dx,dy]] of Object.entries(DIRS))for(let k=1;k<=maxRun;k++){const nx=x+dx*k,ny=y+dy*k;if(nx<0||ny<0||nx>=n||ny>=n||w.has(ny*n+nx))break;const id=ny*n+nx;if(!prev.has(id)){prev.set(id,[c,d,k]);q.push(id);}}}
  const out=[];let c=g;while(prev.get(c)){const [p,d,k]=prev.get(c);out.unshift({d,k});c=p;}return out;}
building({id:'code',name:'מַעְבֶּדֶת הַקּוֹד',color:'#5b8def',bg:'city',icon:()=>'<span style="font-size:34px">🤖</span>',blurb:'מְתַכְנְתִים רוֹבּוֹט צַעַד אַחַר צַעַד.',acts:[
  {id:'code-maze',name:'רוֹבּוֹט הַקּוֹד',icon:()=>'<span style="font-size:34px">🤖</span>',run:back=>window.LESSONS?window.LESSONS.first('code-prog',back,()=>menu(back)):menu(back)}]});
})();

/* ===== THINKING TOWER ===== */
(()=>{'use strict';const O=window.OREN,T=window.TAL;if(!O||!T)return;const {h,$,rand,pick,shuffle,SPR}=O;const {X,ALLSPR,building,quiz}=T;const sfx=O.sfx,D=O.D;
const plays=id=>((T.S().tl[id]||{}).n|0);
/* --- sudoku 4x4 --- */
function sudokuGrid(){const base=[[0,1,2,3],[2,3,0,1],[1,0,3,2],[3,2,1,0]];const sym=shuffle([0,1,2,3]);let rows=[...(Math.random()<.5?[0,1,2,3]:[1,0,3,2])];
  if(Math.random()<.5)rows=[rows[2],rows[3],rows[0],rows[1]];const cols=Math.random()<.5?[0,1,2,3]:[1,0,2,3];const g=rows.map(r=>cols.map(c=>sym[base[r][c]]));if(Math.random()<.5)return g[0].map((_,c)=>g.map(r=>r[c]));return g;}
/* #6128 how many full grids fit the shown cells (-1 = hidden) */
function sudokuCount(cur){const i=cur.indexOf(-1);if(i<0)return 1;const r=(i/4)|0,c=i%4;let n=0;
  for(let v=0;v<4;v++)if(!cur.some((x,j)=>x===v&&(((j/4)|0)===r||j%4===c||(((j/8)|0)===(r>>1)&&((j%4)>>1)===(c>>1)))))n+=sudokuCount(cur.map((x,j)=>j===i?v:x));return n;}
/* #6128 hide `holes` cells; drawn again until only the stored grid fits, so a picture that is not the stored one is really wrong (at 10 cells about 1 draw in 4 is good) */
function sudokuHide(sol,holes){for(;;){const cells=shuffle([...Array(16).keys()]).slice(0,holes),cur=sol.flat().map((v,i)=>cells.includes(i)?-1:v);if(sudokuCount(cur)===1)return cur;}}
function sudoku(back){const SYM=shuffle(['apple','ball','fish','sun','heart','car','bird','cake']).slice(0,4);const R=3;let r=0,err=0,gems=0;O.setScreen('sTal','mount',back);const s=$('#sTal');
  const run=()=>{T.hudT('סוּדוֹקוּ',T.progressBar(r,R));O.sayNow='בְּכָל שׁוּרָה, בְּכָל טוּר וּבְכָל רִבּוּעַ: כָּל תְּמוּנָה פַּעַם אַחַת';const sol=sudokuGrid();const holes=Math.min(10,5+r+Math.min(3,plays('think-sudoku')));
    T.evq('think-sudoku','r'+r+':'+holes,holes);const cur=sudokuHide(sol,holes);let sel=0,left=holes;
    s.innerHTML='';s.appendChild(h('div','lsent','בְּכָל שׁוּרָה, בְּכָל טוּר וּבְכָל רִבּוּעַ — כָּל תְּמוּנָה פַּעַם אַחַת בִּלְבַד.'));
    const g=h('div','sud');/* #4184 K3: a tap on a square that already has a picture: the four choices wiggle and the rule line is said again (like the hub, #2216) */
    const full=()=>{sfx.pop(1);const p=g.nextSibling;if(p){p.classList.remove('nudge');void p.offsetWidth;p.classList.add('nudge');}O.say('בְּכָל שׁוּרָה, בְּכָל טוּר וּבְכָל רִבּוּעַ: כָּל תְּמוּנָה פַּעַם אַחַת');};
    cur.forEach((v,i)=>{const c=h('button','sdc'+(v>=0?' fix':'')+((i%4)===1?' br':'')+(((i/4)|0)===1?' bb':''),v>=0?ALLSPR(SYM[v]):'');
      if(v<0)c.onclick=()=>{if(cur[i]>=0)return full();if(sol.flat()[i]===sel){T.eva('think-sudoku',1,holes,tries);cur[i]=sel;c.innerHTML=ALLSPR(SYM[sel]);c.classList.add('ok');sfx.ok(left);left--;if(!left)solved();}else{T.eva('think-sudoku',0,holes,tries);err++;tries++;c.classList.add('bad');sfx.no();setTimeout(()=>c.classList.remove('bad'),D(500));sudMiss(i);}};
      else{c.tabIndex=-1;c.setAttribute('aria-disabled','true');c.onclick=full;}g.appendChild(c);});
    const pal=h('div','sudp');SYM.forEach((k,j)=>{const b=h('button','sdp'+(j===0?' on':''),ALLSPR(k));b.setAttribute('aria-label','תמונה '+(j+1));b.onclick=()=>{sel=j;pal.querySelectorAll('.sdp').forEach((x,q)=>x.classList.toggle('on',q===j));sfx.pop(2);};pal.appendChild(b);});
    s.append(g,pal);if(window.LESSONS)s.appendChild(window.LESSONS.againBtn('think-sud',back,()=>sudoku(back)));let tries=0;
    if(window.FRIEND)window.FRIEND.reset();
    /* #4062 a wrong placement reaches the friend; the 2nd one in this puzzle also lights the cell that already has that picture (row, else column, else square) */
    function sudMiss(i){const f=window.FRIEND;if(!f)return;const r=(i/4)|0,c=i%4,at=j=>cur[j]===sel&&j!==i;let kind='',hit=[];
      for(const [k,fn] of [['row',j=>((j/4)|0)===r],['col',j=>j%4===c],['box',j=>((j/8)|0)===((r/2)|0)&&(((j%4)/2)|0)===((c/2)|0)]]){hit=cur.map((_,j)=>j).filter(j=>fn(j)&&at(j));if(hit.length){kind=k;break;}}
      if(!kind){kind='none';hit=[i];}/* #4243 no visible rule is broken: say try another picture here and light this cell */
      const n=f.onWrong({m:'think-sudoku',hint:f.SUDHINT[kind]});
      if(n===f.SUDHINT[kind])hit.forEach(j=>g.children[j].classList.add('hint'));}
    T.setKey(e=>{const n=+e.key;if(n>=1&&n<=4)pal.children[n-1].click();});
    function solved(){const gg=tries?1:3;gems+=gg;O.addGems(gg);g.classList.add('done');const card=r+1>=R?T.settleCard('think-sudoku',Math.floor(err/2),R*3,gems,back,()=>sudoku(back)):null;T.stay(g,()=>{r++;if(card){T.setKey(null);card();}else run();},D(1000));}
    window.__sud={sol:()=>sol.flat(),cur:()=>cur.slice(),pick:j=>pal.children[j].click(),solve:()=>{cur.forEach((v,i)=>{if(v<0){sel=sol.flat()[i];g.children[i].click();}});}};};
  run();}
/* --- maze --- */
function genMaze(n){const W=Array.from({length:n*n},()=>[1,1,1,1]);const vis=new Set([0]);const st=[0];const D4=[[0,-1,0,2],[1,0,1,3],[0,1,2,0],[-1,0,3,1]];
  while(st.length){const c=st[st.length-1],x=c%n,y=(c/n)|0;const nb=shuffle(D4).filter(([dx,dy])=>{const nx=x+dx,ny=y+dy;return nx>=0&&ny>=0&&nx<n&&ny<n&&!vis.has(ny*n+nx);});
    if(!nb.length){st.pop();continue;}const [dx,dy,a,b]=nb[0];const id=(y+dy)*n+x+dx;W[c][a]=0;W[id][b]=0;vis.add(id);st.push(id);}return W;}
const MAZE_LINE='עִזְרוּ לֶחָתוּל לְהַגִּיעַ לָעוּגָה!';T.addSay([MAZE_LINE]);
function maze(back){const n=[5,6,7,8][Math.min(3,plays('think-maze'))];const W=genMaze(n);let p=0;const goal=n*n-1;O.setScreen('sTal','forest',back);T.hudT('מָבוֹךְ');O.sayNow=MAZE_LINE;
  const s=$('#sTal');s.innerHTML='';const wrap=h('div','mzw');const sz=100/n;
  let svg=`<svg viewBox="0 0 ${n*10} ${n*10}" class="mz" aria-hidden="true"><rect width="${n*10}" height="${n*10}" fill="#eaf6e1"/>`;
  W.forEach((w,c)=>{const x=(c%n)*10,y=((c/n)|0)*10;if(w[0])svg+=`<line x1="${x}" y1="${y}" x2="${x+10}" y2="${y}"/>`;if(w[1])svg+=`<line x1="${x+10}" y1="${y}" x2="${x+10}" y2="${y+10}"/>`;if(w[2])svg+=`<line x1="${x}" y1="${y+10}" x2="${x+10}" y2="${y+10}"/>`;if(w[3])svg+=`<line x1="${x}" y1="${y}" x2="${x}" y2="${y+10}"/>`;});
  svg+='</svg>';wrap.innerHTML=svg+`<span class="mzg" style="left:${(n-1)*sz}%;top:${(n-1)*sz}%;width:${sz}%;height:${sz}%">${ALLSPR('cake')}</span><span class="mzp" style="width:${sz}%;height:${sz}%">${SPR.cat||'🐱'}</span>`;
  const trail=h('div','mzt');wrap.appendChild(trail);const pl=wrap.querySelector('.mzp');
  const pos=()=>{pl.style.left=(p%n)*sz+'%';pl.style.top=((p/n)|0)*sz+'%';};pos();
  const mv=(dir)=>{const D4={U:[0,-1,0],R:[1,0,1],D:[0,1,2],L:[-1,0,3]}[dir];if(W[p][D4[2]]){sfx.hit&&sfx.hit();pl.classList.add('bump');setTimeout(()=>pl.classList.remove('bump'),250);return;}
    const dot=h('i','');dot.style.cssText=`left:${(p%n+.5)*sz}%;top:${(((p/n)|0)+.5)*sz}%`;trail.appendChild(dot);p+=D4[0]+D4[1]*n;pos();sfx.key&&sfx.key();if(p===goal)win();};
  const pad=h('div','cpad');['U','L','R','D'].forEach(k=>{const b=h('button','cdir d'+k,{U:'⬆',D:'⬇',L:'⬅',R:'➡'}[k]);b.onclick=()=>mv(k);pad.appendChild(b);});
  wrap.onclick=e=>{const r=wrap.getBoundingClientRect();const x=Math.floor((e.clientX-r.left)/r.width*n),y=Math.floor((e.clientY-r.top)/r.height*n);const px=p%n,py=(p/n)|0;
    if(x===px&&y===py-1)mv('U');else if(x===px&&y===py+1)mv('D');else if(y===py&&x===px+1)mv('R');else if(y===py&&x===px-1)mv('L');};
  s.append(h('div','lsent',MAZE_LINE+(matchMedia('(pointer:coarse)').matches?'':' (אֶפְשָׁר גַּם עִם הַחִצִּים)')),wrap,pad);
  T.setKey(e=>{const k={ArrowUp:'U',ArrowDown:'D',ArrowLeft:'L',ArrowRight:'R'}[e.key];if(k){e.preventDefault();mv(k);}});
  T.evq('think-maze','n'+n,n);let done=false;function win(){if(done)return;done=true;T.eva('think-maze',1,n,0);T.setKey(null);sfx.build&&sfx.build();T.stay(wrap,T.settleCard('think-maze',0,1,3,back,()=>maze(back),'יָצָאתָ מֵהַמָּבוֹךְ!'),D(600));}
  window.__maze={solve:()=>{const prev=new Map([[0,null]]);const q=[0];const DD=[['U',0,-1,0],['R',1,0,1],['D',0,1,2],['L',-1,0,3]];while(q.length){const c=q.shift();for(const [d,dx,dy,wi] of DD){if(W[c][wi])continue;const id=c+dx+dy*n;if(!prev.has(id)){prev.set(id,[c,d]);q.push(id);}}}
    const path=[];let c=goal;while(prev.get(c)){path.unshift(prev.get(c)[1]);c=prev.get(c)[0];}path.forEach(mv);},n};}
/* --- #2208 Thinking Games World: a new peer of the thinking tower; a hub of game tiles, nothing starts by itself. Chess is the first tile (the existing chess course map). */
const GAMES=[{id:'chess',name:'שַׁחְמָט',icon:()=>window.CHESS&&CHESS.piece?CHESS.piece('N'):'<span style="font-size:34px">♞</span>',run:b=>window.CHESS&&CHESS.runMap?CHESS.runMap(b):null},
  {id:'checkers',name:'דָּמָה',icon:()=>window.CHECKERS?CHECKERS.icon():'<span style="font-size:34px">⚪</span>',run:b=>window.CHECKERS?CHECKERS.run(b):null},
  {id:'backgammon',name:'שֵׁשׁ-בֵּשׁ',icon:()=>window.BGM&&BGM.piece?BGM.piece():'<span style="font-size:34px">🎲</span>',run:b=>window.BGM&&BGM.runMap?BGM.runMap(b):null},
  {id:'four',name:'אַרְבַּע בְּשׁוּרָה',icon:()=>window.FOUR?FOUR.icon():'<span style="font-size:34px">🟡</span>',run:b=>window.FOUR?FOUR.run(b):null},/* #3395 */
  /* #3392 the puzzles that already exist: same act, same run, they stay in the thinking tower too (T.ACT is filled by the time a tile is tapped) */
  ...[['code','code-maze'],['sudoku','think-sudoku'],['maze','think-maze'],['memory','think-mem']].map(([id,act])=>({id,act,name:null,icon:()=>T.ACT[act].icon(),run:b=>T.ACT[act].run(b)}))];
function gamesHub(back){O.setScreen('sTal','valley',back);T.hudT('עוֹלַם מִשְׂחֲקֵי הַחֲשִׁיבָה');O.sayNow='עוֹלַם מִשְׂחֲקֵי הַחֲשִׁיבָה. בַּחֲרוּ מִשְׂחָק.';
  const s=$('#sTal');s.innerHTML='';const grid=h('div','acts gameshub');
  const open=GAMES.filter(g=>!g.act||!(T.actOff(g.act)||T.S().set.hide[T.ACT[g.act].b.id]));/* #6131 the parent's switch: a switched-off puzzle or its hidden building has no tile (a building only locked keeps it) */
  open.forEach(g=>{const c=h('button','actc',`<span class="ai">${g.icon()}</span><span class="an">${g.name||T.ACT[g.act].name}</span>`);c.dataset.act='game:'+g.id;c.onclick=()=>{sfx.pop(2);if(!g.act&&O.evMission)O.evMission(g.id);/* #4064 a game opened from the hub is its own mission in the log (the puzzles with an act start theirs through wire.js) */g.run(()=>gamesHub(back));};grid.appendChild(c);});
  s.appendChild(grid);window.__gamesHub={tiles:open.map(g=>g.id)};}
/* --- memory --- */
function memory(back){const id='think-mem',mem=T.S().mem||{lv:plays(id)>0?1:0};
  const lv=Math.max(0,Math.min(2,mem.lv|0));const pairs=[4,6,8][lv];const pool=shuffle(['apple','ball','fish','sun','heart','car','bird','cake','boat','hat','key','cup','egg','shoe']).slice(0,pairs);
  const deck=shuffle([...pool,...pool]);let open=[],moves=0,found=0,lock=false;O.setScreen('sTal','city',back);T.hudT('זִכָּרוֹן');O.sayNow='מִצְאוּ זוּגוֹת';const s=$('#sTal');s.innerHTML='';
  const info=h('div','lcap','מִצְאוּ אֶת כָּל הַזּוּגוֹת');const g=h('div','memg c4');
  deck.forEach((k,i)=>{const c=h('button','mc',`<span class="fr">${ALLSPR(k)}</span><span class="bk2">?</span>`);c.dataset.k=k;c.setAttribute('aria-label','קלף '+(i+1));
    c.onclick=()=>{if(lock||c.classList.contains('flip'))return;c.classList.add('flip');sfx.pop(2);open.push(c);if(open.length===2){moves++;lock=true;const [a,b]=open;
      if(a.dataset.k===b.dataset.k){const card=++found===pairs?win():null;T.stay(g,()=>{a.classList.add('got');b.classList.add('got');sfx.ok(found-1);open=[];lock=false;info.textContent=`מָצָאתָ ${found} מִתּוֹךְ ${pairs}`;if(card)T.stay(g,card,D(600));},D(350));}
      else setTimeout(()=>{a.classList.remove('flip');b.classList.remove('flip');open=[];lock=false;},D(900));}};g.appendChild(c);});
  s.append(info,g);
  T.evq(id,'p'+pairs,lv);
  function win(){const extra=moves-pairs;const err=extra<=pairs*.5?0:extra<=pairs?2:5;
    // With ten questions, the existing 0 and 2 error tiers earn at least two stars.
    if(err<5)T.S().mem={lv:Math.min(2,lv+1),weak:0};
    else if(mem.weak)T.S().mem={lv:Math.max(0,lv-1),weak:0};
    else T.S().mem={lv,weak:1};
    T.eva(id,err===0,lv,Math.max(0,extra));return T.settleCard(id,err,10,2,back,()=>memory(back),`מָצָאתָ הַכֹּל בְּ-${moves} נִסְיוֹנוֹת!`);}
  window.__mem={solve:()=>{const by={};[...g.children].forEach(c=>(by[c.dataset.k]=by[c.dataset.k]||[]).push(c));let t=0;Object.values(by).forEach(([a,b])=>{setTimeout(()=>{a.click();b.click();},t);t+=D(500);});}};}
building({id:'think',name:'מִגְדַּל הַחֲשִׁיבָה',color:'#e8a33d',bg:'mount',icon:()=>X.puzzle,blurb:'חִידוֹת שֶׁמְּאַמְּנוֹת אֶת הַמֹּחַ.',acts:[
  {id:'think-sudoku',name:'סוּדוֹקוּ',icon:()=>X.puzzle,run:back=>window.LESSONS?window.LESSONS.first('think-sud',back,()=>sudoku(back)):sudoku(back)},
  {id:'think-maze',name:'מָבוֹךְ',icon:()=>'<span style="font-size:34px">🌀</span>',run:maze},
  {id:'think-mem',name:'זִכָּרוֹן',icon:()=>'<span style="font-size:34px">🃏</span>',run:memory},
  {id:'think-pat',name:'מָה בָּא אַחַר כָּךְ?',icon:()=>'<span style="font-size:34px">🔁</span>',run:()=>{}/* think.js sets the real run; this entry holds the tile's place */}]});
building({id:'games',name:'עוֹלַם מִשְׂחֲקֵי הַחֲשִׁיבָה',color:'#6b4f3a',bg:'valley',icon:()=>'<span style="font-size:34px">♟️</span>',blurb:'מִשְׂחָקִים שֶׁל חֲשִׁיבָה, אֶחָד אַחַר אֶחָד.',acts:[
  {id:'games-hub',name:'עוֹלַם מִשְׂחֲקֵי הַחֲשִׁיבָה',icon:()=>'<span style="font-size:34px">♟️</span>',noDaily:1,peer:1,run:gamesHub}]});
})();

/* ===== WRITING HOUSE ===== */
(()=>{'use strict';const O=window.OREN,T=window.TAL;if(!O||!T)return;const {h,$,ICON,SPR}=O;const {X,ALLSPR,building}=T;const sfx=O.sfx,D=O.D;
const AB=[['א','אָלֶף'],['ב','בֵּית'],['ג','גִּימֶל'],['ד','דָּלֶת'],['ה','הֵא'],['ו','וָו'],['ז','זַיִן'],['ח','חֵית'],['ט','טֵית'],['י','יוֹד'],['כ','כַּף'],['ל','לָמֶד'],['מ','מֵם'],['נ','נוּן'],['ס','סָמֶךְ'],['ע','עַיִן'],['פ','פֵּא'],['צ','צָדִי'],['ק','קוֹף'],['ר','רֵישׁ'],['ש','שִׁין'],['ת','תָּו']];
T.WRITE={AB};
const W=()=>{const s=T.S();s.wr=s.wr||{};return s.wr;};
const wordFor=l=>(T.WORDS||[]).find(w=>w.w.replace(/[֑-ׇ]/g,'')[0]===l);
const FONT='bold 230px "Segoe UI", Arial, "Noto Sans Hebrew", sans-serif';
function menu(back){O.setScreen('sTal','meadow',back);T.hudT('בֵּית הַכְּתִיבָה');O.sayNow='בּוֹא נִכְתֹּב אוֹתִיּוֹת!';const s=$('#sTal');s.innerHTML='';
  s.appendChild(h('div','whead',`<span class="gd">${X.pen}</span><h1>כּוֹתְבִים אוֹתִיּוֹת</h1>`));
  const w=W();const nx=AB.findIndex(([l])=>!(w[l]|0));const row=h('div','btnrow');const go=h('button','bigbtn huge',ICON.play+'<span>הַמְשֵׁךְ</span>');const st=nx<0?Math.floor(Math.random()*AB.length):nx;
  go.onclick=()=>trace(st,back,[0,1,2,3].map(k=>(st+k)%AB.length));row.appendChild(go);s.appendChild(row);
  const pickL=h('button','dmore','🔤 <span>לִבְחֹר אוֹת</span>');s.appendChild(h('div','dpick')).appendChild(pickL);
  const g=h('div','abg');g.hidden=true;pickL.onclick=()=>{g.hidden=false;pickL.parentNode.remove();O.sfx.pop(2);};AB.forEach(([l],i)=>{const st=w[l]|0;const b=h('button','abb'+(st?' got':''),`<b>${l}</b><span>${[0,1,2].map(k=>k<st?SPR.star:SPR.starOff).join('')}</span>`);b.onclick=()=>trace(i,back,[i,...[1,2,3].map(k=>(i+k)%AB.length)]);g.appendChild(b);});
  s.appendChild(g);}
function trace(i0,back,queue){let qi=0,err=0,gems=0;const mback=()=>menu(back);O.setScreen('sTal','meadow',mback);const s=$('#sTal');
  const run=()=>{const [l,name]=AB[queue[qi]];T.evq('write-trace','l'+queue[qi],0);T.hudT('כּוֹתְבִים: '+l,T.progressBar(qi,queue.length));O.sayNow='הָאוֹת '+T.plainHe(name);s.innerHTML='';let tries=0;
    const wd=wordFor(l);s.appendChild(h('div','wrhead',`<span class="wrl">${l}</span><span class="wrn">${name}</span>${wd?`<span class="wrw"><span class="pic sm">${ALLSPR(wd.spr)}</span><b>${wd.w}</b></span>`:''}`));
    const box=h('div','wrbox');const cv=document.createElement('canvas');cv.className='wrc';box.appendChild(cv);s.appendChild(box);
    const row=h('div','btnrow');const clr=h('button','bigbtn plain sm','🧽 <span>מְחַק</span>');const ok=h('button','bigbtn',SPR.star+'<span>סִיַּמְתִּי</span>');row.append(clr,ok);s.appendChild(row);
    const fb=h('div','lcap','');s.appendChild(fb);
    const R=300,dpr=Math.min(2,window.devicePixelRatio||1);cv.width=R*dpr;cv.height=R*dpr;const c=cv.getContext('2d');c.scale(dpr,dpr);
    const G=document.createElement('canvas');G.width=G.height=100;const gc=G.getContext('2d');gc.scale(1/3,1/3);gc.font=FONT;gc.textAlign='center';gc.textBaseline='middle';gc.fillStyle='#000';gc.fillText(l,150,160);
    const gd=gc.getImageData(0,0,100,100).data;const guide=[];for(let k=0;k<1e4;k++)guide[k]=gd[k*4+3]>100;const gN=guide.filter(Boolean).length||1;
    const near=new Uint8Array(1e4);for(let k=0;k<1e4;k++)if(guide[k]){const x=k%100,y=(k/100)|0;for(let dy=-6;dy<=6;dy++)for(let dx=-6;dx<=6;dx++){const xx=x+dx,yy=y+dy;if(xx>=0&&yy>=0&&xx<100&&yy<100)near[yy*100+xx]=1;}}
    const ink=new Uint8Array(1e4);let inkN=0;
    const bg=()=>{c.clearRect(0,0,R,R);c.fillStyle='#fffaf0';c.fillRect(0,0,R,R);c.strokeStyle='#e3d6b8';c.lineWidth=2;c.setLineDash([8,8]);c.beginPath();c.moveTo(0,R*.25);c.lineTo(R,R*.25);c.moveTo(0,R*.82);c.lineTo(R,R*.82);c.stroke();c.setLineDash([]);
      c.font=FONT;c.textAlign='center';c.textBaseline='middle';c.fillStyle='rgba(120,130,140,.28)';c.fillText(l,150,160);};
    bg();let down=false,last=null,pid=null/* #6130 the first finger */,passed=false,failed=false/* #6130 'done' already judged */,was=false;
    const pt=e=>{const r=cv.getBoundingClientRect();return [(e.clientX-r.left)/r.width*R,(e.clientY-r.top)/r.height*R];};
    const mark=(x,y)=>{const gx=Math.round(x/3),gy=Math.round(y/3);for(let dy=-4;dy<=4;dy++)for(let dx=-4;dx<=4;dx++){if(dx*dx+dy*dy>16)continue;const xx=gx+dx,yy=gy+dy;if(xx>=0&&yy>=0&&xx<100&&yy<100){const k=yy*100+xx;if(!ink[k]){ink[k]=1;inkN++;}}}};
    const strokes=[];let cur=null;
    const seg=(a,b)=>{c.strokeStyle='#3a8fc4';c.lineWidth=22;c.lineCap='round';c.lineJoin='round';c.beginPath();c.moveTo(a[0],a[1]);c.lineTo(b[0],b[1]);c.stroke();const n=Math.max(1,Math.ceil(Math.hypot(b[0]-a[0],b[1]-a[1])/4));for(let k=0;k<=n;k++)mark(a[0]+(b[0]-a[0])*k/n,a[1]+(b[1]-a[1])*k/n);};
    /* #2350: a stroke that mostly leaves the line is taken away alone (the rest of the drawing stays); drawings are never saved */
    const strayStroke=st=>{let o=0;for(const q of st){const gx=Math.round(q[0]/3),gy=Math.round(q[1]/3);if(gx<0||gy<0||gx>99||gy>99||!near[gy*100+gx])o++;}return st.length>0&&o/st.length>.5;};
    const redraw=()=>{ink.fill(0);inkN=0;bg();for(const st of strokes)for(let k=0;k<st.length;k++)seg(st[Math.max(0,k-1)],st[k]);};
    const dropStray=()=>{let n=0;for(let k=strokes.length-1;k>=0;k--)if(strayStroke(strokes[k])){strokes.splice(k,1);n++;}if(n)redraw();return n;};
    const say=t=>{fb.innerHTML=t;O.say&&O.say(T.plainHe(t));};
    const pdown=p0=>{was=failed;failed=false;down=true;last=p0;cur=[p0];strokes.push(cur);seg(last,last);};
    const pmove=p=>{if(!down)return;cur.push(p);seg(last,p);last=p;};
    const pup=()=>{if(!down)return;down=false;if(cur&&strayStroke(cur)){const i=strokes.indexOf(cur);if(i>=0)strokes.splice(i,1);failed=was;redraw();sfx.pop(1);say('הַקַּו יָצָא מִן הָאוֹת. נְנַסֶּה שׁוּב אֶת הַקַּו הַזֶּה.');}cur=null;};
    cv.onpointerdown=e=>{e.preventDefault();if(pid!==null)return;pid=e.pointerId;try{cv.setPointerCapture(e.pointerId);}catch(_){}pdown(pt(e));};
    cv.onpointermove=e=>{if(e.pointerId===pid)pmove(pt(e));};cv.onpointerup=cv.onpointercancel=cv.onlostpointercapture=e=>{if(e.pointerId!==pid)return;pid=null;pup();};
    const score=()=>{let cov=0,out=0;for(let k=0;k<1e4;k++){if(guide[k]&&ink[k])cov++;if(ink[k]&&!near[k])out++;}return {cov:cov/gN,out:inkN?out/inkN:1};};
    /* which part of the letter is still empty: top, bottom, right or left half */
    const gap=()=>{const m={t:0,b:0,r:0,l:0};for(let k=0;k<1e4;k++)if(guide[k]&&!ink[k]){const x=k%100,y=(k/100)|0;if(y<50)m.t++;else m.b++;if(x<50)m.l++;else m.r++;}const q=Object.entries(m).sort((a,b)=>b[1]-a[1])[0][0];return {t:'הָעֶלְיוֹן',b:'הַתַּחְתּוֹן',r:'הַיְמָנִי',l:'הַשְּׂמָאלִי'}[q];};
    clr.onclick=()=>{failed=false;strokes.length=0;ink.fill(0);inkN=0;bg();sfx.pop(1);fb.textContent='';};
    ok.onclick=()=>{/* #3132: a tap left over from the previous screen (menu letter / again button) lands on this button with nothing drawn: not a wrong */if(!inkN||passed||failed)return;let {cov,out}=score();if(out>.3&&dropStray())({cov,out}=score());if(cov>=.62&&out<=.3){passed=true;T.eva('write-trace',1,0,tries);const st=tries===0&&cov>.75?3:tries<=1?2:1;const w=W();w[l]=Math.max(w[l]|0,st);T.S().wrT=Date.now();const g=tries?1:3;gems+=g;O.addGems(g,ok);sfx.ok(qi);
        box.classList.add('done');O.say&&O.say(name);fb.innerHTML='מְצֻיָּן! ✨';const card=qi+1>=queue.length?T.settleCard('write-trace',err,queue.length*2,gems,mback,()=>trace(i0,back,queue)):null;T.stay(box,()=>{qi++;if(card)card();else run();},D(1100));}
      else{T.eva('write-trace',0,0,tries);tries++;err++;sfx.no();if(out>.3){clr.click();say('כִּמְעַט בְּתוֹךְ הָאוֹת! נְנַסֶּה שׁוּב?');}else say('עוֹד קְצָת! עִבְרוּ גַּם עַל הַחֵלֶק '+gap()+' שֶׁל הָאוֹת.');failed=out<=.3;/* an outside-the-line drawing was just erased: it changed */}};
    window.__wr={mask:()=>guide.slice(),guide:()=>{const o=[];for(let k=0;k<1e4;k+=37)if(guide[k])o.push([(k%100)*3,((k/100)|0)*3]);return o;},stroke:pts=>{pdown(pts[0]);pts.slice(1).forEach(pmove);pup();},strokes:()=>strokes.length,fb:()=>fb.textContent,inkN:()=>inkN,fill:()=>{for(let k=0;k<1e4;k++)if(guide[k]){ink[k]=1;}inkN=ink.reduce((a,v)=>a+v,0);},score,ok:()=>ok.click(),scribble:()=>{for(let k=0;k<1e4;k+=3)ink[k]=1;inkN=ink.reduce((a,v)=>a+v,0);}};};
  run();}
building({id:'write',name:'בֵּית הַכְּתִיבָה',color:'#c27c4e',bg:'meadow',icon:()=>X.pen,blurb:'לוֹמְדִים לִכְתֹּב אֶת כָּל הָאוֹתִיּוֹת.',acts:[
  {id:'write-trace',name:'כּוֹתְבִים אוֹתִיּוֹת',icon:()=>X.pen,run:menu}]});
})();

/* ===== USERS (the kid / parent) · PARENT PANEL · PERSONAL TOUCHES ===== */
(()=>{'use strict';const O=window.OREN,T=window.TAL;if(!O||!T)return;const {h,$,ICON,SPR,shuffle}=O;const {FACES,BUILD,ACT,ALLSPR}=T;const sfx=O.sfx,D=O.D;
const SET=()=>{const s=T.S().set;s.offA=s.offA||{};s.offW=s.offW||{};s.grad=s.grad||{on:0,every:2,base:0,extra:0,order:null,seen:0};return s;};
const plain=T.plainHe;
const RSET=()=>{const s=O.realSave;s.set=s.set||{};return s.set;};
/* ---------- password (hashed; kid-proofing, not bank security) ---------- */
async function hash(pw){const t='oren4|'+pw;try{const b=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(t));return [...new Uint8Array(b)].map(x=>x.toString(16).padStart(2,'0')).join('');}
  catch(e){let x=2166136261;for(const c of t){x^=c.charCodeAt(0);x=Math.imul(x,16777619);}return 'f'+(x>>>0).toString(16);}}
let parentOn=false;
function login(then,anew){/* #6142 anew: choose a new password; the saved one stays until the new one is saved */if(O.isParentPlay){parentOn=true;then&&then();return;}const st=RSET();const ov=$('#ov');ov.hidden=false;const first=anew||!st.pw;
  ov.innerHTML=`<div class="card plog"><div class="pli">${first?'🔑':'🔒'}</div><h2>${first?'יצירת משתמש הורה':'כניסת הורה'}</h2>
    <div class="sub">${first?'בחרו סיסמה קבועה (לפחות 4 תווים). היא תשמש אתכם לכניסה ללוח ההורים, בכל מכשיר.':'הקלידו את סיסמת ההורה'}</div>
    <input id="pw1" type="password" class="pgin" autocomplete="off" placeholder="סיסמה" aria-label="סיסמה">${first?'<input id="pw2" type="password" class="pgin" autocomplete="off" placeholder="שוב את הסיסמה" aria-label="אימות סיסמה">':''}<div class="pgerr" id="pgErr"></div></div>`;
  const row=h('div','btnrow');const no=h('button','bigbtn plain sm','<span>ביטול</span>');no.onclick=()=>{ov.hidden=true;};const ok=h('button','bigbtn sm','<span>'+(first?'שמירה וכניסה':'כניסה')+'</span>');row.append(no,ok);
  if(!first){const fg=h('button','plink','שכחתי סיסמה');fg.onclick=()=>forgot(then);ov.firstChild.append(row,fg);}else ov.firstChild.appendChild(row);
  const p1=$('#pw1'),p2=$('#pw2');setTimeout(()=>{if(!ov.contains(document.activeElement)||document.activeElement===ov)p1.focus();},60);/* #1736 only when nothing in the form has focus yet: it used to pull the focus back from the second field a person (or a fast test) had already started to fill */const err=t=>{$('#pgErr').textContent=t;sfx.no();};
  const go=async()=>{const a=p1.value;if(first){if(a.length<4)return err('לפחות 4 תווים');if(a!==p2.value)return err('הסיסמאות לא זהות');st.pw=await hash(a);st.pwT=Date.now();if(anew)st.pwReset=st.pwT;O.persist();}
    else if(await hash(a)!==st.pw){p1.value='';return err('סיסמה שגויה');}
    parentOn=true;ov.hidden=true;sfx.yes(2);then&&then();};
  ok.onclick=go;[p1,p2].forEach(x=>x&&(x.onkeydown=e=>{e.stopPropagation();if(e.key==='Enter')go();}));}
/* #6142: a new question every time; a few wrong answers close it for a while (kept on this device, so a reload does not reopen it) */
const FGK='oren4-fg',FG_TRIES=3,FG_WAIT=10*60000;
const fgGet=()=>{try{return JSON.parse(localStorage.getItem(FGK))||{};}catch(e){return {};}};
const fgSet=x=>{try{localStorage.setItem(FGK,JSON.stringify(x));}catch(e){}};
const rnd=(lo,hi)=>lo+Math.floor(Math.random()*(hi-lo+1));
function forgot(then){const ov=$('#ov');const wait=(fgGet().until||0)-Date.now();
  const x=rnd(101,999),y=rnd(2,9)*10+rnd(2,9);
  ov.innerHTML=`<div class="card plog"><h2>איפוס סיסמה</h2><div class="sub">${wait>0?`יותר מדי ניסיונות. אפשר לנסות שוב בעוד ${Math.ceil(wait/60000)} דקות.`:`כדי לוודא שזה מבוגר: כמה זה <bdi dir="ltr">${x} × ${y}</bdi>?<br>(ההתקדמות של {{KID_NAME}} לא תימחק — רק הסיסמה)`}</div>${wait>0?'':'<input id="fq" class="pgin" inputmode="numeric" autocomplete="off" aria-label="תשובה">'}<div class="pgerr" id="pgErr"></div></div>`;
  const row=h('div','btnrow');const no=h('button','bigbtn plain sm','<span>ביטול</span>');no.onclick=()=>{ov.hidden=true;};row.append(no);ov.firstChild.appendChild(row);
  if(wait>0)return;
  const ok=h('button','bigbtn sm','<span>המשך</span>');row.append(ok);
  const q=$('#fq');setTimeout(()=>q.focus(),60);const go=()=>{if(q.value.trim()===String(x*y)){fgSet({});login(then,true);return;}
    const n=(fgGet().n||0)+1,shut=n>=FG_TRIES;fgSet(shut?{until:Date.now()+FG_WAIT}:{n});sfx.no();forgot(then);if(!shut)$('#pgErr').textContent='לא נכון';};
  ok.onclick=go;q.onkeydown=e=>{e.stopPropagation();if(e.key==='Enter')go();};}

window.TAL_parentGate=()=>login(()=>parentChoice());
/* the password check alone (e.g. to end a meal pause early); the panel stays closed */
T.login=then=>login(()=>{parentOn=false;then&&then();});
O.on('screen',id=>{if(parentOn&&O.parMark)O.parMark();/* #617 */if(id!=='sPar'&&!O.isParentPlay&&$('#ov').hidden)parentOn=false;});
/* ---------- permissions ---------- */
let permP=null;
function getPerm(){if(!permP)permP=(async()=>{for(let i=0;i<30&&!(window.claude&&window.claude.use);i++)await new Promise(r=>setTimeout(r,100));try{return window.claude&&window.claude.use?await window.claude.use('permissions'):null;}catch(e){return null;}})();return permP;}
const PNAME={dictation:'מיקרופון — קריאה בקול ({{KID_NAME}} קורא מילים והמשחק בודק)',db:'שמירת ההתקדמות בענן',user:'זיהוי המשתמש (כדי שההתקדמות תישמר {{KID_NAME|ל}})'};
const PST={granted:['מאושר ✓','ok'],prompt:['עוד לא אושר','warn'],denied:['נחסם','bad'],unavailable:['לא זמין בדפדפן הזה','na']};
async function permStates(){const P=await getPerm();if(!P)return null;try{return await P.state();}catch(e){return null;}}
/* kid side: "call your parents" */
function callParents(why,after){const ov=$('#ov');ov.hidden=false;
  ov.innerHTML=`<div class="card"><div class="callp bob">🙋</div><h2>קְרָא לְאַבָּא אוֹ לְאִמָּא</h2><div class="sub">${why}</div></div>`;
  const row=h('div','btnrow');const no=h('button','bigbtn plain sm','<span>אַחַר כָּךְ</span>');no.onclick=()=>{ov.hidden=true;};
  const pb=h('button','bigbtn sm','🔒 <span>הוֹרֶה כָּאן</span>');pb.onclick=()=>login(()=>{if(after)after();else panel('perm');});row.append(no,pb);ov.firstChild.appendChild(row);
  O.say('קְרָא לְאַבָּא אוֹ לְאִמָּא. '+plain(why));sfx.star(0);}
T.callParents=callParents;
T.needPerm=async(name,why)=>{const P=await getPerm();if(!P)return true;let st;try{st=await P.state(name);}catch(e){return true;}
  if(st==='granted'||st==='unavailable')return true;
  callParents(why,async()=>{if(st==='prompt'){try{await P.request([name]);}catch(e){}}else panel('perm');});return false;};
/* ---------- gradual opening of buildings ---------- */
function order(){const st=SET();const ids=BUILD.map(b=>b.id);let o=(st.grad.order||[]).filter(id=>ids.includes(id));ids.forEach(id=>{if(!o.includes(id))o.push(id);});return o;}
function gradInfo(){const st=SET(),g=st.grad;const ord=order().filter(id=>!st.hide[id]);if(!g.on)return {ord,open:ord,next:null,left:0};
  const days=Math.max(0,(O.save.days||[]).length-(g.base|0));const ev=Math.max(1,g.every|0);const cnt=Math.min(ord.length,2+Math.floor(days/ev)+(g.extra|0));
  return {ord,open:ord.slice(0,cnt),next:ord[cnt]||null,left:ev-(days%ev)};}
window.TAL_bState=b=>{const st=SET();if(st.hide[b.id])return 'off';const gi=gradInfo();if(gi.open.includes(b.id))return 'on';
  return {lock:b.id===gi.next?(gi.left===1?'נִפְתָּח בַּיּוֹם הַבָּא':`נִפְתָּח בְּעוֹד ${gi.left} יְמֵי מִשְׂחָק`):'בְּקָרוֹב'};};
/* #3194 the fraction bridge opens the next closed building, once ever (st.grad.fbOpen); returns its name ('' when nothing was closed: the unlock is kept for later, #6047) */
T.openNextArea=()=>{const st=SET();if(st.grad.fbOpen)return null;const nx=gradInfo().next;if(!nx)return '';st.grad.fbOpen=1;st.grad.extra=(st.grad.extra|0)+1;O.persist();return BUILD.find(x=>x.id===nx).name;};
window.TAL_locked=b=>{const ov=$('#ov');ov.hidden=false;ov.innerHTML=`<div class="card"><div class="callp">🔒</div><h2>${b.name}</h2><div class="sub">הַבִּנְיָן הַזֶּה עוֹד סָגוּר. הוּא יִפָּתַח בְּקָרוֹב!<br>רוֹצֶה לִפְתֹּחַ אוֹתוֹ עַכְשָׁו? בַּקֵּשׁ מֵאַבָּא אוֹ מֵאִמָּא.</div></div>`;
  const row=h('div','btnrow');const no=h('button','bigbtn plain sm','<span>בְּסֵדֶר</span>');no.onclick=()=>{ov.hidden=true;};
  const pb=h('button','bigbtn sm','🔒 <span>הוֹרֶה פּוֹתֵחַ</span>');pb.onclick=()=>login(()=>{const g=SET().grad;const o=order();o.splice(o.indexOf(b.id),1);const gi=gradInfo();o.splice(Math.max(0,gi.open.length),0,b.id);g.order=o;g.extra=(g.extra|0)+1;O.persist();parentOn=false;T.openHub();});
  row.append(no,pb);ov.firstChild.appendChild(row);};
/* ---------- personal profile ---------- */
const P_COL=[['#e63946','אָדֹם'],['#3a8fc4','כָּחֹל'],['#4fae4f','יָרֹק'],['#ffd166','צָהֹב'],['#8e6fd1','סָגֹל'],['#ff8a3d','כָּתֹם']];
const P_LOVE=[['art','לְצַיֵּר','🎨'],['music','לְנַגֵּן','🎵'],['code','לִבְנוֹת רוֹבּוֹטִים','🤖'],['read','לִקְרֹא','📚'],['lab','לַחְקֹר','🧪'],['think','לִפְתֹּר חִידוֹת','🧩']];
T.addChoices(P_COL.map(x=>x[1]).concat(P_LOVE.map(x=>x[1])));T.addSay(['מָה הַצֶּבַע הָאָהוּב עָלֶיךָ?','מָה הֲכִי כֵּיף לְךָ?']);
const prof=()=>T.S().prof;
/* one companion everywhere: the friend chosen in the studio. An older save chose an animal in the profile — that one wins once. */
O.PETS.fish=O.PETS.fish||{n:'בּוּעִי',s:()=>T.X.fish};
T.friend=()=>{const sv=O.save,pr=sv.prof;if(pr&&pr.an&&!sv.petMig){if(O.PETS[pr.an]){sv.av.pet=pr.an;O.persist();}sv.petMig=1;}return O.PET().s();};
function profile(back){const pr=Object.assign({},prof()||{});let step=0;O.setScreen('sTal','valley',back);const s=$('#sTal');
  const Q=[['מָה הַצֶּבַע הָאָהוּב עָלֶיךָ?','',P_COL.map(([c,n])=>[c,`<span class="swc big" style="--c:${c}"></span><span>${n}</span>`]),'col'],
    ['מָה הֲכִי כֵּיף לְךָ?','',P_LOVE.map(([k,n,e])=>[k,`<span class="ae">${e}</span><span>${n}</span>`]),'love']];
  const run=()=>{const [q,sub,opts,key]=Q[step];T.hudT('הַכַּרְטִיס שֶׁלִּי',T.progressBar(step,Q.length));s.innerHTML='';
    s.appendChild(h('div','whead',`<span class="gd bob">${O.AV()}</span><h1>${q}</h1>`));if(sub)s.appendChild(h('div','lsent',sub));
    const g=h('div','profg');opts.forEach(([v,html])=>{const b=h('button','pfb'+(pr[key]===v?' on':''),html);b.onclick=()=>{pr[key]=v;sfx.pop(step+2);step++;if(step<Q.length)run();else done();};g.appendChild(b);});s.appendChild(g);O.sayNow=T.spk(q)+T.choiceSay(g,'.pfb>span:last-child');};
  const done=()=>{const S0=T.S();S0.prof=pr;S0.profT=Date.now();O.persist();sfx.win();s.innerHTML='';T.hudT('הַכַּרְטִיס שֶׁלִּי');
    s.appendChild(h('div','pcard',`<div class="pcav">${O.AV()}<span class="pcpet bob">${T.friend()}</span></div><h2>נָעִים לְהַכִּיר, {{KID_NAME_NIKUD}}!</h2><div class="lsent">${O.PET().n} יְלַוֶּה אוֹתְךָ 😊</div>`));
    s.querySelector('.pcard').style.setProperty('--fc',pr.col);const row=h('div','btnrow');const b=h('button','bigbtn',ICON.play+'<span>הַמְשֵׁךְ</span>');b.onclick=back;row.appendChild(b);s.appendChild(row);O.say('נָעִים לְהַכִּיר, {{KID_NAME_NIKUD}}!');};
  run();}
T.profile=profile;T.hello=()=>hello();
/* ---------- personal greeting in the hub ---------- */
const hour=()=>new Date().getHours();
const hello=()=>{const H=hour();return H<12?'בֹּקֶר טוֹב':H<17?'צָהֳרַיִם טוֹבִים':'עֶרֶב טוֹב';};
function newBuilding(){const g=SET().grad,gi=gradInfo();if(g.on&&gi.open.length>(g.seen|0)){const nb=BUILD.find(b=>b.id===gi.open[gi.open.length-1]);g.seen=gi.open.length;O.persist();if(nb)return `🎉 נִפְתַּח בִּנְיָן חָדָשׁ: ${nb.name}!`;}}
O.on('hub',s=>{const pr=prof();if(!pr){setTimeout(()=>profile(T.openHub),0);return;}
  const fg=T.GROUPS.findIndex(g=>g.ids.includes(pr.love));s.querySelectorAll('.gdoor').forEach(c=>{if(c.querySelector('b').textContent===(T.GROUPS[fg]||{}).n){c.classList.add('fav');c.appendChild(h('span','favh','❤️'));}});
  const nt=newBuilding();if(nt)T.stay(s,()=>toast(nt),D(300));O.sayNow=(nt?T.spk(nt):'עִיר הַכִּשְׁרוֹנוֹת. בְּחַר דֶּלֶת.')+T.choiceSay(s,'.gdoor b');});
T.addSay(['עִיר הַכִּשְׁרוֹנוֹת. מָה נְשַׂחֵק?','עִיר הַכִּשְׁרוֹנוֹת. בְּחַר דֶּלֶת.']);
O.on('group',s=>{const pr=prof();if(!pr)return;s.querySelectorAll('.bld').forEach(c=>{const b=BUILD.find(x=>x.name===c.querySelector('.nm').textContent);if(b&&b.id===pr.love){c.classList.add('fav');c.appendChild(h('span','favh','❤️'));}});});
/* remember the last activity */
Object.values(ACT).forEach(a=>{const r=a.run;a.run=back=>{const s=T.S();s.last={id:a.id,d:O.today()};return r(back);};});
/* #426: no badges any more (only stars + gems); an old save keeps its s.bdg, nothing reads it */
function toast(html){if(parentOn||!$('#sPar').hidden)return;document.querySelectorAll('.toast').forEach(x=>x.remove());const t=h('div','toast',html);document.body.appendChild(t);sfx.star(1);setTimeout(()=>t.classList.add('out'),D(2400));setTimeout(()=>t.remove(),D(2900));}
/* ---------- message from the parents ---------- */
/* ---------- start screen: choose user ---------- */
(()=>{const sb=$('#btnStart');if(!sb)return;const u=h('div','users');
  sb.className='ucard kid';sb.innerHTML=`<span class="ua bob">${O.AV()}</span><b>{{KID_NAME_NIKUD}}</b><small>יוֹצְאִים לַדֶּרֶךְ!</small>`;
  const pb=h('button','ucard par',`<span class="ua">👤</span><b>הוֹרֶה</b><small>${RSET().pw?'כניסה עם סיסמה':'יצירת משתמש הורה'}</small>`);pb.onclick=()=>{O.audio&&O.audio();login(parentChoice);};
  const wrap=h('div','whoin','<div class="whot">מִי נִכְנָס?</div>');sb.before(wrap);wrap.appendChild(u);u.append(sb,pb);})();
/* Windows + Chrome (not Edge) on the website: one gentle link to open the same game in Edge; progress is the same everywhere */
(()=>{const ua=navigator.userAgent;if(!/Windows/.test(ua)||/Edg\//.test(ua)||!/Chrome\//.test(ua)||!/^https?:$/.test(location.protocol)||/claude\.ai|claudeusercontent/.test(location.host)||window.claude)return;
  const w=$('.whoin');if(!w)return;const a=h('a','edgehint','💡 בְּ-Edge הַקּוֹל בְּעִבְרִית יוֹתֵר טוֹב — לִפְתֹּחַ שָׁם');a.href='#';
  a.onclick=e=>{e.preventDefault();location.href='microsoft-edge:'+location.origin+location.pathname;};w.appendChild(a);})();
function parentChoice(){const ov=$('#ov');ov.hidden=false;ov.innerHTML='<div class="card plog"><h2>שלום! מה תרצו לעשות?</h2></div>';const r=h('div','pchoice');
  const a=h('button','ucard par',`<span class="ua">📊</span><b>לוח הורים</b><small>התקדמות, משימות, זמן והגדרות</small>`);a.onclick=()=>{ov.hidden=true;panel('sum');};
  const b=h('button','ucard kid',`<span class="ua">🎮</span><b>לשחק כהורה</b><small>הכל פתוח, לא משפיע על {{KID_NAME}}</small>`);b.onclick=()=>{ov.hidden=true;enterTry();O.showMap();};
  const t=h('button','ucard tog',`<span class="ua">🤝</span><b>יש לי זמן עכשיו</b><small>פעילות קצרה יחד עם {{KID_NAME}}</small>`);t.onclick=()=>togPick();
  r.append(a,b,t);ov.firstChild.appendChild(r);const c=h('button','plink','ביטול');c.onclick=()=>{ov.hidden=true;parentOn=false;};ov.firstChild.appendChild(c);}
/* "I have time now": the parent picks a joint activity (or a surprise); it becomes the next step of the kid's path */
function togPick(){const ov=$('#ov');ov.hidden=false;ov.innerHTML='<div class="card plog"><div class="pli">🤝</div><h2>מה נעשה יחד?</h2><div class="sub">הפעילות תופיע כצעד הבא בשביל של {{KID_NAME}}. כמה דקות, בלי מסך — רוב הזמן {{KID_NAME}} מוביל.</div></div>';
  const g=h('div','popt togp');const go=k=>{T.addTog(k);ov.hidden=true;parentOn=false;sfx.yes(2);O.showMap();};
  const sp=h('button','pchip on','🎲 הפתעה');sp.onclick=()=>go(null);g.appendChild(sp);
  T.TOG.forEach(a=>{const b=h('button','pchip',a.e+' '+plain(a.n));b.onclick=()=>go(a.k);g.appendChild(b);});ov.firstChild.appendChild(g);
  const c=h('button','plink','ביטול');c.onclick=()=>{ov.hidden=true;parentOn=false;};ov.firstChild.appendChild(c);}
/* ======================= PARENT PANEL ======================= */
const BAR=(v,max,col)=>`<span class="pbar"><i style="width:${max?Math.min(100,v/max*100):0}%;background:${col||'#4fae4f'}"></i></span>`;
const fmtMin=sec=>{const m=Math.round(sec/60);return m<60?m+' דק׳':(m/60).toFixed(1)+' שע׳';};
function lastDays(n){const out=[];const d=new Date();for(let i=n-1;i>=0;i--){const x=new Date(d);x.setDate(d.getDate()-i);const k=x.getFullYear()+'-'+String(x.getMonth()+1).padStart(2,'0')+'-'+String(x.getDate()).padStart(2,'0');out.push([k,x]);}return out;}
/* #720 one skip section (the kid's skip setting + skipping a math world), and the rarely used ones (password and backup, reset and diamonds) sit last. #359: the main view is one day (what he did, live · the plan ahead · strong / weak); everything else is behind one "הגדרות ועוד" entry, in closed sections */
const MORE=[['time','⏱️ זמן משחק והגבלה'],['rem','⏰ תזכורת, הודעה ועצירה'],['tmpl','🗓️ התבנית לכל יום'],['know','🧭 מה {{KID_NAME}} כבר יודע'],['learn','🛤️ המסלול של {{KID_NAME}} — הבא בתור'],['full','📈 פירוט מלא'],['iss','⚠️ תקלות'],['voice','🔊 קול — בדיקה ובחירה'],['try','🎮 לשחק כהורה (ניסיון)'],['parts','🧩 להפעיל / לכבות חלקים'],['health','🥤 הפסקות וארוחות'],['read','📖 עזרה בקריאה'],['words','💬 מילים מהחיים של {{KID_NAME}}'],['skip','⏭️ דילוג {{KID_NAME|ל}}'],['perm','🎤 הרשאות'],['map','🗺️ מפת התוכן'],['set','🔑 סיסמה וגיבוי'],['back','🕘 שחזור שמירה קודמת'],['prog','↺ איפוס ויהלומים']];
/* #683: a few words from his own life (people, pet, favourite food), typed once by the parent. Private: they live only in set.words of the family save (never in page text, logs or the repo). Delete removes them here and in the family copy. */
const WORDS_N=5,WORDS_LEN=40;
/* #1000 the reading tasks ("read a sentence") use these words (read-bank2.js, T.ownWords); each word has a 🔊: the parent hears how the voice reads it and fixes the nikud by typing it in the field.
   Only that one word goes to the voice service, exactly as typed with its nikud (core fullSpell keep: the kid's questions send it the same way), and only when he taps 🔊
   (the owner's OK, #1000). The words are in input values only: page text goes into problem reports. */
window.TAL.ownWords=()=>{const w=RSET().words;return w&&typeof w==='object'?w:null;};
function wordsTab(box){const st=RSET(),w=st.words||{};
  const d=h('div','pdwords','<div class="pnote">אפשר למלא רק מה שרוצים. המילים נשמרות רק במידע המשפחתי הפרטי שלכם, ומופיעות במשימות הקריאה.</div><div class="pnote">לחצו על 🔊 כדי לשמוע איך המשחק יקרא את המילה. לא נשמע נכון? הוסיפו ניקוד (או ו/י) במילה, לחצו שוב על 🔊 ושמרו.</div>');box.appendChild(d);
  const clean=x=>String(x||'').replace(/\s+/g,' ').trim().slice(0,WORDS_LEN);
  const mk=(lbl,v)=>{const l=h('label','pdwl',`<span>${lbl}</span>`);const r=h('span','pdwr');const i=document.createElement('input');i.type='text';i.className='pgin';i.maxLength=WORDS_LEN;i.dir='rtl';i.autocomplete='off';i.value=v||'';i.setAttribute('aria-label',lbl);
    const b=h('button','pchip pdhear','🔊');b.type='button';b.setAttribute('aria-label','שמיעה');b.onclick=e=>{e.preventDefault();const t=clean(i.value);if(!t)return;try{O.hush&&O.hush();}catch(x){}O.say(t,'he',false,'',[t]);};/* [t]: sent as typed, with its nikud (also before 💾) */
    r.append(i,b);l.appendChild(r);d.appendChild(l);return i;};
  const nm=(w.n||[]).slice(0,WORDS_N),iN=nm.map(x=>mk('שם של אדם קרוב',x));if(nm.length<WORDS_N)iN.push(mk('שם של אדם קרוב',''));
  const iP=mk('חיית מחמד',w.p),iF=mk('אוכל אהוב',w.f);
  const row=h('div','popt');const sv=h('button','pchip on','💾 שמירה');
  sv.onclick=()=>{const n=iN.map(i=>clean(i.value)).filter(Boolean).slice(0,WORDS_N),p=clean(iP.value),f=clean(iF.value);const o={};if(n.length)o.n=n;if(p)o.p=p;if(f)o.f=f;
    if(Object.keys(o).length)st.words=o;else delete st.words;O.persist();sfx.yes(1);panel('words');};
  row.appendChild(sv);
  if(st.words){const x=h('button','pchip bad','🗑️ למחוק את כל המילים');let arm=0;x.onclick=()=>{if(Date.now()-arm>3000){arm=Date.now();x.textContent='בטוחים? לחצו שוב';x.classList.add('arm');return;}
    delete st.words;O.persist();try{O.famNow&&O.famNow();}catch(e){}sfx.yes(1);panel('words');};row.appendChild(x);}
  d.appendChild(row);}
const FN={back:backTab,map:box=>{if(T.contentMap)T.contentMap(box,sec,BAR);},full:fullTab,try:tryTab,tmpl:tmplTab,time:timeTab,iss:issues,
  rem:box=>{if(window.HEALTH)window.HEALTH.panel(box,sec,()=>panel('rem'),'today');},know:box=>{if(window.KNOW)window.KNOW.panel(box,sec,()=>panel('know'));},learn:box=>{if(window.LEARN)window.LEARN.parentPanel(box,sec,()=>panel('learn'));},
  health:box=>{if(window.HEALTH)window.HEALTH.panel(box,sec,()=>panel('health'),'set');},words:wordsTab,read:box=>{if(T.rdSettings)T.rdSettings(box,sec,()=>panel('read'));},skip:box=>{if(window.PDAY&&PDAY.skipSettings)PDAY.skipSettings(box,sec,()=>panel('skip'));worldSkip(box);},voice:voiceTab,perm:permTab,parts:partsTab,prog:progTab,set:setTab};
/* a section that would be empty is not listed (G8) */
const HAS={back:()=>!!(O.famReady&&O.famReady()),iss:()=>issList().length>0,perm:()=>!permNone(),rem:()=>!!window.HEALTH,know:()=>!!window.KNOW,learn:()=>!!window.LEARN};
const ALIAS={sum:'day',plan:'day','plan-t':'tmpl'};
let curTab='day',openSec=null;
/* on the website there is nothing to approve: no permissions section (G8: hide empty sections) */
const permNone=()=>!!window.__site&&!(window.claude&&window.claude.use);
const exitParent=()=>{parentOn=false;O.showMap();};
let lastTab=null;/* #2706 the same tab drawn again (a toggle tap) keeps the scroll place */
function panel(tab){if(O.isParentPlay)O.parentPlay(false);const dl=$('#dlg');if(dl&&!dl.hidden)dl.hidden=true;if(!parentOn)return login(()=>panel(tab));
  tab=ALIAS[tab]||tab;if(tab&&FN[tab]){openSec=tab;curTab='more';}else if(tab){curTab=tab==='more'?'more':'day';if(tab!=='more')openSec=null;}
  const sy=$('#screens').scrollTop,redo=tab&&tab===lastTab&&!$('#sPar').hidden;lastTab=tab;O.setScreen('sPar','valley',exitParent);O.hud('<div class="chip">לוח הורים</div>');const s=$('#sPar');s.innerHTML='';
  s.appendChild(h('div','whead',`<h1>${curTab==='more'?'הגדרות ועוד':'לוח הורים'}</h1>`));
  const body=h('div','pbody');s.appendChild(body);
  if(curTab==='day'&&O.famNeed&&O.famNeed()){/* #1614 this device is not connected to the family save */const fr=h('div','btnrow pdfam');fr.appendChild(h('div','dlnow','המכשיר הזה לא מחובר לשמירה המשפחתית'));const fb=h('button','pchip pdfambtn','לחבר את המכשיר');fb.onclick=()=>{location.href='/pair';};fr.appendChild(fb);body.appendChild(fr);}
  if(curTab==='day'){const v=h('div','pday');body.appendChild(v);if(window.PDAY)window.PDAY.view(v,{sec,nowTop});{const pic=window.BW&&window.BW.parentPic();if(pic)body.appendChild(pic);const shw=window.BW&&window.BW.parentShows&&window.BW.parentShows();if(shw)body.appendChild(shw);}
    const mr=h('div','btnrow');const mb=h('button','bigbtn plain sm pdmore','⚙️ <span>הגדרות ועוד</span>');mb.onclick=()=>{openSec=null;panel('more');};mr.appendChild(mb);body.appendChild(mr);}
  else{const bk=h('button','pchip pdback','→ חזרה ליום');bk.onclick=()=>panel('day');body.appendChild(bk);warns(body);
    {/* #3388 ONE switch: while it is on, the session is marked as an adult try-out in the play log (the tab only: it is off again when the tab closes); the save is not changed */const ar=h('div','btnrow');const ab=h('button','pchip','');ab.id='parAdult';const paint=()=>{const on=O.adultOn();ab.textContent=(on?'✓ ':'')+'אני מנסה את המשחק';ab.setAttribute('aria-pressed',on?'true':'false');ab.classList.toggle('on',on);};paint();ab.onclick=()=>{O.adultSet(!O.adultOn());paint();};ar.appendChild(ab);body.appendChild(ar);}
    MORE.filter(([id])=>!HAS[id]||HAS[id]()).forEach(([id,n])=>{const d=document.createElement('details');d.className='pdet';const sm=document.createElement('summary');sm.textContent=n;d.appendChild(sm);const inner=h('div','pdin');d.appendChild(inner);let done=false;
    const fill=()=>{if(done)return;done=true;FN[id](inner);};d.addEventListener('toggle',()=>{if(d.open){openSec=id;fill();}});if(openSec===id){d.open=true;fill();}body.appendChild(d);});}
  if(RSET().pwReset)body.appendChild(h('div','dlnow pwreset','הסיסמה אופסה: '+new Date(RSET().pwReset).toLocaleString('he-IL',{dateStyle:'short',timeStyle:'short'})));
  const out=h('div','btnrow');const bb=h('button','bigbtn plain sm',ICON.home+'<span>יציאה מלוח ההורים</span>');bb.onclick=exitParent;out.appendChild(bb);s.appendChild(out);window.__par=curTab;parLiveOn();
  if(openSec&&curTab==='more')setTimeout(()=>{const o=s.querySelector('details[open]');if(o&&tab===openSec&&!redo)o.scrollIntoView({block:'start'});else $('#screens').scrollTop=sy;},0);}
T.parentPanel=t=>{parentOn=true;panel(t);};
/* #352: the top line of the day: "playing now · N min (from HH:MM)" + stop, and (#359) "skip now", or "last played" */
let nowPull=0;
function nowTop(el){const DL=window.DAYLOG,PD=window.PDAY;el.innerHTML=DL?DL.nowLine():'';
  /* #612: the kid's device cannot upload (the server got its save failures): say so, instead of looking up to date */
  const st=O.famStale&&O.famStale();if(st){const d=new Date(st);el.appendChild(h('div','dlnow pdstale',`אין עדכון מהמשחק מאז ${String(d.getHours()).padStart(2,'0')}:${String(d.getMinutes()).padStart(2,'0')}`));}
  const left=T.limLeft();if(!DL||!DL.playing()||(left&&left.min<=0))return;
  const row=el.querySelector('.dlnow:not(.pdstale)')||el;const nw=(O.realSave.now||{}).id;
  /* #614: נשלח… → דולג ✓ (his device left the activity), or "המשחק לא קיבל עדיין" after 30 s; while it waits the panel pulls every 5 s, every 30 s once it says "לא קיבל עדיין" (#1430) */
  if(PD&&nw){const st=PD.nowState&&PD.nowState();
    if(st&&st.s!=='done'){const b=h('button','pchip pdskipwait',st.s==='late'?'⏭ המשחק לא קיבל עדיין · בטל':'⏭ נשלח… בטל');b.onclick=()=>{PD.undo(st.c.i);nowTop(el);};row.appendChild(b);
      clearTimeout(nowPull);nowPull=setTimeout(()=>{if(el.isConnected)parPull();},st.s==='late'?(window.__parPullLate||30000):(window.__parPull||5000));}
    else{if(st)row.appendChild(h('span','pchip pdskipped','דולג ✓'));if(!st||st.c.a!==nw){const b=h('button','pchip pdskipnow','⏭ דלג עכשיו');b.onclick=()=>{PD.send('now',nw);sfx.yes&&sfx.yes(1);nowTop(el);};row.appendChild(b);}}}
  const b=h('button','pchip bad',PAB.pause.now);b.onclick=()=>{stopNow();sfx.yes&&sfx.yes(1);nowTop(el);};row.appendChild(b);
  marksRow(row);}
/* #1080 watch-along marks: while he plays, three one-tap marks (bored / did not understand / loved it) from the parent's phone. A mark is ONE 'pmark' event in
   the private event log (D1 evlog): w = which, ks = the activity he is on, kt = when he last moved (his clock), t = the tap. Never written to the save (the kid's
   device reads the save and so can never show it), never to GitHub (#786). The panel only exists on the parent side, so the kid sees nothing. */
const MARKS=[['bored','😐','משעמם לו'],['lost','🤔','לא הבין'],['loved','😍','אהב']];
function marksRow(el){const box=h('div','pmarks');box.setAttribute('role','group');box.setAttribute('aria-label','לסמן את הרגע');
  MARKS.forEach(([w,ic,tx])=>{const b=h('button','pchip pmark',`${ic} ${tx}`);b.dataset.w=w;b.onclick=()=>{
    const nw=O.realSave.now||{};/* read at the tap: the panel may be up to 30 s old */O.track('pmark',{w,ks:String(nw.id||''),kt:+nw.t||0});O.evFlush('pmark');
    box.querySelectorAll('.pmok').forEach(x=>x.remove());box.appendChild(h('span','pmok',`נרשם ✓ ${ic} ${tx}`));};box.appendChild(b);});
  el.appendChild(box);}
/* while the parent panel is open: pull the family save every 30 s so the day view follows the kid live, also from another house;
   #612: and at once when the phone screen is opened again (a locked phone runs no timers) */
let parLive=0;
const parPull=()=>{O.parMark&&O.parMark();return Promise.resolve(O.famPull&&O.famPull()).then(()=>{if(!parentOn||$('#sPar').hidden)return;if(window.PDAY&&curTab==='day')window.PDAY.refresh();if(window.HEALTH&&window.HEALTH.remRefresh)window.HEALTH.remRefresh();if(curTab==='day'&&window.BW&&window.BW.parentPic){const pb=document.querySelector('#sPar .pbody'),op=pb&&pb.querySelector('.bwpic'),np=window.BW.parentPic();/* #4418: a synced show of another area adds or drops the picture without reopening the tab */if(pb){if(op)op.remove();if(np)pb.insertBefore(np,pb.querySelector('.bwshows')||pb.querySelector(':scope > .btnrow'));}}if(curTab==='day'&&window.BW&&window.BW.parentShows){const old=document.querySelector('#sPar .bwshows'),nw=window.BW.parentShows();if(old&&nw)old.replaceWith(nw);else if(old)old.remove();else if(nw){const pb=document.querySelector('#sPar .pbody'),pc=pb&&pb.querySelector('.bwpic');if(pc)pc.after(nw);else if(pb)pb.insertBefore(nw,pb.querySelector(':scope > .btnrow'));}}});};
T.parPull=parPull;/* #4418 test hook */
function parLiveOn(){if(parLive)return;parLive=setInterval(()=>{if(!parentOn||$('#sPar').hidden){clearInterval(parLive);parLive=0;return;}parPull();},window.__parPull||30000);}
document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='visible'&&parentOn&&!$('#sPar').hidden){parPull();parLiveOn();}});
const sec=(box,t,html)=>{const d=h('section','psec',`<h3>${t}</h3>`);if(html)d.insertAdjacentHTML('beforeend',html);box.appendChild(d);return d;};
/* --- summary --- */
/* problems in the last 14 days: one short line, details only on tap */
const ISS={voice:'🔊 הקול של Google לא ענה בזמן — הושמע קול גיבוי',sync:'☁️ השמירה לענן לא הצליחה',err:'🐞 תקלה במשחק',damaged:'💾 נמצאה שמירה פגומה (עותק שלה נשמר בצד)',store:'💾 השמירה במכשיר לא הצליחה כי הזיכרון מלא — ההתקדמות נשלחה לשמירה המשפחתית'};
const WHY={off:'(המכשיר לא היה מחובר לאינטרנט)',full:'(השרת לא קיבל שמירות באותו זמן — המשחק ניסה שוב אחר כך)',nokeep:'(לא היה מקום בדפדפן לשמור את העותק)'};/* #129: the real reason, 'no internet' only when offline */
const issList=()=>{const from=lastDays(14)[0][0];return (O.realSave.iss||[]).filter(x=>x.d>=from).sort((a,b)=>a.d<b.d?1:-1);};
function issues(box){const L=issList();box.appendChild(h('div','piss',`<div class="pnote">${L.length} תקלות בשבועיים האחרונים</div>`+L.map(x=>`<div class="prow"><span class="pn">${x.d.slice(8)}.${x.d.slice(5,7)} · ${ISS[x.k]||x.k}${WHY[x.m]?' '+WHY[x.m]:x.k==='damaged'||x.k==='store'||!x.m?'':` <small dir="ltr">${String(x.m).replace(/[<>&]/g,'')}</small>`}${x.r?' · 📨 נשלח דיווח לבדיקה':''}</span><span class="pc">×${x.n}</span></div>`).join('')));}
/* the two "not checked yet" notes stay at the top of the settings (#359: no longer on the day view) */
const VOICEWARN='🔊 עוד לא בדקתם את הקול של המשחק.';
function warns(box){permStates().then(st=>{if(st&&Object.values(st).some(v=>v==='prompt'||v==='denied')){const w=h('button','pwarn','⚠️ יש הרשאות שעוד לא אושרו (למשל מיקרופון). לחצו כאן כדי לאשר מראש, כדי {{KID_NAME|ש}} לא ייתקע באמצע.');w.onclick=()=>panel('perm');box.querySelector('.pdback').after(w);}});
  /* #1006 the 'voice not checked' warning tops the settings on the first visit only; after that it waits in the voice section (voiceTab) until the voice is approved */
  const vs=SET();if(!vs.voiceOk&&!vs.voiceWarned){vs.voiceWarned=1;O.persist();const w=h('button','pwarn',VOICEWARN+' לחצו כאן — לוקח דקה: שומעים דוגמה ואומרים אוקי.');w.onclick=()=>panel('voice');box.appendChild(w);}}
function fullTab(box){const s0=T.S(),sv=O.save;
  if(window.LEARN){const rl=window.LEARN.runwayLine();if(rl)box.appendChild(h('div','pnote',rl));}if(T.thinkSummary)T.thinkSummary(box,sec);
  const acc=sv.ans?Math.round((sv.ok|0)/sv.ans*100):0;const totT=Object.values(s0.time).reduce((a,v)=>a+(v|0),0);const talSt=Object.values(s0.tl).reduce((a,c)=>a+(c.s|0),0);
  sec(box,'במבט אחד',`<div class="ptiles">
    <div><b>${new Set([...(sv.days||[]),...Object.keys(s0.time).filter(k=>(s0.time[k]|0)>=60)]).size}</b><span>ימי משחק</span></div><div><b>${O.dayStreak()}</b><span>רצף ימים</span></div>
    <div><b>${acc}%</b><span>דיוק בחשבון (${sv.ans|0} שאלות)</span></div><div><b>${O.totalStars()}</b><span>כוכבים במסע</span></div>
    <div><b>${O.masteredCount()}/100</b><span>עובדות בלוח הכפל</span></div><div><b>${fmtMin(totT)}</b><span>זמן כולל</span></div>
    <div><b>${talSt}</b><span>כוכבים בעיר הכשרונות</span></div></div>`);
  const days=lastDays(14);const mx=Math.max(600,...days.map(([k])=>s0.time[k]|0));
  sec(box,'זמן משחק — 14 ימים אחרונים',`<div class="pchart">${days.map(([k,x])=>{const v=s0.time[k]|0;return `<div class="pcol" title="${k}: ${fmtMin(v)}"><span class="pv">${v?Math.round(v/60):''}</span><i style="height:${v/mx*100}%"></i><small>${'אבגדהוש'[x.getDay()]}</small></div>`;}).join('')}</div><div class="pnote">בדקות, היום מימין. נספר רק זמן פעיל.</div>`);
  if(T.thinkSkills)T.thinkSkills(box,sec,BAR);
  sec(box,'התקדמות בעולמות המסע',O.WORLDS.map(w=>{const got=w.levels.reduce((a,l)=>a+O.stars(l.id),0),max=w.levels.length*3;return `<div class="prow"><span class="pn">${w.name}${SET().offW[w.id]?' <small>(כבוי)</small>':''}</span>${BAR(got,max,w.color)}<span class="pc">${got}/${max}</span></div>`;}).join(''));
  const st=sv.st||{};const units=O.ALLU.filter(u=>!u.boss&&st[u.id]&&st[u.id].a>=4).map(u=>({u,r:st[u.id].o/st[u.id].a}));
  const weak=[...units].sort((a,b)=>a.r-b.r).slice(0,5),strong=[...units].sort((a,b)=>b.r-a.r).slice(0,3);
  sec(box,'נושאים בחשבון',units.length?`<div class="psub">צריך עוד תרגול:</div>${weak.map(x=>`<div class="prow"><span class="pn">${x.u.name} <small>(${x.u.w.name})</small></span>${BAR(x.r,1,x.r<.6?'#e4572e':x.r<.8?'#e9b949':'#4fae4f')}<span class="pc">${Math.round(x.r*100)}%</span></div>`).join('')}
    <div class="psub">הכי חזק:</div>${strong.map(x=>`<div class="prow"><span class="pn">${x.u.name}</span>${BAR(x.r,1)}<span class="pc">${Math.round(x.r*100)}%</span></div>`).join('')}<div class="pnote">אחוז = תשובות נכונות בניסיון ראשון ובלי רמז.</div>`:'<div class="pnote">עוד אין מספיק נתונים. יופיע אחרי כמה שלבים.</div>');
  sec(box,'עיר הכשרונות',BUILD.map(b=>{const got=b.acts.reduce((a,x)=>a+((s0.tl[x.id]||{}).s|0),0),max=b.acts.length*3,plays=b.acts.reduce((a,x)=>a+((s0.tl[x.id]||{}).n|0),0);const bs=T.bState(b);
    return `<div class="prow"><span class="pn">${b.name}${bs==='off'?' <small>(כבוי)</small>':bs!=='on'?' <small>(🔒 עוד לא נפתח)</small>':''}</span>${BAR(got,max,b.color)}<span class="pc">${got}/${max} · ${plays} פעמים</span></div>`;}).join('')+
    `<div class="pnote">הקלדה: ${Object.values(s0.typ.c||{}).filter(v=>v>=2).length}/${T.TYPE.COURSE.length} שלבי הקלדה · כתיבה: ${Object.keys(s0.wr||{}).length}/22 אותיות · קוד: ${Object.values(s0.code||{}).filter(v=>v>0).length}/15 שלבים · ציורים: ${s0.art.length}</div>`);
  const pr=prof();const md=s0.mood.slice(-14);const jarN=s0.jar.reduce((a,j)=>a+(j.i?j.i.length:0),0);
  sec(box,'{{KID_NAME}} — רגשות והעדפות',`${pr?`<div class="pnote">החבר: ${plain(O.PET().n)} · צבע: ${plain((P_COL.find(a=>a[0]===pr.col)||[])[1]||'')} · הכי כיף לו: ${plain((P_LOVE.find(a=>a[0]===pr.love)||[])[1]||'')}</div>`:''}
    ${md.length?`<div class="pmood">${md.map(m=>FACES[m.f]?`<span title="${m.d}">${FACES[m.f].s}<small>${m.d.slice(5).replace('-','/')}</small></span>`:'').join('')}</div>`:'<div class="pnote">עוד לא נרשמו רגשות.</div>'}<div class="pnote">בצנצנת התודה: ${jarN} דברים טובים.</div>`);}
/* --- the template for every day (the day view's "plan ahead" is in pday.js) --- */
function tmplTab(box){const st=SET();let plan=(st.plan&&st.plan.slice())||['math','any','any'];
  const ps=sec(box,'התבנית לכל יום',`<div class="pnote">מכאן נבנה השביל של כל יום חדש. לכל צעד: חשבון, פעילות לבחירת המשחק, בניין מסוים או פעילות מסוימת. כשיש תבנית, {{KID_NAME}} לא נשאל "מה בא לך היום?" — השביל נבנה ממנה. בסוף השביל מגיע סוף הסיפור של היום, ואז זמן חופשי.</div>`);
  const rows=h('div','');ps.appendChild(rows);
  const opts=[['math','🧮 חשבון'],['any','🎲 לבחירת המשחק'],...BUILD.filter(b=>!st.hide[b.id]).map(b=>[b.id,'🏠 '+plain(b.name)+' (פעילות כלשהי)']),...BUILD.filter(b=>!st.hide[b.id]).flatMap(b=>b.acts.filter(a=>!st.offA[a.id]).map(a=>['act:'+a.id,'· '+plain(b.name)+' — '+plain(a.name)]))];
  const draw=()=>{rows.innerHTML='';plan.forEach((v,i)=>{const r=h('div','popt plrow',`<span>צעד ${i+1}:</span>`);const sel=document.createElement('select');sel.className='psel';sel.setAttribute('aria-label','צעד '+(i+1));
      opts.forEach(([k,n])=>{const o=document.createElement('option');o.value=k;o.textContent=n;if(k===v)o.selected=true;sel.appendChild(o);});sel.onchange=()=>{plan[i]=sel.value;};r.appendChild(sel);
      const up=h('button','pchip','▲');up.disabled=i===0;up.onclick=()=>{[plan[i-1],plan[i]]=[plan[i],plan[i-1]];draw();};const rm=h('button','pchip','✕');rm.disabled=plan.length<2;rm.onclick=()=>{plan.splice(i,1);draw();};r.append(up,rm);rows.appendChild(r);});
    if(plan.length<5){const add=h('button','pchip','+ הוספת צעד');add.onclick=()=>{plan.push('any');draw();};rows.appendChild(add);}};draw();
  const row=h('div','btnrow');const sv=h('button','bigbtn sm','<span>שמירת התבנית</span>');sv.onclick=()=>{st.plan=plan.slice();const dd=T.S().daily;let now=false;if(!dd||!dd.done.some(Boolean)){delete T.S().daily;now=true;}O.persist();sfx.yes(1);O.floatText(sv,now?'נשמר — כבר מהיום':'נשמר — יתחיל ממחר');T.stay(sv,()=>panel('tmpl'),900);};
  const df=h('button','bigbtn plain sm','<span>חזרה לברירת מחדל</span>');df.onclick=()=>{delete st.plan;O.persist();panel('tmpl');};row.append(df,sv);ps.appendChild(row);}
/* --- try it yourself (parent sandbox) --- */
function enterTry(fresh){parentOn=false;O.parentPlay(true,fresh);}
function tryIt(id){enterTry();if(id==='math'){O.showJourney();return;}const a=ACT[id];if(a)a.run(O.showMap);else O.showMap();}
T.tryIt=tryIt;
/* two buttons (G8): play as the parent user, or start that parent user over (fresh: all open, 500 gems) */
function tryTab(box){const ts=sec(box,'משתמש הורה',`<div class="pnote">משתמש נפרד: הכל פתוח. ההתקדמות של {{KID_NAME}} לא מושפעת.</div>`);
  const r=h('div','btnrow');const go=h('button','bigbtn','🎮 <span>לשחק כהורה</span>');go.onclick=()=>{enterTry();O.showMap();};
  const rs=h('button','bigbtn plain sm','↺ <span>להתחיל מחדש</span>');rs.onclick=()=>{try{localStorage.removeItem('oren4-v1-parent');}catch(e){}enterTry(true);O.showMap();};r.append(go,rs);ts.appendChild(r);}
(()=>{const bar=h('div','pbar2',`<span class="pbt">👤 מצב הורה — ניסיון. {{KID_NAME}} לא מושפע.</span>`);bar.hidden=true;
  const sk=h('button','pchip','⏭ דלג / סיים');sk.onclick=()=>{$('#ov').hidden=true;if(O.skipLevel())return toast('דילגת על השלב ✓');if(!$('#sTal').hidden){const l=T.S().last;if(l&&ACT[l.id]){T.record(l.id,3);toast('סומן כהושלם ✓');}if(O.backTo)O.backTo();else $('#btnBack').click();}else $('#btnBack').click();};
  const hm=h('button','pchip','🏠 בית');hm.onclick=()=>O.showMap();const ex=h('button','pchip on','🚪 חזרה ללוח ההורים');ex.onclick=()=>{O.parentPlay(false);parentOn=true;panel('try');};
  bar.append(sk,hm,ex);document.body.appendChild(bar);O.on('mode',on=>{bar.hidden=!on;});})();
/* --- screen time ---
   lim = {daily (min, every day), bed, nofin (1 = do not let him finish the current activity), bedOff, today:{d, min | n | none}}  — today's preset/grant, back to daily tomorrow.
   A count limit (n) = activities completed today. Settings are newer-wins in the family save (setT), so a grant from the parent's phone reaches the kid's device on the next pull. */
setTimeout(()=>{SET();if(O.settleSet)O.settleSet();},0);
const LIM=()=>{const st=SET();st.lim=st.lim||{daily:0,bed:0,today:null};return st.lim;};
const usedMin=()=>Math.floor(((T.S().time||{})[O.today()]|0)/60);
const doneN=()=>(T.S().cnt||{})[O.today()]|0;
O.on('tlDone',()=>{tEnd=Date.now();cntUp();});O.on('levelDone',()=>{tEnd=Date.now();cntUp();});
function cntUp(){if(O.isParentPlay)return;const s=T.S();s.cnt=s.cnt||{};const d=O.today();s.cnt[d]=(s.cnt[d]|0)+1;const ks=Object.keys(s.cnt).sort();ks.slice(0,Math.max(0,ks.length-30)).forEach(k=>delete s.cnt[k]);}
const todayL=()=>{const l=LIM();return l.today&&l.today.d===O.today()?l.today:null;};
/* today's limit: {min} or {n} or null */
function limNow(){const t=todayL(),l=LIM();if(t){if(t.none)return null;if(t.min!=null)return {min:effMin(t)};}return l.daily?{min:l.daily|0}:null;}
/* #361: a grant ("he has X more", "+15") keeps what the giving device knew he had played (u) and what it gave (add, at).
   A phone whose copy of his play time is behind (his saves failed) would otherwise end his time early. The device he plays on
   notes what IT had played when the grant first reached it (save.tg[at], synced, max), and both devices count X from there.
   The giving device notes nothing (its count is u); it remembers its own grants on this device only. */
const GAVE='oren4-gave',gave=()=>{try{return JSON.parse(localStorage.getItem(GAVE))||[];}catch(e){return [];}};
function effMin(t){if(t.add==null||!t.at)return t.min|0;const s=T.S(),g=s.tg=s.tg||{},sp=$('#sPar');
  if(g[t.at]==null&&!parentOn&&!O.isParentPlay&&(!sp||sp.hidden)&&!gave().includes(t.at)&&(!O.kidDev||O.kidDev())){g[t.at]=usedMin();const ks=Object.keys(g).sort();ks.slice(0,Math.max(0,ks.length-10)).forEach(k=>delete g[k]);O.persist();}
  return (t.min|0)+Math.max(0,(g[t.at]!=null?g[t.at]|0:t.u|0)-(t.u|0));}
/* a grant of v minutes counted from u played minutes */
function giveT(u,v){const at=Date.now();try{localStorage.setItem(GAVE,JSON.stringify(gave().concat(at).slice(-10)));}catch(e){}return {d:O.today(),min:u+v,add:v,u,at};}
function limitToday(){const x=limNow();return x&&x.min?x.min:0;}
/* what is left: {min:m}, or null without a limit */
T.limLeft=()=>{const x=limNow();if(!x)return null;return {min:Math.max(0,x.min-usedMin())};};
T.timeLeft=()=>{const x=T.limLeft();return x&&x.min!=null?x.min:null;};
/* more minutes for today, on top of what is left */
const pnow=()=>{O.persist();O.famNow&&O.famNow();};
/* "he has 0 more minutes" (#132): his device shows the gentle stop screen on its next sync */
/* #2397 the panel buttons read their text from the parent-action catalog (parent_actions.json panel_actions.*.buttons) */
const PAB=/*PA_PANEL*/{};
function stopNow(){LIM().today={d:O.today(),min:usedMin()};limLog('stop',0);pnow();}
/* #1927 play log: the limit was changed (w: daily, grant, none, stop, reset; min: the minutes, 0 without), numbers only */
function limLog(w,min){O.track&&O.track('limset',{w,min:min|0});}
function grant(v){const l=LIM(),x=limNow();const base=x&&x.min&&x.min>usedMin()?x.min:usedMin();l.today=giveT(base,v);limLog('grant',v);pnow();}
const pdOpen={};/* which "more" sections stay open when the panel redraws */
T.keepOpen=(d,key)=>{if(key in pdOpen)d.open=pdOpen[key];d.addEventListener('toggle',()=>{pdOpen[key]=d.open;});return d;};/* a details keeps its open/closed state when the panel redraws (#1528) */
const pdet=(box,key,title)=>{const d=document.createElement('details');d.className='pdet';d.innerHTML=`<summary>${title}</summary>`;const inner=h('div','pdin');d.appendChild(inner);if(pdOpen[key])d.open=true;d.addEventListener('toggle',()=>{pdOpen[key]=d.open;});box.appendChild(d);return inner;};
function timeTab(box){const l=LIM(),x=limNow(),left=T.limLeft(),t=todayL();
  const lt=!x?'ללא הגבלה':x.min+' דק׳';const ll=!left?'':left.min+' דק׳';
  /* one status line, two big buttons, the rest folded */
  const ts=sec(box,'⏱️ היום',`<div class="pstat">שוחקו ${usedMin()} דק׳ · ${doneN()} משימות · הגבלה: ${lt}${t?' (רק היום)':''}${ll?` · נשאר: ${ll}`:''}</div>`);
  const mk=(row,n,fn,on)=>{const b=h('button','pchip big'+(on?' on':''),n);b.onclick=()=>{fn();sfx.yes&&sfx.yes(1);panel('time');};row.appendChild(b);return b;};
  /* #658: "he has N more minutes" with ANY N (1-60): big − / + , the last N is remembered, default 5 */
  const GM='oren4-gmin';let gm=5;try{gm=Math.min(60,Math.max(1,parseInt(localStorage.getItem(GM),10)||5));}catch(e){}
  const g=h('div','pbig');const stp=h('div','pstep');const mn=h('button','pchip big','−'),pl=h('button','pchip big','+'),nv=h('span','pnum','');
  const go=h('button','bigbtn sm','<span></span>');
  const shw=()=>{nv.textContent=gm+' דק׳';go.firstChild.textContent='יש לו עוד '+gm+' דק׳';try{localStorage.setItem(GM,gm);}catch(e){}};
  mn.setAttribute('aria-label','פחות');pl.setAttribute('aria-label','יותר');
  mn.onclick=()=>{gm=Math.max(1,gm-1);shw();};pl.onclick=()=>{gm=Math.min(60,gm+1);shw();};
  go.onclick=()=>{l.today=giveT(usedMin(),gm);limLog('grant',gm);pnow();sfx.yes&&sfx.yes(1);panel('time');};
  stp.append(pl,nv,mn);/* RTL: "+" first = on the right, where the eye starts */g.append(stp,go);shw();ts.appendChild(g);
  const more=pdet(ts,'tmore','עוד אפשרויות');
  const pr=h('div','popt');
  mk(pr,'ללא הגבלה',()=>{l.today={d:O.today(),none:1};limLog('none',0);pnow();},t&&t.none);if(t)mk(pr,'↺ כמו כל יום',()=>{l.today=null;limLog('reset',0);pnow();});
  mk(pr,PAB.pause.end,stopNow).classList.add('bad');more.appendChild(pr);
  const ds=sec(pdet(box,'tdaily','🗓️ הגבלה קבועה לכל יום'),'הגבלה קבועה לכל יום','<div class="pnote">נספר רק זמן פעיל. {{KID_NAME}} רואה למעלה כמה נשאר. בסוף הזמן — מסך "נתראה מחר"; אם {{KID_NAME}} באמצע פעילות, הוא מסיים אותה (עד 5 דקות). שינוי מהטלפון שלכם מגיע למכשיר של {{KID_NAME}} תוך כדקה.</div>');
  const dr=h('div','popt','<span>דקות ביום:</span>');[[0,'ללא'],[20,'20'],[30,'30'],[45,'45'],[60,'60'],[90,'90']].forEach(([v,n])=>{const b=h('button','pchip'+((l.daily|0)===v?' on':''),n);b.onclick=()=>{l.daily=v;limLog('daily',v);O.persist();panel('time');};dr.appendChild(b);});ds.appendChild(dr);
  const br=h('div','popt','<span>לא לשחק אחרי:</span>');[[0,'ללא'],[18,'18:00'],[19,'19:00'],[20,'20:00'],[21,'21:00']].forEach(([v,n])=>{const b=h('button','pchip'+((l.bed|0)===v?' on':''),n);b.onclick=()=>{l.bed=v;limLog('bed',v);O.persist();panel('time');};br.appendChild(b);});ds.appendChild(br);
  /* #6565 a switch ends in the opposite of what it SHOWED, not of the value a sync may have brought since */
  const fr=h('div','popt','<span>בסוף הזמן:</span>');const fin=!l.nofin;const fb=h('button','pchip'+(fin?' on':''),'לסיים את מה שהתחיל');fb.onclick=()=>{if(fin)l.nofin=1;else delete l.nofin;O.persist();panel('time');};fr.appendChild(fb);ds.appendChild(fr);
  const sr=h('div','popt','<span>כשהמשימות נגמרות:</span>');const stop=!!l.stopDone;const sb=h('button','pchip'+(stop?' on':''),'לעצור אותו כשסיים את משימות היום');sb.onclick=()=>{if(stop)delete l.stopDone;else l.stopDone=1;limLog('stopdone',stop?0:1);pnow();panel('time');};sr.appendChild(sb);ds.appendChild(sr);}
/* enforcement on the kid side */
let warned={},lockEl=null,lockKind='',lockK='',lockT=0,lockSig='',tEnd=0,grace=0,graceEl=null,lastPull=0;
const unlockMsg='אַבָּא אוֹ אִמָּא נָתְנוּ לְךָ עוֹד זְמַן! 🎉';
const amb3247=()=>{try{window.__oren4&&window.__oren4.ambSync();}catch(e){}};
function unlock(happy,why){if(lockEl){O.track&&O.track('tuend',{kind:lockK,why:why||'sync',ms:Date.now()-lockT});/* #1927 the time-up screen closed: how it was left (parent = he gave time, sync = the limit changed elsewhere) and how long it was up */lockEl.remove();lockEl=null;}document.body.classList.remove('tlocked');amb3247();if(happy){const pr=T.S().prof||{};const c=h('div','tlock tyay',`<div class="card"><div class="callp bob">${T.friend()}</div><h2>${unlockMsg}</h2></div>`);document.body.appendChild(c);sfx.win();O.rain&&O.rain();O.say(T.spk(unlockMsg));setTimeout(()=>c.remove(),3500);c.onclick=()=>c.remove();}if((O.save.snd|0)>=2)O.musicStart();}
function timeUp(kind){if(lockEl&&lockEl.isConnected)return;endGrace();/* #838 play log: today's time is over (kind: bed, done, time), once per showing */O.track&&O.track('timeup',{kind});O.emit&&O.emit('timeup',kind);lockK=kind;lockT=Date.now();lockSig=JSON.stringify(LIM());/* #4025 tuend 'auto' = the screen ended by itself (new day, bedtime over), 'sync' = the limit itself changed */O.hush&&O.hush();O.musicStop();const n=doneN();lockKind=kind;const pr=T.S().prof||{};
  const head=kind==='bed'?'זְמַן לָנוּחַ':kind==='ask'?'עָשִׂיתָ הַרְבֵּה הַיּוֹם!':kind==='done'?'סִיַּמְתָּ אֶת הַמְּשִׂימוֹת שֶׁל הַיּוֹם!':'הַזְּמַן שֶׁל הַיּוֹם הִסְתַּיֵּם, עָשִׂיתָ הַרְבֵּה!';
  lockEl=h('div','tlock',`<div class="card"><div class="callp bob">${T.friend()}</div><h2>${head}</h2><div class="sub">כָּל הַכָּבוֹד הַיּוֹם, {{KID_NAME_NIKUD}}!${n?` סִיַּמְתָּ ${n===1?'מְשִׂימָה אַחַת':`${n} מְשִׂימוֹת`}.`:''}<br>הַמֹּחַ וְהַגּוּף צְרִיכִים גַּם לָנוּחַ וּלְשַׂחֵק בַּחוּץ.<br>הַכֹּל שָׁמוּר. נִתְרָאֶה מָחָר 👋</div></div>`);
  const row=h('div','btnrow');const pb=h('button','bigbtn plain sm tpb','🔒 <span>להורים</span>');/* #8: a small parent button, not a kid button */pb.onclick=()=>login(()=>{const ov=$('#ov');ov.hidden=false;ov.innerHTML=kind==='done'||kind==='ask'?'<div class="card"><h2>להמשיך לשחק היום?</h2></div>':'<div class="card"><h2>כמה להוסיף להיום?</h2></div>';const r=h('div','btnrow');
      const give=f=>{f();if(kind==='bed')LIM().bedOff=O.today();if(kind==='done')LIM().doneOff=O.today();pnow();ov.hidden=true;parentOn=false;unlock(false,'parent');};
      if(kind==='done'||kind==='ask'){const b=h('button','bigbtn sm','<span>להמשיך לשחק היום</span>');b.onclick=()=>give(()=>{});r.appendChild(b);}
      else[[10,PAB.limits.g10],[20,PAB.limits.g20],[30,PAB.limits.g30]].forEach(([v,n2])=>{const b=h('button','bigbtn sm','<span>'+n2+'</span>');b.onclick=()=>give(()=>grant(v));r.appendChild(b);});
      const c=h('button','bigbtn plain sm','<span>ביטול</span>');c.onclick=()=>{ov.hidden=true;parentOn=false;};r.appendChild(c);ov.firstChild.appendChild(r);});
  row.appendChild(pb);lockEl.firstChild.appendChild(row);document.body.appendChild(lockEl);document.body.classList.add('tlocked');amb3247();O.say(T.spk(head+' כָּל הַכָּבוֹד הַיּוֹם, {{KID_NAME_NIKUD}}! נִתְרָאֶה מָחָר.'));}
/* "finish what you started": a gentle banner, then the lock when the activity ends (at most 5 minutes) */
const inAct=()=>!$('#sPlay').hidden||(!$('#sTal').hidden&&!!(T.health&&T.health.current()));
function endGrace(){grace=0;if(graceEl){graceEl.remove();graceEl=null;}}
O.on('screen',()=>{if(grace&&!lockEl)graceDone=1;});let graceDone=0;
const bedNow=()=>{const l=LIM();return l.bed&&new Date().getHours()>=l.bed&&l.bedOff!==O.today();};
const kidSide=()=>!(parentOn||O.isParentPlay||$('#hud').hidden||!$('#sPar').hidden);
/* the parent's switch: stop him when the day's tasks are all done (default OFF) */
const doneStop=()=>{const l=LIM();if(!l.stopDone||l.doneOff===O.today())return false;const d=T.S().daily;return !!(d&&d.d===O.today()&&d.t.length&&d.done.every(x=>x));};
/* #1727 the parent's "stop him when the day's tasks are done" no longer locks by itself: the game asks the parent once a day (T.askStop is the answer "לנעול") */
let askedDone='';
T.askStop=()=>timeUp('ask');
function limCheck(){const left=T.limLeft(),bed=bedNow();const timeOver=!!(left&&left.min<=0);const byTasks0=!bed&&!timeOver&&doneStop();
  if(byTasks0&&askedDone!==O.today()&&kidSide()&&window.HEALTH&&HEALTH.lockAsk){const n=doneN(),r='סיים '+(n===1?'משימה אחת':n+' משימות');if(HEALTH.lockAsk(r)||HEALTH.lq().some(x=>x.d===O.today()&&x.x===r))askedDone=O.today();}
  const byTasks=false;const over=bed||timeOver;pill(left);
  if(lockEl&&lockEl.isConnected){if(lockKind==='ask')return;if(!over){const k=lockKind;lockKind='';unlock(k!=='bed'||!bedNow(),JSON.stringify(LIM())===lockSig?'auto':'sync');}return;}
  if(!over){endGrace();graceDone=0;if(left&&kidSide())warn(left);return;}/* #1452 the spoken reminders are for the child side only, never a parent screen */
  if(!kidSide())return;
  if(bed){if($('#sPlay').hidden)timeUp('bed');return;}
  const ovOpen=!$('#ov').hidden||!$('#dlg').hidden;
  if(!grace){if(!LIM().nofin&&(inAct()||ovOpen)&&!(byTasks&&!ovOpen)){grace=Date.now();graceDone=0;tEnd0=tEnd;pill(left);
      if(!byTasks&&inAct()){graceEl=h('div','tgrace','⏳ זֶה הַתַּרְגִּיל הָאַחֲרוֹן, אַחֲרָיו נִפָּרֵד');document.body.appendChild(graceEl);O.say(T.spk('זֶה הַתַּרְגִּיל הָאַחֲרוֹן, אַחֲרָיו נִפָּרֵד'));}return;}
    timeUp(byTasks?'done':'time');return;}
  if(Date.now()-grace>5*60000||((tEnd>tEnd0||graceDone||!inAct())&&!ovOpen))timeUp(byTasks?'done':'time');}
let tEnd0=0;
/* spoken, calm (#361): every 10 minutes what is left (as words), a heads-up at 5 and at 1; said at a safe point:
   right away outside an activity, else after his next answer (or when the activity ends), never in the middle of a question */
const HEADS={5:'עוֹד חָמֵשׁ דַּקּוֹת נִגְמֹר. בּוֹא נְסַיֵּם אֶת מָה שֶׁהִתְחַלְנוּ.',1:'עוֹד דַּקָּה אַחַת נִגְמֹר. בּוֹא נְסַיֵּם אֶת מָה שֶׁהִתְחַלְנוּ.'};
let tlPend='';
const inQ=()=>inAct()||!$('#sTal').hidden;
function tlSay(t){if(inQ())tlPend=t;else{tlPend='';O.say(T.spk(t));}}
const tlSafe=()=>{if(!tlPend||lockEl)return;const t=tlPend;tlPend='';O.say(T.spk(t));};
O.on('ans',tlSafe);O.on('tq',tlSafe);O.on('screen',()=>setTimeout(()=>{if(tlPend&&!inQ())tlSafe();},0));
function warn(left){const d=O.today(),m=left.min;const once=(k,f)=>{if(warned[d+k])return;warned[d+k]=1;f();};
  if(m>=4&&m<=5)once('h5',()=>tlSay(HEADS[5]));else if(m===1)once('h1',()=>tlSay(HEADS[1]));
  else if(m>=10&&m<=90&&m%10===0)once('l'+m,()=>tlSay(`נִשְׁאֲרוּ לָנוּ עוֹד ${window.__num.words(m,false,true,true)} דַּקּוֹת`));}
/* what is left, small, in the top bar on every screen */
let pillEl=null;
function pillText(left){return left.min<=0?'⏱️ 0':left.min===1?'⏱️ דַּקָּה אַחַת':`⏱️ ${left.min} דַּקּוֹת`;}
function pillSay(left){return left.min===1?'נִשְׁאֲרָה לְךָ דַּקָּה אַחַת':`נִשְׁאֲרוּ לְךָ ${left.min} דַּקּוֹת`;}
function pill(left){const hud=$('#hud');if(!hud)return;if(!pillEl){pillEl=h('button','tpill','');pillEl.onclick=()=>{const l2=T.limLeft();if(l2){sfx.pop(1);O.say(T.spk(pillSay(l2)));}};const g=$('#gemc');if(g)g.before(pillEl);else hud.appendChild(pillEl);}
  const show=left&&(left.min>0||grace)&&!O.isParentPlay&&$('#sPar').hidden;pillEl.hidden=!show;document.body.classList.toggle('haspill',!!show);if(!show)return;const tx=pillText(left);if(pillEl.textContent!==tx)pillEl.textContent=tx;pillEl.classList.toggle('low',left.min<=5);}
O.on('screen',()=>setTimeout(()=>pill(T.limLeft()),0));O.on('synced',()=>limCheck());
setInterval(()=>{if(O.paResumeNow)O.paResumeNow();/* #2840 a timed pause that is over ends here, on the kid's device */limCheck();const left=T.limLeft();/* a limit is active or locked: look for the parent's change often (#45) */
  if(O.family&&(lockEl||left)&&Date.now()-lastPull>(window.__pullGap!=null?window.__pullGap:lockEl?5000:20000)){lastPull=Date.now();O.famPull&&O.famPull();}},2000);
T.limCheck=limCheck;
/* --- voice --- *//* --- voice --- */
const SAMPLE='שָׁלוֹם {{KID_NAME_NIKUD}}! הַיּוֹם נִלְמַד יַחַד. הֶחָתוּל יָשֵׁן עַל הַכִּיסֵּא. כַּמָּה זֶה שָׁלוֹשׁ וְעוֹד אַרְבַּע? נָכוֹן, שֶׁבַע!';
/* one fixed game voice (Google Kore at 0.9, chosen by the parents); no voice options */
function voiceTab(box){const st=SET();const g=(window.__gv||{}).ok;
  if(!st.voiceOk)box.appendChild(h('div','pwarn pvwarn',VOICEWARN+' שומעים דוגמה ואומרים אוקי.'));/* #1006 the warning lives here until the voice is approved */
  const vc=sec(box,'בדיקת קול — דקה אחת',`<div class="vnow">${g?'קול: <b>Kore</b> — אותו קול בכל המכשירים':'קול: <b>הקול של המכשיר</b> (באתר המשחק: Kore — אותו קול בכל המכשירים)'}${st.voiceOk?' · <span class="pst ok">אושר ✓</span>':''}</div><div class="vsample">${SAMPLE}</div>`);
  const r=h('div','btnrow');const pl=h('button','bigbtn','▶ <span>השמיעו דוגמה</span>');pl.onclick=()=>O.say(SAMPLE);
  const okb=h('button','bigbtn sm','👍 <span>אוקי, הקול טוב</span>');okb.onclick=()=>{st.voiceOk={t:Date.now()};O.persist();sfx.win();panel('voice');};
  r.append(pl,okb);vc.appendChild(r);/* auto-read moved to "📖 עזרה בקריאה" (#613) */const sw=navigator.serviceWorker;
  if(g&&sw&&sw.controller){
   const dl=h('button','bigbtn plain sm','⬇️ <span>הורדת כל הקולות למכשיר הזה (כ-15MB)</span>');
   dl.onclick=()=>{
    dl.disabled=true;
    sw.onmessage=e=>{
     const d=e.data||{};if(d.type!=='prefetch')return;
     if(d.error){dl.disabled=false;dl.lastChild.textContent='ההורדה נכשלה, נסו שוב';return;}
     /* #6576 only the final message carries over */
     if(d.over==null){dl.lastChild.textContent='מוריד… נשארו '+d.left;return;}
     dl.lastChild.textContent=(d.over||d.fail?'':'✓ ')+d.ok+' קולות שמורים במכשיר'
      +(d.over?', '+d.over+' לא נכנסו':'')+(d.fail?', '+d.fail+' לא ירדו':'');
     if(d.fail)dl.disabled=false;
    };
    sw.controller.postMessage({type:'prefetch',k:(window.__gv&&window.__gv.ver)|0});
   };
   vc.appendChild(dl);
  }
  /* #1074 "bad voice": the last clip that played is shown word by word; the parent taps the word or words that sound wrong and only those are marked
     (the same marks the /api/tts/listen round sends; voicecheck then offers spellings and makes the clip again) */
  {const bad=h('button','bigbtn plain sm','👎 <span>הקול האחרון לא נשמע טוב</span>');bad.onclick=()=>{const c=(window.__clip||{}).last;
    const box2=vc.querySelector('.vbad')||vc.appendChild(h('div','vbad'));box2.innerHTML='';
    if(!c){box2.appendChild(h('div','pnote','עוד לא הושמע קול במכשיר הזה. מקישים על ▶ ואז חוזרים לכאן.'));return;}
    box2.appendChild(h('div','pnote','מה לא נשמע טוב? מקישים על המילה (או המילים):'));const picked=new Set(),line=h('div','vsample');
    c.t.split(/([\u0590-\u05FFA-Za-z]+)/).forEach(x=>{if(/^[\u0590-\u05FFA-Za-z]+$/.test(x)){const w=h('button','pchip vword',x);w.onclick=()=>{picked.has(x)?picked.delete(x):picked.add(x);w.classList.toggle('on');};line.appendChild(w);}else if(x)line.appendChild(document.createTextNode(x));});
    box2.appendChild(line);const send=h('button','bigbtn sm','✓ <span>שליחה</span>'),fail=h('div','pnote','לא הצלחנו לשלוח. אפשר לנסות שוב.');fail.hidden=true;/* #6117 the form stays when sending fails */
    /* #1000 the parent's own words are shown here as they are, and become ▫ only in what is sent */
    send.onclick=()=>{const sc=x=>O.ownScrub?O.ownScrub(x):x;const m=[{t:sc(c.t),v:c.v,r:c.r,ok:false,w:[...picked].map(sc)}];send.disabled=true;fail.hidden=true;
      fetch('/api/tts/listen/marks',{method:'POST',body:JSON.stringify(m),keepalive:true}).then(r=>{if(!r.ok)throw r.status;box2.innerHTML='';box2.appendChild(h('div','pnote','נשלח, תודה. הקול יתוקן בבדיקה הבאה, ואת האיות הנכון בוחרים בדף ההאזנה.'));}).catch(e=>{send.disabled=false;fail.innerHTML=e===401?'כדי לשלוח מהמכשיר הזה, פותחים בו פעם אחת את <a href="/api/tts/listen" target="_blank" rel="noopener">דף ההאזנה</a> עם מפתח ההורים.':'לא הצלחנו לשלוח. אפשר לנסות שוב.';/* #6419 the link: that page says how to add the key */fail.hidden=false;});};
    box2.append(send,fail);};
  vc.appendChild(h('div','btnrow')).appendChild(bad);}
  /* the explanations wait behind "עזרה" (G8) */
  const help=document.createElement('details');help.className='pdet';help.innerHTML='<summary>❓ עזרה</summary>';const hin=h('div','pdin');help.appendChild(hin);T.keepOpen(help,'vhelp');vc.appendChild(help);
  hin.appendChild(h('div','pnote','לחצו ▶ ושמעו דוגמה. אם הקול נשמע טוב — "אוקי, הקול טוב" וסיימתם.'));if(g)return;
  sec(hin,'איך מקבלים קול עברי טוב יותר — בחינם',`<div class="pnote">• <b>במחשב Windows עם Edge:</b> יש קולות עבריים טבעיים מובנים (Hila / Avri). פשוט פותחים את המשחק ב-Edge.<br>• <b>Windows בלי חיבור:</b> הגדרות ← זמן ושפה ← דיבור ← הוספת קולות ← עברית.<br>• <b>טלפון Android:</b> הגדרות ← נגישות ← המרת טקסט לדיבור ← מנוע Google ← להתקין עברית.<br>• <b>אייפון/אייפד:</b> הגדרות ← נגישות ← תוכן מוקרא ← קולות ← עברית ← להוריד את Carmit (משופר).</div>`);
}
/* --- permissions --- */
async function permTab(box){const d=sec(box,'הרשאות','<div class="pnote">בודק…</div>');const P=await getPerm();
  if(!P&&!window.claude){d.innerHTML='<h3>הרשאות</h3><div class="pnote">✓ באתר הזה לא צריך הרשאות מיוחדות. (קריאה בקול עם מיקרופון זמינה רק בגרסה שבתוך Claude.)</div>';return;}
  if(!P){d.innerHTML='<h3>הרשאות</h3><div class="pnote">בתצוגה הזו אי אפשר לבקש הרשאות מראש. אם תידרש הרשאה (למשל מיקרופון), {{KID_NAME}} יתבקש לקרוא לכם, ואז תאשרו בחלון שייפתח.</div>';return;}
  let st={};try{st=await P.state();}catch(e){}
  const names=[...new Set(['dictation',...Object.keys(st)])];
  d.innerHTML=`<h3>הרשאות</h3><div class="pnote">כדאי לאשר כאן הכל מראש, כדי {{KID_NAME|ש}} לא יקבל חלון אישור באמצע משחק. אם משהו נחסם, המשחק יבקש {{KID_NAME|מ}} לקרוא לכם.</div>`+
    names.map(n=>{const v=st[n]||'unavailable';const [lbl,cls]=PST[v]||[v,'na'];return `<div class="prow"><span class="pn">${PNAME[n]||n}</span><span class="pst ${cls}">${lbl}</span></div>`;}).join('');
  const row=h('div','btnrow');const all=h('button','bigbtn sm','✅ <span>אפשרו את כל ההרשאות</span>');all.onclick=async()=>{all.disabled=true;try{await P.request();}catch(e){}panel('perm');};row.appendChild(all);
  if(Object.values(st).includes('denied')){const mg=h('button','bigbtn plain sm','⚙️ <span>פתיחת הגדרות הרשאות</span>');mg.onclick=async()=>{try{await P.manage();}catch(e){O.floatText(mg,'פתחו את תפריט ההרשאות של הדף');}panel('perm');};row.appendChild(mg);}
  d.appendChild(row);
  if(!names.some(n=>st[n]==='prompt'||st[n]==='denied'))d.appendChild(h('div','pnote','✓ כל ההרשאות מאושרות. אין צורך לעשות כלום.'));
  d.appendChild(h('div','pnote','קריאה בקול עובדת ב-Chrome או Edge במחשב. בדפדפנים אחרים הפעילות פשוט לא תופיע.'));}
/* --- parts: enable / disable / gradual --- */
function toggle(on,lbl,fn){const b=h('button','pchip'+(on?' on':''),(on?'✓ ':'')+lbl);b.onclick=()=>{fn();O.persist();panel('parts');};return b;}
let partsOpen=null;
function partsTab(box){const st=SET();const g=st.grad;
  if(T.thinkSettings)T.thinkSettings(box,sec,()=>panel('parts'));
  const gs=sec(box,'פתיחה הדרגתית של עיר הכשרונות','<div class="pnote">כשההפעלה ההדרגתית פועלת, {{KID_NAME}} מתחיל עם 2 בניינים ובניין חדש נפתח כל כמה ימי משחק — זה שומר על עניין ועל הפתעה. {{KID_NAME}} רואה את הבניינים הסגורים ומתי ייפתחו.</div>');
  const r1=h('div','popt','<span>מצב:</span>'),gOn=!!g.on;r1.appendChild(toggle(gOn,gOn?'פועל':'כבוי',()=>{const was=!!g.on;g.on=gOn?0:1;if(g.on&&!was){g.base=(O.save.days||[]).length;g.extra=0;g.seen=2;}}));gs.appendChild(r1);
  if(g.on){const r2=h('div','popt','<span>בניין חדש כל:</span>');[1,2,3,7].forEach(n=>r2.appendChild(toggle((g.every|0)===n,n===1?'יום משחק':n+' ימי משחק',()=>{g.every=n;})));gs.appendChild(r2);
    const gi=gradInfo();gs.appendChild(h('div','pnote',`פתוחים ${gi.open.length} מתוך ${gi.ord.length}.${gi.next?` הבא בתור: ${(BUILD.find(b=>b.id===gi.next)||{}).name} (בעוד ${gi.left} ימי משחק).`:''}`));
    const r3=h('div','btnrow');const nx=h('button','bigbtn sm','<span>פתחו את הבא עכשיו</span>');nx.disabled=!gi.next;nx.onclick=()=>{g.extra=(g.extra|0)+1;O.persist();panel('parts');};r3.appendChild(nx);gs.appendChild(r3);
    const ol=h('div','gord');const od=pdet(gs,'gord','סדר הפתיחה (אפשר להזיז)');
    gi.ord.forEach((id,i)=>{const b=BUILD.find(x=>x.id===id);const row=h('div','gro'+(gi.open.includes(id)?' open':''),`<span>${i+1}. ${b.name} ${gi.open.includes(id)?'✓':'🔒'}</span>`);
      const up=h('button','pchip','▲');up.disabled=i===0;up.onclick=()=>{const o=order();const a=o.indexOf(id);const prev=gi.ord[i-1];const bI=o.indexOf(prev);o[a]=prev;o[bI]=id;g.order=o;O.persist();panel('parts');};row.appendChild(up);ol.appendChild(row);});
    od.appendChild(ol);}
  /* one toggle per building; its activities show only after a tap on the building's name (G8) */
  const bs=sec(box,'בניינים ופעילויות','<div class="pnote">דברים כבויים לא מופיעים {{KID_NAME|ל}}. לחיצה על שם הבניין: הפעילויות שלו.</div>');
  BUILD.forEach(b=>{const on=!st.hide[b.id];const row=h('div','pbld'+(partsOpen===b.id?' open':''));const nb=h('button','pbn',(on?'◂ ':'')+b.name);nb.disabled=!on;
    row.appendChild(nb);row.appendChild(toggle(on,on?'פועל':'כבוי',()=>{if(on)st.hide[b.id]=1;else delete st.hide[b.id];}));
    if(on){const acts=h('div','pacts');b.acts.forEach(a=>{const aon=!st.offA[a.id];acts.appendChild(toggle(aon,plain(a.name),()=>{if(aon)st.offA[a.id]=1;else delete st.offA[a.id];}));});if(b.id==='music')acts.appendChild(h('div','pnote','משחקי התאוריה (קריאת תווים, שמיעה, קצב ומנגינה) נפתחים אחרי 3 סבבי משחק טובים. גם אלה שנפתחו כבר נעולים עד אז.'));row.appendChild(acts);
      nb.onclick=()=>{partsOpen=partsOpen===b.id?null:b.id;bs.querySelectorAll('.pbld.open').forEach(x=>{if(x!==row)x.classList.remove('open');});row.classList.toggle('open',partsOpen===b.id);};}bs.appendChild(row);});
  const ws=sec(box,'עולמות החשבון','<div class="pnote">עולם כבוי לא מופיע במפה, וגם לא נדרש כדי להגיע לקרב האחרון.</div>');const wr=h('div','popt');
  O.WORLDS.filter(w=>w.id!=='fin').forEach(w=>{const on=!st.offW[w.id];wr.appendChild(toggle(on,w.name,()=>{if(on)st.offW[w.id]=1;else delete st.offW[w.id];}));});ws.appendChild(wr);
  const dOn=!st.noDaily,tOn=!st.noTrio,allOn=!!st.all;/* #6565 as shown */
  const os=sec(box,'עוד');const r4=h('div','popt','<span>משימות היום:</span>');r4.appendChild(toggle(dOn,dOn?'פועל':'כבוי',()=>{st.noDaily=dOn?1:0;}));os.appendChild(r4);const r4b=h('div','popt','<span>ביקורים של החברים:</span>');r4b.appendChild(toggle(tOn,tOn?'פועל':'כבוי',()=>{st.noTrio=tOn?1:0;}));os.appendChild(r4b);/* #1558 */
  if(O.sfFiles()){const r=h('div','popt sfxab','<span>צלילי המשחק (לחיצה משמיעה ובוחרת):</span>');[['old','▶ ישנים'],['new','▶ חדשים']].forEach(([v,l])=>r.appendChild(toggle((st.sfx||'new')===v,l,()=>{st.sfx=v;O.sfDemo();})));os.appendChild(r);
   const m=h('div','popt bgmab','<span>מוזיקה וצלילי רקע (לחיצה משמיעה ובוחרת):</span>');[['quiet','▶ מוזיקה שקטה'],['loop','▶ מוזיקה מופקת']].forEach(([v,l])=>m.appendChild(toggle((st.bgm||'loop')===v,l,()=>{st.bgm=v;O.musDemo();})));os.appendChild(m);}/* #5766, #5767 */
  const r5=h('div','popt','<span>כל השלבים פתוחים (בלי לחכות לכוכבים):</span>');r5.appendChild(toggle(allOn,allOn?'פתוח':'כבוי',()=>{st.all=!allOn;}));os.appendChild(r5);}
/* --- progress: skip / reset / gems --- */
function armBtn(lbl,cls,fn,tab){const b=h('button','pchip '+(cls||''),lbl);let arm=0;b.onclick=()=>{if(Date.now()-arm>3000){arm=Date.now();b.textContent='בטוחים? לחצו שוב';b.classList.add('arm');return;}fn();O.persist();sfx.ok(1);panel(tab||'prog');};return b;}
/* one "⋯" per row (its actions open on tap); the one big reset is last (G8) */
function moreRow(row,...btns){const m=h('button','pchip pmore','⋯');m.setAttribute('aria-label','עוד');const a=h('span','practs');btns.forEach(b=>a.appendChild(b));
  m.onclick=()=>row.classList.toggle('open');row.append(m,a);return row;}
/* #720 skipping a math world (all its levels for him) lives in the one skip section; what the skip does is unchanged */
function worldRow(w){const got=w.levels.filter(l=>O.stars(l.id)).length;const row=h('div','prow',`<span class="pn">${w.name}</span>${BAR(got,w.levels.length,w.color)}<span class="pc">${got}/${w.levels.length}</span>`);return row;}
function worldSkip(box){const sv=O.save;
  const ws=sec(box,'דילוג על עולם בחשבון','<div class="pnote">כל השלבים של העולם נחשבים עבורו.</div>');
  O.WORLDS.forEach(w=>{const row=worldRow(w);
    row.appendChild(armBtn('⏭️ דילוג','',()=>{w.levels.forEach(l=>{if(!O.stars(l.id))sv.s[l.id]=1;});sv.story[w.id+'-in']=1;sv.story[w.id+'-out']=1;},'skip'));ws.appendChild(row);});}
function progTab(box){const sv=O.save,s0=T.S();
  const ws=sec(box,'עולמות החשבון','<div class="pnote">לחיצה על ⋯: איפוס העולם.</div>');
  O.WORLDS.forEach(w=>{const row=worldRow(w);
    moreRow(row,armBtn('↺ איפוס','bad',()=>O.partReset('w:'+w.id)));ws.appendChild(row);});
  const bs=sec(box,'בנייני עיר הכשרונות','<div class="pnote">לחיצה על ⋯: איפוס הבניין (הציורים נשמרים).</div>');
  BUILD.forEach(b=>{const got=b.acts.reduce((a,x)=>a+((s0.tl[x.id]||{}).s|0),0);const row=h('div','prow',`<span class="pn">${b.name}</span>${BAR(got,b.acts.length*3,b.color)}<span class="pc">${got}/${b.acts.length*3}</span>`);
    moreRow(row,armBtn('↺ איפוס','bad',()=>O.partReset('b:'+b.id)));bs.appendChild(row);});
  const gs=sec(box,'יהלומים',`<div class="pnote">כרגע: <b>${sv.gems|0}</b> יהלומים.</div>`);const gr=h('div','popt');
  [10,50,-10].forEach(n=>{const b=h('button','pchip',(n>0?'+':'')+n);b.onclick=()=>{sv.gems=Math.max(0,(sv.gems|0)+n);O.persist();O.updateGems&&O.updateGems();panel('prog');};gr.appendChild(b);});gs.appendChild(gr);
  if(window.LEARN)window.LEARN.skillsPanel(pdet(box,'skills','📶 רמות לפי מיומנות'),sec,()=>panel('prog'));
  const rs=sec(box,'איפוס מלא','<div class="pnote">מוחק את כל ההתקדמות של {{KID_NAME}}. הסיסמה, ההגדרות והכרטיס האישי נשמרים.</div>');
  const rr=h('div','popt');rr.appendChild(armBtn('🗑️ איפוס כל ההתקדמות','bad',()=>{const keep={set:SET(),prof:prof()};O.resetAll(keep);}));rs.appendChild(rr);}
/* --- #4474 bring back an earlier version of the family save: built only inside the parents' panel (after the parent login); no kid screen links here --- */
function backTab(box){const two=n=>String(n).padStart(2,'0'),fmt=(at,sec)=>{const d=new Date(+at);return two(d.getDate())+'.'+two(d.getMonth()+1)+'.'+d.getFullYear()+' '+two(d.getHours())+':'+two(d.getMinutes())+(sec?':'+two(d.getSeconds()):'');};
  /* #6419 no two versions share a label: versions of one minute also show the seconds, of one second also a number */
  const names=l=>{const n={},seen={},out=l.map(x=>fmt(x.at));out.forEach(t=>{n[t]=(n[t]||0)+1;});return out.map((t,i)=>{if(n[t]>1)t=fmt(l[i].at,true);seen[t]=(seen[t]||0)+1;return seen[t]>1?t+' ('+seen[t]+')':t;});};
  const s=sec(box,'שמירות קודמות','<div class="pnote">אפשר להחזיר את השמירה המשפחתית של {{KID_NAME}} למצב שהיה בתאריך קודם. לפני כל שחזור השמירה של עכשיו נשמרת, ואפשר לחזור אליה מאותה רשימה.</div>');
  const msg=h('div','pnote pbkmsg'),conf=h('div','pbkconf'),list=h('div','popt');s.append(msg,conf,list);msg.setAttribute('role','status');
  const fill=()=>{list.textContent='';O.famHist().then(l=>{list.textContent='';if(!l.length){list.textContent='אין עדיין שמירות קודמות.';return;}
    const name=names(l);l.forEach((x,i)=>{const b=h('button','pchip pbk',name[i]);b.dataset.h=x.h;b.onclick=()=>ask(x,name[i]);list.appendChild(b);});}).catch(()=>{list.textContent='לא הצלחנו לקרוא את הרשימה. נסו שוב בעוד רגע.';});};
  const ask=(x,name)=>{conf.textContent='';const q=h('div','pnote',`לשחזר את השמירה מ־${name}? השמירה של עכשיו תישמר, ואפשר יהיה לחזור אליה מהרשימה הזאת. השחזור מחזיר גם את ההגדרות וזמן המשחק של היום לפי אותה שמירה.`),yes=h('button','pchip bad pbkyes','כן, לשחזר'),no=h('button','pchip pbkno','ביטול');
    no.onclick=()=>{conf.textContent='';};
    yes.onclick=()=>{yes.disabled=no.disabled=true;msg.textContent='משחזרים...';O.famRestore(x.h).then(()=>{sfx.ok(1);conf.textContent='';msg.textContent='השמירה שוחזרה. המכשיר של {{KID_NAME}} יתעדכן בסנכרון הבא.';fill();}).catch(()=>{yes.disabled=no.disabled=false;msg.textContent='לא הצלחנו לשחזר, כלום לא השתנה. אפשר לנסות שוב.';});};
    const r=h('div','btnrow');r.append(yes,no);conf.append(q,r);};
  fill();}
/* --- settings --- */
function setTab(box){const st=SET();
  const ps=sec(box,'סיסמת הורה','<div class="pnote">החלפת הסיסמה. (אם תשכחו: במסך הכניסה יש "שכחתי סיסמה".)</div>');const p1=h('input','pgin sm');p1.type='password';p1.placeholder='סיסמה חדשה';const p2=h('input','pgin sm');p2.type='password';p2.placeholder='שוב';
  [p1,p2].forEach(x=>{x.autocomplete='off';x.onkeydown=e=>e.stopPropagation();});const pb=h('button','pchip','שמירת סיסמה');pb.onclick=async()=>{if(p1.value.length<4||p1.value!==p2.value){O.floatText(pb,p1.value.length<4?'לפחות 4 תווים':'לא זהות');sfx.no();return;}st.pw=await hash(p1.value);st.pwT=Date.now();O.persist();O.floatText(pb,'נשמר ✓');p1.value=p2.value='';};
  const pr=h('div','popt');pr.append(p1,p2,pb);ps.appendChild(pr);
  const ks=sec(box,'הכרטיס האישי של {{KID_NAME}}','<div class="pnote">{{KID_NAME}} בחר חיה, צבע ותחום אהוב. המשחק משתמש בזה כדי לברך אותו, להציע לו פעילויות ולהדגיש את מה שהוא אוהב.</div>');const kr=h('div','popt');const kb=h('button','pchip','פתחו את הכרטיס מחדש {{KID_NAME|ל}}');kb.onclick=()=>{parentOn=false;profile(T.openHub);};kr.appendChild(kb);ks.appendChild(kr);
  const bk=sec(box,'גיבוי','<div class="pnote">ההתקדמות נשמרת אוטומטית בענן. אפשר גם להעתיק גיבוי ידני ולהדביק אותו במחשב אחר.</div>');
  const ta=h('textarea','pta');ta.setAttribute('aria-label','גיבוי');ta.rows=3;ta.onkeydown=e=>e.stopPropagation();const r=h('div','btnrow');
  const ex=h('button','bigbtn sm','<span>הצג גיבוי</span>');ex.onclick=()=>{ta.value=JSON.stringify(O.save);ta.select();try{navigator.clipboard&&navigator.clipboard.writeText(ta.value).then(()=>O.floatText(ex,'הועתק!'),()=>{});}catch(e){}};
  const im=h('button','bigbtn plain sm','<span>שחזור מגיבוי</span>');im.onclick=()=>{try{const o=JSON.parse(ta.value);if(!o||typeof o!=='object'||!o.v)throw 0;/* #1613 the backup wins every field: its own field stamps (o.ft) are dropped and its time is newer than every stamp here */const sv=O.save;o.t=Math.max(Date.now(),+sv.t||0,...Object.values(sv.ft||{}).map(x=>+x||0))+1;delete o.ft;o.rst=Math.max(Date.now(),(+sv.rst||0)+1);/* #4492 the backup REPLACES the whole save (the max/union rules would keep the newer progress and make this a silent no-op); a stamp higher than every other copy makes the other devices take it too, as a family restore does */O.restoreTake(o);O.persist();O.floatText(im,'שוחזר!');sfx.win();stay(im,()=>panel('set'),600);}catch(e){O.floatText(im,'גיבוי לא תקין');sfx.no();}};
  r.append(ex,im);bk.append(ta,r);}
})();

/* ===== HOME: one clear place to start · "what do you feel like today?" · today's path · together time · home button ===== */
(()=>{'use strict';const O=window.OREN,T=window.TAL;if(!O||!T)return;const {h,$,ICON,SPR,pick,shuffle}=O;const {X,ACT,ALLSPR}=T;const sfx=O.sfx,D=O.D;
function nextLevel(){const off=(T.S().set.offW)||{};for(const w of O.WORLDS){if(off[w.id]||(O.freed&&O.freed(w)))continue;/* #3393 */for(const lv of w.levels){if(!O.stars(lv.id)&&!O.known(lv.id)&&O.unlocked(lv))return lv;}}return null;}
T.nextLevel=nextLevel;
const dayNum=()=>{const [y,m,d]=O.today().split('-').map(Number);return Math.floor(Date.UTC(y,m-1,d)/864e5);};
/* ---------- together time (🤝): the kid leads most of these ---------- */
const TOG=[
 {k:'read',e:'📖',n:'קוֹרְאִים יַחַד',lead:1,kid:'קַח סֵפֶר וּקְרָא לְאַבָּא אוֹ לְאִמָּא. אַתָּה קוֹרֵא, וְהֵם מַקְשִׁיבִים!',par:'{{KID_NAME}} קורא לכם (ספר, שלט או אריזה). הקשיבו, ועזרו רק אם הוא מבקש.'},
 {k:'teach',e:'🧑‍🏫',n:'אֲנִי הַמּוֹרֶה',lead:1,kid:L=>`לַמֵּד אֶת אַבָּא אוֹ אִמָּא מַשֶּׁהוּ שֶׁלָּמַדְתָּ${L?` — ${L}`:''}. עַכְשָׁו אַתָּה הַמּוֹרֶה!`,par:L=>`{{KID_NAME}} מלמד אתכם${L?' ('+T.plainHe(L)+')':''}. היו תלמידים סקרנים: שאלו שאלות, ו"טעו" פעם אחת כדי שיתקן אתכם.`},
 {k:'duel',e:'⚡',n:'דּוּ-קְרָב חֶשְׁבּוֹן',lead:1,kid:'אַתָּה שׁוֹאֵל תַּרְגִּיל, וְאַבָּא אוֹ אִמָּא עוֹנִים. אַחַר כָּךְ מִתְחַלְּפִים. מִי עוֹנֶה מַהֵר יוֹתֵר?',par:()=>{const lv=nextLevel();return 'תרגילים בעל פה, בתורות — {{KID_NAME}} שואל ראשון.'+(lv?' נושא מתאים עכשיו: '+T.plainHe(lv.u.name)+'.':'');}},
 {k:'find',e:'🔍',n:'מִי מוֹצֵא רִאשׁוֹן?',lead:1,kid:'אַתָּה בּוֹחֵר צֶבַע אוֹ צוּרָה, וְכֻלָּם מְחַפְּשִׂים בַּבַּיִת. מִי מוֹצֵא רִאשׁוֹן?',par:'{{KID_NAME}} בוחר צבע או צורה (עיגול, ריבוע...), וכולם מחפשים דבר כזה בבית. אחר כך מתחלפים.'},
 {k:'king',e:'👑',n:'הַמֶּלֶךְ אוֹמֵר',lead:1,kid:'אַתָּה הַמֶּלֶךְ! תֵּן הוֹרָאוֹת, וְאַבָּא אוֹ אִמָּא עוֹשִׂים אוֹתָן רַק כְּשֶׁאַתָּה אוֹמֵר "הַמֶּלֶךְ אוֹמֵר".',par:'{{KID_NAME}} נותן הוראות. עושים רק כשהוא אומר "המלך אומר" — ו"מתבלבלים" לפעמים, כדי שיצחק.'},
 {k:'breath',e:'🫧',n:'נוֹשְׁמִים יַחַד',lead:1,kid:'לַמֵּד אֶת אַבָּא אוֹ אִמָּא לִנְשֹׁם: שְׁאִיפָה אֲרֻכָּה... וּנְשִׁיפָה אִטִּית. חָמֵשׁ פְּעָמִים, וּבַסּוֹף חִבּוּק!',par:'{{KID_NAME}} מלמד אתכם נשימה איטית (כמו בחורשת השקט). 5 נשימות, ובסוף חיבוק.'},
 {k:'ask',e:'❓',n:'שְׁאֵלָה וּתְשׁוּבָה',kid:'אַבָּא אוֹ אִמָּא שׁוֹאֲלִים שְׁאֵלָה, וְאַתָּה עוֹנֶה. אַחַר כָּךְ אַתָּה שׁוֹאֵל אוֹתָם!',par:'חידון קצר בתורות — על חיות, מספרים, מקומות. {{KID_NAME}} שואל גם אתכם.'},
 {k:'story',e:'📜',n:'סִפּוּר מִשָּׁלוֹשׁ מִלִּים',kid:'בַּחֲרוּ יַחַד שָׁלוֹשׁ מִלִּים, וְסַפְּרוּ סִפּוּר שֶׁיֵּשׁ בּוֹ אֶת כֻּלָּן. אַתָּה מַתְחִיל!',par:'בוחרים 3 מילים (למשל: דרקון, עוגה, אוטובוס) וממציאים יחד סיפור, משפט-משפט בתורות.'},
 {k:'draw',e:'🎨',n:'צִיּוּר בְּתוֹרוֹת',kid:'קְחוּ דַּף וְעִפָּרוֹן. אַתָּה מְצַיֵּר קַו, אַחַר כָּךְ אַבָּא אוֹ אִמָּא, וְשׁוּב אַתָּה. מָה יֵצֵא?',par:'כל אחד מוסיף קו או צורה בתורו, עד שיוצא ציור. {{KID_NAME}} מחליט מה זה.'},
 {k:'count',e:'🔢',n:'סוֹפְרִים בְּתוֹרוֹת',kid:'אַתָּה אוֹמֵר מִסְפָּר, וְאַבָּא אוֹ אִמָּא אוֹמְרִים אֶת הַבָּא. עַד כַּמָּה תַּגִּיעוּ?',par:'סופרים בתורות. אפשר גם בקפיצות של 2, 5 או 10, או אחורה.'},
 {k:'hide',e:'🧸',n:'חַם אוֹ קַר',kid:'אַבָּא אוֹ אִמָּא מַחְבִּיאִים צַעֲצוּעַ, וְאַתָּה מְחַפֵּשׂ. הֵם אוֹמְרִים "חַם" אוֹ "קַר". אַחַר כָּךְ אַתָּה מַחְבִּיא!',par:'מחביאים צעצוע {{KID_NAME|ו}} מחפש לפי "חם / קר". אחר כך הוא מחביא ואתם מחפשים.'}];
/* ---------- real-world missions: one when a math world or a city building is finished ---------- */
const RW={
 num:{e:'🔟',t:'אֱסֹף דְּבָרִים קְטַנִּים, וְסַדֵּר אוֹתָם בַּעֲרֵמוֹת שֶׁל עֶשֶׂר. כַּמָּה עֲרֵמוֹת יָצְאוּ? סַפֵּר לְאַבָּא אוֹ לְאִמָּא!'},
 add:{e:'🍴',t:'סְפֹר כַּמָּה כַּפּוֹת וְכַמָּה מַזְלְגוֹת יֵשׁ בַּמְּגֵרָה. כַּמָּה יֵשׁ בְּיַחַד? סַפֵּר לְאַבָּא אוֹ לְאִמָּא!'},
 sub:{e:'🧸',t:'שִׂים 10 צַעֲצוּעִים עַל הַשָּׁטִיחַ, וְהַחְבֵּא 3. כַּמָּה נִשְׁאֲרוּ? סַפֵּר לְאַבָּא אוֹ לְאִמָּא!'},
 mul:{e:'🪑',t:'סְפֹר אֶת הָרַגְלַיִם שֶׁל הַכִּסְאוֹת בַּמִּטְבָּח. לְכָל כִּסֵּא יֵשׁ 4!'},
 div:{e:'✏️',t:'חַלֵּק 12 עֶפְרוֹנוֹת שָׁוֶה בְּשָׁוֶה לְ-3 עֲרֵמוֹת. כַּמָּה יֵשׁ בְּכָל עֲרֵמָה? סַפֵּר לְאַבָּא אוֹ לְאִמָּא!'},
 word:{e:'💬',t:'הַמְצֵא תַּרְגִּיל-סִפּוּר עַל הַבַּיִת שֶׁלְּךָ, וּשְׁאַל אֶת אַבָּא אוֹ אִמָּא!'},
 time:{e:'🕰️',t:'מְצָא שָׁעוֹן בַּבַּיִת. מָה הַשָּׁעָה עַכְשָׁו?'},
 fin:{e:'🏰',t:'סַפֵּר לְמִישֶׁהוּ בַּבַּיִת אֵיךְ נִצַּחְתָּ בַּטִּירָה!'},
 read:{e:'🏷️',t:'מְצָא בַּבַּיִת 3 דְּבָרִים שֶׁכָּתוּב עֲלֵיהֶם מַשֶּׁהוּ, וּקְרָא אוֹתָם.'},
 write:{e:'📝',t:'כְּתֹב פֶּתֶק קָטָן לְאַבָּא אוֹ לְאִמָּא, וְתֵן לָהֶם.'},
 stories:{e:'🌙',t:'סַפֵּר לְמִישֶׁהוּ בַּבַּיִת סִפּוּר שֶׁקָּרָאתָ.'},
 eng:{e:'🔤',t:'מְצָא בַּבַּיִת 3 דְּבָרִים שֶׁאַתָּה יוֹדֵעַ אֵיךְ קוֹרְאִים לָהֶם בְּאַנְגְּלִית.'},
 world:{e:'🚩',t:'צַיֵּר עַל דַּף דֶּגֶל שֶׁל אֶרֶץ שֶׁאַתָּה זוֹכֵר.'},
 lab:{e:'💧',t:'עִם אַבָּא אוֹ אִמָּא: מְצָא דָּבָר שֶׁשּׁוֹקֵעַ בַּמַּיִם, וְדָבָר שֶׁצָּף.'},
 art:{e:'🔴',t:'מְצָא 5 דְּבָרִים אֲדֻמִּים בַּבַּיִת.'},
 music:{e:'🥁',t:'תּוֹפֵף קֶצֶב עַל הַשֻּׁלְחָן, וּבַקֵּשׁ מִמִּישֶׁהוּ לַחֲזֹר אַחֲרֶיךָ.'},
 think:{e:'📏',t:'סַדֵּר 5 דְּבָרִים מֵהַקָּטָן לַגָּדוֹל.'},
 code:{e:'🤖',t:'תֵּן לְאַבָּא אוֹ לְאִמָּא הוֹרָאוֹת כְּמוֹ לְרוֹבּוֹט: "צַעַד קָדִימָה, פְּנֵה יָמִינָה"!'},
 mind:{e:'👂',t:'שֵׁב בְּשֶׁקֶט דַּקָּה אַחַת, וְהַקְשֵׁב: כַּמָּה קוֹלוֹת אַתָּה שׁוֹמֵעַ?'},
 type:{e:'⌨️',t:'מְצָא עַל הַמִּקְלֶדֶת אֶת הָאוֹתִיּוֹת שֶׁל הַשֵּׁם שֶׁלְּךָ.'}};
/* a new step: right after where the kid is now; before he chose his path it waits for it (real-world) or starts it (together) */
function addStep(id,now){const d=T.dailyEnsure();const nx=d.done.findIndex(x=>!x);
  if(nx>=0){d.t.splice(nx,0,id);d.done.splice(nx,0,0);}else if(!now&&!d.ch){d.cr=d.cr||[];if(!d.cr.includes(id))d.cr.push(id);}else{d.t.push(id);d.done.push(0);}O.persist();}
function togStep(lead){const S0=T.S();const pool=TOG.filter(a=>(!lead||a.lead)&&a.k!==S0.togL);const a=pick(pool);S0.togL=a.k;return 'tog:'+a.k;}
T.TOG=TOG;T.RW=RW;

/* ---------- #685 "ask Dad or Mom": a break from the screen. About one play day in three the path holds ONE of these (never two a day): a small
   task at home (find something round, count the chairs). He taps סִיַּמְתִּי, then the parent confirms with ONE tap in the parent's day view
   (pday.js, command 'askok'); only then a small reward (gems) follows. "אַחַר כָּךְ" puts it aside, no penalty. daily.ask = {k, st}:
   'o' offered · 'w' he says he did it, waits for the parent · 'ok' confirmed (paid once) · 's' put aside. All kid text has nikud and is pregenerated (T.ASK, T.addSay). */
const ASK=[
 {k:'round',e:'⚪',t:'מְצָא מַשֶּׁהוּ עָגֹל בַּבַּיִת, וְהַרְאֵה אוֹתוֹ לְאַבָּא אוֹ לְאִמָּא.',p:'מצא משהו עגול בבית, והראה אותו לאבא או לאמא.'},
 {k:'chairs',e:'🪑',t:'סְפֹר כַּמָּה כִּסְאוֹת יֵשׁ בַּבַּיִת, וְאִמְרוּ יַחַד אֶת הַמִּסְפָּר.',p:'ספור כמה כיסאות יש בבית, ואמרו יחד את המספר.'},
 {k:'red',e:'🔴',t:'מְצָא מַשֶּׁהוּ אָדֹם בַּבַּיִת, וְהַרְאֵה אוֹתוֹ לְאַבָּא אוֹ לְאִמָּא.',p:'מצא משהו אדום בבית, והראה אותו לאבא או לאמא.'},
 {k:'socks',e:'🧦',t:'מְצָא שְׁנֵי גַּרְבַּיִם שֶׁדּוֹמִים זֶה לָזֶה, וְשִׂים אוֹתָם יַחַד.',p:'מצא שני גרביים שדומים זה לזה, ושים אותם יחד.'},
 {k:'square',e:'🟦',t:'מְצָא מַשֶּׁהוּ מְרֻבָּע בַּבַּיִת, וְהַרְאֵה אוֹתוֹ לְאַבָּא אוֹ לְאִמָּא.',p:'מצא משהו מרובע בבית, והראה אותו לאבא או לאמא.'},
 {k:'windows',e:'🪟',t:'סְפֹר כַּמָּה חַלּוֹנוֹת יֵשׁ בַּבַּיִת, וְאִמְרוּ יַחַד אֶת הַמִּסְפָּר.',p:'ספור כמה חלונות יש בבית, ואמרו יחד את המספר.'},
 {k:'doors',e:'🚪',t:'סְפֹר כַּמָּה דְּלָתוֹת יֵשׁ בַּבַּיִת, וְאִמְרוּ יַחַד אֶת הַמִּסְפָּר.',p:'ספור כמה דלתות יש בבית, ואמרו יחד את המספר.'},
 {k:'soft',e:'🧸',t:'מְצָא מַשֶּׁהוּ רַךְ וְנָעִים לַמַּגָּע, וְהַרְאֵה אוֹתוֹ לְאַבָּא אוֹ לְאִמָּא.',p:'מצא משהו רך ונעים למגע, והראה אותו לאבא או לאמא.'},
 {k:'books',e:'📚',t:'מְצָא שְׁלוֹשָׁה סְפָרִים, וְסַדֵּר אוֹתָם מֵהַקָּטָן לַגָּדוֹל.',p:'מצא שלושה ספרים, וסדר אותם מהקטן לגדול.'},
 {k:'small',e:'🔍',t:'מְצָא מַשֶּׁהוּ קָטָן מֵהָאֶגְרוֹף שֶׁלְּךָ, וְהַרְאֵה אוֹתוֹ לְאַבָּא אוֹ לְאִמָּא.',p:'מצא משהו קטן מהאגרוף שלך, והראה אותו לאבא או לאמא.'},
 {k:'triangle',e:'🔺',t:'מְצָא מַשֶּׁהוּ בְּצוּרַת מְשֻׁלָּשׁ, וְהַרְאֵה אוֹתוֹ לְאַבָּא אוֹ לְאִמָּא.',p:'מצא משהו בצורת משולש, והראה אותו לאבא או לאמא.'},
 {k:'mirror',e:'🪞',t:'מְצָא מַשֶּׁהוּ שֶׁרוֹאִים בּוֹ אֶת עַצְמְךָ, וְהַרְאֵה אוֹתוֹ לְאַבָּא אוֹ לְאִמָּא.',p:'מצא משהו שרואים בו את עצמך, והראה אותו לאבא או לאמא.'},
 {k:'listen',e:'👂',t:'הַקְשֵׁב לַקּוֹלוֹת בַּבַּיִת, וֶאֱמֹר לְאַבָּא אוֹ לְאִמָּא שְׁלוֹשָׁה קוֹלוֹת שֶׁשָּׁמַעְתָּ.',p:'הקשב לקולות בבית, ואמור לאבא או לאמא שלושה קולות ששמעת.'},
 {k:'blue',e:'🔵',t:'מְצָא שְׁלוֹשָׁה דְּבָרִים כְּחֻלִּים בַּבַּיִת, וְהַרְאֵה אוֹתָם לְאַבָּא אוֹ לְאִמָּא.',p:'מצא שלושה דברים כחולים בבית, והראה אותם לאבא או לאמא.'},
 {k:'numbers',e:'🔢',t:'מְצָא שְׁנֵי דְּבָרִים שֶׁכָּתוּבִים עֲלֵיהֶם מִסְפָּרִים, וְהַרְאֵה אוֹתָם לְאַבָּא אוֹ לְאִמָּא.',p:'מצא שני דברים שכתובים עליהם מספרים, והראה אותם לאבא או לאמא.'},
 {k:'weight',e:'⚖️',t:'מְצָא שְׁנֵי דְּבָרִים: אֶחָד קַל וְאֶחָד כָּבֵד יוֹתֵר, וְאִמְרוּ יַחַד אֵיזֶה כָּבֵד.',p:'מצא שני דברים: אחד קל ואחד כבד יותר, ואמרו יחד איזה כבד.'}];
const ASK_TITLE='הַפְסָקָה מֵהַמָּסָךְ',ASK_DONE_H='כָּל הַכָּבוֹד!',ASK_DONE_T='סַפֵּר לְאַבָּא אוֹ לְאִמָּא. הֵם יַגִּידוּ לָנוּ שֶׁסִּיַּמְתָּ.',ASK_PAID='אַבָּא אוֹ אִמָּא אָמְרוּ שֶׁסִּיַּמְתָּ! קִבַּלְתָּ יְהָלוֹמִים!',ASK_LATER='אַחַר כָּךְ',ASK_OK='בְּסֵדֶר';
const ASK_GEMS=3,ASK_EVERY=3;
T.ASK=ASK;T.ASK_GEMS=ASK_GEMS;
T.addSay([ASK_TITLE,ASK_DONE_H+' '+ASK_DONE_T,ASK_PAID]);T.addChoices([ASK_LATER,ASK_OK,'סִיַּמְתִּי']);
const askDue=()=>dayNum()%ASK_EVERY===0;
/* the path of a new day gets its one break, two steps after where he is; a path the parent built (template) or a day with no path (noDaily) gets none */
function askInsert(d,force){if(d.ask||T.S().set.noDaily||!(force||askDue()))return null;const a=ASK[Math.floor(dayNum()/ASK_EVERY)%ASK.length];/* no stored state: the due days walk through the list in order, so a task comes back only after all 16 */
  const nx=d.done.findIndex(x=>!x),at=Math.min(d.t.length,(nx<0?d.t.length:nx)+2);d.t.splice(at,0,'ask:'+a.k);d.done.splice(at,0,0);d.ask={k:a.k,st:'o'};return 'ask:'+a.k;}
T.askInsert=askInsert;
function askScreen(i,id){const k=id.slice(4),a=ASK.find(x=>x.k===k);
  const fin=st=>{const d=T.dailyEnsure();const j=i>=0&&d.t[i]===id?i:d.t.findIndex((x,n)=>x===id&&!d.done[n]);if(j>=0)d.done[j]=st==='s'?2:1;d.ask=d.ask||{k};d.ask.st=st;O.persist();if(st==='w'&&O.famNow)O.famNow();};
  if(!a){fin('s');O.showMap();return;}
  O.setScreen('sTal','meadow',O.showMap);T.hudT('🏠 '+ASK_TITLE);const s=$('#sTal');s.innerHTML='';
  const box=h('div','tspec task',`<div class="tse bob">${a.e}</div><h1>${ASK_TITLE}</h1><div class="lsent">${a.t}</div>`);const row=h('div','btnrow');
  const ok=h('button','bigbtn huge','<span>סִיַּמְתִּי ✓</span>'),later=h('button','bigbtn plain sm','<span>'+ASK_LATER+'</span>');
  later.onclick=()=>{fin('s');O.showMap();};
  ok.onclick=()=>{fin('w');O.celebrate();box.innerHTML=`<div class="tse bob">⏳</div><h1>${ASK_DONE_H}</h1><div class="lsent">${ASK_DONE_T}</div>`;const r2=h('div','btnrow');const b=h('button','bigbtn huge','<span>'+ASK_OK+'</span>');b.onclick=()=>O.showMap();r2.appendChild(b);box.appendChild(r2);O.sayNow=T.spk(ASK_DONE_H+' '+ASK_DONE_T);O.say(T.spk(ASK_DONE_H+' '+ASK_DONE_T));};
  row.append(ok,later);box.appendChild(row);s.appendChild(box);
  O.sayNow=T.spk(a.t);O.later(D(400),()=>{if(box.isConnected&&!ok.disabled)O.say(T.spk(a.t));},'q');}
/* a.p = the same task for the parent, plain full spelling (a plain strip of the nikud would turn עָגֹל into עגל) */
/* the parent's one tap (pday.js command 'askok'), run on the kid's device: confirms once, pays once; returns the sentence to say, or null */
T.askConfirm=()=>{const d=T.dailyEnsure();if(!d.ask||d.ask.st!=='w')return null;d.ask.st='ok';O.save.gems=(O.save.gems|0)+ASK_GEMS;O.persist();try{O.updateGems&&O.updateGems();}catch(e){}return ASK_PAID;};
/* what the parent's day view shows: the break he says he did, waiting for the tap */
T.askWaiting=()=>{const d=T.S().daily;if(!d||d.d!==O.today()||!d.ask||d.ask.st!=='w')return null;const a=ASK.find(x=>x.k===d.ask.k);return a?{k:a.k,e:a.e,t:a.p}:null;};
T.addTog=k=>{const id=k?'tog:'+k:togStep(false);if(T.S().set.noDaily){O.persist();special(-1,id);return;}addStep(id,true);};
/* the first check only notes what is already finished (quietly, without saving, so a fresh device does not look newer than the family save) */
function checkRW(){const S0=T.S();const seed=!S0.rw;S0.rw=S0.rw||{};let any=0;
  const doneW=w=>!((S0.set.offW||{})[w.id])&&w.levels.every(l=>O.stars(l.id));
  const doneB=b=>{const a=b.acts.filter(x=>!x.avail||x.avail());return a.length&&a.every(x=>((S0.tl[x.id]||{}).s|0)>0);};
  [...O.WORLDS.filter(doneW),...T.BUILD.filter(doneB)].forEach(x=>{if(!RW[x.id]||S0.rw[x.id])return;S0.rw[x.id]=1;any=1;if(!seed&&!S0.set.noDaily)addStep('rw:'+x.id);});
  if(any&&!seed)O.persist();}
T.actName=id=>ACT[id]?ACT[id].name:'';/* #2387 */
O.on('levelDone',checkRW);O.on('tlDone',checkRW);setTimeout(()=>{if(!T.S().rw)checkRW();},0);
/* what the kid learned last (for "teach your parent") */
function learned(){const l=T.S().last;if(!l)return '';if(l.id==='math'){const lv=nextLevel();return lv?lv.u.name:'';}return ACT[l.id]?ACT[l.id].name:'';}
/* ---------- the day's domains ---------- */
const MATH={id:'math',n:'מַסַּע הַחֶשְׁבּוֹן',e:'🧮',c:'#d99a2b'};
const poolOf=bids=>T.dailyPool().filter(id=>bids.includes(ACT[id].b.id));
const grpOf=bid=>T.GROUPS.find(g=>g.ids.includes(bid))||{};
const gid=dm=>String(dm).startsWith('b:')?grpOf(dm.slice(2)).id:dm;
const domOf=id=>id==='math'?'math':ACT[id]?grpOf(ACT[id].b.id).id:null;
function doms(){const out=[];if(nextLevel()&&!T.kindHidden('math'))out.push(MATH);/* #3127 math quick-backed twice today: the path does not pick it (a pick in something else still opens it via choose) */T.GROUPS.forEach(g=>{if(poolOf(g.ids).length)out.push(g);});return out;}
/* "what next?": the learning engine (learn.js) picks the steps of a domain by his level, due reviews and what he has not seen; the old random pick fills what it leaves */
/* #839 PSRC: which rule gave each pick (engine = the learning engine, random = the old random fill), read by choose() for the path event */
let PSRC={};
/* #3127 a kind he quick-backed twice today is not offered by a new path, unless he picked that building himself */
const pickedB=(dm,x)=>String(dm).startsWith('b:')&&!!ACT[x]&&dm==='b:'+ACT[x].b.id;
function stepsOf(dm,n,used,noRev){let out=[];if(window.LEARN&&LEARN.plan&&!String(dm).startsWith('b:')&&dm!=='tog'){try{out=(LEARN.plan(dm,n,used,{noReview:!!noRev})||[]).filter(x=>x&&(ACT[x]||x==='math')&&(!T.kindHidden(x)||pickedB(dm,x))).slice(0,n);}catch(e){out=[];}}
  out.forEach(x=>{PSRC[x]='engine';});
  if(out.length>=n)return out;const rest=stepsOfRnd(dm,n-out.length,new Set([...used,...out.filter(x=>x!=='math')]));rest.forEach(x=>{PSRC[x]=PSRC[x]||'random';});return out.concat(rest);}
function stepsOfRnd(dm,n,used){if(dm==='math')return Array(n).fill('math');const bid=String(dm).startsWith('b:')?dm.slice(2):null;
  /* #1601 the random fill too: a mission never played goes before one finished on an earlier day (stable: the shuffle order holds inside each part) */
  const pl=id=>((T.S().tl[id]||{}).n|0)>0,fresh1st=a=>a.filter(x=>!pl(x)).concat(bid?a.filter(pl):[]);/* #3192 C5: a path nobody named never takes a finished mission; a building the kid picked himself (b:) is his choice, so it may replay after the fresh ones; else the "again" list (#39) */
  const okK=x=>!T.kindHidden(x)||pickedB(dm,x);let pool=fresh1st(shuffle(poolOf(bid?[bid]:(T.GROUPS.find(g=>g.id===dm)||{ids:[]}).ids).filter(x=>!used.has(x)&&okK(x))));
  if(bid&&pool.length<n)pool=pool.concat(fresh1st(shuffle(poolOf(grpOf(bid).ids||[]).filter(x=>!used.has(x)&&!pool.includes(x)&&okK(x)))));return pool.slice(0,n);}
T.stepsOf=stepsOf;T.stepsOfRnd=stepsOfRnd;
/* #1601 a mission whose questions are a fixed set (a story's questions; tl fx = its last round could draw no other question): a review would repeat it word for word */
T.fixedSet=id=>/^story-/.test(id)||!!((T.S().tl[id]||{}).fx);
/* quiet balancing: a domain not chosen for a while weighs more */
const age=id=>{const v=(T.S().dom||{})[id];return v==null?15:Math.min(14,Math.max(0,dayNum()-v))+1;};
function wpick(arr,n){const a=arr.slice(),out=[];while(out.length<n&&a.length){let r=Math.random()*a.reduce((x,y)=>x+age(y.id),0),k=0;for(;k<a.length-1;k++){r-=age(a[k].id);if(r<=0)break;}out.push(a.splice(k,1)[0]);}return out;}
/* 3 steps in the chosen domain + 1 surprise from another one ("together" = 1 together step + 2 surprises) */
/* #2293 pickOther: the variety rule had dropped the level from the new steps, and the math tile opened a story or music instead; put back here, before the path event is written (#6047) */
function choose(dm,first,quiet,must){const d=T.dailyEnsure(),S0=T.S();const bonus=(d.bs|0)>0;/* bonus = a path after the first one today: it only turns off the parent's real-world missions (d.cr) and the review step */PSRC={};const SRC={};let st=dm==='tog'?[togStep(true)]:first?[first]:[];st.forEach(x=>{SRC[x]='first';});
  /* #634 every path of the day is a full one (3 + a surprise), the next one too */
  let mainRev=0;if(window.LEARN)LEARN.lastReviews=0;
  if(dm!=='tog')st=st.concat(stepsOf(dm,3-st.length,new Set([...d.t,...(d.q||[]),...st])).map(x=>{SRC[x]=SRC[x]||PSRC[x]||'random';return x;}));
  if(window.LEARN)mainRev=LEARN.lastReviews|0;
  /* #424 at most one English a day: English the path picks by itself goes (the English scene comes instead, below); English the kid picked himself (the building, "continue") stays */
  const isEn=x=>!!(ACT[x]&&ACT[x].b&&ACT[x].b.id==='eng'),noEn=a=>dm==='b:eng'?a:a.filter(x=>!isEn(x)||x===first);
  /* #1558 a surprise from the reading group is never an English mission (it would be dropped below and the path would be one step short) */
  wpick(doms().filter(x=>x.id!==gid(dm)),dm==='tog'?2:1).forEach(o=>{st=st.concat(noEn(stepsOf(o.id,3,new Set([...d.t,...(d.q||[]),...st]),1)).slice(0,1).map(x=>{SRC[x]=SRC[x]||'surprise';return x;}));});
  st=noEn(st);
  /* #1742 one chess lesson a day while the chess course is not finished (the next open step; never the long game); #1750 + the daily chess puzzle */
  if(!bonus&&dm!=='tog'&&window.CHESS&&CHESS.dayStep){[].concat(CHESS.daySteps?CHESS.daySteps():CHESS.dayStep()).forEach(cs=>{if(cs&&ACT[cs]&&!d.t.includes(cs)&&!st.includes(cs))st.push(cs);});}
  if(!st.length)st=['math'];
  /* #358 variety: a mission that would repeat the kind is swapped for the engine's next pick in this domain, then in the others */
  const crs=bonus?[]:noEn(d.cr||[]);st=st.concat(crs);   /* the parent's real-world missions go through vary() too, so two never sit side by side */
  const st0=st.slice();const f0=first&&st[0]===first&&T.fits(d.t,first)?[first]:[];const vs=T.vary(d.t.concat(f0),f0.length?st.slice(1):st,()=>{let ex=[];[dm,...wpick(doms().filter(x=>x.id!==gid(dm)),9).map(o=>o.id)].forEach(id=>{if(id!=='tog')ex=ex.concat(noEn(stepsOf(id,3,new Set([...d.t,...(d.q||[]),...st,...ex]),1)).filter(x=>!ex.includes(x)));});return ex;});st=f0.concat(vs);crs.forEach(x=>{if(st.includes(x))return;let at=st.length;for(let i=f0.length;i<=st.length;i++){const pre=d.t.concat(st.slice(0,i));if(T.fits(pre,x)&&(i===st.length||T.fits(pre.concat(x),st[i]))){at=i;break;}}st.splice(at,0,x);});   /* the card says continue: the path starts there; a parent mission is never dropped by a swap */
  /* #424 one short English scene per path, once a day, while English is on for him */
  const sc=ACT['en-day'];st=noEn(st);
  st.forEach(x=>{if(!st0.includes(x))SRC[x]='vary';});if(!d.en&&!st.some(isEn)&&sc&&sc.inPath()){st.push('en-day');SRC['en-day']='english';}if(st.some(isEn))d.en=1;
  if(must&&dm==='math'&&!st.includes('math')&&nextLevel()){st.unshift('math');SRC.math='first';}
  if(!bonus){crs.forEach(x=>{SRC[x]='parent';});d.cr=[];}st.forEach(x=>{d.t.push(x);d.done.push(0);});d.ch=dm;
  if(!bonus&&dm!=='tog')askInsert(d);/* #685 */
  /* #839 play log: one path event per built path: the domain and each step with the rule that put it there (p0, p1, ... = id:source) */
  if(O.track){const pe={dm:String(dm),n:st.length};st.slice(0,12).forEach((x,i)=>{pe['p'+i]=x+':'+(SRC[x]||'engine');});O.track('path',pe);}if(window.PDAY)window.PDAY.mark();
  if(dm!=='tog'){S0.dom=S0.dom||{};S0.dom[gid(dm)]=dayNum();}O.persist();if(quiet)return;sfx.yes(2);home();}
/* note for any future whole-day counter: done=2 (put aside) is truthy, so test done===1, never just done[j] */
/* #648 the parent's "new day": the open missions are put aside (done=2: they stay on today's record, so the new path never repeats them
   or anything he did today), and a new full path starts at once in a domain the quiet balancing picks; stars, gems and the ship stay */
function newDay(){const d=T.dailyEnsure();d.done=d.done.map(x=>x||2);d.bs=d.t.length;d.ch=null;const dm=(wpick(doms(),1)[0]||{id:'math'}).id;choose(dm,null,1);}
/* #677 play before a path is chosen: the quiet balancing picks the domain (the free choice is "something else"); its first mission starts at once */
function startDay(){const d=T.dailyEnsure(),n0=d.t.length;choose((wpick(doms(),1)[0]||{id:'math'}).id,null,1);const k=d.done.findIndex(x=>!x);
  if(d.t.length<=n0||k<0){home();return;}runStep(k);}
/* #657 a pick in "something else" opens that topic at once; it is put first among the open missions, so closing it leaves it as the next step of the path */
function pickOther(dm){const d=T.dailyEnsure(),n0=d.t.length;choose(dm,null,1,1);if(d.t.length<=n0){home();return;}
  const mine=id=>dm==='math'?id==='math':dm==='tog'?/^tog:/.test(id):ACT[id]&&(String(dm).startsWith('b:')?ACT[id].b.id===dm.slice(2):domOf(id)===dm);
  let k=d.t.findIndex((x,i)=>i>=n0&&mine(x));if(k<0)k=n0;const at=Math.max(d.bs|0,d.done.findIndex(x=>!x));
  if(at>=0&&at<k){const id=d.t.splice(k,1)[0];d.done.splice(k,1);d.t.splice(at,0,id);d.done.splice(at,0,0);k=at;}
  O.persist();sfx.yes(2);runStep(k,1);}
/* #834 a mission picked on the topic-switch screen: put first among the open steps of today's path and run it as a path step */
function pathFirst(id){const d=T.dailyEnsure();if(id!=='math'&&!ACT[id])return;
  let at=d.done.findIndex((x,i)=>!x&&i>=(d.bs|0));if(at<0)at=d.t.length;
  const k=d.t.findIndex((x,i)=>x===id&&!d.done[i]);if(k>=0){d.t.splice(k,1);d.done.splice(k,1);if(k<at)at--;}
  d.t.splice(at,0,id);d.done.splice(at,0,0);O.persist();runStep(at,1);}
T.pathFirst=pathFirst;
/* "something else": a few big tiles (math, the doors, together time); a door drills down to its buildings */
const SAYOTHER='בְּחַר מַשֶּׁהוּ, וּמַתְחִילִים אוֹתוֹ מִיָּד!';
/* #1002 at most 6 tiles: the calm door joins the create tile (its building is one tap inside); journey, city, kingdom and the jump world are no round buttons here any more (city: every building is behind a tile; jump world: a cabinet in the arcade; journey/kingdom: the math tile, then the world screen) */
const MIXED_CREATE='יוֹצְרִים וְנִרְגָּעִים';
function otherGroups(){const calm=T.GROUPS.find(x=>x.id==='calm');return T.GROUPS.filter(x=>x!==calm).map(x=>x.id==='create'&&calm?{...x,n:MIXED_CREATE,ids:x.ids.concat(calm.ids)}:x);}
/* #3179 a subject shows at most 3 topics (big pictures), never a long list: only buildings that exist and are reachable (a mission in the daily pool, or a peer hub that is on),
   the ones he has played least first, then the weaker by real attempts (#3180: plays, then accuracy of his first answers; #678 #1081), a stable order for ties. A subject with one topic shows one. */
/* #3180 [plays, accuracy] of a topic from its missions' records: a topic with no attempts has accuracy 1 (not weak: the default order decides); wrong answers lower it, the weaker comes first */
function topicWeight(recs){let n=0,a=0,w=0;recs.forEach(r=>{r=r||{};n+=r.n|0;a+=r.a|0;w+=r.w|0;});return [n,a?1-w/a:1];}
T.topicWeight=topicWeight;
function topicsFor(gr,pg){const ok=b=>b&&T.bState(b)==='on'&&(poolOf([b.id]).length||(b.acts.length>0&&b.acts.every(a=>a.peer)&&!(T.S().set.offA||{})[b.acts[0].id]));
  const tl=T.S().tl||{},w=b=>topicWeight(b.acts.map(x=>tl[x.id]));
  const all=gr.ids.map(bid=>T.BUILD.find(b=>b.id===bid)).filter(ok).map((b,i)=>({b,i,w:w(b)})).sort((x,y)=>x.w[0]-y.w[0]||x.w[1]-y.w[1]||x.i-y.i).map(x=>x.b);
  const pages=Math.ceil(all.length/3),p=pages>1?(pg|0)%pages:0;return Object.assign(all.slice(p*3,p*3+3),{more:pages>1?p+1:0});}/* .more = the page the "עוֹד" tile opens (only when there are more than 3 topics; it wraps to the first 3 again, so every building stays reachable, #1002 #3178) */
T.topicsFor=topicsFor;
function other(gr,pg){O.setScreen('sTal','meadow',gr?()=>other():()=>O.showMap());/* #356: a plain function, so the top bar shows the back arrow (not the home icon), like every screen */O.hud('');const say=SAYOTHER;const s=$('#sTal');s.innerHTML='';
  s.appendChild(h('div','whead',`<span class="gd">${gr?gr.e:'🔍'}</span><h1>${gr?gr.n:'מָה בָּא לְךָ?'}</h1>`));s.appendChild(h('div','sub',SAYOTHER));const g=h('div','dall');
  const add=(ic,n,c,fn,key)=>{const b=h('button','dcard',`<span class="dic">${ic}</span><b>${n}</b>`);b.style.setProperty('--dc',c);b.dataset.act='o:'+key;b.onclick=()=>{sfx.pop(3);fn();};g.appendChild(b);};
  /* #2208 a peer building (only a hub, no path missions) is not in the daily pool but is still a way in: it opens its hub straight away, back returns here */
  const peer=b=>b.acts.length>0&&b.acts.every(a=>a.peer&&T.bState(b)==='on'&&!(T.S().set.offA||{})[a.id]),openPeer=(b,g)=>b.acts[0].run(()=>other(g));
  const blds=x=>x.ids.map(bid=>T.BUILD.find(b=>b.id===bid)).filter(b=>b&&(poolOf([b.id]).length||peer(b)));
  /* #3241 free drawing, the gallery and free build are not in the daily pool: the tile of art / blocks opens that building's own menu, back returns here */
  const pickB=(b,g)=>peer(b)?openPeer(b,g):T.FREE_B.includes(b.id)?T.openBuilding(b,()=>other(g)):pickOther('b:'+b.id);
  if(gr){const tp=topicsFor(gr,pg);tp.forEach(b=>add(b.icon(),b.name,b.color,()=>pickB(b,gr),'b:'+b.id));if(tp.more){for(let i=tp.length;i<3;i++)g.appendChild(h('div','dcard dgap'));/* #4061 an empty slot keeps the "more" tile in the same place on every page */add('<span>➕</span>','עוֹד','#8a8f98',()=>other(gr,tp.more),'more:'+gr.id);}}
  else{if(nextLevel())add(`<span>${MATH.e}</span>`,MATH.n,MATH.c,()=>pickOther('math'),'math');
    else add(SPR.mount||SPR.tree,'מַסָּע','#d99a2b',()=>O.showJourney(),'journey');/* #1002 the world screen holds the kingdom, the times table and the teacher: its way in when there is no math level left */
    otherGroups().forEach(x=>{const bs=blds(x);if(bs.length)add(`<span>${x.e}</span>`,x.n,x.c,()=>bs.length>1?other(x):pickB(bs[0],x),'g:'+x.id);});
    add('<span>🤝</span>','מְשַׂחֲקִים עִם אַבָּא אוֹ אִמָּא','#e0794a',()=>pickOther('tog'),'tog');
    if(window.TAL_arcade)add('<span>🕹️</span>','אַרְקֵייד','#ff3fa4',()=>window.TAL_arcade(()=>other()),'arcade');}/* #3135 back from the hall shows the 6 tiles again, not home */
  s.appendChild(g);
  /* #2387 one tap back to the next daily step: the same big play as home (only when a step is open) */
  if(!gr){const t3=h('button','dmore','⏱️ <span>שָׁלוֹשׁ דַּקּוֹת</span>');t3.dataset.act='o:three';t3.onclick=()=>{sfx.pop(2);T.three();};s.appendChild(h('div','dpick')).appendChild(t3);}/* #2387 the 3-minute choice: not a tile (the tile limit), one short mission, no timer */
  {const d=T.S().set.noDaily?null:T.dailyEnsure(),k=d?d.done.findIndex(x=>!x):-1;const pd=d&&k<0&&!d.ch;if(!gr&&(k>=0||pd)){const rb=h('div','btnrow'),b=h('button','bigbtn',ICON.play+'<span>הַמְשֵׁךְ</span>');b.dataset.act='o:return';b.onclick=()=>{sfx.pop(3);if(k>=0)runStep(k);else startDay();};rb.appendChild(b);s.appendChild(rb);}}
  O.sayNow=T.spk(say)+T.choiceSay(s,'.dcard b,.door b,.bigbtn span');T.chLog(s);O.emit('other',s);}
/* #2387 the 3-minute choice: ONE short mission outside the path, no timer, no lock; its own result card goes back here (the free choice) */
T.three=function(){const d=T.dailyEnsure(),pl=id=>((T.S().tl[id]||{}).n|0)>0;let c=T.dailyPool().filter(x=>ACT[x]&&!d.t.includes(x)&&!(d.q||[]).includes(x));const f=c.filter(x=>!pl(x));if(f.length)c=f;
  if(!c.length){home();return;}const id=pick(c);window.__three=id;ACT[id].run(()=>other());};
/* #678 #1019 two big pictures and the friend: both are read aloud ("a, or b"), one tap starts, nothing else on the screen */
const TWO_SAY='מָה נַעֲשֶׂה עַכְשָׁו?';
function twoPick(opts,back){O.setScreen('sTal','meadow',back);O.hud('');const s=$('#sTal');s.innerHTML='';const pr=T.S().prof||{};
  s.appendChild(h('div','hstage',`<div class="hbub2" style="--fc:${pr.col||'#4fae4f'}">${TWO_SAY}</div><div class="hrow"><div class="hpair"><span class="hav bob">${O.AV()}</span><span class="hpet2 bob" style="animation-delay:-.7s">${T.friend()}</span></div></div>`));
  const g=h('div','two');shuffle(opts.slice()).forEach(o=>{const b=h('button','dcard',`<span class="dic">${o.ic}</span><b>${o.n}</b>`);b.style.setProperty('--dc',o.c);b.dataset.act=o.key;b.onclick=()=>{sfx.pop(3);o.fn();};g.appendChild(b);});
  s.appendChild(g);O.sayNow=T.spk(TWO_SAY)+T.choiceSay(g,'.dcard b');T.chLog(s);}
const mOpt=id=>({ic:ACT[id].icon(),n:ACT[id].name,c:ACT[id].b.color});
/* #678 after a finished mission: the next mission of the path or another one. The other one is a real mission that fits (#358: not the kind just played,
   the path mission still fits after it, a different building, never a second English a day); it takes the place of the path mission, so the path does not
   grow. A parent's step (rw:, tog:, ask:; real-world, together, break) is never offered against another mission (ACT has no entry for it). Math is a kind like the others for the quick-back rule (#3127), but its step is not in ACT either, so twoNext does not swap it. false = no choice, the caller goes on as before. */
function twoNext(k){const d=T.dailyEnsure(),A=d.t[k];if(!A||!ACT[A]||A==='en-day')return false;/* no ACT entry (math, rw:, tog:, ask:) = no swap */
  const pre=d.t.slice(0,k),en=x=>!!(ACT[x]&&ACT[x].b&&ACT[x].b.id==='eng'),hasEn=d.t.some(en),pl=id=>((T.S().tl[id]||{}).n|0)>0;
  let c=T.pathPool().filter(x=>!d.t.includes(x)&&!(d.q||[]).includes(x)&&!(hasEn&&en(x))&&!(window.CHESS&&CHESS.lead&&CHESS.lead(x)!==x)/* #6724 never a lesson that waits for its small step */&&T.fits(pre,x)&&(k+1>=d.t.length||T.fits(pre.concat(x),d.t[k+1])));/* B takes the place of A, so the step after B is d.t[k+1] */
  const far=c.filter(x=>ACT[x].b.id!==ACT[A].b.id);if(far.length)c=far;const fresh=c.filter(x=>!pl(x));if(fresh.length)c=fresh;
  if(!c.length)return false;const B=pick(c);
  twoPick([{...mOpt(A),key:'nx:'+A,fn:()=>runStep(k)},{...mOpt(B),key:'nx:'+B,fn:()=>{const dd=T.dailyEnsure();if(dd.t[k]===A&&!dd.done[k]){dd.t[k]=B;O.persist();}runStep(k);}}],O.showMap);return true;}
/* #1019 once a day the first tap on "something else" is two big pictures instead of the list: two kinds of mission (the quiet balancing picks, a kind not
   played for a while weighs more; never the kind he just played); a tap starts a mission of that kind at once. Back, and a second tap: the list, as before. */
function twoDay(){const d=T.dailyEnsure();if(d.f2||T.S().set.noDaily)return false;
  const last=d.t.filter((x,i)=>d.done[i]===1).pop(),ld=last?domOf(last):null;let ds=doms().filter(x=>x.id!==ld);if(ds.length<2)ds=doms();
  const two=wpick(ds,2);if(two.length<2)return false;d.f2=1;O.persist();/* once a day: used up only when the two are shown */
  twoPick(two.map(g=>({ic:`<span>${g.e}</span>`,n:g.n,c:g.c,key:'d:'+g.id,fn:()=>pickOther(g.id)})),O.showMap);return true;}
/* ---------- path steps ---------- */
function special(i,id){const [kind,k]=id.split(':');if(kind==='ask'){askScreen(i,id);return;}const isT=kind==='tog';const a=isT?TOG.find(x=>x.k===k):RW[k];
  const fin=()=>{const d=T.dailyEnsure();const j=i>=0&&d.t[i]===id?i:d.t.findIndex((x,n)=>x===id&&!d.done[n]);if(j>=0)d.done[j]=1;O.persist();};
  if(!a){fin();O.showMap();return;}
  const L=learned(),kid=isT?(typeof a.kid==='function'?a.kid(L):a.kid):a.t,par=isT?(typeof a.par==='function'?a.par(L):a.par):'';
  O.setScreen('sTal','meadow',O.showMap);T.hudT(isT?'🤝 זְמַן בְּיַחַד':'🏠 מְשִׂימָה בַּבַּיִת');const s=$('#sTal');s.innerHTML='';
  const box=h('div','tspec'+(isT?' tog':''),`<div class="tse bob">${a.e}</div><h1>${isT?a.n:'מְשִׂימָה בַּבַּיִת'}</h1><div class="lsent">${kid}</div>${isT?`<div class="tpar">להורה: ${par}</div>`:''}`);
  const row=h('div','btnrow');const b=h('button','bigbtn huge',`<span>${isT?'סִיַּמְנוּ':'סִיַּמְתִּי'} ✓</span>`);b.onclick=()=>{fin();O.celebrate();O.showMap();};row.appendChild(b);box.appendChild(row);s.appendChild(box);
  O.sayNow=T.spk(kid);O.later(D(400),()=>{if(box.isConnected)O.say(T.spk(kid));},'q');}
/* #3127 (a step he picked himself, chosen=1, is never a refusal) math and ask:/tog:/rw: steps have no mission runner: leaving them for home within QUICK_BACK_MS counts as a quick back, too */
let pathGo=null;function pathLeft(){const g=pathGo;pathGo=null;if(g&&T.quickBack(g.id,Date.now()-g.t0))O.persist();}
/* #6724 an open chess step on today's path is an offer of the game too: it follows the chess rule (CHESS.lead: the small step before a hard lesson).
   The small step open earlier in the path: the lesson waits in its slot; open later: the two swap; not open (also finished weakly today): it takes the slot. A slot is never skipped */
function chessLead(d){const C=window.CHESS;if(!d||!C||!C.lead)return;let ch=false;for(let i=0;i<d.t.length;i++){if(d.done[i])continue;const x=d.t[i],l=C.lead(x);if(l===x)continue;const j=d.t.findIndex((y,n)=>y===l&&!d.done[n]);if(j>=0&&j<i)continue;if(j>i)d.t[j]=x;d.t[i]=l;ch=true;}if(ch)O.persist();}
function runStep(i,chosen){const d=T.dailyEnsure();if(!chosen)chessLead(d);const id=d.t[i];pathGo=!chosen&&(id==='math'||/:/.test(id))?{id,t0:Date.now()}:null;if(window.FRIEND&&window.FRIEND.stepStart(i,()=>runBody(i,id,chosen)))return;/* #1571 the Mixer's opening holds the mission back until its button */runBody(i,id,chosen);}
function runBody(i,id,chosen){if(/:/.test(id)){special(i,id);return;}
  if(id==='math'){const lv=(window.FRIEND&&window.FRIEND.ezRep&&window.FRIEND.ezRep())||nextLevel();/* #411 'hard' -> that level again */if(!lv){O.showJourney();return;}if(O.pathLevel)O.pathLevel(lv.id);
    if(!O.save.story[lv.w.id+'-in'])O.showWorld(lv.w);else O.startLevel(lv);return;}
  /* #388: the result card's "continue" goes on to the next path mission; leaving before it is done goes home */
  const a=ACT[id];if(!a)return;const nDone=()=>T.dailyEnsure().done.filter(Boolean).length,n0=nDone(),t0=Date.now();
  /* #3127 (was #732) left in under QUICK_BACK_MS: moved to the end of the path, twice = the kind is hidden today */
  const slot=()=>{const x=T.dailyEnsure().t[i];return /^story-/.test(id)&&/^story-/.test(x||'')?x:id;};/* #3888 a story picked on the shelf now holds the slot: it is the one deferred */
  const quick=()=>{if(!chosen&&T.quickBack(slot(),Date.now()-t0))O.persist();};/* #3182 a step he picked himself (replay, practice again) is never a deferral */
  /* #833 the ‹ button / back gesture (O.navBack) after a finished mission goes home; only the result card's continue goes on */
  const back=()=>{if(nDone()>n0&&!O.navBack)nextStep(true);else{quick();O.showMap();}};back.home=1;
  if(/^story-/.test(id)&&!chosen){T.openStories(back,id);return;}/* #3396 a story step opens the story shelf (the existing list, unread first); a story he picked himself (chosen) still opens at once */
  a.run(back);}
window.TAL_step=runStep;
/* #388: the next path mission, straight away. A break / meal / topic screen that is due comes first; home only at the end of
   the path, when today's time is up (the time-up screen follows), or when he taps something else on that screen. */
let scrN=0;O.on('screen',()=>{scrN++;});
function nextStep(choice){const d=T.dailyEnsure(),left=T.limLeft?T.limLeft():null;
  if(T.S().set.noDaily||d.done.every(Boolean)||(left&&left.min<=0)){O.showMap();return;}
  const go0=()=>{chessLead(T.dailyEnsure());const k=T.dailyEnsure().done.findIndex(x=>!x);if(k<0)O.showMap();else if(!(choice&&twoNext(k)))runStep(k);};/* #678 after a mission: two to choose from */
  const go=()=>{if(T.typeInviteDue&&T.typeInviteDue())T.typeInvite(go0);else go0();};/* #1729 the friend invites him to type, up to 3 times a day, between missions */
  const H=T.health;if(!H||!H.check){go();return;}if(H.endNow)H.endNow();H.check();if(!H.blocking()){go();return;}
  const s0=scrN;let calm=0;const iv=setInterval(()=>{if(scrN!==s0){clearInterval(iv);return;}if(H.blocking()){calm=0;return;}if(++calm>=3){clearInterval(iv);go();}},250);}
T.nextStep=nextStep;
/* the day's story is the Mixer chase of story.js (#386): the save keeps chapter + scene, not the date */
const quest=()=>T.quest?T.quest():{e:'⛵',k:'⛵',a:'',z:''};
/* #266 the fixed clips of home and "something else" (for pregen) */
T.addChoices([MATH.n,'מַסָּע','עִיר','מַמְלָכָה','אַרְקֵייד',MIXED_CREATE,'מְשַׂחֲקִים עִם אַבָּא אוֹ אִמָּא','מַשֶּׁהוּ אַחֵר','עוֹד פַּעַם','עוֹד','הַמְשֵׁךְ','סוֹף הַסִּפּוּר']);
T.addSay(['בֹּקֶר טוֹב','צָהֳרַיִם טוֹבִים','עֶרֶב טוֹב'].map(x=>x+', {{KID_NAME_NIKUD}}! בְּמָה נְשַׂחֵק?').concat(['שָׁלוֹם {{KID_NAME_NIKUD}}! בּוֹא נַמְשִׁיךְ!','כָּל הַכָּבוֹד! עַכְשָׁו זְמַן חוֹפְשִׁי 🎈','סִיַּמְתָּ אֶת הַשְּׁבִיל! בּוֹא נִרְאֶה אֵיךְ נִגְמַר הַסִּפּוּר.',SAYOTHER,TWO_SAY]));
/* for the parent panel (no nikud) */
T.stepName=id=>{const P=T.plainHe;if(id==='math')return '🧮 שלב בחשבון';const [k,v]=String(id).split(':');
  if(k==='tog')return '🤝 יחד: '+P((TOG.find(x=>x.k===v)||{n:''}).n);if(k==='rw')return '🏠 משימה בבית: '+P((RW[v]||{t:''}).t);if(k==='ask')return '🏠 הפסקה מהמסך: '+((ASK.find(x=>x.k===v)||{p:''}).p);
  return ACT[id]?P(ACT[id].b.name)+' — '+P(ACT[id].name):id;};
/* end of the path: the day's story ends with a hint for tomorrow (no prize), then sometimes the friend suggests time together */
const SOLO_Z='כׇּל הַכָּבוֹד! עָשִׂיתָ הַיּוֹם הַרְבֵּה דְּבָרִים טוֹבִים!';T.addSay([SOLO_Z]);/* #3106 the meadow's day-done card: only 'today we did', no ship or new-journey claim */
function finale(d,q,solo){/* #997 solo = the Jump World's three gold doors: the same screen, but it neither claims the path's ending nor gives the day's pieces */if(!solo)d.claimed=1;/* #838 play log: the path is finished (missions done, path length), once per showing */!solo&&O.track&&O.track('pathend',{n:d.done.filter(x=>x===1).length,len:d.t.length});const SH=solo?null:window.SHIP,pc=SH?SH.award():null;/* #391 the day's ship piece */const BG=window.BAG,ar=BG&&pc?BG.award():null;/* #664 an artifact for the bag */const GD=solo?null:window.GARDEN,sk=GD&&GD.award?GD.award():null;/* #1024 the day's sticker (the day-end reward, no diamonds) */O.persist();q=quest();/* #386: the day ends with a short hint about tomorrow */const ov=$('#ov');ov.hidden=false;ov.innerHTML=`<div class="card qwin"><div class="qbig">${q.e}</div><h2>${solo?SOLO_Z:q.z}</h2>${SH?SH.cardHTML(pc):''}${ar?BG.cardHTML(ar):''}${sk!=null?GD.cardHTML(sk):''}</div>`;
  const after=()=>{if(solo){O.showMap();return;}if(!d.sg&&!d.t.some(x=>/^tog:/.test(x))){d.sg=1;O.persist();suggestTog();}else home();};
  const r=h('div','btnrow');const ok=h('button','bigbtn',ICON.play+'<span>יֶשׁ!</span>');ok.onclick=()=>{ov.hidden=true;if(SH)SH.offer(after);else after();};
  const mb=h('button','mybuild','🧱 <span>הַבִּנְיָן שֶׁלִּי</span>');const kg=()=>{if(!solo&&!d.sg&&!d.t.some(x=>/^tog:/.test(x))){d.sg=1;O.persist();suggestTog(()=>O.kingdom());}else O.kingdom();};mb.onclick=()=>{ov.hidden=true;if(SH&&!su)SH.offer(kg);else kg();};/* #3189 when the card has its own ship button, 'my build' goes straight to the build; otherwise the ship offer and the day's one-time 'play with Dad or Mom' suggestion (d.sg, per day) still come first, as after 'yes!' *//* #2372 a clear way into my build from the reward card */
  const su=!solo&&SH&&SH.canOffer()?h('button','shipuse','⛵ <span>'+SH.SHIPB+'</span>'):null;if(su)su.onclick=()=>{ov.hidden=true;SH.offer(after);};/* #3189 the second use of the gems, the ship; only when it can be paid */
  r.append(mb);if(su)r.append(su);r.append(ok);ov.firstChild.appendChild(r);O.celebrate(ov.firstChild);O.say(T.spk(solo?SOLO_Z:q.z)+(su?'\u2063'+T.spk(SH.USES):'')+(pc?'\u2063'+T.spk(SH.newSay(pc)):'')+(ar?'\u2063'+T.spk(BG.newSay(ar)):'')+(sk!=null?'\u2063'+T.spk(GD.newSay(sk)):''));}
function suggestTog(next){next=next||home;/* #2372 next: where both buttons go (home, or my build) */const pr=T.S().prof||{};const ov=$('#ov');ov.hidden=false;
  ov.innerHTML=`<div class="card"><div class="callp bob">${T.friend()}</div><h2>רוֹצֶה לְשַׂחֵק עִם אַבָּא אוֹ אִמָּא?</h2><div class="sub">לֵךְ לִשְׁאֹל אִם יֵשׁ לָהֶם זְמַן!</div></div>`;
  const r=h('div','btnrow');const no=h('button','bigbtn plain sm','<span>אַחַר כָּךְ</span>');no.onclick=()=>{ov.hidden=true;next();};
  const yes=h('button','bigbtn','🤝 <span>יֵשׁ לָהֶם זְמַן!</span>');yes.onclick=()=>{ov.hidden=true;addStep(togStep(true),true);next();};r.append(no,yes);ov.firstChild.appendChild(r);
  O.say('רוֹצֶה לְשַׂחֵק עִם אַבָּא אוֹ אִמָּא? לֵךְ לִשְׁאֹל אִם יֵשׁ לָהֶם זְמַן!');sfx.star(0);}
T.suggestTog=suggestTog;
T.dayDone=()=>finale(null,quest(),true);/* #997 the day-done screen, for the Jump World */
/* #677 the level map: the levels are the story's chapters (STORYMIX, save.mix), so an old save keeps its progress. The played ones are green stars,
   the current one glows; the last LMAP_N played are shown, the first at the bottom, along a winding road. Display only (replaying a played level
   and the locked levels ahead come next, #995 #996). The story door (#392) waits right after the current level: a tap, the friend says what opens it. */
const LMAP_N=2;
/* #995 replay: a played (green) level starts again with one tap. The friend says its name, then one mission of the kind of the level's first scene
   (a reading, thinking or English mission; for the numbers a math level he has already played). It runs OUTSIDE the path: no path step is
   started (FRIEND.stepStart(-1): the story does not move), and a mission that is still open in today's path is never used (finishing it would
   tick the path off). When it ends he goes home; the map, the path and the glowing level stay as they were. Nothing of the level's kinds
   fits (all open in the path, no played math level): any other mission that is not open, so a green level always starts something.
   Like any mission played outside the path, a finished replay joins daily.q (dailyMark), so it is not offered again today, and a replay that
   finishes a whole building earns its real-world mission as the next path step (checkRW), as anywhere. */
function replayLevel(ch){const M=window.STORYMIX,lvl=M&&M.SCRIPT[ch-1];if(!lvl)return;const d=T.dailyEnsure(),F=window.FRIEND;
  const open=id=>d.t.some((x,i)=>x===id&&!d.done[i]),back=()=>O.showMap();back.home=1;
  const run=(k,i)=>{if(!M.DID[k]||k==='math'){
      if(open('math'))return null;const off=T.S().set.offW||{},lv=O.ALLLV.filter(l=>O.stars(l.id)&&!off[l.w.id]);return lv.length?()=>O.startLevel(lv[(ch+i)%lv.length]):null;}
    const ids=T.dailyPool().filter(id=>M.topicOf(id)===k&&!open(id));return ids.length?()=>ACT[ids[(ch+i)%ids.length]].run(back):null;};
  const topics=lvl.sc.map(x=>x[2]);let go=null;for(let i=0;i<topics.length&&!go;i++)go=run(topics[i],i);
  if(!go){const ids=T.dailyPool().filter(id=>!open(id));if(ids.length)go=()=>ACT[ids[ch%ids.length]].run(back);}
  if(!go)return;if(F){F.stepStart(-1);F.goal(lvl.n);}go();}
/* #996 ahead of the glowing level: the next level (grey, locked: it opens when the missions of the level are done, so the story moves on) and, at the top,
   the goal (the end of the story). A tap on the locked level or the goal: the friend says why, softly (no error sound, the level does not start). */
function levelMap(d){const M=window.STORYMIX,m=h('div','lmap');if(!M)return m;const NC=M.SCRIPT.length,c=M.pos().c,lv=[];for(let i=Math.max(1,c-LMAP_N);i<=c;i++)lv.push(i);
  const dk=!d.claimed&&window.SHIP&&window.SHIP.door?window.SHIP.door():null,lk=c+1<NC?c+1:0,gl=c<NC?NC:0,top=(gl?1:0)+(lk?1:0)+(dk?1:0),n=lv.length+top;m.style.setProperty('--n',n);
  /* row r from the top: the goal, the locked level, the door, the current level, then the played ones going down; x zigzags around the current level */
  const pos=r=>({x:(r-top)%2?32:62,y:r*10+5});const pts=[];let r0=0;
  const put=(el,r)=>{const p=pos(r);el.classList.add('lnode',p.x<50?'lx':'rx');el.style.left=p.x+'%';el.style.setProperty('--r',r);pts.push(p);m.appendChild(el);return el;};
  const talk=t=>{sfx.pop(1);if(window.SHIP&&window.SHIP.talk)window.SHIP.talk(t);else O.say(T.spk(t));};
  const tap=(el,fn)=>{el.setAttribute('role','button');el.tabIndex=0;el.onclick=()=>{el.classList.remove('lwob');void el.offsetWidth;el.classList.add('lwob');fn();};el.onkeydown=ev=>{if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();el.click();}};};
  if(gl){const g=put(h('span','tgoal lgoal',`<span>🏰</span><small>${M.SCRIPT[NC-1].n}</small>`),r0++);g.setAttribute('aria-label',T.plainHe(M.SCRIPT[NC-1].n));tap(g,()=>talk(M.goalSay()));}
  if(lk){const el=put(h('div','lvl lock','🔒'),r0++);el.dataset.ch=lk;el.setAttribute('aria-label','נעול: '+T.plainHe(M.SCRIPT[lk-1].n));tap(el,()=>talk(M.lockSay(lk)));}
  /* #1021 the weekly trip: one round node on the left of the glowing level (same row, off the road), this week's place; a tap opens the trip (trip.js) */
  const tp=T.tripNow&&T.trip?T.tripNow():null;
  if(tp){const el=h('div','lnode ltrip',`<span aria-hidden="true">${tp.e}</span>`);el.style.left='14%';el.style.setProperty('--r',top);el.setAttribute('aria-label','טיול השבוע: '+T.plainHe(tp.n));tap(el,()=>{sfx.pop(3);T.trip(O.showMap);});m.appendChild(el);}
  if(dk){const g=put(h('span','tgoal sdoor',`<span>🚪</span><small>${dk.n}</small>`),r0++);g.setAttribute('role','button');g.onclick=()=>{sfx.pop(2);window.SHIP.talk(dk.say);};}
  lv.slice().reverse().forEach((ch,j)=>{const cur=ch===c,el=h('div','lvl'+(cur?' cur':' done'),cur?ICON.play:SPR.star);el.setAttribute('role','button');el.dataset.ch=ch;
    el.setAttribute('aria-label',T.plainHe(M.SCRIPT[ch-1].n));if(cur)el.setAttribute('aria-current','step');
    else{el.tabIndex=0;el.onclick=()=>{sfx.pop(3);replayLevel(ch);};el.onkeydown=ev=>{if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();el.click();}};}/* #995 a played level starts again with one tap */
    if(cur){el.tabIndex=0;el.onclick=()=>{const g=document.querySelector('#sHome [data-act="go"]');if(g)g.click();};el.onkeydown=ev=>{if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();el.click();}};}/* #2845 the glowing node does the same as the big play */
    put(el,j+top);});
  const seg=(a,b)=>`M${a.x} ${a.y}C${a.x} ${(a.y+b.y)/2} ${b.x} ${(a.y+b.y)/2} ${b.x} ${b.y}`,road=[];for(let i=1;i<pts.length;i++)road.push(seg(pts[i-1],pts[i]));
  m.insertAdjacentHTML('afterbegin',`<svg class="lroad" viewBox="0 0 100 ${n*10}" preserveAspectRatio="none" aria-hidden="true">${road.map((p,i)=>`<path d="${p}"${i<top?' class="next"':''} vector-effect="non-scaling-stroke"/>`).join('')}</svg>`);
  return m;}
/* #1018 the big play returns to exactly the last activity he left in the middle (today's day log: only its LAST line counts, and only when it is 'left in the middle' and the
   mission is not in daily.q; so a finish, an accidental tap, a parent skip / new day, a break or a quick exit (#732) goes on with the path). An open path step runs as a
   path step (the story and the friend as always); #2256: left early = the OTHER open step is offered (see resumeLast); outside the path nothing is resumed. */
function lastLeft(){const e=((O.save.alog||{})[O.today()]||{}).e||[],x=e[e.length-1];return x&&x[6]==='q'&&!(T.dailyEnsure().q||[]).includes(x[1])?x[1]:null;}
function resumeLast(){const id=lastLeft();if(!id)return false;const d=T.dailyEnsure();
  /* #2256 left early: the big play offers the OTHER choice, never the same mission or level at once. The next other open step goes first (a kind that fits before it if there is one;
     the left one stays open right after it); with none, a fresh mission that fits takes its place (the math level is the journey's own step: a mission goes in before it). Outside the path
     nothing is resumed: the path goes on. A deliberate replay is its own button. */
  const other=k=>{const op=d.t.map((x,i)=>i).filter(i=>!d.done[i]&&i!==k&&i>=(d.bs|0)),j=op.find(i=>i<k)!==undefined?op.find(i=>i<k):(op.find(i=>T.fits(d.t.slice(0,k),d.t[i]))??op[0]);
    if(j!==undefined){if(j>k){const x=d.t.splice(j,1)[0];d.done.splice(j,1);d.t.splice(k,0,x);d.done.splice(k,0,0);O.persist();runStep(k);}else runStep(j);return true;}
    const alt=T.pathPool().filter(x=>!d.t.includes(x)&&!(d.q||[]).includes(x));
    if(alt.length){const x=T.fitPick(d.t.slice(0,k),alt);if(d.t[k]==='math'){d.t.splice(k,0,x);d.done.splice(k,0,0);}else d.t[k]=x;O.persist();}runStep(k);return true;};
  if(/^lv:/.test(id)){const lv=O.ALLLV.find(l=>l.id===id.slice(3));if(!lv||(T.S().set.offW||{})[lv.w.id])return false;const k=d.t.findIndex((x,i)=>x==='math'&&!d.done[i]);return k>=0?other(k):false;}
  const a=ACT[id];if(!a||T.bState(a.b)!=='on'||(T.S().set.offA||{})[id])return false;
  const k=d.t.findIndex((x,i)=>x===id&&!d.done[i]);return k>=0?other(k):false;}
const FIRST_HINT='לוֹחֲצִים עַל הַכַּפְתּוֹר הַגָּדוֹל, וְהוֹלְכִים צַעַד אַחַר צַעַד.';/* #1077 the first start of home */
function home(){const S0=T.S();
  if(O.save.story.intro&&!S0.prof){T.profile(O.showMap);return;}
  O.setScreen('sHome','meadow',null);O.hud(`<div class="starcount">${SPR.star}<span>${O.totalStars()}</span></div>`);const s=$('#sHome');s.innerHTML='';
  const pr=S0.prof||{};const st=S0.set;const d=st.noDaily?null:T.dailyEnsure();chessLead(d);const q=quest();const nx=d?d.done.findIndex(x=>!x):-1;
  /* #634 no end of the day: once the path and its story ending are done, the next path's choice comes at once (new missions, never the same ones today) */
  if(d&&nx<0&&d.claimed&&d.ch){d.bs=d.t.length;d.ch=null;O.persist();}
  const pickDay=d&&nx<0&&!d.ch;
  /* #1077 the very first start (the guide has not run yet): ONE clear button and a spoken hint; "something else" comes back after the guide */
  const first=!!d&&!(S0.coach||{}).tour;
  /* The kid, his friend, and one sentence */
  /* #407 the start of the day (no step done yet): the friend remembers yesterday and tells what comes today ('' = no history) */
  const mem=d&&!d.done.some(Boolean)&&window.STORYMIX&&window.STORYMIX.dayStart?window.STORYMIX.dayStart():'';
  const say=!d?`${T.hello()}, {{KID_NAME_NIKUD}}! בְּמָה נְשַׂחֵק?`:mem?mem:pickDay?'שָׁלוֹם {{KID_NAME_NIKUD}}! בּוֹא נַמְשִׁיךְ!':nx>=0?`${q.e} ${q.a}`:'סִיַּמְתָּ אֶת הַשְּׁבִיל! בּוֹא נִרְאֶה אֵיךְ נִגְמַר הַסִּפּוּר.';
  s.appendChild(h('div','hstage',`${say?`<div class="hbub2" style="--fc:${pr.col||'#4fae4f'}">${say}</div>`:''}<div class="hrow"><div class="hpair" role="button" data-act="friend" aria-label="מָה אֶפְשָׁר לַעֲשׂוֹת כָּאן?"><span class="hav bob">${O.AV()}</span><span class="hpet2 bob" style="animation-delay:-.7s">${T.friend()}</span>${window.SHIP&&window.SHIP.held?window.SHIP.held():''}</div>${window.SHIP?window.SHIP.el():''}</div>`));
  s.querySelector('.hpair').onclick=()=>{sfx.pop(2);if(window.TOPIC)window.TOPIC.open();else tour();};
  if(window.BAG)BAG.mount(s);/* #664 the bag button + today's effect */
  if(window.MOM)MOM.mount(s);/* #680 the daily surprise + #1011 the riddle of the day: two small buttons */
  /* #677 the level map along the story and one big play: it starts the glowing current level (the next mission of the day's path; before a path is chosen,
     a new one); the free choice stays one tap away in "something else" */
  if(d){const card=h('div','today');card.appendChild(levelMap(d));const row=h('div','btnrow');
    if(pickDay||nx>=0){const go=h('button','bigbtn huge',ICON.play+'<span>הַמְשֵׁךְ</span>');go.dataset.act='go';go.onclick=()=>{sfx.pop(3);const run=()=>{if(resumeLast())return;if(pickDay)startDay();else runStep(nx);};if(T.typeInviteDue&&T.typeInviteDue())T.typeInvite(run);else run();};/* #1729 the typing invite can open the session too */row.appendChild(go);}
    else if(!d.claimed&&d.t.length){const c=h('button','bigbtn gold huge',`${q.e} <span>סוֹף הַסִּפּוּר</span>`);c.dataset.act='finale';c.onclick=()=>finale(d,q);row.appendChild(c);}
    if(row.children.length)card.appendChild(row);s.appendChild(card);
    if(!first){const more=h('button','dmore','🔍 <span>מַשֶּׁהוּ אַחֵר</span>');more.dataset.act='more';more.onclick=()=>{sfx.pop(2);if(!twoDay())other();};/* #1019 once a day: two big pictures instead of the list */s.appendChild(h('div','dpick')).appendChild(more);}}
  /* the round doors live inside "something else"; on home only when there is no daily path */
  if(!d)s.appendChild(doorsEl());
  if(window.AGAIN)window.AGAIN.button(s);
  O.sayNow=first?T.spk(say||'')+' '+T.spk(FIRST_HINT):say?T.spk(say)+T.choiceSay(s,'.dcard b,.dmore span,.door b,.bigbtn span,.againbtn b'):'';
  T.chLog(s);
  /* #1005 no parent button on the kid's home: the parent enters from the first screen (the start screen's parent card; a reload brings it back mid-day) */
}
function doorsEl(){const doors=h('div','doors2');
  const DOORS=[['journey','מַסָּע',SPR.mount||SPR.tree,'#d99a2b',()=>O.showJourney()],['city','עִיר',X.portal,'#6c4fc1',()=>T.openHub()],['king','מַמְלָכָה',SPR.tower,'#3a8fc4',()=>O.kingdom()]];
  if(window.TAL_arcade)DOORS.push(['arcade','אַרְקֵייד','<span style="font-size:46px;line-height:1">🕹️</span>','#ff3fa4',()=>window.TAL_arcade(O.showMap)]);
  if(window.TAL_jump)DOORS.push(['jump','עוֹלָם הַקְּפִיצוֹת','<span style="font-size:46px;line-height:1">🌳</span>','#4fae4f',()=>window.TAL_jump(O.showMap)]);   /* #669 */
  DOORS.forEach(([k,n,ic,c,fn])=>{const b=h('button','door '+k,`<span class="dico">${ic}</span><b>${n}</b>`);b.style.setProperty('--dc',c);b.dataset.act='d:'+k;b.onclick=()=>{sfx.pop(2);fn();};doors.appendChild(b);});
  return doors;}
window.TAL_home=function(g){pathLeft();const r=home(g);if(window.TRIO)setTimeout(()=>{T.limCheck&&T.limCheck();/* time already up: the lock shows now, not on the next 2 s tick */if(O.save.story.intro&&T.S().prof&&!$('#sHome').hidden&&$('#ov').hidden&&!TRIO.blocked())TRIO.first();},D(700));/* #1558 the first meeting (never behind a lock or the tour) */return r;};T.home=window.TAL_home;T.chooseDay=choose;T.newDay=newDay;T.otherDay=other;
/* the guide: points at the one thing to press, says it, then gets out of the way */
let coachEl=null;
function coach(target,text,key,times){if(!target||!target.isConnected||!$('#ov').hidden||!$('#dlg').hidden||document.querySelector('.tlock,.tour,.hlock,.trio'))return;const S0=T.S();S0.coach=S0.coach||{};const n=S0.coach[key]|0;if(n>=(times||1))return;S0.coach[key]=n+1;O.persist();if(O.evCoach)O.evCoach(key);/* #2306 logged when shown (the key only), no delay */
  uncoach();const pr=S0.prof||{};const el=h('div','coach',`<div class="cbub"><span class="cpet">${T.friend()}</span><span>${text}</span></div><div class="chand">👆</div>`);document.body.appendChild(el);coachEl=el;el._k=key;
  const place=()=>{if(!target.isConnected||!$('#ov').hidden||!$('#dlg').hidden||document.querySelector('.tlock')){uncoach();return;}const r=__zr(target),iw=innerWidth/__uz,ih=innerHeight/__uz;const hand=el.querySelector('.chand'),bub=el.querySelector('.cbub');
    hand.style.left=(r.left+r.width/2-22)+'px';hand.style.top=(r.bottom-8)+'px';const bw=Math.min(340,iw-24);bub.style.width=bw+'px';
    let top=r.bottom+48;if(top+90>ih){top=r.top-100;hand.classList.add('up');hand.style.top=(r.top-56)+'px';}else hand.classList.remove('up');
    bub.style.top=top+'px';bub.style.left=Math.max(12,Math.min(iw-bw-12,r.left+r.width/2-bw/2))+'px';};
  place();el._iv=setInterval(place,400);const off=()=>{if(coachEl===el)uncoach();};setTimeout(()=>{if(el.isConnected)document.addEventListener('pointerdown',off,{once:true,capture:true});},50);el._to=setTimeout(off,D(14000));
  O.later(D(400),()=>{if(el.isConnected)O.say(T.spk(text));},'coach');}/* #1444 not after the kid left this screen */
/* back = the friends visit (trio.js) covers the hint as it comes up: it was not seen, so it is not counted and the next home shows it (#6047) */
function uncoach(back){if(coachEl){if(back){const c=T.S().coach;if(c&&c[coachEl._k]>0){c[coachEl._k]--;O.persist();}}clearInterval(coachEl._iv);clearTimeout(coachEl._to);coachEl.remove();coachEl=null;}}
T.coach=coach;T.uncoach=uncoach;O.on('screen',()=>uncoach());
/* the first-time tour of home: the friend explains one thing at a time; tap anywhere to continue. Tapping the friend plays it again. */
function tour(){if(document.querySelector('.tour')||$('#sHome').hidden||!$('#ov').hidden)return;uncoach();const S0=T.S();S0.coach=S0.coach||{};const first=!S0.coach.tour;/* #1077 the first run is ONE step: the big button */S0.coach.tour=1;O.persist();
  const q=sel=>$('#sHome '+sel);const pr=S0.prof||{};
  const steps=[['.hpair','שָׁלוֹם! אֲנִי הֶחָבֵר שֶׁלְּךָ. לְחַץ בְּכָל מָקוֹם כְּדֵי לְהַמְשִׁיךְ.'],
    q('.today')?['.today .bigbtn','זֶה הַשְּׁבִיל שֶׁל הַיּוֹם. לוֹחֲצִים עַל הַכַּפְתּוֹר הַגָּדוֹל, וְהוֹלְכִים צַעַד אַחַר צַעַד.']
      :['.doors2','לוֹחֲצִים עַל דֶּלֶת, וּמַתְחִילִים!'],
    ['.dmore','רוֹצֶה מַשֶּׁהוּ אַחֵר? כָּאן יֵשׁ אֶת הַכֹּל. וְאִם תִּשְׁכַּח — לְחַץ עָלַי!']].filter(([sel])=>q(sel));
  if(first&&q('.today'))steps.splice(0,steps.length,['.today .bigbtn',FIRST_HINT]);
  const el=h('div','tour',`<div class="tspot"></div><div class="tbub"><span class="cpet">${T.friend()}</span><span class="tt"></span></div>`);document.body.appendChild(el);
  let i=-1;const spot=el.querySelector('.tspot'),bub=el.querySelector('.tbub');
  const end=()=>{if(!el.isConnected)return;el.remove();O.hush&&O.hush();};
  const next=()=>{i++;if(i>=steps.length||$('#sHome').hidden)return end();const [sel,text]=steps[i];const t=q(sel);if(!t)return next();
    t.scrollIntoView({block:'nearest'});const r=__zr(t),p=8,iw=innerWidth/__uz,ih=innerHeight/__uz;Object.assign(spot.style,{left:(r.left-p)+'px',top:(r.top-p)+'px',width:(r.width+2*p)+'px',height:(r.height+2*p)+'px'});
    bub.querySelector('.tt').innerHTML=text;const bw=Math.min(380,iw-24);bub.style.width=bw+'px';bub.style.left=Math.max(12,Math.min(iw-bw-12,r.left+r.width/2-bw/2))+'px';
    const below=r.bottom+p+14;bub.style.top='';bub.style.bottom='';if(below+130<ih)bub.style.top=below+'px';else bub.style.bottom=(ih-r.top+p+14)+'px';
    bub.classList.remove('pop');void bub.offsetWidth;bub.classList.add('pop');O.say(T.spk(text));};
  el.onclick=e=>{e.stopPropagation();sfx.pop(1);next();};el._end=end;next();}
T.tour=tour;O.on('screen',()=>{const t=document.querySelector('.tour');if(t)t._end();});
/* where the guide points the first times; each place has a short first-visit intro */
const later=f=>T.stay(document.body,f,D(700));/* #5928 not after he left the place it talks about */
const intro=(key,target,text,after)=>{if(!((T.S().coach||{})[key]|0))coach(target,text,key,1);else if(after)after();};T.intro=intro;
O.on('screen',id=>{if(id==='sHome')later(()=>{if($('#sHome').hidden||!$('#ov').hidden)return;if(!(T.S().coach||{}).tour){tour();return;}
  const b=$('#sHome .bigbtn.huge');if(b)coach(b,b.classList.contains('gold')?'כָּאן רוֹאִים אֵיךְ נִגְמַר הַסִּפּוּר!':'הַכַּפְתּוֹר הַגָּדוֹל מַמְשִׁיךְ בַּשְּׁבִיל!','home',1);});});
O.on('hub',s=>later(()=>{const b=s.querySelector('.gdoor');if(b)intro('i-city',b,'זֹאת עִיר הַכִּשְׁרוֹנוֹת! כָּאן קוֹרְאִים, חוֹקְרִים, יוֹצְרִים וְנִרְגָּעִים. בְּחַר דֶּלֶת!',()=>coach(b,'בְּחַר דֶּלֶת — וּבוֹא נְשַׂחֵק!','hub',2));}));
O.on('group',s=>later(()=>{const b=s.querySelector('.bld:not(.lockb)');if(b)coach(b,'לְחַץ עַל בִּנְיָן כְּדֵי לְהִכָּנֵס','group',2);}));
O.on('kingdomScene',sc=>later(()=>{const b=sc.querySelector('.bwgrid');if(b&&!$('#sKing').hidden&&$('#ov').hidden)intro('i-king',b,'זֹאת הַמַּמְלָכָה שֶׁלְּךָ! בַּיַּהֲלוֹמִים בּוֹנִים, וְהַכּוֹכָבִים פּוֹתְחִים קֻבִּיּוֹת חֲדָשׁוֹת.');}));
O.on('synced',()=>{if(!$('#sHome').hidden&&$('#ov').hidden&&!document.querySelector('.tour'))O.quiet(home);});/* #617: a change from another device redraws home silently */
/* a home button that is always in the same place */
(()=>{const bb=$('#btnBack');if(!bb)return;const hb=h('button','ibtn','');hb.id='btnHome';hb.innerHTML=ICON.home;hb.setAttribute('aria-label','בית');hb.title='הַבַּיִת';hb.hidden=true;hb.onclick=()=>{(O.hushSoft||O.hush)();sfx.pop(1);O.showMap();};($('#btnFwd')||bb).after(hb);/* #356: back, forward, home */
  O.on('screen',(id,back)=>{hb.hidden=id==='sStart'||id==='sHome'||back===O.showMap;});})();

/* #2387 every ambiguous control shows a state: tapped (pressed), loading (until the next screen), na (locked / disabled: a short shake, no action) */
(()=>{const SEL='.dcard,.door,.dmore,.bigbtn,.cab,.bld,.gdoor';const set=(el,v)=>{el.dataset.state=v;};const clr=()=>document.querySelectorAll('[data-state]').forEach(e=>{if(e.dataset.state!=='na')delete e.dataset.state;});
  const na=el=>el.disabled||el.classList.contains('lockb')||el.getAttribute('aria-disabled')==='true';
  addEventListener('pointerdown',ev=>{const el=ev.target.closest&&ev.target.closest(SEL);if(!el)return;if(na(el)){set(el,'na');setTimeout(()=>{if(el.dataset.state==='na')delete el.dataset.state;},600);return;}set(el,'tapped');},true);
  addEventListener('click',ev=>{const el=ev.target.closest&&ev.target.closest(SEL);if(el&&!na(el)){set(el,'loading');setTimeout(()=>{if(el.dataset.state==='loading')delete el.dataset.state;},1500);}},true);
  O.on('screen',clr);})();
})();
