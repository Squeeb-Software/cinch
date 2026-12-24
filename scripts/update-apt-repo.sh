#!/bin/bash
# Add .deb files to the Cinch apt repository and re-sign it.
#
#   scripts/update-apt-repo.sh <repo-dir> <file.deb>...
#
# <repo-dir> is a checkout of the gh-pages branch, served at
# https://squeeb-software.github.io/cinch. The signing key must be in the
# GnuPG keyring; set SIGNING_KEY to its fingerprint (or it uses the default key).
#
# Layout produced:
#   pool/main/c/cinch/*.deb
#   dists/stable/{Release,InRelease,Release.gpg}
#   dists/stable/main/binary-<arch>/Packages{,.gz,.xz}
#   cinch-archive-keyring.{gpg,asc}, index.html
#
# Copyright (C) 2026 Libre Life
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail

if [ $# -lt 2 ]; then
    echo "usage: $0 <repo-dir> <file.deb>..." >&2
    exit 2
fi
HERE=$(cd "$(dirname "$0")/.." && pwd)
REPO=$(cd "$1" && pwd)
shift

SUITE=stable
COMPONENT=main
# Cinch 2 is amd64 only. Version 1 is Architecture: all, so the others keep finding that.
ARCHES="amd64 arm64 armhf i386 all"

install -d "$REPO/pool/$COMPONENT/c/cinch"
for deb in "$@"; do
    install -m644 "$deb" "$REPO/pool/$COMPONENT/c/cinch/"
done

cd "$REPO"
rm -rf "dists/$SUITE"
for arch in $ARCHES; do
    dir=dists/$SUITE/$COMPONENT/binary-$arch
    install -d "$dir"
    apt-ftparchive --arch "$arch" packages "pool/$COMPONENT" > "$dir/Packages"
    gzip -9nk "$dir/Packages"
    xz -9k "$dir/Packages"
done

TMP=$(mktemp)
trap 'rm -f "$TMP"' EXIT
apt-ftparchive \
    -o APT::FTPArchive::Release::Origin="Cinch" \
    -o APT::FTPArchive::Release::Label="Cinch" \
    -o APT::FTPArchive::Release::Suite="$SUITE" \
    -o APT::FTPArchive::Release::Codename="$SUITE" \
    -o APT::FTPArchive::Release::Architectures="$ARCHES" \
    -o APT::FTPArchive::Release::Components="$COMPONENT" \
    -o APT::FTPArchive::Release::Description="Cinch - drag-and-drop batch video encoder" \
    release "dists/$SUITE" > "$TMP"
mv "$TMP" "dists/$SUITE/Release"

KEYARG=()
[ -n "${SIGNING_KEY:-}" ] && KEYARG=(--local-user "$SIGNING_KEY")
gpg --batch --yes "${KEYARG[@]}" --digest-algo SHA512 --clearsign \
    -o "dists/$SUITE/InRelease" "dists/$SUITE/Release"
gpg --batch --yes "${KEYARG[@]}" --digest-algo SHA512 --armor --detach-sign \
    -o "dists/$SUITE/Release.gpg" "dists/$SUITE/Release"

install -m644 "$HERE/packaging/cinch-archive-keyring.gpg" cinch-archive-keyring.gpg
install -m644 "$HERE/packaging/cinch-archive-keyring.asc" cinch-archive-keyring.asc
install -m644 "$HERE/packaging/cinch.sources" cinch.sources
LATEST=$(find pool/$COMPONENT/c/cinch -name "*.deb" | sort -V | tail -1)
sed -e "s|@LATEST@|$LATEST|g" -e "s|@VERSION@|$(dpkg-deb -f "$LATEST" Version)|g" \
    "$HERE/packaging/apt-index.html" > index.html
touch .nojekyll

echo "Repository updated: $(find pool/$COMPONENT/c/cinch -name "*.deb" | wc -l) package(s), latest $LATEST"
