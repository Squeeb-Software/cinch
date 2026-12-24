# av1enc

A fast AV1 encoder written entirely in [Blood](https://github.com/anomalyco/blood), with no libraries. It
reads 8-bit 4:2:0 Y4M video and writes AV1 in an IVF file that ordinary decoders play.

It is built for speed first. It encodes 1080p at about 215 to 245 frames a second on an 8-core i7-10700F.

## Build and run

Needs Blood 0.0.21 and Clang 16 or newer. Run these in this folder:

```sh
blood build av1.main -o ./av1enc
./av1enc -q 110 input.y4m output.ivf
```

ffmpeg can feed it any video, and put the result in a container with the sound:

```sh
ffmpeg -i input.mp4 -pix_fmt yuv420p -f yuv4mpegpipe - | ./av1enc - output.ivf
ffmpeg -i output.ivf -i input.mp4 -map 0:v -map 1:a? -c copy output.mkv
```

`-q` sets the quality, from 1 (best) to 255 (smallest). Around 60 looks very good, 110 good, and 160 is for
low bitrates. `-g` sets the distance between key frames.

A file is encoded several key-frame intervals at a time, which keeps all cores busy. Standard input and
`--live` are encoded a frame at a time, split among up to 64 tiles, which is slower. `BLOOD_THREADS` limits
the number of threads.

## How it compares

Measured on 480 frames of each clip against SVT-AV1 2.3.0, through ffmpeg, with a key frame every 240.
Speed is over four quality levels. Bitrate is this encoder's at the same quality (BD-rate, luma PSNR), so
negative numbers mean this encoder needs less.

| Clip | av1enc | av1enc `--live` | SVT preset 13 | SVT preset 13 low-delay | SVT preset 10 |
|---|---|---|---|---|---|
| Swaying photo, moving object and grain, 1080p | 215 fps | 128 fps | 186 fps, +39% | 56 fps, -4% | 155 fps, +143% |
| Quick zoom into a map, 1080p | 243 fps | 155 fps | 209 fps, -6% | 68 fps, -22% | 147 fps, +41% |
| Mostly still, light grain, 720p | 861 fps | 630 fps | 527 fps, +12% | 240 fps, +13% | 400 fps, +64% |

- It is 15 to 65% faster than SVT-AV1's fastest preset, for about the same CPU time per frame at 1080p.
- SVT-AV1 compresses better on two of the three clips even then, and much better at slower presets. If size
  matters more than time, use SVT-AV1.
- The clips are made from still pictures and synthetic motion, not filmed. Real footage will differ.

## How it works

- Pictures are split into 64x64 superblocks and square blocks down to 8x8, each with a DCT of its own size.
- Each block is predicted from the previous frame with quarter-pixel motion, or from its neighbours.
- Tiles are full-width rows. Each adapts its own symbol odds, and one tile's carry over to the next frame.
- Deblocking runs inside each tile, then along the edges between tiles.
- Block differences, interpolation, transforms, quantising and filtering use AVX2 through Blood's `simd`
  types.

What it leaves out, mostly for speed: bidirectional prediction, other block shapes and transforms, CDEF,
loop restoration, film grain, 10-bit and other chroma formats, rate control, and widths above 4096.

## Test

```sh
blood test
python3 verify.py ./av1enc
```

`blood test` checks the parts against plain versions of themselves, including a range decoder written from
the specification. `verify.py` encodes clips made by ffmpeg, from 16x16 to 4096x2160, and checks that
libdav1d and libaom show exactly the frames the encoder expects.

`tab.blood` holds the default probabilities and other constants of the AV1 specification.
