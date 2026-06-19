# test_ble.py - BLE connection test for Pico 2 W (Pimoroni MicroPython)
# Advertises as 'PicoMatrix' and prints connection events.

import time
import machine
import bluetooth
from micropython import const

_IRQ_CENTRAL_CONNECT    = const(1)
_IRQ_CENTRAL_DISCONNECT = const(2)
_IRQ_GATTS_WRITE        = const(3)

# User Data service (0x181C) - simple, standard, connectable
_SVC_UUID      = bluetooth.UUID(0x181C)
_CHAR_RX_UUID  = bluetooth.UUID(0x2A56)  # Writeable
_CHAR_TX_UUID  = bluetooth.UUID(0x2A57)  # Readable / Notifiable

_FLAG_READ   = bluetooth.FLAG_READ
_FLAG_WRITE  = bluetooth.FLAG_WRITE
_FLAG_NOTIFY = bluetooth.FLAG_NOTIFY

ble = None
conn_handle = None
rx_handle = None
tx_handle = None
rx_buffer = bytearray(64)

def bt_irq(event, data):
    global conn_handle
    if event == _IRQ_CENTRAL_CONNECT:
        conn_handle, _, _ = data
        print(f"[BLE] Connected! handle={conn_handle}")
        machine.Pin("LED", machine.Pin.OUT).on()
    elif event == _IRQ_CENTRAL_DISCONNECT:
        conn_handle, _, _ = data
        print(f"[BLE] Disconnected. handle={conn_handle}")
        conn_handle = None
        machine.Pin("LED", machine.Pin.OUT).off()
        _start_advertising()
    elif event == _IRQ_GATTS_WRITE:
        conn_handle, attr_handle = data
        if attr_handle == rx_handle:
            n = ble.gatts_read(rx_handle, rx_buffer)
            msg = bytes(rx_buffer[:n]).decode("utf-8", "ignore")
            print(f"[BLE] Received: {msg}")

def _start_advertising():
    name = b"PicoMatrix"
    adv = bytearray(b'\x02\x01\x06')  # Flags
    adv += bytearray([len(name) + 1, 0x09]) + name
    ble.gap_advertise(100_000, adv)

print("=== BLE Connectable Test ===")

ble = bluetooth.BLE()
ble.active(True)
ble.irq(bt_irq)
print("BLE active & IRQ set")

# Register GATT service
print("Registering GATT service...")
try:
    handles = ble.gatts_register_services((
        (_SVC_UUID, (
            (_CHAR_RX_UUID, _FLAG_WRITE),
            (_CHAR_TX_UUID, _FLAG_READ | _FLAG_NOTIFY),
        )),
    ))
    print(f"  Handles: {handles}")
    _, rx_handle, tx_handle = handles
    print(f"  RX={rx_handle}, TX={tx_handle}")
except Exception as e:
    print(f"  FAILED: {e}")
    rx_handle = 0
    tx_handle = 0
    print("  Continuing in advertise-only mode...")

_start_advertising()
print("Advertising as 'PicoMatrix'...")
print()
print("Scan with nRF Connect or LightBlue app. Connect to 'PicoMatrix'.")
print("Press Ctrl+C to stop.")
print()

try:
    while True:
        time.sleep(1)
        if conn_handle is not None:
            machine.Pin("LED", machine.Pin.OUT).toggle()
except KeyboardInterrupt:
    print("\nStopping...")
    if conn_handle is not None:
        ble.gap_disconnect(conn_handle)
    ble.active(False)
    print("Done.")
