#!/bin/sh
# Installs what building Cinch needs and Debian doesn't have, for CI. Run it as root:
#   - the Blood compiler, in /opt/blood
#   - wgpu-native, which draws the window, in /usr/local
#   - av1enc, in blood/
#
# Copyright (C) 2026 Libre Life
# SPDX-License-Identifier: GPL-3.0-or-later
set -eu
cd "$(dirname "$0")/.."

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

# fetch URL SHA256 NAME
fetch() {
    curl -fsSL --retry 3 -o "$tmp/$3" "$1"
    echo "$2  $tmp/$3" | sha256sum -c -
}

fetch https://github.com/anomalyco/blood/releases/download/v0.0.21/blood-0.0.21-linux-x86_64.tar.gz \
    d04da5052614a835d88a8b8f8e6a49d1a0351bdb8d20b0428f71d397247ab53c blood.tar.gz
mkdir -p /opt/blood
tar -xzf "$tmp/blood.tar.gz" -C /opt/blood

fetch https://github.com/gfx-rs/wgpu-native/releases/download/v29.0.1.1/wgpu-linux-x86_64-release.zip \
    95a4d90c071005a98d03eab348beaa6b07e16eb00d1dcdb9f8348f75eb97ec5a wgpu.zip
unzip -q "$tmp/wgpu.zip" -d "$tmp/wgpu"
install -Dm644 "$tmp/wgpu/lib/libwgpu_native.so" /usr/local/lib/libwgpu_native.so
install -Dm644 -t /usr/local/include/webgpu "$tmp"/wgpu/include/webgpu/*.h
ldconfig

fetch https://github.com/librelifecode/av1enc/releases/download/v0.1.0/av1enc-0.1.0-linux-x86_64.tar.gz \
    73504a7a3b5a699a6680ad7ef5c91937eca032bc3031047277cf720ad7680a7e av1enc.tar.gz
tar -xzf "$tmp/av1enc.tar.gz" -C "$tmp"
install -m755 "$tmp/av1enc-0.1.0-linux-x86_64/av1enc" blood/av1enc
