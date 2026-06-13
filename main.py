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
    
    # Initialize JPEG decoder early
    jd = jpegdec.JPEG(renderer.graphics)
    
    # 1. Wi-Fi Progress
    # Blink LED while connecting
    retry_count = 0
    while not spotify_client.connect_wifi():
        led.value(not led.value()) # Toggle LED
        time.sleep(1)
        retry_count += 1
        if retry_count > 30: # After 30s, show error
            renderer.clear()
            renderer.draw_text("WIFI ERR", 2, 32, (255, 0, 0))
            renderer.update_display()

    led.on() # Solid LED means Wi-Fi Connected
    
    # 2. Time Sync
    spotify_client.sync_time()
    
    # 3. Spotify Token
    access_token = None
    last_token_refresh = 0
    last_spotify_check = 0
    current_art_url = None
    
    led.off() # LED off means "Running normally"
    print("Starting Main Loop...")
    
    # Placeholder while waiting for first Spotify sync
    renderer.clear()
    renderer.draw_text("READY", 16, 28, (0, 255, 0))
    renderer.update_display()
    renderer.save_clean_frame()
    
    while True:
        try:
            now = time.time()
            
            # 1. Background Tasks (Polled every 5 seconds for responsiveness)
            if now - last_spotify_check > 5:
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
                        # Slide Transition:
                        # 1. Decode new image into graphics
                        jd.open_file("/album.jpg")
                        jd.decode(0, 0, jpegdec.JPEG_SCALE_FULL)
                        
                        # 2. Trigger the slide (this will composite old art with new art)
                        renderer.transition_slide(speed=config.TRANSITION_SPEED) 
                        print("Transition Complete.")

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

