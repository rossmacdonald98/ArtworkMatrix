# convert_qr.py - Converts config_qr.png to a hardcoded RGB565 bytearray for MicroPython
# Same approach as convert_splash.py — resize to 64x64 and emit big-endian RGB565.
#
# Usage:
#   python convert_qr.py
#
# Requirements:
#   pip install Pillow
#
# Generates qr_data.py with a QR_CODE_DATA bytearray (8192 bytes)

from PIL import Image

IMG_PATH = r"c:\Users\rossm\OneDrive\Desktop\Pico_project\ArtworkMatrix\config_qr.png"
OUT_PATH = r"c:\Users\rossm\OneDrive\Desktop\Pico_project\ArtworkMatrix\qr_data.py"

def rgb888_to_rgb565(r, g, b):
    """Convert 8-bit RGB to 16-bit RGB565 (RRRRRGGGGGGBBBBB)"""
    return ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)

def main():
    img = Image.open(IMG_PATH).convert("RGB")
    print(f"Source image: {img.size[0]}x{img.size[1]}")
    img = img.resize((64, 64), Image.LANCZOS)
    
    pixels = list(img.getdata())
    
    # Convert to RGB565 BIG-endian bytes (matching PicoGraphics framebuffer native format)
    raw_bytes = bytearray()
    for r, g, b in pixels:
        val = rgb888_to_rgb565(r, g, b)
        # Big-endian: high byte first, low byte second
        raw_bytes.append((val >> 8) & 0xFF)
        raw_bytes.append(val & 0xFF)
    
    # Generate MicroPython-friendly bytearray literal (list of hex ints)
    lines = []
    for i in range(0, len(raw_bytes), 32):
        chunk = raw_bytes[i:i+32]
        line = ", ".join(f"0x{b:02x}" for b in chunk)
        lines.append(f"    {line},")
    
    output = f'''# Auto-generated QR code data from config_qr.png
# 64x64 pixels, RGB565 big-endian = 8192 bytes
QR_CODE_DATA = bytearray((
{chr(10).join(lines)}
))
'''
    
    with open(OUT_PATH, "w") as f:
        f.write(output)
    
    print(f"Wrote {len(raw_bytes)} bytes to {OUT_PATH}")

if __name__ == "__main__":
    main()
