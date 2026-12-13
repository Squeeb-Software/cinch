#!/bin/bash
# Build the Debian package for Cinch.
#
#   ./build-deb.sh                 -> dist/cinch_<version>_all.deb
#   VERSION=1.2.0 ./build-deb.sh   (override; default is __version__ in cinch.py)
#
# Install with:  sudo apt install ./dist/cinch_<version>_all.deb
#
# Copyright (C) 2026 Libre Life
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail
umask 022

PKG=cinch
HERE=$(cd "$(dirname "$0")" && pwd)
SRC_VERSION=$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' "$HERE/cinch.py")
VERSION=${VERSION:-$SRC_VERSION}
MAINTAINER=${MAINTAINER:-"Libre Life <364239721+librelifecode@users.noreply.github.com>"}
HOMEPAGE=https://github.com/Squeeb-Software/cinch
# Reproducible timestamps: last commit time if in git, else now.
export SOURCE_DATE_EPOCH=${SOURCE_DATE_EPOCH:-$(git -C "$HERE" log -1 --format=%ct 2>/dev/null || date +%s)}

if [ "$VERSION" != "$SRC_VERSION" ]; then
    echo "warning: building $VERSION but cinch.py says $SRC_VERSION" >&2
fi

STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT
ROOT=$STAGE/${PKG}_${VERSION}_all

# --- program -----------------------------------------------------------------
install -Dm755 "$HERE/cinch.py" "$ROOT/usr/share/$PKG/cinch.py"
sed -i "s/^__version__ = \".*\"$/__version__ = \"$VERSION\"/" "$ROOT/usr/share/$PKG/cinch.py"
install -d "$ROOT/usr/bin"
cat > "$ROOT/usr/bin/$PKG" <<'EOF'
#!/bin/sh
exec /usr/bin/python3 /usr/share/cinch/cinch.py "$@"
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
EOF
chmod 644 "$DOC/copyright"
printf '%s (%s) stable; urgency=medium\n\n  * New upstream release %s.\n\n -- %s  %s\n' \
    "$PKG" "$VERSION" "$VERSION" "$MAINTAINER" \
    "$(date -R -u -d "@$SOURCE_DATE_EPOCH")" | gzip -9n > "$DOC/changelog.gz"
chmod 644 "$DOC/changelog.gz"

# Shipping an apt source is deliberate (same approach as Chrome, VS Code, etc.).
install -d "$ROOT/usr/share/lintian/overrides"
echo "$PKG: package-installs-apt-sources [etc/apt/sources.list.d/cinch.sources]" \
    > "$ROOT/usr/share/lintian/overrides/$PKG"
chmod 644 "$ROOT/usr/share/lintian/overrides/$PKG"

# --- control ---------------------------------------------------------------------
install -d "$ROOT/DEBIAN"
echo "/etc/apt/sources.list.d/cinch.sources" > "$ROOT/DEBIAN/conffiles"
SIZE=$(du -sk --exclude=DEBIAN "$ROOT" | cut -f1)
cat > "$ROOT/DEBIAN/control" <<EOF
Package: $PKG
Version: $VERSION
Section: video
Priority: optional
Architecture: all
Depends: python3 (>= 3.9), python3-gi, python3-gi-cairo, gir1.2-gtk-3.0, gir1.2-pango-1.0, ffmpeg
Suggests: nvidia-driver
Installed-Size: $SIZE
Maintainer: $MAINTAINER
Homepage: $HOMEPAGE
Description: drag-and-drop batch video encoder
 Cinch batch-encodes videos with ffmpeg. Drop files or folders on the
 window, pick a preset, and it works through the queue.
 .
 H.264, HEVC and AV1 are encoded on an NVIDIA GPU (NVENC) when one is
 available; AV1 and VP9 can also be encoded on the CPU (SVT-AV1, libvpx).
 Output to MP4, MKV, WebM or MOV, keeping audio and subtitle tracks.
 .
 Installing this package adds the Cinch apt repository so that updates
 arrive through the normal system updates.
EOF

find "$ROOT" -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +
mkdir -p "$HERE/dist"
OUT=$HERE/dist/${PKG}_${VERSION}_all.deb
fakeroot dpkg-deb --root-owner-group --build -Zxz "$ROOT" "$OUT" >/dev/null
echo "Built $OUT"
