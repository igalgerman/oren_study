# The game on the owner's server

`front.js` serves the game from this server and keeps it working when Cloudflare does not answer. `setup.py` installs it, opens the public address and closes it again.
Saves are not moved: Cloudflare's database stays the source of truth and the server holds a full copy. The old address keeps working with the same saves, and that is the way back.

No root, no sudo, no key, no Cloudflare token, no merge and no deploy are needed. Both programs run in a sandbox (bubblewrap) that cannot see the factory's home folder, keys or processes.

## Steps for the session on the server

Put `front.js` and `setup.py` in one new folder outside the repo checkout, and check them against the sha256 sums that came with them. Then, as the factory's ordinary user:

1. `python3 setup.py check`, then `python3 setup.py install`. Nothing becomes public and nothing changes for the family: the server now holds a full copy of the save, renewed every six hours. Cloudflare may be out at that moment: the copies fill themselves within about two minutes after it is back. **Without a public address the work ends here**, and `python3 setup.py verify` checks the copy at any time.

Only when the owner wants the game itself on a public address of this server:

2. `python3 setup.py login`. A line `OWNER https://login.tailscale.com/...` (exit code 3) goes to the owner: he opens it, signs in to a free personal account and presses connect. Run it again: a second `OWNER` line asks him to allow a public address. Run it once more until it says OK. Never sign in or press for him.
3. After 02:05: `python3 setup.py verify`. Every line must be OK. Then `python3 setup.py open`. It compares again, opens the address, checks it from outside and prints `OPEN https://...`. It can take ten minutes the first time.
4. Report the output of 3 as it is, with the `PLAY` line. The family gets the new address only after today's play on the old address has gone up: open the game once at the old address on the child's device, online, after 02:00, then `verify` again and look at `PLAY`.

## The family devices switch (#6257)

Before the switch is turned on, this server is connected like any family device: `python3 setup.py pair` (asks for the family code; only the connection is kept, in `data/save/fam.key`, readable by this user only). The server copy then goes on getting the save with the switch on. **Put the new `front.js` in place first** (`python3 setup.py install`): an older running copy does not name itself, so the switch script cannot see it and does not refuse for it. With the new one, the script refuses while the running copy is not connected. Pages from before the device names are noted by browser type only: of two identical devices, connecting one drops the note of the other until that one uploads again, so connect each device on your own list. With the switch on, `verify` and `open` stop (they read Cloudflare without a connection): run them before, or with the switch off.

Any `STOP` line: change nothing by hand, report the line. The game stays on Cloudflare as before.

Way back, one command: `python3 setup.py close`. Leave the services running so that anything saved here still goes up. `remove` deletes the programs and keeps the copies of the saves.

## Good to know

- Data: `~/oren-game/data` (page, voice, `save/now.json`, earlier versions in `save/hist`). It holds the child's play: never into the repo, a log or a message.
- Health, on the server only: `curl -s http://localhost:8790/healthz` (`wait` = a save here is ahead of Cloudflare, `log` = play log batches that wait).
- The sign-in of the server at Tailscale ends after about 180 days unless the owner switches off key expiry for this machine. `open` prints the date.
- Not on this address: the owner console, the connector, the drop box, the play log reports. They stay on Cloudflare.
- Tests: `node tools/gamefront/test_front.js` (the real worker as "Cloudflare", five kinds of outage) and `python3 tools/gamefront/test_setup.py` (real sandbox, ordinary user).
