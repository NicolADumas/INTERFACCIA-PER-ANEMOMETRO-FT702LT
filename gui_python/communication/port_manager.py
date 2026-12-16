"""Serial COM port discovery and metadata helper (PySerial + Windows Registry fallback)."""

from __future__ import annotations

from dataclasses import dataclass
import re
import sys
from typing import Optional

from serial.tools import list_ports

try:
    import winreg  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - non-Windows
    winreg = None  # type: ignore[assignment]


_COM_REGEX = re.compile(r"\b(COM\d+)\b", re.IGNORECASE)


def normalize_port_name(raw: str) -> str:
    """Extract a clean serial device name (e.g. 'COM4' from 'USB Serial Port (COM4)' or 'com4')."""
    text = (raw or "").strip()
    if not text:
        return ""
    match = _COM_REGEX.search(text)
    if match:
        return match.group(1).upper()
    if text.startswith("/dev/"):
        return text.split()[0]
    return ""


def _list_windows_registry_ports() -> list[tuple[str, str]]:
    """Read active COM port mappings from HKLM\\HARDWARE\\DEVICEMAP\\SERIALCOMM on Windows."""
    if not sys.platform.startswith("win") or winreg is None:
        return []
    found: list[tuple[str, str]] = []
    try:
        key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DEVICEMAP\SERIALCOMM")
    except OSError:
        return found
    try:
        idx = 0
        while True:
            try:
                dev_key, com_name, _val_type = winreg.EnumValue(key, idx)
                idx += 1
                norm = normalize_port_name(str(com_name))
                if norm:
                    found.append((norm, str(dev_key)))
            except OSError:
                break
    finally:
        try:
            winreg.CloseKey(key)
        except OSError:
            pass
    return found


@dataclass(frozen=True)
class SerialPortInfo:
    device: str
    description: str
    hwid: str
    manufacturer: Optional[str] = None
    vid: Optional[int] = None
    pid: Optional[int] = None

    @property
    def display_label(self) -> str:
        desc = self.description or "Porta seriale"
        if self.device in desc:
            return desc
        return f"{self.device} — {desc}"

    @property
    def is_likely_usb_rs485(self) -> bool:
        text = f"{self.description} {self.manufacturer or ''} {self.hwid}".lower()
        return any(
            k in text
            for k in (
                "ftdi",
                "dsd",
                "rs485",
                "usb serial",
                "usb-serial",
                "vcp",
                "ch340",
                "cp210",
                "silicon labs",
                "prolific",
                "pl2303",
            )
        )


class PortManager:
    """Enumerates available serial ports on Windows and Linux with Registry fallback."""

    @staticmethod
    def list_available_ports() -> list[SerialPortInfo]:
        by_device: dict[str, SerialPortInfo] = {}

        try:
            raw_ports = list_ports.comports()
        except Exception:
            raw_ports = []

        for p in raw_ports:
            dev = str(p.device).strip()
            if not dev:
                continue
            by_device[dev.upper()] = SerialPortInfo(
                device=dev,
                description=p.description or "",
                hwid=p.hwid or "",
                manufacturer=getattr(p, "manufacturer", None),
                vid=getattr(p, "vid", None),
                pid=getattr(p, "pid", None),
            )

        # Windows Registry fallback (catches VCP / virtual / newly attached COM ports missed by SetupAPI)
        for com_name, reg_dev in _list_windows_registry_ports():
            if com_name not in by_device:
                desc = f"Porta Seriale Windows ({com_name})"
                if "VCP" in reg_dev.upper():
                    desc = f"USB Serial Port FTDI/VCP ({com_name})"
                by_device[com_name] = SerialPortInfo(
                    device=com_name,
                    description=desc,
                    hwid=reg_dev,
                    manufacturer="FTDI/VCP" if "VCP" in reg_dev.upper() else None,
                )

        ports = list(by_device.values())
        # Sort likely USB-RS485/FTDI/Serial adapters first, then naturally by COM number / device name
        def _sort_key(info: SerialPortInfo) -> tuple[bool, int, str]:
            m = re.match(r"^COM(\d+)$", info.device, re.IGNORECASE)
            num = int(m.group(1)) if m else 9999
            return (not info.is_likely_usb_rs485, num, info.device)

        ports.sort(key=_sort_key)
        return ports

    @staticmethod
    def port_exists(device: str) -> bool:
        target = normalize_port_name(device) or device.strip().upper()
        if not target:
            return False
        for p in PortManager.list_available_ports():
            if p.device.upper() == target:
                return True
        return False
