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
_CHAR_STATUS_UUID = bluetooth.UUID("6E400004-B5A3-F393-E0A9-E50E24DCCA9E")  # Read/Notify: Pico state JSON

_FLAG_READ   = bluetooth.FLAG_READ
_FLAG_WRITE  = bluetooth.FLAG_WRITE
_FLAG_NOTIFY = bluetooth.FLAG_NOTIFY

class BLEConfig:
    def __init__(self, on_wait=None):
        """on_wait: optional callback invoked during long blocking waits
        (radio reset, activation retries) so the caller can feed a watchdog."""
        self._on_wait = on_wait
        print("[BLE] Creating BLE instance...")
        self._ble = bluetooth.BLE()
        self._conn_handle = None
        self._config_handle = None
        self._save_handle = None
        self._status_handle = None
        self._on_config_changed = None
        self._on_save = None
        # Deferred work: ("config", json_str) or ("save", None)
        # Capped to prevent unbounded memory growth if central writes faster
        # than the main loop can process (e.g. slider dragging in the UI).
        self._pending = []
        self._pending_max = 8
        # Chunked write reassembly buffer — the HTML client may need to send
        # the config JSON in multiple BLE writes if it exceeds the MTU.
        # We accumulate chunks here until we have a complete JSON object.
        self._config_buffer = ""
        self._config_buffer_ms = 0
        
        # Set IRQ handler BEFORE activating the radio — some CYW43 firmware
        # versions need the handler in place to process init events.
        print("[BLE] Setting IRQ handler...")
        self._ble.irq(self._irq_handler)
        
        # CRITICAL: After a soft reboot (e.g. code upload), the CYW43 chip is
        # NOT fully reset. The BLE controller can be left in a partially-active
        # state from the previous run, causing active(True) to hang indefinitely.
        # Force a clean shutdown first, then wait for the firmware to settle.
        print("[BLE] Resetting BLE radio (clearing stale state from soft reboot)...")
        try:
            self._ble.active(False)
        except Exception:
            pass  # Ignore errors if it was never activated
        import time as _t
        _t.sleep_ms(500)
        if self._on_wait: self._on_wait()
        
        print("[BLE] Waiting for CYW43 firmware to settle (2s)...")
        # Sleep in 500ms slices, feeding the watchdog between slices
        for _ in range(4):
            _t.sleep_ms(500)
            if self._on_wait: self._on_wait()
        
        # Retry loop — active(True) can occasionally fail on first attempt
        for _attempt in range(3):
            print(f"[BLE] Activating BLE radio (attempt {_attempt + 1}/3)...")
            try:
                self._ble.active(True)
                if self._ble.active():
                    print("[BLE] BLE radio active")
                    break
            except Exception as e:
                print(f"[BLE] Activation attempt {_attempt + 1} failed: {e}")
            _t.sleep_ms(1000)
            if self._on_wait: self._on_wait()
        else:
            raise RuntimeError("BLE radio failed to activate after 3 attempts")
        
        # Request a larger MTU so config JSON writes aren't truncated.
        # Default ATT MTU is 23 bytes (~20 usable) — far too small for our JSON.
        # 512 bytes is plenty for the full config with multiple Wi-Fi networks.
        try:
            self._ble.config(mtu=512)
            print(f"[BLE] MTU set to {self._ble.config('mtu')}")
        except Exception as e:
            print(f"[BLE] Could not set MTU (using default): {e}")
        
        # Register GATT service
        print("[BLE] Registering GATT services...")
        handles = self._ble.gatts_register_services((
            (_SVC_UUID, (
                (_CHAR_CONFIG_UUID, _FLAG_READ | _FLAG_WRITE),
                (_CHAR_SAVE_UUID, _FLAG_WRITE),
                (_CHAR_STATUS_UUID, _FLAG_READ | _FLAG_NOTIFY),
            )),
        ))
        print(f"[BLE] GATT handles: {handles}")
        inner = handles[0]
        self._config_handle = inner[0]
        self._save_handle = inner[1]
        self._status_handle = inner[2]
        # Initialize status to empty
        self._ble.gatts_write(self._status_handle, b'{}')
        print(f"[BLE] Config service registered (config={self._config_handle}, save={self._save_handle}, status={self._status_handle})")
    
    def set_callbacks(self, on_config_changed=None, on_save=None):
        """Set callbacks: on_config_changed(new_json_str), on_save()"""
        self._on_config_changed = on_config_changed
        self._on_save = on_save
    
    def set_config_json(self, json_str):
        """Update the readable config value (called after local changes)."""
        try:
            self._ble.gatts_write(self._config_handle, json_str.encode())
        except Exception:
            pass
        if self._conn_handle is not None:
            try:
                self._ble.gatts_notify(self._conn_handle, self._config_handle, json_str.encode())
            except Exception:
                pass

    def set_status(self, status_json):
        """Update the Pico state characteristic (e.g. WiFi connecting, running, etc.)."""
        try:
            self._ble.gatts_write(self._status_handle, status_json.encode())
        except Exception:
            pass
        if self._conn_handle is not None:
            try:
                self._ble.gatts_notify(self._conn_handle, self._status_handle, status_json.encode())
            except Exception:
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
                chunk = val.decode("utf-8").strip()
                
                # Chunked write protocol: if the chunk doesn't end with '}',
                # it's a partial write — accumulate in the buffer.
                # The HTML client sends the full JSON split across multiple writes.
                import time as _bt
                now = _bt.ticks_ms()
                
                # If buffer is stale (>5s since last chunk), start fresh
                if self._config_buffer and _bt.ticks_diff(now, self._config_buffer_ms) > 5000:
                    print(f"[BLE] Stale config buffer ({len(self._config_buffer)} chars), starting fresh")
                    self._config_buffer = ""
                
                self._config_buffer += chunk
                self._config_buffer_ms = now
                
                # Check if we have a complete JSON object
                if self._config_buffer and self._config_buffer[-1] == '}':
                    json_str = self._config_buffer
                    self._config_buffer = ""
                    # Defer: don't call callback from IRQ context!
                    if len(self._pending) >= self._pending_max:
                        self._pending.pop(0)
                        print("[BLE] Pending queue full, dropped oldest entry")
                    self._pending.append(("config", json_str))
                    print(f"[BLE] Config complete ({len(json_str)} chars): {json_str[:60]}...")
                else:
                    print(f"[BLE] Config chunk ({len(chunk)} chars, buffer now {len(self._config_buffer)}), waiting for more...")
            elif attr_handle == self._save_handle:
                self._pending.append(("save", None))
                print("[BLE] Save queued")
    
    def update(self):
        """Call periodically from main loop. Processes deferred BLE work.
        Drains the entire pending queue each call to prevent buildup when
        the central writes rapidly (e.g. slider dragging)."""
        if not self._pending:
            return
        # Process all pending items — each callback is fast (no I/O)
        while self._pending:
            kind, arg = self._pending.pop(0)
            if kind == "config" and self._on_config_changed:
                self._on_config_changed(arg)
            elif kind == "save" and self._on_save:
                self._on_save()
    
    def _start_advertising(self):
        name = b"PicoSpotify"
        adv = bytearray(b'\x02\x01\x06')  # Flags
        adv += bytearray([len(name) + 1, 0x09]) + name
        print("[BLE] Setting up advertising data...")
        self._ble.gap_advertise(100_000, adv)
        print("[BLE] Advertising started")
    
    def start(self):
        print("[BLE] start() called, beginning advertising...")
        self._start_advertising()
        print("[BLE] Advertising as 'PicoSpotify'...")
    
    def stop(self):
        if self._conn_handle is not None:
            self._ble.gap_disconnect(self._conn_handle)
        self._ble.active(False)
