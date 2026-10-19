import struct

import pytest

from sendspin_wled import main
from sendspin_wled.main import Bridge, Config
from sendspin_wled.model import VisualizerFrame, WledAudioFrame
from sendspin_wled.udp import Destination, UdpSender


class FakeSocket:
    def __init__(self, failing: set[Destination] | None = None) -> None:
        self.failing = failing or set()
        self.calls: list[tuple[bytes, Destination]] = []
        self.closed = False

    def sendto(self, data: bytes, address: Destination) -> int:
        self.calls.append((data, address))
        if address in self.failing:
            raise OSError("test failure")
        return len(data)

    def close(self) -> None:
        self.closed = True


def config(monkeypatch: pytest.MonkeyPatch, **environment: str) -> Config:
    monkeypatch.setenv("SENDSPIN_URL", "ws://music-assistant:8927/sendspin")
    monkeypatch.delenv("WLED_HOST", raising=False)
    monkeypatch.delenv("WLED_HOSTS", raising=False)
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    return Config.from_environment()


def test_configures_one_legacy_host(monkeypatch: pytest.MonkeyPatch) -> None:
    assert config(monkeypatch, WLED_HOST="192.168.1.50").wled_hosts == (
        "192.168.1.50",
    )


def test_configures_one_host(monkeypatch: pytest.MonkeyPatch) -> None:
    assert config(monkeypatch, WLED_HOSTS="192.168.1.50").wled_hosts == (
        "192.168.1.50",
    )


def test_configures_multiple_hosts_and_trims_whitespace(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result = config(
        monkeypatch,
        WLED_HOSTS=" 192.168.1.50,192.168.1.51 , 192.168.1.52 ",
    )
    assert result.wled_hosts == (
        "192.168.1.50",
        "192.168.1.51",
        "192.168.1.52",
    )


@pytest.mark.parametrize(
    "hosts",
    ["", "192.168.1.50,", ",192.168.1.50", "bad host", "192.168.1.999"],
)
def test_rejects_empty_or_invalid_host_entries(
    monkeypatch: pytest.MonkeyPatch, hosts: str
) -> None:
    with pytest.raises(ValueError, match="WLED host entries"):
        config(monkeypatch, WLED_HOSTS=hosts)


def test_rejects_both_host_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValueError, match="not both"):
        config(
            monkeypatch,
            WLED_HOST="192.168.1.50",
            WLED_HOSTS="192.168.1.51",
        )


def test_sends_identical_packet_object_to_every_destination() -> None:
    destinations = (("192.168.1.50", 11988), ("192.168.1.51", 11988))
    udp_socket = FakeSocket()
    sender = UdpSender(destinations, udp_socket)
    packet = bytes(range(44))

    sender.send(packet)

    assert udp_socket.calls == [(packet, destinations[0]), (packet, destinations[1])]
    assert all(sent is packet for sent, _ in udp_socket.calls)
    assert sender.datagram_count == 2
    assert sender.error_count == 0


def test_bridge_encodes_frame_once(monkeypatch: pytest.MonkeyPatch) -> None:
    destinations = (("192.168.1.50", 11988), ("192.168.1.51", 11988))
    udp_socket = FakeSocket()
    encoded = b"encoded packet"
    encoded_frames: list[WledAudioFrame] = []

    def fake_encode(frame: WledAudioFrame) -> bytes:
        encoded_frames.append(frame)
        return encoded

    monkeypatch.setattr(main, "encode_audiosync", fake_encode)
    bridge = Bridge(UdpSender(destinations, udp_socket))
    bridge.receive(
        VisualizerFrame(1, 32768, (0,) * 16, 440, 6400), lateness_ms=0.0
    )

    assert len(encoded_frames) == 1
    assert udp_socket.calls == [(encoded, destinations[0]), (encoded, destinations[1])]
    assert all(packet is encoded for packet, _ in udp_socket.calls)
    assert bridge.frame_count == 1
    assert bridge.sender.datagram_count == 2


def test_silence_fans_out_to_every_destination() -> None:
    destinations = (("192.168.1.50", 11988), ("192.168.1.51", 11988))
    udp_socket = FakeSocket()
    bridge = Bridge(UdpSender(destinations, udp_socket))

    bridge.clear("test")

    assert [destination for _, destination in udp_socket.calls] == list(destinations)
    packets = [packet for packet, _ in udp_socket.calls]
    assert packets[0] is packets[1]
    assert struct.unpack_from("<f", packets[0], 8)[0] == 0.0
    assert struct.unpack_from("<f", packets[0], 12)[0] == 0.0
    assert packets[0][16] == 0
    assert packets[0][18:34] == bytes(16)
    assert bridge.frame_count == 0
    assert bridge.sender.datagram_count == 2


def test_send_failure_does_not_block_other_destinations() -> None:
    destinations = (
        ("192.168.1.50", 11988),
        ("192.168.1.51", 11988),
        ("192.168.1.52", 11988),
    )
    udp_socket = FakeSocket({destinations[1]})
    sender = UdpSender(destinations, udp_socket)

    sender.send(b"packet")

    assert [destination for _, destination in udp_socket.calls] == list(destinations)
    assert sender.datagram_count == 2
    assert sender.error_count == 1
