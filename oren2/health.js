/* ===== healthy screen time: body breaks, meals, topic switching (injected into index.html by build_talents.py) =====
   Data: T.S().health[day] = {on, ba, breaks:[{k,t,ok}], dom:{math:sec,...}, act:{math:n}, lt:{math:lastId}, sug:{math:1}, meals:{b:{s,e}}}
   on = active seconds today, ba = value of `on` at the last break. History is capped at 60 days.
   Settings: T.S().set.hl = {off:{water,toilet,move,eyes,meal}, brk:20, thr:15, meals:{b:'07:30',l:'13:00',d:'18:30'}}
   Hooks: HEALTH.onActivityEnd(dom,id), HEALTH.tick(sec), HEALTH.check(), HEALTH.blocking(), HEALTH.panel(box,sec,rerender)
   Tests: HEALTH.clock can be replaced (fake time). Off under automation unless window.__health is set (so other suites are not interrupted). */
(()=>{'use strict';const O=window.OREN,T=window.TAL;if(!O||!T)return;const {h,$}=O;const sfx=O.sfx;
const H={};window.HEALTH=H;T.health=H;
H.clock=()=>Date.now();
const now=()=>H.clock();
const pad=n=>String(n).padStart(2,'0');
const dayOf=t=>{const d=new Date(t);return d.getFullYear()+'-'+pad(d.getMonth()+1)+'-'+pad(d.getDate());};
const hm=t=>{const d=new Date(t);return pad(d.getHours())+':'+pad(d.getMinutes());};
const off=()=>!!(window.__noHealth||(navigator.webdriver&&!window.__health)||O.isParentPlay);

/* ---------- domains ---------- */
const DOMS=[
 {id:'math',w:'חֶשְׁבּוֹן',n:'מַסַּע הַחֶשְׁבּוֹן',e:'🧮',c:'#d99a2b',p:'חשבון'},
 {id:'read',w:'קְרִיאָה',n:'קוֹרְאִים וְכוֹתְבִים',e:'📖',c:'#c0392b',b:['read','write','stories','type'],p:'קריאה וכתיבה'},
 {id:'eng',w:'אַנְגְּלִית',n:'אַנְגְּלִית',e:'🔤',c:'#3a8fc4',b:['eng'],p:'אנגלית'},
 {id:'think',w:'חֲשִׁיבָה',n:'חִידוֹת וְקוֹד',e:'🧩',c:'#e8a33d',b:['think','code'],p:'חשיבה וקוד'},
 {id:'sci',w:'מַדָּע',n:'מַדָּע וְעוֹלָם',e:'🔬',c:'#3cb371',b:['lab','world'],p:'מדע ועולם'},
 {id:'art',w:'יְצִירָה',n:'יְצִירָה',e:'🎨',c:'#ff7eb6',b:['art'],p:'יצירה'},
 {id:'music',w:'מוּזִיקָה',n:'מוּזִיקָה',e:'🎵',c:'#b8860b',b:['music'],p:'מוזיקה'},
 {id:'calm',n:'נִרְגָּעִים',e:'🍃',c:'#7cc3a0',b:['mind'],p:'רגיעה',free:1},
 {id:'arcade',n:'אַרְקֵייד',e:'🕹️',c:'#ff3fa4',p:'ארקייד'}];
const DOM=id=>DOMS.find(x=>x.id===id);
const GFALL={readg:'read',explore:'sci',create:'art',calm:'calm'};
const bdom=bid=>{const d=DOMS.find(x=>x.b&&x.b.includes(bid));if(d)return d.id;const g=(T.GROUPS.find(x=>x.ids.includes(bid))||{}).id;return GFALL[g]||'art';};
H.DOMS=DOMS;
H.domOf=id=>{if(!id)return null;if(id==='math')return 'math';if(/^arc-/.test(id))return 'arcade';const a=T.ACT[id];return a&&a.b?bdom(a.b.id):null;};
const enabled=dm=>dm==='math'?true:dm==='arcade'?!!window.TAL_arcade:T.dailyPool().some(id=>H.domOf(id)===dm);

/* ---------- settings & the day's record ---------- */
const MEALS=[['b','אֲרוּחַת בֹּקֶר','בוקר','07:30'],['l','אֲרוּחַת צָהֳרַיִם','צהריים','13:00'],['d','אֲרוּחַת עֶרֶב','ערב','18:30']];
H.MEAL_WIN=60;H.MEAL_MIN=10;
/* read with defaults; nothing is written until a parent changes something (so the kid's device never makes the family settings look newer) */
function cfg(){const c=T.S().set.hl||{};const m={};MEALS.forEach(([k])=>{const v=(c.mt||{})[k];if(/^\d\d:\d\d$/.test(v||''))m[k]=v;});   /* #1434 meal pauses only at times a parent typed (set.hl.mt); the old defaults in set.hl.meals are ignored */
  return {off:Object.assign({},c.off||{}),meals:m,brk:[15,20,30].includes(c.brk)?c.brk:20,thr:[0,15,30].includes(c.thr)?c.thr:15};}   /* #1725 topic suggestion: 0 = off, 15 (default), 30 minutes */
const SETS=()=>T.S().set;   /* #1727 the settings object (set.hl, set.lq): written through this call, not an alias of the save */
H.setCfg=(k,v)=>{const c=SETS().hl=SETS().hl||{};if(k==='meals'){c.mt=Object.assign({},c.mt||{},v);for(const x of Object.keys(c.mt))if(!c.mt[x])delete c.mt[x];if(c.off&&c.off.meal&&Object.values(v).some(Boolean))delete c.off.meal;}   /* #1434 typing a time turns meals on: an old off.meal (its chip is gone) never hides it */else if(k==='off')c[k]=Object.assign({},cfg()[k],v);else c[k]=v;if(k==='off')for(const x of Object.keys(c.off))if(!c.off[x])delete c.off[x];O.persist();};
H.cfg=cfg;
function day(t){const s=T.S();s.health=s.health||{};const d=dayOf(t==null?now():t);let r=s.health[d];
  if(!r){r=s.health[d]={};const ks=Object.keys(s.health).sort();ks.slice(0,Math.max(0,ks.length-60)).forEach(k=>delete s.health[k]);}
  r.on=r.on|0;r.ba=r.ba|0;r.breaks=r.breaks||[];['dom','act','lt','meals','sug'].forEach(k=>r[k]=r[k]||{});return r;}
H.day=day;
/* compact daily log for the parent / skills agent */
H.log=d=>{const r=(T.S().health||{})[d||dayOf(now())];if(!r)return null;return {min:Math.round((r.on|0)/60),breaks:r.breaks||[],dom:r.dom||{},act:r.act||{},meals:r.meals||{}};};

/* ---------- what the kid is doing now ---------- */
let cur=null,pend=null,lastIn=now(),ticks=0,lastTick=0;
const wrapRuns=()=>Object.values(T.ACT).forEach(a=>{if(!a.run||a.run._hw)return;const r=a.run;const f=back=>{const x=r(back);cur=H.domOf(a.id);return x;};f._hw=1;a.run=f;});wrapRuns();H.wrapRuns=wrapRuns;   /* packs wired later call H.wrapRuns() again */
if(window.TAL_arcade){const oa=window.TAL_arcade;window.TAL_arcade=T.arcade=b=>{const x=oa(b);cur='arcade';return x;};}
const MATHS=['sWorld','sLearn','sPlay','sTable','sFinal','sTeach'],MENU=['sHome','sKing','sStudio','sPar','sStart'];
const scr=()=>[...MATHS,...MENU,'sTal'].find(id=>{const e=$('#'+id);return e&&!e.hidden;});
O.on('screen',id=>{if(MATHS.includes(id))cur='math';else if(MENU.includes(id))cur=null;if(pend)pend.ready=1;setTimeout(H.check,0);});
['hub','group','other'].forEach(e=>O.on(e,()=>{cur=null;}));
H.current=()=>cur;H.idle=()=>{cur=null;};   /* #669: a hub screen that lives on #sTal (the jump meadow) is not an activity */
H.onActivityEnd=(dm,id)=>{if(off()||!dm)return;const r=day();r.act[dm]=(r.act[dm]|0)+1;if(id)r.lt[dm]=id;pend={dm,at:performance.now(),ov:0,ready:0};O.persist();};
O.on('tlDone',id=>H.onActivityEnd(H.domOf(id),id));
O.on('levelDone',lv=>H.onActivityEnd('math','math'));

/* ---------- active time ---------- */
H.tick=sec=>{if(off()||H.blocking())return;const p=$('#sPar'),hud=$('#hud');if((p&&!p.hidden)||(hud&&hud.hidden))return;
  const r=day(),t=now();/* more than 10 minutes since the last active moment: that was a natural break */if(lastTick&&t-lastTick>600000+sec*1000)r.ba=r.on;lastTick=t;r.on+=sec;if(cur)r.dom[cur]=(r.dom[cur]|0)+sec;if(++ticks%4===0)O.persist();H.check();};
['pointerdown','keydown'].forEach(ev=>addEventListener(ev,()=>{lastIn=now();},true));
setTimeout(()=>{lastTick=+O.save.t||0;},0);
setInterval(()=>{if(document.hidden||now()-lastIn>60000)return;H.tick(15);},15000);
setInterval(()=>H.check(),1000);
setTimeout(()=>{const ov=$('#ov');if(ov&&window.MutationObserver)new MutationObserver(()=>{if(ov.hidden)setTimeout(H.check,0);else endSeen();}).observe(ov,{attributes:true,attributeFilter:['hidden']});},0);

/* ---------- when to show what ---------- */
const KINDS=['water','toilet','move','eyes'];
const enKinds=()=>{const c=cfg();return KINDS.filter(k=>!c.off[k]);};
const mealAt=(k,t)=>{const [hh,mm]=cfg().meals[k].split(':').map(Number);const d=new Date(t);d.setHours(hh,mm,0,0);return +d;};
function mealDue(){if(cfg().off.meal)return null;const t=now(),r=day(),mt=cfg().meals;const m=MEALS.find(([k])=>mt[k]&&!r.meals[k]&&t>=mealAt(k,t)&&t<mealAt(k,t)+H.MEAL_WIN*60000);return m?m[0]:null;}
function breakDue(){if(!enKinds().length)return 0;const r=day(),iv=cfg().brk*60,since=r.on-r.ba;return since>=iv?since-iv+1:0;}
function topicDue(dm){const d=DOM(dm);if(!d||d.free)return false;const r=day(),th=cfg().thr;if(!th||r.sug[dm])return false;return (r.dom[dm]|0)>=th*60;}   /* #1725 a gentle suggestion: off by setting, and at most once per domain per day */   /* #634 only the minutes: the old 4-activities count closed a domain after ~5 min of short scenes */
const vis=id=>{const e=$(id);return e&&!e.hidden;};
const safeBase=()=>!vis('#ov')&&!vis('#dlg')&&vis('#hud')&&!vis('#sPar')&&!document.querySelector('.tlock,.tour');
H.blocking=()=>!!document.querySelector('.hlock');
/* an activity has ended once its result window was closed, the screen changed, or (no result window) after a moment */
const endSeen=()=>{if(!pend||pend.ready)return;if(vis('#ov')||vis('#dlg'))pend.ov=1;else if(pend.ov||performance.now()-pend.at>2500)pend.ready=1;};
H.dropMsg=()=>{const st=T.S().set;if(st&&st.msg!==undefined){delete st.msg;O.persist();}};/* #1366: the old-style set.msg is dropped, and its key goes from the save: at load and on a screen change, no longer every second */
H.dropMsg();O.on('screen',H.dropMsg);
H.check=()=>{endSeen();if(off()||mealLock()||H.blocking()||!safeBase())return;const r=day(),t=now();
  if(remCheck(t))return;
  const open=MEALS.find(([k])=>r.meals[k]&&!r.meals[k].e);if(open){if(cfg().meals[open[0]]&&!cfg().off.meal)return showMeal(open[0]);r.meals[open[0]].e=t;r.meals[open[0]].p=1;O.persist();}   /* #1434 a pause that is not scheduled (any more) never holds the game: a reload frees it */
  const atEnd=!!pend&&!!pend.ready,menu=['sHome','sKing','sWorld'].includes(scr())/* #3166 the world screen is a menu: a due meal/break shows at once */,notPlay=!vis('#sPlay');
  const m=mealDue();if(m&&(atEnd||menu||(notPlay&&t-mealAt(m,t)>5*60000)))return showMeal(m);
  const bd=breakDue();if(bd&&(atEnd||menu||(notPlay&&bd>5*60)))return showBreak();
  if(lqCheck(atEnd,menu))return;
  if(atEnd){const p=pend;pend=null;if(topicDue(p.dm))return showTopic(p.dm);}};
/* #1434 a meal pause is on screen: it ends now (no reload) when a parent cleared its time or turned meal pauses off, on any device (the family sync brings the setting) */
function mealLock(){const el=document.querySelector('.hlock.hmeal');if(!el)return false;const k=el.dataset.k,c=cfg();if(c.meals[k]&&!c.off.meal)return true;
  const m=day().meals[k];if(m&&!m.e){m.e=now();m.p=1;O.persist();}close();after();return true;}
/* #834 the path's "continue" was tapped: the mission has ended now, so a topic switch / break that is due shows before the next one starts */
H.endNow=()=>{if(pend)pend.ready=1;};
/* the old reminder's entry point */
H.breakNow=()=>showBreak();

/* ---------- screens ---------- */
const friend=()=>T.friend?T.friend():T.FACES.happy.s;
function lock(cls,html){close();const el=h('div','hlock '+cls,`<div class="card">${html}</div>`);document.body.appendChild(el);document.body.classList.add('hlocked');O.hush&&O.hush();return el;}
function close(){document.querySelectorAll('.hlock').forEach(e=>{clearInterval(e._iv);e.remove();});document.body.classList.remove('hlocked');}
const after=()=>setTimeout(H.check,300);
addEventListener('keydown',e=>{if(!H.blocking()||(e.target.closest&&e.target.closest('#ov,.hlock')))return;e.stopPropagation();},true);
const say=t=>setTimeout(()=>{if(H.blocking())O.say(T.spk(t));},400);
/* no clock digits: the button fills up as the time passes, and turns on when the time is up */
function wait(el,btn,until){const t0=now(),all=Math.max(1,until-t0);const up=()=>{const left=Math.max(0,until-now());btn.disabled=left>0;btn.style.setProperty('--p',Math.round(100-left/all*100)+'%');btn.classList.toggle('ready',!left);if(!left){if(!btn._r){btn._r=1;sfx.yes&&sfx.yes(1);}}};up();el._iv=setInterval(up,250);}

const BRK={
 water:{e:'💧',t:'בּוֹא נִשְׁתֶּה מַיִם!',s:'שְׁתֵה כּוֹס מַיִם, וְאַחַר כָּךְ נַמְשִׁיךְ.',sec:30},
 toilet:{e:'🚽',t:'אוּלַי צָרִיךְ לָלֶכֶת לַשֵּׁרוּתִים?',s:'כְּדַאי לְנַסּוֹת. וְאַחַר כָּךְ לִשְׁטֹף יָדַיִם!',sec:30},
 jump:{e:'🤸',t:'קוֹפְצִים 10 פְּעָמִים!',s:'קְפֹץ אִתִּי, כְּמוֹ צְפַרְדֵּעַ!',sec:30,cls:'hjump'},
 stretch:{e:'🤸',t:'מִתְמַתְּחִים!',s:'יָדַיִם לְמַעְלָה, עַד הַתִּקְרָה! וְעַכְשָׁו לְמַטָּה, עַד הָרִצְפָּה.',sec:30,cls:'hstretch'},
 eyes:{e:'👀',t:'מְנוּחָה לָעֵינַיִם',s:'הִסְתַּכֵּל רָחוֹק, מִבַּעַד לַחַלּוֹן, עַד שֶׁהַשָּׁעוֹן נִגְמָר.',sec:20}};
H.BRK=BRK;
function showBreak(kind){const r=day(),en=enKinds();if(!kind){if(!en.length)return;const all=Object.values(T.S().health||{}).reduce((a,x)=>a+((x&&x.breaks)||[]).length,0);kind=en[all%en.length];}
  const v=kind==='move'?((r.breaks.filter(x=>x.k==='move').length+Math.floor(now()/864e5))%2?'stretch':'jump'):kind;const b=BRK[v];
  const rec={k:kind,t:hm(now())};r.breaks.push(rec);r.ba=r.on;O.persist();
  const el=lock('hbrk '+(b.cls||''),`<div class="hfr"><span class="hav bob">${friend()}</span><span class="hk">${b.e}</span></div><h2>${b.t}</h2><div class="sub">${b.s}</div>${v==='jump'?'<div class="hcnt">1</div>':''}`);
  const btn=h('button','bigbtn huge hback','<span>חָזַרְתִּי!</span>');el.firstChild.appendChild(btn);const t0=now();wait(el,btn,t0+b.sec*1000);
  if(v==='jump'){const c=el.querySelector('.hcnt');const iv=setInterval(()=>{if(!el.isConnected)return clearInterval(iv);c.textContent=Math.min(10,1+Math.floor((now()-t0)/2000));},500);}
  btn.onclick=()=>{if(btn.disabled)return;rec.ok=1;O.persist();sfx.win&&sfx.win();close();after();};
  sfx.star&&sfx.star(0);say(b.t+' '+b.s);return el;}
H.showBreak=showBreak;

function showMeal(k){const r=day(),t=now();const m=r.meals[k]=r.meals[k]||{s:t};O.persist();const nm=(MEALS.find(x=>x[0]===k)||[])[1]||'';
  const el=lock('hmeal',`<div class="hfr"><span class="hav bob">${friend()}</span><span class="hk">🍽️</span></div><h2>הִגִּיעַ זְמַן לֶאֱכֹל!</h2><div class="sub">${nm}. נַמְשִׁיךְ אַחֲרֵי הָאֹכֶל.</div>`);el.dataset.k=k;
  const btn=h('button','bigbtn huge hback','<span>אָכַלְתִּי</span>');el.firstChild.appendChild(btn);wait(el,btn,m.s+H.MEAL_MIN*60000);
  const done=p=>{const cur=day().meals[k]||(day().meals[k]=m);cur.e=now();if(p)cur.p=1;m.e=cur.e;O.persist();close();after();};   /* #1434 the family merge swaps the record objects: write the current one */btn.onclick=()=>{if(!btn.disabled){sfx.win&&sfx.win();done();}};
  if(T.login){const pb=h('button','hpar','🔒 הורה');pb.onclick=()=>T.login(()=>done(1));el.firstChild.appendChild(pb);}
  if(O.musicStop)O.musicStop();say('הִגִּיעַ זְמַן לֶאֱכֹל! נַמְשִׁיךְ אַחֲרֵי הָאֹכֶל.');return el;}
H.showMeal=showMeal;

/* ---------- a reminder from the parent (#46): T.S().set.rem = {k:'toilet'|'water'|'eat', at, t, ok}
   Synced like the other family settings. Shown when it is due, at the end of what the kid is doing (waits at most a minute), until "ok". */
const REM={toilet:{e:'🚽',p:'🚽 שירותים',t:'הִגִּיעַ הַזְּמַן לָלֶכֶת לַשֵּׁרוּתִים!'},water:{e:'💧',p:'💧 לשתות מים',t:'הִגִּיעַ הַזְּמַן לִשְׁתּוֹת מַיִם!'},eat:{e:'🍽️',p:'🍽️ לאכול',t:'הִגִּיעַ הַזְּמַן לֶאֱכֹל!'}};
const REM_BY='אַבָּא אוֹ אִמָּא מַזְכִּירִים:',REM_WAIT=60000,REM_OLD=2*3600e3;
H.remTexts=()=>Object.values(REM).map(x=>REM_BY+' '+x.t);
let remSince=null;
const inAct=()=>vis('#sPlay')||(vis('#sTal')&&!!cur);
/* #353: k:'msg' = a short text the parent typed (x); the friend says it as typed (on demand from /api/tts), s=1 once said */
const MSG_MAX=120,msgOf=m=>m&&m.k==='msg'&&typeof m.x==='string'?m.x.trim().slice(0,MSG_MAX):'';
const remOk=m=>m&&(REM[m.k]||msgOf(m));
/* #413: 6 ready one-tap messages (audio made in advance: in the pregen list); the kid answers with one face (f) */
const READY=['אַבָּא גֵּאֶה בְּךָ!','אִמָּא גֵּאָה בְּךָ!','אוֹהֲבִים אוֹתְךָ!','כָּל הַכָּבוֹד, {{KID_NAME_NIKUD}}!','עוֹד מְעַט אוֹכֶל!','בּוֹא רֶגַע אֵלֵינוּ.'],FACES=['❤️','😊','👍','😂'];
H.readyMsgs=()=>READY.slice();
/* #679: the parent's one-tap answer to what the kid showed: ready message n (2 = heart, 3 = well done), now, only on his play device */
H.reply=n=>{const x=READY[n];if(!x)return false;const t=now();T.S().set.rem={k:'msg',x,at:t,t,to:'kid',by:O.dev};O.persist();O.famNow&&O.famNow();sfx.yes&&sfx.yes(1);return true;};T.addSay&&T.addSay(READY);
/* #617: only on the kid's play device (never on the parent's phone that sent it) */
function remCheck(t){const m=(T.S().set||{}).rem;if(!m||m.ok||!remOk(m)||t<m.at||t-m.at>REM_OLD||(O.kidDev&&!O.kidDev(m))){remSince=null;return false;}
  if(!remSince||remSince.t!==m.t)remSince={t:m.t,at:t};
  if(inAct()&&!(pend&&pend.ready)&&t-remSince.at<REM_WAIT)return false;
  showRem(m);return true;}
/* #1434 a sync swaps set for a newer copy: mark the CURRENT reminder done */
function remOkNow(m,f){m.ok=1;if(f)m.f=f;const c=(T.S().set||{}).rem;if(c&&c.t===m.t){c.ok=1;if(f)c.f=f;}O.persist();O.famNow&&O.famNow();}
function showMsg(m){const x=msgOf(m);
  const el=lock('hrem hmsg',`<div class="hfr"><span class="hav bob">${friend()}</span></div><h2></h2>`);el.querySelector('h2').textContent=x;
  const ag=h('button','hagain','🔊');ag.setAttribute('aria-label','שׁוּב');ag.onclick=()=>O.say(T.spk(x));el.firstChild.appendChild(ag);
  const row=h('div','hfaces');FACES.forEach(f=>{const b=h('button','hface',f);b.onclick=()=>{remOkNow(m,f);sfx.win&&sfx.win();close();after();};row.appendChild(b);});el.firstChild.appendChild(row);
  m.s=1;O.persist();O.famNow&&O.famNow();sfx.star&&sfx.star(0);say(x);return el;}
function showRem(m){if(m.k==='msg')return showMsg(m);const x=REM[m.k];
  const el=lock('hrem',`<div class="hfr"><span class="hav bob">${friend()}</span><span class="hk">${x.e}</span></div><div class="sub">${REM_BY}</div><h2>${x.t}</h2>`);
  const btn=h('button','bigbtn huge hback','<span>בְּסֵדֶר!</span>');el.firstChild.appendChild(btn);
  btn.onclick=()=>{remOkNow(m);sfx.win&&sfx.win();close();after();};
  m.s=1;O.persist();sfx.star&&sfx.star(0);say(REM_BY+' '+x.t);return el;}
let remWhen=0;
/* #617: the delivery status the parent sees: "נשלח…" until the kid's device showed it, then "{{KID_NAME}} שמע ✓" (and his face answer) */
const remStat=m=>`${m.k==='msg'?'💬 '+msgOf(m):REM[m.k].p} · ${m.s||m.ok?'{{KID_NAME}} שמע ✓'+(m.f?' · {{KID_NAME}} ענה: '+m.f:''):'נשלח…'+(now()<m.at?' · תופיע ב-'+hm(m.at):'')}`;
H.remRefresh=()=>{if(document.querySelector('#sPar .hpzst')){const m=(T.S().set||{}).pz,on=pzOn(m),ok=on&&m.ok;document.querySelector('#sPar .hpzst').textContent=ok?'המשחק עצור ✓':on?'נשלח… ממתין למכשיר של {{KID_NAME}}':'המשחק פועל';document.querySelector('#sPar .hpzbtn span').textContent=on?(ok?'המשך את המשחק':'ביטול'):'⏸️ הפסקה עכשיו';}const el=document.querySelector('#sPar .hremst'),m=(T.S().set||{}).rem;if(el&&remOk(m))el.textContent=remStat(m);};
/* ---------- #659 the parent pauses the game: set.pz = {on, t, to:'kid', by, ok}; only the kid's device obeys (O.kidDev, panel closed) ----------
   The device saves first, then shows the friend's calm pause screen and only then writes ok (the panel shows "עצור" after that).
   Resume = on:0. A pause older than REM_OLD ends by itself. No button for the kid: the parent resumes. */
const pzOn=m=>!!(m&&m.to==='kid'&&m.on&&now()-m.t<REM_OLD);
function pzCheck(){const m=(T.S().set||{}).pz,rm=document.querySelector('.pzov.remote');
  if(pzOn(m)){if(O.kidDev&&!O.kidDev(m))return;if(vis('#sPar'))return;
    if(O.paused&&!rm)O.pauseOff();/* The kid's own pause becomes the parent's, so the parent's resume works */
    if(!O.paused){O.persist();O.pauseOn(1);}
    if(!m.ok){m.ok=1;O.persist();O.famNow&&O.famNow();}}
  else if(rm&&O.paused)O.pauseOff();}
setInterval(pzCheck,1000);
function pzPanel(box,sec,re){const m=(T.S().set||{}).pz,on=pzOn(m),ok=on&&m.ok;
  const s=sec(box,'⏸️ עצירת המשחק','<div class="pnote">{{KID_NAME}} יראה מסך רגוע עם החבר. ההתקדמות נשמרת קודם.</div>');
  const st=h('div','pstat hpzst');st.textContent=ok?'המשחק עצור ✓':on?'נשלח… ממתין למכשיר של {{KID_NAME}}':'המשחק פועל';s.appendChild(st);
  const b=h('button','bigbtn sm hpzbtn','<span>'+(on?(ok?'המשך את המשחק':'ביטול'):'⏸️ הפסקה עכשיו')+'</span>');
  b.onclick=()=>{const t=now();T.S().set.pz=on?{on:0,t,to:'kid',by:O.dev}:{on:1,t,to:'kid',by:O.dev};O.persist();O.famNow&&O.famNow();sfx.yes&&sfx.yes(1);re&&re();};s.appendChild(b);}
function remPanel(box,sec,re){const m=(T.S().set||{}).rem;
  const s=sec(box,/*PA_PANEL*/{}.reminder.title,'<div class="pnote">{{KID_NAME}} יראה תמונה גדולה וישמע אותה בקול — בסוף מה שהוא עושה עכשיו (עד דקה המתנה).</div>');
  if(remOk(m)&&now()-m.at<REM_OLD){const st=h('div','pstat hremst');st.textContent=remStat(m);s.appendChild(st);}
  const w=h('div','popt','<span>מתי:</span>');[[0,'עכשיו'],[5,'5 דק׳'],[10,'10 דק׳'],[15,'15 דק׳'],[30,'30 דק׳']].forEach(([v,n])=>{const b=h('button','pchip'+(remWhen===v?' on':''),n);b.onclick=()=>{remWhen=v;re&&re();};w.appendChild(b);});s.appendChild(w);
  const g=h('div','pbig');Object.entries(REM).forEach(([k,x])=>{const b=h('button','bigbtn sm','<span>'+x.p+'</span>');b.onclick=()=>{const t=now();T.S().set.rem={k,at:t+remWhen*60000,t,to:'kid',by:O.dev};O.persist();O.famNow&&O.famNow();sfx.yes&&sfx.yes(1);re&&re();};g.appendChild(b);});s.appendChild(g);
  /* #353: a typed message the friend says aloud (same "when", same delivery) */
  const send=x=>{const t=now();T.S().set.rem={k:'msg',x,at:t+remWhen*60000,t,to:'kid',by:O.dev};O.persist();O.famNow&&O.famNow();sfx.yes&&sfx.yes(1);re&&re();};
  const f=h('div','popt hmsgrow','<span>הודעה מהחבר:</span>');READY.forEach(x=>{const b=h('button','hready',x);b.onclick=()=>send(x);f.appendChild(b);});const i=document.createElement('input');i.type='text';i.className='pgin hmsgin';i.maxLength=MSG_MAX;i.dir='rtl';i.placeholder='מה החבר יגיד {{KID_NAME|ל}}?';i.setAttribute('aria-label','הודעה מהחבר');
  const sb=h('button','pchip hmsgsend','📣 שלח');const upd=()=>{sb.disabled=!i.value.trim();};upd();
  i.oninput=upd;i.onkeydown=e=>{e.stopPropagation();if(e.key==='Enter')sb.click();};
  sb.onclick=()=>{const x=i.value.trim().slice(0,MSG_MAX);if(x)send(x);};
  const g2=h('div','hmsgtype');g2.append(i,sb);f.appendChild(g2);s.appendChild(f);
  /* #674: what an AI helper (MCP, docs/mcp-guide.md) sent or changed, newest first; shown only when there is something */
  const ml=(T.S().set.mcpLog||[]).slice(-8).reverse();if(ml.length){const ai=h('div','pnote pmcplog','🤖 מה נשלח או שונה על ידי עוזר AI:');ml.forEach(x=>{const r=h('div','pstat');r.textContent=hm(x.t)+' · '+(/*PA_LABELS*/{}[x.tool]||x.tool)+(x.x?' · '+x.x:'');ai.appendChild(r);});s.appendChild(ai);}}

/* two big cards of other domains the kid did least today */
const fresh=dm=>{if(dm==='math'||dm==='arcade')return true;const dd=T.S().daily||{},dt=(dd.t||[]).concat(dd.q||[]);return T.dailyPool().some(id=>H.domOf(id)===dm&&!dt.includes(id));};   /* #634 a domain with a mission he has not played today */
function cards(ex){const r=day();return DOMS.filter(d=>d.id!==ex&&enabled(d.id)&&fresh(d.id)).map(d=>[d,(r.dom[d.id]|0)+Math.random()]).sort((a,b)=>a[1]-b[1]).slice(0,2).map(x=>x[0]);}
function goDom(dm,via){close();sfx.pop&&sfx.pop(3);
  const onPath=!!T.pathFirst&&!(T.S().set||{}).noDaily;   /* #834 the daily path only when the parent has it on */
  if(dm==='math'){const lv=T.nextLevel&&T.nextLevel();if(lv){if(onPath)T.pathFirst('math');else if(!O.save.story[lv.w.id+'-in'])O.showWorld(lv.w);else O.startLevel(lv);}else O.showJourney();return;}
  if(dm==='arcade'){window.TAL_arcade(O.showMap);return;}
  const tl=T.S().tl,dt=[...(((T.S().daily||{}).t)||[]),...(((T.S().daily||{}).q)||[])];let pool=T.dailyPool().filter(id=>H.domOf(id)===dm).sort((a,b)=>((tl[a]||{}).n|0)-((tl[b]||{}).n|0));
  const nw=pool.filter(id=>!dt.includes(id));if(nw.length)pool=nw;   /* #634 not a mission he already played today */
  const id=pool.length?O.pick(pool.slice(0,3)):null;
  if(id&&onPath){if(via&&O.evVia)O.evVia(via);T.pathFirst(id);return;}   /* #834 a path step: first among the open ones, so "continue" after it stays on the path */
  if(id){const d=T.dailyEnsure();(d.q=d.q||[]).includes(id)||d.q.push(id);O.persist();}if(id){if(via&&O.evVia)O.evVia(via);T.ACT[id].run(O.showMap);}else O.showMap();}
H.goDom=goDom;
function chooser(cls,dm,head,sub){const el=lock('htopic '+cls,`<div class="hfr"><span class="hav bob">${friend()}</span></div><h2>${head}</h2><div class="sub">${sub}</div>`);
  const row=h('div','hcards');cards(dm).forEach(d=>{const b=h('button','dcard',`<span class="dic"><span>${d.e}</span></span><b>${d.n}</b>`);b.style.setProperty('--dc',d.c);b.onclick=()=>goDom(d.id,'topic-card');row.appendChild(b);});el.firstChild.appendChild(row);
  const o=h('button','bigbtn hcont','<span>לְהַמְשִׁיךְ לְשַׂחֵק</span>');o.onclick=()=>{sfx.pop&&sfx.pop(1);close();after();};el.firstChild.appendChild(o);   /* #1725 straight back to what he was doing */
  sfx.star&&sfx.star(0);say(head+' '+sub+T.choiceSay(el,'.hcards b,.hcont span:last-child'));return el;}
/* #1725 once per domain per day, never a lock: the friend asks, the big button goes on */
function showTopic(dm){const r=day(),d=DOM(dm);r.sug[dm]=1;O.persist();
  return chooser('',dm,topicHead(d),TOPSUB);}
const TOPSUB='רוֹצֶה לְנַסּוֹת גַּם מַשֶּׁהוּ אַחֵר?';
function topicHead(d){return d.id==='arcade'?'שִׂחַקְנוּ הַמּוֹן בָּאַרְקֵייד הַיּוֹם!':`עָשִׂינוּ הַמּוֹן ${d.w} הַיּוֹם!`;}
/* #266 the chooser's fixed clips, for pregen; #6013 a free topic is never suggested (topicDue), so it has no line */
T.addChoices&&T.addChoices(DOMS.map(d=>d.n).concat(['לְהַמְשִׁיךְ לְשַׂחֵק']));T.addSay&&T.addSay(DOMS.filter(d=>!d.free).map(d=>topicHead(d)+' '+TOPSUB));
H.showTopic=showTopic;

/* ---------- #1727 the game never locks by itself: it asks the parent (a phone notification: לנעול / לא לנעול / לנדנד); no answer = no lock ----------
   set.lq.q = [{i, d (day), t, x (reason), a (0 | lock | no | nudge), at, by, k (1 = the kid's device acted)}]; both devices' lists are joined by id (core lqJoin, #6153); only the kid's play device
   asks and acts (O.kidDev, #617); the parent's phone only answers. At most 3 requests a day, one open at a time (2 h), a reason the parent refused is not asked again today. */
const LQ_MAX=3,LQ_OLD=2*3600e3,NUDGE='אוּלַי נְנַסֶּה מַשֶּׁהוּ אַחֵר?',LQ_WHAT={lock:'לנעול',no:'לא לנעול',nudge:'לנדנד'};
H.lq=()=>{const l=(T.S().set||{}).lq;return l&&Array.isArray(l.q)?l.q:[];};
const lqOpen=x=>!x.a&&now()-x.t<LQ_OLD;
H.lockAsk=reason=>{reason=String(reason||'').trim().slice(0,80);if(!reason||off()||(O.kidDev&&!O.kidDev()))return false;
  const q=H.lq(),d=O.today();
  if(q.filter(x=>x.d===d).length>=LQ_MAX||q.some(lqOpen)||q.some(x=>x.d===d&&x.x===reason&&x.a==='no'))return false;
  const x={i:now().toString(36)+Math.random().toString(36).slice(2,6),d,t:now(),x:reason,a:0};SETS().lq={q:q.concat([x]).slice(-20)};O.persist();O.famNow&&O.famNow();
  const f=O.family;if(f)try{fetch('/api/pp/'+f+'/ask',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({i:x.i,x:reason})}).catch(()=>{});}catch(e){}
  return true;};
H.lqAnswer=(i,a)=>{if(!LQ_WHAT[a])return false;const x=H.lq().find(y=>y.i===i);if(!x||x.a)return false;x.a=a;x.at=now();x.by=O.dev;T.S().set.lq={q:H.lq().slice()};O.persist();O.famNow&&O.famNow();return true;};
function lqCheck(atEnd,menu){if(!atEnd&&!menu)return false;const x=H.lq().find(y=>(y.a==='lock'||y.a==='nudge')&&!y.k&&y.at&&now()-y.at<LQ_OLD&&(!O.kidDev||O.kidDev(y)));if(!x)return false;
  x.k=1;T.S().set.lq={q:H.lq().slice()};O.persist();O.famNow&&O.famNow();
  if(x.a==='lock'){T.askStop&&T.askStop();return true;}
  const el=lock('hnudge',`<div class="hfr"><span class="hav bob">${friend()}</span></div><h2>${NUDGE}</h2>`);const o=h('button','bigbtn hcont','<span>לְהַמְשִׁיךְ</span>');o.onclick=()=>{sfx.pop&&sfx.pop(1);close();after();};el.firstChild.appendChild(o);
  sfx.star&&sfx.star(0);say(NUDGE);return true;}
T.addSay&&T.addSay([NUDGE]);T.addChoices&&T.addChoices(['לְהַמְשִׁיךְ']);
/* the parent's phone: one "לקבל התראות" button (Web Push), and the day's requests with their answers */
const PPK='oren4-pp';
const ppOn=()=>{try{return localStorage.getItem(PPK)==='1';}catch(e){return false;}};
const ppCan=()=>!!(O.family&&navigator.serviceWorker&&window.PushManager&&window.Notification);
const ppPost=(fam,p,b,signal)=>fetch('/api/pp/'+fam+'/'+p,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(b),signal});
const ppClear=()=>{try{localStorage.removeItem(PPK);}catch(e){}};
let ppBusy=false,ppFail='',ppPanelOpen=false,ppVersion=0;
async function ppCheck(fam,current){
  if(window.Notification?.permission!=='granted')return true;
  if(!ppCan())return false;
  const reg=await navigator.serviceWorker.getRegistration();
  const sub=await reg?.pushManager.getSubscription();
  if(!sub)return true;
  if(!current())return false;
  const reply=await ppPost(fam,'sub',{endpoint:sub.endpoint});
  return reply.status>=400&&reply.status<500;
}
O.on('screen',id=>{
  if(id!=='sPar'){ppPanelOpen=false;ppFail='';return;}
  if(ppPanelOpen)return;
  ppPanelOpen=true;
  const version=++ppVersion,fam=O.family;
  if(ppBusy||!ppOn())return;
  // A tap or a later opening owns the switch once the version changes.
  const current=()=>ppPanelOpen&&ppVersion===version&&O.family===fam;
  ppCheck(fam,current).catch(()=>false).then(invalid=>{
    if(!invalid||!current())return;
    ppClear();
    window.PDAY?.refresh();
  });
});
H.pushSub=async on=>{
  if(!ppCan()||(on&&Notification.permission==='denied'))return false;
  const fam=O.family,controller=new AbortController(),{signal}=controller;
  let remaining=15000,started,timer;
  const timeout=new Promise(resolve=>{
    signal.addEventListener('abort',()=>resolve(false),{once:true});
  });
  const startTimer=()=>{
    started=performance.now();
    timer=setTimeout(()=>controller.abort(),remaining);
  };
  // A browser operation may finish after the timeout even if fetch was aborted.
  const wait=async promise=>{
    const value=await promise;
    signal.throwIfAborted();
    return value;
  };
  const change=async()=>{
    const reg=await wait(navigator.serviceWorker.register('/sw.js'));
    await wait(navigator.serviceWorker.ready);
    if(on){
      const reply=await wait(fetch('/api/pp/key',{signal}));
      const {key}=await wait(reply.json());
      if(!key)return false;
      clearTimeout(timer);
      remaining-=performance.now()-started;
      if(remaining<=0)return false;
      const permission=await Notification.requestPermission();
      if(permission!=='granted')return false;
      startTimer();
      const b=atob(key.replace(/-/g,'+').replace(/_/g,'/')),a=new Uint8Array(b.length);
      for(let n=0;n<b.length;n++)a[n]=b.charCodeAt(n);
      const sub=await wait(reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:a}));
      if(!(await wait(ppPost(fam,'sub',{endpoint:sub.endpoint},signal))).ok)return false;
      try{localStorage.setItem(PPK,'1');}catch(e){}
    }else{
      const sub=await wait(reg.pushManager.getSubscription());
      if(sub){
        await wait(ppPost(fam,'unsub',{endpoint:sub.endpoint},signal));
        await wait(sub.unsubscribe());
      }
      ppClear();
    }
    return true;
  };
  startTimer();
  try{return await Promise.race([change(),timeout]);}
  finally{clearTimeout(timer);}
};
const ppLabel=on=>ppBusy
  ?(on?'⏳ מבטלים…':'⏳ מפעילים…')
  :(on?'🔔 התראות פועלות · לבטל':'🔔 לקבל התראות');
H.lqView=(box,d,sec,re)=>{const L=H.lq().filter(x=>x.d===d).sort((a,b)=>b.t-a.t),can=ppCan();if(!L.length&&!can)return;
  const s=sec(box,'🔔 בקשות נעילה','<div class="pnote">המשחק אף פעם לא נועל לבד: הוא שואל אתכם. בלי תשובה — לא ננעל.</div>');
  if(can&&d===O.today()){
    const on=ppOn(),b=h('button','pchip hppbtn'+(on?' on':''),ppLabel(on));
    const error=ppFail?h('div','pnote hpperr',ppFail):null;
    b.disabled=ppBusy;
    b.onclick=()=>{
      if(ppBusy)return;
      const wasOn=ppOn();
      ppBusy=b.disabled=true;
      const version=++ppVersion;
      ppFail='';
      error?.remove();
      b.textContent=ppLabel(wasOn);
      H.pushSub(!wasOn).catch(()=>false).then(done=>{
        ppBusy=false;
        if(ppPanelOpen&&ppVersion===version&&!done)ppFail=wasOn
          ?'ההתראות לא בוטלו. אפשר לנסות שוב.'
          :window.Notification?.permission==='denied'
            ?'ההתראות חסומות בדפדפן. צריך לאשר אותן בהגדרות הדפדפן לאתר הזה, ואז לנסות שוב.'
            :'ההתראות לא הופעלו. אפשר לנסות שוב.';
        re&&re();
      });
    };
    s.appendChild(b);
    if(error)s.appendChild(error);
  }
  L.forEach(x=>{const r=h('div','hlqrow'),hh=new Date(x.t),tm=String(hh.getHours()).padStart(2,'0')+':'+String(hh.getMinutes()).padStart(2,'0');
    r.appendChild(h('div','hlqx',tm+' · '+x.x));
    if(lqOpen(x)&&d===O.today()){const g=h('div','popt');Object.entries(LQ_WHAT).forEach(([a,n])=>{const b=h('button','pchip big hlq-'+a,n);b.onclick=()=>{H.lqAnswer(x.i,a);sfx.yes&&sfx.yes(1);re&&re();};g.appendChild(b);});r.appendChild(g);}
    else r.appendChild(h('div','hlqa',x.a?({lock:'נעלנו',no:'לא נעלנו',nudge:'נדנדנו'})[x.a]+(x.k?' · {{KID_NAME}} שמע ✓':' · נשלח…'):'ללא תשובה — לא ננעל'));
    s.appendChild(r);});};
/* a tap on the notification opens the game at /?lq=<lock|no|nudge|open>&i=<id>: the answer is written once the family save has brought the request */
(()=>{const m=/[?&]lq=(lock|no|nudge|open)&i=([\w-]{1,40})/.exec(location.search);if(!m)return;let n=0;
  const done=()=>{try{history.replaceState(null,'',location.pathname);}catch(e){}};
  const go=()=>{if(m[1]==='open'){done();T.login&&T.login(()=>T.parentPanel('day'));return true;}if(H.lqAnswer(m[2],m[1])){done();return true;}return false;};
  const tryit=()=>{if(go()||++n>40)return;setTimeout(tryit,1500);};setTimeout(tryit,1500);})();

/* ---------- parent panel (no nikud) ---------- */
/* part: 'today' = the reminder + today's log (day tab), 'set' = the settings (settings tab), none = all */
H.panel=(box,sec,re,part)=>{const c=cfg(),r=day();if(part!=='set'){pzPanel(box,sec,re);remPanel(box,sec,re);}
  const s1=part==='today'?null:sec(box,'הפסקות, ארוחות והחלפת נושא','<div class="pnote">בסוף פעילות (אף פעם לא באמצע שאלה): כל כמה דקות פעילות — הפסקה של כחצי דקה עם החבר, בסבב: מים, שירותים, תנועה, מנוחת עיניים. ארוחות: רק בשעה שהקלדתם כאן (ברירת מחדל: בלי). בזמן ארוחה המשחק עוצר עד "אכלתי" (לפחות 10 דקות, או סיסמת הורה). אחרי הרבה זמן באותו תחום — החבר מציע תחום אחר (פעם ביום לכל היותר), וכפתור גדול ממשיך לשחק. אף פעם לא נעילה.</div>');
  if(s1){const tg=h('div','popt','<span>תזכורות:</span>');[['water','💧 מים'],['toilet','🚽 שירותים'],['move','🤸 תנועה'],['eyes','👀 עיניים']].forEach(([k,n])=>{const b=h('button','pchip'+(c.off[k]?'':' on'),n);b.onclick=()=>{H.setCfg('off',{[k]:c.off[k]?0:1});re&&re();};tg.appendChild(b);});s1.appendChild(tg);
  const iv=h('div','popt','<span>הפסקה כל:</span>');[15,20,30].forEach(v=>{const b=h('button','pchip'+(c.brk===v?' on':''),v+' דק׳');b.onclick=()=>{H.setCfg('brk',v);re&&re();};iv.appendChild(b);});s1.appendChild(iv);
  const ml=h('div','popt','<span>ארוחות:</span>');MEALS.forEach(([k,,n])=>{const l=h('label','hml',n+' ');const i=document.createElement('input');i.type='time';i.className='pgin sm';i.value=c.meals[k]||'';i.setAttribute('aria-label','ארוחת '+n);
    i.onkeydown=e=>e.stopPropagation();i.onchange=()=>{if(/^\d\d:\d\d$/.test(i.value))H.setCfg('meals',{[k]:i.value});else if(!i.value)H.setCfg('meals',{[k]:0});};l.appendChild(i);ml.appendChild(l);});s1.appendChild(ml);
  const th=h('div','popt','<span>הצעה להחליף נושא:</span>');[[0,'כבוי'],[15,'אחרי 15 דק׳'],[30,'אחרי 30 דק׳']].forEach(([v,n])=>{const b=h('button','pchip'+(c.thr===v?' on':''),n);b.onclick=()=>{H.setCfg('thr',v);re&&re();};th.appendChild(b);});s1.appendChild(th);}
  if(part==='set')return s1;
  /* today's log */
  const BI={water:'💧',toilet:'🚽',move:'🤸',eyes:'👀'};
  const br=r.breaks.length?r.breaks.map(x=>`<span class="hlg${x.ok?'':' no'}">${BI[x.k]||''} ${x.t}</span>`).join(' '):'עוד לא היו הפסקות היום';
  const me=MEALS.filter(([k])=>r.meals[k]).map(([k,,n])=>{const m=r.meals[k];return `<span class="hlg">🍽️ ${n} ${hm(m.s)}${m.e?' – '+hm(m.e)+(m.p?' (הורה)':''):''}</span>`;}).join(' ');
  const s2=sec(box,'היום: הפסקות וזמן לפי תחום',`<div class="pnote">${br}${me?'<br>'+me:''}</div>`);
  const ds=DOMS.filter(d=>(r.dom[d.id]|0)>=30||r.act[d.id]);/* #621 not while he plays, nor once today has any minutes */
  if(!ds.length&&!(window.DAYLOG&&window.DAYLOG.playing())&&!Object.values(r.dom).some(v=>v>0))s2.appendChild(h('div','pnote','עוד לא שיחק היום'));
  ds.forEach(d=>{const row=h('div','prow',`<span class="pn">${d.e} ${d.p}</span><span class="pc">${Math.round((r.dom[d.id]|0)/60)} דק׳ · ${r.act[d.id]|0} פעילויות</span>`);
    s2.appendChild(row);});
  return s1;};

/* family sync: merge two saves' health maps (per day: max per field, union of lists) */
H.merge=(dst,src)=>{if(!src||typeof src!=='object')return dst;dst=dst||{};
  for(const [d,v] of Object.entries(src)){if(!v||typeof v!=='object')continue;const c=dst[d]=dst[d]||{};
    for(const k of ['on','ba'])c[k]=Math.max(+c[k]||0,+v[k]||0);
    for(const k of ['dom','act']){c[k]=c[k]||{};for(const [x,n] of Object.entries(v[k]||{}))c[k][x]=Math.max(+c[k][x]||0,+n||0);}
    for(const k of ['lt','sug']){c[k]=c[k]||{};for(const [x,n] of Object.entries(v[k]||{}))if(!c[k][x])c[k][x]=n;}
    c.meals=c.meals||{};for(const [x,m] of Object.entries(v.meals||{})){if(!m)continue;const e=c.meals[x]||{};const ms=Math.min(+e.s||Infinity,+m.s||Infinity);c.meals[x]={s:isFinite(ms)?ms:0,e:Math.max(+e.e||0,+m.e||0)};if(!c.meals[x].e)delete c.meals[x].e;if(e.p||m.p)c.meals[x].p=1;}
    const seen=new Map();for(const b of [...(c.breaks||[]),...(v.breaks||[])]){if(!b||!b.k)continue;const key=b.k+b.t;const e=seen.get(key);if(e){if(b.ok)e.ok=1;}else seen.set(key,Object.assign({},b));}
    c.breaks=[...seen.values()].sort((a,b)=>a.t<b.t?-1:1);}
  const ks=Object.keys(dst).sort();ks.slice(0,Math.max(0,ks.length-60)).forEach(k=>delete dst[k]);return dst;};
})();
