# main.py - Main Execution Loop (Pimoroni RP2350 Optimized)
import time
import gc
import config
from matrix_ui import HUB75Renderer
import spotify_client
import machine
import jpegdec

# Onboard LED for status
led = machine.Pin("LED", machine.Pin.OUT)

def main():
    print("Initializing RP2350 Spotify Matrix...")
    led.on() # Solid LED means starting up
    
    # Initialize Matrix & Graphics
    renderer = HUB75Renderer()
    
    # Helper to display text with background refresh on Core 1
    def show_status(text, color, duration=1.0):
        renderer.clear()
        renderer.draw_text(text, 2, 2, color)
        renderer.save_clean_frame() # Save the text screen as the clean base
        renderer.update_display()
        time.sleep(duration)

    show_status("BOOTING...", (255, 0, 0), 1.0) # Red text

    # 1. Wi-Fi Progress
    show_status("WIFI...", (255, 255, 0), 1.0) # Yellow
    
    # Blink LED while connecting
    retry_count = 0
    while not spotify_client.connect_wifi():
        led.value(not led.value()) # Toggle LED
        time.sleep(1)
        retry_count += 1
        if retry_count > 30: # After 30s, show error
            show_status("WIFI ERR", (255, 0, 0), 3.0)

    led.on() # Solid LED means Wi-Fi Connected
    
    # 2. Time Sync
    show_status("SYNC TIME", (0, 255, 255), 1.0) # Cyan
    spotify_client.sync_time()
    
    # 3. Spotify Token
    show_status("SPOTIFY...", (0, 255, 0), 1.0) # Green
    
    access_token = None
    last_token_refresh = 0
    last_spotify_check = 0
    current_art_url = None
    
    # Initialize JPEG decoder
    jd = jpegdec.JPEG(renderer.graphics)
    
    led.off() # LED off means "Running normally"
    print("Starting Main Loop...")
    
    # We load a placeholder so something shows even before Spotify syncs
    show_status("READY", (0, 255, 0), 1.0)
    
    while True:
        try:
            now = time.time()
            
            # 1. Background Tasks (Only check every 15 seconds)
            if now - last_spotify_check > 15:
                last_spotify_check = now
                
                # Check token
                if access_token is None or (now - last_token_refresh > 3000):
                    access_token = spotify_client.get_access_token()
                    last_token_refresh = now
                
                # Check track
                new_url = spotify_client.get_current_track_art_url(access_token)
                if new_url and new_url != current_art_url:
                    if spotify_client.download_album_art(new_url):
                        current_art_url = new_url
                        renderer.clear()
                        jd.open_file("/album.jpg")
                        jd.decode(0, 0, jpegdec.JPEG_SCALE_FULL)
                        renderer.save_clean_frame() # Save the clean album art state

            # Restore the clean frame (removes old clocks or overlay trails)
            renderer.restore_clean_frame()

            # 2. Clock Overlay
            if config.SHOW_CLOCK:
                hh, mm, ss = spotify_client.get_local_time()
                clock_str = f"{hh:02}:{mm:02}"
                renderer.draw_text(clock_str, config.CLOCK_POSITION[0], config.CLOCK_POSITION[1], config.CLOCK_COLOR)

            # 3. CRITICAL: Atomic Double Buffer Flip
            renderer.update_display()
            
            # Small delay on Core 0 to prevent 100% CPU lock, making Core 1 thread rendering extremely smooth
            time.sleep(0.1)
            
        except Exception as e:
            import gc
            print(f"Error in main loop: {e}")
            gc.collect()
            time.sleep(1)


if __name__ == "__main__":
    main()

