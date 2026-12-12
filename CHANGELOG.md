# Changelog

All notable changes to Cinch are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.0.0] - 2026-12-12

First public release.

### Added

- Drag-and-drop queue for files and folders, plus command-line file arguments.
- GPU encoding through NVIDIA NVENC: H.264, HEVC and AV1, with hardware decoding when possible.
- CPU encoding: AV1 (SVT-AV1) and VP9 (libvpx).
- MP4, MKV, WebM and MOV output, plus remuxing with no re-encode.
- Audio modes: stereo, keep the channel layout, copy, or no audio. Subtitles are kept when the container allows it.
- Ten built-in presets and user-saved presets.
- Parallel encodes, resolution cap, live progress, speed and ETA.
- "Never bigger than the source" option and auto-start on drop.
- `--help` and `--version` options.
- Debian package with desktop entry, icon, AppStream metadata and man page.
- Signed apt repository at <https://librelifecode.github.io/cinch>. The package subscribes to it so updates arrive automatically.

[Unreleased]: https://github.com/librelifecode/cinch/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/librelifecode/cinch/releases/tag/v1.0.0
