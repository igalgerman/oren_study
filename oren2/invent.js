/* ===== 🤖 INVENTION MACHINE (#1020, idea 4 of #673): free creation. The kid taps 2-3 big parts (each = a shape + a colour + a sound + a silly word);
   the parts stack into a funny creature that moves, makes its sound and says its words. No right or wrong, no score, no timer.
   Creations are saved (the last MAX, plain part ids) and shown as small pictures: tap one and it plays again.
   Original art only (inline SVG shapes) and the game's own synth tones. Pack file: a cabinet in the arcade hall (T.arcExtra, like the jump world). ===== */
(()=>{'use strict';const O=window.OREN,T=window.TAL;if(!O||!T)return;const {h,$}=O;const sfx=O.sfx,D=O.D||(x=>x);
const TITLE='מְכוֹנַת הַהַמְצָאוֹת';
const RULE='בְּחַר שְׁנַיִם אוֹ שְׁלוֹשָׁה חֲלָקִים, וְנִרְאֶה מָה יָצָא!';
const MORE='עוֹד חֵלֶק אֶחָד, וְהַיְּצוּר יָזוּז!';
const MAX=8,MAXP=3;   /* the size cap: at most MAX saved creations of at most MAXP parts */
/* 8 parts: a shape, a colour, a sound (midi notes + a wave; tone(f,t,dur,{type,slide,vol,vib})), a silly word the creature says, a way to move */
const NS=(n,ro,ri)=>{const p=[];for(let i=0;i<n*2;i++){const a=Math.PI*i/n-Math.PI/2,r=i%2?ri:ro;p.push((40+Math.cos(a)*r).toFixed(1)+','+(40+Math.sin(a)*r).toFixed(1));}return p.join(' ');};
const PARTS=[
 {id:'ball',w:'בּוּם',c:'#ff4b5c',mv:'bounce',sh:'<circle cx="40" cy="40" r="34"/>',snd:[{f:45,s:36,d:.28,t:'sine',v:.28}]},
 {id:'star',w:'צִיף',c:'#ffd23f',mv:'spin',sh:`<polygon points="${NS(5,36,15)}"/>`,snd:[{f:88,s:96,d:.2,t:'triangle',v:.12}]},
 {id:'box',w:'טוֹק',c:'#3d8bff',mv:'squash',sh:'<rect x="8" y="8" width="64" height="64" rx="12"/>',snd:[{f:60,d:.08,t:'square',v:.12},{f:55,d:.1,t:'square',v:.1}]},
 {id:'tri',w:'פִּיפּ',c:'#3cd070',mv:'wiggle',sh:'<polygon points="40,6 75,70 5,70" stroke-linejoin="round"/>',snd:[{f:79,d:.07,t:'triangle',v:.14},{f:84,d:.12,t:'triangle',v:.14}]},
 {id:'cloud',w:'הוּ',c:'#b48cff',mv:'float',sh:'<g><circle cx="24" cy="48" r="18"/><circle cx="42" cy="34" r="22"/><circle cx="58" cy="48" r="17"/><rect x="24" y="48" width="34" height="17"/></g>',snd:[{f:64,d:.4,t:'sine',v:.16,vib:1}]},
 {id:'spike',w:'קְרַק',c:'#ff8a3d',mv:'pulse',sh:`<polygon points="${NS(8,38,22)}"/>`,snd:[{f:52,s:36,d:.22,t:'sawtooth',v:.1,lp:1400}]},
 {id:'ring',w:'לָה',c:'#ff4fd8',mv:'flip',sh:'<circle cx="40" cy="40" r="27" fill="none" stroke-width="{W}"/>',snd:[{f:72,s:77,d:.4,t:'sine',v:.16,vib:1}]},
 {id:'drop',w:'בְּלוּפּ',c:'#36d6ff',mv:'wobble',sh:'<path d="M40 5C58 28 71 43 71 54A31 31 0 0 1 9 54C9 43 22 28 40 5Z"/>',snd:[{f:70,s:86,d:.14,t:'sine',v:.2},{f:62,s:55,d:.14,t:'sine',v:.14}]}];
const P=id=>PARTS.find(p=>p.id===id);
T.addSay&&T.addSay([RULE,MORE,TITLE+'.'].concat(PARTS.map(p=>p.w)));T.addChoices&&T.addChoices([TITLE]);   /* #266 for pregen */
/* one part as a picture; the top one of a creature gets eyes */
const svg=(p,eyes)=>`<svg viewBox="0 0 80 80" aria-hidden="true"><g fill="#4a3a6a" stroke="#4a3a6a" stroke-width="6" stroke-linejoin="round">${p.sh.replace('{W}',20)}</g><g fill="${p.c}" stroke="${p.c}" stroke-width="0" stroke-linejoin="round">${p.sh.replace('{W}',14)}</g>${eyes?'<g><circle cx="29" cy="34" r="8" fill="#fff"/><circle cx="51" cy="34" r="8" fill="#fff"/><circle cx="31" cy="35" r="4" fill="#1a0b3d"/><circle cx="53" cy="35" r="4" fill="#1a0b3d"/></g>':''}</svg>`;
/* the saved creations: plain id lists, cleaned and capped on every read (an old or broken save never breaks the screen) */
const clean=l=>(Array.isArray(l)?l:[]).map(a=>(Array.isArray(a)?a:[]).filter(id=>P(id)).slice(0,MAXP)).filter(a=>a.length>=2).slice(-MAX);
const store=()=>{const s=T.S();if(!s.inv||typeof s.inv!=='object'||Array.isArray(s.inv))s.inv={};s.inv.list=clean(s.inv.list);return s.inv;};
/* #2387 a resumed creation (tapped in the album, then changed) is saved as a NEW copy; the original is never overwritten or pushed out by that copy */
const keep=(ids,src)=>{const v=store(),k=ids.join();v.list=v.list.filter(a=>a.join()!==k);v.list.push(ids.slice());
  while(v.list.length>MAX){const j=v.list.findIndex(a=>!src||a.join()!==src);v.list.splice(j<0?0:j,1);}O.persist();};
const snd=()=>(O.save.snd|0)>=1&&O.audio&&O.audio();
const playSound=(ids)=>{if(!snd())return;const NT=O.NT,t0=O.A?O.A.ctx.currentTime:0;ids.forEach((id,i)=>{let t=t0+i*.4;P(id).snd.forEach(n=>{try{O.tone(NT(n.f),t,n.d,{type:n.t,vol:n.v,slide:n.s?NT(n.s):0,vib:n.vib,lp:n.lp});}catch(e){}t+=n.d+.03;});});};
let cur=null;O.on('screen',()=>{if(cur)cur();});
const locked=()=>document.body.classList.contains('tlocked')||!!document.querySelector('.tlock:not(.tyay),.hlock');
function open(back){const back0=back||O.showMap;T.setKey(null);O.setScreen('sTal','final',back0);T.hudT(TITLE);setTimeout(()=>T.limCheck&&T.limCheck(),0);
  const s=$('#sTal');s.innerHTML='';const box=h('div','iv');
  const stage=h('div','iv-stage');const slots=h('div','iv-slots');stage.appendChild(slots);
  const hint=h('div','iv-hint',RULE);
  const saved=h('div','iv-saved');
  const grid=h('div','iv-parts');
  const clear=h('button','iv-clear','🔄');clear.setAttribute('aria-label','מַתְחִילִים מֵחָדָשׁ');clear.hidden=true;stage.appendChild(clear);
  box.append(stage,hint,grid,saved);s.appendChild(box);
  let mine=[],alive=true,vt=null,pt=null,from='';/* #2387 the album creature being changed */
  const stop=()=>{alive=false;clearTimeout(vt);clearTimeout(pt);if(cur===stop)cur=null;};
  const draw=()=>{slots.innerHTML='';mine.forEach((id,i)=>{const p=P(id),el=h('div','iv-p mv-'+p.mv,svg(p,i===0));el.style.setProperty('--d',(i*.3)+'s');slots.appendChild(el);});
    for(let i=mine.length;i<MAXP;i++)slots.appendChild(h('div','iv-empty'));
    stage.classList.toggle('has',mine.length>0);clear.hidden=!mine.length;hint.textContent=mine.length===1?MORE:mine.length?'':RULE;hint.hidden=mine.length>1;};
  const showSaved=()=>{saved.innerHTML='';const l=store().list;saved.hidden=!l.length;l.slice().reverse().forEach(ids=>{const b=h('button','iv-mini');b.setAttribute('aria-label','הַמְצָאָה');
    b.innerHTML=ids.map((id,i)=>`<span class="iv-m">${svg(P(id),i===0)}</span>`).join('');b.onclick=()=>{if(locked())return;mine=ids.slice();from=ids.join();draw();perform();};saved.appendChild(b);});};
  /* the creature moves, makes its sounds and says its silly words (each word its own clip, after the sounds) */
  /* #1603 one waiting voice: a new tap replaces the word (or words) still waiting, so fast taps never fill the voice line; the page keeps one timer, not one per tap */
  const spk=(ids,ms)=>{clearTimeout(vt);vt=O.later(ms,()=>{if(!alive||!box.isConnected)return;O.hush();ids.forEach(id=>O.say(T.spk?T.spk(P(id).w):P(id).w));},'word');};
  const perform=()=>{stage.classList.remove('play');void stage.offsetWidth;stage.classList.add('play');playSound(mine);const ms=mine.length*400+250;
    clearTimeout(pt);pt=setTimeout(()=>{if(alive)stage.classList.remove('play');},ms);spk(mine.slice(),ms-150);};
  const add=id=>{if(locked())return;if(mine.length>=MAXP)mine.shift();mine.push(id);draw();
    if(mine.length>=2){keep(mine,from);showSaved();perform();}else{sfx.pop(3);spk([id],60);}};
  PARTS.forEach(p=>{const b=h('button','iv-part',svg(p));b.setAttribute('aria-label',p.w);b.onclick=()=>add(p.id);grid.appendChild(b);});
  stage.onclick=()=>{if(mine.length>=2&&!locked())perform();};
  clear.onclick=()=>{mine=[];from='';draw();sfx.pop(1);};
  draw();showSaved();O.sayNow=T.spk?T.spk(RULE):RULE;cur=stop;
  window.__invent={get mine(){return mine.slice();},add,perform,get saved(){return store().list;},MAX,MAXP,PARTS};}
window.TAL_invent=open;T.invent=open;
(T.arcExtra=T.arcExtra||[]).push({id:'invent',n:TITLE,e:'💡',c:'#ffb02e',d:'מְחַבְּרִים חֲלָקִים לִיצוּר מַצְחִיק',run:open});
})();
