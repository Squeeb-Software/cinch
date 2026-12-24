#!/usr/bin/env python3
"""Checks that decoders show exactly what the encoder thinks they do.

Encodes clips made by ffmpeg, at many sizes and quantisers, and compares each frame that libdav1d and
libaom decode with the encoder's own reconstruction. Needs ffmpeg with both decoders.

Usage: verify.py ./av1enc
"""
import concurrent.futures
import os
import subprocess
import sys
import tempfile

SOURCES = {
    "pattern": "testsrc2=s={}:r=30",
    "zoom": "mandelbrot=s={}:r=30:start_scale=0.5:end_scale=0.1:end_pts=60",
    "noise": "nullsrc=s={}:r=30,geq=lum='random(1)*255':cb='random(2)*255':cr='random(3)*255'",
}
# Source, size, frames, quantiser, frames between key frames.
CASES = [
    ("pattern", "352x288", 30, 1, 240), ("pattern", "352x288", 30, 60, 7), ("pattern", "352x288", 30, 255, 240),
    ("pattern", "1920x1080", 8, 110, 240), ("pattern", "4096x2160", 3, 110, 240), ("pattern", "322x246", 20, 90, 3),
    ("pattern", "16x16", 10, 40, 240), ("pattern", "64x64", 10, 120, 240), ("pattern", "66x130", 12, 30, 5),
    ("zoom", "640x360", 40, 20, 240), ("zoom", "640x360", 40, 110, 11), ("zoom", "638x358", 40, 200, 240),
    ("zoom", "1918x1078", 6, 150, 240), ("zoom", "200x1000", 10, 70, 240), ("noise", "258x194", 6, 3, 240),
    ("noise", "258x194", 6, 130, 3), ("noise", "352x288", 6, 250, 240),
]


def run(encoder, folder, number, case):
    source, size, frames, q, gop = case
    path = os.path.join(folder, str(number))
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", SOURCES[source].format(size), "-frames:v", str(frames),
                    "-pix_fmt", "yuv420p", path + ".y4m"], check=True)
    subprocess.run([encoder, "-q", str(q), "-g", str(gop), "--recon", path + ".yuv", path + ".y4m", path + ".ivf"],
                   check=True, stderr=subprocess.DEVNULL)
    with open(path + ".yuv", "rb") as f:
        expected = f.read()
    bad = []
    for decoder in ("libdav1d", "libaom-av1"):
        shown = subprocess.run(["ffmpeg", "-v", "error", "-c:v", decoder, "-i", path + ".ivf", "-fps_mode", "passthrough",
                                "-f", "rawvideo", "-pix_fmt", "yuv420p", "-"], stdout=subprocess.PIPE).stdout
        if not expected or shown != expected:
            bad.append(decoder)
    for end in (".y4m", ".yuv", ".ivf"):
        os.remove(path + end)
    return bad


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__.strip())
    encoder = os.path.abspath(sys.argv[1])
    failed = 0
    with tempfile.TemporaryDirectory() as folder, concurrent.futures.ThreadPoolExecutor(4) as pool:
        jobs = [pool.submit(run, encoder, folder, i, case) for i, case in enumerate(CASES)]
        for case, job in zip(CASES, jobs):
            bad = job.result()
            failed += bool(bad)
            print(("DIFFERS in " + " and ".join(bad)) if bad else "exact", *case)
    print(f"{len(CASES) - failed} of {len(CASES)} exact")
    sys.exit(failed > 0)


if __name__ == "__main__":
    main()
