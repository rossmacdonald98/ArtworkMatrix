# spotify_client.py - Network and Spotify API Handler
import network
import time
import urequests as requests
import ntptime
import gc
import config
import os

_wifi_connecting = False
_wifi_start_time = 0

def connect_wifi():
    global _wifi_connecting, _wifi_start_time
    wlan = network.WLAN(network.STA_IF)
    if not wlan.active():
        wlan.active(True)
    
    if wlan.isconnected():
        _wifi_connecting = False
        return wlan.ifconfig()[0]

    now = time.ticks_ms()
    # If not connecting, or if we have been connecting for more than 15 seconds (timeout, retry)
    if not _wifi_connecting or (time.ticks_diff(now, _wifi_start_time) > 15000):
        print(f"Connecting to {config.WIFI_SSID}...")
        try:
            wlan.connect(config.WIFI_SSID, config.WIFI_PASSWORD)
            _wifi_connecting = True
            _wifi_start_time = now
        except Exception as e:
            print(f"Wi-Fi Connection Error: {e}")
            _wifi_connecting = False
            
    return None

def start_ap_mode(ssid="PicoSpotify-Setup"):
    ap = network.WLAN(network.AP_IF)
    ap.config(essid=ssid, password="") # No password for setup
    ap.active(True)
    ip = ap.ifconfig()[0]
    print(f"AP Mode Started. Connect to {ssid}. IP: {ip}")
    return ip

def sync_time(callback=None):
    import usocket as socket
    import ustruct as struct
    
    # List of reliable NTP server IP addresses (bypasses DNS blocking completely)
    ntp_servers = ["162.159.200.1", "216.239.35.0", "129.6.15.28"]
    
    for server in ntp_servers:
        try:
            if callback: callback()
            print(f"Trying NTP sync with {server}...")
            NTP_QUERY = bytearray(48)
            NTP_QUERY[0] = 0x1B
            
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(0.01) # Ultra-short timeout for maximum animation fluidity
            s.sendto(NTP_QUERY, (server, 123))
            
            # Wait for response with high-frequency animation updates
            msg = None
            for _ in range(100): # 100 * 10ms = 1s total wait
                if callback: callback()
                try:
                    msg, address = s.recvfrom(48)
                    if msg: break
                except:
                    pass # Timeout reached, continue loop to keep animation moving
            
            s.close()
            
            if not msg: continue
            # Unpack the transmit timestamp (seconds since 1900)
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

def get_access_token(callback=None):
    # Fetch a temporary access token using the refresh token
    url = "https://accounts.spotify.com/api/token"
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    payload = f"grant_type=refresh_token&refresh_token={config.REFRESH_TOKEN}&client_id={config.CLIENT_ID}&client_secret={config.CLIENT_SECRET}"
    resp = None
    try:
        if callback: callback()
        print("POSTing to Spotify Token API...")
        resp = requests.post(url, data=payload, headers=headers)
        if callback: callback()
        print(f"Token Response Status: {resp.status_code}")
        data = resp.json()
        token = data.get("access_token")
        if not token:
            print(f"Token Error Data: {data}")
        return token
    except Exception as e:
        print("Token refresh failed:", e)
        return None
    finally:
        if resp:
            try:
                resp.close()
            except:
                pass
        gc.collect()

def get_current_track_info(access_token, callback=None):
    # Query Spotify 'currently-playing' endpoint
    url = "https://api.spotify.com/v1/me/player/currently-playing"
    headers = {"Authorization": f"Bearer {access_token}"}
    resp = None
    try:
        if callback: callback()
        print("Fetching currently playing info...")
        # Use stream=True to read chunks and avoid memory overflow
        resp = requests.get(url, headers=headers, stream=True)
        if callback: callback()
        print(f"Track Info Status: {resp.status_code}")
        
        if resp.status_code == 204: # No content (nothing playing)
            print("Nothing currently playing.")
            return None
            
        if resp.status_code != 200:
            print(f"Error fetching track info: {resp.status_code}")
            return None
            
        # Scan for metadata and the smallest image URL
        info = {
            "url": None,
            "progress_ms": 0,
            "duration_ms": 0,
            "is_playing": False
        }
        
        carry = ""
        while True:
            if callback: callback()
            chunk_bytes = resp.raw.read(512)
            if not chunk_bytes:
                break
            
            try:
                chunk_str = carry + chunk_bytes.decode('utf-8', 'ignore')
            except Exception:
                chunk_str = carry + "".join(chr(b) for b in chunk_bytes if 32 <= b < 127)
                
            # Keep the last 128 chars to cover keys/values split across chunks
            carry = chunk_str[-128:] if len(chunk_str) > 128 else chunk_str
            
            # Extract progress_ms
            if '"progress_ms"' in chunk_str:
                idx = chunk_str.find('"progress_ms"')
                idx_colon = chunk_str.find(':', idx)
                if idx_colon != -1:
                    idx_end = len(chunk_str)
                    for char in [',', '}', '\n']:
                        c_idx = chunk_str.find(char, idx_colon)
                        if c_idx != -1 and c_idx < idx_end:
                            idx_end = c_idx
                    val = chunk_str[idx_colon+1:idx_end].strip()
                    try:
                        info["progress_ms"] = int(val)
                    except:
                        pass
            
            # Extract duration_ms
            if '"duration_ms"' in chunk_str:
                idx = chunk_str.find('"duration_ms"')
                idx_colon = chunk_str.find(':', idx)
                if idx_colon != -1:
                    idx_end = len(chunk_str)
                    for char in [',', '}', '\n']:
                        c_idx = chunk_str.find(char, idx_colon)
                        if c_idx != -1 and c_idx < idx_end:
                            idx_end = c_idx
                    val = chunk_str[idx_colon+1:idx_end].strip()
                    try:
                        info["duration_ms"] = int(val)
                    except:
                        pass

            # Extract is_playing
            if '"is_playing"' in chunk_str:
                idx = chunk_str.find('"is_playing"')
                idx_colon = chunk_str.find(':', idx)
                if idx_colon != -1:
                    idx_end = len(chunk_str)
                    for char in [',', '}', '\n']:
                        c_idx = chunk_str.find(char, idx_colon)
                        if c_idx != -1 and c_idx < idx_end:
                            idx_end = c_idx
                    val = chunk_str[idx_colon+1:idx_end].strip().lower()
                    info["is_playing"] = "true" in val

            # Extract image URL (find all image URLs; the last one is the smallest 64x64)
            if '"url"' in chunk_str and "https://i.scdn.co/image/" in chunk_str:
                idx = 0
                while True:
                    idx = chunk_str.find('https://i.scdn.co/image/', idx)
                    if idx == -1:
                        break
                    idx_end = chunk_str.find('"', idx)
                    if idx_end != -1:
                        info["url"] = chunk_str[idx:idx_end]
                        idx = idx_end
                    else:
                        break
                        
        return info
    except Exception as e:
        print("Failed to get track info:", e)
        return None
    finally:
        if resp:
            try:
                resp.close()
            except:
                pass
        gc.collect()

def download_album_art(url, filename="/album.jpg", on_progress=None):
    if not url:
        return False
    
    resp = None
    try:
        print(f"Downloading artwork to {filename}: {url}")
        resp = requests.get(url, stream=True)
        if resp.status_code == 200:
            # Get total size if available for progress calculation
            total_size = int(resp.headers.get("Content-Length", 0))
            downloaded = 0
            
            with open(filename, "wb") as f:
                while True:
                    chunk = resp.raw.read(512)
                    if not chunk:
                        break
                    f.write(chunk)
                    downloaded += len(chunk)
                    
                    # Call the animation callback if provided
                    if on_progress:
                        on_progress()
                    
                    # Print progress every ~5KB
                    if total_size > 0:
                        percent = (downloaded / total_size) * 100
                        if downloaded % 5120 < 512: # Only print occasionally
                            print(f"Progress: {percent:.1f}% ({downloaded}/{total_size} bytes)")
                    else:
                        if downloaded % 5120 < 512:
                            print(f"Downloaded: {downloaded} bytes")
                            
            print("Download complete!")
            return True
    except Exception as e:
        print("Artwork download failed:", e)
    finally:
        if resp:
            try:
                resp.close()
            except:
                pass
        gc.collect()
    return False

def get_local_time():
    # Returns (HH, MM, SS) adjusted for timezone
    t = time.time() + (config.TIME_ZONE_OFFSET * 3600)
    tm = time.localtime(t)
    return tm[3], tm[4], tm[5]
