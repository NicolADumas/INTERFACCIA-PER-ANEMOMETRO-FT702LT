"""Serial COM port discovery and metadata helper."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from serial.tools import list_ports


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
    def is_likely_arduino(self) -> bool:
        text = f"{self.description} {self.manufacturer or ''}".lower()
        return any(k in text for k in ("arduino", "ch340", "cp210", "ftdi", "usb-serial"))


class PortManager:
    """Enumerates available serial ports on Windows and Linux."""

    @staticmethod
    def list_available_ports() -> list[SerialPortInfo]:
        ports: list[SerialPortInfo] = []
        for p in list_ports.comports():
            ports.append(
                SerialPortInfo(
                    device=p.device,
                    description=p.description or "",
                    hwid=p.hwid or "",
                    manufacturer=getattr(p, "manufacturer", None),
                    vid=getattr(p, "vid", None),
                    pid=getattr(p, "pid", None),
                )
            )
        # Sort likely Arduino boards first, then alphabetically by device name
        ports.sort(key=lambda info: (not info.is_likely_arduino, info.device))
        return ports

    @staticmethod
    def port_exists(device: str) -> bool:
        target = device.strip().upper()
        return any(p.device.upper() == target for p in list_ports.comports())
