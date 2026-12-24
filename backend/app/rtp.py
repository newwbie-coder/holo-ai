"""RTP packet helpers for 20 ms PCMU frames."""

from __future__ import annotations

import struct
from dataclasses import dataclass


PCMU = 0
TELEPHONE_EVENT = 101
FRAME_SAMPLES = 160
FRAME_BYTES_ULAW = 160


@dataclass
class RtpPacket:
    payload_type: int
    sequence: int
    timestamp: int
    ssrc: int
    payload: bytes
    marker: bool = False


def parse_rtp(data: bytes) -> RtpPacket | None:
    if len(data) < 12:
        return None
    first, second, sequence, timestamp, ssrc = struct.unpack("!BBHII", data[:12])
    version = first >> 6
    if version != 2:
        return None
    csrc_count = first & 0x0F
    offset = 12 + (csrc_count * 4)
    if first & 0x10:
        if len(data) < offset + 4:
            return None
        extension_length = struct.unpack("!H", data[offset + 2 : offset + 4])[0]
        offset += 4 + (extension_length * 4)
    if len(data) < offset:
        return None
    payload = data[offset:]
    if second & 0x7F == 0 and not payload:
        return None
    return RtpPacket(
        payload_type=second & 0x7F,
        sequence=sequence,
        timestamp=timestamp,
        ssrc=ssrc,
        payload=payload,
        marker=bool(second & 0x80),
    )


def build_rtp(
    payload: bytes,
    *,
    sequence: int,
    timestamp: int,
    ssrc: int,
    payload_type: int = PCMU,
    marker: bool = False,
) -> bytes:
    second = payload_type | (0x80 if marker else 0)
    header = struct.pack("!BBHII", 0x80, second, sequence & 0xFFFF, timestamp & 0xFFFFFFFF, ssrc)
    return header + payload
