"""#5725: the shapes of the data that many tool files share, declared once: a task and a pull request as `gh --json` gives them, the GitHub cache
(.runs/gh_cache.json), the governor's decision (.runs/governor.json) and its rules (.runs/gov_rules.json), a pick handed to the cloud poller.

They are plain dicts at run time. A file joins the type check (tools/test_type_check.py, CI) with
    from typing import TYPE_CHECKING
    if TYPE_CHECKING:
        from shapes import Task
and there only the functions with type hints are checked. The import never runs, so a hot reload cannot meet an old copy of this file.
A new key of one of these dicts is added here first. Every key may be missing (a read asks only for the fields it needs)."""
from __future__ import annotations
from typing import Any, TypedDict


class Label(TypedDict, total=False):
    name: str


class Comment(TypedDict, total=False):
    body: str
    createdAt: str
    updatedAt: str
    url: str
    author: dict[str, Any] | None
    reactionGroups: list[dict[str, Any]]


class Check(TypedDict, total=False):
    """One entry of a PR's statusCheckRollup. The cache holds one entry without a name (the state of all checks); a real read holds one per check."""
    name: str
    context: str
    state: str | None
    status: str | None
    conclusion: str | None


class _Item(TypedDict, total=False):
    number: int
    title: str
    body: str
    url: str
    state: str
    createdAt: str
    updatedAt: str
    closedAt: str | None
    labels: list[Label]
    comments: list[Comment]
    comments_cut: bool      # cache only: older comments are not cached


class Task(_Item, total=False):
    """A GitHub issue of the backlog."""
    author: dict[str, Any] | None


class PullRequest(_Item, total=False):
    headRefName: str
    headRefOid: str
    baseRefName: str
    isDraft: bool
    mergedAt: str | None
    mergeable: str | None
    mergeStateStatus: str | None
    autoMergeRequest: dict[str, Any] | None
    closingIssuesReferences: list[dict[str, Any]]
    commits: list[dict[str, Any]]
    files: list[dict[str, Any]]
    files_cut: bool                     # cache only: more files than cached
    statusCheckRollup: list[Check]
    repo: str                           # conflicts.py: the GAME repo of a GAME PR, missing for INFRA
    issue: int | None                   # conflicts.py: the issue the PR lookup found
    unread: str                         # conflicts.py: why the lookup could not tell


class Pick(TypedDict, total=False):
    """A task handed to the cloud poller (.runs/lanes/<n>.json). Its labels are plain names, not Label dicts."""
    number: int
    title: str
    createdAt: str
    labels: list[str]


class Deploy(TypedDict):
    oid: str
    title: str
    ctx: dict[str, dict[str, str]]      # commit status context -> {state, description, url, at}


class RepoCache(TypedDict, total=False):
    """The cached part of one repo."""
    open: list[Task]
    open_complete: bool
    closed: list[Task]
    closed_total: int
    prs: list[PullRequest]
    open_prs: int
    prs_complete: bool
    lanes: dict[str, str]               # the <n> of a lane/<n> branch -> date of its last commit
    lanes_complete: bool


class GhCache(RepoCache, total=False):
    """The whole cache: INFRA at the top level, the GAME repo's PRs and lanes under `game`."""
    ts: float
    closed_history: list[Task]         # fresh closed issues for T3
    closed_covered_from: float         # update-time boundary, or 0 for an exhausted list
    game: RepoCache
    deploys: dict[str, list[Deploy]]    # repo -> its last main commits
    deploy_runs: dict[str, list[dict[str, Any]]]
    rate: dict[str, list[int]]          # graphql / core -> [remaining, limit]
    rate_owner: dict[str, list[int]]


class Rates(TypedDict, total=False):
    """The measured burn (forecast.rates), week-% per hour."""
    at: float
    total_h: float
    base_h: float           # everything without lanes; of the owner's own use at most a normal day (owner_h)
    owner_h: float          # the part of base_h that is the owner's own use, scaled with it
    lane_h: float
    cost: float             # per busy lane-hour
    busy: float
    by_cause: dict[str, float]
    hours: float
    points: float
    source: str
    base_scale: float
    cost_scale: float


class BudgetZero(TypedDict, total=False):
    until: float
    forecast: float
    target: float
    enough: bool
    text: str
    at: float
    share: float
    since: float


class GovernorState(TypedDict, total=False):
    """The governor's decision. Times are epoch seconds, week figures are percent."""
    lanes: int
    stop: bool
    why: str
    rule: str
    mode: str
    at: float
    now: float
    # the usage reading
    pct: float | None
    reset: float | None
    projected: float | None
    week_pct: float | None
    week_reset: float | None
    week_reset_seen: float | None
    week_projected: float | None
    week_slope: str | None
    slope_projected: float | None
    stale_since: float | None
    stale_why: str
    # the lane plan
    hours: float
    budget_h: float
    p: float | None         # budget pressure: need / (b x n_hi)
    shift: int
    need: float
    n_hi: float
    n_hi_week: float       # n_hi without the 5h cap (#6455)
    n_lo: int
    n_week: float
    reserve: float
    c: float                # the week-% cap the need is computed against
    ready: int | None
    b: float                # week-% per busy lane-hour
    b0: float               # base burn, week-% per hour without lanes
    k: float                # 5h-% per week-%
    fit: bool
    target: float
    burn_b: float | None
    limit_hit: bool
    no_reading: bool
    hard: bool
    end_free: bool
    # what the later steps add
    formula_lanes: int
    lane_rule: str
    rates: Rates
    owner_kept: float
    cost: dict[str, Any]
    auto: dict[str, Any]
    plan_target: float
    plan_need: float | None
    plan_reserve: float
    ci_gate: dict[str, Any]
    pace: dict[str, Any]
    pace_brake: bool
    pace_far: bool
    override: dict[str, Any]
    cap_note: str
    gov_rules: str
    pause_until: float
    budget_zero: BudgetZero | None      # runner.governor_now (not checked) returns a short form with a plain True here: only test it for truth there
    budget_proposal_zero: BudgetZero
    budget_zero_capped: float
    lane_changed_at: float
    lane_hold_until: float
    lane_order: dict[str, Any]
    owner_lanes: int
    run_cap: int
    token_mult: float
    credit: Any
    credit_line: str
    credit_pace: str
    credit_lanes: int
    provider: bool
    # the panel's texts
    eff: Any
    wasted: Any
    line: str
    text: str


class GovernorRule(TypedDict, total=False):
    id: int
    kind: str
    lanes: int
    start: float
    end: float
    reason: str
    by: str
    quote: str


class GovernorRules(TypedDict):
    rules: list[GovernorRule]
    params: dict[str, dict[str, Any]]   # name -> {value, start, end, reason, by}
    vetoes: dict[str, float]            # kind or name -> until when the governor may not set it again
    next: int
