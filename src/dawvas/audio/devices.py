"""Output device lookup. Devices are remembered by name: PortAudio indexes change."""

from __future__ import annotations

import sys
from dataclasses import dataclass

import sounddevice as sd

PREFERRED_HOSTAPI = "Windows WASAPI" if sys.platform == "win32" else None


@dataclass(frozen=True, slots=True)
class OutputDevice:
    index: int
    name: str
    hostapi: str


def hostapi_names() -> list[str]:
    return [h["name"] for h in sd.query_hostapis()]


def default_hostapi() -> str:
    names = hostapi_names()
    if PREFERRED_HOSTAPI in names:
        return PREFERRED_HOSTAPI
    return sd.query_hostapis(sd.default.hostapi)["name"]


def output_devices(hostapi: str) -> list[OutputDevice]:
    """Output-capable devices of one host API, its default device first."""
    for h in sd.query_hostapis():
        if h["name"] != hostapi:
            continue
        devices = [
            OutputDevice(i, sd.query_devices(i)["name"], hostapi)
            for i in h["devices"]
            if sd.query_devices(i)["max_output_channels"] > 0
        ]
        devices.sort(key=lambda d: d.index != h["default_output_device"])
        return devices
    return []


def find_output(hostapi: str | None, name: str | None) -> OutputDevice | None:
    """The saved device if it still exists, else the default output of the host API."""
    devices = output_devices(hostapi or default_hostapi())
    if not devices and hostapi:
        devices = output_devices(default_hostapi())
    for device in devices:
        if device.name == name:
            return device
    return devices[0] if devices else None
