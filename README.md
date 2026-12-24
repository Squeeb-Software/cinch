<div align="center">

<img src="packaging/cinch.svg" width="96" height="96" alt="Cinch icon">

# Cinch

**Drag-and-drop batch video encoder for Linux.**<br>
Drop in videos, pick a preset, and Cinch works through the queue with ffmpeg, on your NVIDIA GPU or the CPU.

[![CI](https://github.com/Squeeb-Software/cinch/actions/workflows/ci.yml/badge.svg)](https://github.com/Squeeb-Software/cinch/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/Squeeb-Software/cinch?color=4a9a1e)](https://github.com/Squeeb-Software/cinch/releases/latest)
[![License: GPL v3](https://img.shields.io/badge/license-GPL--3.0-blue.svg)](LICENSE)
[![apt repository](https://img.shields.io/badge/apt-squeeb--software.github.io%2Fcinch-A81D33?logo=debian)](https://squeeb-software.github.io/cinch/)

<img src="docs/screenshot.png" alt="Cinch encoding two videos in parallel" width="820">

</div>

## Features

- **Drag and drop**: drop files or whole folders on the window, or pass them on the command line.
- **GPU encoding**: H.264, HEVC and AV1 through NVIDIA NVENC, with hardware decoding when possible.
- **Fast AV1 on the CPU**: [av1enc](https://github.com/librelifecode/av1enc), made for Cinch, encodes 1080p at about 170 frames a second on an 8-core i7-10700F.
- **More CPU encoders**: AV1 (SVT-AV1) for the smallest files, and VP9 (libvpx).
- **Output formats**: MP4, MKV, WebM and MOV, or remux with no re-encode at all.
- **DVD-ready output**: MPEG-2 with AC-3 audio for DVD-Video, in NTSC or PAL, letterboxed to 16:9 or 4:3.
- **Two-pass encoding**: more even quality at the same file size, for VP9, DVD and NVENC.
- **System monitor**: live CPU, RAM and GPU usage (including NVENC load) in the status bar.
- **Keeps your tracks**: audio and subtitle streams are carried over or converted to fit the container.
- **Presets**: fourteen built-in presets, plus your own saved presets.
- **Batch friendly**: parallel encodes, live speed and ETA, a resolution cap, and an optional guarantee that output is never bigger than the source.
- **Updates itself**: the Debian package adds a signed apt repository, so new versions arrive with your normal system updates.

## Install

### Debian, Ubuntu, Linux Mint, Pop!_OS and other apt-based systems

Add the signed apt repository and install Cinch. After that, updates come through `apt upgrade` or your software updater.

```bash
sudo curl -fsSLo /usr/share/keyrings/cinch-archive-keyring.gpg https://squeeb-software.github.io/cinch/cinch-archive-keyring.gpg
sudo curl -fsSLo /etc/apt/sources.list.d/cinch.sources https://squeeb-software.github.io/cinch/cinch.sources
sudo apt update && sudo apt install cinch
```

### Or download the .deb

Grab `cinch_<version>_amd64.deb` from the [latest release](https://github.com/Squeeb-Software/cinch/releases/latest) and install it:

```bash
sudo apt install ./cinch_*_amd64.deb
```

The package adds the same apt repository, so you get updates either way.

### Run from source

See [`blood/README.md`](blood/README.md) for what it needs, then:

```bash
git clone https://github.com/Squeeb-Software/cinch.git
cd cinch/blood
blood pkg fetch
BLOOD_CC="$PWD/linux-cc" blood build cinch.main -o ./cinch
./cinch
```

### Requirements

| | |
|---|---|
| OS | 64-bit Linux: Debian 12+, Ubuntu 24.04+ or similar |
| Processor | Intel or AMD with AVX2 (most since 2015) |
| Runtime | ffmpeg, a Vulkan driver (Mesa's comes with the package) and zenity |
| GPU encoding | NVIDIA GPU with NVENC and the proprietary driver. AV1 needs an RTX 40-series or newer card |
| CPU encoding | av1enc comes with the package. For the others, your ffmpeg must be built with `libsvtav1` / `libvpx` (Debian's is) |

On ARM, the apt repository still installs Cinch 1.1, the Python version. On a 64-bit PC that is too old for Cinch 2, ask for it by name:

```bash
sudo apt install cinch=1.1.0 && sudo apt-mark hold cinch
```

## Usage

1. Start **Cinch** from your applications menu, or run `cinch`.
2. Drop videos or folders on the window, or use **Add files…** / **Add folder…**.
3. Choose a preset, or tune the container, codec, quality, speed and resolution.
4. Press **Start encoding**.

Turn on **Start encoding as soon as files are dropped** to make Cinch a one-step converter.

```text
cinch [OPTION] [FILE|FOLDER...]

  -h, --help       show help and exit
  -V, --version    show the version and exit
```

### Built-in presets

| Preset | Encoder | Good for |
|---|---|---|
| MP4 · H.264 – plays everywhere | NVENC | Maximum compatibility |
| MP4 · HEVC – about half the size | NVENC | Smaller files for modern devices |
| MP4 · AV1 – small and fast (CPU) | av1enc | Quick AV1 on any machine |
| MP4 · AV1 – small, GPU | NVENC | Smallest GPU encodes (RTX 40+) |
| MP4 · 720p – small for sharing | NVENC | Messaging and email |
| MKV · HEVC – keeps all audio & subtitles | NVENC | Films and series |
| WebM · AV1 – small and fast (CPU) | av1enc | Quick AV1 for the web |
| WebM · AV1 – smallest files (CPU) | SVT-AV1 | Best compression |
| MKV · AV1 – archive, keeps everything (CPU) | SVT-AV1 | Long-term archiving |
| WebM · VP9 – for web browsers (CPU) | libvpx | Web embedding |
| DVD · NTSC – for DVD players (US, Japan…) | MPEG-2 | Burning to DVD, two-pass |
| DVD · PAL – for DVD players (Europe, Australia…) | MPEG-2 | Burning to DVD, two-pass |
| Remux to MKV – no re-encode, instant | copy | Changing the container only |
| Remux to MP4 – no re-encode, instant | copy | Changing the container only |

Settings and your own presets are saved in `~/.config/cinch/settings.json`.

## Updates and the apt repository

The repository at **<https://squeeb-software.github.io/cinch>** is rebuilt and signed by CI every time a release is tagged. Its signing key fingerprint is:

```text
9C1C E97F 0195 2954 142E  F0A4 52DD 0752 6C15 7EAE
```

To uninstall Cinch and remove the repository:

```bash
sudo apt purge cinch && sudo rm -f /usr/share/keyrings/cinch-archive-keyring.gpg
```

## Building the package

```bash
./build-deb.sh          # -> dist/cinch_<version>_amd64.deb
```

The version comes from `VERSION` in [`blood/catalog.blood`](blood/catalog.blood). See [CONTRIBUTING.md](CONTRIBUTING.md) for what it needs and how releases are made.

## Contributing

Bug reports, ideas and pull requests are welcome. Please read [CONTRIBUTING.md](CONTRIBUTING.md) and open an [issue](https://github.com/Squeeb-Software/cinch/issues) first for larger changes.

## License

Copyright © 2026 Libre Life.

Cinch is free software, released under the [GNU General Public License v3.0 or later](LICENSE).
