/* ===== DAILY MOMENTS ON HOME (#680 a small daily surprise, #1011 the riddle of the day; injected into index.html by build) =====
   Two small round buttons on home, never opened by themselves, one tap each, a close button, no score, nothing blocks play.
   🎁 the surprise: one new thing each play day (a visitor, a closed box, a funny story event); the 16 of SURP come one after the other, so none repeats inside the set.
   🧩 the riddle: one fixed riddle a day (RID, written in advance, 31), one after the other, none repeats until all were used; it is read aloud at once,
      the answer shows and is spoken from the evening (EVENING_H; MOM.evening() reads the page clock, Date.now).
   save.mom = {s:{n,d,t}, r:{n,d,a}}: n = how many play days got one (so the item is (n-1) % list length), d = the day of the last one, t / a = opened / answer seen today.
   An old or broken save = a fresh start, no crash. MOM.says() = every kid sentence (pregen: T.addSay). */
(()=>{'use strict';const O=window.OREN,T=window.TAL;if(!O||!T)return;const {h,$}=O;
const MOM=window.MOM={};
/* emoji, the line said when the box / visitor is opened */
const SURP=[
 ['🦋','פַּרְפַּר צִבְעוֹנִי בָּא לְבַקֵּר אוֹתָנוּ!'],
 ['🎈','פָּתַחְנוּ קֻפְסָה סְגוּרָה, וְיָצָא מִמֶּנָּה בָּלוֹן גָּדוֹל!'],
 ['🐢','צָב קָטָן עָבַר לְיָדֵנוּ לְאַט לְאַט, וְחִיֵּךְ אֵלֵינוּ.'],
 ['🌈','הַיּוֹם הוֹפִיעָה קֶשֶׁת קְטַנָּה בַּשָּׁמַיִם!'],
 ['🐦','צִפּוֹר קְטַנָּה שָׁרָה לָנוּ שִׁיר שֶׁל בֹּקֶר.'],
 ['🧺','בָּא קוֹסֵם מַצְחִיק וְהוֹצִיא מֵהַכּוֹבַע שֶׁלּוֹ סַל שָׁלֵם שֶׁל תַּפּוּחִים!'],
 ['🐸','צְפַרְדֵּעַ קָפְצָה מִן הַבְּרֵכָה וְעָשְׂתָה: פְּלִישׁ!'],
 ['🤗','פָּתַחְנוּ קֻפְסָה סְגוּרָה, וּבִפְנִים חִכָּה לָנוּ חִבּוּק גָּדוֹל!'],
 ['🐘','פִּיל קָטָן בָּא וְשָׁאַל: אֵיפֹה הַמַּיִם?'],
 ['⭐','כּוֹכָב קָטָן יָרַד מִן הַשָּׁמַיִם וְאָמַר לָנוּ שָׁלוֹם!'],
 ['🐝','דְּבוֹרָה קְטַנָּה זִמְזְמָה לָנוּ שִׁיר מָתוֹק.'],
 ['🐙','תְּמָנוּן קָטָן לָבַשׁ כּוֹבַע וְרָקַד עַל כָּל הָרַגְלַיִם!'],
 ['🍪','עוּגִיָּה קְטַנָּה בָּאָה לְבַקֵּר וְאָמְרָה: אַל תֹּאכְלוּ אוֹתִי!'],
 ['🚂','רַכֶּבֶת קְטַנָּה עָבְרָה בַּחֶדֶר: צוּ צוּ צוּ!'],
 ['🌻','פֶּרַח צָהֹב צָמַח בַּלַּיְלָה, וְהוּא מְחַכֶּה לָנוּ!'],
 ['🧸','דֻּבִּי יָצָא לְטִיּוּל, וְשָׁכַח אֶת הַכּוֹבַע שֶׁלּוֹ!']];
/* the riddle, its answer, the answer's emoji */
const RID=[
 ['יֵשׁ לִי גֶּזַע וְעָלִים, וְצִפֳּרִים גָּרוֹת עָלַי. מִי אֲנִי?','עֵץ','🌳'],
 ['אֲנִי חַם וְצָהֹב, מוֹפִיעַ בַּיּוֹם וְנֶעֱלָם בַּלַּיְלָה. מִי אֲנִי?','שֶׁמֶשׁ','☀️'],
 ['יֵשׁ לִי אַרְבַּע רַגְלַיִם, וַאֲנִי אוֹהֵב לִנְבֹּחַ. מִי אֲנִי?','כֶּלֶב','🐶'],
 ['אֲנִי לָבָן וְקַר, יוֹרֵד בַּחֹרֶף, וְאֶפְשָׁר לִבְנוֹת מִמֶּנִּי אִישׁ. מִי אֲנִי?','שֶׁלֶג','☃️'],
 ['אֲנִי עָגֹל בַּלַּיְלָה, וְלִפְעָמִים אֲנִי רַק חֲצִי. מִי אֲנִי?','יָרֵחַ','🌙'],
 ['אֲנִי מַעִיר אֶת כֻּלָּם בַּבֹּקֶר: קִי קִי רִי קִי! מִי אֲנִי?','תַּרְנְגוֹל','🐓'],
 ['אֲנִי צָהֹב וְאָרֹךְ, מְקַלְּפִים אוֹתִי, וְהַקּוֹפִים אוֹהֲבִים אוֹתִי. מִי אֲנִי?','בָּנָנָה','🍌'],
 ['יֵשׁ לִי שְׁנֵי גַּלְגַּלִּים, וַאֲנִי נוֹסֵעַ כְּשֶׁמְּדַוְּשִׁים. מִי אֲנִי?','אוֹפַנַּיִם','🚲'],
 ['אֲנִי נִפְתָּח וְנִסְגָּר, יֵשׁ בִּי דַּפִּים וְסִפּוּרִים. מִי אֲנִי?','סֵפֶר','📖'],
 ['יֵשׁ לִי מִסְפָּרִים וּמְחוֹגִים, וַאֲנִי אוֹמֵר מָה הַשָּׁעָה. מִי אֲנִי?','שָׁעוֹן','⏰'],
 ['אֲנִי גָּדוֹל וְאָפֹר, עִם אַף אָרֹךְ וְאָזְנַיִם גְּדוֹלוֹת. מִי אֲנִי?','פִּיל','🐘'],
 ['אֲנִי גָּר בַּמַּיִם, יֵשׁ לִי סְנַפִּירִים, וַאֲנִי שׂוֹחֶה. מִי אֲנִי?','דָּג','🐟'],
 ['אֲנִי אָדֹם וּמָתוֹק, קָטָן וְיֵשׁ לִי נְקֻדּוֹת קְטַנּוֹת בַּחוּץ. מִי אֲנִי?','תּוּת','🍓'],
 ['יֵשׁ לִי חָמֵשׁ אֶצְבָּעוֹת, אֲבָל אֲנִי לֹא חַי. לוֹבְשִׁים אוֹתִי בַּחֹרֶף עַל הַיָּדַיִם. מִי אֲנִי?','כְּפָפָה','🧤'],
 ['יֵשׁ לִי גַּג, חַלּוֹנוֹת וְדֶלֶת, וְהַמִּשְׁפָּחָה גָּרָה אֶצְלִי. מִי אֲנִי?','בַּיִת','🏠'],
 ['אֲנִי יוֹרֵד מֵהָעֲנָנִים, וְהָאֲדָמָה שׁוֹתָה אוֹתִי. מִי אֲנִי?','גֶּשֶׁם','🌧️'],
 ['אֲנִי נוֹסֵעַ עַל פַּסִּים, וְיֵשׁ לִי הַרְבֵּה קְרוֹנוֹת. מִי אֲנִי?','רַכֶּבֶת','🚂'],
 ['אֲנִי לָבָן וְרַךְ, צָף בַּשָּׁמַיִם כְּמוֹ צֶמֶר גֶּפֶן. מִי אֲנִי?','עָנָן','☁️'],
 ['יֵשׁ לִי חוּד, וַאֲנִי כּוֹתֵב עַל הַנְּיָר. אֶפְשָׁר לִמְחֹק אוֹתִי. מִי אֲנִי?','עִפָּרוֹן','✏️'],
 ['אֲנִי יוֹשֵׁב עַל הָאַף, וְעוֹזֵר לָרְאוֹת טוֹב. מִי אֲנִי?','מִשְׁקָפַיִם','👓'],
 ['אֲנִי קָטָן וְשָׁחֹר, יֵשׁ לִי שֵׁשׁ רַגְלַיִם, וַאֲנִי סוֹחֵב אֹכֶל גָּדוֹל. מִי אֲנִי?','נְמָלָה','🐜'],
 ['הָיִיתִי תּוֹלַעַת קְטַנָּה, וְעַכְשָׁו יֵשׁ לִי כְּנָפַיִם צִבְעוֹנִיּוֹת. מִי אֲנִי?','פַּרְפַּר','🦋'],
 ['אֲנִי גָּבוֹהַּ, עִם צַוָּאר אָרֹךְ, וְאוֹכֵל עָלִים מִלְּמַעְלָה. מִי אֲנִי?','גִּ׳ירָפָה','🦒'],
 ['יֵשׁ לִי שִׁנַּיִם קְטַנּוֹת, וַאֲנִי פּוֹתֵחַ דְּלָתוֹת. מִי אֲנִי?','מַפְתֵּחַ','🔑'],
 ['אֲנִי חַם וְטָעִים, עִם גְּבִינָה וְעַגְבָנִיָּה, וְחוֹתְכִים אוֹתִי לִמְשֻׁלָּשִׁים. מִי אֲנִי?','פִּיצָה','🍕'],
 ['אֲנִי עָגֹל, בּוֹעֲטִים בִּי בַּמִּשְׂחָק, וְצָרִיךְ לְהַכְנִיס אוֹתִי לַשַּׁעַר. מִי אֲנִי?','כַּדּוּר','⚽'],
 ['אֲנִי קָטָן וְרָחוֹק, מֵאִיר בַּלַּיְלָה, וְיֵשׁ הַרְבֵּה כְּמוֹתִי בַּשָּׁמַיִם. מִי אֲנִי?','כּוֹכָב','⭐'],
 ['יֵשׁ לִי מִפְרָשׂ, וְהָרוּחַ דּוֹחֶפֶת אוֹתִי עַל הַמַּיִם. מִי אֲנִי?','סִירָה','⛵'],
 ['יֵשׁ לִי אַרְבַּע רַגְלַיִם, אֲבָל אֲנִי לֹא הוֹלֵךְ. יוֹשְׁבִים עָלַי. מִי אֲנִי?','כִּסֵּא','🪑'],
 ['אֲנִי כָּתֹם וְגָדֵל בָּאֲדָמָה, וְהָאַרְנָבִים אוֹהֲבִים אוֹתִי. מִי אֲנִי?','גֶּזֶר','🥕'],
 ['אֲנִי קָטָן, וְנוֹשֵׂא אֶת הַבַּיִת שֶׁלִּי עַל הַגַּב. מִי אֲנִי?','צָב','🐢']];
const WAIT='הַתְּשׁוּבָה תָּבוֹא בָּעֶרֶב!',ANS='הַתְּשׁוּבָה',EVENING_H=17;
MOM.SURP=SURP;MOM.RID=RID;MOM.EVENING_H=EVENING_H;
MOM.ansLine=i=>'הַתְּשׁוּבָה: '+RID[i][1]+'!';
MOM.says=()=>[...SURP.map(x=>x[1]),...RID.map(x=>x[0]),...RID.map((_,i)=>MOM.ansLine(i)),WAIT,ANS];
T.addSay&&T.addSay(MOM.says());
const say=t=>{try{O.say(T.spk(t));}catch(e){}};
const clock=()=>new Date(Date.now());
MOM.evening=()=>clock().getHours()>=EVENING_H;
/* the day roll: the first time home is drawn on a new day, the next item of each list is today's */
MOM.get=()=>{let m=O.save.mom;if(!m||typeof m!=='object'||Array.isArray(m))m=O.save.mom={};const d=O.today();let ch=false;
  for(const k of ['s','r']){let x=m[k];if(!x||typeof x!=='object'||Array.isArray(x)){x=m[k]={n:0,d:'',t:0};ch=true;}
    if(!Number.isInteger(x.n)||x.n<0){x.n=0;ch=true;}
    if(x.d!==d){x.n++;x.d=d;x[k==='s'?'t':'a']=0;ch=true;}}
  if(ch)O.persist();return m;};
MOM.surprise=()=>{const x=MOM.get().s;return SURP[(x.n-1)%SURP.length];};
MOM.riddleNo=()=>(MOM.get().r.n-1)%RID.length;
const close=()=>{const ov=$('#ov');ov.hidden=true;ov.innerHTML='';O.hush&&O.hush();};
function card(cls,html){const ov=$('#ov');ov.hidden=false;ov.innerHTML='<div class="card momcard '+cls+'">'+html+'</div>';const c=ov.firstChild,x=h('button','momx','✕');
  x.setAttribute('aria-label','סְגוֹר');x.onclick=()=>{O.sfx&&O.sfx.pop&&O.sfx.pop(1);close();};c.appendChild(x);return c;}
MOM.openSurprise=()=>{const m=MOM.get(),s=MOM.surprise();m.s.t=1;O.persist();const c=card('momS','<div class="momem">'+s[0]+'</div><div class="momtx">'+s[1]+'</div>');
  const b=document.querySelector('#sHome .mom-s');if(b)b.textContent=s[0];O.sfx&&O.sfx.star&&O.sfx.star(1);say(s[1]);return c;};
MOM.openRiddle=()=>{const m=MOM.get(),i=MOM.riddleNo(),r=RID[i],eve=MOM.evening();
  const c=card('momR','<div class="momem">'+(m.r.a&&eve?r[2]:'🧩')+'</div><div class="momtx">'+r[0]+'</div><div class="momans"></div>');const a=c.querySelector('.momans');
  const show=()=>{m.r.a=1;O.persist();c.querySelector('.momem').textContent=r[2];a.innerHTML='<b>'+MOM.ansLine(i)+'</b>';say(MOM.ansLine(i));};
  if(!eve){a.innerHTML='<span class="momwait">'+WAIT+'</span>';say(r[0]);}
  else if(m.r.a){a.innerHTML='<b>'+MOM.ansLine(i)+'</b>';say(r[0]);}
  else{const b=h('button','bigbtn gold momgo','<span>'+ANS+'</span>');b.onclick=()=>{O.sfx&&O.sfx.star&&O.sfx.star(1);b.remove();show();};a.appendChild(b);say(r[0]);}
  c.querySelector('.momtx').onclick=()=>say(r[0]);/* tap the riddle: it is read again */
  return c;};
/* home: two round buttons (never opened by themselves) */
MOM.mount=s=>{if(O.isParentPlay)return;const m=MOM.get(),row=s.querySelector('.hrow');if(!row||!row.parentNode)return;
  const sb=h('button','momb mom-s',m.s.t?MOM.surprise()[0]:'🎁');sb.setAttribute('aria-label','הַפְתָּעָה');sb.dataset.act='surprise';/* #4064 own tap name */sb.onclick=e=>{e.stopPropagation();O.sfx&&O.sfx.pop&&O.sfx.pop(2);MOM.openSurprise();};
  const rb=h('button','momb mom-r','🧩');rb.setAttribute('aria-label','חִידָה');rb.dataset.act='riddle';rb.onclick=e=>{e.stopPropagation();O.sfx&&O.sfx.pop&&O.sfx.pop(2);MOM.openRiddle();};
  const mr=h('div','momrow');mr.appendChild(sb);mr.appendChild(rb);row.after(mr);};/* a small row under the kid and his friend (beside them it would not fit when the ship pieces are shown) */
})();
