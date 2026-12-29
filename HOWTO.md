# How to work (owner)

Open Claude in the factory checkout (on the server: `~/factory/a`) and type:

| I want to… | Type |
|---|---|
| add a new idea (Claude asks me questions first) | `/idea <a few words>` |
| report a bug | `/bug <what's wrong, where>` |
| add a clear task | `/task <the task>` |
| run the backlog now | `/go` |
| see what's going on | `/status` |
| take the last change off the site | `/undo` |

The inspector and executor role files live in the repo in `docs/roles/`.
New or formatted PC: `powershell -File tools\setup\setup.ps1 -Install` rebuilds the setup, see `docs/setup.md`.

At the end of a hard day, type `/retro` in the orchestrator or inspector window.

Each task opens its own window in herdr (`issue-<n>`). You can talk to it there.
When it's done, the change is tested, live on the site, and you get one line.

Once: put the Cloudflare token in `.env` (this folder). Never paste it in chat.
New main session: "read ORCHESTRATOR.md and continue".

## From the phone (also when the PC is off) — #306
Two Claude cloud sessions are always on. Their links are in the pinned issue **"Cloud desks: phone links"**.
- **Game inbox (cloud)** — write a new task, idea or bug (Hebrew is fine). It checks the backlog and opens the issue, then answers with its number.
- **Game ask (cloud)** — ask "what is running now and what needs me?". Read-only. It reads the issue and PR lists on GitHub (the live panel is on the PC).

How to open them: Claude app on the phone → **Code** → the session named *Game inbox (cloud)* / *Game ask (cloud)*. Or tap its link in the pinned issue (GitHub app).
If a session ended, the PC starts a new one by itself and the links in the pinned issue change.
Check once with the PC off (#1127): send the inbox a short Hebrew task from the phone and see a correct issue within 2 minutes. The desk line says `ok (checked Nh ago)` when its last PING is older than an hour.

בטלפון (גם כשהמחשב כבוי): באפליקציית Claude, בלשונית Code, פתח את "Game inbox (cloud)" כדי לכתוב משימה חדשה, או את "Game ask (cloud)" כדי לשאול מה קורה ומה מחכה לך. הקישורים נמצאים גם בנושא המוצמד "Cloud desks: phone links".

Short control session contexts (#923): to give a control session a fresh start, run `python tools/runner/recover.py refresh <role>` (orchestrator, inbox, inspector or executor). It refuses while the role is busy.

## Answering questions (#875)
Nothing pops up on the PC by itself any more: no browser page, no window, no sound. A question waits until you look. Three ways to answer:
- **The console** (the project in the Claude chat; type "שאלות"): the card 'מחכה לך'. The way for every question.
- **The panel**: a dialog on the PC that you open yourself. Not built yet (a later task of #3313).
- **The chat with the inspector**: tell it your answer in your own words; it records it with `qwin.py chat-answer` (only it can). A merge OK you give here counts too, also while the console is up; say it once for named tasks ("approve #61 and #62") before their cards come and the inspector records a standing approval (`chat-standing`): it ends after 7 days or when the task closes. A card that is already up, and a change of the guard, settings, permissions or who approves, still need your answer on the card.

## Console in the Claude chat (#885)
Project 'קונסולה' instructions (claude.ai): "זו הקונסולה שלי. בפתיחת כל שיחה, וכל פעם שאני כותב 'שאלות', הפעל את הכלי show_questions והצג את הכרטיס. אל תענה על שאלה במקומי, אל תנחש תשובה ואל תקרא ל-answer_question. כתוב עברית קצרה."
כרטיס 'מה קורה' (#888): כתוב 'מה קורה' והכלי show_status יציג לכל פרויקט מה פתוח, מה חסום, מה מחכה לך, PRs ירוקים/אדומים והפריסה האחרונה. כשכתוב 'ישן: אולי המחשב כבוי' הנתונים בני יותר מ-30 דקות (המחשב מעדכן כל 10 דקות). הכרטיס רק מראה, לא משנה כלום.
Secrets (Cloudflare Pages > sw-factory, the console's own site since #3730; the old game-site address only redirects, #3733): CONSOLE_OWNER_EMAIL, CONSOLE_MAIL_KEY (Resend API key), CONSOLE_SIGN_KEY (`openssl rand -hex 32`). Connector URL: https://sw-factory.pages.dev/mcp

Console notifications (#879): the console page (/console) has one button "הפעלת התראות על שאלות חדשות"; tap it once per device (it is never asked on page load). One push per new question, none for updates or answered ones. The icon badge shows the open count where the system supports it (iPhone home-screen app 16.4+, Windows PWA); Android shows only a dot or the notification. On iPhone the badge refreshes when the console is opened. Needs two secrets (Cloudflare Pages > oren-game): run `python tools/vapid_secrets.py --set` (#1586: token from the environment or the repo `.env`; backs up, never prints a key, never overwrites; undo `--undo`; it is the owner to-do item "console push keys").

Cloud log key (#1567): claude.ai/code > Settings > Environments > the runner environment > Network secrets > add `LOG_READ_KEY` (read-only), host `oren-game.pages.dev`, header `x-admin-key`.

## System health card (#1068)
כרטיס בריאות המערכת (#1068): בקונסולה יש כרטיס שמראה במשפט קצר 'הכל תקין' או 'יש בעיות', כמה בדיקות תקינות, ולכל בעיה אדומה אם המערכת מתקנת אותה, אם נפתחה משימה, או אם צריך אותך. כשכתוב 'ישן: אולי המחשב כבוי' הנתונים בני יותר מ-30 דקות והמחשב כנראה כבוי. הכרטיס רק מראה ולא משנה כלום. אין שום צעד בשבילך: בלי הגדרות, בלי סודות ובלי לחיצות. פירוט: FLOW.md, פרק System health.

## Game health page (#1069)
דף "בריאות המשחק" (`/api/log/health`, נפתח עם מפתח ההורה, בטלפון או במחשב) מתעדכן כל שעה, עם סיכום שבועי ביום ראשון: מילה גדולה אחת, "הכל תקין" או "יש בעיות", ומתחתיה מה אדום ומה נעשה בנידון. כשכתוב "ישן: אולי המחשב כבוי" הנתונים בני יותר מ-48 שעות (המחשב מעדכן אותם). אין כאן שום פעולה שלך; הדף רק מראה.

## Console: home, control (#880, #3403)
מסך הבית של הקונסולה (/console, #3403): בראש משפט אחד ("3 דברים מחכים לך" או "הכול בסדר") וכפתור גלגל שיניים לבקרה. מתחתיו שישה ריבועים, שניים בשורה, כל אחד עם סמל, מספר גדול, שם ושורה קצרה אחת: מחכה לך, עובדים עכשיו, אפשר להתחיל, הסתיימו היום, בריאות, תקציב שבועי. אותם ריבועים, באותו סדר ובאותם מספרים, כמו בפאנל במחשב (תמונת מצב אחת, #3397). ב"?" הקטן של כל ריבוע (בטלפון נוגעים, במחשב מעבירים עכבר) כתוב משפט אחד: למה המספר הוא כזה, ובן כמה הוא. ריבוע אפור עם "אין נתונים מאז ..." אומר שהנתון לא ידוע, לא "אפס". נוגעים בריבוע ונפתח המסך שלו: מחכה לך (השאלות, ובתחתיתן הרשימה "נענו"), עובדים עכשיו ואפשר להתחיל (רשימות פשוטות), הסתיימו היום (העדכונים), בריאות ותקציב שבועי (הדוח השבועי). פס "עובדים ב-24 השעות האחרונות" פותח את היומן. כפתור "חזרה" (או כפתור החזרה של הטלפון) מחזיר לבית, והכתובת זוכרת את המסך. קישור לכרטיס אחד ממשיך לפתוח בדיוק אותו כרטיס. אין שורת לשוניות: הלשוניות "עכשיו" ו"משימות" נמחקו. הבקרה נמצאת מאחורי הגלגל: קצב מהיר / רגיל / חיסכון, לעצור ולהמשיך, וביטול השינוי האחרון באתר (שתי לחיצות). אין כפתור פרסום. הפקודה נכנסת לתור באתר (מפתח התשובות בלבד) והמחשב שולף אותה בתוך דקה; שום דבר לא מתחבר אל המחשב. הנתונים מתעדכנים מהמחשב לפחות כל 10 דקות; כשכתוב "ישן: אולי המחשב כבוי" הם בני יותר מחצי שעה. כל הטקסט בעברית, מימין לשמאל, וערכת סמלים אחת קטנה (SVG בתוך הדף, עד 16 סמלים, לכל אחד מילה) שהפאנל במחשב יכול לקחת כמו שהיא. הקבצים dashboard.cmd ו-dashboard_ai.cmd הוסרו.
עמוד שבועי אחד (#1084): בקונסולה יש מסך "דוח שבועי" (נפתח מהריבועים בריאות ותקציב שבועי) עם ארבעה חלקים קצרים: בריאות המערכת, בריאות המשחק, קישור לדוח המשחק (הוא נפתח רק עם המפתח שלך), ומה תוקן לבד ב-7 הימים האחרונים. העמוד פרטי (נפתח רק עם מפתח הקריאה של הקונסולה), לא מכיל מספרים מהמשחק של הילד, ולא דורש ממך שום פעולה.
