/* ===== THE HARBOR SHOP (#682): ONE story action where math moves the story =====
   The chaser (the Mixer) took pieces of the ship. At the harbor shop the kid buys them back: the stall shows one item with its price, he taps
   coins (1, 2, 5, 10; the coin board and its tap rules are #418's) onto the tray until the sum is the price, then "check".
   Right: the item flies from the stall onto the ship and the stall shows the next one (the world changes). Wrong: nothing moves, the tray stays,
   one short line says too little / too much, and he fixes it and tries again (no limit, no penalty beyond the first-try mark).
   Three items = one mission (a mission of the thinking tower, so the day path can pick it). The prices come from the skill model (learn.js,
   skill 'a:shop-coins', levels 1-5): a first-try answer of each item is recorded once, the round is closed at the end.
     SHOP.says()   every kid sentence (registered with T.addSay for the voice pregen)
     SHOP.range(l) [min, max] price at skill level l */
(()=>{'use strict';const O=window.OREN,T=window.TAL;if(!O||!T||!O.coinBoard)return;const {h,$}=O;
const ID='shop-coins',SK='a:'+ID,N=3,SEP='⁣';
const RANGE=[[2,5],[3,9],[6,14],[8,20],[12,29]];
const ITEMS=[
 {k:'rope',say:'אֲנַחְנוּ קוֹנִים חֶבֶל לַסְּפִינָה.',ok:'קָנִינוּ חֶבֶל! הוּא כְּבָר עַל הַסְּפִינָה.'},
 {k:'flag',say:'אֲנַחְנוּ קוֹנִים דֶּגֶל לַסְּפִינָה.',ok:'קָנִינוּ דֶּגֶל! הוּא מְנַפְנֵף עַל הַתֹּרֶן.'},
 {k:'lamp',say:'אֲנַחְנוּ קוֹנִים פָּנָס לַסְּפִינָה.',ok:'קָנִינוּ פָּנָס! הוּא מֵאִיר אֶת הַסְּפִינָה.'}];
const INTRO='הַמְּבַלְבֵּל לָקַח חֲלָקִים מֵהַסְּפִינָה! בּוֹא נִקְנֶה אוֹתָם בַּחֲנוּת שֶׁל הַנָּמָל.';
const PAY='שַׁלֵּם בְּמַטְבְּעוֹת, וְאַחַר כָּךְ בְּדֹק.';
const LESS='עוֹד לֹא מַסְפִּיק. נְנַסֶּה שׁוּב!',MORE='זֶה יוֹתֵר מִדַּי. נְנַסֶּה שׁוּב!';
const DONE='הַסְּפִינָה שְׁלֵמָה שׁוּב! קָנִינוּ אֶת הַכֹּל.',TITLE='הַחֲנוּת בַּנָּמָל',BTN='בְּדֹק';
const HC='חַשֵּׁב אֵילוּ מַטְבְּעוֹת מַסְפִּיקִים לַמְּחִיר. הַתְחֵל מֵהַגָּדוֹל.',HN='שִׂים מַטְבֵּעַ גָּדוֹל, וְאָז קְטַנִּים, עַד שֶׁהַסְּכוּם שָׁוֶה לַמְּחִיר.',HELPSAY='הִנֵּה הַמַּטְבְּעוֹת. עַכְשָׁו בְּדֹק.';
window.HELP_TEXTS=(window.HELP_TEXTS||[]).concat([HC,HN]);/* #3157 pregen makes the friend's hint lines */
const priceSay=p=>p===2?'הַמְּחִיר שְׁנֵי שְׁקָלִים.':'הַמְּחִיר '+p+' שְׁקָלִים.';/* #2969 the voice says "שְׁנֵי", not "2 שְׁקָלִים" */
const lo=RANGE[0][0],hi=RANGE[RANGE.length-1][1];
const range=l=>RANGE[Math.max(1,Math.min(RANGE.length,l|0||1))-1];
/* the original art of the three items (viewBox 40x40) */
const ART={
 rope:'<g fill="none" stroke="#c9a15a" stroke-width="4.5" stroke-linecap="round"><circle cx="19" cy="22" r="13"/><circle cx="19" cy="22" r="6.5"/><path d="M30 12C36 8 38 14 34 18"/></g><g fill="none" stroke="#8a6a2a" stroke-width="1.2"><circle cx="19" cy="22" r="13"/></g>',
 flag:'<rect x="9" y="4" width="3.5" height="33" rx="1.5" fill="#8a5a2b"/><path d="M12.5 6H33L27 13.5L33 21H12.5Z" fill="#e0453a" stroke="#a42a22" stroke-width="1.5" stroke-linejoin="round"/><circle cx="21" cy="13.5" r="3" fill="#ffe27a"/>',
 lamp:'<path d="M14 9H26L24 5H16Z" fill="#6b4423"/><rect x="13" y="9" width="14" height="21" rx="4" fill="#ffd95a" stroke="#b8860b" stroke-width="2"/><path d="M20 13C23 17 23 22 20 26C17 22 17 17 20 13Z" fill="#ff9a3c"/><rect x="12" y="30" width="16" height="4" rx="1.5" fill="#6b4423"/>'};
const itemSVG=k=>`<svg class="shi" viewBox="0 0 40 40" aria-hidden="true">${ART[k]}</svg>`;
/* the ship (viewBox 160x100): a hull, a mast and a sail; three empty places, one per item (x, y = the item's centre) */
const PLACE={rope:[44,62],flag:[104,12],lamp:[140,52]};
const shipSVG=`<svg class="shship" viewBox="0 -12 160 112" aria-hidden="true"><path d="M14 66H146L132 90H30Z" fill="#8a5a2b" stroke="#5b3a1a" stroke-width="2"/><path d="M20 73H140M26 80H134" stroke="#5b3a1a" stroke-width="1.5"/>`+
 `<rect x="97" y="14" width="4" height="52" fill="#6b4423"/><path d="M101 20C128 26 132 46 101 60Z" fill="#fff8e6" stroke="#cdbf9c" stroke-width="2"/>`+
 ITEMS.map(it=>{const [x,y]=PLACE[it.k];return `<g class="sslot" data-k="${it.k}" transform="translate(${x-14} ${y-14}) scale(.7)"><circle class="shgh" cx="20" cy="20" r="19"/></g>`;}).join('')+`</svg>`;
const pricesFor=lv=>{const [a,b]=range(lv),out=[];for(let t=0;t<200&&out.length<N;t++){const p=O.rand(a,b);if(!out.includes(p))out.push(p);}while(out.length<N)out.push(a+out.length);return out;};
function run(back){const LN=window.LEARN;let lv=1;
  if(LN&&LN.start)try{LN.setMax(SK,RANGE.length);lv=LN.start(SK,1)|0||1;}catch(e){lv=1;}
  const prices=pricesFor(lv);let i=0,err=0,gems=0,lock=false,missed=false,t0=Date.now();
  O.setScreen('sTal','sea',back);const s=$('#sTal');s.innerHTML='';
  const wrap=h('div','shop');s.appendChild(wrap);
  wrap.innerHTML=`<div class="shscene"><div class="shstall"></div>${shipSVG}</div><div class="shsay"></div>${O.coinBoard(prices[0])}<button class="bigbtn shcheck">${BTN}</button>`;
  const stall=wrap.querySelector('.shstall'),say=wrap.querySelector('.shsay'),coins=wrap.querySelector('.coins'),chk=wrap.querySelector('.shcheck');
  const inPath=!!(window.FRIEND&&window.FRIEND.inStep&&window.FRIEND.inStep());/* #2969 the day path told its own opening line: no second Mixer story */
  let misses=0,HB=null;
  const hook=()=>{window.__shop={price:prices[i],round:i,level:lv,prices:prices.slice()};};
  const show=(first)=>{const it=ITEMS[i],p=prices[i];lock=false;missed=false;misses=0;t0=Date.now();/* #1924 question event: ids and numbers only */if(O.evQ)O.evQ(ID+'|'+i+':'+(prices[i]),{m:ID,lv});coins.dataset.want=p;O.coinPut(coins,[]);coins.dataset.lock='1';setTimeout(()=>{if(!lock)coins.dataset.lock='';},O.D(400));/* #3053 a tap in the first moment does not cut the new item's line */
    stall.innerHTML=`<div class="shitem" data-k="${it.k}">${itemSVG(it.k)}</div><div class="shtag"><b class="ltr">${p}</b> ₪</div>`;
    const intro=first&&!inPath;say.textContent=intro?INTRO:it.say;T.hudT(TITLE,T.progressBar(i,N));hook();chk.disabled=false;
    if(window.HELP&&HELP.button)HB=HELP.button(wrap,{steps:3,clue:()=>HC,narrow:()=>HN,answer:()=>{if(!lock){/* #3157 the help answer is a miss, like a wrong check; #3180 hp:1 = not a wrong attempt for the topic rank */if(!missed){missed=true;err++;if(LN&&LN.record)try{(O.evAns&&O.evAns(0,{m:ID,lv,tr:0,hp:1}),LN.record(SK,false,true,Date.now()-t0));}catch(x){}}O.coinPut(coins,O.COIN.make(prices[i]));}return HELPSAY;}});/* #3157 the one help ladder; its last step puts the right coins on the tray (#2969) */
    O.sayNow=(intro?INTRO+SEP:'')+it.say+SEP+priceSay(p)+SEP+PAY;};
  let res=null;const finish=()=>{stall.innerHTML='';/* #3053 the stall is empty: no price tag of the last item */say.textContent=DONE;O.say(T.spk(DONE));
    setTimeout(()=>{if(!wrap.isConnected)return;T.result({title:TITLE,stars:res.st,gems:gems+res.bonus,back,again:()=>run(back)});},O.D(1500));};
  chk.onclick=()=>{if(lock||!wrap.isConnected)return;const it=ITEMS[i],p=prices[i],sum=O.coinSum(coins);
    if(!sum){say.textContent=PAY;O.say(T.spk(PAY));return;}/* #2969 an empty tray is not a miss */
    if(sum!==p){misses++;if(misses>=2&&HB&&HB.offer)HB.offer();if(!missed){missed=true;err++;if(LN&&LN.record)try{(O.evAns&&O.evAns(0,{m:ID,lv,tr:0}),LN.record(SK,false,true,Date.now()-t0));}catch(e){}}
      O.sfx.no();const m=sum<p?LESS:MORE;say.textContent=m;O.say(T.spk(m));return;}
    lock=true;coins.dataset.lock=1;chk.disabled=true;
    if(!missed&&LN&&LN.record)try{(O.evAns&&O.evAns(1,{m:ID,lv,tr:0}),LN.record(SK,true,true,Date.now()-t0));}catch(e){}
    const g=missed?1:2;gems+=g;O.addGems(g,chk);O.sfx.ok(i);
    const slot=wrap.querySelector(`.sslot[data-k="${it.k}"]`),from=stall.querySelector('.shitem');
    /* the world changes: the item leaves the stall and sits on the ship */
    if(slot){slot.insertAdjacentHTML('beforeend',`<g class="shitem">${ART[it.k]}</g>`);slot.classList.add('full');}
    if(from)from.classList.add('go');
    if(i===N-1){if(LN&&LN.done)try{LN.done(SK);}catch(e){}res=T.settleAct(ID,err,N);O.persist();}/* #2969 the mission counts at the last right answer, even if he leaves before the card */
    say.textContent=it.ok;O.say(T.spk(it.ok));
    setTimeout(()=>{if(!wrap.isConnected)return;i++;if(i>=N)finish();else show(false);},O.D(2200));};
  show(true);}
const act={id:ID,name:'הַחֲנוּת בַּנָּמָל',icon:()=>'<span style="font-size:34px">⚓</span>',run};
const addAct=(bid,a)=>{const b=T.BUILD.find(x=>x.id===bid);if(!b||T.ACT[a.id])return;a.b=b;b.acts.push(a);T.ACT[a.id]=a;};
addAct('think',act);
const says=()=>[INTRO,PAY,HC,HN,HELPSAY,LESS,MORE,DONE,TITLE,BTN,...ITEMS.flatMap(it=>[it.say,it.ok]),...Array.from({length:hi-lo+1},(_,k)=>priceSay(lo+k))];
T.addSay&&T.addSay(says());
window.SHOP={says,range,ITEMS,RANGE};
})();
