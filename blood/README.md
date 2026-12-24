# Cinch in Blood

The same drag-and-drop batch video encoder as [`cinch.py`](../cinch.py), rewritten in
[Blood](https://github.com/anomalyco/blood) with a Blood UI window. It builds the same ffmpeg
commands and shares its settings and presets with the Python version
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

## Test

```sh
blood test
```

`testdata/commands.json` holds commands made by `cinch.py`, which the tests compare with this
version's. After changing `cinch.py`, make it again with
`python3 testdata/make_commands.py > testdata/commands.json`.

## Differences from the Python version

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
| `job.blood`, `queue.blood` | Encoding one file, and the list of them |
| `procs.blood`, `detect.blood`, `usage.blood` | Child processes, encoder detection, CPU/RAM/GPU load |
| `settings.blood` | Settings and saved presets |
| `drop.blood` | Files dragged from a file manager |
| `app.blood`, `view.blood`, `main.blood` | The window: what happens, how it looks, and the loop |
