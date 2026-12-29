/* ===== ONE FRACTION, THREE PICTURES (#3185, slice B3 of #3175): a circle, a bar and a point on a number line =====
   Extends the pizza party (#999) and does not replace it. The kid sets how many parts are coloured with - / + and presses "check".
   One round button switches the picture between the circle, the bar and the number line: it is the same amount in each (the coloured parts
   keep their number), so he sees that a fraction is one thing in three pictures. The written fraction (n over d) is shown with its name
   (one half, two quarters) and is linked to the picture.
   Levels 1-3: the fraction is given and he colours it (halves and quarters, then thirds, fifths, sixths, eighths).
   Levels 4-5: equivalence: the given fraction is drawn above, and he colours a different number of parts so that the amount is the same
   (one half = two quarters). Right: all three pictures show the same amount side by side. Wrong: no failure sound, he looks again and retries
   (no limit, only the first check is marked). Three fractions = one mission (a mission of the thinking tower). Skill 'a:fraction-forms', levels 1-5. No timer.
     FR.gen(l,rand)       three tasks {n,d,n2,d2,form} of level l (rand(min,max) injectable: synthetic tests); n2/d2 is what he colours
     FR.picture(form,n,d) the html of one picture; forms: 'circle' | 'bar' | 'line'
     FR.EQ                the list of equivalence pairs [n,d,n2,d2]
     FR.says()            every kid sentence (registered with T.addSay for the voice pregen) */
(()=>{'use strict';const O=window.OREN,T=window.TAL;if(!O||!T)return;const {h,$}=O;
const ID='fraction-forms',SK='a:'+ID,N=3,SEP='⁣',LEVELS=5,FORMS=['circle','bar','line'];
const INTRO='אוֹתוֹ שֶׁבֶר, בְּשָׁלוֹשׁ צוּרוֹת!',TITLE='שֶׁבֶר בְּשָׁלוֹשׁ צוּרוֹת',BTN='בְּדֹק';
const OF='מִתּוֹךְ',PARTS='חֲלָקִים שָׁוִים',SAME='כַּמָּה חֲלָקִים צְבוּעִים כְּדֵי שֶׁיִּהְיֶה אוֹתוֹ דָּבָר?';
const ASK='צְבַע אֶת הַחֲלָקִים, וְאַחַר כָּךְ בְּדֹק.';
const NAMEF={circle:'עִגּוּל',bar:'פַּס',line:'יְשַׁר הַמִּסְפָּרִים'};
const LOOK='כִּמְעַט! נִסְפֹּר אֶת הַחֲלָקִים וּנְנַסֶּה שׁוּב.',LOOKE='כִּמְעַט! נִסְתַּכֵּל עַל הַתְּמוּנָה שֶׁלְּמַעְלָה וּנְנַסֶּה שׁוּב.';
const OK='יָפֶה! אוֹתָהּ כַּמּוּת, בְּשָׁלוֹשׁ צוּרוֹת.';
const DONE='כָּל הַשְּׁבָרִים צְבוּעִים! אוֹתָהּ כַּמּוּת, בְּכָל צוּרָה.';
const HC='סְפֹר כַּמָּה חֲלָקִים יֵשׁ בַּצּוּרָה, וּצְבַע כַּמָּה שֶׁאוֹמֵר הַמִּסְפָּר שֶׁלְּמַעְלָה.',HN='הַמִּסְפָּר שֶׁלְּמַטָּה אוֹמֵר כַּמָּה חֲלָקִים שָׁוִים יֵשׁ. הַמִּסְפָּר שֶׁלְּמַעְלָה אוֹמֵר כַּמָּה לִצְבֹּעַ.';
const HCE='הַחֲלָקִים לְמַטָּה קְטַנִּים יוֹתֵר. צְבַע עַד שֶׁהַצֶּבַע יַגִּיעַ לְאוֹתוֹ מָקוֹם כְּמוֹ לְמַעְלָה.',HNE='בַּצּוּרָה שֶׁלְּמַטָּה יֵשׁ יוֹתֵר חֲלָקִים. הַמִּסְפָּר לִצְבֹּעַ לֹא כְּמוֹ לְמַעְלָה, אֲבָל הַכַּמּוּת אוֹתָהּ כַּמּוּת.';
/* #6145 the same two lines when the picture below has fewer parts (two quarters as one half) */
const HCF='הַחֲלָקִים לְמַטָּה גְּדוֹלִים יוֹתֵר. צְבַע עַד שֶׁהַצֶּבַע יַגִּיעַ לְאוֹתוֹ מָקוֹם כְּמוֹ לְמַעְלָה.',HNF='בַּצּוּרָה שֶׁלְּמַטָּה יֵשׁ פָּחוֹת חֲלָקִים. הַמִּסְפָּר לִצְבֹּעַ לֹא כְּמוֹ לְמַעְלָה, אֲבָל הַכַּמּוּת אוֹתָהּ כַּמּוּת.';
window.HELP_TEXTS=(window.HELP_TEXTS||[]).concat([HC,HN,HCE,HNE,HCF,HNF]);
/* the written fraction and its name: one half, two quarters ... (only the ones a child meets; the rest are read as numbers) */
const NAME={'1/2':'חֲצִי','1/3':'שְׁלִישׁ','2/3':'שְׁנֵי שְׁלִישִׁים','1/4':'רֶבַע','2/4':'שְׁנֵי רְבָעִים','3/4':'שְׁלוֹשָׁה רְבָעִים'};
const nameOf=(n,d)=>NAME[n+'/'+d]||'';
const sayN=n=>n+'.';
const rand=(a,b)=>O.rand(a,b);
const clamp=l=>Math.max(1,Math.min(LEVELS,l|0||1));
/* equivalence pairs [n,d,n2,d2]: the same amount with a different number of parts */
const EQ=[[1,2,2,4],[1,2,3,6],[1,3,2,6],[2,4,1,2],[2,3,4,6],[1,2,4,8],[3,4,6,8],[1,4,2,8],[2,4,4,8],[3,6,1,2]];
const EQ4=EQ.slice(0,5);
const pick=(a,r)=>a[r(0,a.length-1)];
function one(lv,r){
  if(lv>=4){const p=pick(lv===4?EQ4:EQ,r);return {n:p[0],d:p[1],n2:p[2],d2:p[3]};}
  const d=pick(lv===1?[2,4]:lv===2?[2,3,4]:[3,4,5,6,8],r),n=r(1,d-1);return {n,d,n2:n,d2:d};}
function gen(l,r){r=r||rand;const lv=clamp(l),out=[],key=x=>x.n+'/'+x.d+'>'+x.n2+'/'+x.d2;
  for(let t=0;t<400&&out.length<N;t++){const s=one(lv,r);if(!out.some(q=>key(q)===key(s)))out.push(s);}
  for(let k=0;out.length<N;k++)out.push(one(lv,()=>1));
  out.forEach((x,k)=>{x.form=FORMS[k%3];});return out;}
/* ---- the three pictures: n of the d equal parts are coloured; the number line has d equal steps and the point sits on step n ---- */
function circle(n,d){const R=46,P=a=>(50+R*Math.cos(a)).toFixed(1)+' '+(50+R*Math.sin(a)).toFixed(1);let s='';
  for(let k=0;k<d;k++){const a0=-Math.PI/2+k*2*Math.PI/d,a1=-Math.PI/2+(k+1)*2*Math.PI/d;
    s+=`<path class="frpart${k<n?' on':''}" d="M50 50L${P(a0)}A${R} ${R} 0 0 1 ${P(a1)}Z"/>`;}
  return `<svg class="frsvg frcircle" viewBox="0 0 100 100" aria-hidden="true">${s}</svg>`;}
function bar(n,d){const W=200,w=W/d;let s='';
  for(let k=0;k<d;k++)s+=`<rect class="frpart${k<n?' on':''}" x="${(2+k*(W-4)/d).toFixed(1)}" y="4" width="${((W-4)/d).toFixed(1)}" height="32"/>`;
  return `<svg class="frsvg frbar" viewBox="0 0 200 40" aria-hidden="true">${s}</svg>`;}
function line(n,d){const X=k=>(14+192*k/d).toFixed(1);let s=`<line class="frfill" x1="${X(0)}" y1="30" x2="${X(n)}" y2="30"/><line class="frrule" x1="${X(0)}" y1="30" x2="${X(d)}" y2="30"/>`;
  for(let k=0;k<=d;k++)s+=`<line class="frtick" x1="${X(k)}" y1="24" x2="${X(k)}" y2="36"/>`;
  s+=`<text class="frlab" x="${X(0)}" y="54">0</text><text class="frlab" x="${X(d)}" y="54">1</text>`;
  s+=`<circle class="frpoint" data-n="${n}" data-d="${d}" cx="${X(n)}" cy="30" r="6"/>`;
  return `<svg class="frsvg frline" viewBox="0 0 220 60" aria-hidden="true">${s}</svg>`;}
const picture=(form,n,d)=>form==='bar'?bar(n,d):form==='line'?line(n,d):circle(n,d);
const symH=(n,d)=>`<span class="frsym ltr"><b>${n}</b><i></i><b>${d}</b></span>`;
const says=()=>[INTRO,TITLE,BTN,OF,PARTS,SAME,ASK,LOOK,LOOKE,OK,DONE,HC,HN,HCE,HNE,HCF,HNF,...Object.values(NAMEF),...Object.values(NAME),...Array.from({length:10},(_,k)=>sayN(k))];
function run(back){const LN=window.LEARN;let lv=1;
  if(LN&&LN.start)try{LN.setMax(SK,LEVELS);lv=LN.start(SK,1)|0||1;}catch(e){lv=1;}
  let HB=null;const tasks=gen(lv);let i=0,err=0,gems=0,lock=false,missed=false,misses=0,t0=Date.now(),val=0,form=tasks[0].form;
  O.setScreen('sTal','sea',back);const s=$('#sTal');s.innerHTML='';
  const wrap=h('div','fr');s.appendChild(wrap);
  wrap.innerHTML=`<div class="frq"></div><div class="frref"></div><div class="frmine"></div><button class="bigbtn frsw"></button><div class="frsay"></div><div class="frstep"><button class="bigbtn frminus" aria-label="-">−</button><b class="frnum ltr">0</b><button class="bigbtn frplus" aria-label="+">+</button></div><button class="bigbtn frcheck">${BTN}</button>`;
  const q=c=>wrap.querySelector(c),qq=q('.frq'),ref=q('.frref'),mine=q('.frmine'),sw=q('.frsw'),say=q('.frsay'),num=q('.frnum'),chk=q('.frcheck');
  if(lv>=4){
    // Keep room below the two pictures for Check and the friend's help bubble.
    wrap.classList.add('fr-equivalence');
    const header=h('div','frhead');
    wrap.prepend(header);
    header.append(qq,sw);
  }
  const cur=()=>tasks[i],eq=()=>cur().d!==cur().d2||cur().n!==cur().n2&&lv>=4;
  const paint=()=>{const c=cur();mine.innerHTML=picture(form,val,c.d2);ref.innerHTML=eq()?picture(form,c.n,c.d):'';ref.style.display=eq()?'':'none';
    sw.textContent=NAMEF[form];num.textContent=val;};
  const setV=v=>{val=Math.max(0,Math.min(cur().d2,v));paint();};
  const hook=()=>{const c=cur();window.__fr={n:c.n,d:c.d,n2:c.n2,d2:c.d2,eq:eq(),form,round:i,level:lv,tasks:tasks.map(x=>({n:x.n,d:x.d,n2:x.n2,d2:x.d2}))};};
  const sayLine=m=>{say.textContent=m;O.say(T.spk(m));};
  const note=ok=>{if(!ok){if(missed)return;missed=true;err++;}else if(missed)return;if(LN&&LN.record)try{(O.evAns&&O.evAns(ok?1:0,{m:ID,lv,tr:0}),LN.record(SK,!!ok,true,Date.now()-t0));}catch(x){}};
  const showQ=first=>{const c=cur(),nm=nameOf(c.n,c.d);lock=false;missed=false;misses=0;t0=Date.now();form=c.form;if(O.evQ)O.evQ(ID+'|'+i+':'+c.n+'/'+c.d+'>'+c.n2+'/'+c.d2,{m:ID,lv});
    qq.innerHTML=symH(c.n,c.d)+`<span class="frname">${nm||c.n+' '+OF+' '+c.d+' '+PARTS}</span>`;
    setV(0);say.textContent=first?INTRO:eq()?SAME:ASK;T.hudT(TITLE,T.progressBar(i,N));hook();chk.disabled=false;helpBtn();
    O.sayNow=(first?INTRO+SEP:'')+(nm?nm:sayN(c.n)+SEP+OF+SEP+sayN(c.d)+SEP+PARTS)+SEP+(eq()?SAME:ASK);};
  const fewer=()=>cur().d2<cur().d;
  const helpBtn=()=>{if(window.HELP&&HELP.button){HB=HELP.button(wrap,{steps:3,clue:()=>eq()?fewer()?HCF:HCE:HC,narrow:()=>eq()?fewer()?HNF:HNE:HN,answer:()=>{if(!lock){note(false);setV(cur().n2);}return `<b class="hq-a">${cur().n2}</b>`;}});}};
  const finish=result=>{sayLine(DONE);
    T.stay(wrap,result,O.D(1500));};
  /* the same amount in all three pictures, side by side */
  const allThree=()=>{const c=cur();ref.style.display='';ref.innerHTML=`<span class="frall">${FORMS.map(f=>picture(f,c.n2,c.d2)).join('')}</span>`;};
  sw.onclick=()=>{if(lock)return;form=FORMS[(FORMS.indexOf(form)+1)%3];if(window.__fr)window.__fr.form=form;paint();};
  q('.frminus').onclick=()=>{if(!lock)setV(val-1);};q('.frplus').onclick=()=>{if(!lock)setV(val+1);};
  chk.onclick=()=>{if(lock||!wrap.isConnected)return;const c=cur();
    if(val*c.d!==c.n*c.d2){note(false);O.sfx.pop&&O.sfx.pop(1);/* a wrong answer never plays a failure sound */
      if(HB&&HB.offer&&++misses>=2)HB.offer();sayLine(eq()?LOOKE:LOOK);return;}
    lock=true;chk.disabled=true;note(true);
    const g=missed?1:2;gems+=g;O.addGems(g,chk);O.sfx.ok(i);
    allThree();sayLine(OK);
    let result;
    if(i===N-1){if(LN&&LN.done)try{LN.done(SK);}catch(e){}O.persist();result=T.settleCard(ID,err,N,gems,back,()=>run(back),TITLE);}
    T.stay(wrap,()=>{i++;if(result)finish(result);else showQ(false);},O.D(3200));};
  showQ(true);}
const act={id:ID,name:TITLE,icon:()=>'<span style="font-size:34px">🍰</span>',run};
const addAct=(bid,a)=>{const b=T.BUILD.find(x=>x.id===bid);if(!b||T.ACT[a.id])return;a.b=b;b.acts.push(a);T.ACT[a.id]=a;};
addAct('think',act);
T.addSay&&T.addSay(says());T.addChoices&&T.addChoices([TITLE]);
/* ===== THE FRACTION BRIDGE (#3194, slice D1 of #3175): fraction pieces build a bridge over a gap of one whole; a built bridge opens a new area =====
   The gap is one whole. The kid taps pieces in the tray: a piece that fits lands in the gap; a piece that does not fit is shown (marked) and swapped back
   to the tray after a moment, never punished (no failure sound, no error count). A tap on a placed piece takes it back. When the pieces fill the gap exactly
   the bridge is built (no check button) and the next closed building of the hub opens (T.openNextArea, saved once).
     FB.gen(rand)  {sol,tray}: the pieces {n,d} that fill the gap and the tray (those plus decoys); FB.units(p) = size of a piece, FB.WHOLE = the gap */
const FID='fraction-bridge',WHOLE=120,FTITLE='גֶּשֶׁר שֶׁל שְׁבָרִים';
const FINTRO='הַגֶּשֶׁר שָׁבוּר! נְמַלֵּא אֶת הָרֶוַח בִּשְׁבָרִים, עַד שֶׁיִּהְיֶה שָׁלֵם.';
const FNO='הַחֵלֶק הַזֶּה לֹא מַתְאִים. נַחֲלִיף אוֹתוֹ!',FBACK='אֶפְשָׁר גַּם לָקַחַת חֵלֶק בַּחֲזָרָה.';
const FOK='בָּנִינוּ גֶּשֶׁר שָׁלֵם! עָבַרְנוּ לַצַּד הַשֵּׁנִי.',FOPEN='נִפְתַּח מָקוֹם חָדָשׁ!';
const SOLS=[[[1,2],[1,4],[1,4]],[[1,3],[2,3]],[[1,2],[1,3],[1,6]],[[3,4],[1,4]],[[1,2],[1,2]],[[2,3],[1,6],[1,6]],[[1,4],[1,4],[1,2]]];
const DECOYS=[[1,5],[3,4],[2,3],[1,8],[3,8],[1,6],[2,5]];
const units=x=>x.n*WHOLE/x.d,pc=a=>({n:a[0],d:a[1]});
function genB(r){r=r||rand;const sol=pick(SOLS,r).map(pc),tray=sol.slice(),ds=DECOYS.map(pc).filter(x=>units(x)<WHOLE);
  for(let k=0;k<2&&ds.length;k++)tray.push(ds.splice(r(0,ds.length-1),1)[0]);
  for(let k=tray.length-1;k>0;k--){const j=r(0,k),t=tray[k];tray[k]=tray[j];tray[j]=t;}return {sol,tray};}
const fsays=()=>[FINTRO,FNO,FBACK,FOK,FOPEN,FTITLE];
const fsym=x=>`<span class="frsym ltr"><b>${x.n}</b><i></i><b>${x.d}</b></span>`;
function runB(back){const GB=genB();window.__fb={sol:GB.sol};let tray=GB.tray,placed=[],lock=false,miss=0;
  O.setScreen('sTal','sea',back);const s=$('#sTal');s.innerHTML='';
  const wrap=h('div','fb');s.appendChild(wrap);
  wrap.innerHTML='<div class="fbscene"><div class="fbbank"></div><div class="fbgap"></div><div class="fbbank"></div></div><div class="fbsay"></div><div class="fbtray"></div>';
  const q=c=>wrap.querySelector(c),gap=q('.fbgap'),tr=q('.fbtray'),say=q('.fbsay');
  const sayLine=m=>{say.textContent=m;O.say(T.spk(m));};
  const piece=(x,i,w)=>{const b=h('button','fbp'+(w?' fbw':''),fsym(x));b.style.width=(units(x)*100/WHOLE)+'%';b.dataset.n=x.n;b.dataset.d=x.d;b.setAttribute('aria-label',x.n+'/'+x.d);return b;};
  const paint=()=>{gap.innerHTML='';placed.forEach((x,i)=>{const b=piece(x,i);b.onclick=()=>{if(lock)return;tray.push(placed.splice(i,1)[0]);paint();};gap.appendChild(b);});
    tr.innerHTML='';tray.forEach((x,i)=>{const b=piece(x,i,1);b.onclick=()=>tap(i);tr.appendChild(b);});};
  const sum=()=>placed.reduce((a,x)=>a+units(x),0);
  const tap=i=>{if(lock)return;const x=tray[i];
    if(sum()+units(x)>WHOLE){lock=true;miss++;const b=tr.children[i];b.classList.add('fbx');sayLine(miss>1?FBACK:FNO);/* shown, then swapped back: no failure sound */
      T.stay(wrap,()=>{lock=false;paint();},O.D(900));return;}
    placed.push(tray.splice(i,1)[0]);paint();if(sum()===WHOLE)built();};
  const built=()=>{lock=true;wrap.classList.add('built');O.sfx.ok(0);const g=miss?1:2;O.addGems(g,gap);if(O.evAns)O.evAns(miss?0:1,{m:FID,lv:1,tr:0});
    const nm=T.openNextArea?T.openNextArea():null;sayLine(FOK+(nm?' '+FOPEN:''));
    if(O.persist)O.persist();T.stay(wrap,T.settleCard(FID,miss?1:0,1,g,back,()=>runB(back),FTITLE),O.D(2500));};
  window.__fbSet=a=>{tray=a;placed=[];lock=false;wrap.classList.remove('built');paint();};
  if(O.evQ)O.evQ(FID+'|0:'+GB.sol.map(x=>x.n+'/'+x.d).join('+'),{m:FID,lv:1});
  paint();sayLine(FINTRO);O.sayNow=FINTRO;T.hudT(FTITLE,'');}
const actB={id:FID,name:FTITLE,icon:()=>'<span style="font-size:34px">🌉</span>',run:runB};
addAct('think',actB);
T.addSay&&T.addSay(fsays());T.addChoices&&T.addChoices([FTITLE]);
window.FB={says:fsays,gen:genB,units,WHOLE};
window.FR={says,gen,picture,LEVELS,FORMS,EQ};
})();
