#!/usr/bin/env python3
"""#5766 Renders the six produced feedback sounds of the game into cf/public/sfx/*.mp3, and (#5767) its music loops and background sounds. Our own work: every sound is modelled here (struck wooden bars, bells,
a soft brass section, warm pads, birds, water, wind, a room), no recording or sample of anybody is used (cf/public/sfx/LICENSE.md). The results are committed; run this only to change a sound.
Needs numpy and ffmpeg.  Usage: python3 oren2/cf/tools/make_sfx.py [out-folder] [name ...]   (no names = all)"""
# When changing a saved sound, bump the PAGE cache version in cf/public/sw.js so installed devices refresh it.
import pathlib, subprocess, sys
import numpy as np
SR = 44100
OUT = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parent.parent / 'public' / 'sfx'
rng = np.random.default_rng(5766)
hz = lambda n: 440 * 2 ** ((n - 69) / 12)

def band(x, lo, hi):
    """keep lo..hi Hz with soft edges"""
    f = np.fft.rfftfreq(len(x), 1 / SR); X = np.fft.rfft(x)
    return np.fft.irfft(X / (1 + (f / hi) ** 4) * (1 - 1 / (1 + (f / max(lo, 1)) ** 4)), len(x))
def struck(note, secs, modes, knock, tone=1.0):
    """a struck body: each mode (ratio, level, ring seconds) rings down on its own, plus the short knock of the mallet"""
    t = np.arange(int(secs * SR)) / SR; f = hz(note); y = np.zeros_like(t)
    for r, a, d in modes:
        if f * r < 16000: y += a * tone ** (r > 1) * np.sin(2 * np.pi * f * r * t + rng.uniform(0, .4)) * np.exp(-t / (d * (523 / f) ** .35))
    y += knock * band(rng.standard_normal(len(t)) * np.exp(-t / .004), 300, 3500)
    return y * np.minimum(t / .0015, 1)
WOOD = [(1, 1, .19), (3.93, .28, .06), (9.6, .1, .02)]                      # marimba bar
BELL = [(1, 1, .5), (1.003, .5, .45), (2.76, .35, .22), (5.4, .16, .1), (8.93, .06, .05)]   # glockenspiel bar
THUMB = [(1, 1, .3), (2.0, .16, .12), (5.4, .07, .03)]                      # kalimba tine
wood = lambda n, s=.8: struck(n, s, WOOD, .35)
bell = lambda n, s=1.2: struck(n, s, BELL, .08)
thumb = lambda n, s=.8: struck(n, s, THUMB, .12)
def brass(note, secs, rel=.12):
    """three slightly detuned horns that open up softly"""
    t = np.arange(int((secs + rel * 3) * SR)) / SR; f = hz(note); y = np.zeros_like(t)
    env = np.minimum(t / .035, 1) * np.where(t < secs, 1 - .25 * np.minimum(t / .3, 1), .75 * np.exp(-(t - secs) / rel))
    for cents in (-6, 0, 7):
        ph = 2 * np.pi * f * 2 ** (cents / 1200) * t + .025 * np.sin(2 * np.pi * 5.2 * t) * np.minimum(t / .4, 1) * 4
        for k in range(1, 13):
            if k * f < 9000: y += np.sin(k * ph + k) / k ** 1.15 * env ** (1 + k * .16)
    return y / 3
def mix(secs, parts):
    """parts: (start, sound, level, pan -1..1) -> stereo"""
    out = np.zeros((2, int(secs * SR)))
    for at, y, lv, pan in parts:
        i = int(at * SR); y = y[:out.shape[1] - i]; a = (pan + 1) * np.pi / 4
        out[0, i:i + len(y)] += y * lv * np.cos(a); out[1, i:i + len(y)] += y * lv * np.sin(a)
    return out
def room(x, wet, size=.35):
    """a small warm room; the two ears get different reflections"""
    n = int(size * 3 * SR); t = np.arange(n) / SR; out = x.copy(); L = x.shape[1] + n
    for ch in (0, 1):
        ir = band(rng.standard_normal(n) * np.exp(-t / (size / 2.2)), 200, 5200); ir[:int(.008 * SR)] = 0; ir /= np.sqrt((ir ** 2).sum())
        out[ch] += wet * np.fft.irfft(np.fft.rfft(x.mean(0), L) * np.fft.rfft(ir, L), L)[:x.shape[1]]
    return out

def right():
    return room(mix(1.0, [(i * .05, wood(n), .8, 0) for i, n in enumerate((72, 76, 79, 84))] + [(.15, bell(84, .8), .28, 0), (.2, bell(91, .8), .2, 0)]), .25)
def wrong():   # the gentle 'try again': two soft falling notes, nothing low or rough
    return room(mix(.85, [(0, band(thumb(72), 80, 1800), .8, 0), (.15, band(thumb(69), 80, 1600), .7, 0)]), .2)
def tap():
    t = np.arange(int(.16 * SR)) / SR; f = 380 + 420 * (1 - np.exp(-t / .022))
    drop = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / .028) * np.minimum(t / .001, 1)
    return room(mix(.2, [(0, drop, .9, 0), (0, struck(84, .16, WOOD, .5), .22, 0)]), .08, .12)
def confirm():
    return room(mix(.8, [(0, wood(72), .8, 0), (.09, wood(79), .9, 0), (.09, bell(79, .7), .22, 0)]), .22)
def star():
    P = [(0, bell(84, 1.3), .8, -.1)] + [(.04 + i * .045, bell(n, 1.0), .22 - i * .025, .5 * (-1) ** i) for i, n in enumerate((91, 96, 100, 103))]
    return room(mix(1.3, P), .3, .5)
def win():
    P = []
    for n, at, ln in ((72, 0, .11), (76, .12, .11), (79, .24, .11), (84, .36, .4), (83, .8, .11), (84, .92, .8)):
        P += [(at, brass(n, ln), .30, -.2), (at, brass(n - 5 if n != 83 else 79, ln), .17, .3), (at, wood(n), .4, .1), (at, bell(n + 12, 1.0), .13, .4)]
    for n, at in ((48, 0), (48, .36), (43, .8), (48, .92)): P += [(at, struck(n, .9, [(1, 1, .3), (2, .4, .16), (3, .15, .08)], .4), .5, 0)]
    for i, n in enumerate((60, 64, 67, 72, 76)): P += [(.92, brass(n, .85, .25), .09, (i - 2) * .3)]
    for i, n in enumerate((84, 88, 91, 96, 100)): P += [(1.0 + i * .06, bell(n, 1.2), .15, (-1) ** i * .6)]
    t = np.arange(int(1.4 * SR)) / SR; P += [(.92, band(rng.standard_normal(len(t)) * np.exp(-t / .35) * np.minimum(t / .01, 1), 5000, 11000), .07, 0)]
    return room(mix(2.6, P), .3, .6)

# ---- #5767 music loops: calm, no drum kit. Everything is written on a circle (a note that rings past the end comes back at the start), so a loop has no seam.
# The file holds PRE seconds from before the start and some from after the end: the game loops PRE .. PRE + length (LOOP in core.html), also when a decoder adds a little silence.
PRE = .1
def pad(note, secs):
    """warm slow strings: a few soft partials, slightly detuned, that swell and fade"""
    t = np.arange(int((secs + 1.2) * SR)) / SR; f = hz(note); y = np.zeros_like(t)
    env = np.minimum(t / .9, 1) ** 1.5 * np.where(t < secs, 1, np.maximum(1 - (t - secs) / 1.2, 0) ** 2)
    for cents, ph in ((-5, 0), (4, 2)):
        for k, a in ((1, 1), (2, .3), (3, .12), (4, .04)): y += a * np.sin(2 * np.pi * f * k * 2 ** (cents / 1200) * t + ph * k)
    return y / 2 * env
def bass(note, secs=1.6): return struck(note, secs, [(1, 1, .55), (2, .3, .3), (3, .08, .12)], .05) * np.minimum(np.arange(int(secs * SR)) / SR / .012, 1)
def ring(secs, parts, wet, size):
    """parts: (start, sound, level) on a circle of `secs`, in a circular room"""
    n = int(round(secs * SR)); x = np.zeros(n)
    for at, y, lv in parts: np.add.at(x, (int(at * SR) + np.arange(len(y))) % n, y * lv)
    m = int(size * 3 * SR); ir = band(rng.standard_normal(m) * np.exp(-np.arange(m) / SR / (size / 2.2)), 200, 4200); ir[:int(.01 * SR)] = 0; ir /= np.sqrt((ir ** 2).sum())
    return x + wet * np.fft.irfft(np.fft.rfft(x) * np.fft.rfft(ir, n), n)
def loop(bars, bpm, chords, tune, pluck, steps, wet, size, bass_at=(0,), pads=.1):
    """chords: per bar (bass note, the chord's notes); tune: (bar, beat, note, level); steps: the beats of a bar where the chord is plucked, low to high and back"""
    b = 60 / bpm; bar = 4 * b; P = []
    for i in range(bars):
        root, notes = chords[i % len(chords)]
        P += [(i * bar + k * b, bass(root), .34) for k in bass_at] + [(i * bar, pad(n, bar - .2), pads) for n in notes]
        up = notes + notes[-2:0:-1]
        P += [(i * bar + k * b + rng.uniform(0, .012), pluck(up[j % len(up)], 1.4), .15 + rng.uniform(-.025, .025)) for j, k in enumerate(steps)]
    P += [((i * 4 + k) * b, pluck(n, 1.8), lv) for i, k, n, lv in tune]
    x = ring(bars * bar, P, wet, size); n = len(x); return x[(np.arange(n + int(.35 * SR)) - int(PRE * SR)) % n][None]
def music_day():      # a sunny walk: thumb piano, C major
    C, Am, F, G, Em = (48, [60, 64, 67]), (45, [57, 60, 64]), (41, [57, 60, 65]), (43, [59, 62, 67]), (52, [59, 64, 67])
    tune = [(0, 0, 76, .4), (0, 1.5, 79, .34), (0, 3, 76, .28), (1, 0, 72, .38), (1, 2, 74, .28), (2, 0, 69, .36), (2, 1.5, 72, .32), (2, 3, 74, .3), (3, 0, 74, .38),
            (4, 0, 76, .4), (4, 1, 79, .32), (4, 2.5, 83, .3), (5, 0, 81, .36), (5, 2, 79, .3), (6, 0, 77, .36), (6, 1.5, 76, .3), (6, 3, 74, .3), (7, 0, 74, .32), (7, 2, 71, .28)]
    return loop(8, 80, [C, Am, F, G, Em, Am, F, G], tune, thumb, (.5, 1, 1.5, 2.5, 3, 3.5), .35, .7, (0, 2))
def music_deep():     # cave, sea and clock: slow bells over long strings, D dorian
    Dm, Cj, G, Am = (38, [57, 62, 65]), (36, [55, 60, 64]), (43, [55, 59, 62]), (45, [57, 60, 64])
    soft = lambda n, s: band(bell(n, s + .8), 100, 3200)
    tune = [(0, 0, 81, .24), (0, 2, 77, .2), (1, 1, 79, .22), (2, 0, 74, .24), (2, 3, 76, .18), (3, 1, 72, .22), (4, 0, 77, .24), (4, 2, 81, .2), (5, 1, 83, .2), (6, 0, 79, .22), (6, 2.5, 76, .18), (7, 1, 74, .24)]
    return loop(8, 78, [Dm, Cj, G, Am, Dm, G, Cj, Am], tune, soft, (1, 2.5), .6, 1.4, (0,), .13)
def music_boss():     # the giant: playful tiptoe on wooden bars, A minor; faster, never loud
    Am, F, C, E = (45, [57, 60, 64]), (41, [57, 60, 65]), (48, [55, 60, 64]), (40, [56, 59, 64])
    tune = [(0, 0, 76, .36), (0, 1, 72, .3), (0, 2, 74, .3), (0, 3, 71, .28), (1, 0, 72, .36), (1, 2, 69, .3), (2, 0, 72, .34), (2, 1, 69, .28), (2, 2, 77, .34), (3, 0, 76, .34), (3, 2, 74, .28),
            (4, 0, 79, .34), (4, 1, 76, .28), (4, 2, 72, .3), (5, 0, 76, .34), (5, 2, 79, .28), (6, 0, 77, .34), (6, 1.5, 74, .28), (6, 3, 72, .28), (7, 0, 71, .36), (7, 2, 68, .28)]
    return loop(8, 112, [Am, Am, F, C, C, Am, F, E], tune, wood, (0, .5, 1, 1.5, 2, 2.5, 3, 3.5), .25, .5, (0, 1.5, 2), .06)

# ---- #5767 background sounds. A file with several takes holds them one after the other, all of the same length (AFILE in core.html: how many)
def takes(secs, sounds): return np.concatenate([np.pad(y[:int(secs * SR)], (0, max(0, int(secs * SR) - len(y)))) * np.minimum(1, np.maximum(0, secs - np.arange(int(secs * SR)) / SR) / .05) for y in sounds])[None]
def song(secs, notes):
    """a bird: whistled notes (start, length, from Hz, to Hz, trill Hz)"""
    y = np.zeros(int(secs * SR))
    for at, ln, f0, f1, tr in notes:
        t = np.arange(int(ln * SR)) / SR; u = t / ln; f = f0 + (f1 - f0) * u ** .7 + (180 * np.sin(2 * np.pi * tr * t) if tr else 0)
        ph = 2 * np.pi * np.cumsum(f) / SR; i = int(at * SR); y[i:i + len(t)] += (np.sin(ph) + .08 * np.sin(2 * ph)) * np.sin(np.pi * u) ** 1.2 * (1 - .3 * u)
    return room(np.stack([y, y]), .5, .8).mean(0)
def back_birds():
    return takes(1.2, [song(1.2, [(0, .13, 2600, 3300, 0), (.18, .13, 2900, 3600, 0), (.36, .3, 3500, 2700, 0)]), song(1.2, [(0, .5, 3100, 3300, 21), (.56, .16, 3400, 2600, 0)]),
                      song(1.2, [(0, .1, 3700, 3000, 0), (.15, .1, 3700, 3000, 0), (.3, .1, 3700, 3000, 0), (.5, .24, 2700, 3200, 0)])])
def back_crickets():
    def one(f, n):
        t = np.arange(int(.9 * SR)) / SR; e = sum(np.exp(-((t - .06 - k * .062) / .012) ** 2) for k in range(n)); return band((np.sin(2 * np.pi * f * t) + .4 * np.sin(2 * np.pi * f * 1.013 * t)) * e, 2000, 6000)
    return takes(.9, [one(3900, 4), one(4150, 7)])
def back_drip():
    def one(f):
        t = np.arange(int(.9 * SR)) / SR; g = f * (1 + .5 * np.minimum(t / .05, 1)); y = np.sin(2 * np.pi * np.cumsum(g) / SR) * np.exp(-t / .035) * np.minimum(t / .002, 1); return room(np.stack([y, y]), .9, 1.1).mean(0)
    return takes(.9, [one(620), one(880), one(740)])
def swell(secs, lo, hi, drift, seed_shape):
    t = np.arange(int(secs * SR)) / SR; a = band(rng.standard_normal(len(t)), lo, hi); c = band(rng.standard_normal(len(t)), lo * 1.6, hi * drift); u = t / secs
    return (a * (1 - seed_shape(u) * .5) + c * seed_shape(u)) * np.sin(np.pi * u) ** 1.3
def back_waves(): return swell(5.2, 90, 500, 3.2, lambda u: np.exp(-((u - .55) / .16) ** 2))[None]      # the wave rolls in, breaks softly, runs out
def back_wind(): return swell(5, 180, 520, 1.7, lambda u: .5 + .5 * np.sin(2 * np.pi * (1.3 * u + .1)))[None]
def back_hum():                                                                                            # a far city: a low murmur, one distant soft horn
    y = swell(5, 70, 260, 1.5, lambda u: .3 + 0 * u); i = int(2.1 * SR); h = band(brass(58, .5, .3), 80, 500); y[i:i + len(h)] += h * .16 * np.abs(y).max(); return y[None]
def back_tick(): return takes(.25, [band(struck(n, .25, [(1, 1, .025), (2.7, .4, .012)], .8), 300, 4000) for n in (86, 81)])

SOUNDS = {'right': (right, 1), 'wrong': (wrong, 1), 'tap': (tap, 1), 'confirm': (confirm, 1), 'star': (star, 1), 'win': (win, 2)}   # channels in the file
LOWER = {'music-day': music_day, 'music-deep': music_deep, 'music-boss': music_boss, 'back-birds': back_birds, 'back-crickets': back_crickets, 'back-drip': back_drip,
         'back-waves': back_waves, 'back-wind': back_wind, 'back-hum': back_hum, 'back-tick': back_tick}   # one channel, 24 kHz: small files
if __name__ == '__main__':
    OUT.mkdir(parents=True, exist_ok=True)
    want = sys.argv[2:]
    for k, (name, (make, ch)) in enumerate([*SOUNDS.items(), *((n, (f, 1)) for n, f in LOWER.items())]):
        if want and name not in want: continue
        low = name in LOWER
        if low: rng = np.random.default_rng(5767 + k)   # each file comes out the same alone or with the others
        x = make(); n = x.shape[1]
        if not low: x = x * np.minimum(1, (n - np.arange(n)) / (.05 * SR))   # no click at the end
        if ch == 1: x = np.repeat(x.mean(0, keepdims=True), 1, 0)
        x = x / np.abs(x).max() * .8
        pcm = (x.T * 32767).astype('<i2').tobytes()
        rate = ['-ar', '24000', '-b:a', '32k'] if low else ['-b:a', '128k' if ch == 2 else '80k']
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 's16le', '-ar', str(SR), '-ac', str(ch), '-i', '-', '-map_metadata', '-1',
                        '-c:a', 'libmp3lame', *rate, str(OUT / (name + '.mp3'))], input=pcm, check=True)
        print(name, (OUT / (name + '.mp3')).stat().st_size, 'bytes', round(n / SR, 2), 's')
