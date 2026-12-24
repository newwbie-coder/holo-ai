"""Minimal SIP message parsing and reply building."""

from __future__ import annotations

from dataclasses import dataclass, field


_COMPACT = {
    "v": "via",
    "f": "from",
    "t": "to",
    "i": "call-id",
    "m": "contact",
    "l": "content-length",
    "c": "content-type",
}


@dataclass
class SipMessage:
    start_line: str
    headers: dict[str, list[str]] = field(default_factory=dict)
    body: str = ""

    @property
    def method(self) -> str:
        parts = self.start_line.split()
        if parts and parts[0].upper() != "SIP/2.0":
            return parts[0].upper()
        return ""

    @property
    def status_code(self) -> int | None:
        parts = self.start_line.split()
        if len(parts) >= 2 and parts[0].upper() == "SIP/2.0":
            try:
                return int(parts[1])
            except ValueError:
                return None
        return None

    def header(self, name: str) -> str:
        values = self.headers.get(name.lower(), [])
        return values[0] if values else ""

    def headers_all(self, name: str) -> list[str]:
        return list(self.headers.get(name.lower(), []))


def parse_sip(raw: bytes | str) -> SipMessage:
    text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw
    if "\r\n\r\n" in text:
        head, body = text.split("\r\n\r\n", 1)
        lines = head.split("\r\n")
    else:
        head, body = text.split("\n\n", 1) if "\n\n" in text else (text, "")
        lines = head.replace("\r\n", "\n").split("\n")
    if not lines or not lines[0].strip():
        raise ValueError("Empty SIP message")
    message = SipMessage(start_line=lines[0].strip(), body=body)
    current = ""
    for line in lines[1:]:
        if not line:
            continue
        if line[0] in " \t" and current:
            message.headers[current][-1] += " " + line.strip()
            continue
        if ":" not in line:
            continue
        name, value = line.split(":", 1)
        key = _COMPACT.get(name.strip().lower(), name.strip().lower())
        message.headers.setdefault(key, []).append(value.strip())
        current = key
    length = message.header("content-length")
    if length.isdigit():
        message.body = message.body[: int(length)]
    return message


def sip_complete(buffer: bytes) -> int | None:
    """Return the byte length of the first complete SIP message, or None."""
    separator = b"\r\n\r\n" if b"\r\n\r\n" in buffer else b"\n\n" if b"\n\n" in buffer else None
    if separator is None:
        return None
    head, rest = buffer.split(separator, 1)
    length = 0
    for line in head.decode("utf-8", errors="replace").replace("\r\n", "\n").split("\n")[1:]:
        if ":" not in line:
            continue
        name, value = line.split(":", 1)
        key = _COMPACT.get(name.strip().lower(), name.strip().lower())
        if key == "content-length":
            try:
                length = int(value.strip())
            except ValueError:
                length = 0
    needed = len(head) + len(separator) + length
    if len(buffer) < needed:
        return None
    return needed


def header_user(value: str) -> str:
    if "sip:" in value:
        user = value.split("sip:", 1)[1]
        return user.split("@", 1)[0].split(";", 1)[0]
    return ""


def with_tag(header: str, tag: str) -> str:
    if ";tag=" in header.lower():
        return header
    return f"{header};tag={tag}"


def build_response(
    request: SipMessage,
    code: int,
    reason: str,
    *,
    local_tag: str,
    contact: str = "",
    body: str = "",
    extra_headers: list[tuple[str, str]] | None = None,
) -> bytes:
    lines = [f"SIP/2.0 {code} {reason}"]
    for via in request.headers_all("via"):
        lines.append(f"Via: {via}")
    lines.append(f"From: {request.header('from')}")
    lines.append(f"To: {with_tag(request.header('to'), local_tag)}")
    lines.append(f"Call-ID: {request.header('call-id')}")
    lines.append(f"CSeq: {request.header('cseq')}")
    if contact:
        lines.append(f"Contact: {contact}")
    if extra_headers:
        for name, value in extra_headers:
            lines.append(f"{name}: {value}")
    payload = body.encode("utf-8")
    if payload:
        lines.append("Content-Type: application/sdp")
    lines.append(f"Content-Length: {len(payload)}")
    return ("\r\n".join(lines) + "\r\n\r\n").encode("utf-8") + payload


def parse_sdp_audio(sdp: str) -> tuple[str, int, list[int]]:
    host = ""
    port = 0
    payloads: list[int] = []
    for raw in sdp.replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if line.startswith("c=") and "IP4" in line:
            host = line.split()[-1]
        elif line.startswith("m=audio"):
            parts = line.split()
            if len(parts) >= 2:
                port = int(parts[1])
            payloads = [int(item) for item in parts[3:] if item.isdigit()]
    return host, port, payloads


def build_sdp(public_host: str, rtp_port: int) -> str:
    return "\r\n".join(
        [
            "v=0",
            f"o=holoai 0 0 IN IP4 {public_host}",
            "s=Holo AI",
            f"c=IN IP4 {public_host}",
            "t=0 0",
            f"m=audio {rtp_port} RTP/AVP 0 101",
            "a=rtpmap:0 PCMU/8000",
            "a=rtpmap:101 telephone-event/8000",
            "a=ptime:20",
            "a=sendrecv",
            "",
        ]
    )
