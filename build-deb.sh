#!/bin/bash
# Build the Debian package for Cinch.
#
#   ./build-deb.sh                 -> dist/cinch_<version>_amd64.deb
#
# Needs Blood, Clang, wgpu-native in /usr/local and av1enc in blood/ (see CONTRIBUTING.md), and
# dpkg-dev and fakeroot. The version is VERSION in blood/catalog.blood.
#
# Install with:  sudo apt install ./dist/cinch_<version>_amd64.deb
#
# Copyright (C) 2026 Libre Life
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail
umask 022

PKG=cinch
HERE=$(cd "$(dirname "$0")" && pwd)
VERSION=$(sed -n 's/^pub const VERSION: str = "\(.*\)"$/\1/p' "$HERE/blood/catalog.blood")
ARCH=amd64
LIBDIR=/usr/lib/$PKG
MAINTAINER=${MAINTAINER:-"Libre Life <364239721+librelifecode@users.noreply.github.com>"}
HOMEPAGE=https://github.com/Squeeb-Software/cinch
# Reproducible timestamps: last commit time if in git, else now.
export SOURCE_DATE_EPOCH=${SOURCE_DATE_EPOCH:-$(git -C "$HERE" log -1 --format=%ct 2>/dev/null || date +%s)}

if ! grep -q "^    version: \"$VERSION\"$" "$HERE/blood/package.blood"; then
    echo "catalog.blood says $VERSION, but package.blood has another version" >&2
    exit 1
fi
for file in "$HERE/blood/av1enc" /usr/local/lib/libwgpu_native.so; do
    [ -e "$file" ] || { echo "$file is missing: see CONTRIBUTING.md" >&2; exit 1; }
done

STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT
ROOT=$STAGE/${PKG}_${VERSION}_$ARCH

# --- program -----------------------------------------------------------------
(cd "$HERE/blood" && CINCH_LIBDIR=$LIBDIR BLOOD_CC=$PWD/linux-cc blood build cinch.main -o "$STAGE/cinch")
install -Dm755 -s "$STAGE/cinch" "$ROOT$LIBDIR/cinch"
install -Dm755 -s "$HERE/blood/av1enc" "$ROOT$LIBDIR/av1enc"
install -Dm644 -s /usr/local/lib/libwgpu_native.so "$ROOT$LIBDIR/libwgpu_native.so"
install -d "$ROOT/usr/bin"
cat > "$ROOT/usr/bin/$PKG" <<'EOF'
#!/bin/sh
# Blood makes programs for x86-64-v3 processors. Others would only say "Illegal instruction".
if ! grep -qw avx2 /proc/cpuinfo; then
    text="Cinch 2 needs a processor with AVX2 (most since 2015). Cinch 1.1.0 runs without it: sudo apt install cinch=1.1.0"
    echo "cinch: $text" >&2
    [ -t 2 ] || zenity --error --title=Cinch --text="$text"
    exit 1
fi
exec /usr/lib/cinch/cinch "$@"
EOF
chmod 755 "$ROOT/usr/bin/$PKG"

# --- desktop integration -------------------------------------------------------
install -Dm644 "$HERE/packaging/cinch.desktop" "$ROOT/usr/share/applications/$PKG.desktop"
install -Dm644 "$HERE/packaging/cinch.svg" "$ROOT/usr/share/icons/hicolor/scalable/apps/$PKG.svg"
install -Dm644 "$HERE/packaging/io.github.librelifecode.cinch.metainfo.xml" \
    "$ROOT/usr/share/metainfo/io.github.librelifecode.cinch.metainfo.xml"
install -d "$ROOT/usr/share/man/man1"
gzip -9n < "$HERE/packaging/cinch.1" > "$ROOT/usr/share/man/man1/$PKG.1.gz"
chmod 644 "$ROOT/usr/share/man/man1/$PKG.1.gz"

# --- apt repository: installing the .deb subscribes the system to updates -------
install -Dm644 "$HERE/packaging/cinch-archive-keyring.gpg" "$ROOT/usr/share/keyrings/cinch-archive-keyring.gpg"
install -Dm644 "$HERE/packaging/cinch.sources" "$ROOT/etc/apt/sources.list.d/cinch.sources"

# --- documentation ---------------------------------------------------------------
DOC=$ROOT/usr/share/doc/$PKG
install -d "$DOC"
cat > "$DOC/copyright" <<EOF
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: Cinch
Upstream-Contact: $MAINTAINER
Source: $HOMEPAGE

Files: *
Copyright: 2026 Libre Life
License: GPL-3+

Files: usr/lib/cinch/libwgpu_native.so
Copyright: 2021 The gfx-rs developers
License: Expat
Comment: wgpu-native 29.0.1.1, https://github.com/gfx-rs/wgpu-native
 It may also be used under the Apache License 2.0.

Files: usr/lib/cinch/cinch usr/lib/cinch/av1enc
Copyright: 2026 Libre Life
 2026 Anomaly
License: GPL-3+ and Expat
Comment: Both programs contain parts of Blood's standard library, and Cinch
 also contains Blood UI. Their notices are in the blood folder beside this file.

License: GPL-3+
 This program is free software: you can redistribute it and/or modify
 it under the terms of the GNU General Public License as published by
 the Free Software Foundation, either version 3 of the License, or
 (at your option) any later version.
 .
 This program is distributed in the hope that it will be useful,
 but WITHOUT ANY WARRANTY; without even the implied warranty of
 MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 GNU General Public License for more details.
 .
 On Debian systems, the complete text of the GNU General Public
 License version 3 can be found in "/usr/share/common-licenses/GPL-3".

License: Expat
 Permission is hereby granted, free of charge, to any person obtaining a copy
 of this software and associated documentation files (the "Software"), to deal
 in the Software without restriction, including without limitation the rights
 to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
 copies of the Software, and to permit persons to whom the Software is
 furnished to do so, subject to the following conditions:
 .
 The above copyright notice and this permission notice shall be included in all
 copies or substantial portions of the Software.
 .
 THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
 IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
 FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
 AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
 LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
 OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
 SOFTWARE.
EOF
chmod 644 "$DOC/copyright"
TOOLCHAIN=$(dirname "$(readlink -f "$(command -v blood)")")
install -Dm644 -t "$DOC/blood" "$TOOLCHAIN/LICENSE" "$TOOLCHAIN/THIRD-PARTY-NOTICES.md" "$TOOLCHAIN/UNICODE-LICENSE.txt"
printf '%s (%s) stable; urgency=medium\n\n  * New upstream release %s.\n\n -- %s  %s\n' \
    "$PKG" "$VERSION" "$VERSION" "$MAINTAINER" \
    "$(date -R -u -d "@$SOURCE_DATE_EPOCH")" | gzip -9n > "$DOC/changelog.gz"
chmod 644 "$DOC/changelog.gz"

# Shipping an apt source is deliberate (same approach as Chrome, VS Code, etc.).
install -d "$ROOT/usr/share/lintian/overrides"
cat > "$ROOT/usr/share/lintian/overrides/$PKG" <<EOF
$PKG: package-installs-apt-sources [etc/apt/sources.list.d/cinch.sources]
# Blood UI adds this one, for wgpu-native. The package's own copy is found first.
$PKG: custom-library-search-path RUNPATH /usr/local/lib [usr/lib/cinch/cinch]
EOF
chmod 644 "$ROOT/usr/share/lintian/overrides/$PKG"

# --- control ---------------------------------------------------------------------
install -d "$ROOT/DEBIAN"
echo "/etc/apt/sources.list.d/cinch.sources" > "$ROOT/DEBIAN/conffiles"
# The Debian packages that have the libraries it's linked to.
mkdir "$STAGE/debian"
echo "Source: $PKG" > "$STAGE/debian/control"
LIBS=$(cd "$STAGE" && dpkg-shlibdeps -O --ignore-missing-info -l"$ROOT$LIBDIR" \
    "$ROOT$LIBDIR/cinch" "$ROOT$LIBDIR/av1enc" "$ROOT$LIBDIR/libwgpu_native.so" | sed -n 's/^shlibs:Depends=//p')
SIZE=$(du -sk --exclude=DEBIAN "$ROOT" | cut -f1)
cat > "$ROOT/DEBIAN/control" <<EOF
Package: $PKG
Version: $VERSION
Section: video
Priority: optional
Architecture: $ARCH
Depends: $LIBS, libvulkan1, mesa-vulkan-drivers | vulkan-icd, ffmpeg, zenity, xdg-utils
Suggests: nvidia-driver
Installed-Size: $SIZE
Maintainer: $MAINTAINER
Homepage: $HOMEPAGE
Description: drag-and-drop batch video encoder
 Cinch batch-encodes videos with ffmpeg. Drop files or folders on the
 window, pick a preset, and it works through the queue.
 .
 H.264, HEVC and AV1 are encoded on an NVIDIA GPU (NVENC) when one is
 available; AV1 and VP9 can also be encoded on the CPU (av1enc, SVT-AV1,
 libvpx).
 Output to MP4, MKV, WebM or MOV, keeping audio and subtitle tracks.
 .
 Installing this package adds the Cinch apt repository so that updates
 arrive through the normal system updates.
EOF

find "$ROOT" -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +
mkdir -p "$HERE/dist"
OUT=$HERE/dist/${PKG}_${VERSION}_$ARCH.deb
fakeroot dpkg-deb --root-owner-group --build -Zxz "$ROOT" "$OUT" >/dev/null
echo "Built $OUT"
