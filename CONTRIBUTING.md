# Contributing to Cinch

Thanks for your interest in improving Cinch!

## Reporting bugs

Open an [issue](https://github.com/Squeeb-Software/cinch/issues/new/choose) and include:

- the output of `cinch --version`, `ffmpeg -version | head -1` and, for GPU problems, `nvidia-smi`
- your distribution and version
- what you did, what you expected, and what happened instead
- anything Cinch printed in the terminal when started with `cinch`

## Development

Cinch is one Python file, [`cinch.py`](cinch.py), using GTK 3 through PyGObject. Run it from the checkout:

```bash
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 ffmpeg pyflakes3 shellcheck lintian
./cinch.py
```

Before opening a pull request:

```bash
pyflakes3 cinch.py
shellcheck build-deb.sh scripts/*.sh
./build-deb.sh && lintian dist/*.deb
```

CI runs the same checks on every push and pull request.

- Keep pull requests focused on one change.
- Match the existing code style (PEP 8, 110-column lines).
- Add a line under **Unreleased** in [CHANGELOG.md](CHANGELOG.md) for user-visible changes.

By contributing you agree that your work is released under the [GPL-3.0-or-later](LICENSE) license.

## Releasing (maintainers)

1. Update `__version__` in `cinch.py`, the version in `packaging/cinch.1`, and add a `<release>` to
   `packaging/io.github.librelifecode.cinch.metainfo.xml`.
2. Move the **Unreleased** notes in `CHANGELOG.md` under a new version heading.
3. Commit, then tag and push:

   ```bash
   git tag -a v1.2.3 -m "Cinch 1.2.3"
   git push origin main v1.2.3
   ```

The [Release workflow](.github/workflows/release.yml) then:

- builds and lints the `.deb`
- creates the GitHub release, using that version's CHANGELOG section as the notes
- adds the package to the apt repository on the `gh-pages` branch and signs it with the `APT_SIGNING_KEY` secret

Users get the new version with their next system update.
