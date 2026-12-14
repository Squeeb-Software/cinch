#!/usr/bin/python3
"""Cinch - drag & drop videos, batch-encode them with ffmpeg.

H.264/HEVC are encoded on an NVIDIA GPU (NVENC); AV1/VP9 on the CPU (SVT-AV1 /
libvpx) unless the GPU can encode AV1; MPEG-2 for DVDs on the CPU. Output to
MP4, MKV, WebM, MOV or DVD-Video MPEG-2 program streams.

Requires: python3-gi, gir1.2-gtk-3.0, ffmpeg; an NVIDIA GPU + driver for NVENC.

Copyright (C) 2026 Libre Life
SPDX-License-Identifier: GPL-3.0-or-later
"""

import configparser
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango, PangoCairo  # noqa: E402

APP_NAME = "Cinch"
__version__ = "1.1.0"

VIDEO_EXTS = {
    ".mp4", ".m4v", ".mkv", ".mov", ".avi", ".wmv", ".flv", ".webm", ".mpg", ".mpeg",
    ".m2ts", ".mts", ".ts", ".vob", ".3gp", ".3g2", ".ogv", ".divx", ".xvid", ".asf",
    ".rm", ".rmvb", ".f4v", ".dv", ".mxf", ".y4m",
}

TEXT_SUBS = {"subrip", "srt", "ass", "ssa", "mov_text", "webvtt", "text"}

# ---- output containers -----------------------------------------------------
# audio:   codec used when audio has to be re-encoded
# copy_ok: audio codecs that can be copied in untouched (None = anything)
# video:   video codecs this container can hold when copying (None = anything)
CONTAINERS = {
    "mp4": {"label": "MP4", "fmt": "mp4", "ext": ".mp4", "audio": "aac",
            "copy_ok": {"aac", "mp3", "ac3", "eac3", "alac", "opus", "flac"},
            "video": {"h264", "hevc", "av1", "vp9", "mpeg4", "mpeg2video"}},
    "mkv": {"label": "MKV", "fmt": "matroska", "ext": ".mkv", "audio": "aac",
            "copy_ok": None, "video": None},
    "webm": {"label": "WebM", "fmt": "webm", "ext": ".webm", "audio": "libopus",
             "copy_ok": {"opus", "vorbis"}, "video": {"vp8", "vp9", "av1"}},
    "mov": {"label": "MOV", "fmt": "mov", "ext": ".mov", "audio": "aac",
            "copy_ok": {"aac", "mp3", "alac", "ac3", "pcm_s16le", "pcm_s24le"},
            "video": {"h264", "hevc", "prores", "mpeg4", "mjpeg"}},
    "dvd": {"label": "DVD (MPEG-2 .mpg)", "fmt": "dvd", "ext": ".mpg", "audio": "ac3",
            "copy_ok": {"ac3"}, "video": {"mpeg2video"}},
}

# ---- video encoders --------------------------------------------------------
# kind: nvenc (GPU) | cpu | copy.  q = default quality; qmin/qmax/qstep = its scale.
# two_pass: "multipass" (NVENC's built-in, one ffmpeg run) | "passes" (two ffmpeg runs) | None
# dvd: the DVD-Video standard this encoder produces (720×480 NTSC or 720×576 PAL)
VCODECS = {
    "h264_nvenc": {"label": "H.264 · NVIDIA GPU", "kind": "nvenc", "q": 23, "qmax": 51,
                   "containers": {"mp4", "mkv", "mov"}, "ten_bit": False, "two_pass": "multipass"},
    "hevc_nvenc": {"label": "HEVC / H.265 · NVIDIA GPU", "kind": "nvenc", "q": 26, "qmax": 51,
                   "containers": {"mp4", "mkv", "mov"}, "ten_bit": True, "two_pass": "multipass"},
    "av1_nvenc": {"label": "AV1 · NVIDIA GPU", "kind": "nvenc", "q": 30, "qmax": 51,
                  "containers": {"mp4", "mkv", "webm"}, "ten_bit": True, "two_pass": "multipass"},
    "libsvtav1": {"label": "AV1 · CPU (SVT-AV1)", "kind": "cpu", "q": 32, "qmax": 63,
                  "containers": {"mp4", "mkv", "webm"}, "ten_bit": True, "two_pass": None},
    "libvpx-vp9": {"label": "VP9 · CPU (libvpx)", "kind": "cpu", "q": 33, "qmax": 63,
                   "containers": {"mp4", "mkv", "webm"}, "ten_bit": False, "two_pass": "passes"},
    "mpeg2_ntsc": {"label": "MPEG-2 · DVD NTSC (720×480, 29.97 fps)", "kind": "cpu",
                   "q": 6000, "qmin": 2000, "qmax": 8000, "qstep": 100,
                   "containers": {"dvd"}, "ten_bit": False, "two_pass": "passes", "dvd": "ntsc"},
    "mpeg2_pal": {"label": "MPEG-2 · DVD PAL (720×576, 25 fps)", "kind": "cpu",
                  "q": 6000, "qmin": 2000, "qmax": 8000, "qstep": 100,
                  "containers": {"dvd"}, "ten_bit": False, "two_pass": "passes", "dvd": "pal"},
    "copy": {"label": "Copy video – no re-encode (remux)", "kind": "copy", "q": 0, "qmax": 0,
             "containers": set(CONTAINERS), "ten_bit": False, "two_pass": None},
}
DVD_HINT = ("Video bitrate, kbit/s. 6000 ≈ 1 h 35 min per 4.7 GB disc, "
            "4500 ≈ 2 h 5 min, 3500 ≈ 2 h 35 min.")
QUALITY_HINT = {
    "nvenc": "CQ: lower = better & bigger. ~19–23 near-transparent, 26–30 smaller.",
    "libsvtav1": "CRF: lower = better & bigger. ~24–30 high quality, 32–38 smaller.",
    "libvpx-vp9": "CRF: lower = better & bigger. ~28–33 high quality, 35–40 smaller.",
    "mpeg2_ntsc": DVD_HINT,
    "mpeg2_pal": DVD_HINT,
}

SPEEDS = ["Fastest", "Fast", "Balanced", "Slow", "Slowest"]
SPEED_VALUES = {
    "nvenc": ["p1", "p3", "p5", "p6", "p7"],
    "libsvtav1": ["12", "10", "8", "6", "4"],
    "libvpx-vp9": ["5", "4", "3", "2", "1"],
    # MPEG-2: how hard the encoder searches (macroblock decision, trellis, motion compare)
    "mpeg2_ntsc": [0, 1, 2, 3, 4],
    "mpeg2_pal": [0, 1, 2, 3, 4],
}

RESOLUTIONS = [("Keep original", 0), ("2160p (4K)", 2160), ("1440p", 1440),
               ("1080p", 1080), ("720p", 720), ("480p", 480)]
AUDIO_MODES = [
    ("Stereo (AAC; Opus for WebM) – most compatible", "stereo"),
    ("Re-encode, keep channel layout", "keep"),
    ("Copy original audio when possible", "copy"),
    ("No audio", "none"),
]

BUILTIN_PRESETS = {
    "MP4 · H.264 – plays everywhere":
        dict(container="mp4", vcodec="h264_nvenc", quality=23, speed=2, max_height=0,
             audio="stereo", subs=True, no_bigger=True, two_pass=False),
    "MP4 · HEVC – about half the size":
        dict(container="mp4", vcodec="hevc_nvenc", quality=26, speed=2, max_height=0,
             audio="stereo", subs=True, no_bigger=True, two_pass=False),
    "MP4 · AV1 – small, GPU":
        dict(container="mp4", vcodec="av1_nvenc", quality=30, speed=2, max_height=0,
             audio="stereo", subs=True, no_bigger=True, two_pass=False),
    "MP4 · 720p – small for sharing":
        dict(container="mp4", vcodec="h264_nvenc", quality=26, speed=2, max_height=720,
             audio="stereo", subs=False, no_bigger=True, two_pass=False),
    "MKV · HEVC – keeps all audio & subtitles":
        dict(container="mkv", vcodec="hevc_nvenc", quality=24, speed=3, max_height=0,
             audio="copy", subs=True, no_bigger=True, two_pass=False),
    "WebM · AV1 – smallest files (CPU)":
        dict(container="webm", vcodec="libsvtav1", quality=32, speed=2, max_height=0,
             audio="stereo", subs=True, no_bigger=True, two_pass=False),
    "MKV · AV1 – archive, keeps everything (CPU)":
        dict(container="mkv", vcodec="libsvtav1", quality=28, speed=3, max_height=0,
             audio="copy", subs=True, no_bigger=True, two_pass=False),
    "WebM · VP9 – for web browsers (CPU)":
        dict(container="webm", vcodec="libvpx-vp9", quality=33, speed=2, max_height=0,
             audio="stereo", subs=True, no_bigger=True, two_pass=False),
    "DVD · NTSC – for DVD players (US, Japan…)":
        dict(container="dvd", vcodec="mpeg2_ntsc", quality=6000, speed=3, max_height=0,
             audio="keep", subs=False, no_bigger=False, two_pass=True),
    "DVD · PAL – for DVD players (Europe, Australia…)":
        dict(container="dvd", vcodec="mpeg2_pal", quality=6000, speed=3, max_height=0,
             audio="keep", subs=False, no_bigger=False, two_pass=True),
    "Remux to MKV – no re-encode, instant":
        dict(container="mkv", vcodec="copy", quality=0, speed=2, max_height=0,
             audio="copy", subs=True, no_bigger=False, two_pass=False),
    "Remux to MP4 – no re-encode, instant":
        dict(container="mp4", vcodec="copy", quality=0, speed=2, max_height=0,
             audio="copy", subs=True, no_bigger=False, two_pass=False),
}
PRESET_KEYS = ("container", "vcodec", "quality", "speed", "max_height", "audio", "subs", "no_bigger",
               "two_pass")

# Encoding strategies, tried in order until one succeeds.
#   gpu : decode + scale on the GPU (NVENC encoders only; fastest)
#   hyb : GPU decode where possible, CPU filters
#   cpu : CPU decode + filters (handles anything ffmpeg can read)
HW_MODES = ("gpu", "hyb")

# Source codecs the GPU turned out not to decode (e.g. AV1 on pre-RTX-30 cards).
# Filled in at runtime so later files with that codec go straight to CPU decoding.
NO_HW_DECODE = set()
HW_DECODE_ERRORS = ("doesn't support hardware accelerated", "Hardware is lacking",
                    "hwaccel initialisation returned error")
# A GPU-decode encode that makes no progress for this long is killed and retried
# in the next, more compatible mode. CPU encoders (slow, long lookahead) get longer.
STALL_SECONDS = 60
STALL_SECONDS_CPU_ENCODER = 600


def detect_encoders():
    """Return the set of VCODECS keys usable on this machine, plus an NVENC error (or "")."""
    try:
        listing = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True,
                                 text=True, timeout=20).stdout
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return {"copy"}, "ffmpeg is not installed (sudo apt install ffmpeg)"
    avail = {"copy"} | {k for k in ("libsvtav1", "libvpx-vp9") if f" {k} " in listing}
    if " mpeg2video " in listing and " ac3 " in listing:
        avail |= {"mpeg2_ntsc", "mpeg2_pal"}
    nvenc_err = ""
    for enc in ("h264_nvenc", "hevc_nvenc", "av1_nvenc"):
        if f" {enc} " not in listing:
            continue
        try:
            r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                                "-i", "color=black:s=256x256:d=0.1", "-c:v", enc, "-f", "null", "-"],
                               capture_output=True, text=True, timeout=20)
        except subprocess.TimeoutExpired:
            continue
        if r.returncode == 0:
            avail.add(enc)
        elif enc == "h264_nvenc":
            nvenc_err = r.stderr.strip().splitlines()[-1] if r.stderr.strip() else "unknown error"
    if "h264_nvenc" not in avail and not nvenc_err:
        nvenc_err = "this ffmpeg build has no NVENC support"
    return avail, nvenc_err


def fmt_time(sec):
    if sec is None or sec < 0:
        return "–"
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def fmt_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def _num(v):
    try:
        v = float(v)
        return v if v > 0 else None
    except (TypeError, ValueError):
        return None


def audio_plan(info, opts):
    """Per audio stream: (ffmpeg codec, bitrate in bits/s or None for copy, est. bits/s)."""
    mode = opts["audio"]
    cont = CONTAINERS[opts["container"]]
    target = cont["audio"]
    opus = target == "libopus"
    plan = []
    for codec, ch, src_bps in zip(info["audio_codecs"], info["audio_channels"], info["audio_bps"]):
        if mode == "none":
            break
        if mode == "copy" and (cont["copy_ok"] is None or codec in cont["copy_ok"]):
            plan.append(("copy", None, src_bps or 160_000))
            continue
        if target == "ac3":  # DVD: AC-3 at most 5.1, 448 kbit/s
            br = 192_000 if mode == "stereo" or ch <= 2 else 448_000
        elif mode == "stereo":
            br = 128_000 if opus else 192_000
        else:  # keep channels (also the fallback for copy)
            br = (min(510, max(96, 48 * ch)) if opus else min(512, max(96, 64 * ch))) * 1000
        plan.append((target, br, br))
    return plan


def video_bitrate_cap(info, opts):
    """Max video bitrate (bits/s) that keeps the output no bigger than the source, or None."""
    if not opts.get("no_bigger") or not info.get("total_bps") or opts["vcodec"] == "copy":
        return None
    audio_out = sum(est for _c, _b, est in audio_plan(info, opts))
    # ~3% headroom for container overhead and VBR overshoot.
    return int(max(150_000, info["total_bps"] * 0.97 - audio_out))


def parse_probe(data):
    """Extract what we need from ffprobe JSON output."""
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    subs = [s for s in streams if s.get("codec_type") == "subtitle"]
    dur = None
    for src in (data.get("format", {}), video or {}):
        try:
            dur = float(src["duration"])
            break
        except (KeyError, TypeError, ValueError):
            pass
    fmt = data.get("format", {})
    total_bps = _num(fmt.get("bit_rate"))
    if not total_bps and dur and _num(fmt.get("size")):
        total_bps = _num(fmt.get("size")) * 8 / dur
    rotation = 0
    if video:
        for sd in video.get("side_data_list", []) or []:
            if "rotation" in sd:
                try:
                    rotation = int(float(sd["rotation"]))
                except (TypeError, ValueError):
                    pass
        try:
            rotation = rotation or int(video.get("tags", {}).get("rotate", 0))
        except (TypeError, ValueError):
            pass
    return {
        "duration": dur,
        "video": video,
        "vcodec": (video or {}).get("codec_name", ""),
        "audio_codecs": [a.get("codec_name", "") for a in audio],
        "audio_channels": [int(a.get("channels") or 2) for a in audio],
        "audio_bps": [_num(a.get("bit_rate")) for a in audio],
        "sub_codecs": [s.get("codec_name", "") for s in subs],
        "has_attachments": any(s.get("codec_type") == "attachment" for s in streams),
        "total_bps": total_bps,
        "width": (video or {}).get("width"),
        "height": (video or {}).get("height"),
        "pix_fmt": (video or {}).get("pix_fmt", ""),
        "rotation": rotation,
    }


def incompatibility(info, opts):
    """A human-readable reason this file can't be produced with these settings, or None."""
    if opts["vcodec"] == "copy":
        allowed = CONTAINERS[opts["container"]]["video"]
        if allowed is not None and info["vcodec"] not in allowed:
            return (f"Can't remux {info['vcodec']} video into "
                    f"{CONTAINERS[opts['container']]['label']} – use MKV or a re-encoding preset")
    return None


def subtitle_plan(info, opts):
    """List of (input subtitle index, output codec) to keep."""
    if not opts.get("subs"):
        return []
    container = opts["container"]
    if container == "dvd":
        return []
    plan = []
    for i, c in enumerate(info["sub_codecs"]):
        if container == "mkv":
            plan.append((i, "srt" if c == "mov_text" else "copy"))
        elif c in TEXT_SUBS:  # image subs (DVD/Blu-ray) can't go in MP4/MOV/WebM
            plan.append((i, "webvtt" if container == "webm" else "mov_text"))
    return plan


def uses_passes(opts):
    """True if these settings encode in two separate ffmpeg runs."""
    return bool(opts.get("two_pass")) and VCODECS[opts["vcodec"]]["two_pass"] == "passes"


def dvd_filter(info, standard):
    """Video filter that fits any picture into a DVD frame: square pixels first, then
    letter/pillarbox into a 16:9 or 4:3 canvas, then squeeze to the DVD frame size."""
    w, h = info["width"] or 16, info["height"] or 9
    try:
        num, den = (int(x) for x in str(info["video"].get("sample_aspect_ratio", "1:1")).split(":"))
        sar = num / den if num > 0 and den > 0 else 1
    except (ValueError, AttributeError):
        sar = 1
    if info.get("rotation") and abs(info["rotation"]) % 180 == 90:
        w, h = h, w
    wide = w * sar / h > 1.55  # between 4:3 (1.33) and 16:9 (1.78)
    cw, ch = (1024, 576) if wide else (768, 576)
    fh = 480 if standard == "ntsc" else 576
    return (f"scale=w='trunc(iw*sar/2)*2':h=ih,setsar=1,"
            f"scale={cw}:{ch}:force_original_aspect_ratio=decrease:flags=lanczos,"
            f"pad={cw}:{ch}:(ow-iw)/2:(oh-ih)/2,"
            f"scale=720:{fh}:flags=lanczos,setdar={'16/9' if wide else '4/3'},format=yuv420p")


def build_ffmpeg_args(src, dst, info, opts, strategy, pass_no=0, passlog=None):
    """Return the ffmpeg argument list for one encode attempt.

    pass_no is 0 for a normal encode, or 1/2 for the passes of a two-pass encode;
    pass 1 only analyses the video and writes its statistics to passlog."""
    vc = opts["vcodec"]
    spec = VCODECS[vc]
    kind = spec["kind"]
    container = opts["container"]
    dvd = spec.get("dvd")
    ten_bit = any(t in info["pix_fmt"] for t in ("10", "12"))
    keep_10bit = spec["ten_bit"] and ten_bit
    max_h = opts["max_height"]  # limit applies to the short side, so portrait videos work too
    w, h = info["width"] or 0, info["height"] or 0
    need_scale = kind != "copy" and not dvd and bool(max_h) and min(w, h) > max_h

    args = ["-hide_banner", "-nostdin", "-y", "-loglevel", "error",
            "-progress", "pipe:1", "-nostats"]
    if strategy == "gpu":
        args += ["-hwaccel", "cuda", "-hwaccel_output_format", "cuda"]
    elif strategy == "hyb":
        args += ["-hwaccel", "cuda"]
    if strategy in HW_MODES:
        # Without this, a GPU that can't decode the source (e.g. AV1 on an
        # RTX 20xx) makes ffmpeg reject every frame and never exit.
        args += ["-xerror"]
    args += ["-i", src, "-map", "0:V:0"]
    first_pass = pass_no == 1
    if opts["audio"] != "none" and not first_pass:
        args += ["-map", "0:a?"]
    subs = [] if first_pass else subtitle_plan(info, opts)
    for i, _c in subs:
        args += ["-map", f"0:s:{i}"]
    attachments = (container == "mkv" and opts.get("subs") and info.get("has_attachments")
                   and not first_pass)
    if attachments:
        args += ["-map", "0:t?"]  # fonts for styled (ASS) subtitles

    # ---- video
    if kind == "copy":
        args += ["-c:v", "copy"]
    else:
        if kind == "nvenc":
            pix = "p010le" if keep_10bit else "yuv420p"
        else:
            pix = "yuv420p10le" if keep_10bit else "yuv420p"
        if dvd:
            vf = dvd_filter(info, dvd)
        elif strategy == "gpu":
            if need_scale:
                dims = f"w=-2:h={max_h}" if w >= h else f"w={max_h}:h=-2"
                vf = f"scale_cuda={dims}:interp_algo=lanczos:format={pix}"
            else:
                vf = f"scale_cuda=format={pix}"
        else:
            # Runs after autorotation, so decide orientation from the frame itself.
            if need_scale:
                scale = (f"scale=w='if(gte(iw,ih),-2,trunc(min(iw,{max_h})/2)*2)'"
                         f":h='if(gte(iw,ih),trunc(min(ih,{max_h})/2)*2,-2)':flags=lanczos")
            else:
                scale = "scale=w=trunc(iw/2)*2:h=trunc(ih/2)*2"
            vf = f"{scale},format={pix}"
        args += ["-vf", vf]

        q = str(opts["quality"])
        speed = SPEED_VALUES["nvenc" if kind == "nvenc" else vc][opts["speed"]]
        cap = video_bitrate_cap(info, opts)
        if kind == "nvenc":
            args += ["-c:v", vc, "-preset", speed, "-tune", "hq", "-rc", "vbr", "-cq", q,
                     "-b:v", "0", "-spatial-aq", "1", "-rc-lookahead", "32"]
            if opts.get("two_pass"):
                # NVENC's two-pass: a full-resolution first pass inside the same encode.
                args += ["-multipass", "fullres"]
            if vc != "av1_nvenc":
                args += ["-temporal-aq", "1", "-bf", "3", "-b_ref_mode", "middle"]
            if cap:
                # Quality mode still decides the bitrate; this only stops it going over the source's.
                args += ["-maxrate", str(cap), "-bufsize", str(cap * 2)]
            if vc == "h264_nvenc":
                args += ["-profile:v", "high"]
            elif vc == "hevc_nvenc" and keep_10bit:
                args += ["-profile:v", "main10"]
        elif vc == "libsvtav1":
            args += ["-c:v", "libsvtav1", "-preset", speed, "-crf", q, "-g", "240"]
            if cap:
                args += ["-maxrate", str(cap), "-bufsize", str(cap * 2)]
        elif vc == "libvpx-vp9":
            # With -b:v set, libvpx uses constrained quality: CRF with that bitrate as a ceiling.
            args += ["-c:v", "libvpx-vp9", "-deadline", "good", "-cpu-used", speed,
                     "-row-mt", "1", "-tile-columns", "2", "-auto-alt-ref", "1",
                     "-lag-in-frames", "25", "-crf", q, "-b:v", str(cap or 0)]
        elif dvd:
            # -target sets the DVD-Video essentials: MPEG-2 MP@ML, frame size and rate,
            # GOP length, 9.8 Mbit/s mux limit and the VOB-compatible program stream.
            kbps = int(opts["quality"])
            if cap:
                kbps = max(1500, min(kbps, cap // 1000))
            args += ["-target", f"{dvd}-dvd", "-c:v", "mpeg2video",
                     "-b:v", f"{kbps}k", "-maxrate", "9000k", "-minrate", "0",
                     "-bufsize", "1835k", "-dc", "10"]
            effort = speed
            if effort >= 1:
                args += ["-mbd", "rd"]
            if effort >= 2:
                args += ["-trellis", "1", "-cmp", "2", "-subcmp", "2"]
            if effort >= 3:
                args += ["-mpv_flags", "+mv0", "-last_pred", "2"]
            if effort >= 4:
                args += ["-precmp", "2", "-dia_size", "2", "-pre_dia_size", "2"]
        if pass_no:
            args += ["-pass", str(pass_no), "-passlogfile", passlog]
        if vc == "hevc_nvenc" and container in ("mp4", "mov"):
            args += ["-tag:v", "hvc1"]  # needed for Apple devices to play HEVC

    if first_pass:
        # Pass 1 only gathers statistics about the video; nothing is written.
        return args + ["-an", "-sn", "-dn", "-f", "null", os.devnull]

    # ---- audio
    for i, (acodec, br, _est) in enumerate(audio_plan(info, opts)):
        args += [f"-c:a:{i}", acodec]
        if acodec == "ac3":
            args += [f"-ar:a:{i}", "48000"]  # DVD audio is always 48 kHz
            if opts["audio"] != "stereo" and info["audio_channels"][i] > 6:
                args += [f"-ac:a:{i}", "6"]  # AC-3 tops out at 5.1
        if br:
            args += [f"-b:a:{i}", str(br)]
            if acodec == "libopus" and opts["audio"] != "stereo":
                # libopus rejects some layouts (e.g. "5.1(side)") unless normalised.
                args += [f"-filter:a:{i}", "aformat=channel_layouts=7.1|5.1|stereo|mono"]
    if opts["audio"] == "stereo" and info["audio_codecs"]:
        args += ["-ac", "2"]

    # ---- subtitles & the rest
    if subs:
        for j, (_i, scodec) in enumerate(subs):
            args += [f"-c:s:{j}", scodec]
    else:
        args += ["-sn"]
    if attachments:
        args += ["-c:t", "copy"]
    args += ["-dn", "-map_metadata", "0"]
    if container != "dvd":
        args += ["-map_chapters", "0"]
    if container in ("mp4", "mov"):
        args += ["-movflags", "+faststart"]
    args += ["-f", CONTAINERS[container]["fmt"], dst]
    return args


def strategies_for(info, opts):
    kind = VCODECS[opts["vcodec"]]["kind"]
    if kind == "copy":
        return ["cpu"]
    if info["vcodec"] in NO_HW_DECODE:
        return ["cpu"]
    if kind == "cpu":
        return ["hyb", "cpu"]
    # Rotated phone videos need CPU-side autorotation; skip the full-GPU path.
    return ["hyb", "cpu"] if info["rotation"] else ["gpu", "hyb", "cpu"]


def strategy_label(strategy, vcodec):
    kind = VCODECS[vcodec]["kind"]
    if kind == "copy":
        return " (remux)"
    if kind == "cpu":
        return {"hyb": " (GPU decode, CPU encode)", "cpu": " (CPU)"}.get(strategy, "")
    return {"gpu": " (GPU)", "hyb": " (GPU+CPU)", "cpu": " (CPU decode)"}.get(strategy, "")


def unique_output(src, out_dir, suffix, reserved, ext):
    stem = Path(src).stem + suffix
    cand = Path(out_dir) / f"{stem}{ext}"
    n = 1
    while cand.exists() or str(cand) in reserved or cand.resolve() == Path(src).resolve():
        cand = Path(out_dir) / f"{stem} ({n}){ext}"
        n += 1
    return str(cand)


def disp(s):
    """A path as text GTK can show (undecodable bytes become �)."""
    return s.encode("utf-8", "surrogateescape").decode("utf-8", "replace")


# ---- settings ----------------------------------------------------------------
CONFIG_DIR = Path(GLib.get_user_config_dir()) / "cinch"
CONFIG_FILE = CONFIG_DIR / "settings.json"
OLD_QT_CONFIG = Path(GLib.get_user_config_dir()) / "nvencoder" / "nvencoder.conf"


class Settings:
    """Small JSON settings store. On first run it imports the Qt version's settings."""

    def __init__(self):
        self.data = {}
        try:
            self.data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.data = self._import_qt()
        except (OSError, ValueError):
            pass
        if not isinstance(self.data, dict):
            self.data = {}

    @staticmethod
    def _import_qt():
        cp = configparser.ConfigParser(interpolation=None)
        cp.optionxform = str
        try:
            cp.read(OLD_QT_CONFIG, encoding="utf-8")
        except (configparser.Error, UnicodeDecodeError):
            return {}
        if not cp.has_section("General"):
            return {}
        unescape = {"n": "\n", "t": "\t", "r": "\r"}
        keep = {"current", "user_presets", "parallel", "out_custom", "out_dir", "suffix",
                "autostart", "last_dir"}
        out = {}
        for k, v in cp.items("General"):
            if k not in keep:
                continue
            if len(v) >= 2 and v[0] == v[-1] == '"':
                v = re.sub(r"\\(.)", lambda m: unescape.get(m.group(1), m.group(1)), v[1:-1])
            if k in ("current", "user_presets"):
                try:
                    v = json.loads(v)
                except ValueError:
                    continue
            elif v in ("true", "false"):
                v = v == "true"
            out[k] = v
        return out

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value):
        self.data[key] = value
        self.save()

    def save(self):
        try:
            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            tmp = CONFIG_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, CONFIG_FILE)
        except OSError:
            pass


# ---- child processes -----------------------------------------------------------
class Proc:
    """A child process whose output is delivered through the GLib main loop.

    on_exit(code) runs once, after the process has exited *and* both pipes are
    drained, so no output is ever lost. code is -1 if it was killed by a signal.
    Raises GLib.Error if the program can't be started.
    """

    def __init__(self, argv, on_stdout=None, on_stderr=None, on_exit=None, env=None):
        launcher = Gio.SubprocessLauncher.new(
            Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE)
        for k, v in (env or {}).items():
            launcher.setenv(k, v, True)
        self.cb = {"out": on_stdout, "err": on_stderr, "exit": on_exit}
        self.code = None
        self._pending = 3
        self.sp = launcher.spawnv(argv)
        self._read(self.sp.get_stdout_pipe(), "out")
        self._read(self.sp.get_stderr_pipe(), "err")
        self.sp.wait_async(None, self._exited)

    def _read(self, stream, which):
        stream.read_bytes_async(65536, GLib.PRIORITY_DEFAULT, None, self._got, which)

    def _got(self, stream, res, which):
        try:
            data = stream.read_bytes_finish(res).get_data()
        except GLib.Error:
            data = b""
        if data:
            if self.cb[which]:
                self.cb[which](data)
            self._read(stream, which)
        else:
            self._one_done()

    def _exited(self, sp, res):
        try:
            sp.wait_finish(res)
        except GLib.Error:
            pass
        self.code = sp.get_exit_status() if sp.get_if_exited() else -1
        self._one_done()

    def _one_done(self):
        self._pending -= 1
        if self._pending == 0 and self.cb["exit"]:
            cb = self.cb["exit"]
            self.detach()
            cb(self.code)

    def detach(self):
        """Stop delivering output and the exit notification."""
        self.cb = dict.fromkeys(self.cb)

    def kill(self, detach=True):
        if detach:
            self.detach()
        self.sp.force_exit()


# ---- one file in the queue -------------------------------------------------------
class Job:
    QUEUED, PROBING, RUNNING, DONE, FAILED, CANCELLED = range(6)
    STATUS_TEXT = ["Queued", "Probing…", "Encoding", "Done", "Failed", "Cancelled"]

    def __init__(self, src):
        self.src = src
        self.dst = None
        self.tmp = None
        self.state = Job.QUEUED
        self.info = None
        self.progress = 0.0
        self.speed = ""
        self.eta = None
        self.message = ""
        self.log = []
        self.proc = None
        self.opts = None
        self.strategies = []
        self.strategy = None
        self.pass_no = 0      # 0 = single pass, else 1 or 2
        self.passdir = None   # temporary folder for the two-pass statistics
        self.started_at = None
        self.elapsed = None
        self._buf = b""
        self._errbuf = b""
        self._last_advance = 0.0
        self._last_out_time = -1
        self._hw_decode_failed = False
        self._watchdog = 0
        self.on_changed = lambda job: None
        self.on_finished = lambda job: None

    # ---- lifecycle -------------------------------------------------------
    def _spawn(self, argv, **kw):
        try:
            return Proc(argv, **kw)
        except GLib.Error:
            self._fail("Could not start ffmpeg/ffprobe – is it installed?")
            return None

    def start(self, dst, opts):
        self.dst = dst
        self.opts = opts
        self.state = Job.PROBING
        self.progress = 0.0
        self.log = []
        self.message = ""
        self.started_at = time.time()
        self.on_changed(self)
        out, err = bytearray(), bytearray()
        self.proc = self._spawn(
            ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", self.src],
            on_stdout=out.extend, on_stderr=err.extend,
            on_exit=lambda code: self._probe_done(code, bytes(out), bytes(err)))

    def _probe_done(self, code, out, err):
        if self.state != Job.PROBING:
            return
        out = out.decode(errors="replace")
        err = err.decode(errors="replace")
        try:
            self.info = parse_probe(json.loads(out or "{}"))
        except json.JSONDecodeError:
            self.info = None
        if code != 0 or not self.info or not self.info["video"]:
            self.log.append(err.strip())
            self._fail("Not a readable video file" if not err.strip() else err.strip().splitlines()[-1])
            return
        problem = incompatibility(self.info, self.opts)
        if problem:
            self._fail(problem)
            return
        self.strategies = strategies_for(self.info, self.opts)
        self._run_next_strategy()

    def _run_next_strategy(self):
        self.strategy = self.strategies.pop(0)
        self.pass_no = 1 if uses_passes(self.opts) else 0
        self._run_pass()

    def _run_pass(self):
        self.state = Job.RUNNING
        self.progress = 0.5 if self.pass_no == 2 else 0.0
        self._buf = b""
        self._errbuf = b""
        self._last_advance = time.time()
        self._last_out_time = -1
        self.tmp = self.dst + ".part"
        passlog = None
        if self.pass_no:
            if not self.passdir:
                try:
                    self.passdir = tempfile.mkdtemp(prefix="cinch-2pass-")
                except OSError as ex:
                    self._fail(f"Can't create a folder for two-pass statistics: {ex}")
                    return
            passlog = os.path.join(self.passdir, "pass")
            self.log.append(f"-- two-pass encode: pass {self.pass_no} of 2 --")
        args = build_ffmpeg_args(self.src, self.tmp, self.info, self.opts, self.strategy,
                                 self.pass_no, passlog)
        self._hw_decode_failed = False
        self.log.append(f"$ ffmpeg {' '.join(args)}")
        self.proc = self._spawn(["ffmpeg"] + args, on_stdout=self._on_progress,
                                on_stderr=self._on_stderr, on_exit=self._encode_done,
                                env={"SVT_LOG": "1"})  # SVT-AV1: errors only, not its config banner
        if not self.proc:
            return
        if self.strategy in HW_MODES:
            self._stop_watchdog()
            self._watchdog = GLib.timeout_add(2000, self._check_stall)
        self.on_changed(self)

    def _stop_watchdog(self):
        if self._watchdog:
            GLib.source_remove(self._watchdog)
            self._watchdog = 0

    def _check_stall(self):
        if self.state != Job.RUNNING or self.strategy not in HW_MODES:
            self._watchdog = 0
            return False
        limit = (STALL_SECONDS_CPU_ENCODER if VCODECS[self.opts["vcodec"]]["kind"] == "cpu"
                 else STALL_SECONDS)
        if time.time() - self._last_advance > limit:
            self._watchdog = 0
            self.log.append(f"-- no progress for {limit}s in '{self.strategy}' mode, giving up on it --")
            self.proc.kill(detach=False)  # _encode_done then moves on to the next mode
            return False
        return True

    def _on_stderr(self, data):
        self._errbuf += data
        *lines, self._errbuf = self._errbuf.split(b"\n")
        self._add_log_lines(lines)

    def _add_log_lines(self, lines):
        txt = b"\n".join(lines).decode(errors="replace")
        if any(e in txt for e in HW_DECODE_ERRORS):
            self._hw_decode_failed = True
        for line in txt.splitlines():
            line = line.rstrip()
            if line and (not self.log or line != self.log[-1]):  # skip repeated spam
                self.log.append(line)
        if len(self.log) > 400:
            # Trim old ffmpeg output but keep our own "$ ..." / "-- ..." notes.
            excess = len(self.log) - 300
            kept = []
            for line in self.log:
                if excess and not line.startswith(("$ ", "-- ")):
                    excess -= 1
                    continue
                kept.append(line)
            self.log = kept

    def _on_progress(self, data):
        self._buf += data
        *lines, self._buf = self._buf.split(b"\n")
        kv = {}
        for line in lines:
            if b"=" in line:
                k, v = line.decode(errors="replace").split("=", 1)
                kv[k.strip()] = v.strip()
        dur = self.info.get("duration")
        t = kv.get("out_time_us") or kv.get("out_time_ms")
        if t and t.lstrip("-").isdigit():
            if int(t) > self._last_out_time:
                self._last_out_time = int(t)
                self._last_advance = time.time()
            if dur:
                done = max(0.0, min(1.0, int(t) / 1e6 / dur))
                # Two passes each take half of the bar.
                self.progress = (self.pass_no - 1 + done) / 2 if self.pass_no else done
        if "speed" in kv and kv["speed"] not in ("N/A", ""):
            self.speed = kv["speed"]
            try:
                sp = float(self.speed.rstrip("x"))
                if sp > 0 and dur:
                    left = 2 * (1 - self.progress) if self.pass_no else 1 - self.progress
                    self.eta = dur * left / sp
            except ValueError:
                pass
        self.on_changed(self)

    def _encode_done(self, code):
        self._stop_watchdog()
        if self.state != Job.RUNNING:
            return
        if self._errbuf:
            self._add_log_lines([self._errbuf])
            self._errbuf = b""
        if code == 0 and self.pass_no == 1:
            self.pass_no = 2
            self._run_pass()
            return
        if code == 0 and os.path.exists(self.tmp) and os.path.getsize(self.tmp) > 0:
            os.replace(self.tmp, self.dst)
            self._remove_passdir()
            self.state = Job.DONE
            self.progress = 1.0
            self.elapsed = time.time() - self.started_at
            try:
                ratio = os.path.getsize(self.dst) / os.path.getsize(self.src) * 100
                self.message = f"{fmt_size(os.path.getsize(self.dst))} ({ratio:.0f}% of original)"
            except OSError:
                self.message = ""
            self.on_changed(self)
            self.on_finished(self)
            return
        self._remove_tmp()
        if self.strategy in HW_MODES and self._hw_decode_failed:
            vcodec = self.info["vcodec"] or "?"
            NO_HW_DECODE.add(vcodec)
            self.strategies = [s for s in self.strategies if s not in HW_MODES]
            self.log.append(f"-- this GPU can't decode {vcodec}; decoding on the CPU instead --")
        if self.strategies:
            self.log.append(f"-- '{self.strategy}' mode failed, retrying with a more compatible mode --")
            self._run_next_strategy()
        else:
            errs = [l for l in self.log if not l.startswith(("$ ", "-- "))]
            self._fail(errs[-1] if errs else f"ffmpeg exited with code {code}")

    def _fail(self, msg):
        if self.state in (Job.FAILED, Job.CANCELLED, Job.DONE):
            return
        self._stop_watchdog()
        self.state = Job.FAILED
        self.message = msg
        self._remove_tmp()
        self.on_changed(self)
        self.on_finished(self)

    def cancel(self):
        if self.state in (Job.PROBING, Job.RUNNING):
            self.state = Job.CANCELLED
            self._stop_watchdog()
            if self.proc:
                self.proc.kill()
            self._remove_tmp()
            self.message = ""
            self.on_changed(self)
            self.on_finished(self)
        elif self.state == Job.QUEUED:
            self.state = Job.CANCELLED
            self.on_changed(self)

    def reset(self):
        self.state = Job.QUEUED
        self.progress = 0.0
        self.message = ""
        self.speed = ""
        self.eta = None
        self.on_changed(self)

    def _remove_passdir(self):
        if self.passdir:
            shutil.rmtree(self.passdir, ignore_errors=True)
            self.passdir = None

    def _remove_tmp(self):
        self._remove_passdir()
        if self.tmp and os.path.exists(self.tmp):
            try:
                os.remove(self.tmp)
            except OSError:
                pass


# ---- widgets -----------------------------------------------------------------
SEP = "--separator--"


class Choice(Gtk.ComboBox):
    """A drop-down of (label, value) items. Items can be greyed out."""

    def __init__(self, items=()):
        self.store = Gtk.ListStore(str, object, bool)  # label, value, sensitive
        super().__init__(model=self.store)
        cell = Gtk.CellRendererText()
        self.pack_start(cell, True)
        self.add_attribute(cell, "text", 0)
        self.add_attribute(cell, "sensitive", 2)
        self.set_row_separator_func(lambda model, it, *_: model[it][0] == SEP)
        for label, value in items:
            self.add_item(label, value)

    def add_item(self, label, value):
        self.store.append([label, value, True])

    def add_separator(self):
        self.store.append([SEP, None, False])

    def remove_all(self):
        self.store.clear()

    def value(self):
        i = self.get_active()
        return self.store[i][1] if i >= 0 else None

    def index_of(self, value):
        for i, row in enumerate(self.store):
            if row[0] != SEP and row[1] == value:
                return i
        return -1

    def select(self, value):
        self.set_active(max(0, self.index_of(value)))


class DropArea(Gtk.DrawingArea):
    TEXT = "Drop videos or folders here\n\nor click “Add files…”"

    def __init__(self):
        super().__init__()
        self.set_size_request(-1, 160)

    def do_draw(self, cr):
        w, h = self.get_allocated_width(), self.get_allocated_height()
        ctx = self.get_style_context()
        c = ctx.get_color(ctx.get_state())
        cr.set_source_rgba(c.red, c.green, c.blue, 0.5)
        cr.set_line_width(3)
        cr.set_dash([10, 6])
        x0, y0, x1, y1, r = 8, 8, w - 8, h - 8, 12
        cr.new_sub_path()
        cr.arc(x1 - r, y0 + r, r, -math.pi / 2, 0)
        cr.arc(x1 - r, y1 - r, r, 0, math.pi / 2)
        cr.arc(x0 + r, y1 - r, r, math.pi / 2, math.pi)
        cr.arc(x0 + r, y0 + r, r, math.pi, 3 * math.pi / 2)
        cr.close_path()
        cr.stroke()
        layout = self.create_pango_layout(self.TEXT)
        layout.set_alignment(Pango.Alignment.CENTER)
        font = self.get_pango_context().get_font_description().copy()
        font.set_size(14 * Pango.SCALE)
        layout.set_font_description(font)
        tw, th = layout.get_pixel_size()
        cr.move_to((w - tw) / 2, (h - th) / 2)
        PangoCairo.show_layout(cr, layout)
        return False


# ---- system usage --------------------------------------------------------------
def read_cpu_times():
    """(busy, total) jiffies for all CPUs together, from /proc/stat."""
    try:
        with open("/proc/stat", encoding="ascii") as f:
            fields = [int(x) for x in f.readline().split()[1:]]
    except (OSError, ValueError):
        return None
    idle = fields[3] + (fields[4] if len(fields) > 4 else 0)  # idle + iowait
    total = sum(fields[:8])  # guest time is already counted in user/nice
    return total - idle, total


def read_memory():
    """(used, total) bytes of RAM, from /proc/meminfo."""
    info = {}
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            for line in f:
                key, _, rest = line.partition(":")
                info[key] = int(rest.split()[0]) * 1024
    except (OSError, ValueError, IndexError):
        return None
    total = info.get("MemTotal")
    avail = info.get("MemAvailable", info.get("MemFree"))
    if not total or avail is None:
        return None
    return total - avail, total


def parse_nvidia_smi(text):
    """[(gpu %, encoder %, vram used bytes, vram total bytes)] from nvidia-smi CSV."""
    gpus = []
    for line in text.strip().splitlines():
        try:
            gpu, enc, used, total = (float(x) for x in line.split(","))
        except ValueError:
            continue
        gpus.append((gpu, enc, used * 1024 * 1024, total * 1024 * 1024))
    return gpus


def read_drm_gpus():
    """[(gpu %, None, vram used, vram total)] for AMD (and other) cards that report it in sysfs."""
    gpus = []
    for dev in sorted(Path("/sys/class/drm").glob("card[0-9]*/device")):
        if "-" in dev.parent.name:
            continue  # a connector (card0-HDMI-A-1), not a card
        try:
            busy = float((dev / "gpu_busy_percent").read_text())
        except (OSError, ValueError):
            continue
        try:
            used = float((dev / "mem_info_vram_used").read_text())
            total = float((dev / "mem_info_vram_total").read_text())
        except (OSError, ValueError):
            used = total = 0
        gpus.append((busy, None, used, total))
    return gpus


class UsageMeter(Gtk.Box):
    """A label, a small bar and a value, e.g.  CPU [####    ] 48%"""

    def __init__(self, name):
        super().__init__(spacing=4)
        self.bar = Gtk.LevelBar(min_value=0, max_value=1, valign=Gtk.Align.CENTER)
        for offset in (Gtk.LEVEL_BAR_OFFSET_LOW, Gtk.LEVEL_BAR_OFFSET_HIGH, "full"):
            self.bar.remove_offset_value(offset)  # no "good/bad" colours: it's just usage
        self.bar.set_size_request(56, 8)
        self.value = Gtk.Label(xalign=0, width_chars=4)
        self.value.get_style_context().add_class("dim-label")
        self.pack_start(Gtk.Label(label=name), False, False, 0)
        self.pack_start(self.bar, False, False, 0)
        self.pack_start(self.value, False, False, 0)

    def set(self, fraction, text, tip):
        self.bar.set_value(max(0.0, min(1.0, fraction)))
        self.value.set_text(text)
        self.set_tooltip_text(tip)


class SystemMonitor(Gtk.Box):
    """CPU, RAM and GPU usage, refreshed every couple of seconds."""

    INTERVAL_MS = 2000

    def __init__(self):
        super().__init__(spacing=14)
        self.cpu = UsageMeter("CPU")
        self.ram = UsageMeter("RAM")
        self.gpu = UsageMeter("GPU")
        for m in (self.cpu, self.ram, self.gpu):
            self.pack_start(m, False, False, 0)
        self.gpu.set_no_show_all(True)
        self._cpu_prev = read_cpu_times()
        self._smi = shutil.which("nvidia-smi")
        self._smi_busy = False
        self._timer = GLib.timeout_add(self.INTERVAL_MS, self._tick)
        self.connect("destroy", self._stop)
        self._tick()

    def _stop(self, *_):
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0

    def _tick(self):
        now = read_cpu_times()
        if now and self._cpu_prev:
            busy, total = now[0] - self._cpu_prev[0], now[1] - self._cpu_prev[1]
            if total > 0:
                frac = busy / total
                self.cpu.set(frac, f"{frac * 100:.0f}%",
                             f"CPU: {frac * 100:.0f}% of {os.cpu_count() or '?'} threads in use")
        self._cpu_prev = now or self._cpu_prev
        mem = read_memory()
        if mem:
            used, total = mem
            self.ram.set(used / total, f"{used / total * 100:.0f}%",
                         f"RAM: {fmt_size(used)} of {fmt_size(total)} in use")
        self._update_gpu()
        return True

    def _update_gpu(self):
        if self._smi:
            if self._smi_busy:
                return  # the previous query hasn't answered yet
            out = bytearray()
            try:
                self._smi_busy = True
                Proc([self._smi, "--query-gpu=utilization.gpu,utilization.encoder,"
                      "memory.used,memory.total", "--format=csv,noheader,nounits"],
                     on_stdout=out.extend,
                     on_exit=lambda code: self._smi_done(code, bytes(out)))
            except GLib.Error:
                self._smi_busy = False
                self._smi = None
            return
        self._show_gpus(read_drm_gpus())

    def _smi_done(self, code, out):
        self._smi_busy = False
        gpus = parse_nvidia_smi(out.decode(errors="replace")) if code == 0 else []
        if not gpus:
            self._smi = None  # no NVIDIA driver running: fall back to sysfs from now on
            gpus = read_drm_gpus()
        self._show_gpus(gpus)

    def _show_gpus(self, gpus):
        if not gpus:
            self.gpu.hide()
            return
        gpu, enc, used, total = max(gpus, key=lambda g: g[0])  # the busiest card
        lines = [f"GPU: {gpu:.0f}% busy"]
        if enc is not None:
            lines.append(f"Video encoder (NVENC): {enc:.0f}% busy")
        if total:
            lines.append(f"Video memory: {fmt_size(used)} of {fmt_size(total)} in use")
        if len(gpus) > 1:
            lines.append(f"(busiest of {len(gpus)} GPUs)")
        text = f"{gpu:.0f}%" if enc is None else f"{gpu:.0f}% · enc {enc:.0f}%"
        self.gpu.set(gpu / 100, text, "\n".join(lines))
        self.gpu.value.set_width_chars(len(text))
        self.gpu.set_no_show_all(False)  # show_all() skips widgets marked no-show-all
        self.gpu.show_all()


def hbox(*items, spacing=6):
    """A horizontal box. Pass (widget, True) to let a widget take the spare room."""
    box = Gtk.Box(spacing=spacing)
    for item in items:
        widget, expand = item if isinstance(item, tuple) else (item, False)
        box.pack_start(widget, expand, expand, 0)
    return box


def form_grid():
    return Gtk.Grid(row_spacing=6, column_spacing=10, hexpand=True)


def form_row(grid, label, widget, top=False):
    row = len(grid.get_children()) // 2  # every row adds exactly two children
    lab = Gtk.Label(label=label, xalign=0, valign=Gtk.Align.START if top else Gtk.Align.CENTER)
    grid.attach(lab, 0, row, 1, 1)
    widget.set_hexpand(True)
    grid.attach(widget, 1, row, 1, 1)


# tree view columns
(C_JOB, C_NAME, C_DUR, C_STATUS, C_PROG, C_PTEXT, C_SPEED, C_ETA, C_RESULT,
 C_COLOR, C_TIP) = range(11)
COLOR_DONE = "#2e7d32"
COLOR_FAILED = "#c62828"


class MainWindow:
    def __init__(self, app):
        self.win = Gtk.ApplicationWindow(application=app, title=APP_NAME)
        self.win.set_default_size(1150, 680)
        self.settings = Settings()
        self.jobs = []
        self.items = {}
        self.running = False
        self._menu = None
        self._msg_timer = 0

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, border_width=8)
        self.win.add(root)

        # ---- settings panel ------------------------------------------------
        self.available, self._nvenc_err = detect_encoders()
        self._quiet = 0  # >0 while settings are changed programmatically
        box = Gtk.Frame(label="Output settings")
        cols = Gtk.Box(spacing=24, homogeneous=True, border_width=8)
        box.add(cols)
        left, right = form_grid(), form_grid()
        cols.pack_start(left, True, True, 0)
        cols.pack_start(right, True, True, 0)

        self.preset = Choice()
        self.preset.set_size_request(260, -1)
        self.preset.connect("changed", self._preset_chosen)
        self.save_preset_btn = Gtk.Button(label="Save…", tooltip_text="Save the current settings as a preset")
        self.save_preset_btn.connect("clicked", self._save_preset)
        self.del_preset_btn = Gtk.Button(label="Delete")
        self.del_preset_btn.connect("clicked", self._delete_preset)
        form_row(left, "Preset:", hbox((self.preset, True), self.save_preset_btn, self.del_preset_btn))

        self.container = Choice((c["label"], key) for key, c in CONTAINERS.items())
        self.container.connect("changed", self._container_changed)
        form_row(left, "Container:", self.container)

        self.vcodec = Choice((c["label"], key) for key, c in VCODECS.items() if key in self.available)
        self.vcodec.connect("changed", self._vcodec_changed)
        form_row(left, "Video codec:", self.vcodec)

        self.quality = Gtk.SpinButton.new_with_range(0, 51, 1)
        self.quality.connect("value-changed", self._setting_changed)
        self.quality_hint = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        self.quality_hint.get_style_context().add_class("dim-label")
        form_row(left, "Quality:", hbox(self.quality, (self.quality_hint, True)))

        self.speed = Choice((s, i) for i, s in enumerate(SPEEDS))
        self.speed.set_tooltip_text("Slower = smaller file at the same quality.\n"
                                    "Matters a lot for AV1/VP9 (CPU), little for NVENC.")
        self.speed.connect("changed", self._setting_changed)
        form_row(left, "Speed:", self.speed)

        self.res = Choice(RESOLUTIONS)
        self.res.set_tooltip_text("Videos bigger than this are scaled down (short side). Never upscales.")
        self.res.connect("changed", self._setting_changed)
        form_row(left, "Max resolution:", self.res)

        self.audio = Choice(AUDIO_MODES)
        self.audio.connect("changed", self._setting_changed)
        form_row(right, "Audio:", self.audio)

        self.subs = Gtk.CheckButton(label="Keep subtitles")
        self.subs.set_tooltip_text("MKV keeps every subtitle track (and fonts).\n"
                                   "MP4/MOV/WebM keep text subtitles; picture-based ones "
                                   "(DVD/Blu-ray) are dropped.")
        self.subs.connect("toggled", self._setting_changed)
        self.no_bigger = Gtk.CheckButton(label="Never bigger than the source")
        self.no_bigger.set_tooltip_text(
            "Caps the video bitrate at the source's bitrate.\n"
            "Already well-compressed videos (e.g. YouTube AV1/VP9) can otherwise grow\n"
            "several times larger when converted to H.264. With the cap, demanding scenes\n"
            "in such files may look slightly softer than the source.")
        self.no_bigger.connect("toggled", self._setting_changed)
        self.two_pass = Gtk.CheckButton(label="Two-pass encoding")
        self.two_pass.set_tooltip_text(
            "Analyses the whole video first, then encodes it using what it learned:\n"
            "bits go where they are needed, so quality is more even at the same size.\n"
            "VP9 and DVD: two full runs, about twice as long.\n"
            "NVENC: an extra analysis pass on the GPU, only a little slower.\n"
            "Not available for SVT-AV1 in quality mode.")
        self.two_pass.connect("toggled", self._setting_changed)
        form_row(right, "", hbox(self.subs, self.no_bigger, spacing=16))
        form_row(right, "", self.two_pass)

        self.parallel = Gtk.SpinButton.new_with_range(1, 6, 1)
        self.parallel.set_tooltip_text("How many files to encode at once.\n"
                                       "NVENC: 2–3 maximises GPU throughput. AV1/VP9 on the CPU: 1–2.")
        self.parallel.set_hexpand(False)
        form_row(right, "Parallel encodes:", hbox(self.parallel))

        self.out_same = Gtk.RadioButton.new_with_label(None, "Same folder as the source file")
        self.out_custom = Gtk.RadioButton.new_with_label_from_widget(self.out_same, "This folder:")
        self.out_dir = Gtk.Entry()
        browse = Gtk.Button(label="Browse…")
        browse.connect("clicked", self._browse_out)
        outbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        outbox.pack_start(self.out_same, False, False, 0)
        outbox.pack_start(hbox(self.out_custom, (self.out_dir, True), browse), False, False, 0)
        form_row(right, "Save to:", outbox, top=True)

        self.suffix = Gtk.Entry(placeholder_text="e.g. _encoded (optional)")
        form_row(right, "Filename suffix:", self.suffix)

        self.autostart = Gtk.CheckButton(label="Start encoding as soon as files are dropped")
        form_row(right, "", self.autostart)
        root.pack_start(box, False, False, 0)

        # ---- job list ------------------------------------------------------
        self.stack = Gtk.Stack()
        self.drop = DropArea()
        self.store = Gtk.ListStore(object, str, str, str, int, str, str, str, str, str, str)
        self.tree = Gtk.TreeView(model=self.store)
        self.tree.get_selection().set_mode(Gtk.SelectionMode.MULTIPLE)
        self.tree.set_tooltip_column(C_TIP)
        self._add_text_column("File", C_NAME, expand=True, ellipsize=Pango.EllipsizeMode.MIDDLE)
        self._add_text_column("Duration", C_DUR, 75)
        self._add_text_column("Status", C_STATUS, 210, colored=True)
        prog = Gtk.CellRendererProgress()
        col = Gtk.TreeViewColumn("Progress", prog, value=C_PROG, text=C_PTEXT)
        col.set_sizing(Gtk.TreeViewColumnSizing.FIXED)
        col.set_fixed_width(170)
        col.set_resizable(True)
        self.tree.append_column(col)
        self._add_text_column("Speed", C_SPEED, 65)
        self._add_text_column("ETA", C_ETA, 65)
        self._add_text_column("Result", C_RESULT, 240, colored=True)
        self.tree.connect("button-press-event", self._tree_button)
        self.tree.connect("popup-menu", lambda _t: self._context_menu(None) or True)
        self.tree.connect("row-activated", self._row_activated)
        self.tree.connect("key-press-event", self._tree_key)
        scroll = Gtk.ScrolledWindow(shadow_type=Gtk.ShadowType.IN)
        scroll.add(self.tree)
        self.stack.add_named(self.drop, "drop")
        self.stack.add_named(scroll, "list")
        root.pack_start(self.stack, True, True, 0)

        # ---- buttons -------------------------------------------------------
        add = Gtk.Button(label="Add files…")
        add.connect("clicked", self._add_dialog)
        addf = Gtk.Button(label="Add folder…")
        addf.connect("clicked", self._add_folder_dialog)
        self.start_btn = Gtk.Button(label="▶  Start encoding")
        self.start_btn.get_style_context().add_class("suggested-action")
        self.start_btn.connect("clicked", lambda _b: self.start_queue())
        self.stop_btn = Gtk.Button(label="■  Stop")
        self.stop_btn.connect("clicked", lambda _b: self.stop_queue())
        clear = Gtk.Button(label="Clear finished")
        clear.connect("clicked", self._clear_finished)
        btns = Gtk.Box(spacing=6)
        btns.pack_start(add, False, False, 0)
        btns.pack_start(addf, False, False, 0)
        for b in (self.start_btn, self.stop_btn, clear):
            btns.pack_end(b, False, False, 0)
        root.pack_start(btns, False, False, 0)

        self.status = Gtk.Label(xalign=0)
        self.status_msg = Gtk.Label(xalign=1, ellipsize=Pango.EllipsizeMode.END)
        self.monitor = SystemMonitor()
        root.pack_start(hbox((self.status, True), (self.status_msg, True), self.monitor, spacing=14),
                        False, False, 0)

        # ---- drag & drop anywhere in the window -------------------------------
        self.win.drag_dest_set(Gtk.DestDefaults.ALL, [], Gdk.DragAction.COPY)
        self.win.drag_dest_add_uri_targets()
        self.win.connect("drag-data-received", self._on_drop)
        self.win.connect("delete-event", self._on_close)

        self._load_settings()
        self.win.show_all()
        self._refresh()
        GLib.idle_add(self._check_nvenc)

    def _add_text_column(self, title, col_id, width=0, expand=False, colored=False,
                         ellipsize=Pango.EllipsizeMode.END):
        cell = Gtk.CellRendererText(ellipsize=ellipsize)
        col = Gtk.TreeViewColumn(title, cell, text=col_id)
        if colored:
            col.add_attribute(cell, "foreground", C_COLOR)
        col.set_resizable(True)
        if expand:
            col.set_expand(True)
        else:
            col.set_sizing(Gtk.TreeViewColumnSizing.FIXED)
            col.set_fixed_width(width)
        self.tree.append_column(col)

    # ---- dialogs -----------------------------------------------------------
    def _message(self, kind, text, buttons=Gtk.ButtonsType.OK):
        d = Gtk.MessageDialog(transient_for=self.win, modal=True, message_type=kind,
                              buttons=buttons, text=text)
        d.set_title(APP_NAME)
        r = d.run()
        d.destroy()
        return r

    def _ask(self, text):
        return self._message(Gtk.MessageType.QUESTION, text, Gtk.ButtonsType.YES_NO) == Gtk.ResponseType.YES

    def _ask_text(self, title, prompt, default=""):
        d = Gtk.Dialog(title=title, transient_for=self.win, modal=True)
        d.add_buttons("_Cancel", Gtk.ResponseType.CANCEL, "_Save", Gtk.ResponseType.OK)
        d.set_default_response(Gtk.ResponseType.OK)
        area = d.get_content_area()
        area.set_spacing(6)
        area.set_border_width(12)
        area.add(Gtk.Label(label=prompt, xalign=0))
        entry = Gtk.Entry(text=default, activates_default=True, width_chars=36)
        area.add(entry)
        d.show_all()
        ok = d.run() == Gtk.ResponseType.OK
        text = entry.get_text()
        d.destroy()
        return text if ok else None

    def _choose(self, title, action, folder, multiple=False, video_filter=False):
        dlg = Gtk.FileChooserNative.new(title, self.win, action, None, None)
        dlg.set_select_multiple(multiple)
        if folder and os.path.isdir(folder):
            dlg.set_current_folder(folder)
        if video_filter:
            f = Gtk.FileFilter()
            f.set_name("Videos")
            f.add_mime_type("video/*")
            for x in sorted(VIDEO_EXTS):
                f.add_pattern(f"*{x}")
                f.add_pattern(f"*{x.upper()}")
            everything = Gtk.FileFilter()
            everything.set_name("All files")
            everything.add_pattern("*")
            dlg.add_filter(f)
            dlg.add_filter(everything)
        paths = []
        if dlg.run() == Gtk.ResponseType.ACCEPT:
            paths = [p for p in (g.get_path() for g in dlg.get_files()) if p]
        dlg.destroy()
        return paths

    def _flash(self, text, seconds=5):
        self.status_msg.set_text(text)
        if self._msg_timer:
            GLib.source_remove(self._msg_timer)
            self._msg_timer = 0
        if seconds:
            def clear():
                self._msg_timer = 0
                self.status_msg.set_text("")
                return False
            self._msg_timer = GLib.timeout_add_seconds(seconds, clear)

    # ---- settings & presets ------------------------------------------------
    def _user_presets(self):
        data = self.settings.get("user_presets", {})
        return data if isinstance(data, dict) else {}

    def _all_presets(self):
        presets = {n: p for n, p in BUILTIN_PRESETS.items() if p["vcodec"] in self.available}
        for n, p in self._user_presets().items():
            if isinstance(p, dict) and p.get("vcodec") in self.available:
                presets[n] = p
        return presets

    def _rebuild_preset_combo(self):
        self._quiet += 1
        self.preset.remove_all()
        self.preset.add_item("Custom", None)
        for n in BUILTIN_PRESETS:
            if BUILTIN_PRESETS[n]["vcodec"] in self.available:
                self.preset.add_item(n, n)
        user = [n for n, p in self._user_presets().items()
                if isinstance(p, dict) and p.get("vcodec") in self.available]
        if user:
            self.preset.add_separator()
            for n in user:
                self.preset.add_item(f"★ {n}", n)
        self._quiet -= 1
        self._match_preset()

    def _current_values(self):
        return {"container": self.container.value(), "vcodec": self.vcodec.value(),
                "quality": self.quality.get_value_as_int(), "speed": self.speed.value(),
                "max_height": self.res.value(), "audio": self.audio.value(),
                "subs": self.subs.get_active(), "no_bigger": self.no_bigger.get_active(),
                "two_pass": self.two_pass.get_active() and self.two_pass.get_sensitive()}

    def _apply_values(self, v):
        self._quiet += 1
        try:
            self.container.select(v.get("container", "mp4"))
            self._container_changed()
            idx = self.vcodec.index_of(v.get("vcodec"))
            if idx >= 0 and self.vcodec.store[idx][2]:
                self.vcodec.set_active(idx)
            self._vcodec_changed(force_default=False)
            if "quality" in v and self.quality.get_sensitive():
                self.quality.set_value(int(v["quality"]))
            self.speed.select(int(v.get("speed", 2)))
            self.res.select(int(v.get("max_height", 0)))
            self.audio.select(v.get("audio", "stereo"))
            self.subs.set_active(bool(v.get("subs", True)))
            self.no_bigger.set_active(bool(v.get("no_bigger", True)))
            self.two_pass.set_active(bool(v.get("two_pass", False)))
        finally:
            self._quiet -= 1
        self._match_preset()

    def _comparable(self, v):
        v = dict(v)
        v["two_pass"] = bool(v.get("two_pass"))  # presets saved before 1.1 don't have it
        spec = VCODECS.get(v.get("vcodec"), {})
        if not spec.get("two_pass"):
            v["two_pass"] = False
        if spec.get("dvd"):  # the DVD frame size is fixed
            v["max_height"] = 0
        if v.get("vcodec") == "copy":  # these don't matter when remuxing
            v.update(quality=0, speed=0, max_height=0, no_bigger=False, two_pass=False)
        return {k: v.get(k) for k in PRESET_KEYS}

    def _match_preset(self):
        cur = self._comparable(self._current_values())
        presets = self._all_presets()
        target = 0
        for i, row in enumerate(self.preset.store):
            name = row[1]
            if row[0] != SEP and name and self._comparable(presets.get(name, {})) == cur:
                target = i
                break
        self._quiet += 1
        self.preset.set_active(target)
        self._quiet -= 1
        self.del_preset_btn.set_sensitive(self.preset.value() in self._user_presets())

    def _preset_chosen(self, *_):
        if self._quiet:
            return
        name = self.preset.value()
        if name:
            self._apply_values(self._all_presets()[name])
        self.del_preset_btn.set_sensitive(name in self._user_presets())

    def _save_preset(self, *_):
        current = self.preset.value()
        default = current if current in self._user_presets() else ""
        name = self._ask_text("Save preset", "Preset name:", default)
        name = (name or "").strip()
        if not name:
            return
        if name in BUILTIN_PRESETS:
            self._message(Gtk.MessageType.WARNING, "That name is used by a built-in preset.")
            return
        user = self._user_presets()
        if name in user and name != current and not self._ask(f"Replace the preset “{name}”?"):
            return
        user[name] = self._current_values()
        self.settings.set("user_presets", user)
        self._rebuild_preset_combo()

    def _delete_preset(self, *_):
        name = self.preset.value()
        user = self._user_presets()
        if name in user and self._ask(f"Delete the preset “{name}”?"):
            del user[name]
            self.settings.set("user_presets", user)
            self._rebuild_preset_combo()

    def _container_changed(self, *_):
        cont = self.container.value()
        for row in self.vcodec.store:
            row[2] = cont in VCODECS[row[1]]["containers"]
        i = self.vcodec.get_active()
        if i < 0 or not self.vcodec.store[i][2]:
            for j, row in enumerate(self.vcodec.store):
                if row[2]:
                    self.vcodec.set_active(j)
                    break
        self._setting_changed()

    def _vcodec_changed(self, *_, force_default=True):
        vc = self.vcodec.value()
        if vc is None:
            return
        spec = VCODECS[vc]
        kind = spec["kind"]
        encoding = kind != "copy"
        self._quiet += 1
        if encoding:
            step = spec.get("qstep", 1)
            old = self.quality.get_value()
            self.quality.set_increments(step, step * 10)
            self.quality.set_range(spec.get("qmin", 0), spec["qmax"])
            if force_default and not self._quiet > 1:
                self.quality.set_value(spec["q"])
            elif (step > 1) != (old > 100):  # switching between a bitrate and a CRF scale
                self.quality.set_value(spec["q"])
            self.quality_hint.set_text(QUALITY_HINT["nvenc" if kind == "nvenc" else vc])
        else:
            self.quality_hint.set_text("Not used when remuxing – video is copied as-is.")
        self.quality_hint.set_tooltip_text(self.quality_hint.get_text())
        self._quiet -= 1
        for w in (self.quality, self.speed, self.res, self.no_bigger):
            w.set_sensitive(encoding)
        self.res.set_sensitive(encoding and not spec.get("dvd"))
        self.two_pass.set_sensitive(bool(spec.get("two_pass")))
        self._setting_changed()

    def _setting_changed(self, *_):
        if not self._quiet:
            self._match_preset()

    def _load_settings(self):
        s = self.settings
        self._rebuild_preset_combo()
        values = s.get("current")
        if not isinstance(values, dict):
            values = dict(BUILTIN_PRESETS["MP4 · H.264 – plays everywhere"])
        self._apply_values(values)
        try:
            self.parallel.set_value(int(s.get("parallel", 2)))
        except (TypeError, ValueError):
            self.parallel.set_value(2)
        (self.out_custom if s.get("out_custom") else self.out_same).set_active(True)
        self.out_dir.set_text(str(s.get("out_dir", Path.home() / "Videos" / "Encoded")))
        self.suffix.set_text(str(s.get("suffix", "")))
        self.autostart.set_active(bool(s.get("autostart", False)))

    def _save_settings(self):
        self.settings.data.update({
            "current": self._current_values(),
            "parallel": self.parallel.get_value_as_int(),
            "out_custom": self.out_custom.get_active(),
            "out_dir": self.out_dir.get_text(),
            "suffix": self.suffix.get_text(),
            "autostart": self.autostart.get_active(),
        })
        self.settings.save()

    def _opts(self):
        return self._current_values()

    def _browse_out(self, *_):
        d = self._choose("Output folder", Gtk.FileChooserAction.SELECT_FOLDER, self.out_dir.get_text())
        if d:
            self.out_dir.set_text(d[0])
            self.out_custom.set_active(True)

    def _check_nvenc(self):
        if self._nvenc_err:
            self._message(Gtk.MessageType.WARNING,
                          "The NVIDIA hardware encoder (NVENC) isn't working:\n\n"
                          f"{self._nvenc_err}\n\nCheck that the NVIDIA driver is loaded (nvidia-smi). "
                          "The CPU encoders (AV1/VP9) and remuxing still work.")
        return False

    # ---- adding files ------------------------------------------------------
    def _on_drop(self, _w, _ctx, _x, _y, data, _info, _time):
        paths = [Gio.File.new_for_uri(u).get_path() for u in (data.get_uris() or [])]
        self.add_paths([p for p in paths if p])

    def _add_dialog(self, *_):
        files = self._choose("Add videos", Gtk.FileChooserAction.OPEN,
                             self.settings.get("last_dir", str(Path.home())),
                             multiple=True, video_filter=True)
        if files:
            self.settings.set("last_dir", str(Path(files[0]).parent))
            self.add_paths(files, explicit=True)

    def _add_folder_dialog(self, *_):
        d = self._choose("Add folder of videos", Gtk.FileChooserAction.SELECT_FOLDER,
                         self.settings.get("last_dir", str(Path.home())))
        if d:
            self.settings.set("last_dir", d[0])
            self.add_paths(d)

    def add_paths(self, paths, explicit=False):
        files = []
        for p in paths:
            p = Path(p)
            if p.is_dir():
                files += sorted(f for f in p.rglob("*") if f.is_file()
                                and f.suffix.lower() in VIDEO_EXTS)
            elif p.is_file() and (explicit or p.suffix.lower() in VIDEO_EXTS or len(paths) == 1):
                files.append(p)
        existing = {j.src for j in self.jobs if j.state in (Job.QUEUED, Job.PROBING, Job.RUNNING)}
        added = 0
        for f in files:
            f = str(f.resolve())
            if f in existing:
                continue
            existing.add(f)
            self._add_job(Job(f))
            added += 1
        if paths and not added and not files:
            self._flash("No video files found in what was dropped.")
        self._refresh()
        if added and self.autostart.get_active():
            self.start_queue()

    def _add_job(self, job):
        job.on_changed = self._update_item
        job.on_finished = self._job_finished
        self.jobs.append(job)
        self.items[job] = self.store.append(
            [job, disp(Path(job.src).name), "", "", 0, "", "", "", "", None, ""])
        self._update_item(job)

    # ---- queue -------------------------------------------------------------
    def start_queue(self):
        if self.out_custom.get_active():
            try:
                Path(self.out_dir.get_text()).mkdir(parents=True, exist_ok=True)
            except OSError as ex:
                self._message(Gtk.MessageType.ERROR, f"Can't create output folder:\n{ex}")
                return
        self._save_settings()
        self.running = True
        self._pump()

    def stop_queue(self):
        self.running = False
        for j in self.jobs:
            if j.state in (Job.PROBING, Job.RUNNING):
                j.cancel()
                j.reset()  # put it back in the queue so "Start" resumes it
        self._refresh()

    def _pump(self):
        if not self.running:
            return False
        active = sum(1 for j in self.jobs if j.state in (Job.PROBING, Job.RUNNING))
        reserved = {j.dst for j in self.jobs if j.dst and j.state in (Job.PROBING, Job.RUNNING)}
        for j in self.jobs:
            if active >= self.parallel.get_value_as_int():
                break
            if j.state == Job.QUEUED:
                out_dir = self.out_dir.get_text() if self.out_custom.get_active() else str(Path(j.src).parent)
                if not os.access(out_dir, os.W_OK):
                    j.state = Job.FAILED
                    j.message = f"Can't write to {out_dir}"
                    self._update_item(j)
                    continue
                opts = self._opts()
                dst = unique_output(j.src, out_dir, self.suffix.get_text(), reserved,
                                    CONTAINERS[opts["container"]]["ext"])
                reserved.add(dst)
                j.start(dst, opts)
                if j.state in (Job.PROBING, Job.RUNNING):
                    active += 1
        if active == 0 and not any(j.state == Job.QUEUED for j in self.jobs):
            self.running = False
            done = sum(1 for j in self.jobs if j.state == Job.DONE)
            failed = sum(1 for j in self.jobs if j.state == Job.FAILED)
            if done or failed:
                self._flash(f"All done: {done} encoded, {failed} failed.", 0)
        self._refresh()
        return False

    def _job_finished(self, _job):
        GLib.idle_add(self._pump)

    def _clear_finished(self, *_):
        for j in list(self.jobs):
            if j.state in (Job.DONE, Job.FAILED, Job.CANCELLED):
                self._remove_job(j)
        self._refresh()

    def _remove_job(self, j):
        j.cancel()
        self.store.remove(self.items.pop(j))
        self.jobs.remove(j)

    # ---- UI updates --------------------------------------------------------
    def _update_item(self, j):
        it = self.items.get(j)
        if it is None:
            return
        dur = j.info["duration"] if j.info else None
        status = Job.STATUS_TEXT[j.state]
        if j.state == Job.RUNNING and j.strategy:
            status += strategy_label(j.strategy, j.opts["vcodec"])
            if j.pass_no:
                status += f" · pass {j.pass_no}/2"
        if j.state == Job.RUNNING:
            eta = fmt_time(j.eta)
        elif j.state == Job.DONE and j.elapsed:
            eta = fmt_time(j.elapsed)
        else:
            eta = ""
        tip = GLib.markup_escape_text(disp(j.src))
        if j.dst:
            tip += "\n→ " + GLib.markup_escape_text(disp(j.dst))
        if j.message:
            tip += "\n\n" + GLib.markup_escape_text(disp(j.message))
        self.store.set(it, {
            C_DUR: fmt_time(dur) if dur else "",
            C_STATUS: status,
            C_PROG: int(j.progress * 100),
            C_PTEXT: f"{j.progress * 100:.0f}%" if j.state in (Job.RUNNING, Job.DONE) else "",
            C_SPEED: j.speed if j.state == Job.RUNNING else "",
            C_ETA: eta,
            C_RESULT: disp(j.message),
            C_COLOR: {Job.DONE: COLOR_DONE, Job.FAILED: COLOR_FAILED}.get(j.state),
            C_TIP: tip,
        })
        self._refresh_status()

    def _refresh(self):
        self.stack.set_visible_child_name("list" if self.jobs else "drop")
        self._refresh_status()

    def _refresh_status(self):
        counts = [0] * 6
        for j in self.jobs:
            counts[j.state] += 1
        q, p, r, d, f, c = counts
        parts = [f"{len(self.jobs)} files", f"{q} queued", f"{p + r} encoding", f"{d} done"]
        if f:
            parts.append(f"{f} failed")
        self.status.set_text("   ·   ".join(parts))
        busy = p + r
        total = len(self.jobs) - c
        if busy and total:
            frac = sum(j.progress if j.state != Job.FAILED else 1 for j in self.jobs
                       if j.state != Job.CANCELLED) / total
            self.win.set_title(f"{frac * 100:.0f}% – {APP_NAME}")
        else:
            self.win.set_title(APP_NAME)
        self.stop_btn.set_sensitive(bool(busy))
        self.start_btn.set_sensitive(not busy and bool(q))

    # ---- context menu / log ------------------------------------------------
    def _selected_jobs(self):
        model, paths = self.tree.get_selection().get_selected_rows()
        return [model[p][C_JOB] for p in paths]

    def _tree_button(self, tree, ev):
        if ev.type == Gdk.EventType.BUTTON_PRESS and ev.button == Gdk.BUTTON_SECONDARY:
            hit = tree.get_path_at_pos(int(ev.x), int(ev.y))
            if not hit:
                return False
            sel = tree.get_selection()
            if not sel.path_is_selected(hit[0]):
                sel.unselect_all()
                sel.select_path(hit[0])
            self._context_menu(ev)
            return True
        return False

    def _row_activated(self, _tree, path, _col):
        self._show_log(self.store[path][C_JOB])

    def _tree_key(self, _tree, ev):
        if ev.keyval == Gdk.KEY_Delete:
            self._remove(self._selected_jobs())
            return True
        return False

    def _open(self, path):
        try:
            Gtk.show_uri_on_window(self.win, Gio.File.new_for_path(path).get_uri(), Gdk.CURRENT_TIME)
        except GLib.Error as ex:
            self._message(Gtk.MessageType.ERROR, f"Couldn't open {disp(path)}:\n{ex.message}")

    def _context_menu(self, ev):
        jobs = self._selected_jobs()
        if not jobs:
            return
        j = jobs[0]
        m = Gtk.Menu()

        def item(label, fn):
            mi = Gtk.MenuItem(label=label)
            mi.connect("activate", lambda _mi: fn())
            m.append(mi)

        if j.state == Job.DONE and j.dst:
            item("Play output", lambda: self._open(j.dst))
            item("Open output folder", lambda: self._open(str(Path(j.dst).parent)))
        item("Open source folder", lambda: self._open(str(Path(j.src).parent)))
        item("Show ffmpeg log", lambda: self._show_log(j))
        m.append(Gtk.SeparatorMenuItem())
        if any(x.state in (Job.FAILED, Job.CANCELLED, Job.DONE) for x in jobs):
            item("Re-queue", lambda: self._requeue(jobs))
        if any(x.state in (Job.PROBING, Job.RUNNING, Job.QUEUED) for x in jobs):
            item("Cancel", lambda: self._cancel(jobs))
        item("Remove from list", lambda: self._remove(jobs))
        m.show_all()
        m.attach_to_widget(self.tree, None)
        self._menu = m  # keep a reference while it's open
        if ev is not None:
            m.popup_at_pointer(ev)
        else:
            m.popup_at_widget(self.tree, Gdk.Gravity.CENTER, Gdk.Gravity.NORTH_WEST,
                              Gtk.get_current_event())

    def _requeue(self, jobs):
        for j in jobs:
            if j.state in (Job.FAILED, Job.CANCELLED, Job.DONE):
                j.reset()
        self._refresh()
        if self.running:
            self._pump()

    def _cancel(self, jobs):
        for j in jobs:
            j.cancel()
        self._refresh()

    def _remove(self, jobs):
        for j in jobs:
            self._remove_job(j)
        self._refresh()

    def _show_log(self, j):
        w = Gtk.Window(title=f"Log – {disp(Path(j.src).name)}", transient_for=self.win)
        w.set_default_size(900, 450)
        view = Gtk.TextView(editable=False, monospace=True, wrap_mode=Gtk.WrapMode.NONE,
                            left_margin=6, right_margin=6, top_margin=6, bottom_margin=6)
        view.get_buffer().set_text("\n".join(j.log) or "(no output yet)")
        scroll = Gtk.ScrolledWindow()
        scroll.add(view)
        w.add(scroll)
        w.show_all()

    def _on_close(self, *_):
        busy = [j for j in self.jobs if j.state in (Job.PROBING, Job.RUNNING)]
        if busy:
            if not self._ask(f"{len(busy)} file(s) are still encoding. Stop them and quit?"):
                return True  # keep the window open
            self.running = False
            for j in busy:
                j.cancel()
        self._save_settings()
        return False


CSS = b"""
/* Text over the filled part of a progress bar in the job list: some themes
   (e.g. Chicago95) would otherwise draw it dark-on-dark. */
treeview.progressbar { color: @theme_selected_fg_color; }
"""


def load_css():
    css = Gtk.CssProvider()
    css.load_from_data(CSS)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css,
                                             Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


USAGE = """Usage: cinch [OPTION] [FILE|FOLDER...]

Drag-and-drop batch video encoder. Files and folders given on the command
line are added to the queue.

  -h, --help       show this help and exit
  -V, --version    show the version and exit
"""


def main():
    if len(sys.argv) > 1 and sys.argv[1] in ("-h", "--help"):
        print(USAGE, end="")
        return
    if len(sys.argv) > 1 and sys.argv[1] in ("-V", "--version"):
        print(f"{APP_NAME} {__version__}")
        return
    GLib.set_prgname("cinch")
    Gdk.set_program_class("Cinch")  # X11 window class; must match StartupWMClass
    GLib.set_application_name(APP_NAME)
    load_css()
    icons = Gtk.IconTheme.get_default()
    Gtk.Window.set_default_icon_name("cinch" if icons.has_icon("cinch") else "video-x-generic")
    files = sys.argv[1:]
    app = Gtk.Application(flags=Gio.ApplicationFlags.NON_UNIQUE)

    def activate(app):
        w = MainWindow(app)
        if files:
            w.add_paths(files, explicit=True)

    app.connect("activate", activate)
    sys.exit(app.run(sys.argv[:1]))


if __name__ == "__main__":
    main()
