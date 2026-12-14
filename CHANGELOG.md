# Changelog

All notable changes to Cinch are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.1.0] - 2026-12-13

### Added

- Two-pass encoding option. VP9 and DVD run two full passes; NVENC uses its built-in full-resolution analysis pass. The progress bar shows which pass is running.
- DVD output: MPEG-2 for DVD-Video in NTSC (720×480, 29.97 fps) or PAL (720×576, 25 fps), with AC-3 audio at 48 kHz in a DVD-compliant `.mpg` program stream. Any picture shape is letterboxed or pillarboxed into 16:9 or 4:3, and the quality setting becomes the video bitrate.
- Two new presets: "DVD · NTSC" and "DVD · PAL" (two-pass by default).
- CPU, RAM and GPU usage meters in the status bar. Hover a meter for details, including video memory and NVENC load on NVIDIA cards. AMD GPUs are read from sysfs.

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

[Unreleased]: https://github.com/Squeeb-Software/cinch/compare/v1.1.0...HEAD
[1.1.0]: https://github.com/Squeeb-Software/cinch/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/Squeeb-Software/cinch/releases/tag/v1.0.0
