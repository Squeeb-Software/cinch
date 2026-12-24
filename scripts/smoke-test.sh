#!/bin/bash
# Installs a Cinch package on a clean Debian or Ubuntu and encodes a video with it, for CI. Run it
# as root in a throwaway container:
#
#   scripts/smoke-test.sh <file.deb> [screenshot.png]
#
# Copyright (C) 2026 Libre Life
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail

deb=$(realpath "$1")
shot=${2:-}
[ -n "$shot" ] && shot=$(realpath "$shot")
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq --no-install-recommends "$deb" >/dev/null
# Only for this test, so installed after Cinch has proved it brings what it needs.
apt-get install -y -qq --no-install-recommends xvfb imagemagick >/dev/null

cinch --version
/usr/lib/cinch/av1enc --version
if ldd /usr/lib/cinch/cinch | grep "not found"; then exit 1; fi

work=$(mktemp -d)
export XDG_CONFIG_HOME=$work/config DISPLAY=:77
unset WAYLAND_DISPLAY
mkdir -p "$work/config/cinch" "$work/out"
ffmpeg -v error -f lavfi -i testsrc2=s=1280x720:r=30:d=4 -f lavfi -i sine=d=4 -c:v libx264 -c:a aac "$work/a clip.mp4"
Xvfb :77 -screen 0 1200x800x24 >/dev/null 2>&1 &
sleep 2

for codec in av1enc libsvtav1; do
    quality=140
    [ $codec = libsvtav1 ] && quality=32
    cat > "$work/config/cinch/settings.json" <<JSON
{"current": {"container": "webm", "vcodec": "$codec", "quality": $quality}, "autostart": true,
 "out_custom": true, "out_dir": "$work/out", "suffix": "_$codec"}
JSON
    cinch "$work/a clip.mp4" &
    app=$!
    out="$work/out/a clip_$codec.webm"
    for _ in $(seq 60); do
        [ -f "$out" ] && break
        kill -0 $app || { echo "Cinch ended by itself" >&2; exit 1; }
        sleep 1
    done
    sleep 1
    [ -n "$shot" ] && [ $codec = av1enc ] && import -window root "$shot"
    kill $app
    wait $app || true
    test "$(ffprobe -v error -count_frames -select_streams v -show_entries stream=codec_name,nb_read_frames \
        -of csv=p=0 "$out")" = "av1,120"
    test "$(ffprobe -v error -select_streams a -show_entries stream=codec_name -of csv=p=0 "$out")" = "opus"
    echo "$codec: ok"
done
