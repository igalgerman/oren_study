# Random-tap fuzz test (#3601)

`tests/fuzz.js` sends random taps, swipes, keys and screen rotation to a real build of the game. **Same seed = same run.**
It fails and prints the seed on: an uncaught page error, a console error, a page crash, or a screen that does not change for 20 s
(25+ actions) while the actions keep coming. Its output holds only the seed, step numbers and element tags/ids: no texts, no play data, no names.
No network leaves the run (every outside request is blocked); the play log is never reached.

## In CI
- Every tests run has the suite `fuzz` (`tests/fuzz.test.js`): one short run with the fixed seed 5 (150 steps, ~10 s) plus the checks that the runner
  fails on a build with an injected error / console error / frozen screen / page crash.
- Manual run, other seed and time: GitHub Actions, workflow **fuzz**, "Run workflow": seed, minutes, desktop or phone.

## Replay a failure
The failure prints `FUZZ FAIL seed=42 step 63: ...` and then the full replay line (seed, the failing step, `--seconds`, variant, `--stuck`, `--url` if used):

    python3 oren2/build_talents.py                      # build first
    node -e "require('./oren2/tests/lib.js')"           # writes tests/.tmp/t.html (the page the runner opens)
    node oren2/tests/fuzz.js --seed 42 --steps 63 --seconds 100000 --variant phone --stuck 20

(only in CI or a cloud session, never on the owner's PC: rule #284). `FUZZ_VERBOSE=1` prints every action. Failure texts keep ASCII only (other characters print as `?`).
`--seconds N` is the time cap, `--stuck N` the seconds of a still screen that count as stuck, `--url file://...` another build.
The phone variant uses real touch input (taps and swipes); a stuck-screen failure depends on the clock, so replay it on a quiet machine.
