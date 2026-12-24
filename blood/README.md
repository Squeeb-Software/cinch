# Cinch in Blood

The same drag-and-drop batch video encoder as [`cinch.py`](../cinch.py), rewritten in
[Blood](https://github.com/anomalyco/blood) with a Blood UI window. It builds the same ffmpeg
commands, adds the av1enc encoder, and shares its settings and presets with the Python version
(`~/.config/cinch/settings.json`).

## Build and run

Needs Blood 0.0.21, Clang 16 or newer, wgpu-native v29 with a Vulkan driver, and the libxcb headers.
Run these in this folder:

```sh
export BLOOD_CC="$PWD/linux-cc"
blood build cinch.main -o ./cinch
./cinch [FILE|FOLDER...]
```

At run time it uses `ffmpeg` and `ffprobe`, `zenity` for the file dialogs, and `xdg-open` to open files.

### av1enc

[av1enc](https://github.com/librelifecode/av1enc) is the default for AV1. Cinch looks for it beside its own
program, then on `PATH`. Install a [release](https://github.com/librelifecode/av1enc/releases/latest), or
build it into this folder:

```sh
git clone --branch v0.1.0 https://github.com/librelifecode/av1enc.git /tmp/av1enc
(cd /tmp/av1enc && BLOOD_CC=clang blood build av1.main -o ./av1enc)
cp /tmp/av1enc/av1enc .
```

Without it, Cinch offers the other AV1 encoders only. They are always in the codec list, and are the better
choice for the smallest files (SVT-AV1) or 10-bit video, which av1enc makes 8-bit.

av1enc has no bitrate limit, so for "Never bigger than the source" Cinch encodes a file that comes out bigger
again at lower quality.

## Test

```sh
blood test
```

`testdata/commands.json` holds commands made by `cinch.py`, which the tests compare with this
version's. After changing `cinch.py`, make it again with
`python3 testdata/make_commands.py > testdata/commands.json`.

## Differences from the Python version

- The Python version doesn't have av1enc. It leaves out presets that use it, and opens with another codec
  if it was the last one used here.
- Blood UI only hears the left mouse button on Linux. What was in the right-click menu is now in a bar
  that appears below the list when files are selected.
- Help for a setting appears below the settings on the left instead of in a tooltip.
- Codecs that don't fit the container are left out of the list instead of greyed out.
- The log opens inside the window.
- Dropping files needs X11 or XWayland, because Blood UI has no file drops of its own (`drop.blood`
  adds them). On a desktop with both, Cinch uses XWayland.
- Files whose names aren't valid UTF-8 can't be added.
- Columns can't be resized.

## Files

| File | What it does |
|---|---|
| `catalog.blood` | Containers, codecs and built-in presets |
| `media.blood`, `command.blood` | Reading ffprobe's answer and building the ffmpeg command |
| `av1enc.blood` | Finding av1enc and building the commands around it |
| `job.blood`, `queue.blood` | Encoding one file, and the list of them |
| `procs.blood`, `detect.blood`, `usage.blood` | Child processes, encoder detection, CPU/RAM/GPU load |
| `settings.blood` | Settings and saved presets |
| `drop.blood` | Files dragged from a file manager |
| `app.blood`, `view.blood`, `main.blood` | The window: what happens, how it looks, and the loop |
