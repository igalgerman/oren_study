# #2671: the worker prompt (first run, local and cloud, and fix rounds) tells the worker: before the push list every Acceptance point with its proof;
# a point with no proof is not done.
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import sys; sys.argv.append("--dry-run")
import runner as r

assert r.PROOF_LINE and "efore the push" in r.PROOF_LINE and "a point with no proof is not done" in r.PROOF_LINE
prompts = {"cloud first run": r.remote_worker_prompt(7, "pack"), "local first run": r.worker_prompt(7, "pack"),
           "local fix round": r.worker_prompt(7, "pack", review_text="VERDICT: FIX x"), "cloud fix round": r.remote_fix_prompt(7, "VERDICT: FIX x")}
missing = [k for k, p in prompts.items() if r.PROOF_LINE not in p]
assert not missing, f"PROOF_LINE missing in: {missing}"
print("ok #2671 proof line in", len(prompts), "prompts")
