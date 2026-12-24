# Contributing to Cinch

Thanks for your interest in improving Cinch!

## Reporting bugs

Open an [issue](https://github.com/Squeeb-Software/cinch/issues/new/choose) and include:

- the output of `cinch --version`, `ffmpeg -version | head -1` and, for GPU problems, `nvidia-smi`
- your distribution and version
- what you did, what you expected, and what happened instead
- anything Cinch printed in the terminal when started with `cinch`

## Development

Cinch is written in [Blood](https://github.com/anomalyco/blood), in the [`blood`](blood) folder. Its
[README](blood/README.md) lists the files and what building needs. On Debian, that is Blood 0.0.21 and
wgpu-native 29 (see [`scripts/get-build-deps.sh`](scripts/get-build-deps.sh) for the versions CI uses), and:

```bash
sudo apt install clang lld libxcb1-dev libwayland-dev libxkbcommon-dev libharfbuzz-dev libfontconfig-dev \
  libfreetype-dev ffmpeg zenity shellcheck lintian fakeroot dpkg-dev
```

[`cinch.py`](cinch.py) is Cinch 1.1, kept because the tests compare the ffmpeg commands of both.

Run `blood pkg fetch` in `blood/` once, to get Blood UI. Before opening a pull request:

```bash
(cd blood && export BLOOD_CC="$PWD/linux-cc" && blood check && blood test)
shellcheck build-deb.sh scripts/*.sh blood/linux-cc
./build-deb.sh && lintian dist/*.deb
```

CI runs the same checks on every push and pull request, then installs the package on Debian and Ubuntu and
encodes a video with it.

- Keep pull requests focused on one change.
- Match the existing code style.
- Add a line under **Unreleased** in [CHANGELOG.md](CHANGELOG.md) for user-visible changes.

By contributing you agree that your work is released under the [GPL-3.0-or-later](LICENSE) license.

## Releasing (maintainers)

1. Update `VERSION` in `blood/catalog.blood`, `version` in `blood/package.blood` and the version in
   `packaging/cinch.1`, and add a `<release>` to `packaging/io.github.librelifecode.cinch.metainfo.xml`.
2. Move the **Unreleased** notes in `CHANGELOG.md` under a new version heading.
3. Commit, then tag and push:

   ```bash
   git tag -a v1.2.3 -m "Cinch 1.2.3"
   git push origin main v1.2.3
   ```

The [Release workflow](.github/workflows/release.yml) then:

- builds and lints the `.deb`, and tries it on each supported system
- creates the GitHub release, using that version's CHANGELOG section as the notes
- adds the package to the apt repository on the `gh-pages` branch and signs it with the `APT_SIGNING_KEY` secret

Users get the new version with their next system update.
