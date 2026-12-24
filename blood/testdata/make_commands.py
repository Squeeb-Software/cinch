#!/usr/bin/python3
"""Writes commands.json: what the Python version of Cinch answers for a spread of sources and
settings. command_tests.blood checks that the Blood version answers the same.

Usage: make_commands.py [CASES] > commands.json
"""
import json
import random
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import cinch  # noqa: E402


def probe(rng):
    w, h = rng.choice([(1920, 1080), (3840, 2160), (1080, 1920), (640, 480), (853, 481), (720, 576)])
    video = {"codec_type": "video", "codec_name": rng.choice(["h264", "hevc", "av1", "vp9", "mpeg2video", "prores"]),
             "width": w, "height": h, "pix_fmt": rng.choice(["yuv420p", "yuv420p10le", "yuv422p12le", "yuvj420p"])}
    if rng.random() < .4:
        video["sample_aspect_ratio"] = rng.choice(["1:1", "0:1", "64:45", "8:9", "N/A"])
    if rng.random() < .25:
        video["side_data_list"] = [{"side_data_type": "x"}, {"rotation": rng.choice([-90, 90, 180])}]
    elif rng.random() < .15:
        video["tags"] = {"rotate": rng.choice(["90", "270", "bad"])}
    if rng.random() < .3:
        video["duration"] = "61.25"
    streams = [video]
    if rng.random() < .2:
        streams.insert(0, {"codec_type": "video", "codec_name": "mjpeg", "width": 300, "height": 300,
                           "disposition": {"attached_pic": 1}})
    for _ in range(rng.choice([0, 1, 1, 2, 3])):
        a = {"codec_type": "audio", "codec_name": rng.choice(["aac", "opus", "ac3", "dts", "flac", "vorbis"]),
             "channels": rng.choice([1, 2, 6, 8])}
        if rng.random() < .6:
            a["bit_rate"] = str(rng.choice([96000, 128123, 448000, 1509000]))
        streams.append(a)
    for _ in range(rng.choice([0, 0, 1, 3])):
        streams.append({"codec_type": "subtitle",
                        "codec_name": rng.choice(["subrip", "ass", "mov_text", "hdmv_pgs_subtitle", "dvd_subtitle"])})
    if rng.random() < .2:
        streams.append({"codec_type": "attachment", "codec_name": "ttf"})
    fmt = {}
    if rng.random() < .9:
        fmt["duration"] = rng.choice(["12.480000", "5400.017000", "N/A"])
    if rng.random() < .8:
        fmt["size"] = str(rng.randrange(10**5, 10**10))
    if rng.random() < .6:
        fmt["bit_rate"] = str(rng.randrange(10**5, 10**8))
    return {"streams": streams, "format": fmt}


def main():
    rng = random.Random(1)
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 160
    cases = []
    for _ in range(count):
        data = probe(rng)
        info = cinch.parse_probe(data)
        vcodec = rng.choice(list(cinch.VCODECS))
        spec = cinch.VCODECS[vcodec]
        opts = dict(container=rng.choice(sorted(spec["containers"])), vcodec=vcodec,
                    quality=rng.randrange(spec.get("qmin", 0), spec["qmax"] + 1), speed=rng.randrange(5),
                    max_height=rng.choice([r[1] for r in cinch.RESOLUTIONS]),
                    audio=rng.choice([a[1] for a in cinch.AUDIO_MODES]), subs=rng.random() < .7,
                    no_bigger=rng.random() < .6, two_pass=rng.random() < .5)
        cinch.NO_HW_DECODE = {"av1"}
        strategies = cinch.strategies_for(info, opts)
        runs = []
        for strategy in strategies:
            for pass_no in ([1, 2] if cinch.uses_passes(opts) else [0]):
                runs.append({"strategy": strategy, "pass": pass_no, "label": cinch.strategy_label(strategy, vcodec),
                             "args": cinch.build_ffmpeg_args("/in/a b.mkv", "/out/a.part", info, opts, strategy,
                                                             pass_no, "/tmp/p/pass")})
        cases.append({"probe": data, "opts": opts, "problem": cinch.incompatibility(info, opts), "runs": runs})
    print("[" + ",\n".join(json.dumps(c, ensure_ascii=False, separators=(",", ":")) for c in cases) + "]")


main()
