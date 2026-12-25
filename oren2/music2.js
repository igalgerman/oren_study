/* ===== MUSIC 2: play first, theory later (#615) — the music hall's activities =====
   First the play games that need no theory: high or low (bird / bear), copy the rhythm on a big drum, color memory
   (colored keys light up a growing melody) and my song (free play, then hear it back). Each note keeps one color.
   After GOOD good play rounds (2+ stars) the theory opens (later levels): reading notes on the staff, ear, rhythm
   values, melodies; see a note on the staff -> name it -> play it on the on-screen piano, in the same colors.
   Every activity has gradual levels; the kid always plays his current level and moves up with 2+ stars.
   Pure helpers (pitch, staff positions, engraving) work without the game, so the tests can check them in node. */
(()=>{'use strict';
/* ---------- pure music helpers ---------- */
const SOL=['דּוֹ','רֶה','מִי','פָה','סוֹל','לָה','סִי'];
const SC=[0,2,4,5,7,9,11];
const mod7=i=>((i%7)+7)%7;
const midiOf=i=>60+SC[mod7(i)]+12*Math.floor(i/7);      /* diatonic step -> MIDI; step 0 = middle C (C4 = 60) */
const freq=m=>440*Math.pow(2,(m-69)/12);                  /* equal temperament, A4 = 440 Hz */
const nameOf=i=>SOL[mod7(i)];
const CLEF={treble:{bot:2},bass:{bot:-10}};               /* step of the bottom line: E4 (treble) / G2 (bass) */
const GAP=12,TOP=40,BOT=TOP+4*GAP,INK='#23303b';          /* staff lines at y = 40,52,64,76,88 */
const yOf=(i,clef='treble')=>BOT-(i-CLEF[clef].bot)*GAP/2;
const stemUp=(i,clef='treble')=>i<CLEF[clef].bot+4;       /* below the middle line: stem up on the right; on/above: down on the left */
function ledgers(i,clef='treble'){const b=CLEF[clef].bot,t=b+8,out=[];for(let k=b-2;k>=i;k-=2)out.push(k);for(let k=t+2;k<=i;k+=2)out.push(k);return out;}
const BEATS={w:4,h:2,q:1,e:.5};
/* original clef drawings (simple strokes) */
const TREBLE=`<path d="M27 104 C28 112 38 112 37 102 L33 30 C32 19 41 13 43 23 C45 33 36 44 28 52 C18 62 15 76 22 85 C29 93 45 92 46 80 C47 70 38 64 31 68 C25 72 26 80 32 82" fill="none" stroke="${INK}" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"/><circle cx="28" cy="104" r="4" fill="${INK}"/>`;
const BASS=`<circle cx="21" cy="52" r="5.5" fill="${INK}"/><path d="M17 50 C18 36 46 34 47 54 C48 74 31 88 14 96" fill="none" stroke="${INK}" stroke-width="4" stroke-linecap="round"/><circle cx="56" cy="46" r="3.2" fill="${INK}"/><circle cx="56" cy="58" r="3.2" fill="${INK}"/>`;
/* one note: head on its line/space, ledger lines, stem on the correct side, flag for an unbeamed eighth */
function noteSVG(x,n,clef,one){const y=one?64:yOf(n.i,clef),c=n.col||INK,d=n.d||'q';let s=`<g class="m2n${n.cls?' '+n.cls:''}" data-k="${n.k==null?'':n.k}">`;
  if(!one)ledgers(n.i,clef).forEach(k=>{s+=`<line x1="${x-13}" x2="${x+13}" y1="${yOf(k,clef)}" y2="${yOf(k,clef)}" stroke="${INK}" stroke-width="2"/>`;});
  if(d==='w')s+=`<ellipse cx="${x}" cy="${y}" rx="10" ry="6.6" fill="${c}"/><ellipse class="hole" cx="${x}" cy="${y}" rx="4.4" ry="4.6" transform="rotate(-50 ${x} ${y})" fill="#fff"/>`;
  else{s+=`<ellipse cx="${x}" cy="${y}" rx="8" ry="5.8" transform="rotate(-20 ${x} ${y})" fill="${c}"/>`;if(d==='h')s+=`<ellipse class="hole" cx="${x}" cy="${y}" rx="5.6" ry="2.6" transform="rotate(-30 ${x} ${y})" fill="#fff"/>`;
    const up=one||stemUp(n.i,clef),sx=up?x+7.3:x-7.3,sy=up?y-40:y+40;s+=`<line x1="${sx}" x2="${sx}" y1="${y}" y2="${sy}" stroke="${c}" stroke-width="2.3"/>`;
    if(d==='e'&&!n.beam)s+=up?`<path d="M${sx} ${sy} C${sx+1} ${sy+9} ${sx+13} ${sy+13} ${sx+10} ${sy+28} C${sx+9} ${sy+19} ${sx+4} ${sy+15} ${sx} ${sy+12} Z" fill="${c}"/>`:`<path d="M${sx} ${sy} C${sx+1} ${sy-9} ${sx+13} ${sy-13} ${sx+10} ${sy-28} C${sx+9} ${sy-19} ${sx+4} ${sy-15} ${sx} ${sy-12} Z" fill="${c}"/>`;}
  return s+'</g>';}
const SP={w:70,h:56,q:44,e:36};
/* a staff: notes = [{i (step), d ('w','h','q','e'), col, k, beam:'s'|'e', bar (bar line after)}]
   o = {clef:'treble'|'bass', one (single line, rhythm only), time (4/4), end (final bar line), minW, cls} */
function staffSVG(notes,o={}){const clef=o.clef||'treble',one=!!o.one;let x=one?24:66;let body='';
  if(o.time){body+=`<text x="${x+8}" y="${one?57:60}" font-size="25" font-weight="900" font-family="Georgia,serif" text-anchor="middle" fill="${INK}">4</text><text x="${x+8}" y="${one?81:84}" font-size="25" font-weight="900" font-family="Georgia,serif" text-anchor="middle" fill="${INK}">4</text>`;x+=30;}
  const xs=[];notes.forEach((n,j)=>{const nx=x+16;xs.push(nx);body+=noteSVG(nx,n,clef,one);x+=SP[n.d||'q'];
    if(n.bar&&j<notes.length-1){body+=`<line x1="${x}" x2="${x}" y1="${one?52:TOP}" y2="${one?76:BOT}" stroke="${INK}" stroke-width="2"/>`;x+=14;}});
  notes.forEach((n,j)=>{if(n.beam==='s'&&notes[j+1]&&(one||stemUp(n.i,clef))){const y=(one?64:Math.min(yOf(n.i,clef),yOf(notes[j+1].i,clef)))-40;body+=`<rect x="${xs[j]+6.2}" y="${y}" width="${xs[j+1]-xs[j]+2.2}" height="6" fill="${n.col||INK}"/>`;}});
  let w=Math.max(x+(o.end?22:16),o.minW||0);const shift=!o.fill&&o.minW&&x+16<o.minW?(o.minW-x-16)/2:0;
  if(o.end)body+=`<line x1="${w-14}" x2="${w-14}" y1="${one?52:TOP}" y2="${one?76:BOT}" stroke="${INK}" stroke-width="2"/><rect x="${w-10}" y="${one?52:TOP}" width="5" height="${one?24:BOT-TOP}" fill="${INK}"/>`;
  let s=`<svg class="m2staff${o.cls?' '+o.cls:''}" viewBox="0 ${one?14:8} ${w} ${one?78:112}" data-w="${w}" aria-hidden="true">`;
  if(one)s+=`<line x1="6" x2="${w-6}" y1="64" y2="64" stroke="${INK}" stroke-width="2"/>`;
  else{for(let k=0;k<5;k++)s+=`<line x1="6" x2="${w-6}" y1="${TOP+k*GAP}" y2="${TOP+k*GAP}" stroke="${INK}" stroke-width="2"/>`;s+=clef==='bass'?BASS:TREBLE;}
  return s+`<g transform="translate(${shift},0)">${body}</g></svg>`;}
/* "2q 1q 0h | 2q 1q 0h" -> notes; numbers are steps (0 = middle C), bars marked with | */
function parseMel(str){const out=[];str.trim().split(/\s+/).forEach(t=>{if(t==='|'){if(out.length)out[out.length-1].bar=1;return;}const m=t.match(/^(-?\d+)([whqe])$/);if(m)out.push({i:+m[1],d:m[2]});});return out;}
const barBeats=notes=>{const bars=[];let cur=0;notes.forEach(n=>{cur+=BEATS[n.d];if(n.bar){bars.push(cur);cur=0;}});bars.push(cur);return bars;};
const onsets=pat=>{let t=0;return pat.map(d=>{const o=t;t+=BEATS[d];return o;});};
/* ---------- #615 play games: pure right/wrong logic ---------- */
/* one color per note, the same in every octave: do red, re orange, mi yellow, fa green, sol blue, la purple, si pink */
const NCOL=['#e53935','#f57c00','#e0b000','#43a047','#1e88e5','#7e57c2','#d81b60'];
const colOf=i=>NCOL[mod7(i)];
const rint=(rnd,a,b)=>a+Math.floor(rnd()*(b-a+1));
/* high or low: two different sounds; the gap (semitones) gets smaller by level */
const HLGAP=[[9,12],[5,7],[3,4]];
function hlPair(lv,rnd=Math.random){const [lo,hi]=HLGAP[Math.min(HLGAP.length,Math.max(1,lv))-1];const a=rint(rnd,60,69),g=rint(rnd,lo,hi);const up=rnd()<.5;const b=a+(up?g:-g);return {a,b,hi:b>a};}
/* copy the rhythm: clap times in beats, 2-4 claps, growing slowly */
const COPY=[[[0,1],[0,1,2],[0,2],[0,1,2]],[[0,1,2],[0,1,1.5],[0,.5,1.5],[0,1,3]],[[0,1,2,3],[0,.5,1,2],[0,1,1.5,2.5],[0,1,2,2.5]]];
/* right when he taps as many times as the friend and every tap is within tol (ms) of the rhythm, counted from his first tap */
function copyJudge(on,taps,tol){if(!taps||taps.length!==on.length)return false;return on.every((o,k)=>Math.abs((taps[k]-taps[0])-(o-on[0]))<tol);}
/* #2391 the same judgement, said as a word: 'ok' · 'early' (his taps came too soon after each other) · 'late' (too slow) · 'count' (not the same number of taps).
   Only the tap times are looked at; nothing is recorded (no microphone, no audio is stored). */
function copyFeel(on,taps,tol){if(!taps||taps.length!==on.length)return 'count';if(copyJudge(on,taps,tol))return 'ok';
  const d=on.reduce((a,o,k)=>a+((taps[k]-taps[0])-(o-on[0])),0);return d<0?'early':'late';}
/* color memory: 4 keys (do re mi sol); 'ok' = all repeated, 'more' = right so far, 'bad' = a wrong key */
const MEMKEYS=[0,1,2,4];
function memCheck(seq,taps){for(let k=0;k<taps.length;k++)if(taps[k]!==seq[k])return 'bad';return taps.length>=seq.length?'ok':'more';}
/* the melodies of one round: each is the one before plus one note (level 1 starts at 2 notes, level 3 at 4) */
function memSeqs(lv,rnd=Math.random){const n0=1+Math.min(3,Math.max(1,lv)),out=[];let s=[];while(s.length<n0-1)s.push(rint(rnd,0,MEMKEYS.length-1));
  for(let k=0;k<4;k++){let x;do x=rint(rnd,0,MEMKEYS.length-1);while(s.length&&x===s[s.length-1]&&rnd()<.7);s=s.concat(x);out.push(s);}return out;}
/* my song played back: notes [{m, t (ms)}] -> [{m, at (s from the start)}], pauses kept between 0.25 and 0.9 s */
function songPlan(notes){let at=0;return notes.map((n,k)=>{if(k)at+=Math.min(.9,Math.max(.25,(n.t-notes[k-1].t)/1000));return {m:n.m,at};});}
/* #3196 my rhythm: the start times (s) of the notes he played, 16 at most; saved when he listens to his song, played again by the instrument he builds */
const RMAX=16;
const rhythmOf=notes=>songPlan(notes).slice(0,RMAX).map(x=>Math.round(x.at*100)/100);
const cleanRhythm=r=>Array.isArray(r)&&r.length>=1&&r.length<=RMAX&&r.every((x,k)=>typeof x==='number'&&isFinite(x)&&x>=0&&x<=30&&(!k||x>r[k-1]))?r.slice():null;
const DEFAULT_RHYTHM=[0,.5,1,1.25,1.5,2.25];   /* nothing saved yet: a plain beat */
/* the parts of the instrument: what it is made of and how big; each pair of choices has its own sound */
const INSTR={parts:[
  {id:'body',opts:[{id:'wood',name:'עֵץ',pic:'🪵',type:'square',lp:1800,dur:.14},{id:'metal',name:'מַתֶּכֶת',pic:'🔔',type:'sine',lp:6000,dur:.6},{id:'skin',name:'עוֹר',pic:'🥁',type:'triangle',lp:900,dur:.28}]},
  {id:'size',opts:[{id:'small',name:'קָטָן',pic:'🐦',freq:520},{id:'big',name:'גָּדוֹל',pic:'🐻',freq:170}]}]};
function instrVoice(ids){const o=INSTR.parts.map((p,k)=>p.opts.find(x=>x.id===(ids||[])[k])||p.opts[0]);return {type:o[0].type,lp:o[0].lp,dur:o[0].dur,freq:o[1].freq};}
/* the rhythm played on the built instrument: one hit per beat, in the order of the rhythm */
const instrPlan=(rhythm,ids)=>{const v=instrVoice(ids);return (cleanRhythm(rhythm)||DEFAULT_RHYTHM).map(at=>({at,voice:v}));};
/* #1078 ear training, the high/low levels: the pitch gap (semitones) of the second sound; the first level is the easiest (nearly an octave), the later one is fine */
const EARGAP={'hl-big':[10,12],'hl-small':[2,4]};
const GOOD=3;   /* good play rounds that open the theory */
const ENG={SOL,SC,midiOf,freq,nameOf,yOf,stemUp,ledgers,CLEF,BEATS,staffSVG,parseMel,barBeats,onsets,TOP,BOT,GAP,NCOL,colOf,HLGAP,hlPair,EARGAP,COPY,copyJudge,copyFeel,MEMKEYS,memCheck,memSeqs,songPlan,GOOD,rhythmOf,cleanRhythm,INSTR,instrVoice,instrPlan,DEFAULT_RHYTHM};
if(typeof module!=='undefined'&&module.exports){module.exports=ENG;}
if(typeof window==='undefined')return;
window.MUSIC2={ENG};
const O=window.OREN,T=window.TAL;if(!O||!T)return;
const {h,$,rand,pick,shuffle,ICON}=O;const sfx=O.sfx,D=O.D;

/* ---------- levels ---------- */
const READ=[
  {pool:[0,1,2],opts:3,names:1},                 /* דּוֹ רֶה מִי */
  {pool:[0,1,2,3,4],opts:3,names:1},             /* דּוֹ עַד סוֹל */
  {pool:[2,3,4,5,6,7],opts:3,names:0},           /* עַד דּוֹ הַגָּבוֹהַּ */
  {pool:[0,1,2,3,4,5,6,7],opts:4,names:0},       /* כָּל הָאוֹקְטָבָה */
  {pool:[-7,-6,-5,-4,-3,-2,-1,0],opts:4,names:1,clef:'bass'}];
const QN=5;   /* #59: a round is about 5 questions (rhythm too: nq note questions + drum taps = QN, #555) */
const EAR=['hl-big','same','hl-small','which2','which3'];
const RHY=[{vals:['w','h','q'],nq:4,pats:[['q','q','q','q'],['h','h'],['q','q','h']]},
  {vals:['w','h','q'],nq:3,pats:[['q','q','h'],['h','q','q'],['q','h','q'],['w'],['h','h'],['q','q','q','q']]},
  {vals:['h','q','e'],nq:3,pats:[['q','e','e','q','q'],['e','e','q','h'],['q','q','e','e','q'],['e','e','e','e','h']]},
  {vals:['w','h','q','e'],nq:2,pats:[['e','e','q','e','e','q'],['h','e','e','q'],['q','e','e','h'],['e','e','e','e','q','q'],['q','q','e','e','q'],['e','e','q','q','q']]}];
const MEL=[
  {names:1,songs:['2q 1q 0h | 2q 1q 0h','0q 1q 2q 2q | 2q 1q 0h','0q 0q 1q 1q | 2h 0h']},
  {names:1,songs:['0q 1q 2q 3q | 4h 4h','4q 3q 2q 1q | 0w','0q 2q 4q 2q | 0h 0h']},
  {names:0,songs:['0q 1q 2q 0q | 0q 1q 2q 0q | 2q 3q 4h | 2q 3q 4h','2q 2q 3q 4q | 4q 3q 2q 1q | 0q 0q 1q 2q | 2q 1q 1h','4q 2q 2h | 3q 1q 1h | 0q 1q 2q 3q | 4q 4q 4h']},
  {names:0,songs:['0q 0q 4q 4q | 5q 5q 4h | 3q 3q 2q 2q | 1q 1q 0h','0q 1q 2q 3q | 4q 5q 6q 7q | 7w','7q 4q 2q 4q | 7q 4q 2h | 0q 2q 4q 7q | 7w']}];
const VALN={w:'שָׁלֵם',h:'חֲצִי',q:'רֶבַע',e:'שְׁמִינִית'},VALB={w:'4',h:'2',q:'1',e:'½'};
/* #615 the play games come first; good = good play rounds so far (theory opens at GOOD) */
const PLAY={hl:['mus3-hl','גָּבוֹהַּ אוֹ נָמוּךְ?',HLGAP.length],cp:['mus3-copy','חַקֵּה אֶת הַקֶּצֶב',COPY.length],mem:['mus3-mem','זִכְרוֹן הַצְּבָעִים',3],song:['mus3-song','הַשִּׁיר שֶׁלִּי',1]};
const ACTS={read:['mus2-read','קְרִיאַת תָּוִים',READ.length],ear:['mus2-ear','שְׁמִיעָה',EAR.length],rhy:['mus2-rhythm','קוֹרְאִים קֶצֶב',RHY.length],mel:['mus2-melody','מְנַגְּנִים מֵהַתָּוִים',MEL.length]};
const ALL=Object.assign({},PLAY,ACTS);
const ST=()=>{const s=T.S();s.m2=s.m2||{};for(const k in ALL)s.m2[k]=Math.min(ALL[k][2],Math.max(1,s.m2[k]|0));s.m2.good=s.m2.good|0;s.m2.mine=cleanRhythm(s.m2.mine);return s.m2;};
const theoryOpen=()=>ST().good>=GOOD;

/* ---------- sound (exact pitch through the game's own synth: O.NT = 440·2^((n-69)/12)) ---------- */
const play=(m,dur=.7,vol=1,at=0)=>{if(T.playMidi)return T.playMidi(m,dur,vol,at);if((O.save.snd|0)<1||!O.audio())return;O.tone(O.NT(m),O.A.ctx.currentTime+at,dur,{type:'triangle',vol:.2*vol,rel:.35,lp:3200});};
const drum=()=>{if(O.audio()&&(O.save.snd|0)>=1)O.noise(O.A.ctx.currentTime,.12,{ft:'lowpass',f:600,vol:.5});};
const click=hi=>{if(O.audio()&&(O.save.snd|0)>=1)O.tone(hi?1760:1320,O.A.ctx.currentTime,.03,{vol:.07,lp:6000});};

/* ---------- on-screen piano (one octave). Keys are the children of .chs so the shared test loop can press children[ans]. ---------- */
function keyboard(lo,names,onKey){const kb=h('div','chs mkb');const whites=[];for(let m=lo;m<=lo+12;m++)if(SC.includes((m-lo)%12))whites.push(m);
  whites.forEach(m=>{const st=SC.indexOf((m-lo)%12);const k=h('button','mw',names?`<span>${SOL[st]}</span>`:'');k.dataset.m=m;k.style.setProperty('--nc',NCOL[st]);k.onclick=()=>onKey(m,k);kb.appendChild(k);});
  whites.forEach((m,wi)=>{if(wi===whites.length-1||[4,11].includes((m-lo)%12))return;const k=h('button','mbk','');k.dataset.m=m+1;k.style.left=`calc(${(wi+1)/whites.length*100}% - 3.4%)`;k.onclick=()=>onKey(m+1,k);kb.appendChild(k);});
  kb.idx=m=>[...kb.children].findIndex(k=>+k.dataset.m===m);return kb;}
const flash=(k,c)=>{k.classList.remove('ok','bad');void k.offsetWidth;k.classList.add(c);setTimeout(()=>k.classList.remove(c),D(500));};

/* ---------- one runner for all four activities ---------- */
let CUR=null;
function lesson(key,qs,back){const [id,title,max]=ALL[key];const lvl=ST()[key];let i=0,err=0,gems=0,items=0;qs.forEach(q=>{items+=q.items||1;});
  O.setScreen('sTal','final',back);const s=$('#sTal');s.innerHTML='';const wrap=h('div','tq m2');s.appendChild(wrap);
  if(key==='rhy'&&window.LESSONS)s.appendChild(window.LESSONS.againBtn(rhyLessons(),back,()=>rhyRun(back)));
  if(key==='read'&&window.LESSONS)s.appendChild(window.LESSONS.againBtn('mus-staff',back,()=>readRun(back)));
  const sk=skAt(key,lvl);if(KN)KN.begin('music',()=>wrap.isConnected&&!s.hidden);
  const show=()=>{const q=qs[i];if(O.evQ)O.evQ(id+'|'+i+':'+q.k,{m:id,lv:lvl});/* #1924 question event: ids and numbers only */T.hudT(title,T.progressBar(i,qs.length));wrap.innerHTML='';T.setKey(null);CUR=KIND[q.k](q,wrap,(e,first,el)=>{if(KN&&(q.rv||sk))KN.hit(q.rv||sk.id,!!first);done(e,first,el);});};
  function done(e,first,el){if(O.evAns)O.evAns(!!first,{m:id,lv:lvl,tr:e|0});err+=e;const g=first?2:e>=2&&!el?0:1;if(g){gems+=g;O.addGems(g,el||wrap);O.floatText(el||wrap,'+'+g);}
    setTimeout(()=>{if(!wrap.isConnected)return;i++;if(i<qs.length)show();else finish();},D(e>=2?2200:1300));}
  function finish(){CUR=null;T.setKey(null);const st=err<=Math.max(1,items*.1)?3:err<=Math.max(3,items*.3)?2:1;const up=st>=2&&lvl<max;const m2=ST();if(up)m2[key]=lvl+1;if(KN)KN.end('music');
    /* #615 a good play round (not free play) counts toward the theory; the round that opens it says so */
    let opened=false;if(PLAY[key]&&key!=='song'&&st>=2){opened=m2.good===GOOD-1;m2.good++;O.persist();}
    const bonus=5+st*2;O.addGems(bonus);T.record(id,st);
    T.result({title:{read:'קוֹרֵא תָּוִים אַלּוּף!',ear:'אֹזֶן מְצֻיֶּנֶת!',rhy:'מְתוֹפֵף אַלּוּף!',mel:'נִגַּנְתָּ מֵהַתָּוִים!',hl:'אֹזֶן מְצֻיֶּנֶת!',cp:'מְתוֹפֵף אַלּוּף!',mem:'זִכָּרוֹן מְצֻיָּן!',song:'אֵיזֶה שִׁיר יָפֶה!'}[key],
      sub:opened?'פָּתַחְתָּ מִשְׂחֲקֵי תָּוִים חֲדָשִׁים!':key==='song'?'':m2[key]>lvl?`עָלִיתָ לְשָׁלָב ${m2[key]}!`:st>=2&&lvl===max?'סִיַּמְתָּ אֶת כָּל הַשְּׁלָבִים!':'',stars:st,gems:gems+bonus,back,again:()=>START[key](back)});}
  window.__quiz={get ans(){return CUR&&CUR.ans?CUR.ans():undefined;},get i(){return i;},get wrap(){return wrap;}};
  show();}

/* question kinds: each draws itself into wrap and calls done(errors, firstTry, element) once */
const KIND={
  choice(q,wrap,done){let tries=0,lock=false,wait=!!(q.play&&q.auto);/* #2351 the sound comes first: no answer counts before it has played */const card=h('div','prq tqc',q.pr);
    if(q.play){const pb=h('button','hintbtn',ICON.say+`<span>${q.playLbl||'הַשְׁמַע'}</span>`);pb.onclick=()=>{wait=false;q.play();};card.appendChild(pb);}
    wrap.appendChild(card);O.sayNow=q.say||T.plainHe(q.pr);if(T.rdQ&&!q.play)T.rdQ(q,card);
    const row=h('div','chs'+(q.opts.length===4?' g4':''));q.opts.forEach((op,k)=>{const b=h('button','chb tx '+(q.cls||''),op);b.onclick=()=>pickA(k,b);row.appendChild(b);});wrap.appendChild(row);
    if(q.play&&q.auto)O.later(D(400),()=>{if(card.isConnected){q.play();wait=false;}},'word');
    /* #1561 the help ladder: 1 a clue, 2 one option goes away, 3 a similar one, 4 the answer with a short explanation; the question ends there */
    const HB=window.HELP&&HELP.mc?HELP.mc(wrap,{row,ans:q.ans,clue:q.clue,explain:q.explain,reveal:()=>{if(lock)return;lock=true;if(q.after)q.after();done(2,false,null);}}):null;
    function pickA(k,b){if(lock||b.disabled||wait)return;
      if(k===q.ans){if(T.rdA&&!q.play)T.rdA(q,tries,b);lock=true;b.classList.add('ok');sfx.ok(tries);if(q.after)q.after();done(tries,!tries&&!(HB&&HB.step),b);return;}
      tries++;b.classList.add('bad');b.disabled=true;sfx.no();
      if(tries>=2||q.opts.length<=2){lock=true;row.children[q.ans].classList.add('show');if(q.after)q.after();/* #1734 the help pops up by itself only after 2 wrong answers; a 2-option question ends on the first, so its right card just lights up */if(HB&&tries>=2)HB.answer();done(Math.max(tries,2),false,null);}}
    return {q,ans:()=>q.ans,solve:()=>row.children[q.ans].click()};},
  /* see the note -> press it on the piano */
  piano(q,wrap,done){let tries=0,lock=false;const card=h('div','prq tqc',`${staffSVG([{i:q.i,d:'q',col:colOf(q.i)}],{clef:q.clef,minW:200})}<div class="qq">נַגֵּן אֶת הַתָּו הַזֶּה בַּפְּסַנְתֵּר.</div>`);wrap.appendChild(card);O.sayNow='נַגֵּן אֶת הַתָּו הַזֶּה בַּפְּסַנְתֵּר.';
    const target=midiOf(q.i);let HB=null;const kb=keyboard(q.clef==='bass'?48:60,q.names,(m,k)=>{play(m);if(lock)return;
      if(m===target){lock=true;flash(k,'ok');sfx.ok(tries);done(tries,!tries&&!(HB&&HB.step),k);return;}
      tries++;flash(k,'bad');if(tries>=2)end();});
    const end=()=>{lock=true;const c=kb.children[kb.idx(target)];c.classList.add('show');setTimeout(()=>play(target),D(500));if(HB)HB.answer();done(2,false,null);};
    wrap.appendChild(kb);keyMap(kb);
    /* #1561 the help ladder: 1-2 the generic hints, 3 ANOTHER note solved together (never this one), 4 its key glows, counted up from דּוֹ */
    if(window.HELP&&HELP.button)HB=HELP.button(wrap,{topic:'know',get ans(){return kb.idx(target);},example:()=>simNote(q.i,q.clef),
      answer:()=>{if(!lock)end();return `<div>${HELP.BT.ans}: <b class="hq-a">${nameOf(q.i)}</b></div><div class="hq-x">${countUp(q.i)}</div>`;}});
    return {ans:()=>kb.idx(target),solve:()=>kb.children[kb.idx(target)].click()};},
  /* a short melody on the staff, played note by note */
  melody(q,wrap,done){const notes=parseMel(q.song);let pos=0,err=0,miss=0,lock=false;
    const card=h('div','prq tqc m2mel');wrap.appendChild(card);
    const per=innerWidth<700?2:4;   /* bars per line: big enough to read on a phone */
    const draw=()=>{const rows=[];let row=[],bars=0;notes.forEach((n,j)=>{row.push(Object.assign({},n,{k:j,col:j<pos?'#2e8b3e':j===pos&&!lock?'#2f7fc0':null,cls:j===pos&&!lock?'cur':''}));if(n.bar){bars++;if(bars%per===0){rows.push(row);row=[];}}});if(row.length)rows.push(row);
      const svg=(r,ri,minW)=>staffSVG(r.map((n,j)=>Object.assign({},n,{bar:j<r.length-1?n.bar:0})),{time:ri===0,end:ri===rows.length-1,minW,fill:1});
      const maxW=Math.max(...rows.map((r,ri)=>+svg(r,ri).match(/data-w="([\d.]+)"/)[1]));
      card.innerHTML=rows.map((r,ri)=>svg(r,ri,maxW)).join('')+`<div class="qq">נַגֵּן אֶת הַתָּוִים לְפִי הַסֵּדֶר, מִשְּׂמֹאל לְיָמִין ➡️</div>`;};
    draw();O.sayNow='נַגֵּן אֶת הַתָּוִים לְפִי הַסֵּדֶר, מִשְּׂמֹאל לְיָמִין.';let HB=null;
    const tune=()=>{let t0=.5;notes.forEach(n=>{play(midiOf(n.i),.4*BEATS[n.d],.8,t0);t0+=.42*BEATS[n.d];});};
    const kb=keyboard(60,q.names,(m,k)=>{play(m,.45);if(lock)return;const t=midiOf(notes[pos].i);
      if(m===t){flash(k,'ok');pos++;miss=0;kb.querySelectorAll('.show').forEach(x=>x.classList.remove('show'));
        if(pos>=notes.length){lock=true;draw();sfx.ok(2);tune();done(err,!err&&!(HB&&HB.step),k);return;}draw();return;}
      err++;miss++;flash(k,'bad');if(miss>=2){if(HB&&!HB.step)HB.offer();else if(!HB||HB.step>=4)kb.children[kb.idx(t)].classList.add('show');}});
    wrap.appendChild(kb);keyMap(kb);
    /* #1561 the help ladder: 1 look at the blue (current) note, 2 the generic narrow-down, 3 ANOTHER note solved together (never this one, no key glows),
       4 the key he was stuck on glows and the whole tune plays by itself with the note names */
    if(window.HELP&&HELP.button)HB=HELP.button(wrap,{get ans(){return pos<notes.length?kb.idx(midiOf(notes[pos].i)):-1;},
      topic:'know',clue:()=>HM.mel,example:()=>pos<notes.length?simNote(notes[pos].i,'treble'):'',
      answer:()=>{if(!lock){const c=kb.idx(midiOf(notes[pos].i));lock=true;pos=notes.length;draw();kb.children[c].classList.add('show');tune();done(Math.max(err,2),false,null);}
        return `<div class="hq-x">${HM.tune} <b class="hq-a">${notes.map(n=>nameOf(n.i)).join(' ')}</b></div>`;}});
    return {ans:()=>pos<notes.length?kb.idx(midiOf(notes[pos].i)):undefined,solve:()=>{while(!lock)kb.children[kb.idx(midiOf(notes[pos].i))].click();}};},
  /* listen to the rhythm, then tap it on the drum */
  tap(q,wrap,done){const pat=q.pat,on=onsets(pat);let tries=0,taps=[],t0=0,phase='idle';const beat=60/72*1000;
    const notes=pat.map((d,j)=>({i:0,d,k:j,beam:d==='e'?(on[j]%1===0&&pat[j+1]==='e'?'s':on[j]%1?'e':0):0}));
    const card=h('div','prq tqc',`${staffSVG(notes,{one:true,time:true,end:true,cls:'m2rhy'})}<div class="qq">לְחַץ "הַתְחֵל". קֹדֶם תִּשְׁמַע אֶת הַקֶּצֶב, אַחַר כָּךְ תּוֹפֵף אוֹתוֹ.</div>`);
    const msg=h('div','lcap m2msg','');const dr=h('button','drum m2drum','🥁');const go=h('button','bigbtn',ICON.play+'<span>הַתְחֵל</span>');
    wrap.append(card,msg,dr,go);O.sayNow='לְחַץ הַתְחֵל. קֹדֶם תִּשְׁמַע אֶת הַקֶּצֶב, אַחַר כָּךְ תּוֹפֵף אוֹתוֹ.';
    const lit=j=>{const g=card.querySelector(`.m2n[data-k="${j}"]`);if(g){g.classList.add('now');setTimeout(()=>g.classList.remove('now'),D(beat*BEATS[pat[j]]*.8));}};
    const hit=()=>{dr.classList.remove('hit');void dr.offsetWidth;dr.classList.add('hit');drum();if(phase==='tap')taps.push(performance.now());};
    dr.onclick=hit;T.setKey(e=>{if(e.code==='Space'||e.key===' '){e.preventDefault();hit();}});
    const here=O.sameScr(),later=(f,ms)=>setTimeout(()=>{if(wrap.isConnected&&here())f();},D(ms));/* #1444 the beats stop when he leaves the screen */
    const judge=()=>{phase='idle';const tol=window.__fast?60:200;const used=new Set();let hits=0;
      on.forEach(o=>{const at=t0+o*D(beat);const k=taps.findIndex((t,j)=>!used.has(j)&&Math.abs(t-at)<tol);if(k>=0){used.add(k);hits++;}});
      const extra=taps.length-used.size;return hits===on.length&&extra===0;};
    const finishTry=good=>{if(good){msg.textContent='מְעֻלֶּה! בְּדִיּוּק בַּקֶּצֶב.';sfx.ok(1);done(tries,!tries,dr);return;}
      tries++;sfx.no();if(tries>=2){msg.textContent='לֹא נוֹרָא, נַמְשִׁיךְ.';done(2,false,null);return;}msg.textContent='כִּמְעַט! נַסֵּה שׁוּב.';go.disabled=false;};
    go.onclick=()=>{go.disabled=true;phase='demo';msg.textContent='הַקְשֵׁב...';
      on.forEach((o,j)=>later(()=>{lit(j);drum();},o*beat));
      for(let k=0;k<4;k++)later(()=>{click(k===0);msg.textContent=String(k+1);},(4+k)*beat+beat);
      later(()=>{phase='tap';taps=[];t0=performance.now();msg.textContent='עַכְשָׁו אַתָּה!';on.forEach((o,j)=>later(()=>lit(j),o*beat));},9*beat);
      later(()=>finishTry(judge()),9*beat+4.6*beat);};
    return {pat,solve:()=>{phase='idle';finishTry(true);}};},
  /* #615 copy the rhythm: the friend claps (the drum lights up), then the kid taps the same rhythm on the big drum; no count-in, he starts when he wants */
  copy(q,wrap,done){const beat=600,on=q.on;let tries=0,taps=[],phase='demo',idle=null;
    const card=h('div','prq tqc',`<div class="m2ear">👏</div><div class="qq">הַקְשֵׁב לַקֶּצֶב, וְתוֹפֵף אוֹתוֹ בְּדִיּוּק כָּךְ.</div>`);
    const again=h('button','hintbtn',ICON.redo+'<span>שׁוּב</span>');card.appendChild(again);
    const dots=h('div','m2dots',on.map(()=>'<i></i>').join(''));const msg=h('div','lcap m2msg','');const dr=h('button','drum m2drum m2big','🥁');
    wrap.append(card,dots,msg,dr);O.sayNow='הַקְשֵׁב לַקֶּצֶב, וְתוֹפֵף אוֹתוֹ בְּדִיּוּק כָּךְ.';
    const here=O.sameScr(),later=(f,ms)=>setTimeout(()=>{if(wrap.isConnected&&here())f();},D(ms));/* #1444 the beats stop when he leaves the screen */
    const bump=()=>{dr.classList.remove('hit');void dr.offsetWidth;dr.classList.add('hit');drum();};
    const dot=(j,c)=>{const d=dots.children[j];if(d)d.className=c||'';};
    const demo=()=>{phase='demo';taps=[];clearTimeout(idle);again.disabled=true;[...dots.children].forEach(d=>d.className='');msg.textContent='הַקְשֵׁב...';
      on.forEach((o,j)=>later(()=>{bump();dot(j,'on');},o*beat));
      later(()=>{phase='tap';again.disabled=false;[...dots.children].forEach(d=>d.className='');msg.textContent='עַכְשָׁו אַתָּה!';},on[on.length-1]*beat+beat);};
    const judge=()=>{clearTimeout(idle);if(phase!=='tap')return;phase='judge';const feel=copyFeel(on.map(o=>o*D(beat)),taps,Math.max(60,D(280))),good=feel==='ok';
      if(good){msg.textContent='מְעֻלֶּה! בְּדִיּוּק בַּקֶּצֶב.';sfx.ok(tries);done(tries,!tries,dr);return;}
      tries++;sfx.no();if(tries>=2){msg.textContent='לֹא נוֹרָא, נַמְשִׁיךְ.';done(2,false,null);return;}
      msg.textContent='כִּמְעַט! '+(feel==='early'?'הָיָה קְצָת מֻקְדָּם. ':feel==='late'?'הָיָה קְצָת מְאֻחָּר. ':'')+'הַקְשֵׁב שׁוּב.';later(demo,1200);};
    /* t: the tap time (ms), for the tests; a real tap uses the clock */
    const hit=t=>{bump();if(phase!=='tap')return;taps.push(t==null?performance.now():t);dot(taps.length-1,'ok');clearTimeout(idle);
      if(taps.length>=on.length)judge();else if(t==null)idle=setTimeout(()=>{if(wrap.isConnected)judge();},D(3*beat));};
    dr.onclick=()=>hit();again.onclick=()=>{if(phase==='tap')demo();};T.setKey(e=>{if(e.code==='Space'||e.key===' '){e.preventDefault();hit();}});
    later(demo,700);
    return {on,beat:D(beat),hit,get phase(){return phase;},solve:()=>{if(phase==='judge')return;phase='judge';clearTimeout(idle);msg.textContent='מְעֻלֶּה! בְּדִיּוּק בַּקֶּצֶב.';done(tries,!tries,dr);}};},
  /* #615 color memory: the colored keys light up and play a melody, the kid presses them in the same order */
  mem(q,wrap,done){const seq=q.seq,gap=650;let taps=[],err=0,phase='show';
    const card=h('div','prq tqc',`<div class="qq">הִסְתַּכֵּל וְהַקְשֵׁב, וְאָז לְחַץ בְּאוֹתוֹ סֵדֶר.</div>`);wrap.appendChild(card);O.sayNow='הִסְתַּכֵּל וְהַקְשֵׁב, וְאָז לְחַץ בְּאוֹתוֹ סֵדֶר.';
    const pads=h('div','chs m2pads');MEMKEYS.forEach((st,k)=>{const b=h('button','m2pad','');b.style.background=NCOL[st];b.onclick=()=>press(k);pads.appendChild(b);});wrap.appendChild(pads);
    const here=O.sameScr(),later=(f,ms)=>setTimeout(()=>{if(wrap.isConnected&&here())f();},D(ms));/* #1444 the beats stop when he leaves the screen */
    const light=k=>{const b=pads.children[k];b.classList.remove('lit');void b.offsetWidth;b.classList.add('lit');play(midiOf(MEMKEYS[k]),.45);setTimeout(()=>b.classList.remove('lit'),D(400));};
    const show=()=>{phase='show';taps=[];seq.forEach((k,j)=>later(()=>light(k),400+j*gap));later(()=>{phase='tap';},400+seq.length*gap);};
    function press(k){if(phase!=='tap')return;light(k);taps.push(k);const r=memCheck(seq,taps);if(r==='more')return;
      if(r==='ok'){phase='done';sfx.ok(err);done(err,!err,pads.children[k]);return;}
      err++;sfx.no();if(err>=2){phase='done';done(2,false,null);return;}show();}
    show();
    return {seq,get phase(){return phase;},get err(){return err;},ans:()=>phase==='tap'?seq[taps.length]:undefined,solve:()=>{if(phase!=='tap')return;while(phase==='tap')press(seq[taps.length]);}};},
  /* #615 my song: free play on big colored keys; after a few notes "listen" plays his song back, the keys lighting up */
  song(q,wrap,done){const KS=[0,1,2,4,5],notes=[];let lock=false;
    const card=h('div','prq tqc',`<div class="qq">נַגֵּן מָה שֶׁבָּא לְךָ, וְאָז תִּשְׁמַע אֶת הַשִּׁיר שֶׁלְּךָ.</div>`);wrap.appendChild(card);O.sayNow='נַגֵּן מָה שֶׁבָּא לְךָ, וְאָז תִּשְׁמַע אֶת הַשִּׁיר שֶׁלְּךָ.';
    const pads=h('div','m2pads m2song');KS.forEach((st,k)=>{const b=h('button','m2pad','');b.style.background=NCOL[st];b.onclick=()=>tap(k);pads.appendChild(b);});
    const go=h('button','bigbtn m2listen',ICON.play+'<span>הַשִּׁיר שֶׁלִּי</span>');go.hidden=true;wrap.append(pads,go);
    const light=k=>{const b=pads.children[k];b.classList.remove('lit');void b.offsetWidth;b.classList.add('lit');setTimeout(()=>b.classList.remove('lit'),D(300));};
    function tap(k){if(lock)return;light(k);const m=midiOf(KS[k]);play(m,.5);notes.push({m,t:performance.now(),k});if(notes.length>=4)go.hidden=false;if(notes.length>=16)listen();}
    function listen(){if(lock||!notes.length)return;lock=true;go.hidden=true;const pl=songPlan(notes),sp=window.__fast?1/15:1;ST().mine=rhythmOf(notes);O.persist();
      pl.forEach((x,j)=>{play(x.m,.5,1,x.at*sp);setTimeout(()=>{if(wrap.isConnected)light(notes[j].k);},x.at*sp*1000);});
      setTimeout(()=>{if(wrap.isConnected){sfx.ok(2);done(0,true,go);}},(pl[pl.length-1].at*sp+.6*sp)*1000);}
    go.onclick=listen;T.setKey(e=>{const k='ASDFG'.indexOf((e.code||'').replace('Key',''));if(k>=0&&!e.repeat){e.preventDefault();tap(k);}});
    return {notes,solve:()=>{while(notes.length<4)tap(notes.length%KS.length);listen();}};}};
/* computer keyboard: A S D F G H J K = white keys from the lowest */
function keyMap(kb){const ws=[...kb.querySelectorAll('.mw')];T.setKey(e=>{const k='ASDFGHJK'.indexOf((e.code||'').replace('Key',''));if(k>=0&&ws[k]&&!e.repeat){e.preventDefault();ws[k].click();}});}

/* #54 the help button texts (kid-facing) */
const HM={mel:'אֵיזֶה תָּו בָּא עַכְשָׁיו? הִסְתַּכֵּל עַל הַתָּו הַכָּחֹל.',ex:'בַּדֻּגְמָה הַזֹּאת הַתָּו הוּא',tune:'כָּךְ מְנַגְּנִים:',up:'סוֹפְרִים מִדּוֹ לְמַעְלָה:',down:'סוֹפְרִים מִדּוֹ לְמַטָּה:',
  hi:'הַצְּלִיל הַשֵּׁנִי גָּבוֹהַּ יוֹתֵר, כְּמוֹ לַעֲלוֹת בְּמַדְרֵגוֹת.',lo:'הַצְּלִיל הַשֵּׁנִי נָמוּךְ יוֹתֵר, כְּמוֹ לָרֶדֶת בְּמַדְרֵגוֹת.',
  hlClue:'הַקְשֵׁב שׁוּב: הַצְּלִיל הַשֵּׁנִי עוֹלֶה אוֹ יוֹרֵד?',same:'שְׁנֵי הַצְּלִילִים שָׁוִים בְּדִיּוּק.',diff:'הַצְּלִיל הַשֵּׁנִי שׁוֹנֶה מֵהָרִאשׁוֹן.',
  sameClue:'הַקְשֵׁב שׁוּב: הַאִם שְׁנֵי הַצְּלִילִים שָׁוִים?',whClue:'הַקְשֵׁב שׁוּב: כַּמָּה רָחוֹק הוּא מִדּוֹ?',
  w:'עִגּוּל רֵיק, בְּלִי מַקֵּל: תָּו שָׁלֵם, אַרְבַּע פְּעָמוֹת.',h:'עִגּוּל רֵיק עִם מַקֵּל: תָּו חֲצִי, שְׁתֵּי פְּעָמוֹת.',
  q:'עִגּוּל מָלֵא עִם מַקֵּל: תָּו רֶבַע, פְּעָמָה אַחַת.',e:'עִגּוּל מָלֵא, מַקֵּל וְדֶגֶל: שְׁמִינִית, חֲצִי פְּעָמָה.'};
window.HELP_TEXTS=(window.HELP_TEXTS||[]).concat(Object.values(HM));
/* "count up from do": דּוֹ · רֶה · מִי (or down for the bass notes) */
const countUp=i=>{const st=i>=0?1:-1,out=[];for(let k=0;k!==i+st;k+=st)out.push(nameOf(k));return `${i>=0?HM.up:HM.down} ${out.join(' · ')}`;};
/* #1561 help step 3 for piano and melody: ANOTHER note solved together, never this one: its neighbour one step nearer to דּוֹ, on its own staff,
   counted from דּוֹ only when the count does not pass this note's name (so never for a דּוֹ) */
const simNote=(i,clef)=>{const j=i>0?i-1:i<0?i+1:clef==='bass'?-1:1,st=j>=0?1:-1;let pass=j===0;for(let k=0;k!==j+st;k+=st)if(mod7(k)===mod7(i))pass=true;
  return `${staffSVG([{i:j,d:'q',col:colOf(j)}],{clef,minW:120,cls:'mini'})}<div>${HM.ex} <b>${nameOf(j)}</b>.${pass?'':' '+countUp(j)}</div>`;};

/* ---------- question sets per level ---------- */
const noteBtn=(i,clef)=>`<span class="m2opt">${staffSVG([{i,d:'q'}],{clef,minW:120,cls:'mini'})}<b>${nameOf(i)}</b></span>`;
function readQs(){const L0=READ[ST().read-1];const qs=[];let last=null;
  for(let n=0;n<QN;n++){const rv=rev('read'),L=rv?READ[rv.lv[1]-1]:L0;let i;do i=pick(L.pool);while(i===last&&L.pool.length>1);last=i;
    if(n%2===0){const right=nameOf(i);const names=[...new Set(L.pool.map(nameOf))].filter(x=>x!==right);const opts=shuffle([right,...shuffle(names).slice(0,L.opts-1)]);
      qs.push({k:'choice',pr:`${staffSVG([{i,d:'q',col:colOf(i)}],{clef:L.clef,minW:200})}<div class="qq">אֵיזֶה תָּו זֶה?</div>`,opts,ans:opts.indexOf(right),explain:countUp(i),after:()=>play(midiOf(i)),key:'r'+n,rv:rv&&rv.id});}
    else qs.push({k:'piano',i,clef:L.clef,names:L.names,rv:rv&&rv.id});}
  return qs;}
function earQs(){const kind=EAR[ST().ear-1];const qs=[];
  for(let n=0;n<QN;n++){
    if(kind==='hl-big'||kind==='hl-small'){const a=rand(60,67);const b=a+(Math.random()<.5?-1:1)*rand(...EARGAP[kind]);const opts=['גָּבוֹהַּ יוֹתֵר ⬆️','נָמוּךְ יוֹתֵר ⬇️'];
      qs.push({k:'choice',pr:`<div class="m2ear">🎵 🎵</div><div class="qq">הַקְשֵׁב לִשְׁנֵי צְלִילִים. הַשֵּׁנִי גָּבוֹהַּ יוֹתֵר אוֹ נָמוּךְ יוֹתֵר?</div>`,opts,ans:b>a?0:1,explain:b>a?HM.hi:HM.lo,clue:()=>{play(a,.6);play(b,.6,1,1.4);return HM.hlClue;},play:()=>{play(a,.6);play(b,.6,1,.8);},auto:1,playLbl:'שׁוּב',say:'הַקְשֵׁב לִשְׁנֵי צְלִילִים. הַשֵּׁנִי גָּבוֹהַּ יוֹתֵר אוֹ נָמוּךְ יוֹתֵר?',a,b});}
    else if(kind==='same'){const a=rand(60,69);const same=n%2===0?Math.random()<.5:Math.random()<.5;const b=same?a:a+(Math.random()<.5?-1:1)*rand(2,5);const opts=['אוֹתוֹ צְלִיל','צְלִיל אַחֵר'];
      qs.push({k:'choice',pr:`<div class="m2ear">🎵 🎵</div><div class="qq">הַקְשֵׁב לִשְׁנֵי צְלִילִים. אוֹתוֹ צְלִיל אוֹ צְלִיל אַחֵר?</div>`,opts,ans:same?0:1,explain:same?HM.same:HM.diff,clue:()=>{play(a,.6);play(b,.6,1,1.4);return HM.sameClue;},play:()=>{play(a,.6);play(b,.6,1,.8);},auto:1,playLbl:'שׁוּב',say:'הַקְשֵׁב לִשְׁנֵי צְלִילִים. אוֹתוֹ צְלִיל אוֹ צְלִיל אַחֵר?',a,b});}
    else{const pool=kind==='which2'?[0,4]:[0,2,4];const x=pick(pool);const opts=pool.map(i=>noteBtn(i));
      qs.push({k:'choice',pr:`<div class="m2ear">🎹</div><div class="qq">קֹדֶם דּוֹ, וְאַחֲרָיו תָּו סוֹדִי. אֵיזֶה תָּו הוּא?</div>`,opts,ans:pool.indexOf(x),cls:'m2pic',explain:countUp(x),clue:pool.length<3?()=>{play(60,.6);play(midiOf(x),.7,1,1.4);return HM.whClue;}:undefined,play:()=>{play(60,.6);play(midiOf(x),.7,1,1.1);},auto:1,playLbl:'שׁוּב',say:'קֹדֶם דּוֹ, וְאַחֲרָיו תָּו סוֹדִי. אֵיזֶה תָּו הוּא?',a:60,b:midiOf(x)});}}
  return qs;}
function rhyQs(){const L0=RHY[ST().rhy-1];const qs=[];
  for(let n=0;n<L0.nq;n++){const rv=rev('rhy'),L=rv?RHY[rv.lv[1]-1]:L0;const v=L.vals[n%L.vals.length];const byBeats=n>=L.vals.length;const opts=shuffle(L.vals.map(x=>byBeats?VALB[x]:VALN[x]));const right=byBeats?VALB[v]:VALN[v];
    qs.push({k:'choice',pr:`${staffSVG([{i:0,d:v}],{one:true,minW:160})}<div class="qq">${byBeats?'כַּמָּה פְּעָמוֹת נִמְשָׁךְ הַתָּו הַזֶּה?':'אֵיזֶה תָּו זֶה?'}</div>`,opts,ans:opts.indexOf(right),explain:HM[v],cls:byBeats?'m2num':'',key:'v'+n,rv:rv&&rv.id,play:()=>play(60,({w:4,h:2,q:1,e:.5}[v]||1)*.83),auto:1,playLbl:'שׁוּב'});}
  shuffle(L0.pats.slice()).slice(0,Math.max(0,QN-L0.nq)).forEach(p=>qs.push({k:'tap',pat:p}));
  return qs;}
/* #615 the play games' rounds: 5 high/low pairs, 4 rhythms to copy, 4 growing melodies, one song */
const HLO=['<span class="m2pe">🐦</span><b>גָּבוֹהַּ</b>','<span class="m2pe">🐻</span><b>נָמוּךְ</b>'];
function hlQs(){const lv=ST().hl;return Array.from({length:QN},()=>{const {a,b,hi}=hlPair(lv);
  return {k:'choice',pr:`<div class="m2ear">🎵 🎵</div><div class="qq">הַצְּלִיל הַשֵּׁנִי גָּבוֹהַּ כְּמוֹ צִפּוֹר, אוֹ נָמוּךְ כְּמוֹ דֹּב?</div>`,opts:HLO,ans:hi?0:1,cls:'m2pic m2hl',explain:hi?HM.hi:HM.lo,
    clue:()=>{play(a,.6);play(b,.6,1,1.4);return HM.hlClue;},play:()=>{play(a,.6);play(b,.6,1,.8);},auto:1,playLbl:'שׁוּב',say:'הַצְּלִיל הַשֵּׁנִי גָּבוֹהַּ כְּמוֹ צִפּוֹר, אוֹ נָמוּךְ כְּמוֹ דֹּב?',a,b};});}
function cpQs(){return shuffle(COPY[ST().cp-1].slice()).map(on=>({k:'copy',on}));}
function memQs(){return memSeqs(ST().mem).map(seq=>({k:'mem',seq}));}
function melQs(){const L=MEL[ST().mel-1];return L.songs.map(song=>({k:'melody',song,names:L.names,items:parseMel(song).length}));}
/* lesson cards before the first rhythm questions (#56): note lengths; eighths get their own lesson when they first appear */
const LN=window.LESSONS;
/* after the line is read: the note sounds for its length while one dot per beat lights up */
const beats=card=>{const ds=[...card.querySelectorAll('.lcbeats i')];const q=D(600);play(60,ds.length*.6*.95);
  ds.forEach((x,k)=>setTimeout(()=>{if(!card.isConnected)return;ds.forEach(y=>y.classList.remove('on'));x.classList.add('on');click(k===0);},k*q));
  setTimeout(()=>ds.forEach(y=>y.classList.remove('on')),ds.length*q+D(300));};
const lenCard=(d,t)=>({art:()=>`${staffSVG([{i:0,d}],{one:true,minW:160})}<div class="lcbeats">${'<i></i>'.repeat(BEATS[d])}</div>`,t,after:beats});
if(LN){LN.add('mus-len',{title:'כַּמָּה זְמַן נִמְשָׁךְ תָּו?',bg:'final',cards:[
    lenCard('w','זֶה תָּו שָׁלֵם: עִגּוּל רֵיק, בְּלִי מַקֵּל. הוּא אָרֹךְ: נִמְשָׁךְ אַרְבַּע פְּעָמוֹת.'),
    lenCard('h','זֶה תָּו חֲצִי: עִגּוּל רֵיק עִם מַקֵּל. הוּא נִמְשָׁךְ שְׁתֵּי פְּעָמוֹת.'),
    lenCard('q','זֶה תָּו רֶבַע: עִגּוּל מָלֵא עִם מַקֵּל. הוּא קָצָר: נִמְשָׁךְ פְּעָמָה אַחַת.')]});
  LN.add('mus-len8',{title:'תָּו חָדָשׁ: שְׁמִינִית',bg:'final',cards:[
    {art:()=>staffSVG([{i:0,d:'e'}],{one:true,minW:160}),t:'זוֹ שְׁמִינִית: עִגּוּל מָלֵא, מַקֵּל וְדֶגֶל. הִיא מְהִירָה: נִמְשֶׁכֶת חֲצִי פְּעָמָה.'},
    {art:()=>`<div class="lcrow">${staffSVG([{i:0,d:'e',beam:'s'},{i:0,d:'e',beam:'e'}],{one:true,minW:160})}<span class="lcarr">=</span>${staffSVG([{i:0,d:'q'}],{one:true,minW:160})}</div>`,t:'שְׁתֵּי שְׁמִינִיּוֹת יַחַד נִמְשָׁכוֹת כְּמוֹ רֶבַע אֶחָד.'}]});
  /* the staff before the first note-reading questions (#258): where do, re, mi sit */
  LN.add('mus-staff',{title:'אֵיפֹה יוֹשְׁבִים הַתָּוִים?',bg:'final',cards:[
    {art:()=>staffSVG([],{minW:240}),t:'אֵלֶּה חֲמִשָּׁה קַוִּים, וְקוֹרְאִים לָהֶם הַחֲמֻשָּׁה. כָּל תָּו יוֹשֵׁב עַל קַו אוֹ בֵּין שְׁנֵי קַוִּים.'},
    {art:()=>staffSVG([{i:0}],{minW:240}),t:'זֶה דּוֹ. הוּא יוֹשֵׁב מִתַּחַת לַחֲמֻשָּׁה, עַל קַו קָטָן מִשֶּׁלּוֹ.'},
    {art:()=>staffSVG([{i:0},{i:1},{i:2}],{minW:240}),t:'כָּל צַעַד לְמַעְלָה הוּא הַתָּו הַבָּא: דּוֹ, רֶה, מִי. מִי יוֹשֵׁב עַל הַקַּו הַתַּחְתּוֹן.'}]});}
/* #1078 the ear task, gentle first entry: the voice explains, ONE example plays (low, then high), then the first question; shown once */
if(LN)LN.add('mus-ear',{title:'מַקְשִׁיבִים לַצְּלִילִים',bg:'final',cards:[
    {art:()=>'<span class="lcpic">👂</span>',t:'בַּמִּשְׂחָק הַזֶּה מַקְשִׁיבִים לִשְׁנֵי צְלִילִים. אַחַר כָּךְ אוֹמְרִים אִם הַצְּלִיל הַשֵּׁנִי גָּבוֹהַּ יוֹתֵר אוֹ נָמוּךְ יוֹתֵר.'},
    {art:()=>'<span class="lcpic">🎵 ⬆️ 🎵</span>',t:'דֻּגְמָה: הַצְּלִיל הָרִאשׁוֹן נָמוּךְ, וְהַשֵּׁנִי גָּבוֹהַּ יוֹתֵר. הַקְשֵׁב!',after:()=>{play(60,.6);play(72,.8,1,.9);}}]});
/* what the kid knows (#57): reading notes and rhythm, each a ladder of skills over the activity's levels (lv = [from, to]) */
const KN=window.KNOW;
const skAt=(key,lvl)=>KN?KN.track('music',key).find(x=>lvl>=x.lv[0]&&lvl<=x.lv[1])||null:null;
const rev=key=>{const s=skAt(key,ST()[key]);return s?KN.review(s.id):null;};
if(KN)KN.area('music',{name:'מוזיקה',skills:[
    {id:'mus-len',track:'rhy',lv:[1,2],lesson:'mus-len'},{id:'mus-len8',track:'rhy',lv:[3,4],lesson:'mus-len8'},
    {id:'mus-read',track:'read',lv:[1,2]},{id:'mus-read2',track:'read',lv:[3,4]},{id:'mus-bass',track:'read',lv:[5,5]}],
  asks:[{id:'mus-len',q:'מכיר משכי תווים: שלם, חצי, רבע',skills:['mus-len']},{id:'mus-len8',q:'מכיר שמיניות',skills:['mus-len8']},
    {id:'mus-read',q:'קורא את התווים דו, רה, מי, פה, סול על החמשה',skills:['mus-read']},{id:'mus-read2',q:'קורא את כל תווי האוקטבה',skills:['mus-read2']}],
  /* known → the next skill's first level; 2 wrong in a row → the easier skill's last level; the parent's yes/no moves the level the same way */
  on:evs=>{const m2=ST();evs.forEach(x=>{const s=KN.skillOf(x.skill),key=s.track,nx=KN.core.near(s.id,1);
    if(x.e==='known'&&nx)m2[key]=Math.max(m2[key],nx.lv[0]);
    else if(x.e==='back')m2[key]=Math.min(m2[key],KN.skillOf(x.to).lv[1]);
    else if(x.e==='place')m2[key]=x.yes?Math.max(m2[key],nx?nx.lv[0]:s.lv[1]):Math.min(m2[key],s.lv[0]);});O.persist();}});
const rhyLessons=()=>['mus-len',...(RHY[ST().rhy-1].vals.includes('e')?['mus-len8']:[])];
const rhyRun=back=>lesson('rhy',rhyQs(),back);
const readRun=back=>lesson('read',readQs(),back);
const THEORY=['mus2-read','mus2-ear','mus2-rhythm','mus2-melody','mus-rhythm'];   /* mus-rhythm: the older drum round reads note symbols */
const START={inst:instrument,hl:back=>lesson('hl',hlQs(),back),cp:back=>lesson('cp',cpQs(),back),mem:back=>lesson('mem',memQs(),back),song:back=>lesson('song',[{k:'song'}],back),read:back=>LN?LN.first('mus-staff',back,()=>readRun(back)):readRun(back),ear:back=>LN&&/^hl-/.test(EAR[ST().ear-1])?LN.first('mus-ear',back,()=>lesson('ear',earQs(),back)):lesson('ear',earQs(),back)/* #1078 the explanation is about high / low: only on those levels */,rhy:back=>LN?LN.first(rhyLessons(),back,()=>rhyRun(back)):rhyRun(back),mel:back=>lesson('mel',melQs(),back)};

/* #3196 build an instrument from a few parts; it plays back the rhythm he made in "my song" (no score: hearing it is the reward) */
function instrument(back){O.setScreen('sTal','final',back);const s=$('#sTal');s.innerHTML='';T.hudT('כְּלִי הַנִּגּוּן שֶׁלִּי');T.setKey(null);
  const wrap=h('div','tq m2');s.appendChild(wrap);O.sayNow='בְּחַר חֲלָקִים וּבְנֵה כְּלִי. אַחַר כָּךְ לְחַץ נַגֵּן וְתִשְׁמַע אֶת הַקֶּצֶב שֶׁלְּךָ.';
  const pick=INSTR.parts.map(p=>p.opts[0].id);const view=h('div','m2ipic','');const rows=h('div','m2irows');const go=h('button','bigbtn m2listen',ICON.play+'<span>נַגֵּן</span>');wrap.append(view,rows,go);
  const here=O.sameScr(),sp=window.__fast?1/15:1;let busy=false,played=false;
  const hit=v=>{if((O.save.snd|0)<1||!O.audio())return;O.tone(v.freq,O.A.ctx.currentTime,v.dur,{type:v.type,vol:.25,rel:.1,lp:v.lp});};
  const draw=()=>{view.innerHTML=INSTR.parts.map((p,k)=>`<span>${p.opts.find(o=>o.id===pick[k]).pic}</span>`).join('');
    [...rows.children].forEach((r,k)=>[...r.children].forEach(b=>b.classList.toggle('sel',b.dataset.id===pick[k])));};
  INSTR.parts.forEach((p,k)=>{const r=h('div','m2irow');p.opts.forEach(o=>{const b=h('button','bigbtn blue sm',`<span aria-hidden="true">${o.pic}</span><span>${o.name}</span>`);b.dataset.id=o.id;
    b.onclick=()=>{if(busy)return;pick[k]=o.id;draw();hit(instrVoice(pick));};r.appendChild(b);});rows.appendChild(r);});
  const bump=()=>{view.classList.remove('hit');void view.offsetWidth;view.classList.add('hit');};
  go.onclick=()=>{if(busy)return;busy=true;go.disabled=true;const pl=instrPlan(ST().mine,pick),mine=window.__instr;window.__instr.plan=pl;
    pl.forEach(x=>setTimeout(()=>{if(!wrap.isConnected||!here())return;hit(x.voice);bump();mine.played.push(x.at);},x.at*sp*1000));
    setTimeout(()=>{if(!wrap.isConnected)return;busy=false;go.disabled=false;sfx.ok(2);if(!played){played=true;T.record('mus3-inst',3);}},(pl[pl.length-1].at*sp+.7*sp)*1000);};
  draw();window.__instr={pick,plan:null,played:[],go:()=>go.click()};}
/* ---------- registration + parent info ---------- */
const INST_ACT=['mus3-inst','בּוֹנִים כְּלִי נִגּוּן'];
const ICONS={inst:()=>'<span style="font-size:34px">🪘</span>',hl:()=>'<span style="font-size:34px">🐦🐻</span>',cp:()=>'<span style="font-size:34px">🥁</span>',mem:()=>`<span class="m2ico">${MEMKEYS.map(st=>`<i style="background:${NCOL[st]}"></i>`).join('')}</span>`,song:()=>'<span style="font-size:34px">🎹</span>',read:()=>staffSVG([{i:4,d:'q'}],{minW:96,cls:'mini'}),ear:()=>'<span style="font-size:34px">👂</span>',rhy:()=>staffSVG([{i:0,d:'e',beam:'s'},{i:0,d:'e',beam:'e'},{i:0,d:'q'}],{one:true,cls:'mini'}),mel:()=>staffSVG([{i:0,d:'q'},{i:2,d:'q'},{i:4,d:'q'}],{cls:'mini'})};
const actList=()=>[...Object.keys(ALL),'inst'].map(k=>({id:(ALL[k]||INST_ACT)[0],name:(ALL[k]||INST_ACT)[1],icon:ICONS[k],run:START[k],avail:k==='mel'?()=>theoryOpen()&&((T.S().tl['mus2-read']||{}).s|0)>0:ACTS[k]?theoryOpen:undefined}));
const SKILLS={'קריאת תווים':['mus2-read','mus2-melody'],'שמיעה':['mus2-ear'],'קצב':['mus2-rhythm']};
let reg=false;
/* the new activities replace the hall's older note-name / note-length / ear quizzes (they stay in T.ACT, so old records still count) */
const RETIRE=['mus-notes','mus-dur','mus-ear'];
function register(building){if(reg)return;reg=true;const acts=actList();const hall=T.BUILD.find(b=>b.id==='music');
  if(hall){hall.acts=hall.acts.filter(a=>!RETIRE.includes(a.id));RETIRE.forEach(id=>{if(T.ACT[id])T.ACT[id].noDaily=1;});/* #2351 not offered by the daily path either */const add=acts.filter(a=>!T.ACT[a.id]);add.forEach(a=>{T.ACT[a.id]=a;a.b=hall;});
    /* #615 play games first, then the rest; theory last, closed until GOOD good play rounds */
    const old=T.ACT['mus-rhythm'];if(old&&!old.avail)old.avail=theoryOpen;
    const play=add.filter(a=>!THEORY.includes(a.id)),rest=hall.acts.filter(a=>!THEORY.includes(a.id)),th=[...add.filter(a=>THEORY.includes(a.id)),...hall.acts.filter(a=>THEORY.includes(a.id))];
    hall.acts=[...play,...rest,...th];hall.blurb='מַקְשִׁיבִים, מְתוֹפְפִים וּמְנַגְּנִים.';}
  else (building||T.building)({id:'music',name:'אוּלַם הַמּוּזִיקָה',color:'#b8860b',bg:'final',icon:()=>T.X.note,acts});}
/* for the parent panel: one row per skill (plain text, no nikud) */
function skills(){const tl=T.S().tl,m2=ST();const lv={'קריאת תווים':m2.read,'שמיעה':m2.ear,'קצב':m2.rhy};
  return Object.entries(SKILLS).map(([name,ids])=>({name,ids,stars:ids.reduce((a,id)=>a+((tl[id]||{}).s|0),0),max:ids.length*3,plays:ids.reduce((a,id)=>a+((tl[id]||{}).n|0),0),level:lv[name]}));}
Object.assign(window.MUSIC2,{register,skills,SKILLS,START,ST,READ,EAR,RHY,MEL,play,rhyQs,readQs,earQs,PLAY,THEORY,theoryOpen,
  KIND,setLevel:(k,n)=>{ST()[k]=n;O.persist();},solve:()=>CUR&&CUR.solve&&CUR.solve()});
Object.defineProperty(window.MUSIC2,'cur',{get:()=>CUR});
})();
