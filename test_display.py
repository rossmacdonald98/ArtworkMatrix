# test_display.py - Diagnostic & Calibration Script for 64x64 HUB75 Display (RP2350 / Pico 2 W)
import time
import math
import machine
from matrix_ui import HUB75Renderer

# Initialize display renderer
renderer = HUB75Renderer()
graphics = renderer.graphics

def draw_solid(r, g, b):
    pen = graphics.create_pen(r, g, b)
    graphics.set_pen(pen)
    graphics.clear()
    renderer.update_display()

def draw_rainbow_gradient(step):
    for y in range(64):
        for x in range(64):
            # Generate a gorgeous color gradient across the screen
            angle = (x + y) * 0.1 + step * 0.15
            r = int((math.sin(angle) + 1) * 127)
            g = int((math.sin(angle + 2 * math.pi / 3) + 1) * 127)
            b = int((math.sin(angle + 4 * math.pi / 3) + 1) * 127)
            
            pen = graphics.create_pen(r, g, b)
            graphics.set_pen(pen)
            graphics.pixel(x, y)
    renderer.update_display()

def draw_test_pattern():
    renderer.clear()
    
    # Draw border in yellow
    border_pen = graphics.create_pen(255, 255, 0)
    graphics.set_pen(border_pen)
    graphics.rectangle(0, 0, 64, 64)
    
    # Fill inside with dark gray to keep the border visible
    inner_pen = graphics.create_pen(0, 0, 0)
    graphics.set_pen(inner_pen)
    graphics.rectangle(1, 1, 62, 62)
    
    # Draw a green circle in the center
    green_pen = graphics.create_pen(0, 255, 0)
    graphics.set_pen(green_pen)
    graphics.circle(32, 32, 12)
    
    # Draw crosshairs
    red_pen = graphics.create_pen(255, 0, 0)
    graphics.set_pen(red_pen)
    graphics.line(1, 32, 63, 32)
    graphics.line(32, 1, 32, 63)
    
    # Draw text in cyan
    renderer.draw_text("PICO 2 W", 8, 8, (0, 255, 255))
    renderer.draw_text("64x64 OK", 8, 48, (0, 255, 255))
    
    renderer.update_display()

def draw_grayscale_gradient():
    renderer.clear()
    for y in range(64):
        # Calculate intensity from 0 to 255
        v = int((y / 63) * 255)
        # Create a "gray" pen. 
        # Note: In RGB332, exact gray is difficult due to bit depth differences,
        # but the BCM driver will show 8 distinct levels of luminance here.
        pen = graphics.create_pen(v, v, v)
        graphics.set_pen(pen)
        graphics.line(0, y, 63, y)
    renderer.update_display()

def run_tests():
    print("Starting HUB75 Matrix Display Tests...")
    print("Initializing core 1 display loop...")
    time.sleep(1.0)
    
    print("1. Illuminating full display - Solid RED")
    draw_solid(255, 0, 0)
    time.sleep(2.0)
    
    print("2. Illuminating full display - Solid GREEN")
    draw_solid(0, 255, 0)
    time.sleep(2.0)
    
    print("3. Illuminating full display - Solid BLUE")
    draw_solid(0, 0, 255)
    time.sleep(2.0)
    
    print("4. Illuminating full display - Solid WHITE (Full Power Calibration)")
    draw_solid(255, 255, 255)
    time.sleep(2.0)
    
    print("5. Showing geometric test pattern")
    draw_test_pattern()
    time.sleep(4.0)
    
    print("6. Showing smooth grayscale gradient (BCM Shading Test)")
    draw_grayscale_gradient()
    time.sleep(4.0)
    
    print("7. Launching smooth, flicker-free Rainbow gradient (Press Ctrl+C in REPL to stop)")
    step = 0
    while True:
        draw_rainbow_gradient(step)
        step += 1
        time.sleep(0.01)

if __name__ == "__main__":
    try:
        run_tests()
    except KeyboardInterrupt:
        print("\nTest stopped by user.")
        renderer.stop()
        # Clean up by clearing display
        time.sleep(0.5)
        print("Done.")
