/* ===== 🌳 JUMP WORLD (#669, design docs/design/669-jump-world.md): a calm side-scrolling meadow. Walk, jump over the pits, reach the ONE door:
   it opens an existing mission; finishing it turns the door gold. No enemies, no timer, no lives; a fall returns gently to the edge.
   Original blob hero and art (canvas), existing sounds. Pack file: adds the door "עוֹלָם הַקְּפִיצוֹת" to the home doors (talents.js doorsEl). ===== */
(()=>{'use strict';const O=window.OREN,T=window.TAL;if(!O||!T)return;const {h,$}=O;const sfx=O.sfx,D=O.D||(x=>x);
const TITLE='עוֹלָם הַקְּפִיצוֹת';
const RULE='לֵךְ אֶל הַדֶּלֶת, וּקְפֹץ מֵעַל הַבּוֹרוֹת!';
const FALL='אֵין בְּעָיָה, אֶפְשָׁר לְנַסּוֹת שׁוּב!';
const GOLD='הַדֶּלֶת הִזְהִיבָה! כָּל הַכָּבוֹד!';
T.addSay&&T.addSay([RULE,FALL,GOLD,TITLE+'.']);T.addChoices&&T.addChoices([TITLE]);   /* #266 for pregen */
/* the world: logical units, 360 high; ground top at GY. Pits are [from,to]; the one door stands at DOOR_X. */
const GY=290,W=2300,PITS=[[640,770],[1320,1460]],DOOR_X=2080,SPEED=210,JUMPV=560,GRAV=1500;
const state={x:80,done:false};   /* kept while the app runs (saved progress is the next slice) */
const pickMission=()=>{const p=T.dailyPool?T.dailyPool():[];return p.find(id=>T.ACT&&T.ACT[id]&&T.ACT[id].run);};
const inPit=x=>PITS.find(([a,b])=>x>a+14&&x<b-14);
/* #669 review: the meadow lives only while its screen is up. Any screen change (the ‹ button, a mission, reopening) stops the loop and the key handlers. */
let cur=null;O.on('screen',()=>{if(cur)cur();});
/* #669 tester: the day's time lock (.tlock, not the short 'more time' cheer .tyay) or a rest lock (.hlock) freezes the meadow: no walking, no door, no mission behind it */
const locked=()=>document.body.classList.contains('tlocked')||!!document.querySelector('.tlock:not(.tyay),.hlock');
function open(back){const back0=back||O.showMap;T.setKey(null);O.setScreen('sTal','meadow',back0);T.hudT(TITLE);if(T.health&&T.health.idle)T.health.idle();setTimeout(()=>T.limCheck&&T.limCheck(),0);   /* the meadow is not an activity: a day/rest lock applies at once (mission done or left with ‹) */
  const s=$('#sTal');s.innerHTML='';const box=h('div','jw');
  box.appendChild(h('div','jw-rule',RULE));
  const cv=h('canvas','jw-cv');cv.setAttribute('aria-label',TITLE);box.appendChild(cv);
  const pad=h('div','jw-pad','');const bL=h('button','bigbtn jw-b jw-l','◀'),bR=h('button','bigbtn jw-b jw-r','▶'),bJ=h('button','bigbtn gold jw-b jw-j','⬆ <span>קְפֹץ</span>');
  bL.setAttribute('aria-label','שְׂמֹאלָה');bR.setAttribute('aria-label','יָמִינָה');pad.append(bL,bR,bJ);box.appendChild(pad);s.appendChild(box);
  O.sayNow=T.spk?T.spk(state.done?GOLD:RULE):(state.done?GOLD:RULE);
  const g=cv.getContext('2d');
  const hero={x:state.x,y:GY,vy:0,face:1,t:0};let left=0,right=0,air=false,alive=true,last=0,msg=0,falls=0,opened=false;
  const jump=()=>{if(!alive||air)return;air=true;hero.vy=-JUMPV;sfx.jump?sfx.jump():sfx.pop(3);};
  const hold=(b,set)=>{b.onpointerdown=e=>{e.preventDefault();set(1);};['pointerup','pointerleave','pointercancel'].forEach(ev=>b.addEventListener(ev,()=>set(0)));};
  hold(bL,v=>{left=v;});hold(bR,v=>{right=v;});bJ.onpointerdown=e=>{e.preventDefault();jump();};
  const kd=e=>{if(!alive||locked())return;if(e.key==='ArrowLeft')left=1;else if(e.key==='ArrowRight')right=1;else if(e.key===' '||e.key==='ArrowUp'){e.preventDefault();jump();}else return;e.preventDefault();};
  const ku=e=>{if(e.key==='ArrowLeft')left=0;else if(e.key==='ArrowRight')right=0;};
  document.addEventListener('keydown',kd);document.addEventListener('keyup',ku);
  const stop=()=>{alive=false;if(cur===stop)cur=null;document.removeEventListener('keydown',kd);document.removeEventListener('keyup',ku);};
  const goMission=()=>{if(opened||locked())return;opened=true;const id=pickMission();stop();if(!id){back0();return;}
    const n0=((T.S().tl[id]||{}).n|0);state.x=DOOR_X-110;
    const ret=()=>{if(((T.S().tl[id]||{}).n|0)>n0&&!O.navBack)state.done=true;open(back0);};
    T.ACT[id].run(ret);};
  /* one physics step (ms), shared by the loop and the test hook */
  const tick=ms=>{if(!alive)return;if(locked()){left=right=0;return;}const dt=Math.min(50,ms)/1000;
    const dir=right-left;if(dir){hero.x=Math.max(20,Math.min(W-20,hero.x+dir*SPEED*dt));hero.face=dir;hero.t+=dt;}
    if(air||inPit(hero.x)){air=true;hero.vy+=GRAV*dt;hero.y+=hero.vy*dt;
      if(hero.y>=GY&&!inPit(hero.x)){hero.y=GY;hero.vy=0;air=false;}
      if(hero.y>GY+90){/* a fall: gently back to the left edge of that pit, nothing lost */const p=PITS.find(([a,b])=>hero.x>a&&hero.x<b)||PITS[0];hero.x=p[0]-30;hero.y=GY;hero.vy=0;air=false;falls++;msg=2200;sfx.pop(1);O.say&&O.say(T.spk?T.spk(FALL):FALL);}}
    else hero.y=GY;
    if(msg>0)msg-=ms;
    if(!state.done&&!air&&Math.abs(hero.x-DOOR_X)<34)goMission();};
  const fit=()=>{const r=window.devicePixelRatio||1,w=Math.round(cv.clientWidth*r),hh=Math.round(cv.clientHeight*r);if(cv.width!==w||cv.height!==hh){cv.width=w;cv.height=hh;}};
  const draw=()=>{fit();const sc=cv.height/360,vw=cv.width/sc;const cx=Math.max(0,Math.min(W-vw,hero.x-vw/2));
    g.setTransform(1,0,0,1,0,0);const sky=g.createLinearGradient(0,0,0,cv.height);sky.addColorStop(0,'#7fd3ff');sky.addColorStop(1,'#d8f5ff');g.fillStyle=sky;g.fillRect(0,0,cv.width,cv.height);
    g.setTransform(sc,0,0,sc,0,0);
    g.fillStyle='#ffffff';[[200,60],[700,90],[1250,50],[1800,80]].forEach(([x,y])=>{const px=x-cx*.4;g.beginPath();g.arc(px,y,22,0,7);g.arc(px+26,y+4,18,0,7);g.arc(px-24,y+6,16,0,7);g.fill();});
    g.fillStyle='#9edb8a';[[300,150],[900,190],[1500,160],[2100,180]].forEach(([x,r])=>{g.beginPath();g.arc(x-cx*.6,GY+40,r,Math.PI,0);g.fill();});
    g.translate(-cx,0);
    let from=0;[...PITS,[W,W]].forEach(([a,b])=>{g.fillStyle='#8a6a3f';g.fillRect(from,GY,a-from,360-GY);g.fillStyle='#4ea84f';g.fillRect(from,GY,a-from,12);g.fillStyle='#6bc46a';g.fillRect(from,GY+12,a-from,10);from=b;});
    g.fillStyle='#5aa85a';[160,420,960,1180,1700,1900].forEach(x=>{g.fillRect(x,GY-14,5,14);g.fillRect(x+9,GY-20,5,20);});
    [[1000,'#ff7eb6'],[1600,'#ffd166'],[360,'#ffd166']].forEach(([x,c])=>{g.fillStyle='#3f8f3a';g.fillRect(x,GY-22,3,22);g.fillStyle=c;g.beginPath();g.arc(x+1,GY-26,7,0,7);g.fill();});
    /* the one door: wood, turns gold when its mission is done */
    const dc=state.done?'#f2c230':'#b07a45',df=state.done?'#b88a12':'#6b4423';g.fillStyle=df;g.fillRect(DOOR_X-34,GY-96,68,96);g.fillStyle=dc;g.fillRect(DOOR_X-28,GY-90,56,90);
    g.fillStyle=df;g.font='bold 34px sans-serif';g.textAlign='center';g.fillText('1',DOOR_X,GY-40);g.fillStyle=state.done?'#fff3b0':'#ffd166';g.beginPath();g.arc(DOOR_X+17,GY-34,4,0,7);g.fill();
    /* the hero: a round friendly blob, original */
    const bob=air?0:Math.abs(Math.sin(hero.t*9))*3;const hx=hero.x,hy=hero.y-bob;const sq=air?(hero.vy<0?1.08:.96):1;
    g.fillStyle='rgba(0,0,0,.15)';g.beginPath();g.ellipse(hx,GY+2,22,5,0,0,7);g.fill();
    g.fillStyle='#ff7a59';g.beginPath();g.ellipse(hx,hy-24,24/sq,24*sq,0,0,7);g.fill();
    g.fillStyle='rgba(0,0,0,.12)';g.beginPath();g.ellipse(hx+(hero.face>0?-6:6),hy-18,14,14,0,0,7);g.fill();
    g.fillStyle='#fff';g.beginPath();g.arc(hx+hero.face*6,hy-30,6,0,7);g.arc(hx+hero.face*17,hy-30,6,0,7);g.fill();
    g.fillStyle='#1a0b3d';g.beginPath();g.arc(hx+hero.face*8,hy-30,3,0,7);g.arc(hx+hero.face*19,hy-30,3,0,7);g.fill();
    g.fillStyle='#1a0b3d';const lg=air?4:Math.sin(hero.t*14)*4;g.fillRect(hx-10,hy-2,8,6+lg);g.fillRect(hx+3,hy-2,8,6-lg);
    if(msg>0||state.done){g.setTransform(sc,0,0,sc,0,0);const tx=msg>0?FALL:GOLD;g.font='bold 22px sans-serif';g.direction='rtl';g.textAlign='center';const tw=g.measureText(tx).width;
    g.fillStyle='rgba(255,255,255,.88)';g.beginPath();g.roundRect?g.roundRect(vw/2-tw/2-14,18,tw+28,32,16):g.rect(vw/2-tw/2-14,18,tw+28,32);g.fill();g.fillStyle='#1a0b3d';g.fillText(tx,vw/2,42);}};
  const loop=now=>{if(!alive||!cv.isConnected){stop();return;}if(O.paused||locked()){last=now;requestAnimationFrame(loop);return;}const ms=Math.min(50,now-last)*(window.__fast?3:1);last=now;tick(ms);draw();requestAnimationFrame(loop);};
  state.x=hero.x;
  window.__jump={tick,draw,jump,hero,state,put:x=>{hero.x=x;hero.y=GY;hero.vy=0;air=false;},keys:(l,r)=>{left=l;right=r;},get air(){return air;},get falls(){return falls;},get alive(){return alive;},W,PITS,DOOR_X,GY,SPEED};
  cur=stop;last=performance.now();requestAnimationFrame(loop);}
window.TAL_jump=open;T.jump=open;
})();
