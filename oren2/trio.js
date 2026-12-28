/* ===== THE BLOCK TRIO (#1558): three original block-world builders who visit the game and play with the friend =====
   Original characters only (nothing from any existing show, game or channel). Each has its own Chirp3-HD voice (not Kore, not the friend's).
   TRIO.first()      the first meeting, once ever (save.trio.met, synced): called when home is drawn; the trio arrives at once, each greets by name, he gives each a block
   TRIO.visit(next)  at a safe point (a result card's "continue"): a visit if one is due (about 10-15 min apart, never over a voice, never when the parent turned it off), then next()
   TRIO.SCENES       6 animated mini-movies; each needs one tap by him (8 s of nothing: it goes on by itself); each at most once a day, a new one on a new day
   TRIO.speakList() / voiceList()  every line with its voice (for the voice pregen)
   Parent setting: T.S().set.noTrio (on by default). Names: בּוֹנִי and גַּלִּי (owner's pick, #1580). */
(()=>{'use strict';const O=window.OREN,T=window.TAL;if(!O||!T)return;const {h,$}=O;const D=O.D||(x=>x);
const TR=window.TRIO={};
/* ---------- the three (names picked by the owner, #1580) ---------- */
const CH={
  g:{n:'גִּ׳ינְגִ׳י',voice:'he-IL-Chirp3-HD-Fenrir',hair:'#e0402a',skin:'#f2c9a0',top:'#3fae5a',legs:'#35507a',cap:null},
  b:{n:'בּוֹנִי',voice:'he-IL-Chirp3-HD-Charon',hair:'#6b4a2b',skin:'#e8b88a',top:'#f0902a',legs:'#5b5b6e',cap:'#ffd23f'},
  r:{n:'גַּלִּי',voice:'he-IL-Chirp3-HD-Zephyr',hair:'#2b2b3a',skin:'#d9a273',top:'#3a8fc4',legs:'#7a5a33',cap:'#8a5a2b'}};
const FV='he-IL-Chirp3-HD-Puck';                        /* the friend's own voice (#53), for his lines here */
/* a 8x10 block sprite: H hair/cap, S skin, K eyes, M mouth, T top, L legs */
const GRID=['.HHHHHH.','HHHHHHHH','HSSSSSSH','.SKSSKS.','.SSSSSS.','.SSMMSS.','.TTTTTT.','STTTTTTS','..LLLL..','..L..L..'];
function sprite(id,fall){const c=CH[id],P={H:c.cap||c.hair,S:c.skin,K:'#222',M:'#a23b3b',T:c.top,L:c.legs};let r='',i=0;
  GRID.forEach((row,y)=>[...row].forEach((ch,x)=>{if(ch==='.')return;let f=P[ch];if(ch==='H'&&c.cap&&y===0)f=c.hair;if(ch==='H'&&c.cap&&y===1)f=c.cap;
    r+=`<rect x="${x}" y="${y}" width="1.02" height="1.02" fill="${f}"${fall?` class="tbk" style="--d:${((i++%23)*.05+(9-y)*.03).toFixed(2)}s;--dx:${(x%3-1)*20}px"`:''}/>`;}));
  if(id==='g')r+='<rect x="0" y="2" width="1" height="1" fill="#e0402a"/><rect x="7" y="2" width="1" height="1" fill="#e0402a"/>';   /* his wild red hair at the sides */
  return `<svg viewBox="0 0 8 10" shape-rendering="crispEdges" aria-hidden="true">${r}</svg>`;}
/* ---------- the lines (kid text, full nikud; KID_NAME is the build's token) ---------- */
const KN='{{KID_NAME_NIKUD}}';
const HELLO={g:'הֵי '+KN+'! אֲנִי גִּ׳ינְגִ׳י, וַאֲנִי אוֹהֵב בְּדִיחוֹת!',b:'שָׁלוֹם '+KN+'! אֲנִי בּוֹנִי. בּוֹאוּ נִבְנֶה!',r:'הַיי '+KN+'! אֲנִי גַּלִּי, אוֹהֵב גְּבָהִים וְאוֹצָרוֹת!'};
const FIRST={open:'הַחֲבֵרִים הַחֲדָשִׁים הִגִּיעוּ!',ask:'תֵּן לְכָל אֶחָד קֻבִּיָּה!',thx:{g:'תּוֹדָה! הֶהֶה!',b:'קֻבִּיָּה מְצֻיֶּנֶת!',r:'וָאוּ, תּוֹדָה!'},fr:'אֵיזֶה כֵּיף! עַכְשָׁו כֻּלָּנוּ יַחַד!',bye:'נִתְרָאֶה בְּקָרוֹב!'};
/* a scene: cast speaks, he taps one of the choices (e = what is on the button), the result plays; def = the choice used when he does not tap */
const SCENES=[
 {id:'tower',prop:'tower',open:['b','בּוֹאוּ נִבְנֶה מִגְדָּל עִם הֶחָבֵר!'],ask:['b','שִׂים אֶת הַקֻּבִּיָּה הָאַחֲרוֹנָה!'],taps:[{e:'🧱'}],res:['g','הָהָה! הַמִּגְדָּל נָפַל! נִבְנֶה שׁוּב!'],fr:'הָהָה, זֶה הָיָה מַצְחִיק!',fx:'fall'},
 {id:'prank',prop:'pie',open:['g','יֵשׁ לִי בְּדִיחָה! לְמִי לְסַפֵּר אוֹתָהּ?'],ask:['g','בְּחַר מִי יִשְׁמַע!'],taps:[{e:'🧱',w:'b'},{e:'🧭',w:'r'},{e:'🐾',w:'f'}],res:['g','הָהָה! הַבְּדִיחָה הִצְחִיקָה אֶת כֻּלָּם!'],fr:'חָה חָה חָה! עוֹד אַחַת!',fx:'laugh',def:2},
 {id:'fire',prop:'sky',open:['r','כָּל הַכָּבוֹד! עָשִׂיתָ עֲבוֹדָה נִפְלָאָה!'],ask:['r','גַּע בַּשָּׁמַיִם וְנִרְאֶה זִקּוּקִים!'],taps:[{e:'✨'}],res:['b','וָאוּ! זִקּוּקִים שֶׁל קֻבִּיּוֹת!'],fr:'יָפֶה! יָפֶה!',fx:'fire'},
 {id:'chest',prop:'chest',open:['r','מָצָאתִי אוֹצָר בְּרֹאשׁ הָהָר!'],ask:['r','פְּתַח אֶת הַתֵּבָה!'],taps:[{e:'🧰'}],res:['g','וָאוּ! מִדְבֵּקָה חֲדָשָׁה בִּשְׁבִילְךָ!'],fr:'כֵּיף! מִדְבֵּקָה!',fx:'chest'},
 {id:'arcade',prop:'arcade',open:['r','הִגַּעְתִּי לָאַרְקֵייד הַכִּי גָּבוֹהַּ!'],ask:['r','בּוֹא נְשַׂחֵק יַחַד!'],taps:[{e:'🕹️'}],res:['b','יָאלְלָה לָאַרְקֵייד!'],fr:'בּוֹאוּ נְשַׂחֵק!',fx:'laugh',go:'arcade'},
 {id:'bridge',prop:'bridge',open:['b','צָרִיךְ גֶּשֶׁר עַל הַנַּחַל!'],ask:['b','שִׂים אֶת הַקֻּבִּיָּה הַיְרֻקָּה!'],taps:[{e:'🟩'}],res:['r','הַגֶּשֶׁר מוּכָן! אֲנִי חוֹצֶה!'],fr:'כָּל הַכָּבוֹד!',fx:'bridge'}];
const STICKERS=['🦕','🚀','🐉','🦄','🏰','🎈'];
TR.CHARS=CH;TR.SCENES=SCENES;TR.FIRST=FIRST;TR.HELLO=HELLO;TR.FV=FV;TR.sprite=sprite;
TR.voices=()=>Object.fromEntries(Object.keys(CH).map(k=>[k,CH[k].voice]));
const LINES=()=>[...Object.entries(HELLO).map(([c,t])=>[c,t]),...Object.entries(FIRST.thx).map(([c,t])=>[c,t]),['f',FIRST.open],['f',FIRST.fr],['g',FIRST.ask],['r',FIRST.bye],
  ...SCENES.flatMap(s=>[[s.open[0],s.open[1]],[s.ask[0],s.ask[1]],[s.res[0],s.res[1]],['f',s.fr]])];
TR.lines=()=>LINES().map(([c,t])=>({c,t,v:c==='f'?FV:CH[c].voice}));
TR.speakList=()=>[...new Set(LINES().map(x=>x[1]))];
TR.voiceList=()=>TR.lines();   /* {t,v}: each line with the voice it is said in */
/* ---------- state ---------- */
const NOW=()=>Date.now(),DAY=()=>new Date(NOW()-new Date().getTimezoneOffset()*6e4).toISOString().slice(0,10);
const st=()=>{const s=O.save;if(!s.trio||typeof s.trio!=='object')s.trio={};const t=s.trio;if(t.day!==DAY()){t.day=DAY();t.used=[];}return t;};
const on=()=>{try{return !T.S().set.noTrio&&!O.isParentPlay;}catch(e){return true;}};
const GAPMIN=10*6e4,GAPMAX=15*6e4;
TR.on=on;TR.state=()=>st();TR._setDue=t=>{st().due=t;};
let ov=null,run=0,timers=[];
TR.active=()=>!!(ov&&ov.isConnected);
/* a lock (time is up, a rest), the home tour or a question is on top: no trio now, and a running one stops (the same guard coach() uses) */
const blocked=()=>!!document.querySelector('.tlock,.hlock,.tour')||document.body.classList.contains('tlocked')||!!($('#dlg')&&!$('#dlg').hidden);
TR.blocked=blocked;
const after=(ms,fn,raw)=>{const r=run;timers.push(setTimeout(()=>{if(r!==run)return;if(blocked())return close();fn();},raw?ms:D(ms)));};
/* #2707 pace on the end of the speech: wait at least ms (the text is read), then until the voice queue is empty (at most 10 s more) */
const afterSay=(ms,fn)=>{let waited=0;const go=()=>{if(busy()&&waited<1e4){waited+=150;return after(150,go,1);}fn();};after(ms,go);};
const AUTO=()=>window.__trioAuto||8000;   /* ~8 s without a tap: it goes on by itself (not sped up by the test clock; a test sets __trioAuto) */
/* the sound follows the sound setting */
const snd=f=>{try{if((O.save.snd|0)<1||!O.audio||!O.audio())return;f(O.A.ctx.currentTime);}catch(e){}};
const sfxLand=()=>snd(t=>[60,64,67,72].forEach((n,k)=>O.tone(O.NT(n),t+k*.08,.12,{type:'square',vol:.07,lp:2500})));
const sfxPop=()=>snd(t=>{O.tone(O.NT(79),t,.08,{type:'triangle',vol:.1});O.tone(O.NT(86),t+.08,.14,{type:'triangle',vol:.1});});
const sfxBoom=()=>snd(t=>[84,88,91,96].forEach((n,k)=>O.tone(O.NT(n),t+k*.06,.12,{type:'square',vol:.05,lp:3000})));
/* a voice (or a bubble) is speaking or waiting: no visit now */
const busy=()=>{const q=window.__sq;return !!(q&&(q.cur||q.list.length));};
const said=[];TR.said=said;
function say(c,t){if(blocked())return;said.push({c,t});if(said.length>60)said.shift();const v=c==='f'?FV:CH[c].voice;O.say(T.spk(t),'he',0,v);
  if(ov){const b=ov.querySelector('.tbub');if(b){b.innerHTML='';b.appendChild(h('span','ttx',t));const rp=h('button','trep',O.ICON.say);rp.type='button';rp.setAttribute('aria-label','שְׁמִיעָה');   /* #2707 replay, like the other bubbles */
    rp.onclick=()=>{if(blocked())return;try{O.hush&&O.hush();}catch(e){}O.say(T.spk(t),'he',0,v);};b.appendChild(rp);b.className='tbub pop '+c;b.hidden=false;
    const e=ov.querySelector('.tch.'+c);if(e){b.style.left='0px';const w=b.offsetWidth,x=e.parentNode.offsetLeft+e.offsetLeft+e.offsetWidth/2-b.offsetLeft-b.clientLeft,tx=Math.max(18,Math.min(w-18,x));/* --tx counts from inside the border (#5583) */b.style.setProperty('--tx',tx+'px');/* a speaker beside the bubble: the bubble slides over to him, inside the screen */b.style.left=Math.max(10-b.offsetLeft,Math.min(ov.clientWidth-10-w-b.offsetLeft,x-tx))+'px';}}}}   /* the tail points at who speaks; offset sizes ignore the pop animation's scale (#5512) */
/* ---------- the overlay ---------- */
function build(cast){close(true);if(T.uncoach)T.uncoach(true);/* #6047 no hint bubble over the visit */O.musicLow(true);ov=h('div','trio');ov.setAttribute('role','dialog');ov.setAttribute('aria-label','חֲבֵרִים בָּאִים לְבַקֵּר');
  ov.innerHTML=`<button class="tskip" aria-label="דִּלּוּג">✕</button><button class="tsnd" aria-label="צְלִילִים"></button><div class="tsky"></div><div class="tprop"></div><div class="tbub" hidden></div><div class="trow">${cast.map(c=>`<div class="tch ${c}" data-c="${c}">${sprite(c,1)}</div>`).join('')}<div class="tch f" data-c="f">${T.friend?T.friend():O.PET().s()}</div></div><div class="ttaps"></div>`;
  document.body.appendChild(ov);ov.querySelector('.tskip').onclick=()=>close();
  const sb=ov.querySelector('.tsnd'),mb=$('#btnMusic'),sync=()=>{if(!mb)return;sb.innerHTML=mb.innerHTML;sb.title=mb.title;sb.setAttribute('aria-label',mb.title);sb.classList.toggle('off',mb.classList.contains('off'));};sync();   /* #2707 the top bar is under the overlay: its sound button again here */
  sb.onclick=()=>{if(mb)mb.click();sync();};return ov;}
function close(quiet){run++;timers.forEach(clearTimeout);timers=[];if(ov){ov.remove();ov=null;O.musicLow(false);}if(!quiet&&TR._done){const f=TR._done;TR._done=null;f();}}
const rain=()=>{if(!ov||O.RM())return;const cols=['#ffd23f','#3fae5a','#3a8fc4','#e0402a','#f0902a','#fff'];const s=ov.querySelector('.tsky');
  for(let i=0;i<26;i++){const d=document.createElement('i');d.className='tbc';d.style.cssText=`left:${(i*37)%100}%;background:${cols[i%6]};animation-delay:${(i%9)*.08}s`;s.appendChild(d);}};
const PROP={tower:'<div class="tw"><i></i><i></i><i></i><i></i></div>',pie:'<span class="tem">🥧</span>',sky:'<span class="tem">☁️</span>',chest:'<span class="tem tchest">🧰</span>',arcade:'<span class="tem">🕹️</span>',bridge:'<div class="tbr"><i></i><i></i><i class="gap"></i><i></i></div>'};
function enter(cast,then){ov.classList.add('in');sfxLand();rain();after(1700,then);}
function tapPhase(taps,onPick,defI){const box=ov.querySelector('.ttaps');box.innerHTML='';let done=0;
  const pick=(i,auto)=>{if(done||!ov)return;done=1;box.innerHTML='';if(!auto)sfxPop();onPick(i,auto);};
  taps.forEach((t,i)=>{const b=h('button','ttap',`<span>${t.e}</span>`);b.setAttribute('aria-label','גַּע');b.onclick=()=>pick(i,0);box.appendChild(b);});
  TR.pick=i=>pick(i==null?defI|0:i,0);after(AUTO(),()=>pick(defI|0,1),1);}   /* ~8 s of nothing: it goes on by itself */
function play(sc,next){TR._done=next;ov=build(['g','b','r']);ov.dataset.scene=sc.id;ov.querySelector('.tprop').innerHTML=PROP[sc.prop]||'';
  enter(['g','b','r'],()=>{say(sc.open[0],sc.open[1]);afterSay(2600,()=>{say(sc.ask[0],sc.ask[1]);ov.classList.add('ask');
    tapPhase(sc.taps,(i,auto)=>{ov.classList.remove('ask');ov.classList.add('fx-'+sc.fx);ov.dataset.pick=i;if(sc.go&&!auto)TR.went=true;sfxBoom();if(sc.fx==='fire')rain();
      if(sc.fx==='chest'){const s=STICKERS[(st().n|0)%STICKERS.length];st().st=(st().st||[]).concat(s).slice(-24);ov.querySelector('.tprop').innerHTML=`<span class="tem tsticker">${s}</span>`;}
      const w=sc.taps[i].w;if(w){const e=ov.querySelector('.tch.'+w);if(e)e.classList.add('hop');}
      say(sc.res[0],sc.res[1]);afterSay(2400,()=>{say('f',sc.fr);ov.querySelector('.tch.f').classList.add('hop');afterSay(2400,()=>close());});},sc.def|0);});});}
/* ---------- when ---------- */
const dayNum=()=>Date.parse(st().day+'T00:00:00Z')/864e5;   /* #2707 the same local day as the used-today list */
const sceneNow=()=>{const t=st(),dn=dayNum(),n=SCENES.length;for(let k=0;k<n;k++){const s=SCENES[(dn+k)%n];if(!(t.used||[]).includes(s.id))return s;}return null;};
TR.pick=null;TR.sceneNow=sceneNow;TR.dayNum=dayNum;
TR.due=()=>{const t=st();return on()&&!TR.active()&&!!t.met&&NOW()>=(t.due||0)&&!!sceneNow();};
TR.visit=next=>{next=typeof next==='function'?next:()=>{};
  if(!TR.due()||busy()||blocked()){return next();}
  const sc=sceneNow(),t=st();t.used.push(sc.id);t.n=(t.n|0)+1;t.due=NOW()+GAPMIN+Math.random()*(GAPMAX-GAPMIN);O.persist();
  TR.went=false;   /* the arcade invite: when he taps the joystick himself, the visit ends in the arcade */
  play(sc,()=>{if(TR.went&&window.TAL_arcade){TR.went=false;window.TAL_arcade(O.showMap);}else next();});
  return true;};
TR.first=()=>{const t=st();if(t.met||!on()||TR.active()||!T.S().prof||blocked())return false;
  t.met=1;   /* only now that it shows: behind a lock it waits for the next home */t.due=NOW()+GAPMIN+Math.random()*(GAPMAX-GAPMIN);O.persist();
  const cast=['g','b','r'];ov=build(cast);ov.dataset.scene='first';TR._done=null;
  enter(cast,()=>{let k=0;const hello=()=>{if(k>=3){return after(500,fin);}const c=cast[k];say(c,HELLO[c]);afterSay(2800,()=>{k++;hello();});};
    const fin=()=>{say('f',FIRST.open);afterSay(2200,()=>{say('g',FIRST.ask);ov.classList.add('ask');gave();});};
    const gave=()=>{const box=ov.querySelector('.ttaps');box.innerHTML='';let n=0;const got={};
      const one=c=>{if(got[c]||!ov)return;got[c]=1;n++;sfxPop();const e=ov.querySelector('.tch.'+c);e.classList.add('hop','has');say(c,FIRST.thx[c]);if(n>=3){box.innerHTML='';afterSay(2200,()=>{say('f',FIRST.fr);afterSay(2400,()=>{say('r',FIRST.bye);sfxBoom();rain();afterSay(2000,()=>close());});});}};
      cast.forEach(c=>{const b=h('button','ttap '+c,'<span>🧱</span>');b.dataset.c=c;b.setAttribute('aria-label','גַּע');b.onclick=()=>one(c);box.appendChild(b);});
      TR.give=one;after(AUTO(),()=>{cast.forEach(c=>one(c));},1);};   /* ~8 s of nothing: each gets his block by itself */
    hello();});
  return true;};
TR.skip=()=>close();
})();
