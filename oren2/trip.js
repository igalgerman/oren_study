/* ===== 🧭 THE WEEKLY TRIP (#1021, idea 5 of #673): one new place on the world map each week (a fixed list, Sunday to Saturday),
   three spoken facts (one card each) and one short game: the game's own quiz engine asks one question per fact.
   Reached from the level map (a node beside the glowing level, talents.js levelMap): no new home button.
   Original art only (inline SVG scenes) and the game's own synth tones. No save of its own: the place comes from the date;
   the played game counts like any mission (T.record 'trip'). The facts are checked: oren2/docs/trip-facts.md. ===== */
(()=>{'use strict';const O=window.OREN,T=window.TAL;if(!O||!T)return;const {h,$}=O;const sfx=O.sfx,D=O.D||(x=>x);
const TITLE='טִיּוּל הַשָּׁבוּעַ';
const NEXT='הַמְשֵׁךְ';
/* a fact: t = the sentence that is shown and said, e = its picture, q/a/ds = the game's question, the right answer and two wrong ones */
const F=(t,e,q,a,ds)=>({t,e,q,a,ds});
const PLACES=[
 {id:'desert',e:'🏜️',n:'הַמִּדְבָּר',at:'בַּמִּדְבָּר',bg:'valley',tune:[57,60,64,60,57],
  art:'<rect width="200" height="120" fill="#ffe7a3"/><circle cx="158" cy="28" r="16" fill="#ffb703"/><path d="M0 88Q50 60 100 86T200 78V120H0Z" fill="#f2c46d"/><path d="M0 106Q60 86 120 104T200 100V120H0Z" fill="#e3a94d"/><g fill="#3f9b4f" stroke="#2b6f38" stroke-width="2" stroke-linejoin="round"><rect x="48" y="60" width="14" height="42" rx="7"/><rect x="34" y="70" width="14" height="8" rx="4"/><rect x="34" y="62" width="8" height="16" rx="4"/><rect x="62" y="76" width="14" height="8" rx="4"/><rect x="68" y="66" width="8" height="18" rx="4"/></g>',
  facts:[F('בַּמִּדְבָּר יֵשׁ מְעַט מְאֹד גֶּשֶׁם.','🌵','מָה יֵשׁ בַּמִּדְבָּר מְעַט מְאֹד?','גֶּשֶׁם',['חוֹל','שֶׁמֶשׁ']),
         F('הַגָּמָל יָכוֹל לָלֶכֶת הַרְבֵּה יָמִים בְּלִי לִשְׁתּוֹת.','🐪','מִי יָכוֹל לָלֶכֶת הַרְבֵּה יָמִים בְּלִי לִשְׁתּוֹת?','הַגָּמָל',['הַדָּג','הַצְּפַרְדֵּעַ']),
         F('בַּמִּדְבָּר חַם מְאֹד בַּיּוֹם, וְקַר בַּלַּיְלָה.','🌙','אֵיךְ בַּמִּדְבָּר בַּלַּיְלָה?','קַר',['חַם מְאֹד','חַם'])]},
 {id:'forest',e:'🌲',n:'הַיַּעַר',at:'בַּיַּעַר',bg:'forest',tune:[62,66,69,66,62],
  art:'<rect width="200" height="120" fill="#cfeedd"/><path d="M0 92Q60 78 110 90T200 86V120H0Z" fill="#6dbb58"/><g stroke="#2f6b34" stroke-width="2" stroke-linejoin="round"><rect x="38" y="72" width="8" height="26" fill="#8a5a33"/><polygon points="42,24 62,56 22,56" fill="#2f9a4a"/><polygon points="42,40 66,76 18,76" fill="#2f9a4a"/><rect x="96" y="66" width="9" height="32" fill="#8a5a33"/><polygon points="100,14 124,50 76,50" fill="#35a850"/><polygon points="100,34 128,72 72,72" fill="#35a850"/><rect x="152" y="74" width="8" height="24" fill="#8a5a33"/><polygon points="156,30 174,58 138,58" fill="#2f9a4a"/><polygon points="156,44 178,78 134,78" fill="#2f9a4a"/></g>',
  facts:[F('הָעֵצִים עוֹזְרִים לַעֲשׂוֹת אֶת הָאֲוִיר שֶׁאָנוּ נוֹשְׁמִים.','🌳','מִי נוֹתֵן לָנוּ אֲוִיר לִנְשִׁימָה?','הָעֵצִים',['הָאֲבָנִים','הַכִּסְאוֹת']),
         F('בַּיַּעַר גָּרִים סְנָאִים וְאַיָּלִים.','🐿️','מִי גָּר בַּיַּעַר?','הַסְּנָאִי',['הַגָּמָל','הַלִּוְיָתָן']),
         F('בַּסְּתָו הָעָלִים שֶׁל כַּמָּה עֵצִים נוֹפְלִים.','🍂','מָתַי עָלִים נוֹפְלִים מֵהָעֵצִים?','בַּסְּתָו',['בַּקַּיִץ','בָּאָבִיב'])]},
 {id:'poles',e:'🧊',n:'הַקֻּטְבִּים',at:'בַּקֻּטְבִּים',bg:'mount',tune:[72,69,67,64,60],
  art:'<rect width="200" height="120" fill="#d8f1ff"/><path d="M0 92Q60 80 110 90T200 86V120H0Z" fill="#ffffff"/><polygon points="20,92 50,40 80,92" fill="#bfe6f7" stroke="#8fc9e4" stroke-width="2" stroke-linejoin="round"/><polygon points="40,92 62,60 88,92" fill="#e7f7ff" stroke="#8fc9e4" stroke-width="2" stroke-linejoin="round"/><g><ellipse cx="140" cy="84" rx="15" ry="22" fill="#2c3550"/><ellipse cx="140" cy="88" rx="9" ry="15" fill="#fff"/><circle cx="140" cy="64" r="11" fill="#2c3550"/><circle cx="136" cy="62" r="2.4" fill="#fff"/><circle cx="144" cy="62" r="2.4" fill="#fff"/><polygon points="136,67 144,67 140,74" fill="#ff9f1c"/><polygon points="124,104 134,104 132,108 122,108" fill="#ff9f1c"/><polygon points="146,104 156,104 158,108 148,108" fill="#ff9f1c"/></g>',
  facts:[F('הַקֻּטְבִּים הֵם הַמְּקוֹמוֹת הַכִּי קָרִים בָּעוֹלָם.','🥶','אֵיפֹה הַכִּי קַר בָּעוֹלָם?','בַּקֻּטְבִּים',['בַּמִּדְבָּר','בַּיַּעַר']),
         F('דֻּבִּים לְבָנִים חַיִּים בַּקֹּטֶב הַצְּפוֹנִי.','🐻‍❄️','מִי חַי בַּקֹּטֶב הַצְּפוֹנִי?','דֹּב לָבָן',['גָּמָל','סְנָאִי']),
         F('פִּינְגְּוִינִים חַיִּים בַּקֹּטֶב הַדְּרוֹמִי.','🐧','מִי חַי בַּקֹּטֶב הַדְּרוֹמִי?','פִּינְגְּוִין',['אַרְיֵה','גָּמָל'])]},
 {id:'sea',e:'🌊',n:'הַיָּם',at:'בַּיָּם',bg:'sea',tune:[60,64,67,72,67],
  art:'<rect width="200" height="120" fill="#bfe6ff"/><circle cx="160" cy="26" r="14" fill="#ffd166"/><rect y="54" width="200" height="66" fill="#3a8fc4"/><path d="M0 60Q12 52 25 60T50 60T75 60T100 60T125 60T150 60T175 60T200 60" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round"/><g fill="#ff9f1c" stroke="#d9780a" stroke-width="2" stroke-linejoin="round"><ellipse cx="70" cy="92" rx="22" ry="12"/><polygon points="90,92 108,80 108,104"/></g><circle cx="58" cy="89" r="3" fill="#fff"/><circle cx="58" cy="89" r="1.4" fill="#1a0b3d"/><g fill="#8fd0ee"><circle cx="120" cy="80" r="3"/><circle cx="128" cy="68" r="2"/><circle cx="30" cy="74" r="2.5"/></g>',
  facts:[F('מֵי הַיָּם מְלוּחִים.','🧂','מָה הַטַּעַם שֶׁל מֵי הַיָּם?','מְלוּחִים',['מְתוּקִים','חֲמוּצִים']),
         F('הַלִּוְיָתָן הַכָּחֹל הוּא הַחַיָּה הַכִּי גְּדוֹלָה בָּעוֹלָם, וְהוּא גָּר בַּיָּם.','🐋','מִי הַחַיָּה הַכִּי גְּדוֹלָה בָּעוֹלָם?','הַלִּוְיָתָן הַכָּחֹל',['הַסְּנָאִי','הָאַרְנָב']),
         F('דָּגִים נוֹשְׁמִים בְּתוֹךְ הַמַּיִם.','🐟','מִי נוֹשֵׁם בְּתוֹךְ הַמַּיִם?','הַדָּג',['הַכֶּלֶב','הַחָתוּל'])]},
 {id:'mountain',e:'🏔️',n:'הֶהָרִים',at:'בֶּהָרִים',bg:'mount',tune:[55,59,62,67,62],
  art:'<rect width="200" height="120" fill="#cde7ff"/><circle cx="30" cy="26" r="12" fill="#fff6c8"/><polygon points="10,110 70,30 130,110" fill="#7a8aa0" stroke="#566377" stroke-width="2" stroke-linejoin="round"/><polygon points="70,30 55,52 64,48 70,56 78,48 86,52" fill="#fff"/><polygon points="90,110 150,48 200,110" fill="#8b9bb0" stroke="#566377" stroke-width="2" stroke-linejoin="round"/><polygon points="150,48 138,64 146,60 150,68 156,60 164,64" fill="#fff"/><rect y="104" width="200" height="16" fill="#6dbb58"/>',
  facts:[F('הָהָר הַכִּי גָּבוֹהַּ בָּעוֹלָם נִקְרָא אֶוֶרֶסְט.','🏔️','מַה שֵׁם הָהָר הַכִּי גָּבוֹהַּ בָּעוֹלָם?','אֶוֶרֶסְט',['כַּרְמֶל','תָּבוֹר']),
         F('כְּשֶׁעוֹלִים גָּבוֹהַּ עַל הָהָר, נַעֲשֶׂה קַר יוֹתֵר.','🥶','מָה קוֹרֶה כְּשֶׁעוֹלִים גָּבוֹהַּ עַל הָהָר?','נַעֲשֶׂה קַר יוֹתֵר',['נַעֲשֶׂה חַם יוֹתֵר','נַעֲשֶׂה חָשׁוּךְ']),
         F('הַיָּעֵל מְטַפֵּס עַל סְלָעִים תְּלוּלִים.','🐐','מִי מְטַפֵּס עַל סְלָעִים תְּלוּלִים?','הַיָּעֵל',['הַדָּג','הַלִּוְיָתָן'])]},
 {id:'savanna',e:'🦒',n:'הַסָּוָנָה',at:'בַּסָּוָנָה',bg:'valley',tune:[64,67,71,67,64],
  art:'<rect width="200" height="120" fill="#ffe9b8"/><circle cx="40" cy="34" r="20" fill="#ff9f43"/><path d="M0 92Q60 80 110 90T200 86V120H0Z" fill="#d9b45b"/><rect x="128" y="52" width="8" height="46" fill="#7a5230"/><ellipse cx="132" cy="48" rx="40" ry="12" fill="#3f9b4f" stroke="#2b6f38" stroke-width="2"/><ellipse cx="96" cy="100" rx="22" ry="12" fill="#9aa4ad"/><circle cx="76" cy="96" r="9" fill="#9aa4ad"/><rect x="70" y="96" width="5" height="14" rx="2" fill="#7f8a94"/><rect x="104" y="106" width="6" height="8" fill="#7f8a94"/><rect x="86" y="106" width="6" height="8" fill="#7f8a94"/>',
  facts:[F('הַפִּיל הוּא הַחַיָּה הַכִּי גְּדוֹלָה בַּיַּבָּשָׁה.','🐘','מִי הַחַיָּה הַכִּי גְּדוֹלָה בַּיַּבָּשָׁה?','הַפִּיל',['הַסְּנָאִי','הָאַרְנָב']),
         F('לַזֶּבְּרָה יֵשׁ פַּסִּים שְׁחוֹרִים וּלְבָנִים.','🦓','אֵילוּ פַּסִּים יֵשׁ לַזֶּבְּרָה?','שְׁחוֹרִים וּלְבָנִים',['כְּחֻלִּים וּצְהֻבִּים','אֲדֻמִּים וִירֻקִּים']),
         F('הָאֲרָיוֹת חַיִּים בִּקְבוּצָה.','🦁','אֵיךְ חַיִּים הָאֲרָיוֹת?','בִּקְבוּצָה',['לְבַד תָּמִיד','בְּתוֹךְ הַמַּיִם'])]}];
PLACES.forEach(p=>{p.hi='הַשָּׁבוּעַ מְטַיְּלִים '+p.at+'! בּוֹא נְגַלֶּה שְׁלוֹשָׁה דְּבָרִים.';});
/* the week: Sunday to Saturday, counted from the Unix epoch (1970-01-01 was a Thursday); the place is the week number in turn */
const weekNo=d=>{const [y,m,dd]=String(d).split('-').map(Number);return Math.floor((Date.UTC(y,m-1,dd)/864e5+4)/7);};
const at=d=>PLACES[((weekNo(d||O.today())%PLACES.length)+PLACES.length)%PLACES.length];
T.addSay&&T.addSay([TITLE+'.'].concat(PLACES.flatMap(p=>[p.hi,p.n,...p.facts.flatMap(f=>[f.t,f.q,f.a,...f.ds])])));T.addChoices&&T.addChoices([TITLE]);   /* #266 for pregen */
const svg=p=>`<svg class="tr-svg" viewBox="0 0 200 120" role="img" aria-hidden="true">${p.art}</svg>`;
const snd=()=>(O.save.snd|0)>=1&&O.audio&&O.audio();
const play=notes=>{if(!snd())return;const t0=O.A?O.A.ctx.currentTime:0;notes.forEach((m,i)=>{try{O.tone(O.NT(m),t0+i*.2,.28,{type:'triangle',vol:.13});}catch(e){}});};
function open(back){const back0=back||O.showMap,P=at(O.today()),spk=T.spk||(x=>x);T.setKey&&T.setKey(null);let i=0;
  const s=$('#sTal'),n=P.facts.length+1;
  const goQuiz=()=>T.quiz({id:'trip',title:TITLE,bg:P.bg,back:back0,n:P.facts.length,readAns:true,
    gen:k=>{const f=P.facts[k%P.facts.length],opts=O.shuffle([f.a,...f.ds]);
      return {pr:`<div class="tr-art" aria-hidden="true">${f.e}</div><div class="qq">${f.q}</div>`,opts,ans:opts.indexOf(f.a),cls:'tx',key:'trip-'+P.id+'-'+k,explain:f.t};}});
  const show=()=>{O.setScreen('sTal',P.bg,back0);T.hudT(TITLE,T.progressBar(i,n));s.innerHTML='';
    const f=i?P.facts[i-1]:null,line=f?f.t:P.hi;O.sayNow=spk(line);
    const card=h('div','prq tqc tr-card',i?`<div class="tr-emoji" aria-hidden="true">${f.e}</div><div class="sent" data-rd="1">${f.t}</div>`
      :`<div class="tr-scene">${svg(P)}</div><div class="tr-name">${P.n}</div><div class="sent" data-rd="1">${P.hi}</div>`);
    s.appendChild(card);card.classList.add('flashin');
    const nx=h('button','bigbtn tr-next',O.ICON.play+`<span>${NEXT}</span>`);
    nx.onclick=()=>{T.readStop&&T.readStop();sfx.pop(2);i++;if(i<n)show();else goQuiz();};s.appendChild(nx);
    if(!i)play(P.tune);
    O.later(D(450),()=>{if(card.isConnected)O.say(O.sayNow);},'q');};
  show();}
window.TRIP={PLACES,at,weekNo,open};window.TAL_trip=open;T.trip=open;
T.tripNow=()=>{const p=at(O.today());return {id:p.id,e:p.e,n:p.n};};
})();
