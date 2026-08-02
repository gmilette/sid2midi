#!/usr/bin/env python3
import argparse, os, struct, subprocess, sys, math

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "src")
HARNESS = os.path.join(SRC, "harness")

PAL_CLOCK = 985248.0
FRAME_TICKS = 20
TPB = 500
TEMPO_US = 500000
SR = 44100
FSAMP = int(SR / 50.0)

ATK = [0.002,0.008,0.016,0.024,0.038,0.056,0.068,0.080,0.100,0.250,0.500,0.800,1.0,3.0,5.0,8.0]
DR  = [0.006,0.024,0.048,0.072,0.114,0.168,0.204,0.240,0.300,0.750,1.5,2.4,3.0,9.0,15.0,24.0]


def ensure_harness():
    if os.path.exists(HARNESS):
        return
    cc = os.environ.get("CC", "cc")
    cmd = [cc, "-O2", "-DNMOS6502", "-o", HARNESS,
           os.path.join(SRC, "harness.c"), os.path.join(SRC, "fake6502.c")]
    print("building harness:", " ".join(cmd), file=sys.stderr)
    r = subprocess.run(cmd)
    if r.returncode != 0 or not os.path.exists(HARNESS):
        sys.exit("failed to build harness (need a C compiler; set CC=gcc or CC=clang)")


def read_header(path):
    d = open(path, "rb").read()
    magic = d[0:4].decode("latin1")
    ver, off, load, init, play, songs, start = struct.unpack(">HHHHHHH", d[4:18])
    if load == 0:
        load = struct.unpack("<H", d[off:off+2])[0]
    return {
        "magic": magic, "version": ver, "songs": songs, "start": start,
        "load": load, "init": init, "play": play,
        "name": d[22:54].split(b"\x00")[0].decode("latin1"),
        "author": d[54:86].split(b"\x00")[0].decode("latin1"),
        "released": d[86:118].split(b"\x00")[0].decode("latin1"),
    }


def run_harness(sidpath, subtune, frames):
    out = subprocess.run([HARNESS, sidpath, str(subtune), str(frames)],
                         capture_output=True, text=True, timeout=180)
    rows = []
    for line in out.stdout.splitlines():
        if line.startswith("#") or len(line) < 50:
            continue
        rows.append(bytes.fromhex(line[:50]))
    return rows


def detect_loop(rows):
    n = len(rows)
    if n < 40:
        return n
    W = min(400, n // 2)
    tail = rows[n - W:n]
    for p in range(1, n - W):
        if rows[n - W - p:n - p] == tail:
            s = n - W - p
            while s - 1 >= 0 and rows[s - 1] == rows[s - 1 + p]:
                s -= 1
            return s + p
    return n


def freq_to_note(fn):
    if fn <= 0:
        return None
    hz = fn * PAL_CLOCK / 16777216.0
    if hz < 16:
        return None
    note = round(69 + 12 * math.log2(hz / 440.0))
    return note if 0 <= note <= 127 else None


def voice_state(regs, v):
    b = v * 7
    fn = regs[b] | (regs[b + 1] << 8)
    ctrl = regs[b + 4]
    sr = regs[b + 6]
    active = (ctrl & 1) and (ctrl & 0xF0) and not (ctrl & 8)
    note = freq_to_note(fn) if active else None
    vel = max(1, min(127, 40 + (sr >> 4) * 6))
    return note, vel


def convert(sidpath, subtune, out_midi, frames=3000):
    from mido import MidiFile, MidiTrack, Message, MetaMessage
    rows = run_harness(sidpath, subtune, frames)
    if not rows:
        return 0
    rows = rows[:detect_loop(rows)]
    voices = [[], [], []]
    cur = [None, None, None]
    for fr, regs in enumerate(rows):
        t = fr * FRAME_TICKS
        for v in range(3):
            note, vel = voice_state(regs, v)
            if note != cur[v]:
                if cur[v] is not None:
                    voices[v].append((t, "off", cur[v], 0))
                if note is not None:
                    voices[v].append((t, "on", note, vel))
                cur[v] = note
    endt = len(rows) * FRAME_TICKS
    for v in range(3):
        if cur[v] is not None:
            voices[v].append((endt, "off", cur[v], 0))
    total = sum(1 for v in voices for e in v if e[1] == "on")
    if total == 0:
        return 0
    first = min((v[0][0] for v in voices if v), default=0)
    mid = MidiFile(ticks_per_beat=TPB)
    programs = [80, 81, 82]
    for v in range(3):
        tr = MidiTrack()
        mid.tracks.append(tr)
        if v == 0:
            tr.append(MetaMessage("set_tempo", tempo=TEMPO_US, time=0))
        tr.append(Message("program_change", channel=v, program=programs[v], time=0))
        last = first
        for (t, typ, note, vel) in voices[v]:
            dt = t - last
            last = t
            tr.append(Message("note_on" if typ == "on" else "note_off",
                              channel=v, note=note, velocity=vel, time=dt))
    mid.save(out_midi)
    return total


def render(sidpath, subtune, out_wav, frames=3000):
    import numpy as np, wave
    rows = run_harness(sidpath, subtune, frames)
    if not rows:
        return 0.0
    rows = rows[:detect_loop(rows)]
    N = len(rows)
    total = np.zeros(N * FSAMP)

    def osc(wavb, hz, pw, phase0, n):
        if hz <= 0 or wavb == 0:
            return np.zeros(n), phase0
        ph = (phase0 + np.cumsum(np.full(n, hz / SR))) % 1.0
        if wavb & 0x80:
            step = max(1, int(SR / max(hz, 1) / 4))
            out = np.repeat(np.random.uniform(-1, 1, size=(n // step + 2)), step)[:n]
        elif wavb & 0x40:
            duty = (pw & 0xFFF) / 4095.0 if (pw & 0xFFF) else 0.5
            out = np.where(ph < duty, 0.9, -0.9)
        elif wavb & 0x20:
            out = 2.0 * ph - 1.0
        elif wavb & 0x10:
            out = 2.0 * np.abs(2.0 * ph - 1.0) - 1.0
        else:
            out = np.zeros(n)
        return out, float(ph[-1])

    for v in range(3):
        b = v * 7
        phase = 0.0
        env = 0.0
        gate_prev = 0
        buf = np.zeros(N * FSAMP)
        for fr, regs in enumerate(rows):
            fn = regs[b] | (regs[b + 1] << 8)
            pw = regs[b + 2] | ((regs[b + 3] & 0x0F) << 8)
            ctrl = regs[b + 4]
            ad = regs[b + 5]
            srr = regs[b + 6]
            gate = ctrl & 1
            wavb = ctrl & 0xF0
            test = ctrl & 8
            hz = fn * PAL_CLOCK / 16777216.0
            seg, phase = osc(0 if test else wavb, hz, pw, phase, FSAMP)
            atk = ATK[ad >> 4]; dec = DR[ad & 0xF]; sus = (srr >> 4) / 15.0; rel = DR[srr & 0xF]
            ka = 1.0 / max(atk * SR, 1); kd = 1.0 / max(dec * SR, 1); kr = 1.0 / max(rel * SR, 1)
            attacking = gate and gate_prev == 0
            e = np.empty(FSAMP)
            for i in range(FSAMP):
                if gate:
                    if attacking and env < 1.0:
                        env += ka
                        if env >= 1.0:
                            env = 1.0; attacking = False
                    elif env > sus:
                        env -= (env - sus) * kd
                else:
                    env -= env * kr
                    if env < 0:
                        env = 0.0
                e[i] = env
            buf[fr * FSAMP:(fr + 1) * FSAMP] = seg * e
            gate_prev = gate
        total += buf
    peak = np.max(np.abs(total)) or 1.0
    pcm = ((total / peak) * 0.85 * 32767).astype(np.int16)
    with wave.open(out_wav, "w") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return N / 50.0


def main():
    ap = argparse.ArgumentParser(prog="sid2midi", description="Convert C64 SID tunes to MIDI.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    pi = sub.add_parser("info", help="show header and subtune count")
    pi.add_argument("sid")

    pc = sub.add_parser("convert", help="convert subtune(s) to MIDI")
    pc.add_argument("sid")
    pc.add_argument("-s", "--subtune", type=int, help="1-based subtune; omit for all")
    pc.add_argument("-o", "--out", default="out", help="output directory")
    pc.add_argument("--frames", type=int, default=3000, help="max frames (~50/sec)")
    pc.add_argument("--wav", action="store_true", help="also render an audio preview")

    args = ap.parse_args()
    hdr = read_header(args.sid)

    if args.cmd == "info":
        for k in ["name", "author", "released", "magic", "version", "songs", "start"]:
            print(f"{k:>10}: {hdr[k]}")
        print(f"{'load':>10}: {hdr['load']:04X}  init: {hdr['init']:04X}  play: {hdr['play']:04X}")
        return

    ensure_harness()
    os.makedirs(args.out, exist_ok=True)
    base = os.path.splitext(os.path.basename(args.sid))[0]
    subtunes = [args.subtune] if args.subtune else range(1, hdr["songs"] + 1)
    for st in subtunes:
        midi = os.path.join(args.out, f"{base}_subtune{st:02d}.mid")
        n = convert(args.sid, st, midi, args.frames)
        if n == 0:
            if os.path.exists(midi):
                os.remove(midi)
            print(f"subtune {st:>2}: silent/empty, skipped")
            continue
        msg = f"subtune {st:>2}: {n:>4} notes -> {midi}"
        if args.wav:
            wav = os.path.join(args.out, f"{base}_subtune{st:02d}.wav")
            render(args.sid, st, wav, args.frames)
            msg += f"  + {os.path.basename(wav)}"
        print(msg)


if __name__ == "__main__":
    main()
