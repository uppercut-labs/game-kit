# uppercut-ps-adpcm

Compresses 16-bit sound into the format the PlayStation and PlayStation 2 sound chips play, 28 samples to 16 bytes, and decodes it the way they do, down to the rounding. It makes loops that do not click, sets the flags that tell the chip where to go round or stop, and reads and writes VAG files. Python 3.10 or newer, standard library only.

## Install

```sh
pip install uppercut-ps-adpcm
```

The command is `ps-adpcm`.

A C compiler (`cc`, `clang` or `gcc`) makes compressing about fifty times faster. The package builds its encoder with it the first time, in `~/.cache/ps-adpcm`, or the folder `PS_ADPCM_CACHE` names. Without one, and on Windows, Python does the same work and gives the same bytes, at about the speed the sound plays.

## Use

```console
$ ps-adpcm encode hum.wav hum.vag --loop-start 0
hum.vag: 1280 bytes, noise 43.7 dB below the sound
$ ps-adpcm show hum.vag
name   hum
rate   22050
length 0.102 s in 80 blocks
loop   block 0 to 79
$ ps-adpcm decode hum.vag heard.wav --seconds 5
```

For a sound bank of your own, without the VAG header:

```python
from uppercut_ps_adpcm import decode, encode, encode_loop, encode_once, noise_below

samples = [round(9000 * ((at % 56) / 28 - 1)) for at in range(56 * 40)]

once = encode_once(samples)  # plays, then the chip silences the voice
round_and_round = encode_loop(samples)  # flags on the first and last blocks
stream = encode(samples, restarts=[0, 40])  # no flags: your driver jumps to block 0 or 40
print(len(once), noise_below(samples, decode(once)) > 25)
```

## Exports

| Name | What it does |
| --- | --- |
| `encode(samples, *, restarts=(), engine="auto")` | Blocks with no flags. `restarts` are the blocks a player may jump to. |
| `encode_loop(samples, *, loop_start=0)` | A sound that repeats for good from a sample. |
| `encode_once(samples, *, ending="stop")` | A sound that plays once. `"stop"` has the chip silence the voice. `"silence"` ends in a silent block that repeats, so the voice stays on. |
| `decode(data, *, history=(0, 0))` | Every block's samples, flags ignored. |
| `play(data, count)` | What a voice gives, following the flags. |
| `noise_below(original, heard)` | How far the compression's noise is below the sound, in dB. |
| `write_vag(Vag(data, rate, name))`, `read_vag(file)` | A VAG file with one channel. |
| `SILENT_BLOCK`, `BLOCK_SAMPLES`, `BLOCK_BYTES`, `FLAG_START`, `FLAG_REPEAT`, `FLAG_END` | The format's own numbers. Some tools start a VAG with a silent block: that is `SILENT_BLOCK + data`. |

| Command | What it does |
| --- | --- |
| `ps-adpcm encode IN.wav OUT.vag` | `--loop-start SAMPLE` to repeat, or `--ending stop` or `silence`. |
| `ps-adpcm decode IN.vag OUT.wav` | `--seconds N` plays it for that long, round its loop, for an hour at most. |
| `ps-adpcm show IN.vag` | Name, rate, length and loop. |

## Exit status

| Status | Meaning |
| --- | --- |
| 0 | Done |
| 2 | The command or a file could not be used |

## Rules it keeps

- Each block is chosen by trying every filter and step against what the chip will play, with the chip's own rounding carried along. An encoder that works in fractions drifts from the console.
- A block that a loop jumps to looks back at nothing, so it sounds the same from any block before it. Each time round is the same, sample for sample.
- A loop is whole blocks. Any other length is an error, because filling it up would put a gap in the loop.
- A loop of one block carries all three flags.

## Limits

- One channel at a time. Split stereo into two sounds.
- 4-bit VAG only: no XA sectors from a disc, no VAGi or HE-VAG.
- A VAG's rate is 1 to 192,000 samples a second, the most the PlayStation 2's chip can play. A file that says anything else is refused.
- It does not resample, and it does not play the chip's interpolation, envelope or echo.
- The chip's documents call steps 13 to 15 reserved. The decoder shifts by them as emulators do. The encoder never writes them.
- How a loop sounds on the console, through its interpolation, needs an ear on PCSX2 or the machine.

## Tests

From the repository root:

```sh
uv sync --all-packages && uv run pytest packages/uppercut-ps-adpcm
```

The sounds are made by the tests and heard back through a second decoder in `tests/plain_voice.py`. The two encoders are compared, which needs a C compiler. Tested on macOS (Apple silicon) and Linux (arm64), with clang and gcc, and on Windows 11 (x64) with the Python encoder.

## License

MIT
