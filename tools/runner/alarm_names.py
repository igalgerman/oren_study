"""#4081 the Hebrew name of an agent alarm. The owner sees these names on the panel (hover of the health block); the journal keys them as `RULE|subject` in English.
`name_he(key)` -> a short Hebrew name; a rule with no entry reads 'התראה של סוכן' (never the English key). The subject is kept only when it is a plain number (#n).
Test: tools/runner/test_alarm_names.py (every rule the code raises has an entry)."""
import re

RULE_HE = {
    "VOICE-HEALTH": "הקלטות קול ממתינות לטיפול",
    "CF-DAILY-USAGE": "מכסת קלאודפלייר היומית כמעט נגמרה",
    "ACTIONS-DOWN": "בעיה בבדיקות של GitHub", "ARCHIVE-FAILED": "ארכוב נכשל", "AUTO-MERGE-DISARM": "מיזוג אוטומטי לא בוטל",
    "BACKLOG-UPKEEP-IDLE": "ניקוי הרשימה לא רץ", "CANARY": "בדיקת המסלול נכשלה", "CONSOLE-TASK": "משימה מהקונסולה בלי מספר", "CONSOLE-CARD-REFUSED": "הקונסולה דחתה כרטיס", "CONTROL": "חלון בקרה בבעיה",
    "CONTROL-MISMATCH": "חלון בקרה לא תואם", "CONTROL-START-FAILED": "חלון בקרה לא עולה", "CREDIT-CAP": "תקרת הקרדיט", "CREDIT-LOW": "הקרדיט כמעט לא בשימוש", "CREDIT-STOP": "עצירה בגלל קרדיט",
    "D1-METER-UNKNOWN": "מונה מסד הנתונים לא ידוע", "D1-ROWS-READ": "קריאות רבות ממסד הנתונים", "D1-ROWS-WRITTEN": "כתיבות רבות למסד הנתונים", "D1-SIZE": "מסד הנתונים של המשחק כמעט מלא", "D1-MOVE": "העברת קטעי הקול נעצרה", "EXPRESS": "משימות דחופות", "GAP-CHECK": "פער במגבלת העובדים",
    "GH-CACHE-RECOVERED": "מטמון GitHub חזר", "GOAL": "יעד שלא התקדם", "GOV-WORKERS-OFF": "המגבלה עצרה את העובדים", "GOVERNOR-AGENT-SILENT": "סוכן המגבלה שותק",
    "GOVERNOR-OVER-ALLOWED": "יותר עובדים ממה שמותר", "HANDOFF": "העברת תפקיד", "HEALTH": "בדיקת בריאות", "HEALTH-DAILY": "בדיקת בריאות יומית",
    "HEALTH-WEEKLY": "בדיקת בריאות שבועית", "IDLE": "עובדים לא עסוקים", "IDLE-FREE": "נתיב פנוי בלי עבודה", "INSPECTOR": "המפקח", "INTAKE-IDLE": "קבלת הבקשות לא פעילה",
    "LANES-COUNT": "מספר הנתיבים לא תואם", "LIVE-BUILD": "הגרסה החיה", "LOCK": "נעילת מיזוג", "LOOP-SLOW": "הסבב איטי", "MAIN-IDLE": "הענף הראשי עומד", "OVERLOAD": "השרת עמוס מדי",
    "MERGE-ACTIONS": "מיזוג בבדיקות", "MERGE-GAP": "אישור שלא מוזג", "MIRROR": "שיקוף המשחק", "MIRROR-PAUSED": "שיקוף המשחק נעצר", "MISSION": "משימת בעלים", "NET": "בעיית רשת",
    "NIGHTLY-CI": "בדיקות הלילה", "OVERLAP": "שני חלונות על אותו תפקיד", "OWNER-ANSWER": "תשובת בעלים", "OWNER-CARD-NOT-PUSHED": "כרטיס לבעלים לא נשלח",
    "OWNER-CARD-UNSEEN": "כרטיס לבעלים לא נראה", "OWNER-Q-NO-RECORD": "שאלה בלי רשומת תשובה", "OWNER-Q-NON-DECISION": "תשובה שאינה החלטה",
    "OWNER-Q-STATE-UNREADABLE": "מצב השאלות לא נקרא", "OWNER-RUN-PENDING": "סקריפט בעלים מחכה", "OWNER-WORKER-": "עובד של הבעלים", "OWNER-WORKER-BURN": "עובד של הבעלים שורף שימוש",
    "PARKED": "משימה בהמתנה", "PLAY-JOBS-OFF": "משימות יומן המשחק כבויות", "SAVES-COPY": "גיבוי שמירות המשפחה נכשל או חסר", "POOL-WAIT": "המתנה למחשבי הענן", "RESTARTED": "הפעלה מחדש", "REVIEW-GAP": "סקירה שלא התחילה", "REVIEW-TRIAL": "ניסוי הסקירה הזולה נכבה", "REVIEWER-EVAL": "מבחן סוקר הקוד ירד", "ROLE-SILENT": "תפקיד שותק",
    "BACKUP": "הגיבוי היומי לא הצליח", "PLACEMENT": "לא ברור איזה מחשב מחזיק בתפקיד", "SCRIPT-GATE-CARD": "סקריפט מחכה לאישור", "SERVER-DOWN": "השרת הפסיק לדווח", "SERVER-LOGIN": "פג תוקף ההתחברות בשרת", "SERVER-UP": "השרת חזר לדווח", "SHOWSTOPPER": "תקלה שעוצרת הכול", "SLOW-THING": "פעולה איטית", "STARVE": "אין עבודה שמתחילה", "STEP-ABANDON": "שלב הופסק",
    "STUCK": "חלון תקוע", "TEMP-OVERRIDE": "מתג זמני לא הוחזר", "STUCK-LIST": "רשימת משימות תקועות", "SYNC": "סנכרון הענף הראשי", "THREE-REPOS-STALLED": "מעבר שלושת המאגרים תקוע",
    "TICK": "סבב איטי", "GROOM-FAILED": "המנקה נכשל או לא רץ", "TILE-STALE": "נתון ישן בלוח", "USAGE-": "שימוש", "USAGE-ENTITY": "שימוש גבוה של תפקיד",
    "USAGE-HOOKS": "קריאת השימוש", "USAGE-IDLE": "שימוש נמוך", "USAGE-LANES-SHORT": "פחות עובדים מהנדרש", "GOV-UNFIXED-LANES-SHORT": "פחות עובדים מהנדרש", "USAGE-OVERUSE": "שימוש מעל הקצב", "USAGE-READ-STUCK": "קריאת השימוש תקועה", "USAGE_REVIEW": "סקירת שימוש",
    "USE-IT-IDLE": "מכסה לא מנוצלת", "WAITING": "חלון מחכה לבעלים", "WAITING-FIX": "תיקון מחכה", "WAITING-REVIEW": "סקירה מחכה", "WEEK-FILL": "מילוי השבוע",
    "API-CREDIT": "קרדיט ה-API", "GRAPHQL-CALLS": "קריאות GraphQL", "STARTUP-OVER-CAP": "קובץ הפתיחה גדול מדי", "CONTEXT-OVER": "ההקשר מלא", "PANEL-VIEW-OLD": "תצוגת הלוח ישנה",
    "TOOL-BEHIND": "כלי מפגר אחרי הגרסה החדשה", "TOOL-UNREADABLE": "גרסת כלי לא נקראת", "TOOL-UPDATE-FAILED": "עדכון כלי נכשל", "TOOL-UPDATE-IDLE": "בדיקת עדכוני הכלים לא רצה", "HERDR-NOT-UPDATED": "כלי החלונות לא עודכן",
    "OWNER-Q-CARD-INCOMPLETE": "כרטיס שאלה חסר חלקים",
    "PHONE-PUSH": "הודעה לטלפון לא נשלחה",
    "OWNER-ASKS-HIGH": "יותר מדי פניות לבעלים היום",
    "WAITS-NO-CARD": "מחכה לבעלים בלי כרטיס", "ALL-PICKS-REFUSED": "כל המשימות שנבחרו נדחו חצי שעה", "POLLER-NAMES": "אין שם פנוי למפעיל נתיבי הענן", "ZERO-LANES": "אין אף עובד כשיש עבודה",
    "STUCK-ITEM": "פריט תקוע (הפעולות האוטומטיות לא עזרו)", "BOARD-MISMATCH": "הלוח לא תואם למקור", "BLOCKED-SHARE": "יותר מדי משימות חסומות",
    "SITE-GRADES": "ציוני המודלים לא התעדכנו שבועיים",
    "FIX-NOT-FRESH": "סבב תיקון בלי סשן חדש",
    "HEAD-READ": "הענף של בקשת מיזוג לא נקרא",
    "CREATOR-SCORE": "ציון יוצרי המשימות היומי", "HYGIENE": "ניקוי משימות: מפת העולם ישנה, מכסת משימות חדשות, סיכום יומי חסר או המנקה האוטומטי", "GROOM-IDLE": "המנקה האוטומטי לא רץ יממה", "GROOM-QUEUE": "משימה בתור הניקוי לא נבדקה יממה", "GROOM-PENDING": "הצעת ניקוי חיכתה לבודק יותר מ־8 שעות", "GROOM-REOPENED": "יותר מאחת מעשר סגירות של המנקה נפתחו מחדש", "GROOM-PROTECTED": "המנקה נגע במשימה מוגנת", "GROOM-LADDER": "המנקה הוגבל אוטומטית", "TASK-TRIGGER-MISSED": "משימה אוטומטית לא נשלחה", "P0-NO-WORKER": "משימה דחופה בלי עובד שעתיים", "TASK-TRIGGER-PASS-FAILED": "בדיקת המשימות האוטומטיות לא רצה שעתיים", "REPORT-UNREAD": "דוח שלא נקרא", "REPORT-MISSING": "דוח חסר", "LANE-CAP-OLD": "מגבלת נתיבים ישנה",
}
GENERIC = "התראה של סוכן"

def name_he(key):
    """The alarm incident key `RULE|subject` (or a bare rule) -> the Hebrew name, plus ' #n' when the subject is a plain issue number."""
    rule, bar, subject = str(key or "").partition("|")
    r = rule.strip().upper()
    if not bar and r not in RULE_HE:      # #5068: the journal stores the key as `RULE-subject` (journal_events._key): the longest rule it starts with
        k = next((k for k in sorted(RULE_HE, key=len, reverse=True) if not k.endswith("-") and r.startswith(k + "-")), None)
        if k: r, subject = k, rule.strip()[len(k) + 1:]
    base = RULE_HE.get(r) or next((v for k, v in sorted(RULE_HE.items(), key=lambda kv: -len(kv[0])) if k.endswith("-") and r.startswith(k)), GENERIC)
    m = re.fullmatch(r"#?(\d{1,7})", subject.strip())
    return f"{base} #{m.group(1)}" if m else base
