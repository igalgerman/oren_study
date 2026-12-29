"""#5451: mirror arming checks shared files against GAME main."""
import json

import mirror

REPO = "example/game"
calls = []


def arm(main_file):
    calls.clear()

    def github(cmd):
        calls.append(cmd)
        if cmd[:3] == ["gh", "pr", "view"]:
            return 0, json.dumps({"files": [{"path": "tools/shared.py"}],
                                  "statusCheckRollup": [{"name": "tests", "startedAt": "2030-01-01T12:00:00Z"}]})
        if cmd[1] == "api":
            assert cmd[2].startswith(f"repos/{REPO}/commits"), cmd
            return 0, json.dumps(["commit"] if "?" in cmd[2] else [main_file])
        assert cmd[:3] == ["gh", "pr", "merge"] and "--auto" in cmd and REPO in cmd, cmd
        return 0, ""

    return mirror.arm_auto_merge(7, github, REPO)


assert "refused" in arm("tools/shared.py") and not any(c[2] == "merge" for c in calls), calls
assert arm("tools/other.py") == "" and sum(c[2] == "merge" for c in calls) == 1, calls
print("OK test_mirror_stale_ci")
