# main.py - Main Execution Loop (Pimoroni RP2350 Optimized)
import time
import gc
import config
from matrix_ui import HUB75Renderer
import spotify_client
import machine
import jpegdec
import random

# Onboard LED for status
led = machine.Pin("LED", machine.Pin.OUT)

def main():
    print("Initializing RP2350 Spotify Matrix...")
    led.on() # Solid LED means starting up
    
    # Initialize Matrix & Graphics
    renderer = HUB75Renderer()
    jd = jpegdec.JPEG(renderer.graphics)
    
    # 1. Initialize Matrix Animation State
    comets = [[random.randint(0, 63), float(random.randint(-64, 64)), 
               random.uniform(config.MATRIX_SPEED_MIN, config.MATRIX_SPEED_MAX), 
               random.randint(10, 25)] for _ in range(config.MATRIX_COMET_COUNT)]
    
    # 3. Spotify State
    access_token = None
    last_token_refresh_ms = -3000000
    last_spotify_check_ms = -10000
    current_art_url = None
    first_artwork_displayed = False
    
    # Progress bar state
    track_progress = 0
    track_duration = 0
    is_playing = False
    last_progress_update = 0
    current_accent_color = config.PROGRESS_BAR_COLOR
    
    def draw_matrix_animation(text=None):
        renderer.clear()
        for c in comets:
            x, y, speed, length = c
            for i in range(length):
                iy = int(y) - i
                if 0 <= iy < 64:
                    f = 1.0 - (i / length)
                    r = int(config.MATRIX_COLOR[0] * f)
                    g = int(config.MATRIX_COLOR[1] * f)
                    b = int(config.MATRIX_COLOR[2] * f)
                    renderer.graphics.set_pen(renderer.graphics.create_pen(r, g, b))
                    renderer.graphics.pixel(x, iy)
            if 0 <= int(y) < 64:
                renderer.graphics.set_pen(renderer.graphics.create_pen(*config.MATRIX_HEAD_COLOR))
                renderer.graphics.pixel(x, int(y))
            c[1] += speed
            if c[1] - length > 64:
                c[0] = random.randint(0, 63)
                c[1] = 0.0
                c[2] = random.uniform(config.MATRIX_SPEED_MIN, config.MATRIX_SPEED_MAX)
                c[3] = random.randint(10, 25)
        if text: renderer.draw_text(text, 10, 28, (255, 255, 255))
        renderer.update_display()

    # 2. Setup/Initialization Loop (Animates during Wi-Fi and Sync)
    print("Entering Setup Loop...")
    setup_state = "WIFI"
    setup_complete = False
    
    while not setup_complete:
        if setup_state == "WIFI":
            # Wi-Fi connection is handled by the chip, we just poll status
            draw_matrix_animation("CONNECTING")
            if spotify_client.connect_wifi():
                setup_state = "TIME"
        
        elif setup_state == "TIME":
            # sync_time now accepts a callback to keep animation moving
            spotify_client.sync_time(callback=lambda: draw_matrix_animation("SYNCING..."))
            setup_state = "COMPLETE"
            
        elif setup_state == "COMPLETE":
            setup_complete = True
            
        time.sleep_ms(1)
    
    led.off() # LED off means "Running normally"
    print("Starting Main Loop...")
    
    while True:
        try:
            gc.collect()
            now_ms = time.ticks_ms()
            loading_cb = lambda: draw_matrix_animation("LOADING...") if not first_artwork_displayed else None

            # 1. Background Tasks (Limited to 1Hz max)
            if time.ticks_diff(now_ms, last_spotify_check_ms) >= (config.SPOTIFY_POLL_INTERVAL * 1000):
                last_spotify_check_ms = now_ms
                
                # Check token (re-authorize every 50 minutes / 3,000,000 ms)
                if access_token is None or time.ticks_diff(now_ms, last_token_refresh_ms) > 3000000:
                    print("Refreshing access token...")
                    access_token = spotify_client.get_access_token(callback=loading_cb)
                    last_token_refresh_ms = now_ms
                
                # Check track info
                info = spotify_client.get_current_track_info(access_token, callback=loading_cb)
                if info:
                    new_url = info["url"]
                    if new_url and new_url != current_art_url:
                        # Interleave animation during download!
                        if spotify_client.download_album_art(new_url, on_progress=loading_cb):
                            current_art_url = new_url
                            jd.open_file("/album.jpg")
                            jd.decode(0, 0, jpegdec.JPEG_SCALE_FULL)
                            renderer.transition_slide(speed=config.TRANSITION_SPEED) 
                            first_artwork_displayed = True
                            brightness = renderer.get_bottom_brightness()
                            current_accent_color = (0, 0, 0) if brightness > 60 else (255, 255, 255)
                    
                    track_progress, track_duration, is_playing = info["progress_ms"], info["duration_ms"], info["is_playing"]
                    last_progress_update = now_ms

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
            else:
                draw_matrix_animation("LOADING...")

            # 3. CRITICAL: Atomic Double Buffer Flip
            renderer.update_display()
            time.sleep_ms(1)
            
        except Exception as e:
            import gc
            print(f"Error in main loop: {e}")
            gc.collect()
            time.sleep(1)


if __name__ == "__main__":
    main()

