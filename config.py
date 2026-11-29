# config.py - Centralized System Configuration
# IMPORTANT (RP2350 / Pico 2): SIO register offsets shifted in this chip.
# GPIO_OUT_SET = 0x18, GPIO_OUT_CLR = 0x20. 
# These are handled in matrix_ui.py direct pointers.

# Wi-Fi Credentials (list of (SSID, PASSWORD) tuples - cycles through on connection failure)
WIFI_NETWORKS = [
    ("Parkstone2", "Stone2park"),
    # Add more networks below, e.g.:
    # ("HomeWiFi", "password123"),
    # ("OfficeWiFi", "password456"),
]

# Spotify API Credentials
# Get these from https://developer.spotify.com/dashboard
CLIENT_ID = "b561bb71a52c4366a99c433051eb92a5"
CLIENT_SECRET = "081ae69bdf4f423480ce73ed0e1a5710"
# Follow Spotify Auth Flow to get a persistent Refresh Token
REFRESH_TOKEN = "AQAxPDQwFS4Xt6jWnEkIRtzbGrzakSPCXJHCgP-Ip0TQKUlNk4TuodOUqMiq2GUk10UsTY9fZnDb07vNMg6wVua0SNpd40TvC5X1WFqilqk3n552VPHQifKSy6sEQxqLC-M"
SPOTIFY_POLL_INTERVAL = 10 # Seconds between Spotify polls; BLE-configurable 10–300s
IDLE_TIMEOUT_MINUTES = 15 # Show animated idle artwork after this many minutes without playback
IDLE_ART_MODE = 0         # 0 = abstract gradient, 1 = lava lamp
IDLE_ART_PALETTE = 4      # 0-3 curated palettes, 4 slowly cycles through all palettes
IDLE_ART_SPEED = 2.0      # 0.1 (very slow) to 10 (faster movement)
IDLE_ART_SCALE = 2        # 1 (large flowing forms) to 5 (smaller forms)
IDLE_ART_DENSITY = 6      # Maximum simultaneously active lava blobs, 1 to 16

# Display Configuration (64x64 HUB75)
MATRIX_WIDTH = 64
MATRIX_HEIGHT = 64
BRIGHTNESS = 0.5  # 0.0 to 1.0
GAMMA = 2.3       # 1.0 to 3.0 (2.2-2.6 is sweet spot for LEDs)
CONTRAST = 1.2    # 1.0 is neutral, 1.2-1.5 makes it "pop"
TRANSITION_SPEED = 1 # Lower is slower/smoother, higher is faster

# Clock & Overlay Settings
SHOW_CLOCK = False
CLOCK_COLOR = (255, 255, 255)  # RGB tuple
CLOCK_POSITION = (2, 2)        # X, Y coordinates
TIME_ZONE_OFFSET = 0           # In hours (e.g., -5 for EST)

# Progress Bar Settings
SHOW_PROGRESS = True
PROGRESS_BAR_COLOR = (255, 255, 255) # Default, updated dynamically
PROGRESS_BAR_HEIGHT = 1
PROGRESS_BAR_Y = 63  # Very bottom pixel row

# Hardware Pin Mapping (Waveshare/Xicoolee Pico-to-Matrix)
# Adjust these based on your specific adapter board wiring if necessary
PIN_R1 = 2
PIN_G1 = 3
PIN_B1 = 4
PIN_R2 = 5
PIN_G2 = 8
PIN_B2 = 9
PIN_A = 10
PIN_B = 16
PIN_C = 18
PIN_D = 20
PIN_E = 22  # For 64x64 panels (Address E)
PIN_CLK = 11
PIN_LAT = 12
PIN_OE = 13
