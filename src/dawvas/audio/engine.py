"""Audio output stream, transport and the real-time callback.

Threading contract (see CLAUDE.md): the UI talks to the callback only through
``_commands`` (a ``SimpleQueue`` drained at the start of each block) and by swapping
``_snapshot``; the callback publishes plain values (``position``, ``playing``, ``load``,
``xruns``) that the UI polls with a timer. The callback never logs, locks or allocates.
"""

from __future__ import annotations

import logging
import queue
from time import perf_counter

import numpy as np
import sounddevice as sd

from dawvas.audio.devices import OutputDevice
from dawvas.audio.metronome import Click
from dawvas.audio.mixer import CHANNELS, Mixer, MixSnapshot
from dawvas.model.project import PROJECT_RATE

log = logging.getLogger(__name__)

DEFAULT_BLOCKSIZE = 1024
BLOCKSIZES = (256, 512, 1024, 2048, 4096)
FADE = 128  # frames of fade on play/stop/seek/loop jump, so the transport never clicks

_PLAY, _STOP, _SEEK, _LOOP = range(4)


class AudioEngine:
    def __init__(self, rate: int = PROJECT_RATE, blocksize: int = DEFAULT_BLOCKSIZE) -> None:
        self.rate = rate
        self.blocksize = blocksize
        self.device: OutputDevice | None = None
        self._stream: sd.OutputStream | None = None
        self._commands: queue.SimpleQueue[tuple[int, object]] = queue.SimpleQueue()
        self._snapshot = MixSnapshot()
        self._click: Click | None = None  # metronome, live output only
        self._mixer = Mixer(blocksize, rate)
        self._block = np.zeros((CHANNELS, blocksize), np.float32)
        self._ramp_in = np.linspace(0.0, 1.0, FADE, dtype=np.float32)
        self._ramp_out = self._ramp_in[::-1].copy()
        self._latency_frames = 0
        self._ramp_pos = FADE  # < FADE: a fade-in is under way (it may span several blocks)
        self._loop: tuple[int, int] | None = None  # the audio thread's copy
        self._wrapped = False  # jumped back to the loop start since the last seek
        # Written by the audio thread, read by the UI.
        self.position = 0
        self.playing = False
        self.load = 0.0  # smoothed callback time / block duration
        self.load_peak = 0.0
        self.xruns = 0
        self.callback_error: str | None = None

    # --- stream (UI thread) ----------------------------------------------------------------

    def open(self, device: OutputDevice | None, blocksize: int | None = None) -> None:
        """(Re)opens the output stream; raises ``sd.PortAudioError`` if the device fails."""
        self.close()
        if blocksize:
            self.blocksize = blocksize
        extra = None
        if device is not None and device.hostapi == "Windows WASAPI":
            extra = sd.WasapiSettings(auto_convert=True)  # device may run at 44.1 kHz
        stream = sd.OutputStream(
            samplerate=self.rate,
            blocksize=self.blocksize,
            device=device.index if device else None,
            channels=CHANNELS,
            dtype="float32",
            latency="high",
            callback=self._callback,
            extra_settings=extra,
        )
        self._latency_frames = int(stream.latency * self.rate)
        stream.start()
        self._stream, self.device = stream, device
        log.debug(
            "stream open: %s, block %d, latency %.0f ms",
            device.name if device else "default",
            self.blocksize,
            stream.latency * 1000,
        )

    def close(self) -> None:
        if self._stream is not None:
            self._stream.close()
            self._stream = None
            self.playing = False

    @property
    def is_open(self) -> bool:
        return self._stream is not None

    # --- transport (UI thread) -------------------------------------------------------------

    def set_snapshot(self, snapshot: MixSnapshot) -> None:
        self._snapshot = snapshot  # atomic reference swap; the callback reads it once per block

    def set_click(self, click: Click | None) -> None:
        self._click = click  # atomic reference swap, like the snapshot

    @property
    def snapshot(self) -> MixSnapshot:
        """What is playing; the UI reads (and zeroes) its ``peaks`` for the meters."""
        return self._snapshot

    def play(self) -> None:
        self._commands.put((_PLAY, 0))

    def stop(self) -> None:
        self._commands.put((_STOP, 0))

    def toggle(self) -> None:
        if self.playing:
            self.stop()
        else:
            self.play()

    def seek(self, frame: int) -> None:
        self._commands.put((_SEEK, max(0, int(frame))))

    def set_loop(self, region: tuple[int, int] | None) -> None:
        """Loop ``[start, end)`` while playing inside it; ``None`` turns looping off."""
        self._commands.put((_LOOP, region))

    @property
    def heard_position(self) -> int:
        """Position minus output latency: what is coming out of the speakers now."""
        return self._heard(self.position) if self.playing else self.position

    def _heard(self, position: int) -> int:
        heard = position - self._latency_frames
        loop = self._loop
        if loop is not None and self._wrapped and heard < loop[0] <= position:
            heard += loop[1] - loop[0]  # still hearing the end of the loop
        return max(0, heard)

    # --- audio thread ----------------------------------------------------------------------

    def _callback(self, outdata: np.ndarray, frames: int, _time: object, status) -> None:
        if status.output_underflow:
            self.xruns += 1
        try:
            self.process(outdata, frames)
        except Exception as exc:  # keep the stream alive; the UI reports it
            outdata.fill(0.0)
            self.callback_error = repr(exc)

    def process(self, out: np.ndarray, frames: int) -> None:
        """Fills ``out`` (frames, channels). Also used directly by tests and the benchmark."""
        t0 = perf_counter()
        was_playing = self.playing
        want_playing, seek_to = was_playing, None
        while True:
            try:
                cmd, arg = self._commands.get_nowait()
            except queue.Empty:
                break
            if cmd == _PLAY:
                want_playing = True
            elif cmd == _STOP:
                want_playing = False
            elif cmd == _LOOP:
                self._loop = arg
            else:
                seek_to = arg

        if was_playing and (not want_playing or seek_to is not None):
            # Leave the old position with a fade-out block, then jump/stop.
            start = self.position
            self._render(out, frames, fade_out=True)
            for track in self._snapshot.tracks:  # no stale echoes when playing resumes
                if track.fx is not None:
                    track.fx.reset()
            if seek_to is not None:
                self._jump(seek_to)
            elif not want_playing:
                self._jump(self._heard(start))  # stop where it was heard
            self.playing = want_playing
            self._ramp_pos = 0
        elif want_playing:
            if seek_to is not None:
                self._jump(seek_to)
            if not was_playing:
                self.playing, self._ramp_pos = True, 0
            ended = self.position >= self._snapshot.length and self._click is None
            if ended and not self._looping():
                self.playing = False
                out.fill(0.0)
            else:
                self._render(out, frames, fade_out=False)
        else:
            if seek_to is not None:
                self._jump(seek_to)
            out.fill(0.0)

        load = (perf_counter() - t0) * self.rate / frames
        self.load = 0.9 * self.load + 0.1 * load
        self.load_peak = max(load, self.load_peak * 0.98)

    def _jump(self, frame: int) -> None:
        self.position, self._wrapped = frame, False

    def _looping(self) -> bool:
        """Playing inside (or before) the loop, so its end will send us back."""
        return self._loop is not None and self.position < self._loop[1]

    def _render(self, out: np.ndarray, frames: int, fade_out: bool) -> None:
        if frames > self._block.shape[1]:  # only if the device changed its block size
            self._block = np.zeros((CHANNELS, frames), np.float32)
        block = self._block[:, :frames]
        click = self._click
        done = 0
        while done < frames:
            n = frames - done
            loop = self._loop if self._looping() else None
            if loop is not None:
                n = min(n, loop[1] - self.position)
            segment = block[:, done : done + n]
            segment[:] = self._mixer.render(self._snapshot, self.position, n)
            if click is not None:
                click.add(segment, self.position)
            if loop is not None:
                self._fade_before(segment, loop[1])
            if self._ramp_pos < FADE:
                k = min(FADE - self._ramp_pos, n)
                segment[:, :k] *= self._ramp_in[self._ramp_pos : self._ramp_pos + k]
                self._ramp_pos += k
            self.position += n
            done += n
            if loop is not None and self.position >= loop[1]:
                self.position, self._wrapped, self._ramp_pos = loop[0], True, 0
        if fade_out:
            n = min(FADE, frames)
            block[:, :n] *= self._ramp_out[:n]
            block[:, n:] = 0.0
        out[:] = block.T

    def _fade_before(self, segment: np.ndarray, loop_end: int) -> None:
        """Fades out the last FADE frames before the loop end (wherever the blocks fall)."""
        a = max(self.position, loop_end - FADE)
        b = self.position + segment.shape[1]
        if a < b:
            ramp = self._ramp_out[a - (loop_end - FADE) : b - (loop_end - FADE)]
            segment[:, a - self.position :] *= ramp
