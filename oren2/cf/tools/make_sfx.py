#!/usr/bin/env python3
"""#5766 Renders the six produced feedback sounds of the game into cf/public/sfx/*.mp3. Our own work: every sound is modelled here (struck wooden bars, bells,
a soft brass section, a room), no recording or sample of anybody is used (cf/public/sfx/LICENSE.md). The results are committed; run this only to change a sound.
Needs numpy and ffmpeg.  Usage: python3 oren2/cf/tools/make_sfx.py [out-folder]"""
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

SOUNDS = {'right': (right, 1), 'wrong': (wrong, 1), 'tap': (tap, 1), 'confirm': (confirm, 1), 'star': (star, 1), 'win': (win, 2)}   # channels in the file
if __name__ == '__main__':
    OUT.mkdir(parents=True, exist_ok=True)
    for name, (make, ch) in SOUNDS.items():
        x = make(); n = x.shape[1]; x = x * np.minimum(1, (n - np.arange(n)) / (.05 * SR))   # no click at the end
        if ch == 1: x = np.repeat(x.mean(0, keepdims=True), 1, 0)
        x = x / np.abs(x).max() * .8
        pcm = (x.T * 32767).astype('<i2').tobytes()
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 's16le', '-ar', str(SR), '-ac', str(ch), '-i', '-', '-map_metadata', '-1',
                        '-c:a', 'libmp3lame', '-b:a', '128k' if ch == 2 else '80k', str(OUT / (name + '.mp3'))], input=pcm, check=True)
        print(name, (OUT / (name + '.mp3')).stat().st_size, 'bytes', round(n / SR, 2), 's')
