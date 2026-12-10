/* ===== THE PIZZA PARTY (#999, slice 3 of #682): ONE story action where math moves the story =====
   The chaser (the Mixer) grabbed the picnic. A whole pizza is left, cut into slices, and some friends are hungry. The kid SHARES it out evenly:
   he sets how many slices each friend gets with - / + (the plates fill up and the slices leave the pizza as he sets it) and presses "check".
   Right: every friend is happy and joins the party row on top (the world changes), the next pizza and friends are next.
   Wrong: nothing is built, one short line says slices are left over / not enough, he changes the number and retries (no limit, only the first check is marked).
   Three pizzas = one mission (a mission of the thinking tower, so the day path can pick it). The numbers come from the skill model
   (learn.js, skill 'a:pizza-share', levels 1-5): friends and slices each, so the pizza always shares out evenly; the first check of each pizza is
   recorded once, the round is closed at the end.
     PIZZA.says()   every kid sentence (registered with T.addSay for the voice pregen)
     PIZZA.range(l) {f:[min,max] friends, e:[min,max] slices each} at skill level l */
(()=>{'use strict';const O=window.OREN,T=window.TAL;if(!O||!T)return;const {h,$}=O;
const ID='pizza-share',SK='a:'+ID,N=3,SEP='⁣';
const RANGE=[{f:[2,2],e:[1,3]},{f:[2,3],e:[2,4]},{f:[3,4],e:[2,5]},{f:[4,5],e:[3,4]},{f:[4,6],e:[3,4]}];
const INTRO='הַמְּבַלְבֵּל לָקַח אֶת הַפִּקְנִיק! נִשְׁאֲרָה פִּיצָה, בּוֹא נְחַלֵּק אוֹתָהּ בְּשָׁוֶה בֵּין הַחֲבֵרִים.';
const ASK='כַּמָּה פְּרוּסוֹת מַגִּיעוֹת לְכָל חָבֵר?',HOW='בְּחַר מִסְפָּר, וְאַחַר כָּךְ בְּדֹק.';
const LEFT='נִשְׁאֲרוּ פְּרוּסוֹת. נְנַסֶּה שׁוּב!',SHORT='אֵין מַסְפִּיק פְּרוּסוֹת. נְנַסֶּה שׁוּב!';
const OK='כֻּלָּם קִבְּלוּ בְּשָׁוֶה וּשְׂמֵחִים!';
const DONE='כָּל הַחֲבֵרִים אָכְלוּ וּשְׂמֵחִים! הַמְּסִבָּה הִתְחִילָה.',TITLE='מְסִבַּת פִּיצָה',BTN='בְּדֹק';
const HC='תֵּן פְּרוּסָה אַחַת לְכָל חָבֵר, וְעוֹד פַּעַם, וְעוֹד פַּעַם.',HN='סְפֹר כַּמָּה פְּרוּסוֹת יֵשׁ בַּפִּיצָה, וְחַלֵּק לַחֲבֵרִים בְּשָׁוֶה.';/* #3157 the help ladder: clue, narrow, answer */
window.HELP_TEXTS=(window.HELP_TEXTS||[]).concat([HC,HN]);/* #3157 pregen makes the friend's hint lines */
const sayT=t=>'בַּפִּיצָה יֵשׁ '+t+' פְּרוּסוֹת.',sayF=f=>'וְיֵשׁ '+f+' חֲבֵרִים.';
const range=l=>RANGE[Math.max(1,Math.min(RANGE.length,l|0||1))-1];
const FMAX=Math.max(...RANGE.map(r=>r.f[1])),EMAX=Math.max(...RANGE.map(r=>r.e[1]));
const TLO=Math.min(...RANGE.map(r=>r.f[0]*r.e[0])),THI=Math.max(...RANGE.map(r=>r.f[1]*r.e[1]));
const MAXV=EMAX+3;
/* three different (friends, slices each) pairs of the level */
const pairsFor=lv=>{const r=range(lv),out=[],key=p=>p.f+'x'+p.e;
  for(let t=0;t<300&&out.length<N;t++){const p={f:O.rand(r.f[0],r.f[1]),e:O.rand(r.e[0],r.e[1])};if(!out.some(q=>key(q)===key(p)))out.push(p);}
  for(let e=r.e[0];out.length<N;e++)out.push({f:r.f[0],e});return out;};
/* original art: the pizza is cut into t equal wedges (viewBox 100x100); a friend is a round face with a plate (viewBox 40x44) */
const wedge=(k,t)=>{const a0=-Math.PI/2+k*2*Math.PI/t,a1=-Math.PI/2+(k+1)*2*Math.PI/t,R=46,P=a=>(50+R*Math.cos(a)).toFixed(1)+' '+(50+R*Math.sin(a)).toFixed(1),am=(a0+a1)/2;
  const px=(50+R*.62*Math.cos(am)).toFixed(1),py=(50+R*.62*Math.sin(am)).toFixed(1);
  return `<g class="pzw" data-k="${k}"><path d="M50 50L${P(a0)}A${R} ${R} 0 ${t===1?1:0} 1 ${P(a1)}Z" fill="#f5c451" stroke="#c0702a" stroke-width="${t>12?1.2:2}" stroke-linejoin="round"/><circle cx="${px}" cy="${py}" r="${t>12?2.6:4}" fill="#d9443a"/></g>`;};
const pizzaSVG=t=>`<svg class="pzpizza" viewBox="0 0 100 100" aria-hidden="true"><circle class="pzbase" cx="50" cy="50" r="49" fill="#d98a3a"/>${Array.from({length:t},(_,k)=>wedge(k,t)).join('')}</svg>`;
const HUES=['#ffd9b0','#f6c79a','#ffe0c2','#e8b98a','#f9d5b4','#edc096'];
const faceSVG=i=>`<svg class="pzface" viewBox="0 0 40 40" aria-hidden="true"><circle cx="20" cy="20" r="17" fill="${HUES[i%HUES.length]}" stroke="#a8743c" stroke-width="2"/><circle cx="14" cy="17" r="2" fill="#333"/><circle cx="26" cy="17" r="2" fill="#333"/><path class="m1" d="M14 27H26" stroke="#7a4a2a" stroke-width="2.4" stroke-linecap="round"/><path class="m2" d="M12 24C15 33 25 33 28 24Z" fill="#fff" stroke="#7a4a2a" stroke-width="2" stroke-linejoin="round"/></svg>`;
const miniSVG='<svg class="pzmini" viewBox="0 0 20 20" aria-hidden="true"><path d="M10 18L2 4C7 1 13 1 18 4Z" fill="#f5c451" stroke="#c0702a" stroke-width="1.6" stroke-linejoin="round"/><circle cx="10" cy="8" r="2" fill="#d9443a"/></svg>';
function run(back){const LN=window.LEARN;let lv=1;
  if(LN&&LN.start)try{LN.setMax(SK,RANGE.length);lv=LN.start(SK,1)|0||1;}catch(e){lv=1;}
  let HB=null;const pairs=pairsFor(lv);let i=0,err=0,gems=0,lock=false,missed=false,misses=0,t0=Date.now(),val=0,joined=0;
  O.setScreen('sTal','sea',back);const s=$('#sTal');s.innerHTML='';
  const wrap=h('div','pizza');s.appendChild(wrap);
  wrap.innerHTML=`<div class="pzparty"></div><div class="pztable"><div class="pzpizzabox"></div><div class="pzfriends"></div></div>`+
   `<div class="pzsay"></div><div class="pzstep"><button class="bigbtn pzminus" aria-label="-">−</button><b class="pznum ltr">0</b><button class="bigbtn pzplus" aria-label="+">+</button></div><button class="bigbtn pzcheck">${BTN}</button>`;
  const q=c=>wrap.querySelector(c),party=q('.pzparty'),pbox=q('.pzpizzabox'),fr=q('.pzfriends'),say=q('.pzsay'),num=q('.pznum'),chk=q('.pzcheck');
  const cur=()=>pairs[i],total=()=>cur().f*cur().e;
  /* the plates show what each friend has been given; the pizza loses exactly that many slices */
  const paint=()=>{const {f}=cur(),t=total(),taken=Math.min(t,val*f);
    pbox.querySelectorAll('.pzw').forEach((w,k)=>w.classList.toggle('gone',k<taken));
    pbox.classList.toggle('empty',taken>=t);/* #3157: nothing left = an empty tray, not a whole pizza */
    fr.querySelectorAll('.pzplate').forEach(p=>{p.innerHTML=miniSVG.repeat(Math.min(val,MAXV));});};
  const setVal=v=>{val=Math.max(0,Math.min(MAXV,v));num.textContent=val;paint();};
  const hook=()=>{window.__pizza={friends:cur().f,each:cur().e,total:total(),round:i,level:lv,pairs:pairs.map(p=>({f:p.f,e:p.e}))};};
  const show=first=>{const {f}=cur(),t=total();lock=false;missed=false;misses=0;t0=Date.now();/* #1924 question event: ids and numbers only */if(O.evQ)O.evQ(ID+'|'+i+':'+(cur().f+"x"+cur().e),{m:ID,lv});
    pbox.innerHTML=pizzaSVG(t);
    fr.innerHTML=Array.from({length:f},(_,k)=>`<div class="pzfriend">${faceSVG(joined+k)}<div class="pzplate"></div></div>`).join('');
    setVal(0);say.textContent=first?INTRO:sayT(t)+' '+sayF(f);T.hudT(TITLE,T.progressBar(i,N));hook();chk.disabled=false;helpBtn();
    O.sayNow=(first?INTRO+SEP:'')+sayT(t)+SEP+sayF(f)+SEP+ASK+SEP+HOW;};
  const helpBtn=()=>{if(window.HELP&&HELP.button){HB=HELP.button(wrap,{steps:3,clue:()=>HC,narrow:()=>HN,answer:()=>{if(!lock){/* #3157 the help answer is a miss, like a wrong check; #3180 hp:1 = not a wrong attempt for the topic rank */if(!missed){missed=true;err++;if(LN&&LN.record)try{(O.evAns&&O.evAns(0,{m:ID,lv,tr:0,hp:1}),LN.record(SK,false,true,Date.now()-t0));}catch(x){}}setVal(cur().e);}return `<b class="hq-a">${cur().e}</b>`;}});}};
  const finish=()=>{if(LN&&LN.done)try{LN.done(SK);}catch(e){}O.persist();say.textContent=DONE;O.say(T.spk(DONE));
    setTimeout(()=>{if(!wrap.isConnected)return;T.finishAct(ID,err,N,gems,back,()=>run(back),TITLE);},O.D(1500));};
  q('.pzminus').onclick=()=>{if(!lock)setVal(val-1);};q('.pzplus').onclick=()=>{if(!lock)setVal(val+1);};
  chk.onclick=()=>{if(lock||!wrap.isConnected)return;const {f,e}=cur();
    if(val!==e){if(!missed){missed=true;err++;if(LN&&LN.record)try{(O.evAns&&O.evAns(0,{m:ID,lv,tr:0}),LN.record(SK,false,true,Date.now()-t0));}catch(x){}}
      O.sfx.no();if(HB&&HB.offer&&++misses>=2)HB.offer();const m=val*f<total()?LEFT:SHORT;say.textContent=m;O.say(T.spk(m));return;}
    lock=true;chk.disabled=true;
    if(!missed&&LN&&LN.record)try{(O.evAns&&O.evAns(1,{m:ID,lv,tr:0}),LN.record(SK,true,true,Date.now()-t0));}catch(x){}
    const g=missed?1:2;gems+=g;O.addGems(g,chk);O.sfx.ok(i);
    /* the world changes: everybody has an equal share and is happy, and the fed friends join the party row on top */
    fr.querySelectorAll('.pzfriend').forEach(x=>x.classList.add('happy'));
    for(let k=0;k<f;k++){party.insertAdjacentHTML('beforeend',`<span class="pzguest">${faceSVG(joined+k).replace('class="pzface"','class="pzface happy"')}</span>`);}
    joined+=f;
    say.textContent=OK;O.say(T.spk(OK));
    setTimeout(()=>{if(!wrap.isConnected)return;i++;if(i>=N)finish();else show(false);},O.D(2400));};
  show(true);}
const act={id:ID,name:'מְסִבַּת פִּיצָה',icon:()=>'<span style="font-size:34px">🍕</span>',run};
const addAct=(bid,a)=>{const b=T.BUILD.find(x=>x.id===bid);if(!b||T.ACT[a.id])return;a.b=b;b.acts.push(a);T.ACT[a.id]=a;};
addAct('think',act);
const says=()=>[HC,HN,INTRO,ASK,HOW,LEFT,SHORT,OK,DONE,TITLE,BTN,...Array.from({length:THI-TLO+1},(_,k)=>sayT(TLO+k)),...Array.from({length:FMAX-1},(_,k)=>sayF(2+k))];
T.addSay&&T.addSay(says());T.addChoices&&T.addChoices([TITLE]);
window.PIZZA={says,range,RANGE};
})();
