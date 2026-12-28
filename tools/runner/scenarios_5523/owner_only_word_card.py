# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6387 (28 Dec, PR 6377, card 6bc736312203): the approver rejected an owner-script PR with OWNER-ONLY: no and called the script owner-only: an owner card was
    made. The word describes the script, so the reject goes back to the worker."""
    global R
    import merge_ok as M
    K, H, posted = "cafe" + "0" * 12, "a" * 40, []
    body = ("The registry entry is wrong.\nOWNER-ONLY: no\nCHECKS: acceptance=no tests=ok blockers=ok\n"
            "The entry is `pending` and owner-only. The script is safe as read: owner-only, backup first.\n"
            f"approver PR #6377 head {H} REJECT {K}")
    R._approver_code, R._trusted = lambda *a: K, lambda c: True
    M.pr_field = lambda pr, field: {"comments": [{"body": body, "author": {"login": "igalgerman"}}]}
    assert M.reject_to_fix(6377, H, [5494], post=lambda text: posted.append(text) or 0) and len(posted) == 1, posted
