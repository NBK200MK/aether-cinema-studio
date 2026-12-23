#!/usr/bin/env python3
r"""
aether_hardware_bridge.py (v1.4 — Universal Multi-Strip & Smart-Light Swarm Engine)
Zero-Dependency Direct LAN, USB-Serial, & Smart-Bridge Driver for Aether Cinema Studio.

Drives ANY number of cheap generic RGB LED strips and smart lights simultaneously using
ONLY the Python standard library (`socket`, `struct`, `ctypes`, `urllib.request`):
  1. `wled_udp`      — WLED Realtime UDP (:21324 DRGB, up to 490px/strip + 2-color gradient sweep)
  2. `magichome_tcp` — MagicHome / Flux-LED / Zengge $8 Wi-Fi 12V/24V 5050 RGB strips (TCP :5577)
  3. `usb_adalight`  — Generic $10 USB PC Ambient Strips (Win32 kernel32 COM1..32 @ 115200, zero pyserial)
  4. `wiz_udp`       — WiZ / Philips Smart Wi-Fi bulbs & strips (UDP :38899 `setPilot`)
  5. `govee_udp`     — Govee LAN Control RGBIC strips & bars (UDP :4003, multicast scan :4001)
  6. `yeelight_tcp`  — Yeelight / Xiaomi LAN strips & bulbs (TCP :55443 smooth JSON-RPC)
  7. `lifx_udp`      — Native 49-byte binary HSBK `Light::SetColor` (UDP :56700)
  8. `openrgb_tcp`   — OpenRGB SDK (:6742) for Legion Go 2 sticks, keyboards, & PC ARGB headers
  9. `ha_webhook`    — Home Assistant Local Bridge (Tuya/SmartLife, Philips Hue, Kasa, Matter, Zigbee)
"""

from __future__ import annotations

import colorsys
import ctypes
import ipaddress
import json
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

LIFX_UDP_PORT = 56700
WLED_UDP_PORT = 21324
WIZ_UDP_PORT = 38899
GOVEE_SCAN_MCAST = "239.255.255.250"
GOVEE_SCAN_PORT = 4001
GOVEE_LISTEN_PORT = 4002
GOVEE_CMD_PORT = 4003
MAGICHOME_TCP_PORT = 5577
YEELIGHT_TCP_PORT = 55443
OPENRGB_DEFAULT_HOST = "127.0.0.1"
OPENRGB_DEFAULT_PORT = 6742

ORGB_MAGIC = b"ORGB"
NET_PACKET_ID_REQUEST_CONTROLLER_COUNT = 0
NET_PACKET_ID_SET_CLIENT_NAME = 50
NET_PACKET_ID_RGBCONTROLLER_UPDATELEDS = 1050
NET_PACKET_ID_RGBCONTROLLER_SETCUSTOMMODE = 1100

SUPPORTED_PROTOCOLS: dict[str, str] = {
    "wled_udp": "WLED Addressable Strip (UDP :21324 — ESP32/WS2812B)",
    "magichome_tcp": "MagicHome / Flux-LED Cheap Wi-Fi Strip (TCP :5577)",
    "usb_adalight": "USB Serial Ambient Strip (Adalight COM Port @ 115200)",
    "wiz_udp": "WiZ / Philips Smart Wi-Fi Strip or Bulb (UDP :38899)",
    "govee_udp": "Govee LAN Control RGBIC Strip / Bar (UDP :4003)",
    "yeelight_tcp": "Yeelight / Xiaomi LAN Strip or Bulb (TCP :55443)",
    "lifx_udp": "LIFX Smart Bulb / Beam / Z-Strip (UDP :56700)",
    "openrgb_tcp": "OpenRGB SDK (Go 2 Sticks / PC ARGB Headers :6742)",
    "ha_webhook": "Home Assistant Local Bridge (Tuya / Hue / Matter / Kasa)",
}

SUPPORTED_ZONES: dict[str, str] = {
    "ROOM_ENVELOPE": "Room Chiaroscuro Floor (15–48% Dark-Room Safe)",
    "GRADIENT_SWEEP": "Addressable Gradient Sweep (Primary -> Secondary)",
    "PHOSPHOR_PRIMARY": "Primary HUD Phosphor Accent",
    "PHOSPHOR_SECONDARY": "Secondary Split-Tone Accent",
    "STICK_ACCENT": "High-Saturation Controller / Bias Accent",
}


def validate_lan_ip(target_ip: str, allow_broadcast: bool = True) -> str:
    ip_s = (target_ip or "").strip()
    if allow_broadcast and ip_s == "255.255.255.255":
        return ip_s
    ip_obj = ipaddress.IPv4Address(ip_s)
    if ip_obj.is_loopback or ip_obj.is_private or (allow_broadcast and ip_s.endswith(".255")):
        return ip_s
    raise ValueError(f"Refusing to send local lighting packet to public WAN IP: {ip_s}")


def validate_lan_lifx_ip(target_ip: str) -> str:
    return validate_lan_ip(target_ip or "255.255.255.255", allow_broadcast=True)


def _hex_to_rgb(hex_str: str) -> tuple[int, int, int]:
    h = str(hex_str).lstrip("#")
    if len(h) != 6:
        return (255, 176, 0)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _hsbk_to_rgb_dimmed(hsbk: list[int]) -> tuple[int, int, int, int]:
    h, s, b, _ = hsbk
    bri_pct = max(5, min(100, int(b)))
    r, g, bl = colorsys.hsv_to_rgb((h % 360) / 360.0, max(0.0, min(1.0, s / 100.0)), bri_pct / 100.0)
    return (int(round(r * 255)), int(round(g * 255)), int(round(bl * 255)), bri_pct)


def resolve_zone_colors(
    profile: dict[str, Any],
    zone: str,
) -> tuple[tuple[int, int, int], tuple[int, int, int], int]:
    scheme = profile.get("abyssprog_scheme") or {}
    p_rgb = _hex_to_rgb(scheme.get("phosphor_primary", "#FFB000"))
    s_rgb = _hex_to_rgb(scheme.get("phosphor_secondary", "#00D8FF"))
    st_tup = profile.get("stick_rgb_tuple") or list(_hex_to_rgb(profile.get("stick_rgb", "#FF3B00")))
    stick_rgb = (int(st_tup[0]), int(st_tup[1]), int(st_tup[2]))
    r_env, g_env, b_env, bri_pct = _hsbk_to_rgb_dimmed(profile.get("lifx_hsbk", [30, 80, 24, 3200]))

    scale = bri_pct / 100.0
    if zone == "PHOSPHOR_PRIMARY":
        c = (int(p_rgb[0] * scale), int(p_rgb[1] * scale), int(p_rgb[2] * scale))
        return c, c, bri_pct
    if zone == "PHOSPHOR_SECONDARY":
        c = (int(s_rgb[0] * scale), int(s_rgb[1] * scale), int(s_rgb[2] * scale))
        return c, c, bri_pct
    if zone == "STICK_ACCENT":
        return stick_rgb, stick_rgb, max(35, bri_pct)
    if zone == "GRADIENT_SWEEP":
        c1 = (int(p_rgb[0] * scale), int(p_rgb[1] * scale), int(p_rgb[2] * scale))
        c2 = (int(s_rgb[0] * scale), int(s_rgb[1] * scale), int(s_rgb[2] * scale))
        return c1, c2, bri_pct
    env_c = (r_env, g_env, b_env)
    return env_c, env_c, bri_pct


def build_pixel_gradient(
    rgb_start: tuple[int, int, int],
    rgb_end: tuple[int, int, int],
    led_count: int,
) -> bytes:
    n = max(1, min(490, int(led_count)))
    if n == 1 or rgb_start == rgb_end:
        return bytes(rgb_start) * n
    buf = bytearray(n * 3)
    r1, g1, b1 = rgb_start
    r2, g2, b2 = rgb_end
    denom = float(n - 1)
    for i in range(n):
        t = i / denom
        off = i * 3
        buf[off] = int(round(r1 + (r2 - r1) * t))
        buf[off + 1] = int(round(g1 + (g2 - g1) * t))
        buf[off + 2] = int(round(b1 + (b2 - b1) * t))
    return bytes(buf)


# LIFX LAN Official Firmware Guardrails:
#   - LIFX Wi-Fi microcontrollers lock up / drop off Wi-Fi if flooded >20 packets/sec.
#   - Enforce an 85ms minimum inter-packet floor (~11.7 Hz ceiling, well below 20 Hz limit)
#     plus rolling uint8 sequence numbers (1..255) so out-of-order UDP frames never stall fades.
LIFX_MIN_INTERVAL_SEC = 0.085
_LIFX_SEQ_LOCK = threading.Lock()
_LIFX_SEQ_COUNTER = 0
_LIFX_LAST_SEND_TS: dict[str, float] = {}
_LIFX_POWER_AWAKE_IPS: set[str] = set()


def _next_lifx_seq() -> int:
    global _LIFX_SEQ_COUNTER
    with _LIFX_SEQ_LOCK:
        _LIFX_SEQ_COUNTER = (_LIFX_SEQ_COUNTER % 255) + 1
        return _LIFX_SEQ_COUNTER


def build_lifx_setpower_packet(
    power_on: bool = True,
    duration_ms: int = 400,
    source_id: int = 0xAE74E201,
    sequence: int | None = None,
) -> bytes:
    """42-byte LIFX `Light::SetPower` (type 117) packet to wake bulbs cleanly without cloud API."""
    seq = (_next_lifx_seq() if sequence is None else int(sequence)) & 0xFF
    frame = struct.pack("<HHI", 42, 0x3400, source_id & 0xFFFFFFFF)
    frame_addr = struct.pack("<Q6sBB", 0, b"\x00" * 6, 0, seq)
    proto_hdr = struct.pack("<QHH", 0, 117, 0)
    level = 65535 if power_on else 0
    payload = struct.pack("<HI", level, max(0, int(duration_ms)))
    return frame + frame_addr + proto_hdr + payload


def build_lifx_setcolor_packet(
    hsbk_u16: list[int] | tuple[int, int, int, int],
    duration_ms: int = 1200,
    source_id: int = 0xAE74E201,
    sequence: int | None = None,
) -> bytes:
    seq = (_next_lifx_seq() if sequence is None else int(sequence)) & 0xFF
    frame = struct.pack("<HHI", 49, 0x3400, source_id & 0xFFFFFFFF)
    # res_required=0, ack_required=0 (0x00): fire-and-forget prevents bulb ACK-queue exhaustion!
    frame_addr = struct.pack("<Q6sBB", 0, b"\x00" * 6, 0, seq)
    proto_hdr = struct.pack("<QHH", 0, 102, 0)
    h16, s16, b16, k16 = (
        int(hsbk_u16[0]) & 0xFFFF,
        int(hsbk_u16[1]) & 0xFFFF,
        int(hsbk_u16[2]) & 0xFFFF,
        max(1500, min(9000, int(hsbk_u16[3]))),
    )
    payload = struct.pack("<BHHHHI", 0, h16, s16, b16, k16, max(0, int(duration_ms)))
    return frame + frame_addr + proto_hdr + payload


def send_lifx_lan_hsbk(
    hsbk_u16: list[int],
    duration_ms: int = 1200,
    target_ip: str = "255.255.255.255",
    respect_rate_limit: bool = True,
) -> tuple[bool, str]:
    try:
        target_ip = validate_lan_lifx_ip(target_ip)
    except ValueError as exc:
        return False, str(exc)

    # Hard firmware-safe pacing guard (prevents >12 Hz UDP storms from locking LIFX Wi-Fi MCU)
    now = time.monotonic()
    with _LIFX_SEQ_LOCK:
        last_ts = _LIFX_LAST_SEND_TS.get(target_ip, 0.0)
        wait_needed = LIFX_MIN_INTERVAL_SEC - (now - last_ts)
        if respect_rate_limit and wait_needed > 0:
            # Reserve the slot rather than dropping or flooding
            _LIFX_LAST_SEND_TS[target_ip] = now + wait_needed
        else:
            wait_needed = 0.0
            _LIFX_LAST_SEND_TS[target_ip] = now
        needs_wake = target_ip not in _LIFX_POWER_AWAKE_IPS
        _LIFX_POWER_AWAKE_IPS.add(target_ip)

    if wait_needed > 0:
        time.sleep(min(0.12, wait_needed))

    pkt = build_lifx_setcolor_packet(hsbk_u16, duration_ms=duration_ms)
    try:
        # Uses OS ephemeral outbound port (never binds fixed UDP 9877/56700 -> zero daemon collisions!)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.settimeout(0.25)
            if needs_wake:
                sock.sendto(build_lifx_setpower_packet(True, duration_ms=250), (target_ip, LIFX_UDP_PORT))
            sock.sendto(pkt, (target_ip, LIFX_UDP_PORT))
        return True, f"LIFX {target_ip}"
    except OSError as exc:
        return False, f"LIFX ({exc})"


def build_wled_drgb_packet(
    rgb_start: tuple[int, int, int],
    rgb_end: tuple[int, int, int],
    led_count: int = 60,
    timeout_sec: int = 255,
) -> bytes:
    hdr = struct.pack("<BB", 2, max(1, min(255, int(timeout_sec))))
    return hdr + build_pixel_gradient(rgb_start, rgb_end, led_count)


def send_wled_udp(
    target_ip: str,
    rgb_start: tuple[int, int, int],
    rgb_end: tuple[int, int, int],
    led_count: int = 60,
    port: int = WLED_UDP_PORT,
) -> tuple[bool, str]:
    try:
        ip_s = validate_lan_ip(target_ip, allow_broadcast=True)
        pkt = build_wled_drgb_packet(rgb_start, rgb_end, led_count=led_count)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            if ip_s.endswith(".255"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.settimeout(0.2)
            sock.sendto(pkt, (ip_s, int(port)))
        return True, f"WLED {ip_s} ({led_count}px)"
    except Exception as exc:
        return False, f"WLED {target_ip} ({exc})"


def build_magichome_rgb_packet(rgb: tuple[int, int, int]) -> bytes:
    r, g, b = (max(0, min(255, int(c))) for c in rgb)
    body = [0x31, r, g, b, 0x00, 0x00, 0x0F]
    body.append(sum(body) & 0xFF)
    return bytes(body)


def send_magichome_tcp(target_ip: str, rgb: tuple[int, int, int], port: int = MAGICHOME_TCP_PORT) -> tuple[bool, str]:
    try:
        ip_s = validate_lan_ip(target_ip, allow_broadcast=False)
        pwr_on = bytes([0x71, 0x23, 0x0F, (0x71 + 0x23 + 0x0F) & 0xFF])
        col_pkt = build_magichome_rgb_packet(rgb)
        with socket.create_connection((ip_s, int(port)), timeout=0.35) as sock:
            sock.sendall(pwr_on)
            sock.sendall(col_pkt)
        return True, f"MagicHome {ip_s}"
    except Exception as exc:
        return False, f"MagicHome {target_ip} ({exc})"


def build_adalight_packet(
    rgb_start: tuple[int, int, int],
    rgb_end: tuple[int, int, int],
    led_count: int = 60,
) -> bytes:
    n = max(1, min(490, int(led_count)))
    cnt_minus_one = n - 1
    hi = (cnt_minus_one >> 8) & 0xFF
    lo = cnt_minus_one & 0xFF
    chk = hi ^ lo ^ 0x55
    return b"Ada" + bytes([hi, lo, chk]) + build_pixel_gradient(rgb_start, rgb_end, n)


class _DCB(ctypes.Structure):
    _fields_ = [
        ("DCBlength", ctypes.c_ulong), ("BaudRate", ctypes.c_ulong), ("flags", ctypes.c_ulong),
        ("wReserved", ctypes.c_ushort), ("XonLim", ctypes.c_ushort), ("XoffLim", ctypes.c_ushort),
        ("ByteSize", ctypes.c_ubyte), ("Parity", ctypes.c_ubyte), ("StopBits", ctypes.c_ubyte),
        ("XonChar", ctypes.c_char), ("XoffChar", ctypes.c_char), ("ErrorChar", ctypes.c_char),
        ("EofChar", ctypes.c_char), ("EvtChar", ctypes.c_char), ("wReserved1", ctypes.c_ushort),
    ]


def send_usb_adalight(
    com_port: str,
    rgb_start: tuple[int, int, int],
    rgb_end: tuple[int, int, int],
    led_count: int = 60,
    baud: int = 115200,
) -> tuple[bool, str]:
    pkt = build_adalight_packet(rgb_start, rgb_end, led_count=led_count)
    port_clean = com_port.strip().upper()
    if sys.platform != "win32":
        dev_p = Path(com_port.strip())
        if not dev_p.exists():
            return False, f"USB {com_port} offline"
        try:
            with dev_p.open("wb", buffering=0) as fp:
                fp.write(pkt)
            return True, f"Adalight {com_port} ({led_count}px)"
        except OSError as exc:
            return False, f"Adalight ({exc})"

    if not port_clean.startswith("COM") or not port_clean[3:].isdigit():
        return False, f"Invalid COM port: {com_port}"

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    INVALID = ctypes.c_void_p(-1).value
    handle = k32.CreateFileW(f"\\\\.\\{port_clean}", 0xC0000000, 0, None, 3, 0, None)
    if handle == INVALID or handle == 0:
        return False, f"USB {port_clean} not connected"
    try:
        dcb = _DCB()
        dcb.DCBlength = ctypes.sizeof(_DCB)
        if k32.GetCommState(handle, ctypes.byref(dcb)):
            dcb.BaudRate = int(baud)
            dcb.ByteSize = 8
            dcb.Parity = 0
            dcb.StopBits = 0
            dcb.flags = 0x0001
            k32.SetCommState(handle, ctypes.byref(dcb))
        written = ctypes.c_ulong(0)
        buf = ctypes.create_string_buffer(pkt, len(pkt))
        if not k32.WriteFile(handle, buf, len(pkt), ctypes.byref(written), None):
            return False, f"Adalight {port_clean} write err"
        return True, f"Adalight {port_clean} ({led_count}px)"
    finally:
        k32.CloseHandle(handle)


def send_wiz_udp(target_ip: str, rgb: tuple[int, int, int], dimming_pct: int = 30) -> tuple[bool, str]:
    try:
        ip_s = validate_lan_ip(target_ip, allow_broadcast=True)
        peak = max(1, rgb[0], rgb[1], rgb[2])
        scale = 255.0 / peak
        nr, ng, nb = (min(255, int(round(c * scale))) for c in rgb)
        msg = json.dumps({
            "id": 1, "method": "setPilot",
            "params": {"state": True, "r": nr, "g": ng, "b": nb, "dimming": max(10, min(100, int(dimming_pct)))},
        }).encode("utf-8")
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            if ip_s.endswith(".255"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.settimeout(0.2)
            sock.sendto(msg, (ip_s, WIZ_UDP_PORT))
        return True, f"WiZ {ip_s}"
    except Exception as exc:
        return False, f"WiZ {target_ip} ({exc})"


def send_govee_udp(target_ip: str, rgb: tuple[int, int, int], brightness_pct: int = 30) -> tuple[bool, str]:
    try:
        ip_s = validate_lan_ip(target_ip, allow_broadcast=False)
        peak = max(1, rgb[0], rgb[1], rgb[2])
        scale = 255.0 / peak
        nr, ng, nb = (min(255, int(round(c * scale))) for c in rgb)
        pkt_color = json.dumps({
            "msg": {"cmd": "colorwc", "data": {"color": {"r": nr, "g": ng, "b": nb}, "colorTemInKelvin": 0}}
        }).encode("utf-8")
        pkt_bri = json.dumps({
            "msg": {"cmd": "brightness", "data": {"value": max(1, min(100, int(brightness_pct)))}}
        }).encode("utf-8")
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(0.2)
            sock.sendto(pkt_color, (ip_s, GOVEE_CMD_PORT))
            sock.sendto(pkt_bri, (ip_s, GOVEE_CMD_PORT))
        return True, f"Govee {ip_s}"
    except Exception as exc:
        return False, f"Govee {target_ip} ({exc})"


def send_yeelight_tcp(
    target_ip: str, rgb: tuple[int, int, int], brightness_pct: int = 30, duration_ms: int = 1000
) -> tuple[bool, str]:
    try:
        ip_s = validate_lan_ip(target_ip, allow_broadcast=False)
        peak = max(1, rgb[0], rgb[1], rgb[2])
        scale = 255.0 / peak
        nr, ng, nb = (min(255, int(round(c * scale))) for c in rgb)
        rgb_int = max(1, (nr << 16) | (ng << 8) | nb)
        fade = max(30, int(duration_ms))
        cmds = (
            json.dumps({"id": 1, "method": "set_power", "params": ["on", "smooth", fade]}) + "\r\n"
            + json.dumps({"id": 2, "method": "set_rgb", "params": [rgb_int, "smooth", fade]}) + "\r\n"
            + json.dumps({"id": 3, "method": "set_bright", "params": [max(1, min(100, int(brightness_pct))), "smooth", fade]}) + "\r\n"
        ).encode("utf-8")
        with socket.create_connection((ip_s, YEELIGHT_TCP_PORT), timeout=0.35) as sock:
            sock.sendall(cmds)
        return True, f"Yeelight {ip_s}"
    except Exception as exc:
        return False, f"Yeelight {target_ip} ({exc})"


def send_home_assistant_bridge(
    endpoint_url: str,
    rgb: tuple[int, int, int],
    brightness_pct: int,
    duration_ms: int,
    state_key: str,
    bearer_token: str = "",
    entity_id: str = "all",
) -> tuple[bool, str]:
    parsed = urllib.parse.urlparse(endpoint_url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False, "HA URL invalid"
    host = parsed.hostname.lower()
    if not (host.endswith(".local") or host == "localhost"):
        try:
            validate_lan_ip(host, allow_broadcast=False)
        except ValueError as exc:
            return False, str(exc)

    peak = max(1, rgb[0], rgb[1], rgb[2])
    scale = 255.0 / peak
    nr, ng, nb = (min(255, int(round(c * scale))) for c in rgb)
    if "/api/services/light/" in parsed.path:
        body: dict[str, Any] = {
            "entity_id": entity_id or "all",
            "rgb_color": [nr, ng, nb],
            "brightness_pct": max(1, min(100, int(brightness_pct))),
            "transition": round(max(0.1, duration_ms / 1000.0), 2),
        }
    else:
        body = {
            "state": state_key,
            "rgb_color": [nr, ng, nb],
            "brightness_pct": max(1, min(100, int(brightness_pct))),
            "transition_sec": round(max(0.1, duration_ms / 1000.0), 2),
        }
    headers = {"Content-Type": "application/json"}
    if bearer_token.strip():
        headers["Authorization"] = f"Bearer {bearer_token.strip()}"
    req = urllib.request.Request(endpoint_url.strip(), data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=0.8) as resp:
            _ = resp.read(256)
        return True, f"HA Bridge ({host})"
    except Exception as exc:
        return False, f"HA Bridge ({exc})"


def _orgb_send(sock: socket.socket, dev_idx: int, pkt_id: int, payload: bytes = b"") -> None:
    sock.sendall(struct.pack("<4sIII", ORGB_MAGIC, dev_idx, pkt_id, len(payload)) + payload)


def _orgb_recv(sock: socket.socket) -> tuple[int, int, bytes]:
    hdr = b""
    while len(hdr) < 16:
        chunk = sock.recv(16 - len(hdr))
        if not chunk:
            raise ConnectionError("OpenRGB socket closed.")
        hdr += chunk
    magic, dev_idx, pkt_id, data_len = struct.unpack("<4sIII", hdr)
    if magic != ORGB_MAGIC or data_len > 4 * 1024 * 1024:
        raise ValueError("Invalid OpenRGB header.")
    body = b""
    while len(body) < data_len:
        chunk = sock.recv(min(65536, data_len - len(body)))
        if not chunk:
            raise ConnectionError("OpenRGB payload truncated.")
        body += chunk
    return dev_idx, pkt_id, body


def push_openrgb_color(
    rgb_tuple: list[int] | tuple[int, int, int],
    host: str = OPENRGB_DEFAULT_HOST,
    port: int = OPENRGB_DEFAULT_PORT,
    led_fill_count: int = 48,
) -> tuple[bool, str]:
    r, g, b = (max(0, min(255, int(c))) for c in rgb_tuple[:3])
    try:
        validate_lan_ip(host, allow_broadcast=False)
        with socket.create_connection((host, int(port)), timeout=0.12) as sock:
            sock.settimeout(0.25)
            _orgb_send(sock, 0, NET_PACKET_ID_SET_CLIENT_NAME, b"AetherCinemaStudio\x00")
            _orgb_send(sock, 0, NET_PACKET_ID_REQUEST_CONTROLLER_COUNT, b"")
            _, _, cnt_body = _orgb_recv(sock)
            if len(cnt_body) < 4:
                return False, "OpenRGB empty"
            count = min(16, struct.unpack("<I", cnt_body[:4])[0])
            if count == 0:
                return False, "OpenRGB: 0 dev"
            n_leds = max(8, min(512, int(led_fill_count)))
            color_u32 = struct.pack("<BBBB", r, g, b, 0) * n_leds
            inner = struct.pack("<H", n_leds) + color_u32
            payload = struct.pack("<I", len(inner)) + inner
            for dev_idx in range(count):
                _orgb_send(sock, dev_idx, NET_PACKET_ID_RGBCONTROLLER_SETCUSTOMMODE, b"")
                _orgb_send(sock, dev_idx, NET_PACKET_ID_RGBCONTROLLER_UPDATELEDS, payload)
            return True, f"OpenRGB ({count} dev)"
    except OSError:
        return False, "OpenRGB offline"
    except Exception as exc:
        return False, f"OpenRGB ({exc})"


RAINMETER_CANDIDATES = (
    Path(r"C:\Program Files\Rainmeter\Rainmeter.exe"),
    Path(r"C:\Program Files (x86)\Rainmeter\Rainmeter.exe"),
)


def trigger_rainmeter_refresh() -> tuple[bool, str]:
    for exe in RAINMETER_CANDIDATES:
        if exe.exists():
            try:
                subprocess.Popen([str(exe), "!RefreshApp"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return True, "Rainmeter✓"
            except OSError:
                return False, "Rainmeter err"
    return False, "No Rainmeter"


def discover_lighting_fleet(timeout_sec: float = 0.65) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()

    def _add(name: str, proto: str, target: str, zone: str = "ROOM_ENVELOPE", leds: int = 60) -> None:
        key = (proto, target)
        if key not in seen_keys:
            seen_keys.add(key)
            found.append({"name": name, "protocol": proto, "target": target, "zone": zone, "led_count": leds, "enabled": True})

    try:
        with socket.create_connection((OPENRGB_DEFAULT_HOST, OPENRGB_DEFAULT_PORT), timeout=0.12):
            _add("OpenRGB (Sticks & PC ARGB)", "openrgb_tcp", "127.0.0.1", zone="STICK_ACCENT", leds=48)
    except OSError:
        pass

    try:
        lifx_get_svc = struct.pack("<HHIQ6sBBQHH", 36, 0x3400, 0xAE74E202, 0, b"\x00" * 6, 0, 1, 0, 2, 0)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            s.settimeout(timeout_sec)
            s.sendto(lifx_get_svc, ("255.255.255.255", LIFX_UDP_PORT))
            while True:
                try:
                    data, (ip, _) = s.recvfrom(512)
                    if len(data) >= 36:
                        _add(f"LIFX Light ({ip})", "lifx_udp", ip, zone="ROOM_ENVELOPE", leds=1)
                except socket.timeout:
                    break
    except OSError:
        pass

    try:
        wiz_probe = b'{"method":"getSystemConfig","params":{}}'
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            s.settimeout(timeout_sec)
            s.sendto(wiz_probe, ("255.255.255.255", WIZ_UDP_PORT))
            while True:
                try:
                    data, (ip, _) = s.recvfrom(1024)
                    if b"result" in data or b"mac" in data:
                        _add(f"WiZ RGB Light ({ip})", "wiz_udp", ip, zone="PHOSPHOR_PRIMARY", leds=1)
                except socket.timeout:
                    break
    except OSError:
        pass

    try:
        govee_probe = b'{"msg":{"cmd":"scan","data":{"account_topic":"reserve"}}}'
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("", GOVEE_LISTEN_PORT))
            s.settimeout(timeout_sec)
            s.sendto(govee_probe, (GOVEE_SCAN_MCAST, GOVEE_SCAN_PORT))
            while True:
                try:
                    data, (ip, _) = s.recvfrom(1024)
                    if b"scan" in data:
                        _add(f"Govee RGBIC Strip ({ip})", "govee_udp", ip, zone="PHOSPHOR_SECONDARY", leds=30)
                except socket.timeout:
                    break
    except OSError:
        pass

    if sys.platform == "win32":
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        INVALID = ctypes.c_void_p(-1).value
        for n in range(1, 21):
            port_name = f"COM{n}"
            h = k32.CreateFileW(f"\\\\.\\{port_name}", 0xC0000000, 0, None, 3, 0, None)
            if h != INVALID and h != 0:
                k32.CloseHandle(h)
                _add(f"USB Adalight Strip ({port_name})", "usb_adalight", port_name, zone="GRADIENT_SWEEP", leds=60)

    return found


def default_lighting_fleet(lifx_ip: str = "255.255.255.255") -> list[dict[str, Any]]:
    return [
        {"name": "LIFX LAN Broadcast", "protocol": "lifx_udp", "target": lifx_ip or "255.255.255.255", "zone": "ROOM_ENVELOPE", "led_count": 1, "enabled": True},
        {"name": "OpenRGB (Go 2 Sticks / PC ARGB)", "protocol": "openrgb_tcp", "target": "127.0.0.1", "zone": "STICK_ACCENT", "led_count": 48, "enabled": True},
    ]


def dispatch_single_device(
    device: dict[str, Any],
    state_key: str,
    profile: dict[str, Any],
    bridge_auth_token: str = "",
) -> tuple[bool, str]:
    if not device.get("enabled", True):
        return False, "disabled"

    proto = str(device.get("protocol", "")).strip().lower()
    target = str(device.get("target", "")).strip()
    zone = str(device.get("zone", "ROOM_ENVELOPE")).strip().upper()
    leds = max(1, min(490, int(device.get("led_count") or 60)))
    fade_ms = int(profile.get("transition_ms", 1200))
    rgb_start, rgb_end, bri_pct = resolve_zone_colors(profile, zone)

    if proto == "lifx_udp":
        if zone == "ROOM_ENVELOPE":
            hsbk_u16 = profile["lifx_lan_u16"]
        else:
            r, g, b = rgb_start
            h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
            hsbk_u16 = [int(h * 65535) & 0xFFFF, int(s * 65535), int(v * 65535), 3500]
        return send_lifx_lan_hsbk(hsbk_u16, duration_ms=fade_ms, target_ip=target or "255.255.255.255")

    if proto == "openrgb_tcp":
        host, _, port_s = target.partition(":")
        port = int(port_s) if port_s.isdigit() else OPENRGB_DEFAULT_PORT
        return push_openrgb_color(rgb_start, host=host or "127.0.0.1", port=port, led_fill_count=leds)

    if proto == "wled_udp":
        host, _, port_s = target.partition(":")
        port = int(port_s) if port_s.isdigit() else WLED_UDP_PORT
        return send_wled_udp(host, rgb_start, rgb_end, led_count=leds, port=port)

    if proto == "magichome_tcp":
        host, _, port_s = target.partition(":")
        port = int(port_s) if port_s.isdigit() else MAGICHOME_TCP_PORT
        return send_magichome_tcp(host, rgb_start, port=port)

    if proto == "usb_adalight":
        return send_usb_adalight(target, rgb_start, rgb_end, led_count=leds)

    if proto == "wiz_udp":
        return send_wiz_udp(target, rgb_start, dimming_pct=bri_pct)

    if proto == "govee_udp":
        return send_govee_udp(target, rgb_start, brightness_pct=bri_pct)

    if proto == "yeelight_tcp":
        return send_yeelight_tcp(target, rgb_start, brightness_pct=bri_pct, duration_ms=fade_ms)

    if proto == "ha_webhook":
        url_part, _, entity_part = target.partition("|")
        return send_home_assistant_bridge(
            url_part, rgb_start, brightness_pct=bri_pct, duration_ms=fade_ms,
            state_key=state_key, bearer_token=bridge_auth_token, entity_id=(entity_part.strip() or "all"),
        )

    return False, f"Unknown protocol '{proto}'"


class AetherDirectHardwareActuator:
    """
    Single-Flight Latest-Wins Coalescing Swarm Coordinator (Anti-Lockup Architecture).
    Guarantees:
      1. Zero UDP/TCP packet storms even if the user scrubs 100 timecodes/sec in the UI:
         intermediate stale frames are coalesced so only the LATEST scene state transmits.
      2. Zero thread pileups: at most ONE active drain loop runs at a time, enforcing a
         100ms minimum hardware-breath cadence between consecutive swarm dispatches.
      3. Zero daemon port collisions: uses ephemeral OS client ports only (never binds 9877).
    """

    MIN_DISPATCH_CADENCE_SEC = 0.10

    def __init__(
        self,
        lifx_target_ip: str = "255.255.255.255",
        enable_rainmeter_bang: bool = False,
        fleet: list[dict[str, Any]] | None = None,
        bridge_auth_token: str = "",
    ) -> None:
        self.lifx_target_ip = lifx_target_ip
        self.enable_rainmeter_bang = enable_rainmeter_bang
        self.bridge_auth_token = bridge_auth_token
        self.fleet: list[dict[str, Any]] = list(fleet) if fleet else default_lighting_fleet(lifx_target_ip)
        self._last_dispatched_state: str | None = None
        self._pending_job: tuple[str, dict[str, Any], bool] | None = None
        self._worker_running: bool = False
        self._last_fanout_ts: float = 0.0
        self._lock = threading.Lock()
        self.last_telemetry: str = f"Swarm Ready ({len(self.fleet)} targets • Anti-Flood Guard ON)"

    def update_fleet(self, new_fleet: list[dict[str, Any]], bridge_auth_token: str = "") -> None:
        with self._lock:
            self.fleet = list(new_fleet) if new_fleet else default_lighting_fleet(self.lifx_target_ip)
            self.bridge_auth_token = bridge_auth_token
            self._last_dispatched_state = None
            active_cnt = sum(1 for d in self.fleet if d.get("enabled", True))
            self.last_telemetry = f"Swarm Updated ({active_cnt}/{len(self.fleet)} strips/lights armed)"

    def dispatch_profile_async(self, state_key: str, profile: dict[str, Any], force: bool = False) -> None:
        with self._lock:
            if not force and state_key == self._last_dispatched_state and self._pending_job is None:
                return
            # Overwrite any queued intermediate frame ("Latest-Wins" coalescing)
            self._pending_job = (state_key, profile, force)
            if self._worker_running:
                return
            self._worker_running = True

        threading.Thread(target=self._drain_loop, daemon=True).start()

    def _drain_loop(self) -> None:
        while True:
            with self._lock:
                job = self._pending_job
                self._pending_job = None
                if job is None:
                    self._worker_running = False
                    return
                state_key, profile, force = job
                if not force and state_key == self._last_dispatched_state:
                    continue
                self._last_dispatched_state = state_key
                snapshot_fleet = list(self.fleet)
                token = self.bridge_auth_token
                elapsed = time.monotonic() - self._last_fanout_ts

            if elapsed < self.MIN_DISPATCH_CADENCE_SEC:
                time.sleep(self.MIN_DISPATCH_CADENCE_SEC - elapsed)
                # Re-check if a newer scrub arrived while sleeping!
                with self._lock:
                    if self._pending_job is not None:
                        continue

            results: list[str] = []
            threads: list[threading.Thread] = []
            res_lock = threading.Lock()

            def _run_one(dev: dict[str, Any], sk: str = state_key, pr: dict[str, Any] = profile) -> None:
                ok, msg = dispatch_single_device(dev, sk, pr, bridge_auth_token=token)
                if ok or "offline" not in msg:
                    with res_lock:
                        results.append(msg)

            for dev in snapshot_fleet:
                if not dev.get("enabled", True):
                    continue
                t = threading.Thread(target=_run_one, args=(dev,), daemon=True)
                threads.append(t)
                t.start()

            for t in threads:
                t.join(timeout=0.85)

            if self.enable_rainmeter_bang:
                ok_rm, rm_msg = trigger_rainmeter_refresh()
                if ok_rm:
                    results.append(rm_msg)

            with self._lock:
                self._last_fanout_ts = time.monotonic()
                self.last_telemetry = "  |  ".join(results[:5]) if results else "Swarm idle (0 active targets)"

# === BEGIN AETHER GO2 DIRECT HID DRIVER v1.4.3 ===
import ctypes as _go2_ct
from ctypes import wintypes as _go2_wt
import glob as _go2_glob
import math as _go2_math
import os as _go2_os
from pathlib import Path as _go2_Path
import sys as _go2_sys
import threading as _go2_th
import time as _go2_time


def apply_crossfade_curve(t: float, curve: str = "CINEMA_S_CURVE") -> float:
    '''Roadmap #3: Perceptual zone blending & crossfade easing curves (0.0 .. 1.0).'''
    x = max(0.0, min(1.0, float(t)))
    mode = str(curve or "CINEMA_S_CURVE").upper()
    if mode == "LINEAR":
        return x
    if mode == "CRT_PHOSPHOR_DECAY":
        # Fast P31 phosphor attack with long exponential persistence tail
        return 1.0 - pow(1.0 - x, 2.8)
    if mode == "TACTICAL_SNAP":
        return 1.0 if x >= 0.35 else (x / 0.35) * 0.85
    # Default CINEMA_S_CURVE (C2-continuous quintic Perlin smootherstep)
    return x * x * x * (x * (x * 6.0 - 15.0) + 10.0)


def interpolate_rgb_curve(
    rgb_from: tuple[int, int, int],
    rgb_to: tuple[int, int, int],
    t: float,
    curve: str = "CINEMA_S_CURVE",
) -> tuple[int, int, int]:
    e = apply_crossfade_curve(t, curve)
    return (
        max(0, min(255, int(round(rgb_from[0] + (rgb_to[0] - rgb_from[0]) * e)))),
        max(0, min(255, int(round(rgb_from[1] + (rgb_to[1] - rgb_from[1]) * e)))),
        max(0, min(255, int(round(rgb_from[2] + (rgb_to[2] - rgb_from[2]) * e)))),
    )


class SpatialZoneScheduler:
    '''Roadmap #3: Multi-room spatial wave delay & crossfade curve coordinator.
    Propagates lighting transitions front-to-back across spatial roles (e.g. screen strip 0ms ->
    handheld thumbsticks 90ms -> rear lamp 220ms) while respecting the 12Hz coalescer floor.
    '''
    ROLE_FACTORS = {
        "PHOSPHOR_PRIMARY": 0.0,
        "GRADIENT_SWEEP": 0.28,
        "STICK_ACCENT": 0.55,
        "ROOM_ENVELOPE": 0.80,
        "PHOSPHOR_SECONDARY": 1.0,
    }

    def __init__(self):
        self.spread_ms: int = 0
        self.curve_name: str = "CINEMA_S_CURVE"
        self._gen = 0
        self._lock = _go2_th.Lock()

    def configure(self, spread_ms: int = 0, curve_name: str = "CINEMA_S_CURVE") -> None:
        with self._lock:
            self.spread_ms = max(0, min(2500, int(spread_ms)))
            self.curve_name = str(curve_name or "CINEMA_S_CURVE").upper()
            self._gen += 1

    def role_delay_sec(self, role: str) -> float:
        factor = self.ROLE_FACTORS.get(str(role or "").upper(), 0.5)
        return (self.spread_ms * factor) / 1000.0

    def dispatch_delayed(self, role: str, fn, *args, **kwargs) -> None:
        delay_s = self.role_delay_sec(role)
        if delay_s <= 0.005:
            fn(*args, **kwargs)
            return
        with self._lock:
            token = self._gen

        def _delayed():
            with self._lock:
                if token != self._gen:
                    return
            try:
                fn(*args, **kwargs)
            except Exception:
                pass

        tmr = _go2_th.Timer(delay_s, _delayed)
        tmr.daemon = True
        tmr.start()


SPATIAL_SCHEDULER = SpatialZoneScheduler()


def send_posix_adalight_serial(port_path: str, leds_rgb: list[tuple[int, int, int]], baud: int = 115200) -> bool:
    '''Roadmap #1: Zero-pyserial POSIX (Linux / SteamOS / macOS) USB Adalight driver via stdlib termios.'''
    if _go2_sys.platform == "win32" or not leds_rgb:
        return False
    try:
        import termios
        cnt = min(490, len(leds_rgb))
        hi = ((cnt - 1) >> 8) & 0xFF
        lo = (cnt - 1) & 0xFF
        chk = hi ^ lo ^ 0x55
        frame = bytearray([0x41, 0x64, 0x61, hi, lo, chk])  # "Ada" + XOR checksum
        for r, g, b in leds_rgb[:cnt]:
            frame.extend((max(0, min(255, int(r))), max(0, min(255, int(g))), max(0, min(255, int(b)))))

        fd = _go2_os.open(port_path, _go2_os.O_RDWR | _go2_os.O_NOCTTY | _go2_os.O_NONBLOCK)
        try:
            attrs = termios.tcgetattr(fd)
            baud_const = getattr(termios, f"B{baud}", termios.B115200)
            attrs[0] = 0
            attrs[1] = 0
            attrs[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
            attrs[3] = 0
            attrs[4] = baud_const
            attrs[5] = baud_const
            termios.tcsetattr(fd, termios.TCSANOW, attrs)
            _go2_os.write(fd, bytes(frame))
            return True
        finally:
            _go2_os.close(fd)
    except Exception:
        return False


def discover_posix_adalight_ports() -> list[str]:
    if _go2_sys.platform == "win32":
        return []
    pats = ("/dev/ttyUSB*", "/dev/ttyACM*", "/dev/cu.usbserial*", "/dev/cu.usbmodem*")
    out = []
    for pat in pats:
        out.extend(sorted(_go2_glob.glob(pat)))
    return out


class _LegionGo2DirectHID:
    '''Zero-OpenRGB native HID driver for Lenovo Legion Go / Go 2 (VID_17EF, PID_61EB..61EE).
    Supports BOTH Windows 11 (Win32 hid.dll 64-bit) AND SteamOS / Linux (/dev/hidraw* sysfs)!
    '''
    GO2_PIDS = ("61eb", "61ec", "61ed", "61ee")

    def __init__(self):
        self._lock = _go2_th.Lock()
        self._path = None
        self._handle = None
        self._posix_fd = None
        self._mode_armed = False
        self._last_rgb = None
        self._last_ts = 0.0
        self._dlls_ready = False
        self._k32 = None
        self._hid = None
        self._setupapi = None

    @staticmethod
    def build_rgb_packet(sub_cmd: int, payload: bytes | list[int], cmd: int = 0x10, dev_type: int = 0x00) -> bytes:
        pkt = bytearray(64)
        pkt[0] = 0x05  # GO_OUTPUT_REPORT_ID
        pkt[1] = 0x00  # MCU_CONFIG_DATA
        pkt[2] = cmd & 0xFF
        pkt[3] = sub_cmd & 0xFF
        pkt[4] = dev_type & 0xFF
        raw = bytes(payload)
        pkt[5 : 5 + min(59, len(raw))] = raw[:59]
        return bytes(pkt)

    # --- SteamOS / Bazzite / Linux hidraw backend ---
    def _discover_linux_hidraw(self) -> str | None:
        if not _go2_sys.platform.startswith("linux"):
            return None
        for uev in sorted(_go2_Path("/sys/class/hidraw").glob("hidraw*/device/uevent")):
            try:
                txt = uev.read_text(encoding="utf-8", errors="ignore").lower()
                if "17ef" in txt and any(pid in txt for pid in self.GO2_PIDS):
                    if "input2" in txt or "/0003:17ef:" in txt or ":02" in txt:
                        dev_node = "/dev/" + uev.parent.parent.name
                        if _go2_os.access(dev_node, _go2_os.W_OK):
                            return dev_node
            except Exception:
                continue
        return None

    def _set_color_linux(self, rgb: tuple[int, int, int, int]) -> bool:
        with self._lock:
            now = _go2_time.monotonic()
            if rgb == self._last_rgb and (now - self._last_ts) < 2.5:
                return True
            wait_s = 0.085 - (now - self._last_ts)
            if 0.0 < wait_s <= 0.085:
                _go2_time.sleep(wait_s)
            if self._posix_fd is None:
                node = self._discover_linux_hidraw()
                if not node:
                    return False
                try:
                    self._posix_fd = _go2_os.open(node, _go2_os.O_RDWR | _go2_os.O_NONBLOCK)
                    self._mode_armed = False
                except Exception:
                    self._posix_fd = None
                    return False
            try:
                if not self._mode_armed:
                    _go2_os.write(self._posix_fd, self.build_rgb_packet(0x02, [0x02]))
                    _go2_time.sleep(0.018)
                    _go2_os.write(self._posix_fd, self.build_rgb_packet(0x03, [0x01]))
                    _go2_time.sleep(0.018)
                    for slot in (0x04, 0x05, 0x06):
                        _go2_os.write(self._posix_fd, self.build_rgb_packet(slot, [0x00, rgb[0], rgb[1], rgb[2], rgb[3], 50]))
                        _go2_time.sleep(0.012)
                    self._mode_armed = True
                else:
                    _go2_os.write(self._posix_fd, self.build_rgb_packet(0x04, [0x00, rgb[0], rgb[1], rgb[2], rgb[3], 50]))
                self._last_rgb = rgb
                self._last_ts = _go2_time.monotonic()
                return True
            except Exception:
                try:
                    _go2_os.close(self._posix_fd)
                except Exception:
                    pass
                self._posix_fd = None
                self._mode_armed = False
                return False

    # --- Windows 11 64-bit Win32 hid.dll backend ---
    def _init_win32(self) -> bool:
        if _go2_sys.platform != "win32" or not hasattr(_go2_ct, "WinDLL"):
            return False
        if self._dlls_ready:
            return True
        k32 = _go2_ct.WinDLL("kernel32.dll")
        hid = _go2_ct.WinDLL("hid.dll")
        setupapi = _go2_ct.WinDLL("setupapi.dll")

        k32.CreateFileW.argtypes = [
            _go2_wt.LPCWSTR, _go2_wt.DWORD, _go2_wt.DWORD,
            _go2_ct.c_void_p, _go2_wt.DWORD, _go2_wt.DWORD, _go2_ct.c_void_p,
        ]
        k32.CreateFileW.restype = _go2_ct.c_void_p
        k32.WriteFile.argtypes = [
            _go2_ct.c_void_p, _go2_ct.c_void_p, _go2_wt.DWORD,
            _go2_ct.POINTER(_go2_wt.DWORD), _go2_ct.c_void_p,
        ]
        k32.WriteFile.restype = _go2_wt.BOOL
        k32.CloseHandle.argtypes = [_go2_ct.c_void_p]
        k32.CloseHandle.restype = _go2_wt.BOOL

        hid.HidD_SetOutputReport.argtypes = [_go2_ct.c_void_p, _go2_ct.c_void_p, _go2_wt.ULONG]
        hid.HidD_SetOutputReport.restype = _go2_wt.BOOLEAN
        hid.HidD_GetPreparsedData.argtypes = [_go2_ct.c_void_p, _go2_ct.POINTER(_go2_ct.c_void_p)]
        hid.HidD_GetPreparsedData.restype = _go2_wt.BOOLEAN
        hid.HidD_FreePreparsedData.argtypes = [_go2_ct.c_void_p]
        hid.HidD_FreePreparsedData.restype = _go2_wt.BOOLEAN

        self._k32, self._hid, self._setupapi = k32, hid, setupapi
        self._dlls_ready = True
        return True

    @staticmethod
    def _valid_handle(h) -> bool:
        return h not in (None, 0, -1, 0xFFFFFFFF, 0xFFFFFFFFFFFFFFFF)

    def close(self) -> None:
        with self._lock:
            self._close_unlocked()
            if self._posix_fd is not None:
                try:
                    _go2_os.close(self._posix_fd)
                except Exception:
                    pass
                self._posix_fd = None

    def _close_unlocked(self) -> None:
        if self._valid_handle(self._handle) and self._k32 is not None:
            try:
                self._k32.CloseHandle(self._handle)
            except Exception:
                pass
        self._handle = None
        self._mode_armed = False

    def _discover_path(self):
        if not self._init_win32():
            return None
        try:
            k32, hid, setupapi = self._k32, self._hid, self._setupapi

            class GUID(_go2_ct.Structure):
                _fields_ = [("Data1", _go2_wt.DWORD), ("Data2", _go2_wt.WORD), ("Data3", _go2_wt.WORD), ("Data4", _go2_ct.c_ubyte * 8)]

            class SP_DID(_go2_ct.Structure):
                _fields_ = [("cbSize", _go2_wt.DWORD), ("InterfaceClassGuid", GUID), ("Flags", _go2_wt.DWORD), ("Reserved", _go2_ct.POINTER(_go2_wt.ULONG))]

            class HIDP_CAPS(_go2_ct.Structure):
                _fields_ = [
                    ("Usage", _go2_wt.USHORT), ("UsagePage", _go2_wt.USHORT),
                    ("InputReportByteLength", _go2_wt.USHORT), ("OutputReportByteLength", _go2_wt.USHORT),
                    ("FeatureReportByteLength", _go2_wt.USHORT), ("Reserved", _go2_wt.USHORT * 17),
                    ("NumberLinkCollectionNodes", _go2_wt.USHORT), ("NumberInputButtonCaps", _go2_wt.USHORT),
                    ("NumberInputValueCaps", _go2_wt.USHORT), ("NumberInputDataIndices", _go2_wt.USHORT),
                    ("NumberOutputButtonCaps", _go2_wt.USHORT), ("NumberOutputValueCaps", _go2_wt.USHORT),
                    ("NumberOutputDataIndices", _go2_wt.USHORT), ("NumberFeatureButtonCaps", _go2_wt.USHORT),
                    ("NumberFeatureValueCaps", _go2_wt.USHORT), ("NumberFeatureDataIndices", _go2_wt.USHORT),
                ]

            hid.HidD_GetHidGuid.argtypes = [_go2_ct.POINTER(GUID)]
            hid.HidP_GetCaps.argtypes = [_go2_ct.c_void_p, _go2_ct.POINTER(HIDP_CAPS)]
            hid.HidP_GetCaps.restype = _go2_wt.LONG

            guid = GUID()
            hid.HidD_GetHidGuid(_go2_ct.byref(guid))
            setupapi.SetupDiGetClassDevsW.restype = _go2_ct.c_void_p
            setupapi.SetupDiGetClassDevsW.argtypes = [_go2_ct.POINTER(GUID), _go2_wt.LPCWSTR, _go2_wt.HWND, _go2_wt.DWORD]
            hinfo = setupapi.SetupDiGetClassDevsW(_go2_ct.byref(guid), None, None, 0x12)
            if not self._valid_handle(hinfo):
                return None

            setupapi.SetupDiEnumDeviceInterfaces.argtypes = [_go2_ct.c_void_p, _go2_ct.c_void_p, _go2_ct.POINTER(GUID), _go2_wt.DWORD, _go2_ct.POINTER(SP_DID)]
            setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [_go2_ct.c_void_p, _go2_ct.POINTER(SP_DID), _go2_ct.c_void_p, _go2_wt.DWORD, _go2_ct.POINTER(_go2_wt.DWORD), _go2_ct.c_void_p]
            setupapi.SetupDiDestroyDeviceInfoList.argtypes = [_go2_ct.c_void_p]

            found = None
            idx = 0
            try:
                while True:
                    did = SP_DID()
                    did.cbSize = _go2_ct.sizeof(SP_DID)
                    if not setupapi.SetupDiEnumDeviceInterfaces(hinfo, None, _go2_ct.byref(guid), idx, _go2_ct.byref(did)):
                        break
                    idx += 1
                    req = _go2_wt.DWORD(0)
                    setupapi.SetupDiGetDeviceInterfaceDetailW(hinfo, _go2_ct.byref(did), None, 0, _go2_ct.byref(req), None)
                    if req.value == 0:
                        continue
                    buf = _go2_ct.create_string_buffer(req.value)
                    _go2_ct.cast(buf, _go2_ct.POINTER(_go2_wt.DWORD))[0] = 8 if _go2_ct.sizeof(_go2_ct.c_void_p) == 8 else 6
                    if setupapi.SetupDiGetDeviceInterfaceDetailW(hinfo, _go2_ct.byref(did), buf, req.value, None, None):
                        p = _go2_ct.wstring_at(_go2_ct.addressof(buf) + 4)
                        pl = p.lower()
                        if "vid_17ef" in pl and any(f"pid_{x}" in pl for x in self.GO2_PIDS):
                            h = k32.CreateFileW(p, 0, 3, None, 3, 0, None)
                            if self._valid_handle(h):
                                pp = _go2_ct.c_void_p()
                                if hid.HidD_GetPreparsedData(h, _go2_ct.byref(pp)):
                                    caps = HIDP_CAPS()
                                    if hid.HidP_GetCaps(pp, _go2_ct.byref(caps)) == 0x00110000:
                                        if caps.UsagePage == 0xFFA0 and caps.OutputReportByteLength == 64:
                                            found = p
                                    hid.HidD_FreePreparsedData(pp)
                                k32.CloseHandle(h)
                            if found:
                                break
            finally:
                setupapi.SetupDiDestroyDeviceInfoList(hinfo)
            return found
        except Exception:
            return None

    def _tx_unlocked(self, sub_cmd: int, data: list[int]) -> bool:
        pkt = self.build_rgb_packet(sub_cmd, data)
        cbuf = _go2_ct.create_string_buffer(pkt, 64)
        wr = _go2_wt.DWORD(0)
        ok = bool(self._k32.WriteFile(self._handle, cbuf, 64, _go2_ct.byref(wr), None)) and wr.value == 64
        if not ok:
            ok = bool(self._hid.HidD_SetOutputReport(self._handle, cbuf, 64))
        return ok

    def set_color(self, r: int, g: int, b: int, bri_pct: int = 82) -> bool:
        rgb = (
            max(0, min(255, int(r))),
            max(0, min(255, int(g))),
            max(0, min(255, int(b))),
            max(15, min(100, int(bri_pct))),
        )
        if _go2_sys.platform.startswith("linux"):
            return self._set_color_linux(rgb)
        if not self._init_win32():
            return False
        with self._lock:
            now = _go2_time.monotonic()
            if rgb == self._last_rgb and (now - self._last_ts) < 2.5:
                return True
            wait_s = 0.085 - (now - self._last_ts)
            if 0.0 < wait_s <= 0.085:
                _go2_time.sleep(wait_s)
                now = _go2_time.monotonic()

            if not self._valid_handle(self._handle):
                self._mode_armed = False
                if not self._path:
                    self._path = self._discover_path()
                if not self._path:
                    return False
                h = self._k32.CreateFileW(self._path, 0x40000000, 3, None, 3, 0, None)
                if not self._valid_handle(h):
                    self._path = None
                    return False
                self._handle = h

            try:
                if not self._mode_armed:
                    self._tx_unlocked(0x02, [0x02])
                    _go2_time.sleep(0.018)
                    self._tx_unlocked(0x03, [0x01])
                    _go2_time.sleep(0.018)
                    for slot in (0x04, 0x05, 0x06):
                        self._tx_unlocked(slot, [0x00, rgb[0], rgb[1], rgb[2], rgb[3], 50])
                        _go2_time.sleep(0.012)
                    self._mode_armed = True
                    self._last_rgb = rgb
                    self._last_ts = _go2_time.monotonic()
                    return True

                if not self._tx_unlocked(0x04, [0x00, rgb[0], rgb[1], rgb[2], rgb[3], 50]):
                    self._close_unlocked()
                    self._path = None
                    return False

                self._last_rgb = rgb
                self._last_ts = _go2_time.monotonic()
                return True
            except Exception:
                self._close_unlocked()
                self._path = None
                return False


_GO2_HID_SINGLETON = _LegionGo2DirectHID()

if "send_openrgb_color" in globals():
    _orig_send_openrgb_color = send_openrgb_color

    def send_openrgb_color(host="127.0.0.1", port=6742, rgb=(0, 216, 255), timeout=0.35):
        def _fire_sticks():
            _GO2_HID_SINGLETON.set_color(rgb[0], rgb[1], rgb[2], 82)

        if SPATIAL_SCHEDULER.spread_ms > 0:
            SPATIAL_SCHEDULER.dispatch_delayed("STICK_ACCENT", _fire_sticks)
            go2_ok = True
        else:
            go2_ok = _GO2_HID_SINGLETON.set_color(rgb[0], rgb[1], rgb[2], 82)
        orgb_devs = 0
        try:
            orgb_devs = _orig_send_openrgb_color(host=host, port=port, rgb=rgb, timeout=timeout)
        except Exception:
            orgb_devs = 0
        return int(orgb_devs or 0) + (1 if go2_ok else 0)
# === END AETHER GO2 DIRECT HID DRIVER v1.4.3 ===

# === BEGIN AETHER LAMPARRAY UDP BRIDGE v1.6.0 ===
import socket as _la_sock


def forward_gibson_lamparray_udp(rgb: tuple[int, int, int]) -> None:
    '''Restores GibsonSuite AetherInput localhost UDP :9881 LampArray peripheral tap.'''
    try:
        hx = "{:02X}{:02X}{:02X}".format(
            max(0, min(255, int(rgb[0]))),
            max(0, min(255, int(rgb[1]))),
            max(0, min(255, int(rgb[2]))),
        )
        u = _la_sock.socket(_la_sock.AF_INET, _la_sock.SOCK_DGRAM)
        u.sendto(f"RGB:{hx}".encode("utf-8"), ("127.0.0.1", 9881))
        u.close()
    except Exception:
        pass
# === END AETHER LAMPARRAY UDP BRIDGE v1.6.0 ===

# === BEGIN AETHER DIRECT LIVE DISPATCH v1.7.1 ===
import socket as _dlx_sock
import struct as _dlx_struct
import threading as _dlx_th
import time as _dlx_time

_DLX_SEQ = 0
_DLX_LOCAL_IP = None
_DLX_SUBNET_BCAST = None


def _get_wifi_lan_endpoints() -> tuple[str, str]:
    global _DLX_LOCAL_IP, _DLX_SUBNET_BCAST
    if _DLX_LOCAL_IP and _DLX_SUBNET_BCAST:
        return _DLX_LOCAL_IP, _DLX_SUBNET_BCAST
    try:
        s = _dlx_sock.socket(_dlx_sock.AF_INET, _dlx_sock.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        lip = s.getsockname()[0]
        s.close()
        parts = lip.split(".")
        if len(parts) == 4 and not lip.startswith("127."):
            _DLX_LOCAL_IP = lip
            _DLX_SUBNET_BCAST = f"{parts[0]}.{parts[1]}.{parts[2]}.255"
            return _DLX_LOCAL_IP, _DLX_SUBNET_BCAST
    except Exception:
        pass
    return "0.0.0.0", "255.255.255.255"


def _hex_rgb(hx: str, default: tuple[int, int, int] = (0, 216, 255)) -> tuple[int, int, int]:
    s = str(hx or "").strip().lstrip("#")
    if len(s) >= 6:
        try:
            return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
        except Exception:
            pass
    return default


def build_lifx_setcolor_49b(hue_deg: int, sat_pct: int, bri_pct: int, kelvin: int, fade_ms: int = 450, seq: int = 1) -> bytes:
    h16 = int(round((float(hue_deg) % 360.0) / 360.0 * 65535.0)) & 0xFFFF
    s16 = int(round(max(0.0, min(100.0, float(sat_pct))) / 100.0 * 65535.0)) & 0xFFFF
    b16 = int(round(max(0.0, min(100.0, float(bri_pct))) / 100.0 * 65535.0)) & 0xFFFF
    k16 = max(1500, min(9000, int(kelvin))) & 0xFFFF
    dur = max(0, int(fade_ms)) & 0xFFFFFFFF
    hdr = _dlx_struct.pack("<HHIQ6sBBQHH", 49, 0x3400, 0x41455448, 0, b"\x00" * 6, 0, seq & 0xFF, 0, 102, 0)
    pay = _dlx_struct.pack("<BHHHHI", 0, h16, s16, b16, k16, dur)
    return hdr + pay


def _tx_hardware_sync(h: int, s: int, b: int, k: int, pri_hex: str, stk_hex: str, fade_ms: int) -> dict:
    global _DLX_SEQ
    _DLX_SEQ = (_DLX_SEQ + 1) & 0xFF
    seq = _DLX_SEQ

    sr, sg, sb = _hex_rgb(stk_hex, _hex_rgb(pri_hex))
    go2_ok = False
    if "_GO2_HID_SINGLETON" in globals():
        try:
            go2_ok = bool(_GO2_HID_SINGLETON.set_color(sr, sg, sb, max(35, min(100, b * 2))))
        except Exception:
            go2_ok = False

    lifx_ok = False
    pkt = build_lifx_setcolor_49b(h, s, b, k, fade_ms=fade_ms, seq=seq)
    lip, sbcast = _get_wifi_lan_endpoints()
    try:
        usock = _dlx_sock.socket(_dlx_sock.AF_INET, _dlx_sock.SOCK_DGRAM)
        usock.setsockopt(_dlx_sock.SOL_SOCKET, _dlx_sock.SO_BROADCAST, 1)
        if lip != "0.0.0.0":
            try:
                usock.bind((lip, 0))
            except Exception:
                pass
        for tgt in {sbcast, "255.255.255.255"}:
            try:
                usock.sendto(pkt, (tgt, 56700))
                lifx_ok = True
            except Exception:
                pass
        usock.close()
    except Exception:
        pass

    if "forward_gibson_lamparray_udp" in globals():
        try:
            forward_gibson_lamparray_udp((sr, sg, sb))
        except Exception:
            pass
    return {"lifx_ok": lifx_ok, "go2_ok": go2_ok, "subnet": sbcast}


class _AsyncCinemaTransmitter:
    '''Single persistent background thread: ZERO subprocesses, ZERO UI-thread sleeps!'''

    def __init__(self):
        self._cond = _dlx_th.Condition()
        self._pending = None
        self._last_sig = None
        self._last_tx = 0.0
        self._worker = _dlx_th.Thread(target=self._loop, name="AetherAsyncHW", daemon=True)
        self._worker.start()

    def enqueue(self, hsbk: list | tuple, pri_hex: str, sec_hex: str, stk_hex: str, fade_ms: int = 450, force: bool = False) -> None:
        h = int(hsbk[0]) if len(hsbk) > 0 else 204
        s = int(hsbk[1]) if len(hsbk) > 1 else 85
        b = int(hsbk[2]) if len(hsbk) > 2 else 18
        k = int(hsbk[3]) if len(hsbk) > 3 else 3500
        sig = (h, s, b, k, str(pri_hex), str(stk_hex))
        with self._cond:
            now = _dlx_time.monotonic()
            if not force and sig == _DLX_LAST_SIG_CACHE.get("sig") and (now - self._last_tx) < 2.4:
                return
            self._pending = (h, s, b, k, str(pri_hex), str(stk_hex), int(fade_ms), sig)
            self._cond.notify()

    def _loop(self) -> None:
        while True:
            with self._cond:
                while self._pending is None:
                    self._cond.wait()
                item = self._pending
                self._pending = None
            wait_s = 0.095 - (_dlx_time.monotonic() - self._last_tx)
            if 0.0 < wait_s <= 0.095:
                _dlx_time.sleep(wait_s)
            h, s, b, k, pri_hex, stk_hex, fade_ms, sig = item
            _tx_hardware_sync(h, s, b, k, pri_hex, stk_hex, fade_ms)
            _DLX_LAST_SIG_CACHE["sig"] = sig
            self._last_tx = _dlx_time.monotonic()


_DLX_LAST_SIG_CACHE = {"sig": None}
_ASYNC_TX = _AsyncCinemaTransmitter()


def dispatch_live_cinema_frame(
    lifx_hsbk: list | tuple,
    pri_hex: str,
    sec_hex: str,
    stk_hex: str,
    fade_ms: int = 450,
    force: bool = False,
    sync_wait: bool = False,
) -> dict:
    if sync_wait:
        h = int(lifx_hsbk[0]) if len(lifx_hsbk) > 0 else 204
        s = int(lifx_hsbk[1]) if len(lifx_hsbk) > 1 else 85
        b = int(lifx_hsbk[2]) if len(lifx_hsbk) > 2 else 18
        k = int(lifx_hsbk[3]) if len(lifx_hsbk) > 3 else 3500
        return _tx_hardware_sync(h, s, b, k, str(pri_hex), str(stk_hex), int(fade_ms))
    _ASYNC_TX.enqueue(lifx_hsbk, pri_hex, sec_hex, stk_hex, fade_ms=fade_ms, force=force)
    return {"queued": True}
# === END AETHER DIRECT LIVE DISPATCH v1.7.1 ===
