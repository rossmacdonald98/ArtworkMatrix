# spotify_client.py - Network and Spotify API Handler
import network
import time
import urequests as requests
import ntptime
import gc
import config

_wifi_connecting = False
_wifi_start_time = 0
_last_wifi_poll = 0
_wifi_index = 0  # Which network in WIFI_NETWORKS to try next

# DNS IP cache to bypass blocking socket.getaddrinfo during active loops
_dns_cache = {}

def _ensure_host_cached(host):
    """Lazily resolve and cache a host's IP. Called on first API use per host.
    Once cached, all subsequent requests use the IP directly (zero DNS blocking)."""
    if host in _dns_cache:
        return
    import usocket as socket
    try:
        print(f"[DNS] Resolving {host} (one-time)...")
        addr_info = socket.getaddrinfo(host, 443)
        if addr_info:
            _dns_cache[host] = addr_info[0][-1][0]
            print(f"[DNS] Cached {host} -> {_dns_cache[host]}")
    except Exception as e:
        print(f"[DNS] Failed to resolve {host}: {e}")
        # Will fall through to domain-based URL on next request — DNS happens in socket layer

def connect_wifi():
    global _wifi_connecting, _wifi_start_time, _last_wifi_poll, _wifi_index
    wlan = network.WLAN(network.STA_IF)
    if not wlan.active():
        wlan.active(True)
    
    now = time.ticks_ms()
    
    # Only poll wlan status at most once every 250ms to prevent overwhelming the CYW43 chip
    if time.ticks_diff(now, _last_wifi_poll) < 250:
        return None
    _last_wifi_poll = now
    
    if wlan.isconnected():
        _wifi_connecting = False
        ip_addr = wlan.ifconfig()[0]
        return ip_addr

    # If currently connecting, check for fast-fail status codes
    if _wifi_connecting:
        try:
            status = wlan.status()
        except:
            status = None
        # CYW43 status codes: 2=WRONG_PASSWORD, 3=NO_AP_FOUND, 4=CONNECT_FAIL
        if status in (2, 3, 4):
            print(f"  Fast fail (code {status}) — moving to next network")
            _wifi_connecting = False
            _wifi_index = (_wifi_index + 1) % len(config.WIFI_NETWORKS)
            return None
        # Also move on after 5 second timeout instead of 15
        if time.ticks_diff(now, _wifi_start_time) > 5000:
            print("  Connection timed out — moving to next network")
            _wifi_connecting = False
            _wifi_index = (_wifi_index + 1) % len(config.WIFI_NETWORKS)
            return None
        return None

    # Not connected and not currently connecting — try the next network
    ssid, password = config.WIFI_NETWORKS[_wifi_index]
    print(f"Connecting to [{_wifi_index+1}/{len(config.WIFI_NETWORKS)}] {ssid}...")
    try:
        wlan.connect(ssid, password)
        _wifi_connecting = True
        _wifi_start_time = now
    except Exception as e:
        print(f"Wi-Fi Connection Error: {e}")
        _wifi_connecting = False
        _wifi_index = (_wifi_index + 1) % len(config.WIFI_NETWORKS)
            
    return None

def print_network_status():
    """Print Wi-Fi diagnostics: SSID, IP, signal, DNS cache state."""
    import network
    wlan = network.WLAN(network.STA_IF)
    print("--- NETWORK STATUS ---")
    print(f"  Active: {wlan.active()}")
    print(f"  Connected: {wlan.isconnected()}")
    if wlan.isconnected():
        ip, mask, gw, dns = wlan.ifconfig()
        print(f"  SSID: {wlan.config('ssid')}")
        print(f"  IP: {ip}")
        print(f"  Gateway: {gw}")
        print(f"  DNS: {dns}")
        try:
            status = wlan.status()
            # Common MicroPython CYW43 status codes
            status_map = {0: "IDLE", 1: "CONNECTING", 2: "WRONG_PASSWORD", 3: "NO_AP_FOUND", 4: "CONNECT_FAIL", 5: "GOT_IP", 10: "DISCONNECTED"}
            desc = status_map.get(status, f"UNKNOWN({status})")
            print(f"  WLAN Status: {desc}")
        except:
            pass
        try:
            rssi = wlan.status('rssi')
            print(f"  Signal: {rssi} dBm")
        except:
            pass
    else:
        print("  (not connected)")
    print(f"  DNS Cache: {len(_dns_cache)} entries -> {dict(_dns_cache)}")
    print("----------------------")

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
    import uselect as select
    
    # List of reliable NTP server IP addresses (bypasses DNS blocking completely)
    ntp_servers = ["162.159.200.1", "216.239.35.0", "129.6.15.28"]
    
    for server in ntp_servers:
        try:
            if callback: callback()
            print(f"Trying NTP sync with {server}...")
            NTP_QUERY = bytearray(48)
            NTP_QUERY[0] = 0x1B
            
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(0.0) # Non-blocking socket for select polling
            s.sendto(NTP_QUERY, (server, 123))
            
            poller = select.poll()
            poller.register(s, select.POLLIN)
            
            # Wait for response with high-frequency animation updates
            msg = None
            for _ in range(100): # 100 * 10ms = 1s total wait
                if callback: callback()
                
                # Check for readability with a 10ms timeout (no exceptions raised!)
                events = poller.poll(10)
                if events:
                    try:
                        msg, address = s.recvfrom(48)
                        if msg: break
                    except:
                        pass
            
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
    host = "accounts.spotify.com"
    _ensure_host_cached(host)  # Lazy one-time DNS — cached for all future calls
    ip = _dns_cache.get(host, host) # Use cached IP if available, fallback to domain string
    url = f"https://{ip}/api/token"
    
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "Host": host # MUST supply Host header when connecting directly via IP
    }
    payload = f"grant_type=refresh_token&refresh_token={config.REFRESH_TOKEN}&client_id={config.CLIENT_ID}&client_secret={config.CLIENT_SECRET}"
    resp = None
    try:
        if callback: callback()
        print(f"POSTing to Spotify Token API ({ip})...")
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
    host = "api.spotify.com"
    _ensure_host_cached(host)  # Lazy one-time DNS — cached for all future calls
    ip = _dns_cache.get(host, host) # Use cached IP if available, fallback to domain string
    url = f"https://{ip}/v1/me/player/currently-playing"
    
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Host": host # MUST supply Host header when connecting directly via IP
    }
    resp = None
    try:
        if callback: callback()
        print(f"Fetching currently playing info ({ip})...")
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

def download_album_art(url, on_progress=None):
    if not url:
        return None
    
    # Lazy one-time DNS for the image CDN — cached for all future calls
    host = "i.scdn.co"
    _ensure_host_cached(host)
    
    # Check if url contains the image host and we have its IP cached
    if host in _dns_cache and url.startswith("https://i.scdn.co/"):
        ip = _dns_cache[host]
        # Re-route request URL via cached IP address to bypass blocking DNS lookups
        url_route = url.replace("https://i.scdn.co/", f"https://{ip}/")
        headers = {"Host": host}
        print(f"Downloading artwork to RAM ({ip}): {url}")
    else:
        url_route = url
        headers = {}
        print(f"Downloading artwork to RAM: {url}")
        
    resp = None
    try:
        resp = requests.get(url_route, headers=headers, stream=True)
        if resp.status_code == 200:
            # Get total size if available for progress calculation
            total_size = int(resp.headers.get("Content-Length", 0))
            downloaded = 0
            chunks = []
            
            while True:
                chunk = resp.raw.read(512)
                if not chunk:
                    break
                chunks.append(chunk)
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
                        
            print("Download complete (RAM)!")
            return b"".join(chunks)
    except Exception as e:
        print("Artwork RAM download failed:", e)
    finally:
        if resp:
            try:
                resp.close()
            except:
                pass
        gc.collect()
    return None

def get_local_time():
    # Returns (HH, MM, SS) adjusted for timezone
    t = time.time() + (config.TIME_ZONE_OFFSET * 3600)
    tm = time.localtime(t)
    return tm[3], tm[4], tm[5]
