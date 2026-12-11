"""Single-shot Erangel bridge reel: one Higgsfield clip -> 4K vertical with title, end card and engine pass-by audio.

Usage:
  python3 bridge_reel.py base  clip.mp4 base.mp4 START DUR
  python3 bridge_reel.py up    base.mp4 model.onnx up.mp4
  python3 bridge_reel.py audio audio.wav DUR PASS_T
  python3 bridge_reel.py final up.mp4 wordmark.png audio.wav out.mp4 PASS_T [--times 1,3]
"""
import subprocess
import sys
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import car_reel as cr
import erangel_reel as er

FPS, W, H = 30, 2160, 3840
SR = 48000


def base(clip, out, start, dur):
    nf = round(dur * FPS)
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', str(start), '-i', clip, '-frames:v', str(nf),
                    '-vf', 'scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,setsar=1,tpad=stop_mode=clone:stop_duration=2',
                    '-an', '-c:v', 'libx264', '-crf', '12', '-pix_fmt', 'yuv420p', out], check=True)


def tt(d):
    return np.arange(int(d * SR)) / SR


def audio(out, dur, pass_t):
    N = int(dur * SR)
    rng = np.random.default_rng(9)
    x = tt(dur)
    # engine approaching then passing: rising pitch, loudness peaks at pass_t, doppler drop after
    rel = x - pass_t
    f = np.where(rel < 0, 95 + 60 * np.clip((x / pass_t), 0, 1) ** 1.5, 150 * np.exp(-rel * 0.9) + 70)
    ph = 2 * np.pi * np.cumsum(f) / SR
    eng = sum(np.sin(k * ph) / k ** 0.8 for k in range(1, 12))
    eng = np.tanh(eng * 1.7) + cr.lp(rng.standard_normal(N), 1500) * 0.35
    eng = cr.lp(eng, 4000)
    amp = 1 / (1 + (rel / 0.9) ** 2) * 0.9 + 0.08
    pan = np.tanh(rel * 2.5)                      # car passes from centre to the right
    L, R = eng * amp * (1 - 0.6 * np.clip(pan, 0, 1)), eng * amp * (1 + 0.6 * np.clip(pan, 0, 1))
    # wind bed, whoosh + low boom on the pass, tyre/gravel hiss
    wind = cr.lp(rng.standard_normal(N), 600) * 0.12
    wh = np.zeros(N)
    i = int((pass_t - 0.35) * SR)
    w = cr.hp(rng.standard_normal(int(0.7 * SR)), 600) * np.sin(np.pi * tt(0.7) / 0.7) ** 3 * 0.6
    wh[i:i + len(w)] += w[:N - i]
    i = int(pass_t * SR)
    bx = tt(1.4)
    boom = np.tanh(np.sin(2 * np.pi * np.cumsum(34 + 110 * np.exp(-bx * 12)) / SR) * np.exp(-bx * 2.3) * 2.4) * 0.6
    wh[i:i + len(boom)] += boom[:N - i]
    hiss = cr.hp(rng.standard_normal(N), 3000) * amp * 0.08
    L, R = L + wind + wh + hiss, R + wind + wh + hiss
    fo = int(0.6 * SR)
    for c in (L, R):
        c[-fo:] *= np.linspace(1, 0, fo) ** 2
        c[:int(0.3 * SR)] *= np.linspace(0, 1, int(0.3 * SR))
    m = np.stack([L, R], 1)
    m = np.tanh(m / (np.max(np.abs(m)) + 1e-9) * 1.3) * 0.92
    with wave.open(out, 'wb') as wv:
        wv.setnchannels(2)
        wv.setsampwidth(2)
        wv.setframerate(SR)
        wv.writeframes((m * 32767).astype(np.int16).tobytes())
    print('audio written')


def final(up, wordmark, aud, out, pass_t, times=None):
    fb = lambda s: ImageFont.truetype(er.FONT_B, s)
    fs = lambda s: ImageFont.truetype(er.FONT_S, s)
    wm = Image.open(wordmark).convert('RGBA')
    wm = wm.resize((1400, int(1400 * wm.height / wm.width)), Image.LANCZOS)
    dur = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', up],
                               capture_output=True, text=True).stdout)
    end_t = dur - 1.6
    rng = np.random.default_rng(3)
    grain = [(rng.standard_normal((H // 4, W // 4)) * 4).astype(np.float32) for _ in range(6)]
    yy = np.linspace(-1, 1, H)[:, None]
    xx = np.linspace(-1, 1, W)[None, :]
    vig = (1 - 0.3 * np.clip((xx ** 2 * 0.6 + yy ** 2) - 0.35, 0, 1))[..., None].astype(np.float32)
    dec = subprocess.Popen(['ffmpeg', '-v', 'error', '-i', up, '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], stdout=subprocess.PIPE)
    enc = None
    if not times:
        enc = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-',
                                '-i', aud, '-map', '0:v', '-map', '1:a', '-c:v', 'libx264', '-preset', 'slow', '-crf', '17',
                                '-profile:v', 'high', '-level:v', '5.2', '-pix_fmt', 'yuv420p', '-color_primaries', 'bt709',
                                '-color_trc', 'bt709', '-colorspace', 'bt709', '-c:a', 'aac', '-b:a', '256k', '-shortest',
                                '-movflags', '+faststart', out], stdin=subprocess.PIPE)
    want = {int(round(x * FPS)): x for x in (times or [])}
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
        l = img.mean(2, keepdims=True)
        img = (img + (img - l) * 0.15) * vig                      # punchier, cinematic grade
        img = (img - 128) * 1.06 + 124
        if t < 0.35:
            img *= er.ease(t / 0.35)
        dt = t - pass_t
        if 0 <= dt < 0.2:
            img = img * (1 - 0.5 * (1 - dt / 0.2) ** 2) + 255 * 0.5 * (1 - dt / 0.2) ** 2
        if t >= end_t:                                            # dim for the end card
            img *= 1 - 0.45 * er.ease((t - end_t) / 0.4)
        img += np.asarray(Image.fromarray(grain[n % 6]).resize((W, H)))[..., None]
        layer = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        if 0.3 <= t < 2.4:
            a = er.ease((t - 0.3) / 0.4) * (1 - er.ease((t - 2.1) / 0.3))
            er.text_center(d, 420, 'ERANGEL', fb(170), (255, 255, 255, int(240 * a)), spacing=24 + 10 * t)
            er.text_center(d, 640, 'BRIDGE RUN', fs(80), (255, 210, 170, int(220 * a)), spacing=16)
        if t >= end_t:
            a = er.ease((t - end_t) / 0.45)
            w2 = wm.copy()
            w2.putalpha(w2.getchannel('A').point(lambda v: int(v * a)))
            layer.alpha_composite(w2, ((W - w2.width) // 2, 1350))
            er.text_center(d, 1350 + w2.height + 40, '@STRYDERGAMING', fs(100), (255, 255, 255, int(235 * a)), spacing=10)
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


if __name__ == '__main__':
    c = sys.argv[1]
    if c == 'base':
        base(sys.argv[2], sys.argv[3], float(sys.argv[4]), float(sys.argv[5]))
    elif c == 'up':
        cr.upscale(sys.argv[2], sys.argv[3], sys.argv[4])
    elif c == 'audio':
        audio(sys.argv[2], float(sys.argv[3]), float(sys.argv[4]))
    elif c == 'final':
        times = [float(x) for x in sys.argv[sys.argv.index('--times') + 1].split(',')] if '--times' in sys.argv else None
        final(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5], float(sys.argv[6]), times)
