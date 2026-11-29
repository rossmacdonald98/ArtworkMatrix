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

# --- Refresh token persistence ---
# Spotify may rotate refresh tokens; if we don't save the new one and the old
# one gets revoked, the device is bricked until manual re-auth. Store the
# latest token in /token.txt (overrides config.py at boot).
_TOKEN_PATH = "/token.txt"

def _load_persisted_refresh_token():
    try:
        with open(_TOKEN_PATH) as f:
            tok = f.read().strip()
        if tok:
            config.REFRESH_TOKEN = tok
            print("[Token] Loaded refresh token from /token.txt")
    except OSError:
        pass  # No persisted token yet — use config.py default
    except Exception as e:
        print(f"[Token] Failed loading persisted token: {e}")

def _save_persisted_refresh_token(tok):
    try:
        with open(_TOKEN_PATH, "w") as f:
            f.write(tok)
        print("[Token] New refresh token persisted to /token.txt")
    except Exception as e:
        print(f"[Token] Failed persisting refresh token: {e}")

_load_persisted_refresh_token()

def wifi_connected():
    """Cheap connectivity check for the main loop's drop-detection."""
    try:
        return network.WLAN(network.STA_IF).isconnected()
    except Exception:
        return False

# Last error string from wlan.connect() — used by main.py to detect a wedged
# CYW43 chip (EPERM on every attempt = chip needs a hard reset).
_last_connect_error = None
_eperm_count = 0  # Consecutive EPERM connect failures (wedge detector)

def reset_wifi_state():
    """Force Wi-Fi to re-attempt connection with current config.WIFI_NETWORKS.
    Call this after BLE config changes the Wi-Fi credentials."""
    global _wifi_connecting, _wifi_start_time, _last_wifi_poll, _wifi_index
    print("[WiFi] Resetting Wi-Fi state — will retry with updated credentials")
    try:
        wlan = network.WLAN(network.STA_IF)
        if wlan.isconnected():
            wlan.disconnect()
    except Exception:
        pass
    _wifi_connecting = False
    _wifi_start_time = 0
    _last_wifi_poll = 0
    _wifi_index = 0

# DNS IP cache to bypass blocking socket.getaddrinfo during active loops
# Each entry: host -> (ip, timestamp_ms)
# TTL: 24 hours — stale IPs are cleared on failure or after expiry
_dns_cache = {}
_DNS_CACHE_TTL_MS = 24 * 60 * 60 * 1000  # 24 hours

def _ensure_host_cached(host):
    """Lazily resolve and cache a host's IP. Called on first API use per host.
    Once cached, all subsequent requests use the IP directly (zero DNS blocking).
    Entries expire after _DNS_CACHE_TTL_MS to handle IP changes over long uptimes."""
    import usocket as socket
    now = time.ticks_ms()
    if host in _dns_cache:
        ip, cached_at = _dns_cache[host]
        # Check TTL expiry
        if time.ticks_diff(now, cached_at) < _DNS_CACHE_TTL_MS:
            return
        # Expired — remove and re-resolve
        print(f"[DNS] Cache expired for {host}, re-resolving...")
        del _dns_cache[host]
    try:
        print(f"[DNS] Resolving {host} (one-time)...")
        addr_info = socket.getaddrinfo(host, 443)
        if addr_info:
            _dns_cache[host] = (addr_info[0][-1][0], now)
            print(f"[DNS] Cached {host} -> {_dns_cache[host][0]}")
    except Exception as e:
        print(f"[DNS] Failed to resolve {host}: {e}")
        # Will fall through to domain-based URL on next request — DNS happens in socket layer

def _get_cached_ip(host):
    """Return the cached IP for a host, or the host itself if not cached."""
    entry = _dns_cache.get(host)
    if entry:
        return entry[0]
    return host

def _invalidate_dns(host):
    """Remove a host from the DNS cache (call on persistent connection failures)."""
    if host in _dns_cache:
        print(f"[DNS] Invalidating cached entry for {host}")
        del _dns_cache[host]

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

    # Guard against empty WIFI_NETWORKS list (e.g. user deleted all via BLE UI)
    if len(config.WIFI_NETWORKS) == 0:
        print("[WiFi] No networks configured — cannot connect")
        return None

    # If currently connecting, check for fast-fail status codes
    if _wifi_connecting:
        try:
            status = wlan.status()
        except Exception:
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
    global _last_connect_error
    _last_connect_error = None
    try:
        wlan.connect(ssid, password)
        _wifi_connecting = True
        _wifi_start_time = now
    except Exception as e:
        print(f"Wi-Fi Connection Error: {e}")
        _last_connect_error = str(e)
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
        except Exception:
            pass
        try:
            rssi = wlan.status('rssi')
            print(f"  Signal: {rssi} dBm")
        except Exception:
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
                    except Exception:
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
    # NOTE: Must use the hostname (not cached IP) in the URL — HTTPS to a CDN
    # IP without SNI causes HTTP 421 (Misdirected Request) from Fastly.
    host = "accounts.spotify.com"
    url = f"https://{host}/api/token"

    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
    }
    payload = f"grant_type=refresh_token&refresh_token={config.REFRESH_TOKEN}&client_id={config.CLIENT_ID}&client_secret={config.CLIENT_SECRET}"
    resp = None
    try:
        if callback: callback()
        print(f"POSTing to Spotify Token API ({host})...")
        resp = requests.post(url, data=payload, headers=headers)
        if callback: callback()
        print(f"Token Response Status: {resp.status_code}")
        
        if resp.status_code != 200:
            print(f"[Spotify] Token API returned HTTP {resp.status_code}")
            if resp.status_code in (401, 403):
                print("[Spotify] Refresh token may be expired or revoked")
            elif resp.status_code == 429:
                retry_after = resp.headers.get("Retry-After", "unknown")
                print(f"[Spotify] Rate limited — Retry-After: {retry_after}s")
            # Invalidate DNS in case the IP went stale
            _invalidate_dns(host)
            return None
        
        data = resp.json()
        token = data.get("access_token")
        if not token:
            print(f"Token Error Data: {data}")
            return None
        # Spotify rotates refresh tokens — persist any new one so a revoked
        # old token doesn't brick the device.
        new_refresh = data.get("refresh_token")
        if new_refresh and new_refresh != config.REFRESH_TOKEN:
            print("[Token] Refresh token rotated by Spotify — persisting new one")
            config.REFRESH_TOKEN = new_refresh
            _save_persisted_refresh_token(new_refresh)
        return token
    except Exception as e:
        print("Token refresh failed:", e)
        # Invalidate DNS — stale IP could be the cause
        _invalidate_dns(host)
        return None
    finally:
        if resp:
            try:
                resp.close()
            except Exception:
                pass
        gc.collect()

def get_current_track_info(access_token, callback=None, collect_after=True):
    # Query Spotify 'currently-playing' endpoint
    # NOTE: hostname in URL (not cached IP) so TLS sends correct SNI —
    # IP-based URLs cause HTTP 421 on Spotify's CDN.
    host = "api.spotify.com"
    url = f"https://{host}/v1/me/player/currently-playing"

    headers = {
        "Authorization": f"Bearer {access_token}",
    }
    resp = None
    try:
        if callback: callback()
        print(f"Fetching currently playing info ({host})...")
        # Use stream=True to read chunks and avoid memory overflow
        resp = requests.get(url, headers=headers, stream=True)
        if callback: callback()
        print(f"Track Info Status: {resp.status_code}")
        
        if resp.status_code == 204: # No content (nothing playing)
            print("Nothing currently playing.")
            # A 204 is a definitive playback state, not a transport/API error.
            # Let main.py clear stale `is_playing` so its idle timeout can run.
            return {
                "url": None,
                "progress_ms": 0,
                "duration_ms": 0,
                "is_playing": False,
            }
            
        if resp.status_code != 200:
            print(f"Error fetching track info: {resp.status_code}")
            if resp.status_code in (401, 403):
                print("[Spotify] Access token may be expired")
            elif resp.status_code == 429:
                retry_after = resp.headers.get("Retry-After", "unknown")
                print(f"[Spotify] Rate limited — Retry-After: {retry_after}s")
            _invalidate_dns(host)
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
                    except Exception:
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
                    except Exception:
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
        _invalidate_dns(host)
        return None
    finally:
        if resp:
            try:
                resp.close()
            except Exception:
                pass
        if collect_after:
            gc.collect()

def download_album_art(url, on_progress=None):
    if not url:
        return None
    
    # Maximum image size to accept — prevents MemoryError on the Pico's limited heap
    MAX_ART_SIZE = 60 * 1024  # 60 KB — plenty for a 64x64 display
    
    # NOTE: hostname in URL (not cached IP) so TLS sends correct SNI —
    # IP-based URLs cause HTTP 421 on Spotify's image CDN.
    host = "i.scdn.co"
    if url.startswith("https://i.scdn.co/"):
        headers = {}
        url_route = url
        print(f"Downloading artwork to RAM: {url}")
    else:
        headers = {}
        url_route = url
        print(f"Downloading artwork to RAM: {url}")
        
    resp = None
    try:
        # Free heap before the download — the chunk list + join needs headroom
        gc.collect()
        resp = requests.get(url_route, headers=headers, stream=True)
        if resp.status_code == 200:
            # Get total size if available for progress calculation
            total_size = int(resp.headers.get("Content-Length", 0))
            if total_size > MAX_ART_SIZE:
                print(f"[Art] Image too large ({total_size} bytes > {MAX_ART_SIZE} limit) — aborting")
                return None
            downloaded = 0
            chunks = []
            # Reusable read buffer — avoids a fresh 512B allocation per chunk
            buf = bytearray(512)
            
            while True:
                chunk = resp.raw.readinto(buf)
                if not chunk:
                    break
                downloaded += chunk
                if downloaded > MAX_ART_SIZE:
                    print(f"[Art] Exceeded {MAX_ART_SIZE} bytes during download — aborting")
                    del chunks
                    return None
                chunks.append(bytes(buf[:chunk]))
                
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
        _invalidate_dns(host)
    finally:
        if resp:
            try:
                resp.close()
            except Exception:
                pass
        gc.collect()
    return None

def get_local_time():
    # Returns (HH, MM, SS) adjusted for timezone
    t = time.time() + (config.TIME_ZONE_OFFSET * 3600)
    tm = time.localtime(t)
    return tm[3], tm[4], tm[5]

# --- Periodic NTP re-sync ---
# If NTP fails at boot, the clock starts at epoch 0 (2000-01-01).
# This triggers a re-sync attempt every hour so the clock eventually corrects.
_last_ntp_resync_ms = 0
_NTP_RESYNC_INTERVAL_MS = 60 * 60 * 1000  # 1 hour

def maybe_resync_time():
    """Call periodically from the main loop. Re-syncs NTP every hour.
    Returns True if a sync attempt was made (and succeeded)."""
    global _last_ntp_resync_ms
    now = time.ticks_ms()
    if time.ticks_diff(now, _last_ntp_resync_ms) < _NTP_RESYNC_INTERVAL_MS:
        return False
    _last_ntp_resync_ms = now
    # Only re-sync if the clock looks wrong (year < 2024)
    tm = time.localtime()
    if tm[0] < 2024:
        print("[NTP] Clock looks wrong, attempting re-sync...")
        return sync_time()
    return False
