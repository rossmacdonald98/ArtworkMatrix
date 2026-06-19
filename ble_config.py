# ble_config.py - BLE Config Service for Pico 2 W
# Exposes config values as BLE characteristics for Web Bluetooth access.

import bluetooth
from micropython import const
import json

_IRQ_CENTRAL_CONNECT    = const(1)
_IRQ_CENTRAL_DISCONNECT = const(2)
_IRQ_GATTS_WRITE        = const(3)

# Custom 128-bit UUID for our config service
_SVC_UUID = bluetooth.UUID("6E400001-B5A3-F393-E0A9-E50E24DCCA9E")

# Config characteristic UUIDs (one per config item)
# We use a single writable JSON characteristic for simplicity
_CHAR_CONFIG_UUID = bluetooth.UUID("6E400002-B5A3-F393-E0A9-E50E24DCCA9E")  # Read/Write JSON
_CHAR_SAVE_UUID   = bluetooth.UUID("6E400003-B5A3-F393-E0A9-E50E24DCCA9E")  # Write 'save' to persist

_FLAG_READ   = bluetooth.FLAG_READ
_FLAG_WRITE  = bluetooth.FLAG_WRITE

class BLEConfig:
    def __init__(self):
        self._ble = bluetooth.BLE()
        self._ble.active(True)
        self._ble.irq(self._irq_handler)
        self._conn_handle = None
        self._config_handle = None
        self._save_handle = None
        self._on_config_changed = None
        self._on_save = None
        # Deferred work: ("config", json_str) or ("save", None)
        self._pending = []
        
        # Register GATT service
        handles = self._ble.gatts_register_services((
            (_SVC_UUID, (
                (_CHAR_CONFIG_UUID, _FLAG_READ | _FLAG_WRITE),
                (_CHAR_SAVE_UUID, _FLAG_WRITE),
            )),
        ))
        print(f"[BLE] GATT handles: {handles}")
        inner = handles[0]
        self._config_handle = inner[0]
        self._save_handle = inner[1]
        print(f"[BLE] Config service registered (config={self._config_handle}, save={self._save_handle})")
    
    def set_callbacks(self, on_config_changed=None, on_save=None):
        """Set callbacks: on_config_changed(new_json_str), on_save()"""
        self._on_config_changed = on_config_changed
        self._on_save = on_save
    
    def set_config_json(self, json_str):
        """Update the readable config value (called after local changes)."""
        try:
            self._ble.gatts_write(self._config_handle, json_str.encode())
        except:
            pass
        if self._conn_handle is not None:
            try:
                self._ble.gatts_notify(self._conn_handle, self._config_handle, json_str.encode())
            except:
                pass
    
    def _irq_handler(self, event, data):
        if event == _IRQ_CENTRAL_CONNECT:
            self._conn_handle, _, _ = data
            print(f"[BLE] Config client connected")
        elif event == _IRQ_CENTRAL_DISCONNECT:
            self._conn_handle, _, _ = data
            print(f"[BLE] Config client disconnected")
            self._conn_handle = None
            self._start_advertising()
        elif event == _IRQ_GATTS_WRITE:
            conn_handle, attr_handle = data
            if attr_handle == self._config_handle:
                val = self._ble.gatts_read(self._config_handle)
                json_str = val.decode("utf-8").strip()
                # Defer: don't call callback from IRQ context!
                self._pending.append(("config", json_str))
                print(f"[BLE] Config queued: {json_str[:60]}...")
            elif attr_handle == self._save_handle:
                self._pending.append(("save", None))
                print("[BLE] Save queued")
    
    def update(self):
        """Call periodically from main loop. Processes deferred BLE work."""
        if not self._pending:
            return
        # Process one item per call to avoid blocking the main loop for too long
        kind, arg = self._pending.pop(0)
        if kind == "config" and self._on_config_changed:
            self._on_config_changed(arg)
        elif kind == "save" and self._on_save:
            self._on_save()
    
    def _start_advertising(self):
        name = b"PicoSpotify"
        adv = bytearray(b'\x02\x01\x06')  # Flags
        adv += bytearray([len(name) + 1, 0x09]) + name
        self._ble.gap_advertise(100_000, adv)
    
    def start(self):
        self._start_advertising()
        print("[BLE] Advertising as 'PicoSpotify'...")
    
    def stop(self):
        if self._conn_handle is not None:
            self._ble.gap_disconnect(self._conn_handle)
        self._ble.active(False)
