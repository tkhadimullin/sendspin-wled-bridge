import logging
import socket
from collections.abc import Iterable
from typing import Protocol

LOGGER = logging.getLogger(__name__)
Destination = tuple[str, int]


class DatagramSocket(Protocol):
    def sendto(self, data: bytes, address: Destination) -> int: ...

    def close(self) -> None: ...


class UdpSender:
    """Fan out one encoded packet to each configured unicast destination."""

    def __init__(
        self,
        destinations: Iterable[Destination],
        udp_socket: DatagramSocket | None = None,
    ) -> None:
        self.destinations = tuple(destinations)
        if not self.destinations:
            raise ValueError("at least one UDP destination is required")
        self.socket = udp_socket or socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.datagram_count = 0
        self.error_count = 0

    def send(self, packet: bytes) -> None:
        for destination in self.destinations:
            try:
                self.socket.sendto(packet, destination)
            except OSError as error:
                self.error_count += 1
                LOGGER.warning(
                    "AudioSync UDP send to %s:%d failed: %s", *destination, error
                )
            else:
                self.datagram_count += 1

    def close(self) -> None:
        self.socket.close()
