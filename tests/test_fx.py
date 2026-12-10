import numpy as np
import pytest

from dawvas.fx.chain import EFFECTS, EffectBank, default_params
from dawvas.fx.delay import Delay
from dawvas.fx.eq import band_specs
from dawvas.fx.params import ParamSpec
from dawvas.model.project import FxSlot, Project, Track

RATE = 48000
KINDS = sorted(EFFECTS)


def signal(seconds: float = 1.5, seed: int = 0) -> np.ndarray:
    """Guitar-ish test input: a plucked tone plus some noise, louder than 0 dBFS at times."""
    t = np.arange(int(RATE * seconds)) / RATE
    tone = 1.4 * np.sin(2 * np.pi * 196 * t) * np.exp(-3 * (t % 0.5))
    noise = np.random.default_rng(seed).standard_normal((2, t.size)) * 0.05
    return (tone + noise).astype(np.float32)


def run(effect, x: np.ndarray, block: int) -> np.ndarray:
    return np.concatenate(
        [effect.process(x[:, i : i + block].copy()) for i in range(0, x.shape[1], block)], axis=1
    )


def knobs(kind: str) -> tuple[ParamSpec, ...]:
    """The knobs the generic tests turn together. For the EQ that would stack 8 identical
    bands (+100 dB of resonance at Q 18): one band, every type tested apart below."""
    return band_specs(2) if kind == "eq" else EFFECTS[kind].SPECS


def make(kind: str, **params):
    effect = EFFECTS[kind](RATE)
    effect.set_targets(EFFECTS[kind].resolve(params, 120.0), False, immediate=True)
    return effect


@pytest.mark.parametrize("kind", KINDS)
def test_output_is_finite_and_bounded(kind: str) -> None:
    for norm in (0.0, 1.0):  # every knob at minimum, then at maximum
        params = {s.name: s.from_norm(norm) for s in knobs(kind)}
        out = run(make(kind, **params), signal(), 512)
        assert np.all(np.isfinite(out)) and out.dtype == np.float32
        assert np.abs(out).max() < 12.0  # no runaway (delay feedback is capped at 0.9)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("block", [64, 512, 1024])
def test_blocks_equal_one_go(kind: str, block: int) -> None:
    x = signal()
    whole = make(kind).process(x.copy())
    np.testing.assert_allclose(run(make(kind), x, block), whole, atol=1e-6)


@pytest.mark.parametrize("kind", KINDS)
def test_turning_every_knob_while_playing_has_no_zipper(kind: str) -> None:
    """A sine through the effect while each knob sweeps its whole range in 1 s, one target
    per 1024 block (as the UI does). Jumps are measured with the second difference."""
    t = np.arange(RATE * 2) / RATE
    x = (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)[None].repeat(2, 0)
    moving = make(kind)
    out = []
    for k, i in enumerate(range(0, x.shape[1], 1024)):
        norm = min(k * 1024 / RATE, 1.0)
        for spec in knobs(kind):
            moving.params[spec.name].target = spec.from_norm(norm)
        out.append(moving.process(x[:, i : i + 1024].copy()))
    swept = np.concatenate(out, axis=1)

    def jumps(y: np.ndarray) -> float:
        return float(np.abs(np.diff(y[0, RATE // 10 :], 2)).max())

    ends = [make(kind, **{s.name: s.from_norm(n) for s in knobs(kind)}) for n in (0, 1)]
    steady = max(jumps(run(e, x, 1024)) for e in ends)  # sharp edges the sound really has
    assert jumps(swept) < 2 * steady + 0.01  # a click would be ~100x more


def test_bypass_crossfades_and_then_costs_nothing() -> None:
    x = signal(0.2)
    effect = make("drive", drive=1.0, volume=0.0)
    effect.process(x[:, :1024].copy())
    effect.bypass = True
    faded = effect.process(x[:, 1024:2048].copy())
    assert np.abs(np.diff(faded[0], 2)).max() < 1.0  # no step
    block = x[:, 2048:3072].copy()
    assert effect.process(block) is block  # fully bypassed: untouched, unprocessed


def burst(hz: float, ms: float = 20.0) -> np.ndarray:
    """A short Hann-windowed tone at the start of 1 s of silence."""
    x = np.zeros((2, RATE), np.float32)
    n = int(ms * RATE / 1000)
    x[:, :n] = np.sin(2 * np.pi * hz * np.arange(n) / RATE) * np.hanning(n)
    return x


def repeat_levels(out: np.ndarray, every: int, count: int) -> list[float]:
    """RMS around each repeat (the dry burst is repeat 0)."""
    w = int(0.03 * RATE)
    return [float(np.sqrt(np.mean(out[0, k * every : k * every + w] ** 2))) for k in range(count)]


def test_delay_repeats_at_its_time_and_sync_follows_bpm() -> None:
    effect = make("delay", time=250.0, feedback=0.5, mix=1.0)
    out = run(effect, burst(150.0), 512)
    levels = repeat_levels(out, 12_000, 4)  # dry, then a repeat every 250 ms
    gaps = [float(np.abs(out[0, k * 12_000 - 2000 : k * 12_000 - 100]).max()) for k in (1, 2, 3)]
    assert max(gaps) < 1e-3  # nothing between the repeats
    assert levels[2] / levels[1] == pytest.approx(0.5, rel=0.02)  # feedback 0.5 (bass: no loss)
    assert Delay.resolve({"time": 999, "sync": 1}, 120.0)["time"] == 500.0  # 1/4 at 120 BPM
    assert Delay.resolve({"time": 999, "sync": 3}, 100.0)["time"] == 450.0  # dotted 1/8
    assert make("delay", feedback=0.5).tail_seconds > 1.0


def test_eco_digital_repeats_get_darker() -> None:
    def ratio(hz: float) -> float:
        out = run(make("delay", time=250.0, feedback=0.8, mix=1.0), burst(hz, 30.0), 512)
        levels = repeat_levels(out, 12_000, 4)
        return levels[3] / levels[1]

    assert ratio(150.0) == pytest.approx(0.64, rel=0.03)  # two more trips, 0.8 each
    assert ratio(8000.0) < 0.5 * ratio(150.0)  # the treble fades faster


def test_eco_digital_modulated_mode_wobbles_the_repeats() -> None:
    t = np.arange(RATE * 2) / RATE
    x = (0.3 * np.sin(2 * np.pi * 1000 * t)).astype(np.float32)[None].repeat(2, 0)

    def periods(mode: float) -> np.ndarray:
        out = run(make("delay", time=200.0, feedback=0.0, mix=1.0, mode=mode), x, 1024)
        wet = out[0, RATE // 2 :] - x[0, RATE // 2 :]
        ups = np.flatnonzero((wet[:-1] < 0) & (wet[1:] >= 0))
        return np.diff(ups + -wet[ups] / (wet[ups + 1] - wet[ups]))  # sub-sample crossings

    steady, wobbly = periods(0.0), periods(1.0)
    assert np.std(steady) < 1e-3  # a clean copy
    assert 0.002 < np.std(wobbly) / np.mean(wobbly) < 0.02  # a few cents of chorus, no more


def test_espremedor_evens_out_loud_and_soft_playing() -> None:
    t = np.arange(RATE * 2) / RATE
    level = np.where(t < 1.0, 0.5, 0.05)  # a loud second, then a soft one
    x = (level * np.sin(2 * np.pi * 196 * t)).astype(np.float32)[None].repeat(2, 0)

    def spread(amount: float) -> float:
        out = run(make("compressor", amount=amount, attack=5.0), x, 1024)
        loud = np.sqrt(np.mean(out[0, int(0.5 * RATE) : RATE] ** 2))
        soft = np.sqrt(np.mean(out[0, int(1.5 * RATE) :] ** 2))
        return 20 * np.log10(loud / soft)

    assert spread(0.0) == pytest.approx(20.0, abs=0.5)  # off: the 20 dB stay
    assert spread(1.0) < 8.0  # squeezed
    soft_in = run(make("compressor", amount=0.0), x, 1024)[0, int(1.5 * RATE) :]
    soft_out = run(make("compressor", amount=1.0), x, 1024)[0, int(1.5 * RATE) :]
    assert np.abs(soft_out).max() > 1.3 * np.abs(soft_in).max()  # the soft part comes up


def test_bank_keeps_state_across_snapshots_and_prunes() -> None:
    slot = FxSlot("reverb", default_params("reverb"))
    track = Track("t", fx=[slot, FxSlot("unknown-from-the-future")])
    project = Project(tracks=[track])
    bank = EffectBank(RATE)
    first = bank.chain(track, 120.0)
    slot.params["mix"] = 0.9
    second = bank.chain(track, 120.0)
    assert len(second.effects) == 1 and second.effects[0] is first.effects[0]
    assert second.effects[0].params["mix"].target == 0.9
    track.fx.clear()
    bank.prune(project)
    assert bank.chain(track, 120.0) is None and not bank._effects


def test_param_knob_mapping() -> None:
    spec = ParamSpec("tone", "TOM", 1000.0, 8000.0, 3500.0, "log", "Hz")
    assert spec.from_norm(0.5) == pytest.approx(np.sqrt(1000 * 8000))
    assert spec.to_norm(spec.from_norm(0.3)) == pytest.approx(0.3)
    assert spec.text(3500) == "3.5 kHz" and ParamSpec("m", "M", 0, 1, 0).text(0.35) == "3.5"


@pytest.mark.parametrize("mode", [0, 1, 2])  # salão, placa, mola
def test_every_reverb_type_works_in_blocks_and_decays_as_set(mode: int) -> None:
    x = signal()
    whole = make("reverb", mode=mode).process(x.copy())
    np.testing.assert_allclose(run(make("reverb", mode=mode), x, 300), whole, atol=1e-6)
    impulse = np.zeros((2, RATE * 5), np.float32)
    impulse[:, 0] = 1.0
    for decay in (1.0, 3.0):
        wet = run(make("reverb", mode=mode, mix=1.0, decay=decay), impulse, 1024)[0] - impulse[0]
        energy = np.cumsum(wet[::-1].astype(np.float64) ** 2)[::-1]
        db = 10 * np.log10(energy / energy[0] + 1e-30)
        rt60 = (np.argmax(db < -35) - np.argmax(db < -5)) / RATE * 2
        assert abs(rt60 / decay - 1) < 0.2  # DURAÇÃO is the time to fall 60 dB


def test_changing_the_reverb_type_while_playing_does_not_click() -> None:
    t = np.arange(RATE * 2) / RATE
    x = (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)[None].repeat(2, 0)
    reverb = make("reverb", mode=0, mix=1.0)
    out = []
    for k, i in enumerate(range(0, x.shape[1], 1024)):
        if k in (30, 60):
            reverb.set_targets({"mode": k // 30}, False, immediate=False)
        out.append(reverb.process(x[:, i : i + 1024].copy()))
    y = np.concatenate(out, axis=1)[0]
    steady = np.abs(np.diff(y[RATE // 4 : 30 * 1024], 2)).max()
    assert np.abs(np.diff(y[RATE // 4 :], 2)).max() < 2 * steady + 0.01
