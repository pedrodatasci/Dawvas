"""Engine benchmark without a sound card.

Runs the real callback path (``AudioEngine.process``) over N synthetic stereo tracks,
each cut into several clips, and reports the time per block against the block's budget.

Each track gets the pedals given by ``--pedals`` (default: drive, delay, reverb; the
CLAUDE.md budget case). The master limiter is on and the meters are written, as in the app.

    python scripts/bench_engine.py [--tracks 8] [--block 1024] [--seconds 60] [--pedals ...]
"""

from __future__ import annotations

import argparse
import time

import numpy as np

from dawvas.audio.engine import AudioEngine
from dawvas.audio.mixer import MixSnapshot, PlayClip, PlayTrack
from dawvas.fx.chain import EffectBank, default_params
from dawvas.model.project import PROJECT_RATE, FxSlot, Track

BUDGET = 0.5  # CLAUDE.md: the callback must use < 50% of the block time on average


def build_snapshot(tracks: int, seconds: float, rate: int, pedals: list[str]) -> MixSnapshot:
    rng = np.random.default_rng(1)
    bank = EffectBank(rate)
    frames = int(seconds * rate)
    result = []
    for row in range(tracks):
        source = (0.1 * rng.standard_normal((2, frames))).astype(np.float32)
        piece = frames // 8
        # gain != 1 forces the envelope path on every block (worst case), plus real fades
        clips = [
            PlayClip(source, i * piece, i * piece, piece, gain=0.8, fade_in=4800, fade_out=4800)
            for i in range(8)
        ]
        fx = Track("t", fx=[FxSlot(kind, default_params(kind)) for kind in pedals])
        result.append(PlayTrack.of(clips, meter=row, fx=bank.chain(fx, 120.0)))
    return MixSnapshot(tuple(result), limiter=True, peaks=np.zeros(tracks + 1, np.float32))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tracks", type=int, default=8)
    parser.add_argument("--block", type=int, default=1024)
    parser.add_argument("--seconds", type=float, default=60.0)
    parser.add_argument("--pedals", nargs="*", default=["drive", "delay", "reverb"])
    args = parser.parse_args()

    engine = AudioEngine(blocksize=args.block)
    engine.set_snapshot(build_snapshot(args.tracks, args.seconds, PROJECT_RATE, args.pedals))
    out = np.zeros((args.block, 2), np.float32)
    engine.play()

    times = []
    while True:
        t0 = time.perf_counter()
        engine.process(out, args.block)
        times.append(time.perf_counter() - t0)
        if not engine.playing:
            break

    block_time = args.block / PROJECT_RATE
    loads = np.array(times[:-1]) / block_time
    mean, p99, worst = loads.mean(), np.percentile(loads, 99), loads.max()
    print(
        f"{args.tracks} tracks x {len(args.pedals)} pedals, block {args.block} "
        f"({block_time * 1000:.1f} ms), {len(loads)} blocks"
    )
    print(f"load: mean {mean:6.2%}   p99 {p99:6.2%}   max {worst:6.2%}")
    print("OK" if mean < BUDGET else f"OVER BUDGET (mean must be < {BUDGET:.0%})")


if __name__ == "__main__":
    main()
