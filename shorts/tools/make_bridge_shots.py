"""Make the 8 source clips (c0..c7) for the bridge version of the car reel, without new AI generations:
Ken Burns camera moves on the 4K bridge still + cuts / slow-motion from the bridge driving clip.

Usage: python3 make_bridge_shots.py still.png clip.mp4 out_dir
"""
import os
import subprocess
import sys

from PIL import Image

STILL, CLIP, OUT = sys.argv[1:4]
os.makedirs(OUT, exist_ok=True)
FPS, OW, OH = 30, 1080, 1920
img = Image.open(STILL).convert('RGB')
W, H = img.size                      # 2160x3840


def ease(x):
    x = min(max(x, 0), 1)
    return x * x * (3 - 2 * x)


def kenburns(name, dur, z0, z1, c0, c1):
    """Smooth sub-pixel push/pan: zoom z (1 = full frame) around centre c (x, y) in still pixels."""
    p = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{OW}x{OH}', '-r', str(FPS), '-i', '-',
                          '-c:v', 'libx264', '-crf', '12', '-pix_fmt', 'yuv420p', os.path.join(OUT, name + '.mp4')], stdin=subprocess.PIPE)
    n = int(dur * FPS)
    for i in range(n):
        k = ease(i / (n - 1))
        z = z0 + (z1 - z0) * k
        cx = c0[0] + (c1[0] - c0[0]) * k
        cy = c0[1] + (c1[1] - c0[1]) * k
        bw, bh = W / z, H / z
        x0 = min(max(cx - bw / 2, 0), W - bw)
        y0 = min(max(cy - bh / 2, 0), H - bh)
        p.stdin.write(img.resize((OW, OH), Image.LANCZOS, box=(x0, y0, x0 + bw, y0 + bh)).tobytes())
    p.stdin.close()
    p.wait()


car = (735, 2080)
kenburns('c0', 6.0, 1.0, 1.14, car, (car[0], car[1] - 40))            # hook: slow push on the car at the bridge
kenburns('c2', 3.0, 2.4, 3.1, (520, 2110), (560, 2120))                # headlight / front close-up push
kenburns('c4', 3.0, 2.2, 2.25, (420, 2130), (1050, 2110))              # slide across the front
kenburns('c6', 3.0, 1.35, 1.1, (1080, 1350), (900, 1900))              # tilt down from the bridge to the car

# from the driving clip
run = lambda *a: subprocess.run(['ffmpeg', '-v', 'error', '-y', *a], check=True)
run('-i', CLIP, '-vf', 'fps=30', '-an', '-c:v', 'libx264', '-crf', '12', '-pix_fmt', 'yuv420p', os.path.join(OUT, 'c1.mp4'))   # charge
run('-i', CLIP, '-vf', 'fps=30', '-an', '-c:v', 'libx264', '-crf', '12', '-pix_fmt', 'yuv420p', os.path.join(OUT, 'c5.mp4'))   # mid approach
run('-i', CLIP, '-vf', 'fps=30', '-an', '-c:v', 'libx264', '-crf', '12', '-pix_fmt', 'yuv420p', os.path.join(OUT, 'c7.mp4'))   # dust + end
# slow-motion pass (0.5x, motion-interpolated)
run('-ss', '4.05', '-t', '1.0', '-i', CLIP, '-vf', "setpts=2.0*PTS,minterpolate=fps=30:mi_mode=mci:mc_mode=aobmc:vsbmc=1",
    '-an', '-c:v', 'libx264', '-crf', '12', '-pix_fmt', 'yuv420p', os.path.join(OUT, 'c3.mp4'))
print('shots ready')
