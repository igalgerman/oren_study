"""Shared fake `gh` for the owner_q tests (test_owner_q.py, test_owner_round_hold.py)."""
import json, time
class FakeGH:
    """A fake `gh` with one repo: issues + comments in memory."""
    def __init__(self): self.issues, self.calls, self.fail = {}, [], False
    def __call__(self, *a, **kw):
        self.calls.append(a)
        if self.fail: return 1, "network"
        if a[:2] == ("issue", "list"):
            return 0, json.dumps([{"number": n, "title": i["title"]} for n, i in self.issues.items()])
            # fake only, files nothing real (creator: n/a)
        if a[:2] == ("issue", "create"):
            n = 900 + len(self.issues); self.issues[n] = {"title": a[a.index("--title") + 1], "comments": [], "args": a}
            return 0, f"https://github.com/x/y/issues/{n}\n"
        if a[:2] == ("issue", "pin"): self.issues[int(a[2])]["pinned"] = True; return 0, ""
        if a[:2] == ("issue", "view"):
            return 0, json.dumps({"comments": self.issues[int(a[2])]["comments"]})
        if a[:2] == ("api", "graphql"):            # #800: owner_q.comments = GraphQL pages of self.page comments
            n = int(next(x for x in a if x.startswith("n=")).split("=")[1]); cur = next((x[2:] for x in a if x.startswith("c=")), "")
            cs = self.issues[n]["comments"]; i = int(cur or 0); j = i + getattr(self, "page", 100)
            return 0, json.dumps({"data": {"repository": {"issue": {"comments": {"pageInfo": {"hasNextPage": j < len(cs), "endCursor": str(j)}, "nodes": cs[i:j]}}}}})
        if a[:2] == ("issue", "comment"):
            cs = self.issues[int(a[2])]["comments"]
            cs.append({"body": a[a.index("--body") + 1], "url": f"https://github.com/x/y/issues/{a[2]}#c{len(cs)}", "reactionGroups": [],
                       "createdAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time()))})      # as on GitHub (#6060: the time of an answer)
            return 0, cs[-1]["url"] + "\n"
        return 0, ""
