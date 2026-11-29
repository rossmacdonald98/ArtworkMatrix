# ArtworkMatrix — Spotify Album Art Display for Pico 2 W

A MicroPython application for the **Raspberry Pi Pico 2 W (RP2350)** that drives a
64×64 HUB75 LED matrix to display live Spotify album artwork, a progress bar,
and an optional clock. Configuration is done wirelessly via a Web Bluetooth
interface — no USB re-flashing needed for settings changes.

---

## Table of Contents

1. [Hardware Requirements](#hardware-requirements)
2. [Software Requirements](#software-requirements)
3. [Project Structure](#project-structure)
4. [Architecture Overview](#architecture-overview)
5. [Boot Sequence](#boot-sequence)
6. [Main Loop](#main-loop)
7. [Dual-Core Rendering Pipeline](#dual-core-rendering-pipeline)
8. [Network & Spotify API](#network--spotify-api)
9. [BLE Configuration Service](#ble-configuration-service)
10. [Configuration Reference](#configuration-reference)
11. [Flashing & Setup](#flashing--setup)
12. [Debugging & Diagnostics](#debugging--diagnostics)
13. [Stability Mechanisms](#stability-mechanisms)
14. [Known Limitations](#known-limitations)

---

## Hardware Requirements

| Component | Details |
|-----------|---------|
| **MCU** | Raspberry Pi Pico 2 W (RP2350 + CYW43439 wireless) |
| **Display** | 64×64 HUB75 LED matrix (1/32 scan, 5 address lines A–E) |
| **Adapter** | Waveshare / Xicoolee Pico-to-HUB75 adapter board (or equivalent) |
| **Power** | 5V supply rated for matrix current (2–3A for full white at 64×64) |

### Pin Mapping

The default pin mapping is defined in `config.py` and matches the
Waveshare/Xicoolee adapter boards. See `hub75_pin_mapping.md` for the full
reference table.

| Signal | GPIO | Signal | GPIO |
|--------|------|--------|------|
| R1 | 2 | R2 | 5 |
| G1 | 3 | G2 | 8 |
| B1 | 4 | B2 | 9 |
| A | 10 | CLK | 11 |
| B | 16 | LAT | 12 |
| C | 18 | OE | 13 |
| D | 20 | | |
| E | 22 | | |

> **⚠ RP2350 Note:** The SIO GPIO register offsets are different from the
> RP2040. `GPIO_OUT_SET = 0x18`, `GPIO_OUT_CLR = 0x20`. These are hardcoded
> in `matrix_ui.py`'s viper display loop. See `/memories/rp2350_sio_registers.md`.

---

## Software Requirements

- **MicroPython**: Pimoroni's RP2350 build (includes `picographics` and `jpegdec`)
- **Python packages**: `urequests`, `ntptime` (built into the firmware)
- **PC-side** (for optional legacy splash conversion only): Python 3 + Pillow (`pip install Pillow`)

---

## Project Structure

```
ArtworkMatrix/
├── main.py              # Main boot, setup loop, and event loop
├── matrix_ui.py         # HUB75 driver: dual-core BCM rendering, gamma, transitions
├── spotify_client.py    # Wi-Fi, NTP, Spotify OAuth, track info, album art download
├── config.py            # Static configuration defaults (overridden by config.json)
├── ble_config.py        # BLE GATT server for wireless configuration
├── config.html          # Web Bluetooth UI (open in Chrome/Edge on phone/laptop)
├── index.html           # GitHub Pages landing page (redirects to config.html)
├── font3x5.py           # Compact 3×5 bitmap font for clock/overlay text
├── idle_art.py          # Palette-driven animated RGB565 gradient idle artwork
├── splash_data.py       # Generated Spotify logo boot splash (64×64 RGB565)
├── convert_splash.py    # PC-side script: converts spotify_logo.jpg to splash_data.py
├── spotify_logo.jpg     # Source image for the boot splash
├── qr_data.py           # Auto-generated 64×64 RGB565 QR code (8 KB bytearray)
├── convert_qr.py        # PC-side script: converts config_qr.png to qr_data.py
├── config_qr.png        # Source QR code image (points to GitHub Pages config URL)
├── test_display.py      # HUB75 diagnostic patterns (solid colors, gradients, text)
├── test_ble.py          # Standalone BLE connectivity test
├── test_qr.py           # Standalone QR code display test
└── hub75_pin_mapping.md # Hardware wiring reference
```

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────┐
│                      Core 0 (main.py)                   │
│                                                         │
│  ┌──────────┐  ┌──────────────┐  ┌───────────────────┐  │
│  │ BLE IRQ  │→ │ _pending[]   │→ │ ble_cfg.update()  │  │
│  │ handler  │  │ (deferred)   │  │ (main loop polls) │  │
│  └──────────┘  └──────────────┘  └───────────────────┘  │
│                                                         │
│  ┌──────────────────────────────────────────────────┐   │
│  │  Spotify Poll (configurable, default 10s):       │   │
│  │  1. Refresh token (every 50 min)                 │   │
│  │  2. GET /v1/me/player/currently-playing          │   │
│  │  3. Download album art (if changed)              │   │
│  │  4. JPEG decode → graphics canvas                │   │
│  │  5. transition_slide() → clean_buffer            │   │
│  └──────────────────────────────────────────────────┘   │
│                                                         │
│  ┌──────────────────────────────────────────────────┐   │
│  │  Per-frame (every loop iteration):               │   │
│  │  - restore_clean_frame() (clears clock/progress) │   │
│  │  - Draw progress bar (interpolated locally)      │   │
│  │  - Draw clock overlay                            │   │
│  │  - update_display() → processed_buffer →         │   │
│  │    display_buffer (atomic bulk copy)             │   │
│  └──────────────────────────────────────────────────┘   │
│                                                         │
│  Watchdog: WDT fed every iteration (8s timeout)         │
└────────────────────┬────────────────────────────────────┘
                     │ display_buffer (8 KB, shared)
┌────────────────────▼────────────────────────────────────┐
│                   Core 1 (matrix_ui.py)                 │
│                                                         │
│  _update_display_viper_loop() — runs forever in machine │
│  code (micropython.viper):                              │
│                                                         │
│  5-Plane BCM (Binary Coded Modulation) for RGB565:      │
│  - Plane 0: weight 16 (MSB)                             │
│  - Plane 1: weight 8                                    │
│  - Plane 2: weight 4                                    │
│  - Plane 3: weight 2                                    │
│  - Plane 4: weight 1 (LSB)                              │
│                                                         │
│  For each plane × 32 rows:                              │
│    - Shift 64 pixels into R1/G1/B1 + R2/G2/B2           │
│    - Latch, set address lines (A–E), enable OE          │
│    - Hold for plane-weight × brightness_multiplier      │
│                                                         │
│  Direct SIO register access (no Pin() overhead):        │
│    sio_set = ptr32(0xd0000018)  # GPIO_OUT_SET          │
│    sio_clr = ptr32(0xd0000020)  # GPIO_OUT_CLR          │
└─────────────────────────────────────────────────────────┘
```

### Triple Buffering

Three 8 KB buffers prevent screen tearing and allow clean compositing:

| Buffer | Purpose | Written by | Read by |
|--------|---------|------------|---------|
| `display_buffer` | Live frame Core 1 reads | Core 0 (bulk copy) | Core 1 (viper loop) |
| `processed_buffer` | Gamma-corrected + rotated work buffer | Core 0 (`_process_frame_viper`) | Core 0 (copy to display_buffer) |
| `clean_buffer` | Saved "clean" artwork (no overlays) | Core 0 (`save_clean_frame`) | Core 0 (`restore_clean_frame`) |

The `PicoGraphics` canvas is a 4th logical buffer where JPEGs and overlays are
drawn. Each frame cycle is:

1. `restore_clean_frame()` — copy `clean_buffer` → canvas (clears old overlays)
2. Draw progress bar + clock onto canvas
3. `_process_frame_viper()` — gamma-correct + 90° CCW rotate → `processed_buffer`
4. `display_buffer[:] = processed_buffer` — atomic bulk copy (Core 1 sees a complete frame)

---

## Boot Sequence

```
main() starts
  │
  ├─ 1. load_persisted_config()
  │     └─ If /config.json exists, override config.py defaults
  │
  ├─ 2. HUB75Renderer() — starts Core 1 display thread immediately
  │     └─ Core 1 enters viper BCM loop (display is now live)
  │
   ├─ 3. draw_splash() — display the Spotify logo during boot/setup
   │     └─ update_display() + save_clean_frame()
   │     └─ Logo stays until artwork arrives or idle timeout expires
  │
  ├─ 4. BLEConfig() — start GATT server + advertising
  │     └─ "PicoSpotify" appears in BLE scans
  │
  ├─ 5. Setup Loop (blocks until Wi-Fi + NTP succeed):
  │     ├─ State "WIFI":  connect_wifi() cycles through WIFI_NETWORKS
  │     ├─ State "TIME":  sync_time() via raw UDP NTP
  │     └─ State "COMPLETE": exit setup loop
   │     └─ Logo stays static during setup; QR code stays static when shown
  │
   ├─ 6. machine.WDT(timeout=8000) — watchdog is already active during setup
  │
  └─ 7. Main Loop (infinite):
        └─ See "Main Loop" below
```

The onboard LED is **on during startup** and **off during normal operation**.

---

## Main Loop

The main loop runs at high frequency (no fixed sleep — only `time.sleep_ms(1)`
at the bottom). Each iteration:

### Every iteration:
1. **Feed watchdog** (`wdt.feed()`)
2. **GC** every 5 seconds (not every iteration to save CPU)
3. **Process BLE** — `ble_cfg.update()` drains the deferred work queue
4. **Debounced save** — if `_pending_save` is flagged and >3s since last save, write `config.json`

### Every `SPOTIFY_POLL_INTERVAL` seconds (default 10s; configurable 10–300s):
1. **Network diagnostics** — print status every 60s
2. **NTP re-sync** — attempt hourly if clock is wrong (year < 2024)
3. **Token refresh** — if `access_token` is None or >50 minutes old:
   - On success: update token + timestamp
   - On failure: set retry for 30 seconds (not 50 minutes)
4. **Skip poll** if `access_token` is still None
5. **Get track info** — streaming JSON parse (512-byte chunks)
6. **Download album art** if URL changed (max 60 KB, RAM-only)
7. **JPEG decode** → canvas
8. **transition_slide()** — slide animation from old to new artwork
   - Watchdog fed + BLE processed between each animation step
9. **Sample bottom brightness** for progress bar color contrast

### Every iteration (display update):
1. `restore_clean_frame()` — reset canvas to saved artwork
2. Draw progress bar (locally interpolated from `progress_ms` + elapsed time)
3. Draw clock overlay (if enabled)
4. `update_display()` — gamma-correct, rotate, atomic buffer flip
5. `time.sleep_ms(1)` — brief yield

### Idle timeout:
The Spotify logo stays visible through boot and Wi-Fi/NTP setup. If no playback
has been observed for `IDLE_TIMEOUT_MINUTES` (default 15), or playback stops
for that long, animated abstract gradient artwork replaces the logo or album
art. When playback resumes, the next poll triggers a fresh artwork download
and slide transition.

Lava lamp mode generates randomly sized and colored blobs below the screen;
they rise with randomized horizontal and vertical velocities, merge into
permanently mixed colors on contact, and are replaced after exiting the top.
Palette changes affect newly generated blobs; existing blobs retain their color.

### Error handling:
Any exception in the main loop is caught, logged, and the loop continues after
a 1-second sleep. The watchdog ensures a full reboot if the loop hangs entirely.

---

## Dual-Core Rendering Pipeline

### Core 0 (main.py)
- All I/O: Wi-Fi, BLE, Spotify API, JPEG decode
- Canvas compositing: artwork + progress bar + clock
- Gamma correction + 90° CCW rotation (`_process_frame_viper`)
- Atomic buffer flip (bulk copy to `display_buffer`)

### Core 1 (matrix_ui.py)
- Runs `_update_display_viper_loop()` forever in machine code
- 5-Plane BCM (Binary Coded Modulation) for RGB565:
  - Each color channel has 5 bit planes (weights 16, 8, 4, 2, 1)
  - R and B: 32 levels (5 bits), G: 64 levels (6 bits, but only 5 planes used)
- Direct SIO register access for maximum speed (no `Pin.value()` overhead)
- Reads `brightness_scale` each frame for live brightness control
- Exits when `running_flag[0]` is set to 1

### Gamma Correction
Three lookup tables (`gamma_r`, `gamma_g`, `gamma_b`) are pre-calculated from
`config.GAMMA` and `config.CONTRAST`. The `rebuild_gamma_luts()` method can be
called at runtime (e.g., from a BLE config update) to apply new gamma/contrast
without rebooting.

### 90° CCW Rotation
The physical matrix is rotated 90° relative to the logical pixel grid. The
rotation is applied during `_process_frame_viper()`:
```
src(x, y) → dst(y, W-1-x)
```
This means all drawing code (JPEG decode, text, progress bar) uses logical
coordinates and the rotation is handled transparently.

---

## Network & Spotify API

### Wi-Fi (`connect_wifi`)
- Cycles through `config.WIFI_NETWORKS` list on failure
- Fast-fail detection via CYW43 status codes (2=wrong password, 3=no AP, 4=fail)
- 5-second timeout per connection attempt
- Polled at most every 250ms to avoid overwhelming the CYW43 chip

### DNS Caching
- `_dns_cache` maps hostnames to (IP, timestamp) tuples
- Populated lazily on first API call per host
- TTL: 24 hours — expired entries are re-resolved
- Invalidated on connection failures (stale IP detection)
- All HTTPS requests include a `Host:` header to allow direct-IP connections

### NTP Time Sync (`sync_time`)
- Uses raw UDP sockets with hardcoded NTP server IPs (bypasses DNS entirely)
- Servers: `162.159.200.1`, `216.239.35.0`, `129.6.15.28`
- Non-blocking with `select.poll()` (10ms timeout, 100 retries = 1s total)
- Handles both MicroPython epoch conventions (2000 vs 1970)
- `maybe_resync_time()` retries hourly if the clock is wrong

### Spotify API
1. **Token refresh** (`get_access_token`):
   - POST to `accounts.spotify.com/api/token` with refresh token
   - Returns short-lived access token (valid ~60 min)
   - Checks HTTP status code (401 = expired refresh token, 429 = rate limited)

2. **Currently playing** (`get_current_track_info`):
   - GET `api.spotify.com/v1/me/player/currently-playing`
   - Streams response in 512-byte chunks (avoids loading full JSON into memory)
   - Extracts `progress_ms`, `duration_ms`, `is_playing`, and image URL
   - Picks the last (smallest) image URL from `i.scdn.co`

3. **Album art download** (`download_album_art`):
   - GET image from `i.scdn.co` via cached IP
   - Streams in 512-byte chunks, max 60 KB (prevents MemoryError)
   - Returns `bytes` object for `jpegdec.JPEG.open_RAM()`

### Getting Spotify Credentials
1. Go to https://developer.spotify.com/dashboard
2. Create an app, note the `CLIENT_ID` and `CLIENT_SECRET`
3. Follow the Authorization Code flow to get a `REFRESH_TOKEN`
4. Put all three in `config.py`

---

## BLE Configuration Service

### How It Works
The Pico 2 W advertises as **"PicoSpotify"** via BLE. A web page (`config.html`)
uses the Web Bluetooth API (Chrome/Edge) to connect and read/write configuration.

### GATT Service
- **Service UUID**: `6E400001-B5A3-F393-E0A9-E50E24DCCA9E`
- **Config Characteristic** (`6E400002...`): Read/Write JSON
- **Save Characteristic** (`6E400003...`): Write to trigger explicit save

### Flow
1. User opens `config.html` in Chrome/Edge, clicks "Connect via Bluetooth"
2. Browser connects to Pico, reads current config JSON
3. UI populates with current values (sliders, checkboxes, Wi-Fi list)
4. User edits values, clicks "Send to Pico"
5. Browser writes JSON to the Config characteristic
6. BLE IRQ handler queues the write (does NOT process in IRQ context)
7. Main loop calls `ble_cfg.update()` → drains queue → calls `ble_config_handler`
8. Handler applies config live (brightness, gamma, idle timeout) and flags a debounced save
9. Main loop writes `config.json` to flash (at most once per 3 seconds)

### Safety Mechanisms
- BLE work is deferred to the main loop (never processed in IRQ context)
- Pending queue is capped at 8 entries (oldest dropped if full)
- Flash writes are debounced (3-second cooldown)
- All config values are validated with type conversion (`float()`, `int()`, `bool()`)

---

## Configuration Reference

### config.py (defaults, overridden by /config.json)

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `WIFI_NETWORKS` | list of (SSID, password) | — | Wi-Fi networks to cycle through |
| `CLIENT_ID` | str | — | Spotify app client ID |
| `CLIENT_SECRET` | str | — | Spotify app client secret |
| `REFRESH_TOKEN` | str | — | Spotify OAuth refresh token |
| `SPOTIFY_POLL_INTERVAL` | int | 10 | Seconds between Spotify API polls (10–300, configurable via BLE) |
| `IDLE_TIMEOUT_MINUTES` | int | 15 | Minutes of no playback before idle artwork (0 = disabled) |
| `IDLE_ART_MODE` | int | 0 | Idle artwork: 0 = abstract gradient, 1 = lava lamp |
| `IDLE_ART_PALETTE` | int | 4 | 0=indigo/peach, 1=ocean/aqua, 2=plum/amber, 3=forest/gold, 4=slow cycle |
| `IDLE_ART_SPEED` | float | 2.0 | Idle art movement speed, 0.1 (very slow)–10 (fast), in 0.1 increments; rendering capped at 10 FPS |
| `IDLE_ART_SCALE` | int | 2 | Abstract form size, 1 (large)–5 (small) |
| `IDLE_ART_DENSITY` | int | 16 | Maximum active lava blobs, 1–16; lowering waits for existing blobs to exit |
| `MATRIX_WIDTH` | int | 64 | Matrix width in pixels |
| `MATRIX_HEIGHT` | int | 64 | Matrix height in pixels |
| `BRIGHTNESS` | float | 0.5 | LED brightness 0.0–1.0 |
| `GAMMA` | float | 1.5 | Gamma correction (1.0–3.0, 2.2–2.6 is typical for LEDs) |
| `CONTRAST` | float | 1.2 | Contrast multiplier (1.0 = neutral) |
| `TRANSITION_SPEED` | int | 1 | Artwork slide speed (1=slow, 8=fast) |
| `SHOW_CLOCK` | bool | False | Show HH:MM overlay |
| `CLOCK_COLOR` | (R,G,B) | (255,255,255) | Clock text color |
| `CLOCK_POSITION` | (X,Y) | (2,2) | Clock top-left position |
| `TIME_ZONE_OFFSET` | int | 0 | Hours offset from UTC |
| `SHOW_PROGRESS` | bool | True | Show progress bar at bottom |
| `PROGRESS_BAR_COLOR` | (R,G,B) | (255,255,255) | Default (overridden dynamically) |
| `PROGRESS_BAR_HEIGHT` | int | 1 | Progress bar thickness in pixels |
| `PROGRESS_BAR_Y` | int | 63 | Progress bar Y position (row) |
| `PIN_*` | int | various | HUB75 GPIO pin assignments |

### /config.json (runtime, created by BLE saves)
Contains a subset of the above: `WIFI_NETWORKS`, `BRIGHTNESS`,
`TRANSITION_SPEED`, `SPOTIFY_POLL_INTERVAL`, `IDLE_TIMEOUT_MINUTES`, `SHOW_PROGRESS`, `SHOW_CLOCK`,
`TIME_ZONE_OFFSET`, `GAMMA`, `CONTRAST`, `IDLE_ART_MODE`, `IDLE_ART_PALETTE`, `IDLE_ART_SPEED`,
`IDLE_ART_SCALE`, `IDLE_ART_DENSITY`. Loaded at boot, overrides `config.py` defaults.

Longer Spotify update intervals mean fewer blocking fetches and potential
animation interruptions, but playback changes and new artwork take longer to
appear. The progress bar continues to advance locally between polls.

---

## Flashing & Setup

### 1. Flash MicroPython
Use the Pimoroni RP2350 MicroPython firmware (includes `picographics` and
`jpegdec`). Flash via USB or `picotool`.

### 2. Copy Project Files
Copy all `.py` files to the Pico's filesystem (via Thonny, `mpremote`, or
`rshell`). The essential files are:
- `main.py`, `matrix_ui.py`, `spotify_client.py`, `config.py`
- `ble_config.py`, `font3x5.py`, `idle_art.py`, `splash_data.py`

### 3. Configure Spotify Credentials
Edit `config.py` and set:
```python
CLIENT_ID = "your_client_id"
CLIENT_SECRET = "your_client_secret"
REFRESH_TOKEN = "your_refresh_token"
```

### 4. Configure Wi-Fi (optional in config.py)
```python
WIFI_NETWORKS = [
    ("YourSSID", "YourPassword"),
]
```
Wi-Fi can also be configured later via BLE without re-flashing.

### 5. Run
The app starts automatically on boot (via `main.py`). The Spotify logo appears
immediately while Wi-Fi connects and NTP syncs. Gradient idle art appears only
after the configured no-playback timeout; track artwork slides in on playback.

### 6. Wireless Configuration
Open `config.html` in Chrome or Edge (on a phone or laptop with Bluetooth),
click "Connect via Bluetooth", and select "PicoSpotify". Edit settings,
including idle-art palette, movement, and shape scale, then click "Send to Pico".
Changes apply live and persist to flash automatically.

### Regenerating the Splash Screen
1. Install Pillow: `pip install Pillow`
2. Place a `spotify_logo.jpg` (any size) in the project folder
3. Update `IMG_PATH` in `convert_splash.py` to point to your image
4. Run: `python convert_splash.py`
5. This regenerates `splash_data.py` with the new 64×64 RGB565 data

---

## Debugging & Diagnostics

### Serial REPL
Connect via USB serial (115200 baud). The app prints extensive diagnostics:
- `[Config]` — config load/save events
- `[BLE]` — connection, GATT, queue events
- `[DNS]` — hostname resolution and cache events
- `[Spotify]` — token refresh, track info, errors
- `[NTP]` — time sync events
- `[WiFi]` — connection status and failures
- `--- NETWORK STATUS ---` — printed every 60 seconds with SSID, IP, RSSI, etc.

### Onboard LED
- **Solid on** = starting up (setup loop)
- **Off** = running normally
- (If the LED is on for >30 seconds, boot is stuck — check serial output)

### Test Scripts
- `test_display.py` — runs solid colors, gradients, and test patterns to
  verify HUB75 wiring and BCM rendering. Run directly: `import test_display`
- `test_ble.py` — standalone BLE advertising test (advertises as "PicoMatrix").
  Useful for isolating BLE issues from the main app.

### Watchdog
If the main loop hangs for >8 seconds (network call, MemoryError, etc.), the
hardware watchdog reboots the Pico automatically. Check serial output for
the last printed message before the reboot to diagnose the cause.

---

## Stability Mechanisms

| Mechanism | Location | Purpose |
|-----------|----------|---------|
| **Hardware WDT** (8s) | `main.py` | Auto-reboot on any hang |
| **Token retry backoff** (30s) | `main.py` | Prevents 50-min dead periods on token failure |
| **BLE deferred queue** (cap 8) | `ble_config.py` | Prevents MemoryError from rapid BLE writes |
| **Album art size limit** (60 KB) | `spotify_client.py` | Prevents MemoryError on large images |
| **DNS cache TTL** (24h) | `spotify_client.py` | Handles IP changes over long uptimes |
| **DNS invalidation on failure** | `spotify_client.py` | Recovers from stale cached IPs |
| **NTP hourly re-sync** | `spotify_client.py` | Corrects clock if initial sync failed |
| **Wi-Fi network cycling** | `spotify_client.py` | Falls over to backup networks on failure |
| **Empty Wi-Fi list guard** | `spotify_client.py` | Prevents IndexError if user deletes all networks |
| **Debounced flash save** (3s) | `main.py` | Prevents flash wear from rapid config changes |
| **Transition watchdog feed** | `main.py` | Keeps WDT alive during blocking slide animation |
| **Periodic GC** (5s) | `main.py` | Prevents memory fragmentation without per-iteration overhead |
| **Catch-all exception handler** | `main.py` | Logs errors and continues instead of crashing |

---

## Known Limitations

1. **Spotify Premium required** — the `/currently-playing` endpoint needs OAuth
   access from a Premium account.
2. **Single user** — no multi-user or multi-device support.
3. **No persistent artwork cache** — album art is re-downloaded on every track
   change (RAM-only, no flash storage).
4. **BLE MTU** — Web Bluetooth defaults to 512-byte characteristic writes. Very
   large Wi-Fi lists (many networks with long passwords) may exceed this.
5. **No OTA updates** — firmware updates require USB re-flash.
6. **Gamma LUTs are 5-bit** — R and B channels have 32 levels, G has 64. The
   6th bit of green is not used in the 5-plane BCM (would require 6 planes).
7. **`TRANSITION_SPEED = 1`** is slow (~1 second) and blocks the main loop,
   though the watchdog and BLE are now serviced during the transition.
