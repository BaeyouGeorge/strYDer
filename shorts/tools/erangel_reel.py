"""STRYDER x ERANGEL: golden-hour driving cinematic from 8 Higgsfield clips, beat-cut, AI-upscaled to 4K.

Usage:
  python3 erangel_reel.py base  clips_dir base.mp4
  python3 erangel_reel.py up    base.mp4 model.onnx up.mp4
  python3 erangel_reel.py audio sfx.wav music.wav
  python3 erangel_reel.py final up.mp4 wordmark.png audio.wav out.mp4 [--times 1,3.6]
"""
import os
import subprocess
import sys
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import car_reel as cr

FPS, W, H = 30, 2160, 3840
DUR = 15.0
CUTS = [0.0, 2.0, 3.5, 4.5, 6.5, 8.5, 10.5, 12.5, DUR]   # all on beats of 120 BPM
DROP = 3.5
SEGS = [('c0', 0.4), ('c1', 1.0), ('c2', 0.2), ('c3', 0.2), ('c4', 2.0), ('c5', 1.2), ('c6', 0.5), ('c7', 0.8)]
HERE = os.path.dirname(os.path.abspath(__file__))
FONT_B = os.path.join(HERE, '..', '..', 'intro', 'node_modules', '@fontsource', 'anton', 'files', 'anton-latin-400-normal.woff')
FONT_S = cr.FONT

# reuse the base / upscale stages with this edit's timing
cr.CUTS, cr.SEGS, cr.DUR = CUTS, SEGS, DUR


def ease(x):
    x = min(max(x, 0), 1)
    return 1 - (1 - x) ** 3


def text_center(d, y, txt, font, fill, spacing=0):
    w = d.textlength(txt, font=font) + spacing * (len(txt) - 1)
    x = (W - w) / 2
    for ch in txt:
        d.text((x, y), ch, font=font, fill=fill)
        x += d.textlength(ch, font=font) + spacing


def final(up, wordmark, audio, out, times=None):
    fb = lambda s: ImageFont.truetype(FONT_B, s)
    fs = lambda s: ImageFont.truetype(FONT_S, s)
    wm = Image.open(wordmark).convert('RGBA')
    wm = wm.resize((1500, int(1500 * wm.height / wm.width)), Image.LANCZOS)
    rng = np.random.default_rng(2)
    grain = [(rng.standard_normal((H // 4, W // 4)) * 4).astype(np.float32) for _ in range(6)]
    dec = subprocess.Popen(['ffmpeg', '-v', 'error', '-i', up, '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], stdout=subprocess.PIPE)
    enc = None
    if not times:
        enc = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-',
                                '-i', audio, '-map', '0:v', '-map', '1:a', '-c:v', 'libx264', '-preset', 'slow', '-crf', '17',
                                '-profile:v', 'high', '-level:v', '5.2', '-pix_fmt', 'yuv420p', '-color_primaries', 'bt709',
                                '-color_trc', 'bt709', '-colorspace', 'bt709', '-c:a', 'aac', '-b:a', '256k', '-shortest',
                                '-movflags', '+faststart', out], stdin=subprocess.PIPE)
    want = {int(round(x * FPS)): x for x in (times or [])}
    yy = np.linspace(-1, 1, H)[:, None]
    xx = np.linspace(-1, 1, W)[None, :]
    vig = (1 - 0.28 * np.clip((xx ** 2 * 0.6 + yy ** 2) - 0.35, 0, 1))[..., None].astype(np.float32)
    n = 0
    while True:
        b = dec.stdout.read(W * H * 3)
        if len(b) < W * H * 3:
            break
        t = n / FPS
        if times and n not in want:
            n += 1
            continue
        img = np.frombuffer(b, np.uint8).reshape(H, W, 3).astype(np.float32)
        # warm teal-orange grade + vignette
        l = img.mean(2, keepdims=True)
        img = img + (img - l) * 0.12
        img[..., 0] *= 1.04
        img[..., 2] *= 0.97
        img *= vig
        # fade in from black, flash on the drop, soft flash on every cut
        if t < 0.35:
            img *= ease(t / 0.35)
        fl = 0.0
        for c in CUTS[1:-1]:
            dt = t - c
            if 0 <= dt < 0.22:
                fl = max(fl, (0.85 if c == DROP else 0.18) * (1 - dt / 0.22) ** 2)
        img = img * (1 - fl) + 255 * fl
        img += np.asarray(Image.fromarray(grain[n % 6]).resize((W, H)))[..., None]
        layer = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        # opening title
        if 0.25 <= t < 1.95:
            a = ease((t - 0.25) / 0.4) * (1 - ease((t - 1.7) / 0.25))
            sp = 14 + 14 * (t - 0.25)
            text_center(d, 1500, 'STRYDER × ERANGEL', fb(130), (255, 255, 255, int(240 * a)), spacing=sp)
            text_center(d, 1720, 'GOLDEN HOUR RUN', fs(70), (255, 214, 160, int(220 * a)), spacing=18)
        # closing wordmark + handle
        if t >= 12.9:
            a = ease((t - 12.9) / 0.5)
            w2 = wm.copy()
            w2.putalpha(w2.getchannel('A').point(lambda v: int(v * a)))
            layer.alpha_composite(w2, ((W - w2.width) // 2, 1050))
            text_center(d, 1050 + w2.height + 40, '@STRYDERGAMING', fs(100), (255, 255, 255, int(235 * a)), spacing=10)
        la = np.asarray(layer).astype(np.float32)
        a = la[..., 3:4] / 255
        img = img * (1 - a) + la[..., :3] * a
        frame = np.clip(img, 0, 255).astype(np.uint8)
        if times:
            Image.fromarray(frame).resize((540, 960)).save(f'{out}_{want[n]:.2f}.jpg')
            want.pop(n)
            if not want:
                break
        else:
            enc.stdin.write(frame.tobytes())
        n += 1
    if enc:
        enc.stdin.close()
        enc.wait()
    dec.kill()
    print('done final', out, flush=True)


# ---------------------------------------------------------------- audio: engine, gravel, screech, wind + original 120 BPM track
SR = 48000


def tt(d):
    return np.arange(int(d * SR)) / SR


def build_audio(sfx_out, music_out):
    N = int(DUR * SR)
    rng = np.random.default_rng(5)
    lp, hp = cr.lp, cr.hp

    def place(buf, sig, t0, g=1.0):
        i = int(t0 * SR)
        k = min(len(sig), N - i)
        if k > 0:
            buf[i:i + k] += sig[:k] * g

    def engine(d, f0, f1, grit=0.3):
        x = tt(d)
        f = f0 + (f1 - f0) * (x / d) ** 0.7
        ph = 2 * np.pi * np.cumsum(f) / SR
        y = sum(np.sin(k * ph) / k ** 0.8 for k in range(1, 12))
        y = np.tanh(y * 1.6) + lp(rng.standard_normal(len(x)), 1200) * grit
        return lp(y, 3500) * np.minimum(1, x / 0.08) * np.minimum(1, (d - x) / 0.15)

    sfx = np.zeros(N)
    # wind over the aerial
    w = lp(rng.standard_normal(int(2.2 * SR)), 700)
    place(sfx, w * np.sin(np.pi * tt(2.2) / 2.2) * 0.35, 0.0)
    # engine per shot (pitch follows the action)
    for (a, b), (f0, f1, g) in zip(zip(CUTS[:-1], CUTS[1:]),
                                   [(60, 90, 0.25), (80, 170, 0.6), (150, 190, 0.6), (120, 160, 0.55),
                                    (110, 70, 0.6), (130, 160, 0.55), (110, 180, 0.6), (70, 40, 0.25)]):
        place(sfx, engine(b - a + 0.1, f0, f1), a, g)
    # gravel / dust hiss on the dirt shots
    for a, b in ((2.0, 4.5),):
        gr = hp(rng.standard_normal(int((b - a) * SR)), 2500) * (0.5 + 0.5 * np.abs(np.sin(tt(b - a) * 37)))
        place(sfx, gr * 0.12, a)
    # tire screech on the drift
    x = tt(1.6)
    scr = np.sin(2 * np.pi * np.cumsum(1700 + 180 * np.sin(2 * np.pi * 6 * x)) / SR) * 0.5 + hp(rng.standard_normal(len(x)), 1800) * 0.6
    place(sfx, scr * np.minimum(1, x / 0.05) * np.minimum(1, (1.6 - x) / 0.3) * 0.25, 6.6)
    # whooshes into each cut, big impact on the drop
    for c in CUTS[1:-1]:
        x = tt(0.4)
        place(sfx, hp(rng.standard_normal(len(x)), 700) * np.sin(np.pi * x / 0.4) ** 3 * 0.25, c - 0.25)
    x = tt(1.5)
    boom = np.tanh(np.sin(2 * np.pi * np.cumsum(36 + 120 * np.exp(-x * 12)) / SR) * np.exp(-x * 2.0) * 2.6) * 0.9
    place(sfx, boom, DROP)
    x = tt(DROP - 1.0)
    place(sfx, lp(rng.standard_normal(len(x)), 7000) * (x / x[-1]) ** 2.5 * 0.3, 1.0)

    # original track (C# minor, 120 BPM): filtered intro, drop on 3.5
    beat = 0.5
    music = np.zeros(N)
    kk = tt(0.4)
    kick = np.sin(2 * np.pi * np.cumsum(42 + 150 * np.exp(-kk * 28)) / SR) * np.exp(-kk * 7)
    roots = [69.3, 65.41, 55.0, 61.74]
    chords = [[277.18, 329.63, 415.3], [261.63, 311.13, 392.0], [220.0, 277.18, 329.63], [246.94, 311.13, 369.99]]
    bar = 0
    t = DROP - 4 * beat * 2
    while t < DUR - 0.05:
        x = tt(4 * beat)
        c = chords[bar % 4]
        pad = sum(np.sin(2 * np.pi * f * x) + 0.35 * np.sin(2 * np.pi * f * 2.003 * x) for f in c) * np.exp(-x * 0.4) * 0.05
        if t >= 0:
            place(music, pad, t)
        if t >= DROP - 0.01:
            r = roots[bar % 4]
            b808 = np.tanh(np.sin(2 * np.pi * r * x) * 3.2) * np.exp(-x * 0.8) * 0.55
            place(music, lp(b808, 1100), t)
            for s in range(16):
                ts = t + s * beat / 4
                if s in (0, 7, 10):
                    place(music, kick, ts, 0.95)
                if s in (4, 12):
                    place(music, hp(rng.standard_normal(int(0.2 * SR)), 1100) * np.exp(-tt(0.2) * 20) * 0.45, ts)
                place(music, hp(rng.standard_normal(int(0.04 * SR)), 8000) * np.exp(-tt(0.04) * 90), ts, 0.16 if s % 2 else 0.26)
            # cowbell-style lead
            lead = [554.37, 554.37, 493.88, 554.37, 659.25, 554.37, 493.88, 415.3]
            for j, f in enumerate(lead):
                y = tt(0.2)
                sq = np.sign(np.sin(2 * np.pi * f * y)) * 0.6 + np.sign(np.sin(2 * np.pi * f * 1.48 * y)) * 0.4
                place(music, lp(sq, 4000) * np.exp(-y * 16) * 0.07, t + j * beat / 2)
        t += 4 * beat
        bar += 1
    pre = int(DROP * SR)
    music[:pre] = lp(music[:pre], 700)
    t = DROP - 4 * beat
    while t < DROP - 0.01:
        place(music, kick, t, 0.35)
        t += beat
    fo = int(0.8 * SR)
    for buf in (sfx, music):
        buf[-fo:] *= np.linspace(1, 0, fo) ** 2

    def write(path, x):
        x = np.stack([x, x], 1)
        x = np.tanh(x / (np.max(np.abs(x)) + 1e-9) * 1.3) * 0.92
        with wave.open(path, 'wb') as wv:
            wv.setnchannels(2)
            wv.setsampwidth(2)
            wv.setframerate(SR)
            wv.writeframes((x * 32767).astype(np.int16).tobytes())

    write(sfx_out, sfx)
    write(music_out, music + sfx * 0.55)
    print('audio written')


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'base':
        cr.build_base(sys.argv[2], sys.argv[3])
    elif cmd == 'up':
        cr.upscale(sys.argv[2], sys.argv[3], sys.argv[4])
    elif cmd == 'audio':
        build_audio(sys.argv[2], sys.argv[3])
    elif cmd == 'final':
        times = [float(x) for x in sys.argv[sys.argv.index('--times') + 1].split(',')] if '--times' in sys.argv else None
        final(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5], times)
