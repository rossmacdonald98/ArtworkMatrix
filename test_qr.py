# test_qr.py - Displays the QR code on the HUB75 matrix for phone scanning test
# Run directly on the Pico: import test_qr
#
# First generate qr_data.py on your PC:
#   pip install Pillow
#   python convert_qr.py

from matrix_ui import HUB75Renderer
from qr_data import QR_CODE_DATA

def main():
    print("Initializing display...")
    renderer = HUB75Renderer()
    
    # Blit QR code directly into the framebuffer (same approach as splash screen)
    mv = memoryview(renderer.graphics)
    mv[:8192] = QR_CODE_DATA
    renderer.update_display()
    
    print("QR code displayed! Try scanning with your phone camera.")
    print("Press Ctrl+C to stop.")
    
    # Keep the display alive (Core 1 is running the BCM loop)
    try:
        while True:
            pass
    except KeyboardInterrupt:
        renderer.stop()
        print("Stopped.")

if __name__ == "__main__":
    main()
