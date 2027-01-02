/* ===== THE FRIEND ON ACTIVITY SCREENS + THE DAY'S PATH STRIP (injected into index.html by build) =====
   One small friend in the corner of activity screens, with a speech bubble:
     FRIEND.onCorrect(ctx)  the 'right' event: its fixed sound + a line that names what he did (per kind of task), a little hop
     FRIEND.onWrong(ctx)    the 'wrong' event: its fixed sound, a sad tilt, and it hands over to the help button (#54)
     FRIEND.question(q,card,o) a picture that stands for a word: the word is said (q.word), tapping the picture says it again;
                            o = {id, i}: the activity id and the question's index (i 0 = the mission starts)
   #53 the friend coaches: his own voice (VOICE), at most 5 recurring EVENTS with a fixed sound + fixed line each,
     one sentence on what to do the first time in a new kind of task (KINDS), lines of his own (mission start, the #408
     silence hint) at most one per GAP ms and never over another voice.
     FRIEND.mount()/unmount() show / hide the friend (screens change → hidden; activities mount it)
   While the kid is inside a step of the day's path:
     FRIEND.stepStart(i)    the friend says the opening line of the story's scene (story.js, #386; said before the screen's instruction)
     FRIEND.stepCheck()     after a step is done: the scene's closing line on the result card, and the story moves one scene on
     PATHBAR.render()       a thin strip in the top bar: today's quest + the hero chasing the Mixer, one step per finished mission (#393)
   FRIEND.voiceList() = the lines said in the friend's voice (FRIEND.VOICE); FRIEND.speakList() = every line the friend may say (pregen: the rest in the narrator's voice). */
(()=>{'use strict';const O=window.OREN,T=window.TAL;if(!O||!T)return;const {h,$}=O;const D=O.D||(x=>x);

/* ---------- lines (kid text, full nikud) ---------- */
/* #53 the friend's own voice (the owner's pick, 27 Nov; the narrator stays Kore 0.9) */
const VOICE='he-IL-Chirp3-HD-Puck';
/* #53 the recurring events: always the same sound and the same short line, so the kid knows them at once (max 5) */
const snd=f=>()=>{try{if((O.save.snd|0)<1||!O.audio||!O.audio())return;f(O.A.ctx.currentTime);}catch(e){}};
const HELPTAP='גַּע בְּכַפְתּוֹר הָעֶזְרָה.';                 /* one wording for the help button (#408's hint and the wrong answer) */
const EVENTS={
  right:{line:'יֵשׁ! נָכוֹן!',sfx:snd(t=>{O.tone(O.NT(79),t,.09,{type:'sine',vol:.12});O.tone(O.NT(86),t+.09,.18,{type:'sine',vol:.12});})},
  wrong:{line:'אֲנִי כָּאן. '+HELPTAP,sfx:snd(t=>{O.tone(O.NT(67),t,.12,{type:'sine',vol:.1});O.tone(O.NT(64),t+.13,.2,{type:'sine',vol:.09});})},
  newtype:{line:'מַשֶּׁהוּ חָדָשׁ!',sfx:snd(t=>{[72,76,79].forEach((n,k)=>O.tone(O.NT(n),t+k*.08,.1,{type:'triangle',vol:.08}));})},
  done:{line:'סִיַּמְתָּ אֶת הַמְּשִׂימָה!',sfx:snd(t=>{[79,84,88,91].forEach((n,k)=>O.tone(O.NT(n),t+k*.07,.14,{type:'sine',vol:.09}));})},
  streak:{line:'שָׁלֹשׁ בְּרֶצֶף!',sfx:snd(t=>{[84,88,91,96].forEach((n,k)=>O.tone(O.NT(n),t+k*.06,.1,{type:'square',vol:.04,lp:3000}));})}};
/* #53 kinds of task: what to do (said once, the first time) and the specific praise for a right answer */
const KINDS=[
  {k:'first',re:/^(read-first|rb2-first-)/,intro:'מְחַפְּשִׂים אֶת הָאוֹת שֶׁבַּהַתְחָלָה.',ok:'מָצָאתָ אֶת הָאוֹת הָרִאשׁוֹנָה!'},
  {k:'pw',re:/^(read-pw|rb2-pw-)/,intro:'מִסְתַּכְּלִים בַּתְּמוּנָה וּבוֹחֲרִים אֶת הַמִּלָּה.',ok:'קָרָאתָ אֶת הַמִּלָּה הַנְּכוֹנָה!'},
  {k:'wp',re:/^(read-wp|rb2-wp-)/,intro:'קוֹרְאִים אֶת הַמִּלָּה וּבוֹחֲרִים תְּמוּנָה.',ok:'מָצָאתָ אֶת הַתְּמוּנָה הַנְּכוֹנָה!'},
  {k:'sent',re:/^(read-sent|rb2-sent-)/,intro:'קוֹרְאִים אֶת הַמִּשְׁפָּט וּבוֹחֲרִים תְּשׁוּבָה.',ok:'הֵבַנְתָּ אֶת הַמִּשְׁפָּט!'},
  {k:'snd',re:/^snd-/,intro:'מַקְשִׁיבִים לַצְּלִיל שֶׁבַּהַתְחָלָה.',ok:'שָׁמַעְתָּ אֶת הַצְּלִיל הָרִאשׁוֹן!'},
  {k:'rhyme',re:/^read-rhyme/,intro:'מְחַפְּשִׂים מִלָּה שֶׁנִּשְׁמַעַת דּוֹמֶה בַּסּוֹף.',ok:'מָצָאתָ אֶת הַחָרוּז!'},
  {k:'nik',re:/^nik-/,intro:'מִסְתַּכְּלִים טוֹב עַל הַנִּקּוּד.',ok:'קָרָאתָ אֶת הַנִּקּוּד נָכוֹן!'},
  {k:'eng',re:/^eng-/,intro:'מַקְשִׁיבִים וּבוֹחֲרִים בְּאַנְגְּלִית.',ok:'יָדַעְתָּ אֶת זֶה בְּאַנְגְּלִית!'},
  {k:'notes',re:/^mus-notes/,intro:'בּוֹחֲרִים אֶת הַשֵּׁם שֶׁל הַתָּו.',ok:'זִהִיתָ אֶת הַתָּו!'},
  {k:'dur',re:/^mus-dur/,intro:'בּוֹדְקִים כַּמָּה זְמַן הַתָּו נִמְשָׁךְ.',ok:'זִהִיתָ אֶת אֹרֶךְ הַתָּו!'},
  {k:'ear',re:/^mus-ear/,intro:'מַקְשִׁיבִים לַצְּלִילִים וּבוֹחֲרִים.',ok:'שָׁמַעְתָּ נָכוֹן!'},
  {k:'pat',re:/^think-pat/,intro:'מְגַלִּים מָה חוֹזֵר, וּבוֹחֲרִים מָה בָּא אַחַר כָּךְ.',ok:'גִּלִּיתָ מָה חוֹזֵר!'},
  {k:'flag',re:/^world-flag/,intro:'מוֹצְאִים אֶת הַדֶּגֶל הַנָּכוֹן.',ok:'מָצָאתָ אֶת הַדֶּגֶל!'},
  {k:'know',re:/^(sci-|world-|art-)/,intro:'שׁוֹמְעִים אֶת הַשְּׁאֵלָה וּבוֹחֲרִים תְּשׁוּבָה.',ok:'יָדַעְתָּ אֶת הַתְּשׁוּבָה!'},
  {k:'math',re:/^math$/,intro:'פּוֹתְרִים אֶת הַתַּרְגִּיל.',ok:'פָּתַרְתָּ אֶת הַתַּרְגִּיל!'}];
const taskKind=id=>KINDS.find(x=>x.re.test(String(id||'')))||null;
const HARD='גַּם לִי זֶה קָשֶׁה. בּוֹא נְנַסֶּה יַחַד!';   /* #1013 after 2 misses on a question: one calm line, once per mission */
/* #2239 the second miss on one question gets a hint that is NOT the first line; the next ones are silent (help and replay stay on tap) */
/* #4062 picture sudoku: the calm line + ONE concrete hint on the second wrong placement (the cell that already has that picture lights up) */
const SUDHINT={row:HARD+' הַתְּמוּנָה הַזֹּאת כְּבָר נִמְצֵאת בַּשּׁוּרָה. הִדְלַקְתִּי אוֹתָהּ.',col:HARD+' הַתְּמוּנָה הַזֹּאת כְּבָר נִמְצֵאת בַּטּוּר. הִדְלַקְתִּי אוֹתָהּ.',box:HARD+' הַתְּמוּנָה הַזֹּאת כְּבָר נִמְצֵאת בָּרִבּוּעַ. הִדְלַקְתִּי אוֹתָהּ.',none:HARD+' נַסּוּ תְּמוּנָה אַחֶרֶת בַּמָּקוֹם הַזֶּה. הִדְלַקְתִּי אוֹתוֹ.'};   /* #4243 no visible rule broken: light the cell itself */
const HINT_GEN='נַסֵּה לִקְרֹא אֶת הַשְּׁאֵלָה עוֹד פַּעַם, לְאַט.';   /* kind unknown */
const HINT_K={first:'אֱמֹר אֶת הַמִּלָּה לְאַט, וְהַקְשֵׁב לַצְּלִיל הָרִאשׁוֹן.',pw:'הִסְתַּכֵּל טוֹב בַּתְּמוּנָה, וּמְצָא אֶת הַמִּלָּה שֶׁמַּתְאִימָה לָהּ.',wp:'קְרָא אֶת הַמִּלָּה לְאַט, וּמְצָא אֶת הַתְּמוּנָה שֶׁמַּתְאִימָה.',
  sent:'קְרָא אֶת הַמִּשְׁפָּט עוֹד פַּעַם, מִלָּה אַחַר מִלָּה.',snd:'הַקְשֵׁב שׁוּב לַצְּלִיל הָרִאשׁוֹן שֶׁל הַמִּלָּה.',rhyme:'אֱמֹר אֶת הַמִּלִּים לְאַט, וְהַקְשֵׁב לַסּוֹף שֶׁלָּהֶן.',
  nik:'הִסְתַּכֵּל עַל הַנִּקּוּד שֶׁמִּתַּחַת לָאוֹת.',eng:'הַקְשֵׁב שׁוּב לַמִּלָּה בְּאַנְגְּלִית.',notes:'בּוֹא נִזָּכֵר אֵיפֹה הַתָּו יוֹשֵׁב עַל הַחֲמֻשָּׁה.',
  dur:'הַקְשֵׁב שׁוּב, כַּמָּה זְמַן הַתָּו נִשְׁמַע.',ear:'הַקְשֵׁב שׁוּב לַצְּלִילִים, אֶחָד אֶחָד.',pat:'מָה חוֹזֵר שׁוּב וְשׁוּב? הִסְתַּכֵּל עַל הַסֵּדֶר.',
  flag:'הִסְתַּכֵּל עַל הַצְּבָעִים שֶׁל הַדֶּגֶל.',know:'קְרָא אֶת הַשְּׁאֵלָה עוֹד פַּעַם, וַחֲשֹׁב לְאַט.',math:'בּוֹא נִסְפֹּר לְאַט, אַחַת אַחַת.'};
const HINTS=[HARD,HINT_GEN,...Object.values(HINT_K)];
let hintN=0,missN=0;
const START='יוֹצְאִים לַדֶּרֶךְ!';                     /* a mission starts (a kind he knows, and no story or goal line before it) */
const SHOWN='זֶה בְּסֵדֶר! עַכְשָׁו אַתָּה יוֹדֵעַ.';        /* the answer is shown now (bubble only: the help box says the answer) */
const GAP=30000;                                         /* the friend's own lines: at most one per GAP */
/* the day's story is the script of story.js (#386): one scene per learning step */
const SM=()=>window.STORYMIX;
const FIRST='מַתְחִילִים אֶת הַמַּסָּע שֶׁל הַיּוֹם!',LAST='עוֹד צַעַד אֶחָד וְנַגִּיעַ לַסּוֹף!',ALL='סִיַּמְנוּ אֶת כָּל הַשְּׁבִיל!';

/* ---------- the friend in the corner ---------- */
const sprite=()=>T.friend?T.friend():O.PET().s();
let el=null,bub=null,bubT=0,streak=0,last='',task=null,ownAt=-1e9;
const FR={get SUDHINT(){return SUDHINT;},get last(){return last;},log:[],VOICE,EVENTS,KINDS,GAP,said:[]};
function ensure(){if(el&&el.isConnected)return el;el=h('div','frc','<div class="frb" hidden></div><span class="frs"></span>');el.setAttribute('aria-hidden','true');
  document.body.appendChild(el);bub=el.querySelector('.frb');return el;}
const petOnScreen=()=>{const p=$('#sPlay #pet');return !!(p&&!$('#sPlay').hidden&&p.offsetParent);};
/* #1012 the friend's mood follows the day, movement only (no text, button or sound): sleepy before MORNING o'clock while no mission is finished today,
   bouncy once a mission is finished today (the day's path, save.daily.done) */
const MORNING=10;
FR.mood=()=>{const S=O.save,d=S&&S.daily;if(d&&d.d===O.today()&&Array.isArray(d.done)&&d.done.some(Boolean))return 'bouncy';return new Date().getHours()<MORNING?'sleepy':'';};
function moodSet(){if(!el)return;const m=FR.mood();el.classList.toggle('sleepy',m==='sleepy');el.classList.toggle('bouncy',m==='bouncy');}
FR.mount=()=>{if(petOnScreen())return FR.unmount();ensure();moodSet();const s=el.querySelector('.frs');const sp=sprite();if(s._sp!==sp){s.innerHTML=sp;s._sp=sp;}
  el.hidden=false;document.body.classList.add('fron');};
FR.unmount=()=>{if(el){el.hidden=true;el.classList.remove('joy','sad');if(bub)bub.hidden=true;}document.body.classList.remove('fron');};
FR.shown=()=>!!(el&&!el.hidden&&el.isConnected);
function anim(c){if(!el)return;moodSet();el.classList.remove('joy','sad');void el.offsetWidth;el.classList.add(c);}
/* #6406 on a phone the light/dark chess task has the bubble out of the layout, so no button moves or is covered.
   #6571 it stands at the bottom next to the friend, under the help box, so the question stays readable (chess.css .clr keeps that place free);
   a window under 640 px leaves no room there: over the question card. #6646 in the parent's try-out it stands above the try-out bar (friend.css),
   from 780 px up. */
let overB=null,overW=null;
function placeChessBubble(){
  const b=matchMedia('(max-width:520px)').matches&&$('#sTal:not([hidden]) .czb.clr'),card=b&&b.previousElementSibling;
  bub.classList.toggle('over',!!card);
  const low=!!card&&matchMedia(document.body.classList.contains('pplay')?'(min-height:780px)':'(min-height:640px)').matches;bub.classList.toggle('low',low);
  bub.style.top=card&&!low?Math.max(0,card.getBoundingClientRect().top)+'px':'';
  if(!card)return;
  overB=b;   /* the line belongs to this question: it closes when its board leaves the page, so it never hides the next one */
  if(!overW){overW=new MutationObserver(()=>{if(bub.classList.contains('over')&&!overB.isConnected){bub.hidden=true;bub.classList.remove('over');}});overW.observe($('#sTal'),{childList:true,subtree:true});}
}
/* #6676 the window changes size (the screen is turned): an open bubble moves to its place for the new size. It is not said again. */
addEventListener('resize',()=>{if(bub&&!bub.hidden)placeChessBubble();});
/* #6740 a bubble that lies over the help text under the question goes away (its line is still said) */
FR.clearHelp=()=>{if(!bub||bub.hidden)return;const r=bub.getBoundingClientRect();
  if([...document.querySelectorAll('#screens .helpbox:not([hidden])')].some(x=>{const q=x.getBoundingClientRect();return q.height&&r.left<q.right&&r.right>q.left&&r.top<q.bottom&&r.bottom>q.top;}))bub.hidden=true;};
/* show a line in the bubble (and on the math screen's own bubble when the friend there talks) */
function bubble(t,ms,clue){if(petOnScreen()){const b=$('#bText');if(b)b.innerHTML=t;return;}if(!FR.shown())return;
  bub.innerHTML=t;bub.hidden=false;bub.classList.remove('pop');bub.classList.toggle('clue',!!clue);/* #6769 a help clue gets its own room (friend.css); a short reaction line moves nothing */
  placeChessBubble();
  FR.clearHelp();
  void bub.offsetWidth;bub.classList.add('pop');clearTimeout(bubT);bubT=setTimeout(()=>{if(bub)bub.hidden=true;},D(ms||2200));}
const onAct=()=>['sTal','sPlay'].some(id=>{const e=$('#'+id);return e&&!e.hidden;});
let hintAt=0;   /* #409 a hint just said keeps the bubble and the voice: a reaction line right after it is skipped */
function talk(t,o){o=o||{};if(!o.hint&&!o.force&&Date.now()-hintAt<1500)return t;/* #1421 only a reaction to a mistake is skipped after a hint; praise and the oops line always show */last=t;FR.log.push(t);if(FR.log.length>50)FR.log.shift();if(!FR.shown()&&onAct())FR.mount();if(!o.nobub)bubble(t,o.ms,o.clue);if(!o.quiet)voice(o.sp||T.spk(t));return t;}
/* #53 every friend line in the friend's own voice (s: the spoken text; FR.said keeps them for the tests) */
let vSay='',vSayAt=0;
function voice(s){if(s===vSay&&Date.now()-vSayAt<2500)return;vSay=s;vSayAt=Date.now();FR.said.push(s);if(FR.said.length>50)FR.said.shift();O.say(s,'he',0,VOICE);}
/* any voice is speaking or waiting in the speech line (#397; hush() empties it) */
const busy=()=>{const q=window.__sq;return !!(q&&(q.cur||q.list.length));};
/* an event: its fixed sound, then its line (or the given line) */
function event(k,t,o){const e=EVENTS[k];e.sfx();FR.lastEvent=k;if(k!=='wrong'&&k!=='newtype')o=Object.assign({},o,{force:1});return talk(t||e.line,o);}
/* a line of the friend's own (not an answer to a tap): at most one per GAP, never over another voice */
const ownOk=()=>Date.now()-ownAt>=GAP&&!busy();
function own(t,o){if(!ownOk())return '';ownAt=Date.now();return talk(t,o);}

/* ---------- reactions ---------- */
/* ctx: {tries} = wrong tries on this question before the right answer; {quiet} = bubble only (something else is about to speak);
   {nobub} = no bubble (the screen shows the line itself). Returns the line. */
FR.onCorrect=ctx=>{ctx=ctx||{};if(!FR.shown()&&onAct())FR.mount();streak=(ctx.tries|0)>0?0:streak+1;missN=0;anim('joy');
  const k=ctx.m?taskKind(ctx.m):task,f=weekStat(k,ctx.tries|0,false);
  if(yday(ctx))return event('right',RXL.yday,ctx);if(streak===3)return event('streak',null,ctx);
  return event('right',posFor(ctx,k,f)||(k&&k.ok),ctx);};
/* #1560 a few real praise moments, never on every tap: each kind at most once per session and at most one per POS_GAP in all
   (shared with the friend's own lines: it sets ownAt). The line replaces the plain 'right' line (one line, no extra tap). */
const POS_GAP=60000,POSL={hard:'פָּתַרְתָּ אֶת זֶה לְבַד, כָּל הַכָּבוֹד!',up:'הִשְׁתַּפַּרְתָּ הַשָּׁבוּעַ בַּנּוֹשֵׂא הַזֶּה! אֲנִי רוֹאֶה.',retry:'נִסִּיתָ שׁוּב וְהִצְלַחְתָּ! זֶה אֹמֶץ אֲמִתִּי!'};
let posAt=-1e9,posUsed={};FR.POSL=POSL;FR.POS_GAP=POS_GAP;FR.posReset=()=>{posAt=-1e9;posUsed={};};
const WEEK=6048e5;
/* this week's and last week's answers per kind of task: {w:week, c:{k:[answers,first-try right]}, p:{...}} (save.fwk) */
function weekStat(k,tries,final){const S=O.save;if(!S||!k)return null;let f=S.fwk,w=Math.floor(Date.now()/WEEK);
  if(!f||typeof f!=='object'||!f.c){f=S.fwk={w,c:{},p:{}};}else if(f.w!==w){f.p=(w-f.w===1)?f.c:{};f.c={};f.w=w;}
  const a=f.c[k.k]=f.c[k.k]||[0,0];a[0]++;if(!(tries>0)&&!final)a[1]++;O.persist&&O.persist();return f;}
function posFor(ctx,k,f){const tries=ctx.tries|0,c=f&&k&&f.c[k.k],p=f&&k&&f.p[k.k],keys=[];
  if(tries>0)keys.push('retry');else if(ctx.hard)keys.push('hard');
  if(c&&p&&c[0]>=6&&p[0]>=6&&c[1]/c[0]>=p[1]/p[0]+.15)keys.push('up');
  const key=keys.find(x=>!posUsed[x]);if(!key||Date.now()-posAt<POS_GAP||busy())return '';
  posUsed[key]=1;posAt=ownAt=Date.now();return POSL[key];}
/* wrong: the friend hands over to the help button (it lights up, as in #408); when the answer is shown now, a calm bubble only */
FR.onWrong=ctx=>{ctx=ctx||{};if(!FR.shown()&&onAct())FR.mount();streak=0;if(ctx.final)weekStat(ctx.m?taskKind(ctx.m):task,0,true);const x=hk(kindOf(ctx));if(x)x.n++;anim('sad');
  const n=++missN;if(ctx.final)missN=0;   /* #2239 misses on THIS question: a final miss ends it (core math never calls FR.question) */
  if(n===2){const kk=taskKind(kindOf(ctx)),t=ctx.hint||(hintN++===0?HARD:(kk&&HINT_K[kk.k])||HINT_GEN);return event('wrong',t,Object.assign({},ctx,{force:1,ms:4000}));}   /* #1013 voiced, in his voice; the help box (its answer step) follows in the speech line */
  if(n>2&&!ctx.final){pointHelp();return '';}   /* #2239 third miss and on: silent, the help button lights up */
  if(ctx.final)return event('wrong',SHOWN,Object.assign({},ctx,{quiet:1}));
  pointHelp();return event('wrong',null,ctx);};
function pointHelp(){const w=[...document.querySelectorAll('#screens .helpq')].find(x=>x.offsetParent&&!x.classList.contains('done'));if(!w)return false;
  w.classList.remove('offer');void w.offsetWidth;w.classList.add('offer');return true;}
FR.reset=()=>{streak=0;missN=0;hintN=0;};
/* #409 the help button's clue is said in the friend's bubble. Return a cleanup
   for this line, or false if the caller needs to show its own box. */
const friendHere=()=>petOnScreen()||FR.shown();
FR.hint=(html,sp,ms)=>{if(!friendHere()&&ACTS.some(id=>{const e=$('#'+id);return e&&!e.hidden;}))FR.mount();if(!friendHere())return false;
  FR.hinted=html;talk(html,{ms:Math.max(7000,ms||0)/* #6114 a long clue picture needs more */,hint:1,clue:1/* #6769 only the help button's clue: a mistake line can carry a `hint` text too */,sp:sp||T.spk(html)});hintAt=Date.now();
  const target=petOnScreen()?$('#bText'):bub,line=target&&target.firstChild;
  return ()=>{if(!line||target.firstChild!==line)return;/* praise or another clue already replaced this line */
    if(target===bub){clearTimeout(bubT);target.hidden=true;}
    target.innerHTML='';};};
/* a story opens: try to read alone first (#355). Bubble only: the screen's own instruction (sayNow) says it */
const READFIRST='קוֹדֶם נְנַסֶּה לִקְרֹא לְבַד!';FR.READFIRST=READFIRST;FR.readFirst=()=>talk(READFIRST,{quiet:1,ms:4000});

/* ---------- a picture that stands for a word: say the word ---------- */
let lead='';                                   /* a story line waiting to be said before the next instruction */
FR.question=(q,card,o)=>{FR.mount();const ms=o&&o.id!=null&&!(o.i|0);missN=0;if(ms)hintN=0;if(o&&o.id!=null)task=taskKind(o.id);const ld=takeLead(),w=q&&q.word?T.spk(q.word):'';FR.word=w;const pre=[ld,w].filter(Boolean).join(' ');
  if(w&&card){const p=card.querySelector('.pic');if(p&&!p._fw){p._fw=1;p.classList.add('frpic');p.onclick=()=>{O.sfx.pop&&O.sfx.pop(1);O.say(w);};}}
  if(!pre){if(ms)missionStart(card,false,q);return;}
  if(window.__noAuto)O.later(D(300),()=>{if(!card||card.isConnected)O.say(pre);},'word');   /* reading practice: only the word (the question waits for him) */
  else{if(ld)O.leadTxt=ld;O.sayNow=pre+' '+(O.sayNow||'');}   /* #1444 the log names the story lead line */
  if(ms)missionStart(card,!!ld,q);};
function takeLead(){const t=lead;lead='';if(t)bubble(t,3500);return t;}
/* other screens of a step: put the story line before whatever the screen says */
function leadOnScreen(){if(!lead)return;if(window.__noAuto){const l=takeLead();O.sayAs('lead',()=>O.say(l));return;}const t=takeLead();O.leadTxt=t;O.sayNow=t+' '+(O.sayNow||'');}/* #1444 the log names the story lead line */
/* #414 the mission's learning goal (goals.js): its own clip, after the path's story line and before the screen's instruction.
   A quiz takes it with its first question; any other screen gets it once the mission's screen is drawn. */
const GSEP='\u2063';
let goalT='';
/* a question read again (listen first, #389) is the question alone: the goal was said once */
FR.noGoal=x=>goalT?String(x||'').split(goalT+GSEP).join('').trim():String(x||'');
FR.goal=t=>{if(!t)return;goalT=t;lead=(lead?lead+' '+GSEP:'')+t+GSEP;setTimeout(()=>{if(lead.includes(t))leadOnScreen();},0);};

/* ---------- #53 a mission starts: ONE sentence before the question ----------
   the first time in a kind of task: what to do (once, save.frk), in the friend's voice, instead of the mission's goal (#414);
   else the story / goal line the screen already says, or, with none, one short line of the friend's own. The question is read
   after it (the speech line, #397, keeps them apart). */
/* #3191 ONE memory of the families he has met (save.met, merged by union on every device): the Mixer ('mix') and every kind of task (KINDS); an old save's frk / mixIntro still count */
const metMap=()=>{const s=O.save;if(!s.met||typeof s.met!=='object')s.met={};return s.met;};
FR.met=k=>{const s=O.save;return !!(s&&(((s.met||{})[k])||(k==='mix'?FR.introSeen(s):(s.frk||{})[k])));};
FR.markMet=k=>{if(FR.met(k)&&(O.save.met||{})[k])return false;metMap()[k]=1;return true;};
function missionStart(card,hasLead,q){const k=task;let line='',ev=null;
  if(k&&!FR.met(k.k)){FR.markMet(k.k);O.persist();line=k.intro;ev='newtype';if(goalT)O.sayNow=FR.noGoal(O.sayNow);}
  else if(!hasLead&&ownOk())line=START;
  if(!line)return;
  window.__autoSaid=Date.now()+2000;   /* #767 claim the screen's auto-read now: on a slow machine its 300 ms check could run before the timer below and say the question first, then again after him */
  /* after the screen's auto-read has seen its instruction: the friend first, then the instruction (auto-read then skips) */
  const here=O.sameScr();setTimeout(()=>{if(!here()||card&&!card.isConnected||!ev&&String(O.sayNow||'').includes(GSEP)){window.__autoSaid=0;if(here()&&(!card||card.isConnected)&&O.autoAgain)O.autoAgain();/* #1528 the 300 ms check may have run while he held the claim: ask it again, or the question is never read */return;}   /* a goal / story clip came meanwhile: that is the sentence; #1444 he left the screen: nothing */
    ownAt=Date.now();if(ev)event(ev,line,{ms:4000});else talk(line,{ms:3000});
    if(O.sayNow&&!window.__noAuto&&!(q&&q.auto&&q.play))O.say(O.sayNow);},D(150));}   /* a question that plays itself (q.auto) does so, after him */
FR.HINTS=HINTS;FR.HINT_K=HINT_K;FR.START=START;FR.HARD=HARD;FR.SHOWN=SHOWN;FR.HELPTAP=HELPTAP;FR.task=()=>task&&task.k;FR._own=t=>{ownAt=t==null?-1e9:t;};

/* ---------- the day's path ---------- */
let cur=null;                                  /* {i, d: the day, done: announced} while inside a path step */
const daily=()=>{try{return T.S().set.noDaily?null:T.dailyEnsure();}catch(e){return null;}};
const quest=()=>(T.quest&&T.quest())||{e:'⭐',k:'⭐'};
/* a together / at-home step (tog:, rw:) is not a scene: no story line, the story does not move */
const isScene=id=>!/:/.test(String(id));
/* #2215 ROOT CAUSE: the story moved only from stepCheck, which needs the in-memory step (cur); leaving the screen inside the 600 ms the closing line waits, or a reload, or
   finishing the mission another way lost cur, so the step was done but the story stayed: the next step played the same scene's opening again. Now the day's path records
   the scene each step plays (d.sp, the story index when it started); a done step whose scene is still the current one moves the story, once (a second device that already moved it makes the index larger). */
const spKey=(i,id)=>i+':'+id;/* #4410 known limits (rare, accepted): the key is the step's place in the open list plus its id, so when pathFirst/pickOther reorder open steps that repeat an id (math) the key can name another copy; and two devices playing two different steps at once can lose one move (the story index only grows by one per scene). Neither loops or repeats an opening. */
const spMoved=(d,i,id)=>{const k=d&&d.sp&&d.sp[spKey(i,id)];return k!=null&&SM()&&SM().idx(SM().pos())!==k;};
/* #4410 the step the friend is playing right now and has not finished (its own stepCheck moves the story, not catchUp) */
const isLive=(d,i,id)=>!!(cur&&cur.i===i&&cur.id===id&&cur.d===d.d&&!cur.done);
/* a finished scene step whose recorded scene is still the story's current one: its move was missed */
const missedMove=(d,i,id,M)=>d.done[i]===1&&isScene(id)&&d.sp[spKey(i,id)]===M.idx(M.pos())&&!isLive(d,i,id);
FR.catchUp=()=>{const d=daily(),M=SM();if(!d||!M||!d.sp)return 0;let n=0;d.t.forEach((id,i)=>{if(missedMove(d,i,id,M)){M.advance();n++;}});return n;};
FR.stepStart=(i,go)=>{const d=daily();if(!d||i==null||i<0||i>=d.t.length){cur=null;return false;}cur={i,d:d.d,id:d.t[i]};
  FR.catchUp();/* #2215 a step finished earlier whose story move was missed moves it now, before this step picks its scene */const sm=SM();if(sm&&isScene(cur.id)){(d.sp=d.sp||{})[spKey(cur.i,cur.id)]=sm.idx(sm.pos());O.persist();}
  const fits=SM()&&SM().fit&&isScene(cur.id)?SM().fit(cur.id):false;   /* #1326 the scene that plays is of the kind of this step; #1444 no match (art, music, the chapter's last scene): the scene's own line stays (#386/#387), but no English words on it */
  const dn=d.done.slice(d.bs|0),left=dn.filter(x=>!x).length,first=!dn.some(Boolean);
  /* #412 the latest piece he collected comes along: its own clip before the scene's opening line */
  const it=window.SHIP&&SHIP.latest&&SHIP.latest(),ck=it?it.i+':'+d.d:'',carry=it&&O.save&&O.save.carryK!==ck?SHIP.carrySay(it.i)+GSEP:'';/* #1421 the carry line once per piece and day */if(carry){O.save.carryK=ck;O.persist();}
  lead=SM()&&isScene(cur.id)?carry+(first?FIRST+' ':left<=1?LAST+' ':'')+(!fits?SM().neutral:!SM().lead?SM().scene().open:SM().lead()):'';/* #2262 a scene of another kind than the mission: one short neutral line, never the other mission's opening */if(lead&&O.track)O.track('lead',{why:fits?'fit':'nofit',st:String(cur.id).slice(0,20),sc:SM().pos().c+'.'+SM().pos().s});/* #1444 the log says a step started on a scene of another kind; #2262 with the synthetic scene + mission ids */PATHBAR.render();
  if(lead&&O.save&&!FR.introSeen(O.save)&&(!navigator.webdriver||window.__mixIntro)){const l=lead;lead='';/* #1571 with a start callback the opening comes FIRST: the mission screen opens only after the button, so nothing speaks or runs under the card */
    if(go){FR.mixIntro(()=>{if(cur&&cur.i===i){lead=l;go();leadOnScreen();}},1);return true;}
    FR.mixIntro(()=>{if(cur&&cur.i===i){lead=l;leadOnScreen();}});}return false;};
/* #1421 true when the step that just finished closes a story chapter: the big celebration follows, so the calm chime is skipped */
FR.chapterEnd=()=>{if(!cur||cur.done||!SM()||!isScene(cur.id))return false;const d=daily();return !!(d&&d.d===cur.d&&d.t[cur.i]===cur.id&&d.done[cur.i]&&(p=>SM().next(p).c!==p.c)(SM().pos()));};
FR.stepCheck=()=>{if(!cur)return;const d=daily();if(!d||d.d!==cur.d||d.t[cur.i]!==cur.id||!d.done[cur.i]||cur.done)return;cur.done=1;PATHBAR.render();
  if(!SM()||!isScene(cur.id))return;const sc=SM().scene(),close=sc.close;if(!spMoved(d,cur.i,cur.id))SM().advance();/* #2215 not again when the other device or catchUp already moved it */
  const t=d.done.slice(d.bs|0).every(Boolean)?close+' '+ALL:close;
  const card=$('#ov:not([hidden]) .card');if(card&&!card.querySelector('.frstory')){const s=h('div','frstory',`<span class="frq">${quest().k}</span><span>${t}</span>`);
    const row=card.querySelector('.btnrow');if(row)card.insertBefore(s,row);else card.appendChild(s);O.later(D(1200),()=>{if(s.isConnected){last=t;voice(T.spk(t));}},'lead');/* #1444 the result card stays in the page: not after he left the screen */
    storyPic(card,sc);ezAsk(card,cur.id,t);moments(card);}
  else talk(t,{ms:3500});};
/* #411 at the end of a scene, at most every third scene (save.ez.n counts the scenes since the last question): 'easy or hard?'
   with two big faces, one tap. The answer moves that mission's level one step (hard = one easier, easy = one harder; a level the
   parent locked stays); a math journey level said 'hard' is played again on the next path math mission (save.ez.rep).
   The answer is a day-log line ('f', x.ez 'e'|'h') that the parent's day view shows. */
const EZ={q:'הָיָה קַל אוֹ קָשֶׁה?',e:'קַל',h:'קָשֶׁה',EVERY:3};FR.EZ=EZ;FR.ezAsk=(...a)=>ezAsk(...a);FR.brkOffer=(...a)=>brkOffer(...a);/* #1073 for the log test */T.addChoices&&T.addChoices([EZ.e,EZ.h]);
let lastLv=null;O.on('levelDone',lv=>{lastLv=lv&&lv.type!=='train'?lv:null;});
function ezAsk(card,id,t){const S=O.save;if(!S)return;const z=S.ez=S.ez||{};z.n=(z.n|0)+1;if(z.n<EZ.EVERY||card.querySelector('.frez'))return;z.n=0;O.persist();
  const lv=id==='math'?lastLv:null,box=h('div','frez',`<div class="frezq">${EZ.q}</div>`),row=h('div','frezr');
  [['e','😀'],['h','😣']].forEach(([a,f])=>{const b=h('button','frezf',`<span class="frezi">${f}</span><span>${EZ[a]}</span>`);b.dataset.a=a;
    b.onclick=ev=>{ev.stopPropagation();if(box._a)return;box._a=a;row.querySelectorAll('button').forEach(x=>{x.disabled=true;});b.classList.add('on');O.sfx.pop&&O.sfx.pop(2);ezSet(id,lv,a);};row.appendChild(b);});
  box.appendChild(row);const r=card.querySelector('.btnrow');if(r)card.insertBefore(box,r);else card.appendChild(box);
  O.later(D(1300),()=>{if(box.isConnected&&!box._a)voice(T.spk(EZ.q));},'q');}
function ezSet(id,lv,a){O.track&&O.track('ez',{m:String(id||''),a});/* #1073 the easy / hard answer */const S=O.save,LN=window.LEARN,DL=window.DAYLOG;
  if(id==='math'){if(lv&&a==='h')S.ez.rep=lv.id;}
  else if(LN&&LN.state)try{const st=LN.state(),sk=id==='ln-math'?(st.rc||[]).find(x=>(LN.DRILL_IDS||[]).includes(x)):'a:'+id,k=sk&&st.k[sk];
    if(k&&!k.lk){const l=Math.max(1,Math.min(LN.maxLv(sk),(k.l|0||1)+(a==='h'?-1:1)));if(l!==k.l)LN.setLevel(sk,l);}}catch(e){}
  if(a==='e'&&id!=='math')[window.READBANK2,window.EXPLORE2].some(m=>m&&m.nudge&&m.nudge(id,1));/* #3394 'easy' also moves the same-day band level of the reading and lesson missions (up only: the level-down rule stays) */
  if(DL&&DL.add){const d=new Date();DL.add(O.today(),[d.getHours()*60+d.getMinutes(),lv?'lv:'+lv.id:id,0,0,0,0,'f',{ez:a}]);}O.persist();}
/* #1077 after LEAVING an activity (not after finishing it: that has its own result card with the easy / hard question): one tiny optional strip "did you like it?"
   with 👍 / 👎, never a blocking card, no voice. At most 3 a day, once per activity per day; it goes by itself after a while, when he taps, or when the next screen / activity opens.
   The answer is one 'like' event (m = mission id, a = y | n); nothing else is stored. */
const LIKE={q:'אָהַבְתָּ?',MAX:3,SHOW_MS:12000};FR.LIKE=LIKE;
let likeEl=null;const likeOff=ev=>{if(likeEl){const x=likeEl;likeEl=null;x.remove();if(x._undo)x._undo(ev!==undefined);}};
O.on('dlLeft',(id,why)=>{const S=O.save;if(!S||O.isParentPlay||document.body.classList.contains('hlocked')||document.querySelector('.tlock,.hlock'))return;
  const d=O.today(),k=S.lk&&S.lk.d===d?S.lk:(S.lk={d,n:0,ids:[]});if(k.n>=LIKE.MAX||k.ids.includes(id))return;k.n++;k.ids.push(id);O.persist();
  setTimeout(()=>{likeOff();const el=h('div','lkq',`<span class="lkt">${LIKE.q}</span>`);el.setAttribute('role','group');
    [['y','👍'],['n','👎']].forEach(([a,e])=>{const b=h('button','lkb',e);b.dataset.act='like-'+a;b.setAttribute('aria-label',a==='y'?'כֵּן':'לֹא');
      b.onclick=()=>{O.track&&O.track('like',{m:String(id),a});O.sfx.pop&&O.sfx.pop(a==='y'?3:1);if(likeEl===el)likeOff();};el.appendChild(b);});
    const hm=document.getElementById('sHome');
    /* #6206 #6571 on home it stands above the ground, outside the scrolling part, which leaves it an empty strip (friend.css): always in view, never over a button.
       The big play button that was in view stays whole, also at the very top: with a long greeting home moves up by the few pixels it needs, until the strip goes.
       #6716 'again' / 'something else' whose middle was in view keep it in view the same way
       #6794 the greeting is never cut: home moves up only by the room above it, the rest comes from the picture row, which gets smaller */
    if(hm&&!hm.hidden){const sc=$('#screens'),go=hm.querySelector('.bigbtn.huge'),row=hm.querySelector('.hstage .hrow');let up=0;
      /* where a point of the page is when home is scrolled to the top, measured from the top of the scrolling part */
      const atTop=y=>(y-sc.getBoundingClientRect().top)/__uz+sc.scrollTop;
      /* how far the middle of a button is below the scrolling part */
      const low=x=>{const r=x.getBoundingClientRect();return atTop((r.top+r.bottom)/2)-sc.clientHeight;};
      /* the same for the end of the big button (at its biggest: it breathes, +5%) */
      const under=()=>go?low(go)+go.offsetHeight*.53:0;
      /* #6837 in view = a part of it still takes a tap (its top is 8px or more above the end). Not 'its middle is': the greeting's read button is added a frame later, so on a
         loaded machine the middle was already 2px below when this ran, home did not move, and the strip covered the part that took the tap. */
      const fits=go&&low(go)-go.offsetHeight/2+8<=0;
      const small=[...hm.querySelectorAll('.againbtn,.dmore')].filter(x=>low(x)+2<=0);/* +2px, so a tap lands on it */
      const high=row?row.getBoundingClientRect().height/__uz:0;$('#app').insertBefore(el,$('.ground'));
      const move=d=>{up+=d;const g=hm.querySelector('.hbub2'),room=g?Math.max(0,Math.floor(atTop(g.getBoundingClientRect().top)+(parseFloat(hm.style.marginTop)?-parseFloat(hm.style.marginTop):0))-4):up,lift=Math.min(up,room);/* 4px: the greeting's frame */
        hm.style.marginTop=lift?-lift+'px':'';if(row)row.style.zoom=up>lift&&high?Math.max(.35,1-(up-lift)/high):'';};
      const keep=()=>{const d=Math.ceil(Math.max(fits?under():0,...small.map(x=>low(x)+2)));if(d>0)move(d);};
      if(fits||small.length){keep();const ro=new ResizeObserver(keep);ro.observe(hm);/* home can still grow: the greeting's read button comes late */
        el._undo=left=>{ro.disconnect();if(up){const a=go||small[0],y=a.getBoundingClientRect().top;up=0;hm.style.marginTop='';if(row)row.style.zoom='';if(!left)sc.scrollTop+=(a.getBoundingClientRect().top-y)/__uz;}};}}
    else document.body.appendChild(el);likeEl=el;setTimeout(()=>{if(likeEl===el)likeOff();},D(LIKE.SHOW_MS));},0);});
O.on('screen',()=>likeOff(1));O.on('dlBegin',()=>likeOff(1));/* the strip belongs to the screen it was drawn on */
/* ---------- friend moments: after 'continue' on a scene's result card, before the story goes on (one at a time) ----------
   #428 every third scene (save.frb counts the scenes): ONE short arcade round as a break; the friend picks the game, one tap yes / skip.
   #410 once per path (save.frtch = the path): the friend makes a funny mistake on something the kid knows (KNOW: known), one tap
   corrects him (3 choices); he says thanks; a wrong tap is gentle (the right one lights up), no penalty, nothing recorded. */
const BRK={EVERY:3,ask:g=>'הִגִּיעַ זְמַן לְהַפְסָקָה קְטַנָּה! בָּחַרְתִּי לָנוּ מִשְׂחָק: '+g.n+'.',yes:'כֵּן, נְשַׂחֵק!',no:'לֹא, מַמְשִׁיכִים'};FR.BRK=BRK;
const TCH={claim:'אֲנִי חוֹשֵׁב שֶׁזֶּה',ask:'נָכוֹן? מָה הַתְּשׁוּבָה הַנְּכוֹנָה?',thanks:'תּוֹדָה! צָדַקְתָּ, אֲנִי טָעִיתִי. 😄',gentle:'לֹא נוֹרָא! הִנֵּה הַתְּשׁוּבָה הַנְּכוֹנָה. תּוֹדָה שֶׁעָזַרְתָּ לִי!'};FR.TCH=TCH;
T.addChoices&&T.addChoices([BRK.yes,BRK.no]);
const games=()=>T.arcGames||[];
const pathKey=()=>{const d=daily();return d?d.d+':'+(d.bs|0):'';};
/* a question of a math skill the kid knows (KNOW), with a number answer and 3 choices: [right, the friend's wrong one, one more] */
function teachQ(){const K=window.KNOW,LN=window.LEARN;if(!K||!K.st||!LN||!LN.gen)return null;
  const ks=Object.keys(K.st().k).filter(id=>K.known(id)&&(K.skillOf(id)||{}).area==='math');
  for(const id of O.shuffle(ks)){const s=K.skillOf(id);let q;try{q=LN.gen(s.sk,s.lv);}catch(e){continue;}
    if(!q||!Array.isArray(q.opts)||q.opts.length<3||!/\?/.test(q.html||''))continue;const r=q.opts[q.ans];const ws=O.shuffle([...new Set(q.opts.filter(x=>x!==r))]);if(ws.length<2)continue;
    return {skill:id,html:q.html,right:r,wrong:ws[0],opts:O.shuffle([r,ws[0],ws[1]])};}
  return null;}
FR.teachQ=teachQ;
function momentFor(){const S=O.save;if(!S||window.__moments===false)return null;   /* __moments=false: off (tests of the path flow) */
  if((S.frb|0)>=BRK.EVERY&&games().length)return 'brk';
  if(S.frtch!==pathKey()&&teachQ())return 'tch';return null;}
function moments(card){const S=O.save;if(!S)return;S.frb=(S.frb|0)+1;O.persist();
  const rows=card.querySelectorAll('.btnrow'),b=rows.length&&rows[rows.length-1].lastElementChild;if(!b||b._fm)return;const go=b.onclick;if(!go)return;b._fm=1;
  b.onclick=e=>{const k=momentFor(),next=()=>{const ov=$('#ov');if(ov)ov.hidden=true;go.call(b,e);};
    if(k==='brk')brkOffer(next);else if(k==='tch')teach(next);else go.call(b,e);};}
function momentCard(cls,html){const ov=$('#ov');ov.hidden=false;ov.innerHTML=`<div class="card frm ${cls}"><div class="frms">${sprite()}</div>${html}</div>`;return ov.firstChild;}
function brkOffer(next){const S=O.save;S.frb=0;O.persist();const g=O.shuffle(games().slice())[0],t=BRK.ask(g);
  const c=momentCard('frbrk',`<div class="frmt">${t}</div><div class="frbg">${g.e}</div>`),row=h('div','btnrow');
  const y=h('button','bigbtn','<span>'+BRK.yes+'</span>'),n=h('button','bigbtn plain','<span>'+BRK.no+'</span>');
  y.dataset.act='brk-yes';n.dataset.act='brk-no';y.onclick=()=>{O.track&&O.track('brk',{a:1,g:g.id});/* #1073 the break offer: accepted */O.sfx.pop&&O.sfx.pop(3);$('#ov').hidden=true;cur=null;lead='';T.arcBreak(g.id,next);};
  n.onclick=()=>{O.track&&O.track('brk',{a:0,g:g.id});O.sfx.pop&&O.sfx.pop(1);next();};row.append(y,n);c.appendChild(row);last=t;voice(T.spk(t));return c;}
function teach(next){const q=teachQ();if(!q)return next();O.save.frtch=pathKey();O.persist();
  const eq=v=>q.html.replace('?',`<b class="frtw">${v}</b>`);
  const c=momentCard('frtch',`<div class="frtq">${eq(q.wrong)}</div><div class="frmt">${TCH.claim} <b>${q.wrong}</b>! 🤪 ${TCH.ask}</div>`),row=h('div','frtr');
  q.opts.forEach(v=>{const b=h('button','bigbtn plain frto','<span class="ltr">'+v+'</span>');b.dataset.v=v;
    b.onclick=()=>{if(row._a)return;row._a=1;row.querySelectorAll('button').forEach(x=>{x.disabled=true;});const good=v===q.right;
      row.querySelectorAll('button').forEach(x=>{if(+x.dataset.v===q.right)x.classList.add(good?'ok':'show');});c.querySelector('.frtq').innerHTML=eq(q.right);
      const t=good?TCH.thanks:TCH.gentle;c.querySelector('.frmt').textContent=t;anim(good?'joy':'sad');last=t;O.sfx.pop&&O.sfx.pop(good?3:1);voice(T.spk(t));
      setTimeout(()=>{if(c.isConnected)next();},D(3500));};row.appendChild(b);});
  c.appendChild(row);last=TCH.claim;voice(T.spk(TCH.claim)+GSEP+q.wrong+GSEP+T.spk(TCH.ask));FR.teaching=q;return c;}
/* #681 hero challenge: after 3 fast right answers in a row (each first try, under 8 s) the quiz asks once per mission (talents.js quiz):
   the friend offers a harder round (the next 3 questions: every choice back, one try, no help button). One tap: yes / not now.
   A miss in the round just ends it, with no loss. The answer is a day-log line ('h', x.hr 'y'|'n', x.ok / x.n = the round). */
const HERO={ask:'אַתָּה מַהֵר וְצוֹדֵק! רוֹצֶה אֶתְגָּר גִּבּוֹרִים? נִסָּיוֹן אֶחָד, בְּלִי עֶזְרָה.',yes:'כֵּן, אֲנִי מוּכָן!',no:'לֹא עַכְשָׁו',FAST:8000,STREAK:3,LEN:3};FR.HERO=HERO;
T.addChoices&&T.addChoices([HERO.yes,HERO.no]);
FR.heroOffer=(wrap,done)=>{wrap.innerHTML='';const c=h('div','frhero',`<div class="frms">${sprite()}</div><div class="frmt">${HERO.ask}</div>`),row=h('div','btnrow');
  const y=h('button','bigbtn','<span>'+HERO.yes+'</span>'),n=h('button','bigbtn plain','<span>'+HERO.no+'</span>');
  const go=a=>()=>{if(c._a)return;c._a=1;O.sfx.pop&&O.sfx.pop(a?3:1);done(a);};y.onclick=go(true);n.onclick=go(false);row.append(y,n);c.appendChild(row);wrap.appendChild(c);last=HERO.ask;voice(T.spk(HERO.ask));return c;};
/* the next path math mission after a 'hard' answer: that level again, once */
FR.ezRep=()=>{const S=O.save,z=S&&S.ez;if(!z||!z.rep)return null;const id=z.rep;z.rep=null;O.persist();return (O.ALLLV||[]).find(l=>l.id===id)||null;};
/* #387: the end of a scene, a 2 s picture of what changed in the story: the ship as the story has it, the scene's new piece
   blinking (the ship's own drawing). It lies over the result card; one tap (anywhere on it) skips, it never waits for him. */
const PICMS=2000;
function storyPic(card,sc){const S=window.SHIP;if(!S||!S.el||card.querySelector('.frsp'))return;
  const k=(sc.c-1)*5+sc.s,e=h('div','frsp',S.el('big',k)),dr=SM()&&SM().scene({c:sc.c,s:sc.s});   /* #1326 the label names the piece drawn (by position) */
  e.setAttribute('role','img');e.setAttribute('aria-label',(dr||sc).item);
  const end=()=>{clearTimeout(e._t);if(e.isConnected)e.remove();};e.onclick=ev=>{ev.stopPropagation();ev.preventDefault();end();};
  if(getComputedStyle(card).position==='static')card.style.position='relative';card.appendChild(e);e._t=setTimeout(end,D(PICMS));}
FR.inStep=()=>!!cur;FR.lead=t=>{lead=t;};FR._lead=t=>{const x=lead;if(t!=null)lead=t;return x;};

/* #663 the story must come across: who (the Mixer), what to do, where we are, what happened.
   - the opening (once, save.mixIntro): the Mixer's picture + 3 short spoken lines (about 15 s), one button 'let's go' that also skips it;
   - the strip in the top bar shows the chapter's icon next to the chase; one tap opens the chase card: where we are, what happened
     (the closing lines of the scenes played in this chapter) and what comes next, read aloud, one button to go on. */
const MIXI=['זֶה הַמְּבַלְבֵּל! הוּא קָטָן וְצוֹחֵק, וְהוּא מְבַלְבֵּל אֶת הַכֹּל.','הוּא בָּרַח לַיָּם, וַאֲנַחְנוּ בּוֹנִים סְפִינָה כְּדֵי לְהַגִּיעַ אֵלָיו.','כָּל מִשִּׂימָה שֶׁתִּפְתֹּר מְקָרֶבֶת אוֹתָנוּ אֵלָיו.'];
const MIXGO='יוֹצְאִים!',CH_ICON=['⚓','🕰️','🔤','🍎','💬','💡','🥖','🌙','📚','🌫️','🏝️','🎉'];
const CHT='הַמַּסָּע',CHW='מָה הָיָה:',CHN='עַכְשָׁו:',CHX='הַמְשֵׁךְ';
const CHM='הַמְּשִׂימוֹת שֶׁהִכַּרְתָּ';
const chaseSays=()=>[...MIXI,MIXI.join(' '),MIXGO,CHT,CHW,CHN];
/* #3191 the story map: one small picture per family (the Mixer, then the kinds of task); lit = met, grey = not yet */
const FAMIC={mix:'🌀',first:'🔤',pw:'🖼️',wp:'🔡',sent:'📖',snd:'👂',rhyme:'🎵',nik:'✏️',eng:'🅰️',notes:'🎼',dur:'⏱️',ear:'🎧',pat:'🧩',flag:'🚩',know:'💡',math:'🔢'};
FR.families=()=>['mix',...KINDS.map(k=>k.k)].map(k=>({k,ic:FAMIC[k]||'⭐',met:FR.met(k)}));
const overlayEl=(cls,html)=>{const e=h('div',cls,html);document.body.appendChild(e);return e;};
function chaseCard(say,box,btn){const e=overlayEl('frcc',box);const b=e.querySelector('button');let done=0;
  const end=()=>{if(done)return;done=1;if(e.isConnected)e.remove();if(btn)btn();};b.onclick=ev=>{ev.stopPropagation();O.sfx.pop&&O.sfx.pop(2);end();};
  last=say;voice(say);return e;}
/* the opening: false when it was seen already (then go on at once) */
/* a browser under automation (tests) skips it, unless window.__mixIntro asks for it: other suites click straight through the path */
FR.introSeen=S=>!!(S&&(S.mixIntro||(SM()&&SM().idx(S.mix)>1)));/* #1565 an old save with the story past 1.1 has seen the opening, even without the flag */
let pendIntro=null;/* #1571 the opening card that holds the mission back: leaving (back / another screen) drops it without starting the mission */
const dropIntro=()=>{const e=pendIntro;pendIntro=null;if(e&&e.isConnected)e.remove();if(e&&O.save){delete O.save.mixIntro;O.persist();}};/* #3938 leaving the card unstarted means he has not seen the opening: it shows again next time */FR.dropIntro=dropIntro;
FR.mixIntro=(go,hold)=>{const S=O.save;if(!S||FR.introSeen(S)||(navigator.webdriver&&!window.__mixIntro)){go&&go();return false;}S.mixIntro=1;FR.markMet('mix');O.persist();O.track&&O.track('mix-intro',{c:(S.mix||{}).c|0,s:(S.mix||{}).s|0});
  const e=chaseCard(MIXI.join(' '),`<div class="frcard"><div class="frcm">${O.SPR.mixer}</div>`+MIXI.map(x=>`<p>${x}</p>`).join('')+`<button class="bigbtn">${MIXGO}</button></div>`,go);e.classList.add('frintro');if(hold){pendIntro=e;const b=e.querySelector('button'),o=b.onclick;b.onclick=ev=>{pendIntro=null;o(ev);};}return true;};
addEventListener('popstate',()=>{if(pendIntro){dropIntro();cur=null;lead='';}});
FR.chase=q=>{const M=SM();if(!M)return null;const p=q||M.pos(),sc=M.scene(p),past=[];
  for(let i=1;i<p.s;i++)past.push(M.scene({c:p.c,s:i,o:p.o}).close);   /* #1326 the scenes in the order they played */
  if(!past.length&&p.c>1)past.push(M.scene({c:p.c-1,s:5}).close);
  return {c:p.c,s:p.s,n:sc.n,past,next:sc.open};};
/* #1326 one clip per line (GSEP): the scene order can change inside a chapter, so every line is its own pregenerated clip */
const chaseSay=x=>{x=x&&x.n?x:FR.chase(x);return [CHT+'. '+x.n+'.',...(x.past.length?[CHW,...x.past]:[]),CHN,x.next].join(GSEP);};
FR.openChase=()=>{if($('.frcc'))return null;const c=FR.chase();if(!c)return null;const SH=window.SHIP,k=(c.c-1)*5+c.s-1;
  const pic=SH&&SH.el?SH.el('big',Math.max(0,k)):'';
  const say=chaseSay(c);
  const e=chaseCard(say,`<div class="frcard"><h3>${CH_ICON[c.c-1]} ${c.n} · ${c.s}/5</h3><div class="frcp">${pic}</div>`+
    (c.past.length?`<p class="frpast"><b>${CHW}</b> ${c.past.join(' ')}</p>`:'')+`<p class="frnext"><b>${CHN}</b> ${c.next}</p><div class="frmap" aria-label="${CHM}">`+FR.families().map(x=>`<i class="${x.met?'on':''}">${x.ic}</i>`).join('')+`</div><button class="bigbtn">${CHX}</button></div>`);
  e.classList.add('frchase');return e;};

const PATHBAR={render(){let b=$('#frPath');const d=cur&&daily();
  document.body.classList.toggle('frpon',!!(d&&d.d===cur.d));if(!d||d.d!==cur.d){if(b)b.remove();return;}
  const mid=$('#hudMid');if(!mid)return;if(!b){b=h('div','frpath');b.id='frPath';b.setAttribute('role','button');b.onclick=ev=>{ev.stopPropagation();FR.openChase();};}if(b.parentNode!==mid)mid.appendChild(b);
  const q=quest();const o=d.bs|0,t=d.t.slice(o),dn=d.done.slice(o),n=t.length,k=dn.filter(Boolean).length;
  b.setAttribute('aria-label',`${k}/${n}`);
  /* #393 the hero chases the Mixer: one step closer per finished mission, the last one catches him (same size as the old dots) */
  const sp=b.querySelector('.fpt');if(!sp){b.innerHTML=`<span class="fpq">${q.e}</span><span class="fpt"><span class="fph">${O.AV()}</span><span class="fpm">${O.SPR.mixer}</span></span>`;}
  const tr=b.querySelector('.fpt');tr.style.setProperty('--n',n);tr.style.setProperty('--k',Math.min(k,n));tr.dataset.k=Math.min(k,n);tr.classList.toggle('caught',k>=n);
  /* #663 the chapter icon: after the strip is built (the template above runs once and would wipe it) */
  {const M=SM(),ci=M?M.pos().c:0;let c=b.querySelector('.fpc');if(ci){if(!c){c=h('span','fpc');b.insertBefore(c,b.firstChild);}c.textContent=CH_ICON[ci-1];}b.tabIndex=0;b.title=CHT;b.onkeydown=ev=>{if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();FR.openChase();}};}}};

/* the top bar is rewritten by every screen: keep the strip in it while inside a step */
(()=>{const mid=$('#hudMid');if(mid)new MutationObserver(()=>{const b=$('#frPath');if(cur&&(!b||b.parentNode!==mid))PATHBAR.render();}).observe(mid,{childList:true});})();
/* screens: the friend is on the math play screen and on any screen of a path step; quizzes and activities mount it themselves */
const ACTS=['sTal','sPlay','sLearn'];
O.on('screen',id=>{if(pendIntro){dropIntro();cur=null;lead='';}FR.reset();
  if(cur&&!ACTS.includes(id)&&id!=='sWorld'){const dd=daily();if(dd&&dd.d===cur.d&&dd.t[cur.i]===cur.id&&dd.done[cur.i]===1){cur.done=1;FR.catchUp();}cur=null;lead='';}/* #2215 he left a finished step before its closing line: the story still moves */
  PATHBAR.render();
  if(id==='sPlay')task=taskKind('math');
  if(id==='sPlay'||(cur&&id==='sTal'))setTimeout(()=>{if(!$('#'+id).hidden){FR.mount();const ld=!!lead;if(id==='sPlay'||id==='sTal')leadOnScreen();if(id==='sPlay'&&FR.shown())missionStart($('#sPlay'),ld);}},0);
  else FR.unmount();});
O.on('levelDone',()=>setTimeout(FR.stepCheck,D(600)));
/* #53 a mission is finished: the 'done' sound; its line when no story line of the day's path comes */
const finished=()=>{if(!FR.shown())return;if(cur)EVENTS.done.sfx();else event('done',null,{ms:3000});};
O.on('levelDone',lv=>{if(lv&&lv.type!=='train')setTimeout(finished,D(300));});O.on('tlDone',()=>setTimeout(finished,D(300)));

/* #433: an error in the middle of a mission sent the kid home (core error handler): the friend says it on the home screen */
const OOPS='חוֹזְרִים לַמַּסָּע!';
FR.oops=()=>{FR.mount();anim('sad');return talk(OOPS,{ms:3000,force:1});};
/* #53 what the friend says in his own voice (voice()), and the friend's lines the narrator says (in the screen's instruction) */
function helpVoiceList(){
  const H=window.HELP;if(!H)return [];
  const {BT,GEN}=H, generic=Object.values(GEN), texts=[...new Set(window.HELP_TEXTS||[])];
  const clues=[BT.elim,BT.again,...generic.map(g=>g.think),...texts];
  const narrows=[BT.elim,...generic.map(g=>g.narrow),...texts];
  return [
    ...[BT.clue,BT.offer].flatMap(head=>clues.map(text=>head+': '+text)),
    ...narrows.map(text=>BT.narrow+': '+text),
    ...(window.CHESS?.boardHelpVoiceList?.(BT)||[])
  ];
}
FR.voiceList=()=>{
  const chess=window.CHESS;
  return [...new Set([...Object.values(EVENTS).map(e=>e.line),...KINDS.flatMap(k=>[k.intro,k.ok]),...Object.values(POSL),START,HARD,...Object.values(SUDHINT),OOPS,RXL.hint,RXL.yday,LISTEN,...HINTS,
    EZ.q,HERO.ask,...games().map(BRK.ask),TCH.claim,TCH.ask,TCH.thanks,TCH.gentle,...helpVoiceList(),
    ...(chess?.COACH?[...Object.values(chess.COACH),chess.NOW]:[]),
    ...(SM()?SM().SCRIPT.flatMap(ch=>ch.sc.flatMap(([,b])=>[b,b+' '+ALL])):[]),...chaseSays(),...(SM()?SM().SCRIPT.flatMap((ch,c)=>ch.sc.map((_,i)=>chaseSay({c:c+1,s:i+1}))):[])])];};
FR.speakList=()=>[...new Set([...FR.voiceList(),...(window.SHIP&&SHIP.carrySay?SHIP.PIECES.map((_,i)=>SHIP.carrySay(i)):[]),...(window.GOALS?window.GOALS.speakList():[]),RXL.back,READFIRST,FIRST,LAST,ALL,
  ...(SM()?SM().SCRIPT.flatMap(ch=>ch.sc.flatMap(([a])=>[a,FIRST+' '+a,LAST+' '+a])):[]),...(SM()?SM().speakList():[]),...chaseSays(),
  ...(SM()?SM().SCRIPT.flatMap((ch,c)=>ch.sc.map((_,i)=>chaseSay({c:c+1,s:i+1}))):[])])];
/* ---------- #389 listen first ----------
   A new row of answer buttons (.chs .chb) rests until the spoken question has ended, 4 s at most; with no voice (offline,
   auto-read off, reading practice where he reads first) it is open at once. A tap that comes fast after a wrong tap (the kid is
   guessing) is not judged: the options rest 2 s, the friend says 'let's listen again' and the question is read again.
   No penalty, no timer on screen. Not in the speed game (it has its own clock). window.__listen=false turns it off (tests). */
const LISTEN='בּוֹא נַקְשִׁיב שׁוּב';
const LS={MAX:4000,REST:2000,FAST:1500,log:[]};FR.listen=LS;LS.line=LISTEN;
let vS=0;
/* ---------- #408 the friend reacts to how the kid plays: one short line, at most one reaction per question (one .chs row) ----------
   silence: RX.QUIET with no tap and no voice while a question waits -> 'want a hint?', the help button (#54) lights up;
   fast guessing: the listen-first rest below, with its line (LISTEN) -- the same trigger, never a second message;
   hard yesterday (2+ mistakes in that activity), right at the first try today -> once; back after RX.BREAK -> a welcome before the question. */
const RXL={hint:'רוֹצֶה רֶמֶז? '+HELPTAP,fast:LISTEN,yday:'אֶתְמוֹל זֶה הָיָה קָשֶׁה, וְהַיּוֹם הִצְלַחְתָּ!',back:'אֵיזֶה כֵּיף שֶׁחָזַרְתָּ! בּוֹא נַמְשִׁיךְ.'};
const RX={QUIET:20000,BREAK:30*60000,lines:RXL,log:[]};FR.react=RX;
let lastRow=null,vOn=false,vE=0;
function reacted(r,k){if(r){if(r._rx)return false;r._rx=k;}RX.log.push(k);if(RX.log.length>50)RX.log.shift();return true;}
const ymd=d=>d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');
const yest=()=>{const d=new Date();d.setDate(d.getDate()-1);return ymd(d);};
function kindOf(ctx){if(ctx&&ctx.m)return ctx.m;const e=$('#sPlay');return e&&!e.hidden?'math':'';}
/* mistakes per activity per day: {d, n, pd, pn (the day before it was played), y (said today)} */
function hk(m){const S=O.save;if(!S||!m)return null;const H=S.frh=S.frh||{};let x=H[m];const t=ymd(new Date());
  if(!x||x.d!==t)x=H[m]={d:t,n:0,pd:x?x.d:'',pn:x?x.n|0:0};return x;}
function yday(ctx){const x=hk(kindOf(ctx));if(!x||x.y||x.pd!==yest()||x.pn<2)return false;
  if(!reacted(lastRow&&lastRow.isConnected?lastRow:null,'yday'))return false;x.y=1;return true;}
const ovOpen=()=>['#ov','#dlg'].some(q=>{const e=$(q);return e&&!e.hidden;});
function helpOf(r){for(let e=r.parentElement;e&&e!==document.body;e=e.parentElement){const q=e.querySelector('.helpq');if(q)return q._help||null;}return null;}
function onRow(r){const t=Date.now();r._q={t0:t};const S=O.save;if(!S||speedy(r))return;const b=S.frt;S.frt=t;
  if(!b||t-b<RX.BREAK||!reacted(r,'back'))return;const w=T.spk(RXL.back);talk(RXL.back,{quiet:1,ms:3500});
  if(window.__noAuto)O.say(w);else O.sayNow=w+' '+(O.sayNow||'');}
function quiet(t){if(vOn||document.hidden||window.__noAuto||ovOpen()||(window.HELP&&HELP.state))return;
  document.querySelectorAll('.chs').forEach(r=>{const s=r._q;if(!s||r._rx||!r.offsetParent||r.classList.contains('lsn')||done(r)||speedy(r))return;
    if(t-Math.max(s.t0,s.lt||0,vE)<RX.QUIET)return;const hb=helpOf(r);if(!hb||hb.step||!hb.el.isConnected||!ownOk()||!reacted(r,'hint'))return;
    hb.el.classList.add('offer');own(RXL.hint,{ms:3500});});}   /* #53: one of the friend's own lines (one per GAP) */
/* #2384 return cue on the free-play screens (arcade games, stories, building blocks): the first one opened after RX.BREAK without any friend
   activity says the "welcome back" line once (same line, same break and same S.frt clock as a question row, so the two never both fire). Said only
   when no voice is speaking or waiting (never over the narrator) and within the friend's own GAP. Start / stuck / help cues there are left out (docs/companion-audit.md). */
const CUE=/^(arc-|story-|blk-)/;FR.CUE=CUE;
FR.cue=m=>{if(!CUE.test(String(m||'')))return '';const S=O.save;if(!S)return '';const t=Date.now(),b=S.frt;S.frt=t;if(!b||t-b<RX.BREAK)return '';
  let n=0;const go=()=>{if(document.hidden||++n>30)return;if(busy())return void setTimeout(go,300);   /* waits for the screen's own reading to end, up to 9 s, then says it once */
    if(!FR.shown()&&onAct())FR.mount();ownAt=Date.now();talk(RXL.back,{ms:3500});};setTimeout(go,700);return RXL.back;};
const lsOff=()=>window.__listen===false;
const noVoice=()=>!!(window.__fast||window.__noAuto||navigator.onLine===false||(O.save&&O.save.set&&O.save.set.autoRead===0));
const P4=()=>(window.__oren4||{}).play;
const speedy=r=>{const p=P4();return !!(p&&p.mode==='speed'&&r.closest('#sPlay'));};
const done=r=>!!r.querySelector('.ok,.show,.pop');
const rest=(r,ms)=>{r.classList.add('lsn');r._ls.until=Date.now()+ms;};
const reread=s=>{if(!s.re)return;s.re=0;if(O.sayNow)O.say(FR.noGoal(O.sayNow));};
function free(r){r.classList.remove('lsn');const s=r._ls;s.until=0;s.wait=0;reread(s);}
function gate(r){if(r._ls)return r._ls;const s=r._ls={t0:Date.now(),w:0,until:0,wait:0,re:0};
  if(!lsOff()&&!noVoice()&&!speedy(r)&&!r.querySelector(HD.SEL)){s.wait=1;rest(r,LS.MAX);}return s;}   /* #1559 a lesson card's continue has its own gentle stop (HD), not the listen-first rest */
FR.held=b=>{const r=b&&b.closest&&b.closest('.chs');return !!(r&&r.classList.contains('lsn'));};
/* the right button when the screen tells it (quiz, math training, math play): a right tap is never held */
function right(r){try{const q=window.__quiz,l=window.__learn,p=P4();let a=null;
  if(p&&p.choice&&p.choice.row===r)a=p.choice.ans;else if(q&&q.wrap&&q.wrap.contains(r))a=q.ans;else if(l&&l.wrap&&l.wrap.contains(r))a=l.ans;
  return a==null?null:r.children[a];}catch(e){return null;}}
document.addEventListener('click',e=>{const b=e.target&&e.target.closest&&e.target.closest('.chs .chb');if(!b)return;const r=b.closest('.chs');
  lastRow=r;if(r._q)r._q.lt=Date.now();if(O.save)O.save.frt=Date.now();if(lsOff())return;const s=gate(r);
  if(r.classList.contains('lsn')&&!b.classList.contains('show')){e.stopImmediatePropagation();e.preventDefault();return;}/* #6692 an answer already shown (help) is no guess: its tap passes */
  if(s.w&&Date.now()-s.w<LS.FAST&&!b.disabled&&!done(r)&&!speedy(r)&&right(r)!==b){e.stopImmediatePropagation();e.preventDefault();
    s.w=0;rest(r,LS.REST);s.re=Date.now();LS.log.push('rest');if(reacted(r,'fast'))talk(LISTEN,{ms:LS.REST});return;}
  setTimeout(()=>{if(b.classList.contains('bad'))s.w=Date.now();},0);},true);
O.on('voice',(on,cut)=>{const t=Date.now();vOn=!!on;if(on){vS=t;return;}vE=t;if(cut)return;   /* #1400 stopped, not ended: the hint clock starts, nothing opens early */
  const it=window.__sq&&window.__sq.cur,fr=!!(it&&it.voice===VOICE);   /* #53 a line in the friend's voice is not the question */
  document.querySelectorAll('.chs').forEach(r=>{const s=r._ls;if(!s)return;
    if(s.re&&vS>=s.re){reread(s);return;}                       /* the friend's line ended: read the question again */
    if(s.wait&&vS>=s.t0&&!fr)free(r);});});                      /* the question was heard: open */
setInterval(()=>{const t=Date.now();quiet(t);document.querySelectorAll('.chs.lsn').forEach(r=>{if(r._ls&&r._ls.until<=t)free(r);});},100);
new MutationObserver(ms=>{for(const m of ms)for(const n of m.addedNodes){if(n.nodeType!==1)continue;
  const rs=n.matches('.chs')?[n]:n.querySelectorAll('.chs');rs.forEach(r=>{if(!r.querySelector('.chb'))return;if(!r._q)onRow(r);if(!lsOff())gate(r);});}}).observe(document.body,{childList:true,subtree:true});
/* #1559 one gentle stop for the "continue" button of a content screen (lesson card, story page, help worked example): a tap while the voice
   still reads = a small shake (+ the friend's line: once per screen, 3 a day), and the button opens 2 s after that tap. Voice done = no stop.
   Result cards, menus and celebrations are not in HD.SEL. Parent setting "עצירה עדינה לפני המשך" (readHelp().hold) off = never. */
const HD={WAIT:2000,DAY:3,SEL:'button.lcgo,button.stgo,button.hlp-go',LINE:'רֶגַע, בּוֹא נִשְׁמַע עַד הַסּוֹף 🙂'};FR.hold=HD;
const hOn=()=>(window.__listen!==false||window.__holdAudit)&&!(O.readHelp&&!O.readHelp().hold);
const hReading=s=>vOn||(!noVoice()&&vS<s.t0&&Date.now()-s.t0<1500);   /* voice on now, or about to start on this screen */
function hLine(s){if(s.said||!O.save)return;const d=O.today?O.today():new Date().toDateString(),h=O.save.hold&&O.save.hold.d===d?O.save.hold:(O.save.hold={d,n:0});
  if(h.n>=HD.DAY)return;s.said=1;h.n++;if(O.persist)O.persist();talk(HD.LINE,{ms:3500});}
document.addEventListener('click',e=>{const b=e.target&&e.target.closest&&e.target.closest(HD.SEL);if(!b||!hOn())return;
  const s=b._hd||(b._hd={t0:Date.now()-5000,open:0,said:0});if(s.open)return;
  if(!hReading(s))return;
  e.stopImmediatePropagation();e.preventDefault();b.classList.remove('shake');void b.offsetWidth;b.classList.add('shake');setTimeout(()=>b.classList.remove('shake'),600);
  if(!s.at){s.at=Date.now();b.classList.add('hold');hLine(s);setTimeout(()=>{s.open=1;b.classList.remove('hold');},HD.WAIT);}},true);
const hStamp=n=>{if(n.nodeType!==1)return;(n.matches(HD.SEL)?[n]:[...n.querySelectorAll(HD.SEL)]).forEach(b=>{if(!b._hd)b._hd={t0:Date.now(),open:0,said:0};});};
new MutationObserver(ms=>{for(const m of ms)m.addedNodes.forEach(hStamp);}).observe(document.body,{childList:true,subtree:true});   /* t0 = when the button appeared */
FR._cur=()=>cur;
window.FRIEND=FR;window.PATHBAR=PATHBAR;
})();
