"""
Transports: how the Windows app talks to the phone-as-reader bridge.

Same JSON-lines command protocol on every transport (see simulator.py / PROTOCOL.md):

  USB   : phone runs a local TCP server (127.0.0.1:8765).
          PC:  adb reverse tcp:8765 tcp:8765   then TCP to 127.0.0.1:8765.
          (No driver install beyond platform-tools; works on all Windows PCs.)
          Alternative: USB-serial/OTG appears as a COM port -> SerialTransport.
  BT SPP: phone RFCOMM server; Windows pairs it -> virtual COM port -> SerialTransport.
  BT LE : GATT service (UUIDs in docs/PROTOCOL.md) via `bleak`. Fragmentation required
          (20-512B notifications) - implemented as JSON-lines over the data characteristic.
  Wi-Fi : same TCP server reachable on LAN (lab use only, phone on trusted network).

The phone firmware side is in /android-companion (Kotlin). It uses Android NFC
Reader Mode + IsoDep/NfcA/NfcV/NfcF/Mifare APIs - i.e. exactly what a phone NFC
chipset exposes. Chips that withhold raw Classic/14443B primitives will report
that honestly in GET_DEVICE_INFO; the PC app surfaces it instead of pretending.
"""
from __future__ import annotations

import json
import shutil
import socket
import subprocess
import threading

ADB_PORT = 18765

BLE_SERVICE_UUID = "6E400001-B5A3-F393-E0A9-E50E24DCCA9E"
BLE_CMD_UUID = "6E400002-B5A3-F393-E0A9-E50E24DCCA9E"   # PC -> phone (write)
BLE_RSP_UUID = "6E400003-B5A3-F393-E0A9-E50E24DCCA9E"   # phone -> PC (notify)


# ---------------------------------------------------------------- TCP (USB via ADB / LAN)
class TcpTransport:
    kind = "tcp-usb-adb"
    name = "USB via ADB (TCP tunnel)"

    def __init__(self, host: str = "127.0.0.1", port: int = ADB_PORT, timeout: float = 15.0):
        self.host, self.port, self.timeout = host, port, timeout
        self.sock: socket.socket | None = None
        self._buf = b""
        self._lock = threading.Lock()

    def connect(self, retries: int = 1, delay: float = 1.0, on_attempt=None) -> dict:
        """Connect (+PING). With retries>1, keeps trying — the phone companion often
        needs a few seconds after the user taps 'Start USB bridge'."""
        import time as _time
        last_exc: Exception | None = None
        for attempt in range(1, max(1, retries) + 1):
            try:
                self.disconnect()
                self.sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
                self.sock.settimeout(self.timeout)
                return self.send({"op": "PING"})
            except Exception as e:  # refused/timeout while the phone app starts — retry friendly
                last_exc = e
                if on_attempt:
                    on_attempt(attempt, e)
                if attempt < retries:
                    _time.sleep(delay)
        assert last_exc is not None
        raise last_exc

    def disconnect(self) -> None:
        try:
            if self.sock:
                self.sock.close()
        finally:
            self.sock = None

    def send(self, cmd: dict) -> dict:
        if not self.sock:
            raise ConnectionError("TCP not connected. Start the phone app, enable USB debugging, "
                                  "run: adb reverse tcp:8765 tcp:8765")
        with self._lock:
            self.sock.sendall((json.dumps(cmd) + "\n").encode())
            while b"\n" not in self._buf:
                chunk = self.sock.recv(65536)
                if not chunk:
                    raise ConnectionError("Phone bridge closed the connection.")
                self._buf += chunk
            line, self._buf = self._buf.split(b"\n", 1)
            return json.loads(line.decode())


# ---------------------------------------------------------------- Serial (USB-OTG / BT SPP COM)
class SerialTransport:
    kind = "serial-btspp-usb"
    name = "Bluetooth SPP / USB Serial (COM port)"

    def __init__(self, port: str, baud: int = 115200, timeout: float = 15.0):
        self.port_name, self.baud, self.timeout = port, baud, timeout
        self.ser = None
        self._lock = threading.Lock()

    def connect(self) -> dict:
        try:
            import serial  # pyserial
        except ImportError as e:
            raise RuntimeError("pyserial not installed: pip install pyserial") from e
        self.disconnect()
        self.ser = serial.Serial(self.port_name, self.baud, timeout=self.timeout)
        return self.send({"op": "PING"})

    def disconnect(self) -> None:
        try:
            if self.ser:
                self.ser.close()
        finally:
            self.ser = None

    def send(self, cmd: dict) -> dict:
        if not self.ser:
            raise ConnectionError("Serial port not open.")
        with self._lock:
            self.ser.write((json.dumps(cmd) + "\n").encode())
            line = self.ser.readline()
            if not line:
                raise ConnectionError("No response from phone bridge on serial port (timeout).")
            return json.loads(line.decode())


# ---------------------------------------------------------------- BLE (bleak)
class BleTransport:
    kind = "ble"
    name = "Bluetooth LE (GATT)"

    def __init__(self, address: str, timeout: float = 15.0):
        self.address = address
        self.timeout = timeout
        self._client = None
        self._rsp_buf = b""
        self._event = None
        self._last = None

    def _on_notify(self, _char, data: bytearray) -> None:
        self._rsp_buf += bytes(data)
        while b"\n" in self._rsp_buf:
            line, self._rsp_buf = self._rsp_buf.split(b"\n", 1)
            self._last = json.loads(line.decode())
            if self._event:
                self._event.set()

    def connect(self) -> dict:
        try:
            import bleak  # noqa: F401
        except ImportError as e:
            raise RuntimeError("bleak not installed: pip install bleak") from e
        import asyncio
        from bleak import BleakClient

        async def _connect():
            self._client = BleakClient(self.address, timeout=self.timeout)
            await self._client.connect()
            await self._client.start_notify(BLE_RSP_UUID, self._on_notify)

        asyncio.run(_connect())
        return self.send({"op": "PING"})

    def disconnect(self) -> None:
        self._client = None

    def send(self, cmd: dict) -> dict:
        if not self._client:
            raise ConnectionError("BLE not connected. Scan/select the phone in the app first.")
        import asyncio
        from bleak import BleakClient  # noqa: F401

        async def _send():
            self._event = asyncio.Event()
            payload = (json.dumps(cmd) + "\n").encode()
            # bleak handles MTU; Android companion reassembles by newline.
            await self._client.write_gatt_char(BLE_CMD_UUID, payload, response=False)
            await asyncio.wait_for(self._event.wait(), timeout=self.timeout)
            return self._last

        return asyncio.run(_send())


# ---------------------------------------------------------------- helpers
def find_adb() -> str | None:
    """adb on PATH, in the project's tools\\platform-tools (installer download), or
    in %LOCALAPPDATA%\\NFCNexusLab\\platform-tools. The installer puts it in tools/,
    which is NOT automatically on the PATH of an already-open terminal — search it."""
    import os as _os
    found = shutil.which("adb")
    if found:
        return found
    here = _os.path.dirname(_os.path.abspath(__file__))
    candidates = [
        _os.path.join(here, "..", "..", "tools", "platform-tools", "adb.exe"),
        _os.path.join(here, "..", "..", "tools", "platform-tools", "adb"),
        _os.path.join(_os.environ.get("LOCALAPPDATA", ""), "NFCNexusLab", "platform-tools", "adb.exe"),
        _os.path.join(_os.environ.get("LOCALAPPDATA", ""), "NFCNexusLab", "platform-tools", "adb"),
    ]
    for c in candidates:
        if c and _os.path.isfile(c):
            return _os.path.abspath(c)
    return None


def adb_reverse_setup(adb_path: str | None = None, serial_device: str | None = None) -> str:
    adb = adb_path or find_adb()
    if not adb:
        return ("adb not found on this PC. In the GUI use 'Download USB tools now', "
                "re-run install.ps1, or install Android platform-tools manually.")
    args = [adb]
    if serial_device:
        args += ["-s", serial_device]
    # The phone bridge listens on the device; the PC must LISTEN and forward INTO
    # the phone (adb forward). 'adb reverse' does the opposite and would collide
    # with the companion's own listener on the device.
    args += ["forward", f"tcp:{ADB_PORT}", f"tcp:{ADB_PORT}"]
    out = subprocess.run(args, capture_output=True, text=True, timeout=20)
    if out.returncode != 0:
        return f"adb forward failed: {out.stderr.strip() or out.stdout.strip()}"
    return f"adb forward OK (PC 127.0.0.1:{ADB_PORT} -> phone {ADB_PORT}). Now press Connect (USB)."


def list_serial_ports() -> list[str]:
    try:
        from serial.tools import list_ports
        return [p.device for p in list_ports.comports()]
    except Exception:
        return []
