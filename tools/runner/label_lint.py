"""#4855 (#4788 step 4): start-time model label lint (docs/agents/models.md). A factory or console issue labelled model:opus with no owner order and
no Opus row of the table in its title (locks, merges, governor, concurrency, security, privacy, save/sync, nikud, audit, tricky bug, kid UI)
starts on the table's model for factory/console work: Sonnet medium. The owner's order always wins; Fable is never touched; a failed run still
climbs the ladder (#716) and rule 31 still lifts to Opus after 2 Sonnet failures. Pure."""
import re

AREAS = ("area:factory", "area:console")
OWNER = ("owner-order", "owner-worker", "owner-now", "owner-reported", "owner", "creator:owner", "keep-owner")
RISK = re.compile(r"\b(lock|merg|governor|concurren|race|parallel|security|secret|privacy|private|family|save|sync|nikud|pronunciation|"
                  r"retro|audit|design note|tricky|timing|cross-device|kid|approver|gate|money|credit|delete)", re.I)
TABLE = ("sonnet", "medium")      # models.md: "Owner-console and factory screens (area:console, area:factory)"

def start_pick(labels, title=""):
    """-> (model, effort, why) when the lint moves the start to the table's model, else None."""
    l = set(labels or ())
    if "model:opus" not in l or "model:fable" in l or not l & set(AREAS) or l & set(OWNER): return None
    m = RISK.search(title or "")
    if m: return None
    return TABLE[0], TABLE[1], "label lint #4788: factory/console model:opus with no owner order and no Opus row in the title -> the models.md table (Sonnet medium)"
