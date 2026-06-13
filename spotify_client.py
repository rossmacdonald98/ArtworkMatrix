# spotify_client.py - Network and Spotify API Handler
import network
import time
import urequests as requests
import ntptime
import gc
import config
import os

def connect_wifi():
    wlan = network.WLAN(network.STA_IF)
    if not wlan.active():
        wlan.active(True)
    
    if wlan.isconnected():
        return True

    print(f"Connecting to {config.WIFI_SSID}...")
    try:
        wlan.connect(config.WIFI_SSID, config.WIFI_PASSWORD)
        # Wait for connection with 10s timeout
        for _ in range(10):
            if wlan.isconnected():
                print("Connected! IP:", wlan.ifconfig()[0])
                return True
            time.sleep(1)
    except Exception as e:
        print(f"Wi-Fi Connection Error: {e}")
        
    return wlan.isconnected()

def sync_time():
    import usocket as socket
    import ustruct as struct
    
    # List of reliable NTP server IP addresses (bypasses DNS blocking completely)
    ntp_servers = ["162.159.200.1", "216.239.35.0", "129.6.15.28"]
    
    for server in ntp_servers:
        try:
            print(f"Trying NTP sync with {server}...")
            NTP_QUERY = bytearray(48)
            NTP_QUERY[0] = 0x1B
            
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(1.5) # 1.5 second timeout per attempt
            s.sendto(NTP_QUERY, (server, 123))
            msg, address = s.recvfrom(48)
            s.close()
            
            val = struct.unpack("!I", msg[40:44])[0]
            # GMT epoch offset calculation
            EPOCH_YEAR = time.localtime(0)[0]
            if EPOCH_YEAR == 2000:
                val -= 3155673600
            else:
                val -= 2208988800
                
            import machine
            rtc = machine.RTC()
            tm = time.localtime(val)
            rtc.datetime((tm[0], tm[1], tm[2], tm[6] + 1, tm[3], tm[4], tm[5], 0))
            print("Time synced via NTP IP:", server)
            return True
        except Exception as e:
            print(f"NTP IP {server} failed:", e)
            
    print("All NTP sync attempts failed. Proceeding with clock at 0.")
    return False

def get_access_token():
    # Fetch a temporary access token using the refresh token
    url = "https://accounts.spotify.com/api/token"
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    payload = f"grant_type=refresh_token&refresh_token={config.REFRESH_TOKEN}&client_id={config.CLIENT_ID}&client_secret={config.CLIENT_SECRET}"
    
    try:
        # We use a standard POST here as it's small
        resp = requests.post(url, data=payload, headers=headers)
        data = resp.json()
        token = data.get("access_token")
        resp.close()
        gc.collect()
        return token
    except Exception as e:
        print("Token refresh failed:", e)
        return None

def get_current_track_info(access_token):
    # Query Spotify 'currently-playing' endpoint
    url = "https://api.spotify.com/v1/me/player/currently-playing"
    headers = {"Authorization": f"Bearer {access_token}"}
    
    try:
        # Use stream=True to read line by line and avoid memory overflow
        resp = requests.get(url, headers=headers, stream=True)
        if resp.status_code != 200:
            resp.close()
            return None
            
        # Scan for metadata and the smallest image URL
        info = {
            "url": None,
            "progress_ms": 0,
            "duration_ms": 0,
            "is_playing": False
        }
        
        while True:
            line = resp.raw.readline()
            if not line:
                break
            try:
                line_str = line.decode('utf-8')
                
                # Extract progress_ms
                if '"progress_ms"' in line_str:
                    parts = line_str.split(':')
                    if len(parts) >= 2:
                        val = parts[1].strip().strip(',').strip('}')
                        info["progress_ms"] = int(val)
                
                # Extract duration_ms
                if '"duration_ms"' in line_str:
                    parts = line_str.split(':')
                    if len(parts) >= 2:
                        val = parts[1].strip().strip(',').strip('}')
                        info["duration_ms"] = int(val)

                # Extract is_playing
                if '"is_playing"' in line_str:
                    info["is_playing"] = "true" in line_str.lower()
                
                # Extract image URL
                if '"url"' in line_str and "https://i.scdn.co/image/" in line_str:
                    # Extract URL between quotes
                    start = line_str.find('https://')
                    end = line_str.find('"', start)
                    info["url"] = line_str[start:end]
            except:
                continue # Skip lines that can't be decoded
        
        resp.close()
        gc.collect()
        return info
    except Exception as e:
        print("Failed to get track info:", e)
        return None

def download_album_art(url):
    if not url:
        return False
    
    try:
        print(f"Downloading artwork: {url}")
        resp = requests.get(url, stream=True)
        if resp.status_code == 200:
            # Get total size if available for progress calculation
            total_size = int(resp.headers.get("Content-Length", 0))
            downloaded = 0
            
            with open("/album.jpg", "wb") as f:
                while True:
                    chunk = resp.raw.read(512)
                    if not chunk:
                        break
                    f.write(chunk)
                    downloaded += len(chunk)
                    
                    # Print progress every ~5KB
                    if total_size > 0:
                        percent = (downloaded / total_size) * 100
                        if downloaded % 5120 < 512: # Only print occasionally
                            print(f"Progress: {percent:.1f}% ({downloaded}/{total_size} bytes)")
                    else:
                        if downloaded % 5120 < 512:
                            print(f"Downloaded: {downloaded} bytes")
                            
            print("Download complete!")
            resp.close()
            gc.collect()
            return True
        resp.close()
    except Exception as e:
        print("Artwork download failed:", e)
    return False

def get_local_time():
    # Returns (HH, MM, SS) adjusted for timezone
    t = time.time() + (config.TIME_ZONE_OFFSET * 3600)
    tm = time.localtime(t)
    return tm[3], tm[4], tm[5]
