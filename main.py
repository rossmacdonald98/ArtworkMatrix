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

# Onboard LED for status
led = machine.Pin("LED", machine.Pin.OUT)

def draw_splash(renderer):
    """Blit the hardcoded 64x64 RGB565 splash image directly into the framebuffer.
    Zero GC allocations, instant copy."""
    mv = memoryview(renderer.graphics)
    mv[:8192] = SPLASH_DATA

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
        "SHOW_PROGRESS": config.SHOW_PROGRESS,
        "SHOW_CLOCK": config.SHOW_CLOCK,
        "TIME_ZONE_OFFSET": config.TIME_ZONE_OFFSET,
        "GAMMA": config.GAMMA,
        "CONTRAST": config.CONTRAST,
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
        print("[Config] Applied live config from BLE")
        return True
    except Exception as e:
        print(f"[Config] Failed to apply: {e}")
        return False

def main():
    print("Initializing RP2350 Spotify Matrix...")
    led.on() # Solid LED means starting up
    
    # Load persisted config from BLE saves (overrides config.py defaults)
    load_persisted_config()
    
    # Initialize Matrix & Graphics
    renderer = HUB75Renderer()
    jd = jpegdec.JPEG(renderer.graphics)
    
    # Draw hardcoded splash screen ONCE — never touched again until first artwork
    draw_splash(renderer)
    renderer.update_display()
    renderer.save_clean_frame()  # So transition_slide wipes from splash → artwork
    
    # Progress bar state
    track_progress = 0
    track_duration = 0
    # Idle timeout state — return to splash after inactivity
    idle_timeout_ms = config.IDLE_TIMEOUT_MINUTES * 60 * 1000
    # Mutable container so BLE handler can update it (MicroPython nonlocal is unreliable)
    _idle_ref = [idle_timeout_ms]
    is_playing = False
    last_playing_time_ms = 0
    splash_showing = False  # Block re-entry until playback actually resumes
    last_progress_update = 0
    last_network_print_ms = 0  # Periodic network diagnostics
    current_accent_color = config.PROGRESS_BAR_COLOR

    # Initialize BLE Config Service (runs in background via IRQ)
    ble_cfg = None
    try:
        from ble_config import BLEConfig
        
        ble_cfg = BLEConfig()
        ble_cfg.set_config_json(build_config_json())
        
        def ble_save_handler():
            # Legacy support — same as config handler now
            pass
        
        import utime as btime
        _last_save_tick = [0]
        _pending_save = [False]
        _last_save_tick = [0]
        
        def do_save():
            try:
                d = {
                    "WIFI_NETWORKS": config.WIFI_NETWORKS,
                    "BRIGHTNESS": config.BRIGHTNESS,
                    "TRANSITION_SPEED": config.TRANSITION_SPEED,
                    "IDLE_TIMEOUT_MINUTES": config.IDLE_TIMEOUT_MINUTES,
                    "SHOW_PROGRESS": config.SHOW_PROGRESS,
                    "SHOW_CLOCK": config.SHOW_CLOCK,
                    "TIME_ZONE_OFFSET": config.TIME_ZONE_OFFSET,
                    "GAMMA": config.GAMMA,
                    "CONTRAST": config.CONTRAST,
                }
                with open("/config.json", "w") as f:
                    json.dump(d, f)
                print("[Config] Saved to /config.json")
            except Exception as e:
                print(f"[Config] Save failed: {e}")
        
        def ble_config_handler(json_str):
            if apply_config_json(json_str):
                ble_cfg.set_config_json(build_config_json())
                _idle_ref[0] = config.IDLE_TIMEOUT_MINUTES * 60 * 1000
                # Apply live: brightness
                renderer.brightness_scale[0] = int(config.BRIGHTNESS * 100)
                # Rebuild gamma LUTs (handles both gamma + contrast)
                renderer.rebuild_gamma_luts()
                # Debounced save: flag for main loop
                _pending_save[0] = True
        
        ble_cfg.set_callbacks(on_config_changed=ble_config_handler, on_save=ble_config_handler)
        ble_cfg.start()
        print("[BLE] Config service started")
    except Exception as e:
        print(f"[BLE] Failed to start: {e}")

    # Spotify State
    access_token = None
    last_token_refresh_ms = -3000000
    last_spotify_check_ms = -10000
    current_art_url = None
    first_artwork_displayed = False

    # 2. Setup Loop — static logo stays on screen, zero display updates
    print("Entering Setup Loop...")
    setup_state = "WIFI"
    setup_complete = False
    last_poll = 0
    
    while not setup_complete:
        # Poll Wi-Fi / NTP at ~10Hz — fast enough to not add latency, slow enough to not spam
        now = time.ticks_ms()
        if time.ticks_diff(now, last_poll) < 100:
            time.sleep_ms(10)
            continue
        last_poll = now
        
        if setup_state == "WIFI":
            if spotify_client.connect_wifi():
                setup_state = "TIME"
        
        elif setup_state == "TIME":
            spotify_client.sync_time()
            setup_state = "COMPLETE"
            
        elif setup_state == "COMPLETE":
            setup_complete = True
    
    led.off() # LED off means "Running normally"
    print("Starting Main Loop...")
    
    while True:
        try:
            gc.collect()
            now_ms = time.ticks_ms()

            # Process any deferred BLE work
            if ble_cfg:
                ble_cfg.update()
            # Debounced flash save (at most once per 3 seconds)
            if _pending_save[0] and time.ticks_diff(now_ms, _last_save_tick[0]) > 3000:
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
                
                # Check token (re-authorize every 50 minutes / 3,000,000 ms)
                if access_token is None or time.ticks_diff(now_ms, last_token_refresh_ms) > 3000000:
                    print("Refreshing access token...")
                    access_token = spotify_client.get_access_token()
                    last_token_refresh_ms = now_ms
                
                # Check track info
                info = spotify_client.get_current_track_info(access_token)
                if info:
                    new_url = info["url"]
                    if new_url and new_url != current_art_url and not splash_showing:
                        img_data = spotify_client.download_album_art(new_url)
                        if img_data:
                            current_art_url = new_url
                            jd.open_RAM(img_data)
                            jd.decode(0, 0, jpegdec.JPEG_SCALE_FULL)
                            del img_data
                            gc.collect()
                            renderer.transition_slide(speed=config.TRANSITION_SPEED) 
                            first_artwork_displayed = True
                            brightness = renderer.get_bottom_brightness()
                            current_accent_color = (0, 0, 0) if brightness > 60 else (255, 255, 255)
                    
                    track_progress, track_duration, is_playing = info["progress_ms"], info["duration_ms"], info["is_playing"]
                    last_progress_update = now_ms
                    if is_playing:
                        last_playing_time_ms = now_ms
                        if splash_showing:
                            # Playback resumed — allow the next poll to transition back
                            splash_showing = False
                            current_art_url = None

            if first_artwork_displayed:
                renderer.restore_clean_frame()
                if is_playing and track_duration > 0:
                    current_progress = min(track_duration, track_progress + time.ticks_diff(now_ms, last_progress_update))
                    if config.SHOW_PROGRESS:
                        bar_width = int((current_progress / track_duration) * 64)
                        renderer.graphics.set_pen(renderer.graphics.create_pen(*current_accent_color))
                        renderer.graphics.rectangle(0, config.PROGRESS_BAR_Y, bar_width, config.PROGRESS_BAR_HEIGHT)
                if config.SHOW_CLOCK:
                    hh, mm, ss = spotify_client.get_local_time()
                    renderer.draw_text(f"{hh:02}:{mm:02}", config.CLOCK_POSITION[0], config.CLOCK_POSITION[1], config.CLOCK_COLOR)
                
                # Idle timeout: return to splash after inactivity
                if not is_playing and _idle_ref[0] > 0:
                    if time.ticks_diff(now_ms, last_playing_time_ms) > _idle_ref[0]:
                        print("Idle timeout reached — returning to splash screen")
                        draw_splash(renderer)
                        renderer.save_clean_frame()
                        splash_showing = True
                        first_artwork_displayed = False
                        current_art_url = None
                        last_playing_time_ms = now_ms
            # else: nothing — static logo stays untouched until first artwork arrives

            # CRITICAL: Atomic Double Buffer Flip
            renderer.update_display()
            time.sleep_ms(1)
            
        except Exception as e:
            import gc
            print(f"Error in main loop: {e}")
            gc.collect()
            time.sleep(1)


if __name__ == "__main__":
    main()

