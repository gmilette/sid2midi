# sid2midi

Convert Commodore 64 **SID** music files to **MIDI** (with optional WAV previews).

A SID file isn't a score — it's 6502 machine code plus a player routine that writes to the SID chip's registers about 50 times a second. `sid2midi` runs that player on an emulated 6502, logs the register writes frame by frame, and reconstructs MIDI notes from the oscillator frequency and gate transitions of each of the chip's three voices. It handles multi-subtune files and trims endless loops down to intro-plus-one-loop.

---

## Features

- Plays the real player routine on an emulated 6502 (no guesswork about note tables).
- Per-voice note reconstruction from frequency + gate, across all three SID voices.
- Multi-subtune support — convert one subtune or the whole file at once.
- Loop detection to avoid emitting endless repeats.
- Optional SID-style WAV render so you can audition a subtune without a player.
- Self-contained: the emulator core builds itself on first run.

## How it works

```
SID file ──▶ 6502 emulator runs init once, then play() once per PAL frame
         ──▶ every write to $D400–$D418 is captured per frame
         ──▶ frequency → pitch, gate 0→1/1→0 → note on/off, per voice
         ──▶ loop trim ──▶ MIDI (3 tracks) [+ optional WAV]
```

## Requirements

- A C compiler (`cc`, `clang`, or `gcc`) — used once to build the emulator core. On macOS this comes with the Xcode command-line tools; on Debian/Ubuntu, `build-essential`.
- Python 3.9+
- Python packages: [`mido`](https://mido.readthedocs.io/) (MIDI output, required) and [`numpy`](https://numpy.org/) (only needed for `--wav`).

```bash
pip install -r requirements.txt
```

## Install

```bash
git clone https://github.com/<you>/sid2midi.git
cd sid2midi
pip install -r requirements.txt
```

The emulator binary compiles automatically the first time you run a conversion. To build it yourself:

```bash
cd src && make          # or: cc -O2 -DNMOS6502 -o harness harness.c fake6502.c
```

## Quick start

Grab a tune, look at what's inside it, and convert it — start to finish:

```bash
# 1. Get a SID (any file from HVSC works; this is just an example path)
curl -O https://hvsc.c64.org/download/C64Music/MUSICIANS/H/Hubbard_Rob/Commando.sid

# 2. See what's in it
python3 sid2midi.py info Commando.sid

# 3. Convert everything to MIDI (and render audio previews)
python3 sid2midi.py convert Commando.sid --wav

# 4. Your files are in ./out
ls out
```

**Example output**

```console
$ python3 sid2midi.py info tune.sid
      name: Example Tune
    author: Some Composer
  released: 1987 Some Publisher
     magic: PSID
   version: 2
     songs: 4
     start: 1
      load: 1000  init: 1000  play: 1003
```

```console
$ python3 sid2midi.py convert tune.sid --wav
building harness: cc -O2 -DNMOS6502 -o src/harness src/harness.c src/fake6502.c
subtune  1:  212 notes -> out/tune_subtune01.mid  + tune_subtune01.wav
subtune  2:   88 notes -> out/tune_subtune02.mid  + tune_subtune02.wav
subtune  3:    6 notes -> out/tune_subtune03.mid  + tune_subtune03.wav
subtune  4: silent/empty, skipped
```

Just want one track? Pass its number (1-based) — handy once `info` tells you the subtune count:

```bash
python3 sid2midi.py convert tune.sid -s 2 -o my_midis
```

Then open the resulting `.mid` in any DAW or notation editor (Logic, Ableton, MuseScore, GarageBand) and remap the three voices to whatever instruments you like.

## Usage

Show a file's header and subtune count:

```bash
python3 sid2midi.py info tune.sid
```

Convert every subtune to MIDI (written to `./out`):

```bash
python3 sid2midi.py convert tune.sid
```

Convert a single subtune (1-based), choose the output folder, and also render audio:

```bash
python3 sid2midi.py convert tune.sid -s 9 -o out --wav
```

### Options

| Option | Description | Default |
| --- | --- | --- |
| `-s`, `--subtune N` | Convert only subtune N (1-based). Omit to convert all. | all |
| `-o`, `--out DIR` | Output directory. | `out` |
| `--frames N` | Max frames to run per subtune (~50 frames = 1 second). | `3000` |
| `--wav` | Also render a SID-style WAV next to each MIDI. | off |

If your compiler isn't `cc`, set it via the environment:

```bash
CC=gcc python3 sid2midi.py convert tune.sid
```

## Where to get SID files

The [High Voltage SID Collection (HVSC)](https://hvsc.c64.org) is the canonical archive of C64 music. You can browse and preview individual tunes online at [DeepSID](https://deepsid.chordian.net).

## Output and limitations

The conversion is faithful to **pitch and timing**, but it is a reconstruction, not a lossless export. Keep these in mind:

- **SID-only features are dropped.** Filter sweeps, pulse-width modulation, ring modulation, and hard sync have no MIDI equivalent. **Digitized samples produce no notes at all** — MIDI has no audio data.
- **Timing assumes 50 Hz PAL.** Notes are correct; absolute tempo can be slightly off for CIA-timed or NTSC tunes. Nothing is quantized to a musical grid.
- **Arpeggios appear as fast single notes.** The SID fakes chords by rapidly cycling one voice; that comes through literally. Collapse them in a DAW if you want sustained chords.
- **Loop handling.** Each subtune is trimmed to intro-plus-one-loop. On tunes that end on a sustained chord or loop seamlessly, the very end may be clipped a touch — raise `--frames` if a tail is missing, and see *Known issues*.
- **Voices → tracks.** Each of the three voices becomes its own MIDI track/channel with a synth-lead program. Remap instruments freely.

## Known issues

- Loop/tail detection can occasionally trim a sustained or seamlessly-looping ending slightly early. If a subtune's final phrase feels cut, try a larger `--frames` value first; a smarter end-of-tune heuristic is on the list.

## Project layout

```
sid2midi.py        Main CLI: build + info + convert + render
src/harness.c      Minimal PSID player: init once, play once per frame, dump registers
src/fake6502.c/.h  Third-party 6502 CPU core (see Attribution)
src/Makefile
requirements.txt
```

## Attribution and license

The 6502 core in `src/fake6502.c` / `src/fake6502.h` is **Fake6502** by Mike Chambers (2011), from the maintained fork at <https://github.com/omarandlorraine/fake6502>, licensed under the **GNU General Public License v2.0**. Because the emulator binary links this core, the compiled `harness` is covered by the GPL v2.

The glue code (`harness.c`, `sid2midi.py`) is provided under the same terms for simplicity. If you redistribute the combined tool, honor the GPL v2.

## Acknowledgments

- Mike Chambers and the `omarandlorraine/fake6502` maintainers for the 6502 core.
- The HVSC team for preserving C64 music.
- The SID file format and PSID specification.

## AI note
- Thank you Claude for writing all this code and documentation.