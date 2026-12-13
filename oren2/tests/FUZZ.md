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
The failure prints the line to copy, for example `FUZZ FAIL seed=42 step 63: uncaught error: ...` and then:

    node oren2/tests/fuzz.js --seed 42 --steps 63 --variant phone

(only in CI or a cloud session, never on the owner's PC: rule #284). `FUZZ_VERBOSE=1` prints every action. Other options: `--seconds N` (cap), `--stuck N`
(seconds of a still screen that count as stuck), `--url file://...` (another build).
