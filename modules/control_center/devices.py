"""List serial endpoints, microphone inputs and known Windows Bluetooth devices."""
import ctypes as ct
from ctypes import wintypes as wt
import sys

import sounddevice
from serial.tools import list_ports


def bluetooth_devices():
    # Windows Bluetooth flags: paired vs connected
    class Search(ct.Structure):
        _fields_ = [("size", wt.DWORD), ("authenticated", wt.BOOL),
                    ("remembered", wt.BOOL), ("unknown", wt.BOOL),
                    ("connected", wt.BOOL), ("inquiry", wt.BOOL),
                    ("timeout", wt.BYTE), ("radio", wt.HANDLE)]

    # Match Windows field order and sizes, including the name buffer.
    class Device(ct.Structure):
        _fields_ = [("size", wt.DWORD), ("address", ct.c_uint64),
                    ("device_class", wt.DWORD), ("connected", wt.BOOL),
                    ("remembered", wt.BOOL), ("authenticated", wt.BOOL),
                    ("last_seen", wt.WORD * 8), ("last_used", wt.WORD * 8),
                    ("name", wt.WCHAR * 248)]

    api = ct.WinDLL("bthprops.cpl", use_last_error=True)
    api.BluetoothFindFirstDevice.restype = wt.HANDLE
    api.BluetoothFindNextDevice.argtypes = [wt.HANDLE, ct.POINTER(Device)]
    api.BluetoothFindDeviceClose.argtypes = [wt.HANDLE]
    search = Search(ct.sizeof(Search), True, True, False, True, False, 0, None)
    # print(search.connected, search.remembered)
    device = Device(size=ct.sizeof(Device))
    # print(search.size, device.size)
    handle = api.BluetoothFindFirstDevice(ct.byref(search), ct.byref(device))
    devices = []
    # print(handle, bool(handle))
    if handle:
        try:
            while True:
                # Address -> 12 hex digits. Keep leading zeros for COM lookup.
                devices.append(dict(name=device.name, address=f"{device.address:012X}",
                                    connected=bool(device.connected)))
                # print(device.name, bool(device.connected))
                if not api.BluetoothFindNextDevice(handle, ct.byref(device)):
                    break
        finally:
            api.BluetoothFindDeviceClose(handle)
    return devices


def discover():
    warnings = []
    ports = [{"id": p.device, "name": p.description, "hardware": p.hwid}
             for p in list_ports.comports()]
    # print(len(ports), ports)
    try:
        hosts = sounddevice.query_hostapis()
        inputs = [{"id": i, "name": f"{d['name']} ({hosts[d['hostapi']]['name']}, {d['max_input_channels']} ch, ID {i})"} for i, d in enumerate(sounddevice.query_devices())
                  if d["max_input_channels"] >= 5]
        # print(len(inputs), inputs)
    except sounddevice.PortAudioError as error:
        inputs = []
        warnings.append(str(error))
    bluetooth = []
    if sys.platform == "win32":
        try:
            bluetooth = bluetooth_devices()
            # print(len(bluetooth), len(ports))
        except OSError as error:
            warnings.append(str(error))
            # Quick port list
            # for port in ports:
            #     print(port['id'], port['name'])
    # Find Bluetooth address inside COM hardware ID.
    for device in bluetooth:
        device["ports"] = [p["id"] for p in ports if device["address"] in p["hardware"].upper()]
        # print(device["name"], device["ports"])
    # print(len(ports), len(inputs), len(bluetooth))
    return dict(ports=ports, inputs=inputs, bluetooth=bluetooth, warnings=warnings)
