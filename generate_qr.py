# generate_qr.py - Generates a QR code for the config.html Web Bluetooth page
# 
# Usage:
#   python generate_qr.py https://yourusername.github.io/ArtworkMatrix/config.html
#
# Requirements:
#   pip install qrcode[pil]
#
# The QR code is saved as config_qr.png and also printed as ASCII to the terminal.

import sys
import qrcode

def generate_qr(url):
    qr = qrcode.QRCode(
        version=None,  # Auto-select smallest version that fits
        error_correction=qrcode.constants.ERROR_CORRECT_L,
        box_size=10,
        border=4,
    )
    qr.add_data(url)
    qr.make(fit=True)
    
    # Save as PNG
    img = qr.make_image(fill_color="black", back_color="white")
    img.save("config_qr.png")
    print(f"QR code saved to config_qr.png")
    print(f"URL: {url}")
    print()
    
    # Also print ASCII version to terminal
    print("Scan this with your phone's camera:")
    print()
    qr_ascii = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_L,
        box_size=1,
        border=2,
    )
    qr_ascii.add_data(url)
    qr_ascii.make(fit=True)
    
    matrix = qr_ascii.get_matrix()
    for row in matrix:
        line = ""
        for cell in row:
            line += "  " if cell else "██"
        print(line)
    print()
    print("Open in Chrome or Edge on your phone after scanning.")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python generate_qr.py <url>")
        print("Example: python generate_qr.py https://yourusername.github.io/ArtworkMatrix/config.html")
        sys.exit(1)
    
    generate_qr(sys.argv[1])
