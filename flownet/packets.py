"""
One-line summaries of captured packets.

Packets come from the network, so nothing in them can be trusted: every length
is checked, and anything odd ends in a plainer summary, never in an error.
"""

from __future__ import annotations

import socket
import struct

ETHERNET = 1        # link type, as in .pcap files

_TCP_FLAGS = ((0x02, "SYN"), (0x10, "ACK"), (0x01, "FIN"), (0x04, "RST"), (0x08, "PSH"), (0x20, "URG"))
_ICMP = {0: "Echo reply", 3: "Destination unreachable", 5: "Redirect", 8: "Echo request", 11: "Time exceeded"}
_ICMP6 = {1: "Destination unreachable", 3: "Time exceeded", 128: "Echo request", 129: "Echo reply",
          133: "Router solicitation", 134: "Router advertisement", 135: "Neighbour solicitation",
          136: "Neighbour advertisement", 143: "Multicast report"}
_DNS_TYPES = {1: "A", 2: "NS", 5: "CNAME", 12: "PTR", 15: "MX", 16: "TXT", 28: "AAAA", 33: "SRV", 65: "HTTPS"}
_TLS = {1: "Client Hello", 2: "Server Hello", 11: "Certificate"}
_IPV6_EXTENSIONS = {0, 43, 60}


def summarize(data: bytes, link_type: int = ETHERNET) -> dict:
    """{source, destination, protocol, info} of one captured packet."""
    out = {"source": None, "destination": None, "protocol": "?", "info": ""}
    try:
        if link_type == ETHERNET:
            _ethernet(data, out)
        else:
            out["info"] = f"Link type {link_type}"
    except (struct.error, IndexError, ValueError):
        out["info"] = (out["info"] + " [cut short or damaged]").strip()
    return out


def _mac(raw: bytes) -> str:
    return ":".join(f"{b:02x}" for b in raw)


def _ethernet(data: bytes, out: dict) -> None:
    destination, source, kind = struct.unpack_from("!6s6sH", data)
    out["source"], out["destination"] = _mac(source), _mac(destination)
    offset = 14
    if kind == 0x8100:                              # VLAN tag
        kind, offset = struct.unpack_from("!H", data, 16)[0], 18
    if kind == 0x0800:
        _ipv4(data[offset:], out)
    elif kind == 0x86DD:
        _ipv6(data[offset:], out)
    elif kind == 0x0806:
        _arp(data[offset:], out)
    else:
        out["protocol"], out["info"] = "ETH", f"Type 0x{kind:04x}"


def _arp(data: bytes, out: dict) -> None:
    operation, _, sender, _, target = struct.unpack_from("!H6s4s6s4s", data, 6)
    sender, target = socket.inet_ntoa(sender), socket.inet_ntoa(target)
    out["protocol"] = "ARP"
    out["info"] = f"Who has {target}? Tell {sender}" if operation == 1 else f"{sender} is at {out['source']}"


def _ipv4(data: bytes, out: dict) -> None:
    first, length, fragment, protocol, source, destination = struct.unpack_from("!BxHxxHxBxx4s4s", data)
    out["source"], out["destination"] = socket.inet_ntoa(source), socket.inet_ntoa(destination)
    out["protocol"] = "IPv4"
    header = (first & 0x0F) * 4
    if header < 20:
        raise ValueError("bad header")
    if fragment & 0x1FFF:
        out["info"] = "Later part of a split packet"
        return
    # Short packets are padded on the wire; 0 means the adapter splits it later
    _transport(protocol, data[header:length or None], out, _ICMP)


def _ipv6(data: bytes, out: dict) -> None:
    length, following, source, destination = struct.unpack_from("!4xHBx16s16s", data)
    out["source"] = socket.inet_ntop(socket.AF_INET6, source)
    out["destination"] = socket.inet_ntop(socket.AF_INET6, destination)
    out["protocol"] = "IPv6"
    rest = data[40:40 + length] if length else data[40:]
    for _ in range(8):
        if following not in _IPV6_EXTENSIONS:
            break
        following, size = rest[0], (rest[1] + 1) * 8
        rest = rest[size:]
    _transport(following, rest, out, _ICMP6)


def _transport(protocol: int, data: bytes, out: dict, icmp_names: "dict[int, str]") -> None:
    if protocol == 6:
        _tcp(data, out)
    elif protocol == 17:
        _udp(data, out)
    elif protocol in (1, 58):
        out["protocol"] = "ICMP" if protocol == 1 else "ICMPv6"
        out["info"] = icmp_names.get(data[0], f"Type {data[0]}")
    else:
        out["info"] = f"IP protocol {protocol}"


def _tcp(data: bytes, out: dict) -> None:
    out["protocol"] = "TCP"
    source, destination, offset, flags = struct.unpack_from("!HH8xBB", data)
    out["info"] = f"{source} → {destination} [{', '.join(n for bit, n in _TCP_FLAGS if flags & bit)}]"
    payload = data[(offset >> 4) * 4:]
    if not payload:
        return
    if 53 in (source, destination) and len(payload) > 2:
        _dns(payload[2:], out)                      # two bytes of length come first
    elif len(payload) > 5 and payload[0] in (20, 21, 22, 23) and payload[1] == 3:
        out["protocol"] = "TLS"
        text = {21: "Alert", 23: "Encrypted data"}.get(payload[0]) or (_TLS.get(payload[5]) if payload[0] == 22 else None)
        out["info"] = f"{source} → {destination} {text or 'Handshake'}"
    else:
        out["info"] += f" {len(payload)} bytes"


def _udp(data: bytes, out: dict) -> None:
    out["protocol"] = "UDP"
    source, destination = struct.unpack_from("!HH", data)
    payload = data[8:]
    out["info"] = f"{source} → {destination} {len(payload)} bytes"
    ports = {source, destination}
    if ports & {53, 5353, 5355}:
        _dns(payload, out, "DNS" if 53 in ports else "mDNS" if 5353 in ports else "LLMNR")
    elif ports & {67, 68}:
        out["protocol"], out["info"] = "DHCP", "Address request" if destination == 67 else "Address answer"
    elif 123 in ports:
        out["protocol"] = "NTP"
    elif 443 in ports:
        out["protocol"] = "QUIC"


def _dns(data: bytes, out: dict, protocol: str = "DNS") -> None:
    flags, questions, answers = struct.unpack_from("!2xHHH", data)
    out["protocol"] = protocol
    text = "Answer" if flags & 0x8000 else "Query"
    if questions:
        name, offset = _dns_name(data, 12)
        kind = struct.unpack_from("!H", data, offset)[0]
        text += f" {_DNS_TYPES.get(kind, kind)} {name}"
    if flags & 0x8000:
        text += f" ({answers} record{'' if answers == 1 else 's'})" if not flags & 0xF else " (not found)" if flags & 0xF == 3 else " (failed)"
    out["info"] = text


def _dns_name(data: bytes, offset: int) -> "tuple[str, int]":
    labels, size = [], 0
    while data[offset]:
        n = data[offset]
        size += n + 1
        if n > 63 or size > 255 or offset + n >= len(data):     # never compressed in a question
            raise ValueError("bad name")
        labels.append("".join(chr(b) if 32 < b < 127 else "?" for b in data[offset + 1:offset + 1 + n]))
        offset += n + 1
    return ".".join(labels) or ".", offset + 1
