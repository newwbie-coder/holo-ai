"""SIP and RTP bridge from Plivo to the Gemini Live phone session.

Plivo SIP trunking sends INVITE and RTP to this process. Gemini Live has no
SIP endpoint, so this bridge terminates the call in India and converts audio.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import random
import socket
import urllib.request
from dataclasses import dataclass, field

from app.config import Settings
from app.db import Database
from app.g711 import Resampler, pcm16_to_ulaw, ulaw_to_pcm16
from app.gemini import ProviderError
from app.gemini_phone import GeminiPhoneSession
from app.rtp import FRAME_BYTES_ULAW, PCMU, build_rtp, parse_rtp
from app.sip_message import (
    SipMessage,
    build_response,
    build_sdp,
    parse_sdp_audio,
    parse_sip,
    sip_complete,
)

logger = logging.getLogger(__name__)

# Signaling ranges from Plivo's SIP trunking page, plus Mumbai RTP ranges.
PLIVO_NETWORKS = tuple(
    ipaddress.ip_network(item)
    for item in (
        "13.52.9.0/25",
        "216.120.187.128/26",
        "18.214.109.128/25",
        "18.215.142.0/26",
        "204.89.148.128/26",
        "3.120.121.128/26",
        "18.228.70.64/26",
        "54.233.191.0/27",
        "13.238.202.192/26",
        "18.136.1.128/26",
        "204.89.149.128/27",
        "15.207.90.192/31",
        "204.89.151.128/27",
        "204.89.151.160/27",
        "204.89.151.64/26",
        "204.89.151.128/25",
        "216.120.187.64/26",
        "216.120.187.192/27",
    )
)


def detect_public_host() -> str:
    try:
        with urllib.request.urlopen("https://api.ipify.org", timeout=8) as response:
            return response.read().decode("ascii").strip()
    except Exception:
        logger.warning("Could not detect a public IP for SIP SDP.")
        return ""


def source_allowed(host: str) -> bool:
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    if address.is_private or address.is_loopback or address.is_link_local:
        return True
    return any(address in network for network in PLIVO_NETWORKS)


@dataclass
class SipCall:
    call_id: str
    local_tag: str
    remote_addr: tuple[str, int]
    invite: SipMessage
    rtp_port: int
    remote_rtp: tuple[str, int]
    gemini: GeminiPhoneSession | None = None
    rtp_transport: asyncio.DatagramTransport | None = None
    sequence: int = field(default_factory=lambda: random.randint(0, 65535))
    timestamp: int = field(default_factory=lambda: random.randint(0, 2**31))
    ssrc: int = field(default_factory=lambda: random.randint(1, 2**31 - 1))
    play_ulaw: bytearray = field(default_factory=bytearray)
    upsample: Resampler = field(default_factory=lambda: Resampler(8000, 16000))
    downsample: Resampler = field(default_factory=lambda: Resampler(24000, 8000))
    sender_task: asyncio.Task | None = None
    closed: bool = False
    last_response: bytes = b""


class SipBridge:
    def __init__(self, settings: Settings, database: Database) -> None:
        self.settings = settings
        self.database = database
        self.public_host = settings.sip_public_host or detect_public_host()
        self.calls: dict[str, SipCall] = {}
        self._used_ports: set[int] = set()
        self._udp_transport: asyncio.DatagramTransport | None = None
        self._tcp_server: asyncio.AbstractServer | None = None
        self.listening = False

    def status(self) -> dict:
        return {
            "enabled": self.settings.sip_enabled,
            "listening": self.listening,
            "sip_port": self.settings.sip_port,
            "public_host": self.public_host,
            "transport": "tcp",
            "active_calls": len(self.calls),
            "gemini_configured": self.settings.gemini_configured,
        }

    async def start(self) -> None:
        if not self.public_host:
            raise RuntimeError("SIP_PUBLIC_HOST is empty and the public IP could not be detected.")
        loop = asyncio.get_running_loop()
        self._udp_transport, _ = await loop.create_datagram_endpoint(
            lambda: _UdpSipProtocol(self),
            local_addr=(self.settings.sip_bind_host, self.settings.sip_port),
        )
        self._tcp_server = await asyncio.start_server(
            self._handle_tcp,
            host=self.settings.sip_bind_host,
            port=self.settings.sip_port,
        )
        self.listening = True
        logger.info(
            "SIP bridge listening on %s:%s advertising %s",
            self.settings.sip_bind_host,
            self.settings.sip_port,
            self.public_host,
        )

    async def stop(self) -> None:
        self.listening = False
        for call in list(self.calls.values()):
            await self._hangup(call, "shutdown")
        if self._udp_transport:
            self._udp_transport.close()
        if self._tcp_server:
            self._tcp_server.close()
            await self._tcp_server.wait_closed()

    async def handle_datagram(self, data: bytes, addr: tuple[str, int]) -> None:
        if not source_allowed(addr[0]):
            logger.info("Ignored SIP from %s", addr[0])
            return
        try:
            message = parse_sip(data)
        except ValueError:
            return
        await self._dispatch(message, addr, lambda payload: self._reply_udp(payload, addr))

    async def _handle_tcp(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        peer = writer.get_extra_info("peername") or ("0.0.0.0", 0)
        addr = (peer[0], int(peer[1]))
        if not source_allowed(addr[0]):
            writer.close()
            await writer.wait_closed()
            return
        buffer = b""
        try:
            while True:
                chunk = await reader.read(4096)
                if not chunk:
                    break
                buffer += chunk
                while True:
                    length = sip_complete(buffer)
                    if length is None:
                        break
                    raw, buffer = buffer[:length], buffer[length:]
                    try:
                        message = parse_sip(raw)
                    except ValueError:
                        continue
                    await self._dispatch(
                        message,
                        addr,
                        lambda payload, current=writer: self._reply_tcp(current, payload),
                    )
        finally:
            writer.close()
            await writer.wait_closed()

    async def _dispatch(self, message: SipMessage, addr: tuple[str, int], reply) -> None:
        method = message.method
        if method == "OPTIONS":
            await reply(build_response(message, 200, "OK", local_tag="holo"))
            return
        if method == "INVITE":
            await self._on_invite(message, addr, reply)
            return
        call = self.calls.get(message.header("call-id"))
        if method == "ACK":
            return
        if method == "BYE":
            await reply(build_response(message, 200, "OK", local_tag=call.local_tag if call else "holo"))
            if call:
                await self._hangup(call, "caller_hangup")
            return
        if method == "CANCEL":
            await reply(build_response(message, 200, "OK", local_tag=call.local_tag if call else "holo"))
            if call:
                await reply(
                    build_response(call.invite, 487, "Request Terminated", local_tag=call.local_tag)
                )
                await self._hangup(call, "cancelled")
            return
        if method:
            await reply(build_response(message, 405, "Method Not Allowed", local_tag="holo"))

    async def _on_invite(self, message: SipMessage, addr: tuple[str, int], reply) -> None:
        call_id = message.header("call-id")
        existing = self.calls.get(call_id)
        if existing and existing.last_response:
            await reply(existing.last_response)
            return
        remote_host, remote_port, payloads = parse_sdp_audio(message.body)
        if PCMU not in payloads and payloads:
            response = build_response(message, 488, "Not Acceptable Here", local_tag="holo")
            await reply(response)
            return
        if not remote_host or not remote_port:
            await reply(build_response(message, 400, "Bad Request", local_tag="holo"))
            return
        rtp_port = self._allocate_port()
        if rtp_port is None:
            await reply(build_response(message, 486, "Busy Here", local_tag="holo"))
            return
        call = SipCall(
            call_id=call_id,
            local_tag=f"holo{random.randint(1000, 9999)}",
            remote_addr=addr,
            invite=message,
            rtp_port=rtp_port,
            remote_rtp=(remote_host, remote_port),
        )
        self.calls[call_id] = call
        await reply(build_response(message, 100, "Trying", local_tag=call.local_tag))
        await reply(build_response(message, 180, "Ringing", local_tag=call.local_tag))
        try:
            await self._start_media(call)
            gemini = GeminiPhoneSession(
                self.settings,
                self.database,
                on_audio=lambda pcm, rate, current=call: self._on_gemini_audio(current, pcm, rate),
                on_interrupt=lambda current=call: self._on_interrupt(current),
                on_ended=lambda reason, current=call: self._hangup(current, reason),
            )
            call.gemini = gemini
            await gemini.start()
        except (ProviderError, OSError, RuntimeError) as error:
            logger.warning("Incoming SIP call failed: %s", error)
            await reply(build_response(message, 503, "Service Unavailable", local_tag=call.local_tag))
            await self._hangup(call, "setup_failed")
            return
        ok = build_response(
            message,
            200,
            "OK",
            local_tag=call.local_tag,
            contact=f"<sip:holo@{self.public_host}:{self.settings.sip_port}>",
            body=build_sdp(self.public_host, call.rtp_port),
        )
        call.last_response = ok
        await reply(ok)

    async def _start_media(self, call: SipCall) -> None:
        loop = asyncio.get_running_loop()
        transport, _ = await loop.create_datagram_endpoint(
            lambda: _RtpProtocol(self, call),
            local_addr=(self.settings.sip_bind_host, call.rtp_port),
        )
        call.rtp_transport = transport
        call.sender_task = asyncio.create_task(self._rtp_sender(call))

    async def on_rtp(self, call: SipCall, data: bytes, addr: tuple[str, int]) -> None:
        if call.closed:
            return
        packet = parse_rtp(data)
        if packet is None or packet.payload_type != PCMU:
            return
        call.remote_rtp = addr
        if not call.gemini:
            return
        pcm8 = ulaw_to_pcm16(packet.payload)
        pcm16 = call.upsample.convert(pcm8)
        await call.gemini.send_pcm16(pcm16)

    async def _on_gemini_audio(self, call: SipCall, pcm: bytes, rate: int) -> None:
        if call.closed or not pcm:
            return
        if rate != 24000:
            pcm = Resampler(rate, 24000).convert(pcm)
        pcm8 = call.downsample.convert(pcm)
        call.play_ulaw.extend(pcm16_to_ulaw(pcm8))

    async def _on_interrupt(self, call: SipCall) -> None:
        call.play_ulaw.clear()

    async def _rtp_sender(self, call: SipCall) -> None:
        silence = b"\xff" * FRAME_BYTES_ULAW
        try:
            while not call.closed:
                if len(call.play_ulaw) >= FRAME_BYTES_ULAW:
                    frame = bytes(call.play_ulaw[:FRAME_BYTES_ULAW])
                    del call.play_ulaw[:FRAME_BYTES_ULAW]
                else:
                    frame = silence
                packet = build_rtp(
                    frame,
                    sequence=call.sequence,
                    timestamp=call.timestamp,
                    ssrc=call.ssrc,
                )
                call.sequence += 1
                call.timestamp += FRAME_BYTES_ULAW
                if call.rtp_transport:
                    call.rtp_transport.sendto(packet, call.remote_rtp)
                await asyncio.sleep(0.02)
        except asyncio.CancelledError:
            raise

    async def _hangup(self, call: SipCall, reason: str) -> None:
        if call.closed:
            return
        call.closed = True
        if call.sender_task:
            call.sender_task.cancel()
        if call.rtp_transport:
            call.rtp_transport.close()
        if call.gemini:
            await call.gemini.close(reason, notify=False)
        self._used_ports.discard(call.rtp_port)
        self.calls.pop(call.call_id, None)

    def _allocate_port(self) -> int | None:
        for port in range(self.settings.sip_rtp_port_min, self.settings.sip_rtp_port_max + 1, 2):
            if port in self._used_ports:
                continue
            probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                probe.bind((self.settings.sip_bind_host, port))
            except OSError:
                continue
            finally:
                probe.close()
            self._used_ports.add(port)
            return port
        return None

    async def _reply_udp(self, payload: bytes, addr: tuple[str, int]) -> None:
        if self._udp_transport:
            self._udp_transport.sendto(payload, addr)

    async def _reply_tcp(self, writer: asyncio.StreamWriter, payload: bytes) -> None:
        writer.write(payload)
        await writer.drain()


class _UdpSipProtocol(asyncio.DatagramProtocol):
    def __init__(self, bridge: SipBridge) -> None:
        self.bridge = bridge

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        asyncio.create_task(self.bridge.handle_datagram(data, addr))


class _RtpProtocol(asyncio.DatagramProtocol):
    def __init__(self, bridge: SipBridge, call: SipCall) -> None:
        self.bridge = bridge
        self.call = call

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        asyncio.create_task(self.bridge.on_rtp(self.call, data, addr))
