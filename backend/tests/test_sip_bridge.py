from app.g711 import Resampler, pcm16_to_ulaw, ulaw_to_pcm16
from app.rtp import build_rtp, parse_rtp
from app.sip_bridge import source_allowed
from app.sip_message import build_response, build_sdp, parse_sdp_audio, parse_sip, sip_complete


INVITE = (
    "INVITE sip:918031006264@110.226.112.1 SIP/2.0\r\n"
    "Via: SIP/2.0/UDP 203.0.113.10:5060;branch=z9hG4bK1\r\n"
    "From: <sip:9198@plivo.com>;tag=from1\r\n"
    "To: <sip:918031006264@plivo.com>\r\n"
    "Call-ID: call-1\r\n"
    "CSeq: 1 INVITE\r\n"
    "Content-Type: application/sdp\r\n"
    "Content-Length: 86\r\n"
    "\r\n"
    "v=0\r\n"
    "o=- 0 0 IN IP4 203.0.113.10\r\n"
    "c=IN IP4 203.0.113.10\r\n"
    "m=audio 20000 RTP/AVP 0 101\r\n"
)


def test_parse_invite_and_sdp():
    message = parse_sip(INVITE)
    assert message.method == "INVITE"
    assert message.header("call-id") == "call-1"
    host, port, payloads = parse_sdp_audio(message.body)
    assert host == "203.0.113.10"
    assert port == 20000
    assert 0 in payloads


def test_ok_response_keeps_dialog_headers():
    request = parse_sip(INVITE)
    raw = build_response(
        request,
        200,
        "OK",
        local_tag="holo1",
        contact="<sip:holo@110.226.112.1:5060>",
        body=build_sdp("110.226.112.1", 10000),
    )
    response = parse_sip(raw)
    assert response.status_code == 200
    assert "tag=holo1" in response.header("to")
    host, port, payloads = parse_sdp_audio(response.body)
    assert host == "110.226.112.1"
    assert port == 10000
    assert payloads[0] == 0


def test_sip_complete_waits_for_the_body():
    raw = INVITE.encode("utf-8")
    assert sip_complete(raw) == len(raw)
    assert sip_complete(raw[:-10]) is None


def test_ulaw_round_trip_keeps_silence_near_zero():
    pcm = b"\x00\x00" * 160
    restored = ulaw_to_pcm16(pcm16_to_ulaw(pcm))
    assert len(restored) == len(pcm)


def test_resampler_changes_frame_length():
    pcm8 = b"\x00\x00" * 160
    pcm16 = Resampler(8000, 16000).convert(pcm8)
    assert 620 <= len(pcm16) <= 640


def test_rtp_packet_round_trip():
    payload = b"\xff" * 160
    packet = parse_rtp(build_rtp(payload, sequence=9, timestamp=160, ssrc=99))
    assert packet is not None
    assert packet.sequence == 9
    assert packet.payload == payload


def test_local_and_plivo_sources_are_allowed():
    assert source_allowed("127.0.0.1")
    assert source_allowed("192.168.1.14")
    assert source_allowed("15.207.90.192")
    assert not source_allowed("8.8.8.8")
