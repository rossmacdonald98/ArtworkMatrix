# main.py - Main Execution Loop (Pimoroni RP2350 Optimized)
import time
import gc
import config
from matrix_ui import HUB75Renderer
import spotify_client
import machine
import jpegdec
import json
from splash_data import SPLASH_DATA
from idle_art import render_gradient

# Onboard LED for status
led = machine.Pin("LED", machine.Pin.OUT)

def draw_idle_art(renderer, phase, palette_phase):
    """Render one animated gradient frame directly into the framebuffer."""
    render_gradient(
        memoryview(renderer.graphics), phase,
        config.IDLE_ART_PALETTE, config.IDLE_ART_SPEED, config.IDLE_ART_SCALE,
        palette_phase, config.IDLE_ART_MODE, config.IDLE_ART_DENSITY
    )

def draw_splash(renderer):
    """Blit the Spotify logo splash into the framebuffer."""
    memoryview(renderer.graphics)[:8192] = SPLASH_DATA

def load_persisted_config():
    """Load /config.json if it exists and override config module values."""
    try:
        import os
        if "config.json" in os.listdir("/"):
            with open("/config.json") as f:
                d = json.load(f)
            if "BRIGHTNESS" in d:
                config.BRIGHTNESS = float(d["BRIGHTNESS"])
            if "TRANSITION_SPEED" in d:
                config.TRANSITION_SPEED = int(d["TRANSITION_SPEED"])
            if "IDLE_TIMEOUT_MINUTES" in d:
                config.IDLE_TIMEOUT_MINUTES = int(d["IDLE_TIMEOUT_MINUTES"])
            if "SPOTIFY_POLL_INTERVAL" in d:
                config.SPOTIFY_POLL_INTERVAL = max(10, min(300, int(d["SPOTIFY_POLL_INTERVAL"])))
            if "SHOW_PROGRESS" in d:
                config.SHOW_PROGRESS = bool(d["SHOW_PROGRESS"])
            if "SHOW_CLOCK" in d:
                config.SHOW_CLOCK = bool(d["SHOW_CLOCK"])
            if "TIME_ZONE_OFFSET" in d:
                config.TIME_ZONE_OFFSET = int(d["TIME_ZONE_OFFSET"])
            if "WIFI_NETWORKS" in d:
                config.WIFI_NETWORKS = d["WIFI_NETWORKS"]
            if "GAMMA" in d:
                config.GAMMA = float(d["GAMMA"])
            if "CONTRAST" in d:
                config.CONTRAST = float(d["CONTRAST"])
            if "IDLE_ART_MODE" in d:
                config.IDLE_ART_MODE = max(0, min(1, int(d["IDLE_ART_MODE"])))
            if "IDLE_ART_PALETTE" in d:
                config.IDLE_ART_PALETTE = max(0, min(4, int(d["IDLE_ART_PALETTE"])))
            if "IDLE_ART_SPEED" in d:
                config.IDLE_ART_SPEED = max(0.1, min(10.0, float(d["IDLE_ART_SPEED"])))
            if "IDLE_ART_SCALE" in d:
                config.IDLE_ART_SCALE = max(1, min(5, int(d["IDLE_ART_SCALE"])))
            if "IDLE_ART_DENSITY" in d:
                config.IDLE_ART_DENSITY = max(1, min(16, int(d["IDLE_ART_DENSITY"])))
            print("[Config] Loaded persisted config from /config.json")
            return True
    except Exception as e:
        print(f"[Config] Load failed (using defaults): {e}")
    return False

def build_config_json():
    """Serialize current config.py values to JSON for BLE exposure."""
    wifi_networks = config.WIFI_NETWORKS
    return json.dumps({
        "WIFI_NETWORKS": wifi_networks,
        "BRIGHTNESS": config.BRIGHTNESS,
        "TRANSITION_SPEED": config.TRANSITION_SPEED,
        "IDLE_TIMEOUT_MINUTES": config.IDLE_TIMEOUT_MINUTES,
        "SPOTIFY_POLL_INTERVAL": config.SPOTIFY_POLL_INTERVAL,
        "SHOW_PROGRESS": config.SHOW_PROGRESS,
        "SHOW_CLOCK": config.SHOW_CLOCK,
        "TIME_ZONE_OFFSET": config.TIME_ZONE_OFFSET,
        "GAMMA": config.GAMMA,
        "CONTRAST": config.CONTRAST,
        "IDLE_ART_MODE": config.IDLE_ART_MODE,
        "IDLE_ART_PALETTE": config.IDLE_ART_PALETTE,
        "IDLE_ART_SPEED": config.IDLE_ART_SPEED,
        "IDLE_ART_SCALE": config.IDLE_ART_SCALE,
        "IDLE_ART_DENSITY": config.IDLE_ART_DENSITY,
    })

def apply_config_json(json_str):
    """Apply BLE-received config overrides to config module at runtime."""
    try:
        d = json.loads(json_str)
        if "BRIGHTNESS" in d:
            config.BRIGHTNESS = float(d["BRIGHTNESS"])
        if "TRANSITION_SPEED" in d:
            config.TRANSITION_SPEED = int(d["TRANSITION_SPEED"])
        if "IDLE_TIMEOUT_MINUTES" in d:
            config.IDLE_TIMEOUT_MINUTES = int(d["IDLE_TIMEOUT_MINUTES"])
        if "SPOTIFY_POLL_INTERVAL" in d:
            config.SPOTIFY_POLL_INTERVAL = max(10, min(300, int(d["SPOTIFY_POLL_INTERVAL"])))
        if "SHOW_PROGRESS" in d:
            config.SHOW_PROGRESS = bool(d["SHOW_PROGRESS"])
        if "SHOW_CLOCK" in d:
            config.SHOW_CLOCK = bool(d["SHOW_CLOCK"])
        if "TIME_ZONE_OFFSET" in d:
            config.TIME_ZONE_OFFSET = int(d["TIME_ZONE_OFFSET"])
        if "WIFI_NETWORKS" in d:
            config.WIFI_NETWORKS = d["WIFI_NETWORKS"]
        if "GAMMA" in d:
            config.GAMMA = float(d["GAMMA"])
        if "CONTRAST" in d:
            config.CONTRAST = float(d["CONTRAST"])
        if "IDLE_ART_MODE" in d:
            config.IDLE_ART_MODE = max(0, min(1, int(d["IDLE_ART_MODE"])))
        if "IDLE_ART_PALETTE" in d:
            config.IDLE_ART_PALETTE = max(0, min(4, int(d["IDLE_ART_PALETTE"])))
        if "IDLE_ART_SPEED" in d:
            config.IDLE_ART_SPEED = max(0.1, min(10.0, float(d["IDLE_ART_SPEED"])))
        if "IDLE_ART_SCALE" in d:
            config.IDLE_ART_SCALE = max(1, min(5, int(d["IDLE_ART_SCALE"])))
        if "IDLE_ART_DENSITY" in d:
            config.IDLE_ART_DENSITY = max(1, min(16, int(d["IDLE_ART_DENSITY"])))
        print("[Config] Applied live config from BLE")
        return True
    except Exception as e:
        print(f"[Config] Failed to apply: {e}")
        print(f"[Config] Raw JSON ({len(json_str)} chars): {json_str[:200]}")
        return False

def main():
    print("Initializing RP2350 Spotify Matrix...")
    led.on() # Solid LED means starting up
    
    # Hardware watchdog starts NOW — covers BLE init, Wi-Fi connect and the
    # setup loop too, so a wedged CYW43 or hang anywhere in boot reboots the
    # device instead of remaining stuck during startup.
    # NOTE: RP2350 WDT max timeout is 8388ms — 8000 is the safe ceiling.
    # Long blocking waits (BLE radio reset) feed it via callbacks.
    wdt = machine.WDT(timeout=8000)
    wdt.feed()
    
    # Load persisted config from BLE saves (overrides config.py defaults)
    load_persisted_config()
    
    # Initialize Matrix & Graphics
    print("[BOOT] Initializing HUB75 renderer...")
    renderer = HUB75Renderer()
    jd = jpegdec.JPEG(renderer.graphics)
    print("[BOOT] Renderer ready, Core 1 display thread started")
    
    # Keep the Spotify logo visible throughout startup and network setup.
    print("[BOOT] Drawing Spotify logo splash...")
    idle_phase = 0
    idle_palette_phase = 0
    last_idle_frame_ms = time.ticks_ms()
    last_idle_phase_ms = last_idle_frame_ms
    draw_splash(renderer)
    renderer.update_display()
    renderer.save_clean_frame()
    print("[BOOT] Spotify logo splash displayed")
    
    # Progress bar state
    track_progress = 0
    track_duration = 0
    # Idle timeout state — return to animated art after inactivity
    idle_timeout_ms = config.IDLE_TIMEOUT_MINUTES * 60 * 1000
    # Mutable container so BLE handler can update it (MicroPython nonlocal is unreliable)
    _idle_ref = [idle_timeout_ms]
    is_playing = False
    last_playing_time_ms = 0
    playback_state_seen = False
    splash_showing = False  # Block re-entry until playback actually resumes
    idle_art_showing = False
    last_progress_update = 0
    last_network_print_ms = 0  # Periodic network diagnostics
    current_accent_color = config.PROGRESS_BAR_COLOR
    _gradient_ref = [False]

    # --- BLE Config Service (runs in background via IRQ) ---
    # Define deferred-save state BEFORE the try block so the main loop can
    # always reference these names even if BLE fails to start.
    _pending_save = [False]
    _last_save_tick = [0]
    # Flag: set by BLE handler when Wi-Fi credentials change, so the setup loop
    # can reset the Wi-Fi state and retry with the new credentials.
    _wifi_config_changed = [False]
    
    def do_save():
        try:
            d = {
                "WIFI_NETWORKS": config.WIFI_NETWORKS,
                "BRIGHTNESS": config.BRIGHTNESS,
                "TRANSITION_SPEED": config.TRANSITION_SPEED,
                "IDLE_TIMEOUT_MINUTES": config.IDLE_TIMEOUT_MINUTES,
                "SPOTIFY_POLL_INTERVAL": config.SPOTIFY_POLL_INTERVAL,
                "SHOW_PROGRESS": config.SHOW_PROGRESS,
                "SHOW_CLOCK": config.SHOW_CLOCK,
                "TIME_ZONE_OFFSET": config.TIME_ZONE_OFFSET,
                "GAMMA": config.GAMMA,
                "CONTRAST": config.CONTRAST,
                "IDLE_ART_MODE": config.IDLE_ART_MODE,
                "IDLE_ART_PALETTE": config.IDLE_ART_PALETTE,
                "IDLE_ART_SPEED": config.IDLE_ART_SPEED,
                "IDLE_ART_SCALE": config.IDLE_ART_SCALE,
                "IDLE_ART_DENSITY": config.IDLE_ART_DENSITY,
            }
            # Atomic write: write to a temp file first, then rename over the
            # original. A power cut mid-write can't corrupt the existing config.
            import os
            with open("/config.json.tmp", "w") as f:
                json.dump(d, f)
            os.rename("/config.json.tmp", "/config.json")
            print("[Config] Saved to /config.json")
        except Exception as e:
            print(f"[Config] Save failed: {e}")
    
    ble_cfg = None
    try:
        from ble_config import BLEConfig
        
        # On the Pico 2 W, Wi-Fi and Bluetooth share the CYW43439 chip.
        # The chip must be powered on via network.WLAN before BLE can activate.
        # This also lets BLE init succeed even if the setup loop hasn't run yet.
        print("[BOOT] Powering on CYW43439 wireless chip...")
        import network as _net
        _wlan = _net.WLAN(_net.STA_IF)
        _wlan.active(True)
        print("[BOOT] CYW43439 chip active")
        
        print("[BOOT] Starting BLE config service...")
        ble_cfg = BLEConfig(on_wait=wdt.feed)
        ble_cfg.set_config_json(build_config_json())
        
        def ble_config_handler(json_str):
            old_wifi_networks = [tuple(network) for network in config.WIFI_NETWORKS]
            if apply_config_json(json_str):
                ble_cfg.set_config_json(build_config_json())
                _idle_ref[0] = config.IDLE_TIMEOUT_MINUTES * 60 * 1000
                _gradient_ref[0] = True
                # Apply live: brightness
                renderer.brightness_scale[0] = int(config.BRIGHTNESS * 100)
                # Rebuild gamma LUTs (handles both gamma + contrast)
                renderer.rebuild_gamma_luts()
                # Only reconnect if credentials changed; visual adjustments
                # should not interrupt Spotify polling or setup.
                if [tuple(network) for network in config.WIFI_NETWORKS] != old_wifi_networks:
                    _wifi_config_changed[0] = True
                # Debounced save: flag for main loop
                _pending_save[0] = True
        
        def ble_save_handler():
            # Explicit save request from the save characteristic
            _pending_save[0] = True
        
        ble_cfg.set_callbacks(on_config_changed=ble_config_handler, on_save=ble_save_handler)
        ble_cfg.start()
        print("[BLE] Config service started")
        
        # Helper to push Pico state to the BLE status characteristic
        def set_ble_status(state, **extra):
            if not ble_cfg:
                return
            d = {"state": state}
            d.update(extra)
            try:
                ble_cfg.set_status(json.dumps(d))
            except Exception:
                pass
        
        set_ble_status("booting")
    except Exception as e:
        print(f"[BLE] Failed to start: {e}")
        
        def set_ble_status(state, **extra):
            pass  # No-op if BLE didn't start

    # Spotify State
    access_token = None
    last_token_refresh_ms = -3000000
    last_spotify_check_ms = -10000
    current_art_url = None
    first_artwork_displayed = False

    # 2. Setup Loop — keep the Spotify logo visible during network setup
    print("[BOOT] Entering Setup Loop...")
    setup_state = "WIFI"
    setup_complete = False
    last_poll = 0
    _setup_attempt = 0
    _wifi_start_ms = time.ticks_ms()
    _qr_shown = False
    set_ble_status("wifi_connecting")
    
    # Try to load QR code data (for WiFi failure fallback)
    _qr_data = None
    try:
        from qr_data import QR_CODE_DATA
        _qr_data = QR_CODE_DATA
        print("[BOOT] QR code data loaded (will show if WiFi fails for 30s)")
    except ImportError:
        print("[BOOT] No qr_data.py found — QR fallback disabled")
    
    # Wedged CYW43 detection: if wlan.connect() throws EPERM repeatedly, the
    # chip is in a bad state (usually after a soft reboot) and only a hard
    # reset recovers it. Reboot once — guarded by a marker file so we don't
    # loop forever if the chip is genuinely broken.
    _CYW43_REBOOT_FLAG = "/cyw43_rebooted"
    
    while not setup_complete:
        wdt.feed()  # Setup can legitimately take a while (BLE/WiFi/NTP) — keep WDT fed
        # Poll Wi-Fi / NTP at ~10Hz — fast enough to not add latency, slow enough to not spam
        now = time.ticks_ms()
        if time.ticks_diff(now, last_poll) < 100:
            time.sleep_ms(10)
            continue
        last_poll = now
        _setup_attempt += 1
        
        # Detect a wedged CYW43 chip: EPERM from wlan.connect() means the
        # driver refused the call (chip not responding). After 5 consecutive
        # EPERMs, hard-reset once — the flag file prevents a reboot loop.
        if spotify_client._last_connect_error and "EPERM" in spotify_client._last_connect_error:
            spotify_client._eperm_count += 1
            spotify_client._last_connect_error = None
            if spotify_client._eperm_count >= 5:
                import os
                already_rebooted = False
                try:
                    already_rebooted = _CYW43_REBOOT_FLAG in os.listdir("/")
                except Exception:
                    pass
                if not already_rebooted:
                    print("[CYW43] Chip wedged (EPERM x5) — hard rebooting ONCE to recover")
                    try:
                        with open(_CYW43_REBOOT_FLAG, "w") as f:
                            f.write("1")
                    except Exception:
                        pass
                    time.sleep_ms(100)
                    machine.reset()
                else:
                    print("[CYW43] Chip wedged even after reboot — giving up on auto-reset (power-cycle needed)")
                    spotify_client._eperm_count = 0
        else:
            spotify_client._eperm_count = 0        
        # Process BLE work even during setup — this is critical when the QR
        # code is showing and the user is sending new Wi-Fi credentials.
        if ble_cfg:
            ble_cfg.update()
        
        # If BLE config changed Wi-Fi credentials, reset and retry
        if _wifi_config_changed[0]:
            _wifi_config_changed[0] = False
            spotify_client.reset_wifi_state()
            _wifi_start_ms = time.ticks_ms()
            _qr_shown = False  # Hide QR — restore the boot splash
            draw_splash(renderer)
            renderer.save_clean_frame()
            renderer.update_display()
            print("[SETUP] Wi-Fi credentials updated via BLE, retrying...")
        
        if setup_state == "WIFI":
            ip = spotify_client.connect_wifi()
            if ip:
                print(f"[SETUP] Wi-Fi connected: {ip}")
                if _qr_shown:
                    _qr_shown = False
                    draw_splash(renderer)
                    renderer.save_clean_frame()
                    renderer.update_display()
                # Clear the CYW43 reboot flag — chip is healthy again, so a
                # future wedge is allowed one more auto-recovery.
                try:
                    import os
                    if _CYW43_REBOOT_FLAG in os.listdir("/"):
                        os.remove(_CYW43_REBOOT_FLAG)
                        print("[CYW43] Healthy — cleared reboot flag")
                except Exception:
                    pass
                set_ble_status("ntp_syncing")
                setup_state = "TIME"
            else:
                # Show QR code on display after 30s of WiFi failure
                if not _qr_shown and _qr_data and time.ticks_diff(now, _wifi_start_ms) > 30000:
                    print("[SETUP] WiFi failed for 30s — showing QR code on display")
                    set_ble_status("wifi_failed", message="Scan QR to configure WiFi")
                    mv = memoryview(renderer.graphics)
                    mv[:8192] = _qr_data
                    renderer.save_clean_frame()
                    renderer.update_display()
                    _qr_shown = True
                elif _setup_attempt % 20 == 0:  # Every ~2 seconds
                    print(f"[SETUP] Still waiting for Wi-Fi... (attempt {_setup_attempt})")

        elif setup_state == "TIME":
            print("[SETUP] Syncing NTP time...")
            ok = spotify_client.sync_time(callback=wdt.feed)
            print(f"[SETUP] NTP sync {'succeeded' if ok else 'failed (continuing)'}")
            set_ble_status("running")
            setup_state = "COMPLETE"
            
        elif setup_state == "COMPLETE":
            print("[SETUP] Setup complete!")
            setup_complete = True

        # Logo remains static through setup; QR, when shown, also stays static.

    led.off() # LED off means "Running normally"
    print("Starting Main Loop...")
    # WDT was already started at the top of main() — no new one needed.
    
    _last_gc_ms = 0
    _last_heartbeat_ms = 0
    _loop_count = 0
    _last_idle_render_ms = 0
    _last_poll_duration_ms = 0
    _last_gc_duration_ms = 0
    # Wi-Fi drop detection: when connection is lost, wait 30s before forcing
    # a reconnect cycle (avoids flapping on brief AP hiccups).
    _wifi_down_since_ms = None
    
    print("[BOOT] === Main loop starting ===")
    # Begin no-playback timing after boot/setup, not while the logo is up.
    last_playing_time_ms = time.ticks_ms()
    
    while True:
        try:
            now_ms = time.ticks_ms()
            idle_frame_updated = False
            wdt.feed()  # Kick the watchdog every iteration
            _loop_count += 1
            
            # Heartbeat every 10 seconds — confirms the loop is alive
            if time.ticks_diff(now_ms, _last_heartbeat_ms) >= 10000:
                free = gc.mem_free()
                print(f"[HEARTBEAT] loop=#{_loop_count} free_mem={free}B token={'yes' if access_token else 'no'} art_url={'set' if current_art_url else 'none'} playing={is_playing}")
                if idle_art_showing:
                    print(f"[IDLE TIMING] render={_last_idle_render_ms}ms spotify={_last_poll_duration_ms}ms gc={_last_gc_duration_ms}ms")
                # Push state to BLE so the config page can show it
                set_ble_status("running", playing=is_playing, has_token=access_token is not None, free_mem=free)
                _last_heartbeat_ms = now_ms
            
            # Limit forced collections during idle animation; GC may still run
            # automatically when needed, and network requests still block.
            gc_interval = 30000 if idle_art_showing else 5000
            if time.ticks_diff(now_ms, _last_gc_ms) >= gc_interval:
                _gc_start = time.ticks_ms()
                gc.collect()
                _last_gc_duration_ms = time.ticks_diff(time.ticks_ms(), _gc_start)
                _last_gc_ms = now_ms

            # Process any deferred BLE work
            if ble_cfg:
                ble_cfg.update()
            
            # Wi-Fi drop detection: if the connection has been down for >30s,
            # reset the Wi-Fi state machine so connect_wifi() retries.
            if spotify_client.wifi_connected():
                _wifi_down_since_ms = None
            else:
                if _wifi_down_since_ms is None:
                    _wifi_down_since_ms = now_ms
                    print("[WiFi] Connection lost — monitoring (will reconnect after 30s)")
                elif time.ticks_diff(now_ms, _wifi_down_since_ms) > 30000:
                    print("[WiFi] Down for >30s — resetting Wi-Fi state machine")
                    spotify_client.reset_wifi_state()
                    _wifi_down_since_ms = None
                    access_token = None  # Force token re-fetch on reconnect
                # Drive the reconnect state machine (rate-limited internally to 250ms)
                spotify_client.connect_wifi()
            
            # If BLE config changed Wi-Fi credentials, reset and retry
            if _wifi_config_changed[0]:
                _wifi_config_changed[0] = False
                spotify_client.reset_wifi_state()
                access_token = None  # Force token re-fetch on new connection
                print("[MAIN] Wi-Fi credentials updated via BLE, resetting connection...")
            if _gradient_ref[0] and idle_art_showing:
                _gradient_ref[0] = False
                last_idle_frame_ms = time.ticks_add(now_ms, -100)
            # Debounced flash save (at most once per 3 seconds)
            if _pending_save[0] and time.ticks_diff(now_ms, _last_save_tick[0]) > 3000:
                print("[SAVE] Writing config.json to flash...")
                do_save()
                _pending_save[0] = False
                _last_save_tick[0] = now_ms

            # 1. Background Tasks (Limited to 1Hz max)
            if time.ticks_diff(now_ms, last_spotify_check_ms) >= (config.SPOTIFY_POLL_INTERVAL * 1000):
                last_spotify_check_ms = now_ms
                
                # Periodic network diagnostics (every 60 seconds)
                if time.ticks_diff(now_ms, last_network_print_ms) >= 60000:
                    spotify_client.print_network_status()
                    last_network_print_ms = now_ms
                
                # Periodic NTP re-sync (every hour, only if clock is wrong)
                spotify_client.maybe_resync_time()
                
                # Check token (re-authorize every 50 minutes / 3,000,000 ms)
                if access_token is None or time.ticks_diff(now_ms, last_token_refresh_ms) > 3000000:
                    print("[POLL] Refreshing access token...")
                    _t0 = time.ticks_ms()
                    new_token = spotify_client.get_access_token(callback=wdt.feed)
                    _t1 = time.ticks_ms()
                    if new_token:
                        access_token = new_token
                        last_token_refresh_ms = now_ms
                        print(f"[POLL] Token refreshed OK ({time.ticks_diff(_t1, _t0)}ms)")
                    else:
                        # Token refresh failed — retry sooner (30s) instead of waiting 50 min
                        last_token_refresh_ms = time.ticks_add(now_ms, -2970000)
                        print(f"[POLL] Token refresh FAILED ({time.ticks_diff(_t1, _t0)}ms), will retry in ~30s")
                
                # Skip track info poll if we don't have a valid token
                if access_token is None:
                    print("[POLL] No valid token, skipping track info fetch")
                else:
                    # Check track info (feed WDT via callback — fetch can take seconds)
                    _t0 = time.ticks_ms()
                    info = spotify_client.get_current_track_info(
                        access_token, callback=wdt.feed, collect_after=not idle_art_showing
                    )
                    _t1 = time.ticks_ms()
                    _last_poll_duration_ms = time.ticks_diff(_t1, _t0)
                    print(f"[POLL] Track info fetch took {time.ticks_diff(_t1, _t0)}ms")
                    if info:
                        new_url = info["url"]
                        if new_url and new_url != current_art_url and not splash_showing:
                            print(f"[POLL] New artwork detected: {new_url}")
                            _t0 = time.ticks_ms()
                            img_data = spotify_client.download_album_art(new_url, on_progress=wdt.feed)
                            _t1 = time.ticks_ms()
                            if img_data:
                                print(f"[POLL] Artwork downloaded ({len(img_data)}B, {time.ticks_diff(_t1, _t0)}ms)")
                                current_art_url = new_url
                                print("[POLL] Decoding JPEG...")
                                jd.open_RAM(img_data)
                                jd.decode(0, 0, jpegdec.JPEG_SCALE_FULL)
                                del img_data
                                gc.collect()
                                # Feed watchdog during the blocking transition.
                                # BLE updates are deferred to the main loop —
                                # servicing BLE here can starve Wi-Fi on the
                                # shared CYW43439 radio.
                                def _on_transition_step():
                                    wdt.feed()
                                print(f"[POLL] Starting slide transition (speed={config.TRANSITION_SPEED})...")
                                _t0 = time.ticks_ms()
                                renderer.transition_slide(speed=config.TRANSITION_SPEED, on_step=_on_transition_step)
                                _t1 = time.ticks_ms()
                                print(f"[POLL] Transition complete ({time.ticks_diff(_t1, _t0)}ms)")
                                first_artwork_displayed = True
                                brightness = renderer.get_bottom_brightness()
                                current_accent_color = (0, 0, 0) if brightness > 60 else (255, 255, 255)
                            else:
                                print(f"[POLL] Artwork download FAILED ({time.ticks_diff(_t1, _t0)}ms)")

                        track_progress, track_duration, is_playing = info["progress_ms"], info["duration_ms"], info["is_playing"]
                        last_progress_update = now_ms
                        if is_playing:
                            last_playing_time_ms = now_ms
                            idle_art_showing = False
                            if splash_showing:
                                # Playback resumed — allow the next poll to transition back
                                print("[POLL] Playback resumed, clearing idle-art state")
                                splash_showing = False
                                idle_art_showing = False
                                current_art_url = None
                        elif not playback_state_seen:
                            # Start the idle timer when the first paused/stopped
                            # state is observed, rather than measuring from boot.
                            last_playing_time_ms = now_ms
                        playback_state_seen = True
                    else:
                        # None means an API/network failure; preserve the last
                        # known playback state instead of starting idle timeout.
                        print("[POLL] Track status unavailable; keeping last playback state")

            if first_artwork_displayed:
                renderer.restore_clean_frame()
                if (not is_playing and not idle_art_showing and _idle_ref[0] > 0
                        and time.ticks_diff(now_ms, last_playing_time_ms) > _idle_ref[0]):
                    print(f"[IDLE] Timeout reached ({_idle_ref[0]//60000}min) — showing abstract idle artwork")
                    idle_phase = 0
                    splash_showing = True
                    idle_art_showing = True
                    first_artwork_displayed = False
                    current_art_url = None
                    last_idle_frame_ms = time.ticks_add(now_ms, -100)
                    last_idle_phase_ms = now_ms
                if first_artwork_displayed and is_playing and track_duration > 0:
                    current_progress = min(track_duration, track_progress + time.ticks_diff(now_ms, last_progress_update))
                    if config.SHOW_PROGRESS:
                        bar_width = int((current_progress / track_duration) * 64)
                        renderer.graphics.set_pen(renderer.graphics.create_pen(*current_accent_color))
                        renderer.graphics.rectangle(0, config.PROGRESS_BAR_Y, bar_width, config.PROGRESS_BAR_HEIGHT)
                if first_artwork_displayed and config.SHOW_CLOCK:
                    hh, mm, ss = spotify_client.get_local_time()
                    # Sample brightness behind the clock to pick a contrasting color
                    # Clock text is ~5 chars × 4px wide = 20px, 5px tall
                    _cw = 20
                    _ch = 5
                    _cx = config.CLOCK_POSITION[0]
                    _cy = config.CLOCK_POSITION[1]
                    # Clamp to screen bounds
                    if _cx + _cw > 64: _cw = 64 - _cx
                    if _cy + _ch > 64: _ch = 64 - _cy
                    if _cw > 0 and _ch > 0:
                        _clock_bg = renderer.get_region_brightness(_cx, _cy, _cw, _ch)
                        _clock_color = (0, 0, 0) if _clock_bg > 60 else (255, 255, 255)
                    else:
                        _clock_color = config.CLOCK_COLOR
                    renderer.draw_text(f"{hh:02}:{mm:02}", _cx, _cy, _clock_color)
                
            elif not first_artwork_displayed and not _qr_shown:
                # Preserve the Spotify logo until setup is done and the
                # configured idle timeout has elapsed without playback.
                idle_elapsed = time.ticks_diff(now_ms, last_playing_time_ms)
                if (not idle_art_showing and _idle_ref[0] > 0
                        and idle_elapsed > _idle_ref[0]):
                    print("[IDLE] No playback since startup — showing abstract idle artwork")
                    idle_art_showing = True
                    splash_showing = True
                    idle_phase = 0
                    last_idle_frame_ms = time.ticks_add(now_ms, -100)
                    last_idle_phase_ms = now_ms
            # else: QR code remains static while Wi-Fi setup is unresolved.

            # Advance the artwork at a 10 FPS cap. The texture phase moves on
            # every frame; the palette phase advances once per second so color
            # combinations continue to drift much more slowly.
            if (not first_artwork_displayed and idle_art_showing
                    and not _qr_shown and time.ticks_diff(now_ms, last_idle_frame_ms) >= 100):
                if time.ticks_diff(now_ms, last_idle_phase_ms) >= 1000:
                    idle_palette_phase = (idle_palette_phase + 1) & 1023
                    last_idle_phase_ms = now_ms
                # Previously each speed unit advanced phase by one step.
                # Retain that scale while allowing tenths for gentler motion.
                idle_phase += config.IDLE_ART_SPEED * 10
                if idle_phase >= 0x100000:
                    idle_phase -= 0x100000
                _render_start = time.ticks_ms()
                draw_idle_art(renderer, idle_phase, idle_palette_phase)
                renderer.save_clean_frame()
                _last_idle_render_ms = time.ticks_diff(time.ticks_ms(), _render_start)
                last_idle_frame_ms = now_ms
                idle_frame_updated = True

            # CRITICAL: Atomic Double Buffer Flip
            # A static idle frame needs no repeated gamma conversion/buffer copy.
            if not idle_art_showing or idle_frame_updated:
                renderer.update_display()
            time.sleep_ms(1)
            
        except Exception as e:
            import sys
            print(f"[ERROR] Main loop exception: {e}")
            try:
                import sys as _sys
                _sys.print_exception(e)
            except Exception:
                pass
            gc.collect()
            print(f"[ERROR] Recovering, free_mem={gc.mem_free()}B, sleeping 1s...")
            time.sleep(1)


if __name__ == "__main__":
    main()

