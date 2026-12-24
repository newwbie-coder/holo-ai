"""G.711 mu-law and sample-rate conversion for Plivo RTP and Gemini Live."""

from __future__ import annotations

import audioop


def ulaw_to_pcm16(payload: bytes) -> bytes:
    return audioop.ulaw2lin(payload, 2)


def pcm16_to_ulaw(payload: bytes) -> bytes:
    return audioop.lin2ulaw(payload, 2)


class Resampler:
    def __init__(self, source_rate: int, target_rate: int) -> None:
        self.source_rate = source_rate
        self.target_rate = target_rate
        self._state = None

    def convert(self, pcm16: bytes) -> bytes:
        converted, self._state = audioop.ratecv(
            pcm16,
            2,
            1,
            self.source_rate,
            self.target_rate,
            self._state,
        )
        return converted
