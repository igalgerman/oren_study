/* ===== THE STORY ENGINE: the chase after the Mixer (#386; script in docs/story-mixer.md, #385) =====
   The save keeps where the story is: save.mix = {c: chapter 1-12, s: scene 1-5}, never the date. Every finished learning step of the
   day's path (math or an activity) is one scene: the friend says its opening line at the start and its closing line on the result
   card, then the story moves one scene on. Tomorrow (or after a skipped day) it goes on from the same scene. The end of the day
   gives a short hint about tomorrow. A save without mix (or a broken one) starts at chapter 1, scene 1.
     STORYMIX.pos()       {c, s} where the story is now (the scene still to play)
     STORYMIX.scene()     {c, s, n: chapter name, open, close, topic, item, thing: [one, many, gender] (#416)}
     STORYMIX.thing()     the thing of the scene now, for the math word problems (#416)
     STORYMIX.advance()   one scene on (after 12.5 the story starts again at 1.1); the end of a chapter: O.bigCelebration() (#427)
     STORYMIX.hint()      the line for tomorrow (said at the end of the day)
     STORYMIX.speakList() every line of the script (for the voice pregen) */
(()=>{'use strict';const O=window.OREN,T=window.TAL;if(!O||!T)return;
/* [opening line, closing line, topic, the ship piece he earns] (kid text, full nikud) */
const SCRIPT=[
 {n:'הַנָּמָל',sc:[
  ['הַמְּבַלְבֵּל הִתְעַטֵּשׁ, וְהַמִּסְפָּרִים בַּנָּמָל הִתְבַּלְבְּלוּ! בּוֹא נְחַבֵּר אוֹתָם נָכוֹן.','הַמִּסְפָּרִים חָזְרוּ לַמָּקוֹם. הַנַּגָּר נָתַן לָנוּ קֶרֶשׁ!','add','קֶרֶשׁ תַּחְתּוֹן'],
  ['הַמְּבַלְבֵּל לָקַח כַּמָּה דָּגִים מֵהַסַּל. בּוֹא נִבְדֹּק כַּמָּה חֲסֵרִים.','מָצָאנוּ! הַדָּגִים צָחֲקוּ וְקָפְצוּ חֲזָרָה לַסַּל.','sub','קֶרֶשׁ צַד'],
  ['עַל הַשֶּׁלֶט הָאוֹתִיּוֹת עוֹמְדוֹת הָפוּךְ. בּוֹא נִקְרָא מָה כָּתוּב.','כָּתוּב: הַמְּבַלְבֵּל הָלַךְ לַיָּם! עַכְשָׁו יוֹדְעִים לְאָן.','read','קֶרֶשׁ צַד שֵׁנִי'],
  ['הַמְּבַלְבֵּל הִשְׁאִיר חִידָה עַל הָרָצִיף. בּוֹא נִפְתֹּר אוֹתָהּ!','פָּתַרְנוּ! לַסְּפִינָה יֵשׁ עַכְשָׁו חַרְטוֹם מְחֻדָּד.','think','חַרְטוֹם'],
  ['הַסְּפִינָה יוֹצֵאת בְּשָׁעָה מְסֻיֶּמֶת. בּוֹא נִבְדֹּק בַּשָּׁעוֹן מָתַי.','הַסְּפִינָה צְבוּעָה וּמוּכָנָה. יוֹצְאִים לַמַּרְדָּף!','time','צֶבַע כָּחֹל']]},
 {n:'אִי הַשְּׁעוֹנִים',sc:[
  ['הַמְּבַלְבֵּל סוֹבֵב אֶת כָּל הַשְּׁעוֹנִים בָּאִי! בּוֹא נְכַוֵּן אֶחָד.','הַשָּׁעוֹן מְתַקְתֵּק שׁוּב. לַסְּפִינָה יֵשׁ רִצְפָּה!','time','רִצְפַּת סִפּוּן'],
  ['הַשָּׁעוֹן הַגָּדוֹל צָרִיךְ עוֹד דַּקּוֹת. בּוֹא נְחַבֵּר אוֹתָן.','הַשָּׁעוֹן הַגָּדוֹל צִלְצֵל: דִּינְג דּוֹנְג! קִבַּלְנוּ מַעֲקֶה.','add','מַעֲקֶה'],
  ['הַתַּרְנְגֹל בָּאִי מְדַבֵּר רַק אַנְגְּלִית. בּוֹא נָבִין מָה הוּא רוֹצֶה.','הוּא אָמַר: הַמְּבַלְבֵּל בָּרַח לְשָׁם! תּוֹדָה, תַּרְנְגֹל.','eng','סֻלָּם'],
  ['שְׁנֵי שְׁעוֹנִים הִתְחַלְּפוּ. בּוֹא נִמְצָא מִי מַרְאֶה נָכוֹן.','כָּל שָׁעוֹן בַּמָּקוֹם שֶׁלּוֹ. אֶחָד קָפַץ אֵלֵינוּ לַסִּפּוּן!','time','שָׁעוֹן'],
  ['הַמְּבַלְבֵּל אָכַל חֵלֶק מֵהָעוּגִיּוֹת שֶׁל הַשָּׁעָן. כַּמָּה נִשְׁאֲרוּ?','הַשָּׁעָן צָחַק וְנָתַן לָנוּ גַּלְגַּל הַצָּלָה.','sub','גַּלְגַּל הַצָּלָה']]},
 {n:'אִי הָאוֹתִיּוֹת',sc:[
  ['בָּאִי הַזֶּה הָאוֹתִיּוֹת קוֹפְצוֹת מִמִּלָּה לְמִלָּה! בּוֹא נִקְרָא מִלָּה אַחַת.','הַמִּלָּה חָזְרָה לִהְיוֹת מִלָּה. קִבַּלְנוּ תֹּרֶן גָּבוֹהַּ!','read','תֹּרֶן'],
  ['הַמְּבַלְבֵּל הֶחְלִיף בֵּין שְׁתֵּי אוֹתִיּוֹת. בּוֹא נַחְזִיר אוֹתָן.','עַכְשָׁו כָּתוּב חֶבֶל וְלֹא בֶּחֶל. הִנֵּה חֶבֶל אֲמִתִּי!','read','חֶבֶל'],
  ['הָאוֹתִיּוֹת עוֹמְדוֹת בַּתּוֹר וְרָבוֹת. בּוֹא נִמְצָא מִי הַבָּאָה בַּתּוֹר.','הַתּוֹר מְסֻדָּר. הָאוֹתִיּוֹת בָּנוּ לָנוּ סֻלָּם שֶׁל חֲבָלִים!','think','סֻלַּם חֲבָלִים'],
  ['גַּם הָאוֹתִיּוֹת בְּאַנְגְּלִית הִתְבַּלְבְּלוּ! בּוֹא נִמְצָא אֶת הַנְּכוֹנָה.','A עוֹמֶדֶת לְיַד B, כְּמוֹ שֶׁצָּרִיךְ. קִבַּלְנוּ סַל תַּצְפִּית!','eng','סַל תַּצְפִּית'],
  ['הַמְּבַלְבֵּל פִּזֵּר כַּפְתּוֹרִים עַל הַחוֹף. בּוֹא נְחַבֵּר כַּמָּה יֵשׁ.','מֵהַכַּפְתּוֹרִים תָּפַרְנוּ דֶּגֶל לַתֹּרֶן!','add','דֶּגֶל']]},
 {n:'אִי הַפֵּרוֹת',sc:[
  ['הַמְּבַלְבֵּל עִרְבֵּב אֶת כָּל הַפֵּרוֹת בְּסַל אֶחָד! בּוֹא נְחַלֵּק אוֹתָם שָׁוֶה.','לְכָל קוֹף יֵשׁ אוֹתוֹ מִסְפָּר בָּנָנוֹת. הַקּוֹפִים נָתְנוּ לָנוּ מִפְרָשׂ!','div','מִפְרָשׂ קָטָן'],
  ['עַל כָּל עֵץ יֵשׁ אוֹתוֹ מִסְפָּר תַּפּוּחִים. בּוֹא נִסְפֹּר מַהֵר עִם כֶּפֶל.','סָפַרְנוּ אֶת כָּל הַתַּפּוּחִים. קִבַּלְנוּ מִפְרָשׂ גָּדוֹל!','mul','מִפְרָשׂ גָּדוֹל'],
  ['הַמְּבַלְבֵּל נָגַס בְּכַמָּה אֲגָסִים וְצָחַק. בּוֹא נִבְדֹּק כַּמָּה שְׁלֵמִים נִשְׁאֲרוּ.','יָדַעְתָּ בְּדִיּוּק! עַל הַמִּפְרָשׂ יֵשׁ טְלַאי אָדֹם.','sub','טְלַאי אָדֹם'],
  ['הַתֻּכִּי יוֹדֵעַ אֶת שְׁמוֹת הַפֵּרוֹת בְּאַנְגְּלִית. בּוֹא נְשַׂחֵק אִתּוֹ.','הַתֻּכִּי צָעַק: banana! וְנָתַן לָנוּ טְלַאי צָהֹב.','eng','טְלַאי צָהֹב'],
  ['נִשְׁאֲרוּ עוֹד עֲנָבִים לַחֲבֵרִים. בּוֹא נְחַלֵּק לְכֻלָּם.','כֻּלָּם קִבְּלוּ! הַמִּפְרָשׂ מָלֵא רוּחַ, מַפְלִיגִים הָלְאָה.','div','חֶבֶל לַמִּפְרָשׂ']]},
 {n:'אִי הַמִּלִּים בְּאַנְגְּלִית',sc:[
  ['הַמְּבַלְבֵּל הִגִּיעַ לְאִי שֶׁמְּדַבְּרִים בּוֹ אַנְגְּלִית. בּוֹא נִשְׁאַל אֵיפֹה הוּא.','יַלְדָּה אָמְרָה: left! עַכְשָׁו יֵשׁ לָנוּ הֶגֶה לִפְנוֹת.','eng','הֶגֶה'],
  ['הַמְּבַלְבֵּל הֶחְלִיף צְבָעִים עַל הַשְּׁלָטִים. בּוֹא נִמְצָא אֶת red.','הַשֶּׁלֶט הָאָדֹם אָדֹם שׁוּב. מִתַּחְתָּיו מָצָאנוּ מַצְפֵּן!','eng','מַצְפֵּן'],
  ['הַמְּבַלְבֵּל הִשְׁאִיר מִכְתָּב. בּוֹא נִקְרָא מָה הוּא כָּתַב.','הוּא כָּתַב: תִּתְפְּסוּ אוֹתִי אִם תּוּכְלוּ! וְצִיֵּר לָנוּ מַפָּה.','read','מַפָּה'],
  ['בַּחֲנוּת יֵשׁ קֻפְסָאוֹת, וּבְכָל קֻפְסָה אוֹתוֹ מִסְפָּר עֶפְרוֹנוֹת. בּוֹא נַעֲזֹר לַמּוֹכֵר לִסְפֹּר.','הַמּוֹכֵר שָׂמַח וְנָתַן לָנוּ מִשְׁקֶפֶת.','mul','מִשְׁקֶפֶת'],
  ['בַּמִּשְׁקֶפֶת רוֹאִים שְׁלוֹשָׁה שְׁבִילִים. בּוֹא נַחְשֹׁב אֵיזֶה נָכוֹן.','בְּסוֹף הַשְּׁבִיל רָאִינוּ אֶת הַכּוֹבַע שֶׁל הַמְּבַלְבֵּל! צִלְצַלְנוּ בַּפַּעֲמוֹן וְהוּא בָּרַח.','think','פַּעֲמוֹן']]},
 {n:'מְעָרַת הַחִידוֹת',sc:[
  ['הַמְּבַלְבֵּל נִכְנַס לִמְעָרָה צִבְעוֹנִית שֶׁל חִידוֹת. בּוֹא נִפְתֹּר אַחַת.','הַחִידָה נִפְתְּרָה וְהַדֶּלֶת נִפְתְּחָה. מֵאֲחוֹרֶיהָ חִכָּה עֹגֶן!','think','עֹגֶן'],
  ['עַל הַקִּיר יֵשׁ צוּרוֹת בַּתּוֹר. מָה בָּא אַחַר כָּךְ?','צָדַקְתָּ! הַצּוּרוֹת זָהֲרוּ, וְקִבַּלְנוּ שַׁרְשֶׁרֶת לָעֹגֶן.','think','שַׁרְשֶׁרֶת'],
  ['הַחֲפַרְפֶּרֶת אִבְּדָה כַּמָּה אֲבָנִים צִבְעוֹנִיּוֹת. בּוֹא נִמְצָא כַּמָּה חֲסֵרוֹת.','הִיא מָצְאָה אֶת כֻּלָּן! וְנָתְנָה לָנוּ מָשׁוֹט.','sub','מָשׁוֹט'],
  ['בַּמְּעָרָה יֵשׁ אוֹצָר שֶׁל סֻכָּרִיּוֹת. בּוֹא נְחַלֵּק אוֹתָן שָׁוֶה.','כֻּלָּם קִבְּלוּ, גַּם הַחֲפַרְפֶּרֶת. הִנֵּה מָשׁוֹט שֵׁנִי!','div','מָשׁוֹט שֵׁנִי'],
  ['בְּסוֹף הַמְּעָרָה כָּתוּב מַשֶּׁהוּ עַל אֶבֶן. בּוֹא נִקְרָא.','כָּתוּב: יְצִיאָה! יָצָאנוּ לָאוֹר עִם דְּלִי מָלֵא צְדָפִים.','read','דְּלִי']]},
 {n:'אִי הַמַּאֲפִיָּה',sc:[
  ['הַמְּבַלְבֵּל בִּלְבֵּל אֶת הַמַּגָּשִׁים שֶׁל הָאוֹפָה! בְּכָל מַגָּשׁ צָרִיךְ אוֹתוֹ מִסְפָּר עוּגִיּוֹת.','הַמַּגָּשִׁים מְלֵאִים. הָאוֹפָה בָּנְתָה לָנוּ קִיר לַתָּא.','mul','קִיר לַתָּא'],
  ['הַמְּבַלְבֵּל שָׂם מֶלַח בִּמְקוֹם סֻכָּר. בּוֹא נְחַבֵּר כַּמָּה כַּפּוֹת סֻכָּר צָרִיךְ.','הָעוּגָה מְתוּקָה שׁוּב! קִבַּלְנוּ גַּג לַתָּא.','add','גַּג לַתָּא'],
  ['הָעוּגָה צְרִיכָה לָצֵאת מֵהַתַּנּוּר בַּזְּמַן. בּוֹא נִבְדֹּק בַּשָּׁעוֹן.','הָעוּגָה יָצְאָה זְהֻבָּה וְלֹא שְׂרוּפָה. הִנֵּה דֶּלֶת לַתָּא!','time','דֶּלֶת'],
  ['הַמְּבַלְבֵּל הִזְמִין הַמּוֹן לַחְמָנִיּוֹת. בּוֹא נִסְפֹּר אוֹתָן בְּכֶפֶל.','יֵשׁ מַסְפִּיק לְכָל הָאִי. קִבַּלְנוּ חַלּוֹן עָגֹל!','mul','חַלּוֹן עָגֹל'],
  ['הָאוֹפָה שׁוֹאֶלֶת מִלִּים בְּאַנְגְּלִית עַל אֹכֶל. בּוֹא נַעֲנֶה לָהּ.','הִיא אָמְרָה: thank you! וְנָתְנָה לָנוּ אֲרֻבָּה לַתָּא.','eng','אֲרֻבָּה']]},
 {n:'אִי הַלַּיְלָה',sc:[
  ['הַמְּבַלְבֵּל הִזִּיז אֶת הַשָּׁעוֹן, וְהַלַּיְלָה הִגִּיעַ מֻקְדָּם! בּוֹא נִבְדֹּק מָה הַשָּׁעָה.','עַכְשָׁו יוֹדְעִים מָתַי עֶרֶב. הִדְלַקְנוּ פָּנָס רִאשׁוֹן.','time','פָּנָס'],
  ['גַּחֲלִילִיּוֹת מְאִירוֹת אֶת הַשְּׁבִיל. בּוֹא נְחַבֵּר כַּמָּה יֵשׁ.','יֵשׁ הַמּוֹן אוֹר! קִבַּלְנוּ עוֹד פָּנָס.','add','פָּנָס שֵׁנִי'],
  ['הַיָּרֵחַ הִשְׁאִיר שִׁיר קָטָן בַּשָּׁמַיִם. בּוֹא נִקְרָא אוֹתוֹ.','הַשִּׁיר אָמַר: הַמְּבַלְבֵּל יָשֵׁן מִתַּחַת לָעֵץ. שֶׁקֶט, לֹא לְהָעִיר!','read','שַׁרְשֶׁרֶת אוֹרוֹת'],
  ['הַמְּבַלְבֵּל לָקַח כּוֹכָבִים מֵהַשָּׁמַיִם וְשָׂם בַּכִּיס. כַּמָּה חֲסֵרִים?','הֶחְזַרְנוּ אֶת הַכּוֹכָבִים. אֶחָד נִשְׁאַר אִתָּנוּ!','sub','כּוֹכָב זוֹהֵר'],
  ['הַמְּבַלְבֵּל מְשַׂחֵק מַחְבּוֹאִים. בּוֹא נִמְצָא אֵיזֶה צֵל הוּא שֶׁלּוֹ.','מָצָאנוּ! הוּא צָחַק, נָתַן לָנוּ יָרֵחַ קָטָן וּבָרַח.','think','יָרֵחַ לַדֶּגֶל']]},
 {n:'אִי הַסְּפָרִים',sc:[
  ['הַמְּבַלְבֵּל עִרְבֵּב אֶת הַדַּפִּים שֶׁל כָּל הַסְּפָרִים! בּוֹא נִקְרָא וְנַחְזִיר דַּף.','הַסֵּפֶר שָׁלֵם שׁוּב. בַּתָּא שֶׁלָּנוּ יֵשׁ מַדָּף!','read','מַדַּף סְפָרִים'],
  ['צָרִיךְ לָשִׂים אוֹתוֹ מִסְפָּר סְפָרִים בְּכָל מַדָּף. בּוֹא נְחַלֵּק.','הַסִּפְרִיָּה מְסֻדֶּרֶת. הַסַּפְרָנִית נָתְנָה לָנוּ שֻׁלְחָן.','div','שֻׁלְחָן'],
  ['יֵשׁ פֹּה סֵפֶר בְּאַנְגְּלִית עִם תְּמוּנוֹת. בּוֹא נִמְצָא אֶת הַמִּלָּה cat.','מָצָאנוּ חָתוּל, וְהוּא נָתַן לָנוּ כָּרִית רַכָּה.','eng','כָּרִית'],
  ['בַּסֵּפֶר יֵשׁ שְׁתֵּי תְּמוּנוֹת כִּמְעַט אוֹתוֹ דָּבָר. בּוֹא נִמְצָא מָה שׁוֹנֶה.','מָצָאתָ אֶת הַגֶּרֶב שֶׁל הַמְּבַלְבֵּל! קִבַּלְנוּ תְּמוּנָה לַקִּיר.','think','תְּמוּנָה'],
  ['הַמְּבַלְבֵּל הֶחְבִּיא פֶּתֶק בְּתוֹךְ סֵפֶר. בּוֹא נִקְרָא אוֹתוֹ.','כָּתוּב: אֲנִי בְּיָם הָעֲרָפֶל. בַּתָּא יֵשׁ עַכְשָׁו מִטָּה לָנוּחַ.','read','מִטָּה']]},
 {n:'יָם הָעֲרָפֶל',sc:[
  ['יֵשׁ עֲרָפֶל לָבָן וְרַךְ כְּמוֹ צֶמֶר גֶּפֶן. בּוֹא נִמְצָא אֶת הַדֶּרֶךְ.','מָצָאנוּ דֶּרֶךְ! עַכְשָׁו יֵשׁ לָנוּ צוֹפָר: טוּ טוּ!','think','צוֹפָר'],
  ['דָּגִים שׂוֹחִים בִּקְבוּצוֹת שָׁווֹת. בּוֹא נִסְפֹּר כַּמָּה דָּגִים יֵשׁ.','הַדָּגִים הֶרְאוּ לָנוּ לְאָן לָשׁוּט. קִבַּלְנוּ זַרְקוֹר.','mul','זַרְקוֹר'],
  ['הָעֲרָפֶל יַעֲלֶה בְּשָׁעָה מְסֻיֶּמֶת. בּוֹא נִבְדֹּק בַּשָּׁעוֹן.','הַשֶּׁמֶשׁ יָצְאָה! עַל הַסִּפּוּן צָמַח עָצִיץ קָטָן.','time','עָצִיץ'],
  ['שַׁחַף אָסַף צְדָפִים, וְכַמָּה נָפְלוּ לַיָּם. כַּמָּה נִשְׁאֲרוּ לוֹ?','עָזַרְנוּ לַשַּׁחַף. הוּא בָּא לָגוּר אִתָּנוּ עַל הַסְּפִינָה.','sub','בַּיִת לַצִּפּוֹר'],
  ['סְפִינָה אַחֶרֶת מְאוֹתֶתֶת לָנוּ בְּאַנְגְּלִית. בּוֹא נָבִין מָה הִיא אוֹמֶרֶת.','הִיא אָמְרָה: island! רוֹאִים אֶת הָאִי שֶׁל הַמְּבַלְבֵּל.','eng','דֶּגֶל שֵׁנִי']]},
 {n:'הָאִי שֶׁל הַמְּבַלְבֵּל',sc:[
  ['בָּאִי שֶׁל הַמְּבַלְבֵּל הַכֹּל הָפוּךְ, גַּם הָעֵצִים! בּוֹא נִמְצָא מָה לֹא בַּמָּקוֹם.','הָפַכְנוּ עֵץ אֶחָד בַּחֲזָרָה. הוּא נָתַן לָנוּ סֶרֶט צִבְעוֹנִי.','think','סֶרֶט צִבְעוֹנִי'],
  ['הַמְּבַלְבֵּל בָּנָה מִגְדָּל מִקֻּבִּיּוֹת. בּוֹא נְחַבֵּר כַּמָּה קֻבִּיּוֹת יֵשׁ.','הַמִּגְדָּל עוֹמֵד יָשָׁר! קִבַּלְנוּ בָּלוֹן.','add','בָּלוֹן'],
  ['הַמְּבַלְבֵּל אָסַף הַמּוֹן גַּרְבַּיִם! בּוֹא נְחַלֵּק אוֹתָן לְזוּגוֹת.','כָּל גֶּרֶב מָצָא זוּג. קִבַּלְנוּ קִשּׁוּט לַתֹּרֶן.','div','קִשּׁוּט'],
  ['עַל הַדֶּלֶת שֶׁל הַמְּבַלְבֵּל יֵשׁ שֶׁלֶט. בּוֹא נִקְרָא אוֹתוֹ.','כָּתוּב: נִכְנָסִים רַק עִם צְחוֹק. צָחַקְנוּ וְנִכְנַסְנוּ!','read','שַׁרְשֶׁרֶת דְּגָלִים'],
  ['הַמְּבַלְבֵּל אָמַר: תִּתְפְּסוּ אוֹתִי לִפְנֵי שֶׁהַשָּׁעוֹן מְצַלְצֵל! מָה הַשָּׁעָה עַכְשָׁו?','תָּפַסְנוּ אוֹתוֹ! הוּא צָחַק וְאָמַר: סוֹף סוֹף מִישֶׁהוּ מְשַׂחֵק אִתִּי.','time','כּוֹבַע קַבַּרְנִיט']]},
 {n:'מְסִבָּה עַל הַסְּפִינָה',sc:[
  ['הַמְּבַלְבֵּל רוֹצֶה לְהַחְזִיר אֶת מָה שֶׁלָּקַח. בּוֹא נִבְדֹּק כַּמָּה עוֹד חָסֵר.','הַכֹּל חָזַר לַמָּקוֹם. הַמְּבַלְבֵּל קִבֵּל כִּסֵּא עַל הַסְּפִינָה!','sub','כִּסֵּא לַמְּבַלְבֵּל'],
  ['בְּכָל שֻׁלְחָן יוֹשְׁבִים אוֹתוֹ מִסְפָּר חֲבֵרִים. כַּמָּה צַלָּחוֹת צָרִיךְ לַמְּסִבָּה?','יֵשׁ צַלַּחַת לְכֻלָּם! תָּלִינוּ שַׁרְשֶׁרֶת בָּלוֹנִים.','mul','שַׁרְשֶׁרֶת בָּלוֹנִים'],
  ['הַתֻּכִּי וְהַתַּרְנְגֹל שָׁרִים בְּאַנְגְּלִית. בּוֹא נָבִין אֶת הַמִּלִּים.','כֻּלָּם שָׁרוּ: happy! קִבַּלְנוּ תֹּף לַמְּסִבָּה.','eng','תֹּף'],
  ['הַמְּבַלְבֵּל הֵכִין חִידָה אַחֲרוֹנָה, הֲכִי מַצְחִיקָה. בּוֹא נִפְתֹּר אוֹתָהּ!','פָּתַרְתָּ! הַמְּבַלְבֵּל צָחַק וְהִתְגַּלְגֵּל עַל הַסִּפּוּן.','think','מַגְלֵשָׁה לַיָּם'],
  ['יֵשׁ שֶׁלֶט חָדָשׁ עַל הַסְּפִינָה. בּוֹא נִקְרָא מָה כָּתוּב.','כָּתוּב: הַסְּפִינָה שֶׁל כֻּלָּנוּ! הַסְּפִינָה שְׁלֵמָה.','read','שֶׁלֶט שֵׁם']]}];
const NC=SCRIPT.length,NS=5;
/* #416 the things of the scene, for the math word problems on the path: [one, many, gender]. A math scene has its own thing
   (the fish of the basket, the apples of the tree); any other scene uses the thing of its chapter. */
const THING={'1.1':['קֶרֶשׁ','קְרָשִׁים','m'],'1.2':['דָּג','דָּגִים','m'],'2.5':['עוּגִיָּה','עוּגִיּוֹת','f'],'3.5':['כַּפְתּוֹר','כַּפְתּוֹרִים','m'],
 '4.1':['בָּנָנָה','בָּנָנוֹת','f'],'4.2':['תַּפּוּחַ','תַּפּוּחִים','m'],'4.3':['אַגָּס','אֲגָסִים','m'],'4.5':['עֵנָב','עֲנָבִים','m'],'5.4':['עִפָּרוֹן','עֶפְרוֹנוֹת','m'],
 '6.3':['אֶבֶן','אֲבָנִים','f'],'6.4':['סֻכָּרִיָּה','סֻכָּרִיּוֹת','f'],'7.1':['עוּגִיָּה','עוּגִיּוֹת','f'],'7.4':['לַחְמָנִיָּה','לַחְמָנִיּוֹת','f'],
 '8.2':['גַּחֲלִילִית','גַּחֲלִילִיּוֹת','f'],'8.4':['כּוֹכָב','כּוֹכָבִים','m'],'9.2':['סֵפֶר','סְפָרִים','m'],'10.2':['דָּג','דָּגִים','m'],'10.4':['צֶדֶף','צְדָפִים','m'],
 '11.2':['קֻבִּיָּה','קֻבִּיּוֹת','f'],'11.3':['גֶּרֶב','גַּרְבַּיִם','m'],'12.1':['בָּלוֹן','בָּלוֹנִים','m'],'12.2':['צַלַּחַת','צַלָּחוֹת','f']};
const CH_THING=[['קֶרֶשׁ','קְרָשִׁים','m'],['שָׁעוֹן','שְׁעוֹנִים','m'],['אוֹת','אוֹתִיּוֹת','f'],['תַּפּוּחַ','תַּפּוּחִים','m'],['עִפָּרוֹן','עֶפְרוֹנוֹת','m'],['אֶבֶן','אֲבָנִים','f'],
 ['עוּגִיָּה','עוּגִיּוֹת','f'],['כּוֹכָב','כּוֹכָבִים','m'],['סֵפֶר','סְפָרִים','m'],['צֶדֶף','צְדָפִים','m'],['קֻבִּיָּה','קֻבִּיּוֹת','f'],['בָּלוֹן','בָּלוֹנִים','m']];
/* tomorrow: a new chapter -> "tomorrow we sail to <place>"; the same chapter -> a line of its own */
const STAY=['מָחָר נַמְשִׁיךְ לְסַדֵּר אֶת הַנָּמָל!','מָחָר נַמְשִׁיךְ לְתַקֵּן שְׁעוֹנִים בָּאִי!','מָחָר נַמְשִׁיךְ לְסַדֵּר אוֹתִיּוֹת בָּאִי!','מָחָר נַמְשִׁיךְ לְסַדֵּר פֵּרוֹת בָּאִי!',
 'מָחָר נַמְשִׁיךְ לְדַבֵּר אַנְגְּלִית בָּאִי!','מָחָר נִפְתֹּר עוֹד חִידוֹת בַּמְּעָרָה!','מָחָר נַמְשִׁיךְ לַעֲזֹר לָאוֹפָה!','מָחָר נַמְשִׁיךְ לְהָאִיר אֶת הַלַּיְלָה!',
 'מָחָר נַמְשִׁיךְ לְסַדֵּר אֶת הַסְּפָרִים!','מָחָר נַמְשִׁיךְ לָשׁוּט בָּעֲרָפֶל!','מָחָר נַמְשִׁיךְ לִתְפֹּס אֶת הַמְּבַלְבֵּל!','מָחָר נַמְשִׁיךְ אֶת הַמְּסִבָּה!'];
const SAIL=c=>c===1?'הַסְּפִינָה שְׁלֵמָה, וּמָחָר מַתְחִילִים מַסָּע חָדָשׁ!':c===NC?'מָחָר יֵשׁ מְסִבָּה עַל הַסְּפִינָה!':'מָחָר מַפְלִיגִים אֶל '+SCRIPT[c-1].n+'!';
const ok=p=>p&&Number.isInteger(p.c)&&Number.isInteger(p.s)&&p.c>=1&&p.c<=NC&&p.s>=1&&p.s<=NS&&(p.l==null||Number.isInteger(p.l)&&p.l>=0);
const M={SCRIPT,THING,CH_THING};
M.pos=()=>{const sv=O.save;if(!ok(sv.mix))sv.mix={c:1,s:1};return sv.mix;};
/* #1326 the order of the 5 scenes inside the chapter that plays now: p.o = a permutation of 1..5 (only written when a step swapped two scenes), so the
   scene that plays has the kind of the path step that plays it; every scene still plays once, the chapter ends as before */
const ordOk=o=>Array.isArray(o)&&o.length===NS&&o.every(v=>Number.isInteger(v)&&v>=1&&v<=NS)&&new Set(o).size===NS;
const sceneNo=p=>ordOk(p.o)?p.o[p.s-1]:p.s;
M.scene=(p)=>{p=p||M.pos();const ch=SCRIPT[p.c-1],k=sceneNo(p),x=ch.sc[k-1];return {c:p.c,s:p.s,n:ch.n,open:x[0],close:x[1],topic:x[2],item:x[3],thing:THING[p.c+'.'+k]||CH_THING[p.c-1]};};
/* the kind of a scene (add, sub, mul, div, time are all the math step) and of a path step (null for a together / at-home step); a kind the story has no scene for (art, music...) is its own */
const KIND=t=>/^(add|sub|mul|div|time)$/.test(t)?'math':t;M.kind=KIND;
M.stepKind=id=>{id=String(id);if(/:/.test(id)&&!/^lv:/.test(id))return null;const t=M.topicOf(id);return t?KIND(t):null;};
const STORY_KINDS=['math','read','think','eng'];
/* #1326 a path step starts: the scene that plays is one of its kind. When the scene now is of another kind, the next scene of the chapter that has the kind
   swaps places with it (nothing is skipped). No such scene left in the chapter, or a kind the story has no scenes for: the scene stays as it is. */
M.fit=id=>{const k=M.stepKind(id);if(!k||!STORY_KINDS.includes(k))return false;const p=M.pos(),ch=SCRIPT[p.c-1];if(!ch)return false;
  const o=ordOk(p.o)?p.o.slice():[1,2,3,4,5],kd=j=>KIND(ch.sc[o[j]-1][2]);if(kd(p.s-1)===k)return true;
  if(p.s>=NS)return false;   /* the chapter's last scene (its ending, the big celebration) is never swapped, nor swapped in earlier */
  for(let j=p.s;j<NS-1;j++)if(kd(j)===k){const t=o[p.s-1];o[p.s-1]=o[j];o[j]=t;O.save.mix={...p,o};O.persist();return true;}
  return false;};
/* #416 the thing of the scene that plays now (word problems count it) */
M.thing=()=>{try{return M.scene().thing;}catch(e){return null;}};
/* l = the lap: how many times the story wrapped from 12.5 to 1.1 (only written after the first wrap), so a stale device never pulls it back */
M.next=p=>{p=p||M.pos();const l=p.l|0;return p.s<NS?{c:p.c,s:p.s+1,...(l?{l}:{}),...(ordOk(p.o)?{o:p.o}:{})}:p.c<NC?{c:p.c+1,s:1,...(l?{l}:{})}:{c:1,s:1,l:l+1};};
/* #427 the last scene of a chapter ends with the big celebration (confetti + music); every other mission has the calm one */
M.advance=()=>{const p=M.pos();O.save.mix=M.next(p);O.persist();O.track&&O.track('mix-advance',{c:O.save.mix.c,s:O.save.mix.s,l:O.save.mix.l|0});/* #1565 visible in the log */if(p.s===NS&&O.bigCelebration)O.bigCelebration();return O.save.mix;};
/* #1565 the parent view's one line: where the story is (no nikud) */
M.parentLine=()=>{const p=M.pos();return 'הסיפור: פרק '+p.c+' ('+String(SCRIPT[p.c-1].n).replace(/[\u0591-\u05C7]/g,'')+'), סצנה '+p.s;};
/* said at the end of the day: the story is already at the scene of tomorrow */
M.hint=()=>{const p=M.pos();return p.s===1?SAIL(p.c):STAY[p.c-1];};
/* the family save: the device that is further on in the story wins */
M.idx=p=>ok(p)?(p.l|0)*NC*NS+(p.c-1)*NS+p.s:0;
M.merge=(a,b)=>M.idx(b)>M.idx(a)?{c:b.c,s:b.s,...(b.l?{l:b.l}:{}),...(ordOk(b.o)?{o:b.o}:{})}:a;
/* the day's quest (home, path strip, result card, end of the day) is the ship; a = the home line while the path is on, z = the end of the day */
const HOME='בּוֹא נַמְשִׁיךְ בַּמַּרְדָּף אַחֲרֵי הַמְּבַלְבֵּל!';M.neutral=HOME;   /* #2262 the one neutral intro line (already in the voice list) when the scene's kind is not the mission's */
/* #407 the friend remembers, from the day log (daylog.js save.alog; only missions he finished, 'c'): at the start of the day
   "<name>, yesterday we <a> and <b>." + what comes today; at the end of the day "Today we <a> and <b>." + the hint for tomorrow.
   Every line is made of fixed parts (one clip each, U+2063 between them), so the pregen list holds them all. No history -> ''. */
const SEP='⁣';
const DID={math:['פָּתַרְנוּ תַּרְגִּילִים בְּחֶשְׁבּוֹן','וּפָתַרְנוּ תַּרְגִּילִים בְּחֶשְׁבּוֹן'],read:['תִּרְגַּלְנוּ קְרִיאָה','וְתִרְגַּלְנוּ קְרִיאָה'],
 write:['כָּתַבְנוּ מִלִּים','וְכָתַבְנוּ מִלִּים'],stories:['קָרָאנוּ סִפּוּר','וְקָרָאנוּ סִפּוּר'],eng:['לָמַדְנוּ אַנְגְּלִית','וְלָמַדְנוּ אַנְגְּלִית'],
 think:['פָּתַרְנוּ חִידוֹת','וּפָתַרְנוּ חִידוֹת'],lab:['חָקַרְנוּ בַּמַּעְבָּדָה','וְחָקַרְנוּ בַּמַּעְבָּדָה'],world:['לָמַדְנוּ עַל הָעוֹלָם','וְלָמַדְנוּ עַל הָעוֹלָם'],
 code:['תִּכְנַתְנוּ בְּמַעְבֶּדֶת הַקּוֹד','וְתִכְנַתְנוּ בְּמַעְבֶּדֶת הַקּוֹד'],art:['צִיַּרְנוּ','וְצִיַּרְנוּ'],music:['נִגַּנּוּ מוּזִיקָה','וְנִגַּנּוּ מוּזִיקָה'],
 type:['הִקְלַדְנוּ בַּמִּקְלֶדֶת','וְהִקְלַדְנוּ בַּמִּקְלֶדֶת'],mind:['נָשַׁמְנוּ לְאַט','וְנָשַׁמְנוּ לְאַט']};
const ORD=Object.keys(DID);
const PLACE=['בַּנָּמָל','בְּאִי הַשְּׁעוֹנִים','בְּאִי הָאוֹתִיּוֹת','בְּאִי הַפֵּרוֹת','בְּאִי הַמִּלִּים בְּאַנְגְּלִית','בִּמְעָרַת הַחִידוֹת','בְּאִי הַמַּאֲפִיָּה',
 'בְּאִי הַלַּיְלָה','בְּאִי הַסְּפָרִים','בְּיַם הָעֲרָפֶל','בָּאִי שֶׁלּוֹ'];
const TODAY=c=>c===NC?'הַיּוֹם חוֹגְגִים עִם הַמְּבַלְבֵּל עַל הַסְּפִינָה!':'הַיּוֹם נְחַפֵּשׂ אֶת הַמְּבַלְבֵּל '+PLACE[c-1]+'!';
M.DID=DID;M.TODAY=TODAY;
M.topicOf=id=>{id=String(id);if(id==='math'||/^lv:/.test(id))return 'math';const a=(T.ACT||{})[id];return a&&a.b&&DID[a.b.id]?a.b.id:null;};
M.byTopic=k=>Object.keys(T.ACT||{}).find(id=>M.topicOf(id)===k);
M.dayKey=n=>{const d=new Date();d.setDate(d.getDate()+n);return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');};
/* the two topics he did most that day (first done wins a tie), in the fixed order of DID */
M.did=day=>{const e=(((O.save.alog||{})[day]||{}).e)||[],n={},at={};
  e.forEach(x=>{if(!Array.isArray(x)||x[6]!=='c')return;const k=M.topicOf(x[1]);if(!k)return;n[k]=(n[k]|0)+1;if(at[k]==null)at[k]=+x[0]||0;});
  return Object.keys(n).sort((a,b)=>n[b]-n[a]||at[a]-at[b]).slice(0,2).sort((a,b)=>ORD.indexOf(a)-ORD.indexOf(b));};
const two=ks=>ks.length>1?DID[ks[0]][0]+' '+DID[ks[1]][1]:DID[ks[0]][0];
/* #1163 one specific thing learned yesterday, only when the save has it (nothing invented): the English word the story taught yesterday (save.mixw, its day),
   else the fact of a story he finished yesterday (GOALS.T 'story-<n>', the goal phrase of the table). The sentence is fixed parts: name + 'yesterday we learned' + the word clip / the goal. */
const LEARNED='{{KID_NAME_NIKUD}}, אֶתְמוֹל לָמַדְנוּ ',LEARNED_EN=LEARNED+'בְּאַנְגְּלִית:';
const storyGoal=id=>{const G=window.GOALS;return G&&G.T&&/^story-\d+$/.test(id)?G.T[id]||'':'';};
M.learned=()=>{const E=E2(),mw=O.save.mixw||{};
  if(E&&E.day){const y=E.day()-1,w=M.WORDS().find(x=>mw[x]===y&&E.WORD[x]);if(w)return LEARNED_EN+' '+SEP+M.wordSay(w)+' '+SEP;}
  const e=(((O.save.alog||{})[M.dayKey(-1)]||{}).e)||[];
  for(let i=e.length-1;i>=0;i--){const x=e[i],g=Array.isArray(x)&&x[6]==='c'?storyGoal(String(x[1])):'';if(g)return LEARNED+g+'. '+SEP;}
  return '';};
M.dayStart=()=>{const sp=M.learned(),k=M.did(M.dayKey(-1));return sp?sp+TODAY(M.pos().c):k.length?'{{KID_NAME_NIKUD}}, אֶתְמוֹל '+two(k)+'. '+SEP+TODAY(M.pos().c):'';};
M.dayEnd=()=>{const k=M.did(O.today());return (k.length?'הַיּוֹם '+two(k)+'. '+SEP:'')+M.hint();};
const memList=()=>{const s=[];ORD.forEach((a,i)=>{s.push([a]);ORD.slice(i+1).forEach(b=>s.push([a,b]));});
  const G=window.GOALS,gl=G&&G.T?Object.keys(G.T).filter(k=>/^story-\d+$/.test(k)).map(k=>LEARNED+G.T[k]+'.'):[];
  return [...s.flatMap(k=>['{{KID_NAME_NIKUD}}, אֶתְמוֹל '+two(k)+'.','הַיּוֹם '+two(k)+'.']),...SCRIPT.map((_,i)=>TODAY(i+1)),LEARNED_EN,...gl];};
/* #423 one English word per scene: the next word of the English program (english2.js, the word themes in their order) that he
   has not met yet. It stays the scene's word (save.mixs = {i: the scene's index, w}) until the scene ends. Teaching it puts it into the English skill model
   (save.en2, box 0, due tomorrow); save.mixw = {word: the day the story taught it}. When such a word is due again (en2), it comes
   back in a later scene ("remember? ...") and its next day moves by en2's own intervals (INT by box), so it is spaced. */
const E2=()=>window.ENGLISH2;
M.WORDS=()=>E2()?E2().LEVELS[0].units.flatMap(u=>u.items).map(k=>k.slice(2)):[];
M.wordSay=w=>w+' זֶה '+E2().WORD[w].he+'.';
M.backSay=w=>'זוֹכֵר? '+M.wordSay(w);
M.word=()=>{const i=M.idx(M.pos()),E=E2(),sv=O.save;if(!E)return null;const k=sv.mixs;if(k&&k.i===i&&E.WORD[k.w])return k.w;
  const w=M.WORDS().find(x=>!E.seen(sv,'v:'+x))||null;if(w){sv.mixs={i,w};O.persist();}return w;};
M.lead=()=>{const sc=M.scene(),E=E2(),out=[sc.open];if(!E)return sc.open;const sv=O.save,d=E.day(),i=E.st(sv).i,mw=sv.mixw=sv.mixw||{};
  const w=M.word();if(w){if(!i['v:'+w])i['v:'+w]=[0,d+1];if(mw[w]==null)mw[w]=d;out.push(M.wordSay(w));}
  const back=Object.keys(mw).filter(x=>x!==w&&mw[x]<d&&i['v:'+x]&&i['v:'+x][1]<=d).sort((a,b)=>i['v:'+a][1]-i['v:'+b][1])[0];
  if(back){const r=i['v:'+back];r[1]=d+E.INT[Math.max(1,r[0]|0)];out.push(M.backSay(back));}
  O.persist();return out.join(' '+SEP);};
T.quest=()=>({e:'⛵',k:'⛵',a:HOME,z:M.dayEnd()});
T.addSay&&T.addSay(['⛵ '+HOME]);   /* the home screen's clip (#266) */
/* #996 the level map: a locked level ahead says why (no error feel: a friendly "waiting for us"), the goal at the top says where the story ends */
M.lockSay=c=>'הַשָּׁלָב הַבָּא: '+SCRIPT[c-1].n+'. הוּא נִפְתָּח כְּשֶׁמְּסַיְּמִים אֶת הַשָּׁלָב הַזֶּה!';
M.goalSay=()=>'בַּסּוֹף מַגִּיעִים אֶל: '+SCRIPT[NC-1].n+'!';
M.speakList=()=>[...SCRIPT.map(ch=>ch.n),...SCRIPT.slice(1,NC-1).map((_,i)=>M.lockSay(i+2)),M.goalSay(),/* #995 a played level's name, said when he replays it */...SCRIPT.flatMap(ch=>ch.sc.flatMap(x=>[x[0],x[1]])),...STAY,...SCRIPT.map((_,i)=>SAIL(i+1)),HOME,'⛵ '+HOME,...memList(),...M.WORDS().flatMap(w=>[M.wordSay(w),M.backSay(w)])];
window.STORYMIX=M;
})();
