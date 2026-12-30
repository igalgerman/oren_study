"""#4130: the three REAL approver REJECT comments that the owner had to override (PRs 4115, 3917, 3618; text copied from GitHub, the one-time code line included) are
replayed through severity.approver_decision and approver.approval_state: none of them may become an approval, each becomes the owner's card (rejected).
Run: python3 tools/runner/test_owner_only_reject.py"""
import os, sys, tempfile
from pathlib import Path
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-oo-"); os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.argv.append("--dry-run")
import severity as S, approver

REAL = {
    "4115": """השינוי הזה משנה את כללי האישור עצמם: הוא פותח דרך חדשה שבה סוכנים יכולים לשנות לבד את קובץ ההוראות הראשי, ושינוי כזה אני לא רשאי לאשר, ולכן הוא נשאר להחלטה שלך בלבד. הבדיקות עוברות והתוכן נראה זהיר, אבל אם תרצה בו - אתה צריך לאשר את המיזוג בעצמך.

CHECKS: acceptance=ok tests=ok blockers=ok
FINDING: 3 [security] @tools/runner/wording_gate.py:90 run() never reads registry.json despite its docstring ("only a registry kind 'wording' script"), and trusts the script's own --diff output as the description of what it will change; the real run is not checked against that diff.
VERDICT: PASS-NOTES
REJECT reason: the PR changes the approval rules (adds a path for agents to run CLAUDE.md-editing scripts that are owner-only today); the approver may never approve that, so it goes to the owner's own merge OK.
approver PR #4115 head 40cc6d6728c97be15c30454f962317c05b2bc7ac REJECT bb9f822fb659c3c2""",
    "3917": """לא אישרתי, כי השינוי מוסיף שליחה אוטומטית חדשה של הודעות לסלאק ומרחיב את רשימת השרשורים שמותר לענות בהם, וגם נותן לדוט להתחיל עבודה בשמך; החלטה כזו צריכה להיות שלך ולא של בודק אוטומטי. אם תאשר, דוט תוכל להתחיל עבודה בשמך רק כשתדליק את המתג הפרטי שלך, עם מכסה יומית, והתוצאה תחזור לאותו שרשור.

CHECKS: acceptance=ok tests=ok blockers=ok
FINDING: 3 [code] @tools/runner/watchdog.py:840 New outward trigger: the watchdog now calls dot_do.tick, which posts a result line to Slack (slack_io reply --as inspector). The outward-sends rule allows no new trigger, so it needs the owner's own merge OK.
FINDING: 3 [code] @tools/runner/slack_bridge.py:394 The reply allowlist guard is widened: threads of waiting DO workers may be answered after they drop out of the last 50 dot threads.
FINDING: 3 [security] @tools/runner/dot_do.py:193 The verified record is written before the start and kept when the start fails. Within that hour, `owner_task.py start --relay-switch` passes relay_ok for any allowed task without spending the cap or the quote. This is still open from the review.
VERDICT: PASS-NOTES tests and CI are green on this head and Acceptance is met; REJECT under the outward-sends rule (a new Slack post trigger and a widened reply allowlist) plus a new Dot owner-order power, so the owner decides
approver PR #3917 head e5647bb2b325ab57b350965772710073c68895a6 REJECT 1581c57fec049856""",
    "3618": """אני לא יכול לאשר את המיזוג הזה בעצמי, כי הוא מוסיף כלי שיוצר מפתח סודי באתר, ושינוי שנוגע במפתחות סודיים מאשר רק אתה.
מבחינת התוכן הכול תקין: אחרי המיזוג יופיע אצלך כרטיס משימה עם כלי שמפעילים בבדיקה בלבד קודם, יוצר את המפתח שחסר כדי שתשובות בקונסולה יישמרו, ואפשר לבטל אותו.

CHECKS: acceptance=ok tests=ok blockers=ok
Reason for REJECT: by rule the approver never approves a change that touches secrets/keys (the script sets the CONSOLE_ANSWER_KEY Pages secret); the merge stays with the owner's own merge OK for this head.
approver PR #3618 head 2a095e829ba3618123b2ea16aa6452b81e57cf85 REJECT b0d6f1a832f9d8a4""",
}
fails = []
def check(c, m):
    if not c: fails.append(m)

for n, body in REAL.items():
    m = approver.RE_APPROVE.search(body)
    check(m and m[3] == "REJECT", f"#{n}: the fixture is a REJECT comment")
    head, code = m[2], m[4]
    check(S.approver_decision(body)[0] == "reject", f"#{n}: approver_decision = reject (was approve for #3917 before #4130)")
    check(approver.approval_state(int(n), head, [{"body": body}], code) == "rejected", f"#{n}: approval_state = rejected = the owner's card, no merge")
    # the structured line is the main layer: the same comment with its free wording removed still stands (no `OWNER-ONLY: no`)
    bare = "\n".join(l for l in body.splitlines() if l.startswith(("CHECKS:", "approver PR")))
    check(S.approver_decision(bare)[0] == "reject", f"#{n}: without any free wording it still stands (fail-closed: no `OWNER-ONLY: no`)")
    # and the text net alone (a flag `no` pasted on) still catches the real words of #4115 / #3917 / #3618
    check(S.approver_decision(body + "\nOWNER-ONLY: no")[0] == "reject", f"#{n}: the text net catches the real wording even if the flag says no")

# #6316: the triggering excerpt quoted from the PR 6288 rejection.
registry_excerpt = "the owner-only registry entry are fine"
for phrase in (registry_excerpt, registry_excerpt.replace("owner-only", "owner only")):
    check(not S.owner_only_reject(phrase + "\nOWNER-ONLY: no"),
          f"#6288: {phrase!r} describes the registry entry")

for wording in ("this change is owner-only", "only the owner can decide"):
    check(S.owner_only_reject(f"{registry_excerpt}, but {wording}\nOWNER-ONLY: no"),
          f"#6316: {wording!r} still reserves the decision for the owner")

for flag_lines in ("OWNER-ONLY: yes", "", "OWNER-ONLY: no\nOWNER-ONLY: yes"):
    check(S.owner_only_reject(f"{registry_excerpt}\n{flag_lines}"),
          f"#6316: registry wording with flags {flag_lines!r} stays with the owner")

# #6387: "owner-only" that describes a script, file or entry is not a claim on the decision (the sentences of card 6bc736312203 / PR 6377).
for wording in ("The script is safe as read, it is owner-only, backup first, undo printed.",
                "The entry is `pending` and owner-only, but PR #6262 already put the change on main.",
                "The script itself is safe as read: owner-only, backup first.",
                "This script is owner-only and the file is marked owner only."):
    check(not S.owner_only_reject(wording + "\nOWNER-ONLY: no"), f"#6387: {wording!r} describes a script or entry")
    for flag_lines in ("OWNER-ONLY: yes", "", "OWNER-ONLY: no\nOWNER-ONLY: yes"):
        check(S.owner_only_reject(f"{wording}\n{flag_lines}"), f"#6387: {wording!r} with flags {flag_lines!r} stays with the owner")
for wording in ("Only the owner may approve this.", "This change is owner-only.", "That decision is owner-only.", "This is owner only.",
                "This is an owner-only decision.", "It touches an owner-only area.", "The decision is the owner's.",
                "This is the owner's call.", "So the owner decides."):
    check(S.owner_only_reject(wording + "\nOWNER-ONLY: no"), f"#6387: {wording!r} still reserves the decision for the owner")

if fails:
    print("FAIL test_owner_only_reject.py"); [print(" -", f) for f in fails]; sys.exit(1)
print("ok #4130 the three real overridden rejections stay rejections")
print("ok #6316 registry wording and owner-only flags")
print("ok #6387 owner-only as a description vs the owner's decision")
