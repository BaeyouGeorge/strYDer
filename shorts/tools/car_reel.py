"""STRYDER car reel: phone-UI hook + beat-timed cuts of Higgsfield clips, AI-upscaled to 4K.

Usage:
  python3 car_reel.py base   clips_dir base.mp4            # cut + assemble 1080x1920 edit
  python3 car_reel.py up     base.mp4 model.onnx up.mp4    # AI upscale to 2160x3840
  python3 car_reel.py final  up.mp4 banner.png audio.wav out.mp4 [--times 1,4.5]
  python3 car_reel.py audio  sfx.wav music.wav             # build both soundtracks
"""
import os
import subprocess
import sys
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FPS = 30
DUR = 13.9
# cut points copied from the reference (seconds); the drop is at 5.75
CUTS = [0.0, 5.75, 7.25, 8.21, 9.21, 10.21, 11.21, 12.29, DUR]
# (clip file, start offset inside the 6 s clip) for each segment
SEGS = [('c0', 0.05), ('c1', 0.9), ('c2', 1.5), ('c3', 4.3), ('c4', 1.6), ('c5', 3.9), ('c6', 1.4), ('c7', 1.2)]
HERE = os.path.dirname(os.path.abspath(__file__))
FONT = os.path.join(HERE, '..', '..', 'intro', 'node_modules', '@fontsource', 'rajdhani', 'files', 'rajdhani-latin-700-normal.woff')


def run(cmd):
    subprocess.run(cmd, check=True)


# ---------------------------------------------------------------- 1. assemble base edit
def build_base(clips, out):
    parts = []
    for i, (name, off) in enumerate(SEGS):
        nf = round(CUTS[i + 1] * FPS) - round(CUTS[i] * FPS)
        seg = f'{out}.seg{i}.mp4'
        run(['ffmpeg', '-v', 'error', '-y', '-ss', str(off), '-i', os.path.join(clips, name + '.mp4'), '-frames:v', str(nf),
             '-vf', 'scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,setsar=1,tpad=stop_mode=clone:stop_duration=2',
             '-an', '-c:v', 'libx264', '-crf', '12', '-preset', 'fast', '-pix_fmt', 'yuv420p', seg])
        parts.append(seg)
    lst = out + '.txt'
    open(lst, 'w').write(''.join(f"file '{os.path.abspath(p)}'\n" for p in parts))
    run(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', out])
    for p in parts + [lst]:
        os.remove(p)


# ---------------------------------------------------------------- 2. AI upscale (Real-ESRGAN x4 on a 540x960 pass)
def upscale(src, model, out):
    import onnxruntime as ort
    so = ort.SessionOptions()
    so.intra_op_num_threads = 4
    sess = ort.InferenceSession(model, so, providers=['CPUExecutionProvider'])
    IW, IH = 540, 960
    dec = subprocess.Popen(['ffmpeg', '-v', 'error', '-i', src, '-vf', f'scale={IW}:{IH}:flags=area', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                           stdout=subprocess.PIPE)
    enc = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '2160x3840', '-r', str(FPS), '-i', '-',
                            '-c:v', 'libx264', '-crf', '11', '-preset', 'medium', '-pix_fmt', 'yuv420p', out], stdin=subprocess.PIPE)
    n = 0
    while True:
        b = dec.stdout.read(IW * IH * 3)
        if len(b) < IW * IH * 3:
            break
        x = np.frombuffer(b, np.uint8).reshape(IH, IW, 3).astype(np.float32).transpose(2, 0, 1)[None] / 255
        y = sess.run(None, {'input': x})[0][0].transpose(1, 2, 0)
        enc.stdin.write((np.clip(y, 0, 1) * 255 + 0.5).astype(np.uint8).tobytes())
        n += 1
        if n % 30 == 0:
            print('upscaled', n, flush=True)
    enc.stdin.close()
    enc.wait()
    print('done upscale', n, flush=True)


# ---------------------------------------------------------------- 3. overlay (phone-style hook, flashes, grain)
W, H = 2160, 3840
_font = {}


def font(sz):
    if sz not in _font:
        _font[sz] = ImageFont.truetype(FONT, sz)
    return _font[sz]


def ease(x):
    x = min(max(x, 0), 1)
    return 1 - (1 - x) ** 3


def glass(layer, box, r, alpha):
    x0, y0, x1, y1 = box
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle(box, r, fill=(22, 22, 30, int(185 * alpha)), outline=(255, 255, 255, int(40 * alpha)), width=3)


def card(layer, t, cover):
    """Expanded music player: grows in at 1.6s, play tapped at 2.2s, closes at 3.0s."""
    if not (1.6 <= t < 3.05):
        return
    a = ease((t - 1.6) / 0.2) * (1 - ease((t - 2.88) / 0.17))
    dy = int((1 - ease((t - 1.6) / 0.2)) * 80)
    x0, y0, x1, y1 = 300, 520 + dy, W - 300, 1340 + dy
    glass(layer, (x0, y0, x1, y1), 90, a)
    d = ImageDraw.Draw(layer)
    cv = cover.resize((400, 400))
    m = Image.new('L', cv.size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, 399, 399), 48, fill=int(255 * a))
    layer.paste(cv, (x0 + 70, y0 + 70), m)
    w = (255, 255, 255, int(255 * a))
    d.text((x0 + 520, y0 + 130), 'STRYDER', font=font(120), fill=w)
    d.text((x0 + 520, y0 + 280), 'drift mode', font=font(80), fill=(190, 190, 205, int(255 * a)))
    # progress bar
    playing = t >= 2.25
    p = 0.08 + (0.05 * (t - 2.25) if playing else 0)
    by = y0 + 530
    d.rounded_rectangle((x0 + 80, by, x1 - 80, by + 14), 7, fill=(255, 255, 255, int(70 * a)))
    d.rounded_rectangle((x0 + 80, by, x0 + 80 + int((x1 - x0 - 160) * p), by + 14), 7, fill=w)
    # transport controls
    cx, cy = (x0 + x1) // 2, y0 + 680
    for dx in (-260, 260):
        s = 1 if dx > 0 else -1
        for k in (0, 1):
            ox = cx + dx + s * (k * 44 - 22)
            d.polygon([(ox - s * 30, cy - 34), (ox + s * 30, cy), (ox - s * 30, cy + 34)], fill=w)
    if playing:
        d.rectangle((cx - 34, cy - 50, cx - 10, cy + 50), fill=w)
        d.rectangle((cx + 10, cy - 50, cx + 34, cy + 50), fill=w)
    else:
        d.polygon([(cx - 30, cy - 52), (cx + 48, cy), (cx - 30, cy + 52)], fill=w)
    # finger tap ripple
    tt = t - 2.15
    if 0 <= tt < 0.45:
        r = 60 + 160 * ease(tt / 0.45)
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(255, 255, 255, int(200 * (1 - tt / 0.45))), width=8)
        d.ellipse((cx - 70, cy - 70, cx + 70, cy + 70), fill=(255, 255, 255, int(70 * (1 - tt / 0.45))))


VOL_STEPS = [3.95, 4.2, 4.45, 4.7, 4.92, 5.12, 5.3, 5.46, 5.6]


def volume(layer, t):
    """Vertical volume bar that fills in clicks, then pops on the drop."""
    if not (3.7 <= t < 5.75):
        return
    a = ease((t - 3.7) / 0.25)
    level = sum(1 for s in VOL_STEPS if t >= s) / len(VOL_STEPS)
    # ease each step
    for s in VOL_STEPS:
        if s <= t < s + 0.08:
            level -= (1 / len(VOL_STEPS)) * (1 - (t - s) / 0.08)
    pulse = 1 + 0.04 * (t > 5.6)
    bw, bh = int(330 * pulse), int(1080 * pulse)
    x0, y0 = 230, H // 2 - bh // 2 - 380
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle((x0, y0, x0 + bw, y0 + bh), bw // 2, fill=(30, 30, 38, int(170 * a)))
    fill_h = int(bh * max(level, 0))
    if fill_h > 0:
        m = Image.new('L', (bw, bh), 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, bw - 1, bh - 1), bw // 2, fill=255)
        f = Image.new('RGBA', (bw, bh), (0, 0, 0, 0))
        ImageDraw.Draw(f).rectangle((0, bh - fill_h, bw, bh), fill=(250, 250, 255, int(255 * a)))
        f.putalpha(Image.fromarray(np.minimum(np.asarray(m), np.asarray(f.getchannel('A')))))
        layer.alpha_composite(f, (x0, y0))
    # speaker icon
    cx, cy = x0 + bw // 2, y0 + bh - 110
    ic = (40, 40, 50, int(255 * a)) if level > 0.15 else (255, 255, 255, int(255 * a))
    d.rectangle((cx - 52, cy - 22, cx - 22, cy + 22), fill=ic)
    d.polygon([(cx - 22, cy - 22), (cx + 10, cy - 50), (cx + 10, cy + 50), (cx - 22, cy + 22)], fill=ic)
    for k, r in enumerate((30, 55)):
        if level > 0.3 + 0.3 * k:
            d.arc((cx + 10 - r, cy - r, cx + 10 + r, cy + r), -45, 45, fill=ic, width=9)


def control_center(layer, t, cover):
    """Phone control-panel grid (own icon drawings): visible 0.1-1.6s and 3.0-3.65s."""
    vis = (0.1 <= t < 1.6) or (3.0 <= t < 3.65)
    if not vis:
        return
    if t < 1.6:
        a = ease((t - 0.1) / 0.25) * (1 - ease((t - 1.45) / 0.15))
    else:
        a = ease((t - 3.0) / 0.15) * (1 - ease((t - 3.5) / 0.15))
    sc = 0.94 + 0.06 * a
    d = ImageDraw.Draw(layer)
    A = lambda v: int(v * a)
    M, G = 150, 60                                  # margin, gap
    U = (W - 2 * M - 3 * G) / 4                      # one grid unit (~420px)
    top = 560

    def box(c, r, cw, rh):
        x0 = M + c * (U + G)
        y0 = top + r * (U + G)
        x1, y1 = x0 + cw * U + (cw - 1) * G, y0 + rh * U + (rh - 1) * G
        cx, cy = W / 2, top + 2 * (U + G)
        return [cx + (x0 - cx) * sc, cy + (y0 - cy) * sc, cx + (x1 - cx) * sc, cy + (y1 - cy) * sc]

    def tile(b, rad=110, fill=(40, 40, 48)):
        d.rounded_rectangle(b, rad * sc, fill=fill + (A(190),), outline=(255, 255, 255, A(30)), width=2)

    def circ(cx, cy, r, on, col=(255, 255, 255)):
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(col + (A(255),)) if on else (80, 80, 90, A(220)))

    W8 = (255, 255, 255, A(255))
    # connectivity block (2x2)
    b = box(0, 0, 2, 2)
    tile(b, 120)
    bx, by = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    off = (b[2] - b[0]) * 0.24
    cols = [(255, 159, 10), (10, 132, 255), (10, 132, 255), (52, 199, 89)]
    for k, (dx, dy) in enumerate([(-1, -1), (1, -1), (-1, 1), (1, 1)]):
        cx, cy = bx + dx * off, by + dy * off
        r = off * 0.62
        circ(cx, cy, r, k != 0, cols[k])
        # simple glyphs
        if k == 0:   # plane-ish: cross of lines
            d.line((cx - r * 0.45, cy, cx + r * 0.45, cy), fill=W8, width=14)
            d.line((cx, cy - r * 0.5, cx, cy + r * 0.5), fill=W8, width=10)
        elif k == 1:  # signal arcs
            for q in (0.25, 0.45):
                d.arc((cx - r * q * 1.6, cy - r * q * 1.6, cx + r * q * 1.6, cy + r * q * 1.6), 225, 315, fill=W8, width=10)
            d.ellipse((cx - 10, cy + 6, cx + 10, cy + 26), fill=W8)
        elif k == 2:  # wireless rune
            d.line([(cx - r * 0.3, cy - r * 0.3), (cx + r * 0.3, cy + r * 0.3), (cx, cy + r * 0.5), (cx, cy - r * 0.5),
                    (cx + r * 0.3, cy - r * 0.3), (cx - r * 0.3, cy + r * 0.3)], fill=W8, width=9)
        else:         # bars
            for j in range(4):
                h = r * (0.2 + 0.15 * j)
                x = cx - r * 0.4 + j * r * 0.27
                d.rectangle((x, cy + r * 0.4 - h, x + r * 0.16, cy + r * 0.4), fill=W8)
    # music tile (2x2) with cover
    b = box(2, 0, 2, 2)
    tile(b, 120)
    cs = int((b[2] - b[0]) * 0.34)
    cv = cover.resize((cs, cs))
    m = Image.new('L', (cs, cs), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, cs - 1, cs - 1), 28, fill=A(255))
    layer.paste(cv, (int(b[0] + 60), int(b[1] + 60)), m)
    d.text((b[0] + 60, b[1] + 60 + cs + 30), 'STRYDER', font=font(int(78 * sc)), fill=W8)
    d.text((b[0] + 60, b[1] + 60 + cs + 120), 'drift mode', font=font(int(60 * sc)), fill=(185, 185, 200, A(255)))
    cx, cy = (b[0] + b[2]) / 2, b[3] - 120
    for dx in (-200, 200):
        s = 1 if dx > 0 else -1
        for k in (0, 1):
            ox = cx + dx + s * (k * 36 - 18)
            d.polygon([(ox - s * 24, cy - 28), (ox + s * 24, cy), (ox - s * 24, cy + 28)], fill=W8)
    d.polygon([(cx - 24, cy - 40), (cx + 38, cy), (cx - 24, cy + 40)], fill=W8)
    # row 3: two round buttons + brightness + volume sliders (tall)
    for c in (0, 1):
        b = box(c, 2, 1, 1)
        tile(b, (b[2] - b[0]) / 2)
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        if c == 0:   # lock: padlock
            d.rounded_rectangle((cx - 50, cy - 10, cx + 50, cy + 60), 12, fill=W8)
            d.arc((cx - 36, cy - 70, cx + 36, cy + 10), 180, 360, fill=W8, width=14)
        else:        # mirror: two overlapping rounded rects
            d.rounded_rectangle((cx - 70, cy - 50, cx + 40, cy + 30), 14, outline=W8, width=10)
            d.rounded_rectangle((cx - 40, cy - 20, cx + 70, cy + 60), 14, outline=W8, width=10)
    for c, lvl in ((2, 0.55), (3, 0.35)):
        b = box(c, 2, 1, 2)
        rad = (b[2] - b[0]) / 2
        d.rounded_rectangle(b, rad, fill=(40, 40, 48, A(190)))
        fh = (b[3] - b[1]) * lvl
        mk = Image.new('L', (int(b[2] - b[0]), int(b[3] - b[1])), 0)
        ImageDraw.Draw(mk).rounded_rectangle((0, 0, mk.width - 1, mk.height - 1), rad, fill=A(255))
        fl = Image.new('RGBA', mk.size, (0, 0, 0, 0))
        ImageDraw.Draw(fl).rectangle((0, mk.height - fh, mk.width, mk.height), fill=(250, 250, 255, A(255)))
        fl.putalpha(Image.fromarray(np.minimum(np.asarray(mk), np.asarray(fl.getchannel('A')))))
        layer.alpha_composite(fl, (int(b[0]), int(b[1])))
        cx, cy = (b[0] + b[2]) / 2, b[3] - 110
        ic = (60, 60, 70, A(255))
        if c == 2:   # sun
            d.ellipse((cx - 26, cy - 26, cx + 26, cy + 26), fill=ic)
            for j in range(8):
                ang = j * np.pi / 4
                d.line((cx + np.cos(ang) * 40, cy + np.sin(ang) * 40, cx + np.cos(ang) * 58, cy + np.sin(ang) * 58), fill=ic, width=9)
        else:        # speaker
            d.rectangle((cx - 46, cy - 18, cx - 20, cy + 18), fill=ic)
            d.polygon([(cx - 20, cy - 18), (cx + 8, cy - 44), (cx + 8, cy + 44), (cx - 20, cy + 18)], fill=ic)
            d.arc((cx - 20, cy - 34, cx + 44, cy + 34), -45, 45, fill=ic, width=9)
    # focus pill (row 4, cols 0-1)
    b = box(0, 3, 2, 1)
    tile(b, (b[3] - b[1]) / 2)
    cx, cy = b[0] + (b[3] - b[1]) / 2, (b[1] + b[3]) / 2
    d.ellipse((cx - 70, cy - 70, cx + 70, cy + 70), fill=(80, 80, 92, A(255)))
    d.ellipse((cx - 34, cy - 40, cx + 30, cy + 40), fill=W8)
    d.ellipse((cx - 14, cy - 46, cx + 46, cy + 34), fill=(80, 80, 92, A(255)))
    d.text((cx + 110, cy - 50), 'Focus', font=font(int(84 * sc)), fill=W8)
    # row 5: four small round buttons
    for c in range(4):
        b = box(c, 4, 1, 1)
        tile(b, (b[2] - b[0]) / 2)
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        if c == 0:   # torch
            d.rounded_rectangle((cx - 26, cy - 10, cx + 26, cy + 70), 10, fill=W8)
            d.polygon([(cx - 50, cy - 70), (cx + 50, cy - 70), (cx + 26, cy - 10), (cx - 26, cy - 10)], fill=W8)
        elif c == 1:  # timer
            d.ellipse((cx - 62, cy - 62, cx + 62, cy + 62), outline=W8, width=11)
            d.line((cx, cy, cx, cy - 40), fill=W8, width=10)
        elif c == 2:  # calculator grid
            for i in range(3):
                for j in range(3):
                    d.rounded_rectangle((cx - 60 + i * 44, cy - 60 + j * 44, cx - 28 + i * 44, cy - 28 + j * 44), 6, fill=W8)
        else:         # camera
            d.rounded_rectangle((cx - 70, cy - 40, cx + 70, cy + 52), 16, fill=W8)
            d.ellipse((cx - 30, cy - 22, cx + 30, cy + 38), fill=(40, 40, 48, A(255)))
            d.rectangle((cx - 30, cy - 58, cx + 10, cy - 40), fill=W8)
    # tap on the music tile at 1.3s
    tt = t - 1.25
    if 0 <= tt < 0.35:
        b = box(2, 0, 2, 2)
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        r = 70 + 120 * ease(tt / 0.35)
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(255, 255, 255, int(60 * (1 - tt / 0.35))))


def end_tag(layer, t):
    if t < 12.75:
        return
    a = ease((t - 12.75) / 0.5)
    d = ImageDraw.Draw(layer)
    txt = '@STRYDERGAMING'
    f = font(120)
    w = d.textlength(txt, font=f)
    d.text(((W - w) / 2, 3240), txt, font=f, fill=(255, 255, 255, int(235 * a)))


PANEL_PATH = os.environ.get('PANEL', os.path.join(HERE, '..', 'layers', 'control_center.jpg'))


class Panel:
    """The user's own Control Center screenshot, edited and animated, screen-blended over the car."""
    REF_W = 921  # coordinates below are measured on a 921px-wide screenshot

    def __init__(self, path, cover):
        im = Image.open(path).convert('RGB')
        k = im.width / self.REF_W
        P = lambda *v: tuple(int(x * k) for x in v)
        d = ImageDraw.Draw(im)
        # hide the carrier name, keep the signal bars
        x0, y0, x1, y1 = P(160, 178, 400, 226)
        bgc = im.getpixel(P(450, 200))
        d.rectangle((x0, y0, x1, y1), fill=bgc)
        # media tile: cover art into the empty art square, title instead of "Not Playing"
        ax0, ay0, ax1, ay1 = P(510, 325, 628, 443)
        cv = cover.resize((ax1 - ax0, ay1 - ay0))
        m = Image.new('L', cv.size, 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, cv.width - 1, cv.height - 1), int(22 * k), fill=255)
        im.paste(cv, (ax0, ay0), m)
        tx0, ty0, tx1, ty1 = P(505, 478, 700, 522)
        tc = im.getpixel(P(700, 470))
        d.rectangle((tx0, ty0, tx1, ty1), fill=tc)
        d.text(P(513, 482), 'STRYDER', font=font(int(30 * k)), fill=(255, 255, 255))
        d.text(P(513, 517), 'drift mode', font=font(int(22 * k)), fill=(200, 200, 205))
        # fit to the 9:16 frame (crop top/bottom, pad sides)
        cy0, cy1 = P(0, 20)[1], min(im.height, P(0, 1850)[1])
        im = im.crop((0, cy0, im.width, cy1))
        s = H / im.height
        self.s, self.ox, self.oy = s, (W - im.width * s) / 2, -cy0 * s
        self.k = k
        big = im.resize((int(im.width * s), H), Image.LANCZOS)
        self.base = Image.new('RGB', (W, H), (0, 0, 0))
        self.base.paste(big, (int(self.ox), 0))
        # pull the screenshot's dark backdrop down to black so it disappears in the screen blend
        arr = np.asarray(self.base).astype(np.float32)
        strip = arr[int(H * 0.08):int(H * 0.9), int(self.ox) + 8:int(self.ox) + 40]
        bp = float(np.percentile(strip, 60))
        arr = np.clip((arr - bp) * 255 / (255 - bp), 0, 255)
        self.base = Image.fromarray(arr.astype(np.uint8))
        # the volume slider (muted in the screenshot) and its colours
        self.vol = self.box(668, 675, 822, 1020)
        self.media = self.box(478, 293, 822, 640)
        self.slider_bg = self.base.getpixel((int((self.vol[0] + self.vol[2]) / 2), int(self.vol[1] + 40)))

    def box(self, x0, y0, x1, y1):
        k, s = self.k, self.s
        return (self.ox + x0 * k * s, self.oy + y0 * k * s, self.ox + x1 * k * s, self.oy + y1 * k * s)

    def frame(self, t):
        im = self.base.copy()
        d = ImageDraw.Draw(im)
        x0, y0, x1, y1 = self.vol
        w, h = x1 - x0, y1 - y0
        level = sum(1 for s in VOL_STEPS if t >= s) / len(VOL_STEPS)
        for s in VOL_STEPS:
            if s <= t < s + 0.08:
                level -= (1 / len(VOL_STEPS)) * (1 - (t - s) / 0.08)
        level = max(level, 0)
        cx, icy = (x0 + x1) / 2, y1 - h * 0.19
        if level > 0:
            m = Image.new('L', (int(w), int(h)), 0)
            ImageDraw.Draw(m).rounded_rectangle((0, 0, int(w) - 1, int(h) - 1), int(w / 2), fill=255)
            f = Image.new('L', m.size, 0)
            ImageDraw.Draw(f).rectangle((0, int(h * (1 - level)), int(w), int(h)), fill=255)
            im.paste((250, 250, 250), (int(x0), int(y0)), Image.fromarray(np.minimum(np.asarray(m), np.asarray(f))))
            # mute icon -> speaker icon
            r = w * 0.26
            col = (95, 95, 100)
            d.rectangle((cx - r * 0.75, icy - r * 0.3, cx - r * 0.3, icy + r * 0.3), fill=col)
            d.polygon([(cx - r * 0.3, icy - r * 0.3), (cx + r * 0.15, icy - r * 0.75), (cx + r * 0.15, icy + r * 0.75), (cx - r * 0.3, icy + r * 0.3)], fill=col)
            for q, on in ((0.45, level > 0.3), (0.8, level > 0.65)):
                if on:
                    d.arc((cx + r * 0.15 - r * q, icy - r * q, cx + r * 0.15 + r * q, icy + r * q), -45, 45, fill=col, width=max(6, int(r * 0.12)))
        return im, level

    def finger(self, layer, t, level):
        d = ImageDraw.Draw(layer)
        # tap on the media tile
        tt = t - 1.25
        if 0 <= tt < 0.35:
            b = self.media
            cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
            r = 70 + 110 * ease(tt / 0.35)
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(255, 255, 255, int(70 * (1 - tt / 0.35))))
        # finger dragging the volume slider up
        if 3.85 <= t < 5.62:
            x0, y0, x1, y1 = self.vol
            cx = (x0 + x1) / 2
            cy = y1 - (y1 - y0) * max(level, 0.04)
            a = ease((t - 3.85) / 0.12) * (1 - ease((t - 5.5) / 0.12))
            d.ellipse((cx - 85, cy - 85, cx + 85, cy + 85), fill=(255, 255, 255, int(55 * a)))
            d.ellipse((cx - 55, cy - 55, cx + 55, cy + 55), fill=(255, 255, 255, int(85 * a)))


SP, PX, PY = 0.5, 110, 190           # small panel scale and position
VS, VX, VY = 0.75, 470, 330          # solo volume slider scale, centre x, top y


def panel_alpha(t):
    if t < 1.6:
        return ease((t - 0.1) / 0.2) * (1 - ease((t - 1.45) / 0.15))
    if 3.0 <= t < 3.7:
        return ease((t - 3.0) / 0.15) * (1 - ease((t - 3.55) / 0.15))
    return 0.0


def vol_alpha(t):
    return ease((t - 3.7) / 0.15) * (1 - ease((t - 5.58) / 0.15)) if 3.7 <= t < 5.75 else 0.0


def screen_into(img, patch, x, y, a):
    """Screen-blend an RGB patch (dark background drops out) into img at (x, y) with opacity a."""
    h, w = patch.shape[:2]
    reg = img[y:y + h, x:x + w]
    scr = 255 - (255 - reg) * (255 - patch) / 255
    img[y:y + h, x:x + w] = reg * (1 - a) + scr * a
    return img


def final(up, banner, audio, out, times=None):
    cover = Image.open(banner).convert('RGB')
    s = min(cover.size)
    cover = cover.crop(((cover.width - 1.35 * s) / 2 + 0, 0, (cover.width - 1.35 * s) / 2 + s * 1.35, s)).resize((400, 400))
    panel = Panel(PANEL_PATH, cover)
    rng = np.random.default_rng(1)
    grain = [(rng.standard_normal((H // 4, W // 4, 1)) * 5).astype(np.float32) for _ in range(6)]
    dec = subprocess.Popen(['ffmpeg', '-v', 'error', '-i', up, '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], stdout=subprocess.PIPE)
    enc = None
    if not times:
        enc = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-',
                                '-i', audio, '-map', '0:v', '-map', '1:a', '-c:v', 'libx264', '-preset', 'slow', '-crf', '17',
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
        # hook: dimmed, desaturated car under the UI; lights come on at the drop
        if t < CUTS[1]:
            l = img.mean(2, keepdims=True)
            img = (img * 0.8 + l * 0.2) * (0.78 + 0.06 * (t / CUTS[1]))
        # flash on the drop, soft flash on every cut
        fl = 0.0
        for i, c in enumerate(CUTS[1:-1]):
            dt = t - c
            if 0 <= dt < 0.25:
                fl = max(fl, (0.9 if i == 0 else 0.22) * (1 - dt / 0.25) ** 2)
        img = img * (1 - fl) + 255 * fl
        # vignette + grain
        g = np.asarray(Image.fromarray(grain[n % 6][..., 0]).resize((W, H)))[..., None]
        img = img + g
        layer = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        pa, va = panel_alpha(t), vol_alpha(t)
        if pa > 0.01 or va > 0.01:
            pim, lvl = panel.frame(t)
            fl_layer = Image.new('RGBA', (W, H), (0, 0, 0, 0))
            panel.finger(fl_layer, t, lvl)
            pim = pim.convert('RGBA')
            pim.alpha_composite(fl_layer)
            pim = pim.convert('RGB')
            if pa > 0.01:   # small panel, top-left, like the reference
                cw = int(W - 2 * panel.ox)
                small = pim.crop((int(panel.ox), 0, int(panel.ox) + cw, H)).resize((int(cw * SP), int(H * SP)), Image.LANCZOS)
                img = screen_into(img, np.asarray(small).astype(np.float32), PX, PY, pa)
            if va > 0.01:   # volume slider on its own, top-left
                x0, y0, x1, y1 = [int(v) for v in panel.vol]
                mg = 50
                crop = pim.crop((x0 - mg, y0 - mg, x1 + mg, y1 + mg))
                vs = crop.resize((int(crop.width * VS), int(crop.height * VS)), Image.LANCZOS)
                img = screen_into(img, np.asarray(vs).astype(np.float32), VX - vs.width // 2, VY, va)
        if 1.55 <= t < 3.1:   # expanded player, scaled down to the top-left like the reference
            cl = Image.new('RGBA', (W, H), (0, 0, 0, 0))
            card(cl, t, cover)
            cc = cl.crop((220, 400, W - 220, 1460))
            cc = cc.resize((int(cc.width * 0.62), int(cc.height * 0.62)), Image.LANCZOS)
            layer.alpha_composite(cc, (PX, PY))
        end_tag(layer, t)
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
    print('done final', out)


# ---------------------------------------------------------------- 4. audio
SR = 48000


def tt(d):
    return np.arange(int(d * SR)) / SR


def lp(x, fc):
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    return np.fft.irfft(X / (1 + (f / fc) ** 4), len(x))


def hp(x, fc):
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    return np.fft.irfft(X / (1 + (fc / np.maximum(f, 1)) ** 4), len(x))


def build_audio(sfx_out, music_out):
    N = int(DUR * SR)
    rng = np.random.default_rng(3)

    def place(buf, sig, t0, g=1.0):
        i = int(t0 * SR)
        n = min(len(sig), N - i)
        if n > 0:
            buf[i:i + n] += sig[:n] * g

    # --- SFX bed (shared)
    sfx = np.zeros(N)
    tap = hp(rng.standard_normal(int(0.03 * SR)), 2500) * np.exp(-tt(0.03) * 200) * 0.6
    place(sfx, tap, 1.15, 1.0)
    whoosh_in = lp(rng.standard_normal(int(0.35 * SR)), 3000) * np.sin(np.pi * tt(0.35) / 0.35) ** 2 * 0.25
    place(sfx, whoosh_in, 0.2)
    for s in VOL_STEPS:
        click = np.sin(2 * np.pi * 2400 * tt(0.025)) * np.exp(-tt(0.025) * 220) * 0.35
        place(sfx, click, s)
    ris = tt(2.0)
    riser = lp(rng.standard_normal(len(ris)), 6000) * (ris / 2.0) ** 2.5 * 0.35
    place(sfx, riser, CUTS[1] - 2.0)
    imp = tt(1.6)
    boom = np.tanh(np.sin(2 * np.pi * np.cumsum(38 + 120 * np.exp(-imp * 12)) / SR) * np.exp(-imp * 2.2) * 2.5) * 0.8
    place(sfx, boom, CUTS[1])
    for c in CUTS[2:-1]:
        wl = tt(0.3)
        w = hp(rng.standard_normal(len(wl)), 900) * np.sin(np.pi * np.clip(wl / 0.3, 0, 1)) ** 3 * 0.18
        place(sfx, w, c - 0.18)

    # --- original track: 120 BPM, intro muffled "through the phone", drop at 5.75
    beat = 0.5
    music = np.zeros(N)
    chords = [[130.81, 155.56, 196.0], [116.54, 146.83, 174.61], [103.83, 130.81, 155.56], [98.0, 123.47, 146.83]]  # Cm Bb Ab G
    t0 = CUTS[1] - 8 * beat * 2  # start chords before the drop so the bar lines up
    k = 0
    tcur = t0
    while tcur < DUR:
        ch = chords[k % 4]
        d = 4 * beat
        x = tt(d)
        pad = sum(np.sin(2 * np.pi * f * x) + 0.4 * np.sin(2 * np.pi * f * 2.01 * x) for f in ch)
        pad *= np.minimum(1, x / 0.08) * np.exp(-x * 0.5) * 0.06
        if tcur >= -d:
            sig = pad
            if tcur < 0:
                sig = sig[int(-tcur * SR):]
            place(music, sig, max(tcur, 0))
        tcur += d
        k += 1
    pre = int(CUTS[1] * SR)
    music[:pre] = lp(music[:pre], 900)  # phone-speaker muffle during the hook
    # soft intro kick, every 2 beats
    kk = tt(0.35)
    kick = np.sin(2 * np.pi * np.cumsum(45 + 140 * np.exp(-kk * 30)) / SR) * np.exp(-kk * 8)
    t = CUTS[1] - 8 * beat
    while t < CUTS[1] - 0.01:
        place(music, kick * 0.35, t)
        t += 2 * beat
    # drop
    roots = [65.41, 58.27, 51.91, 49.0]
    bar = 0
    t = CUTS[1]
    while t < DUR - 0.05:
        r = roots[bar % 4]
        x = tt(4 * beat)
        b808 = np.tanh(np.sin(2 * np.pi * r * x) * 3) * np.exp(-x * 0.9) * 0.55
        place(music, lp(b808, 1200), t)
        for s in range(16):
            ts = t + s * beat / 4
            if s in (0, 6, 10):
                place(music, kick, ts, 0.9)
            if s in (4, 12):
                cl = hp(rng.standard_normal(int(0.2 * SR)), 1200) * np.exp(-tt(0.2) * 22) * 0.45
                place(music, cl, ts)
            hat = hp(rng.standard_normal(int(0.04 * SR)), 8000) * np.exp(-tt(0.04) * 90)
            place(music, hat, ts, 0.18 if s % 2 else 0.28)
        if bar % 2 == 1:
            for j in range(6):
                hat = hp(rng.standard_normal(int(0.03 * SR)), 8000) * np.exp(-tt(0.03) * 110)
                place(music, hat, t + 3.5 * beat + j * beat / 12, 0.2)
        # pluck melody
        mel = [523.25, 466.16, 392.0, 466.16, 415.3, 392.0, 311.13, 349.23]
        for j, f in enumerate(mel):
            x = tt(0.22)
            pl = (np.sin(2 * np.pi * f * x) + 0.3 * np.sin(4 * np.pi * f * x)) * np.exp(-x * 14) * 0.12
            place(music, pl, t + j * beat / 2)
        t += 4 * beat
        bar += 1
    fo = int(0.5 * SR)
    for buf in (sfx, music):
        buf[-fo:] *= np.linspace(1, 0, fo) ** 2

    def write(path, x):
        x = np.stack([x, x], 1)
        x = np.tanh(x / (np.max(np.abs(x)) + 1e-9) * 1.3) * 0.92
        with wave.open(path, 'wb') as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes((x * 32767).astype(np.int16).tobytes())

    write(sfx_out, sfx * 0.8)
    write(music_out, music + sfx * 0.6)
    print('audio written')


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'base':
        build_base(sys.argv[2], sys.argv[3])
    elif cmd == 'up':
        upscale(sys.argv[2], sys.argv[3], sys.argv[4])
    elif cmd == 'final':
        times = [float(x) for x in sys.argv[sys.argv.index('--times') + 1].split(',')] if '--times' in sys.argv else None
        final(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5], times)
    elif cmd == 'audio':
        build_audio(sys.argv[2], sys.argv[3])
