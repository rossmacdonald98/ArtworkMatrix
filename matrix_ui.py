# matrix_ui.py - Optimized Software Driver for Seengreat Rev 3.8
from machine import Pin
from picographics import PicoGraphics, DISPLAY_INTERSTATE75_64X64
import config
import time
import gc
import micropython
import _thread

try:
    from font3x5 import FONT
except ImportError:
    FONT = {}

# Define dummy identifiers for IDE linters (overridden by micropython.viper compiler)
ptr8 = None
ptr32 = None

class HUB75Renderer:
    def __init__(self):
        self.width = config.MATRIX_WIDTH
        self.height = config.MATRIX_HEIGHT
        
        # Initialize Control Pins
        self.p_clk = Pin(config.PIN_CLK, Pin.OUT, value=0)
        self.p_lat = Pin(config.PIN_LAT, Pin.OUT, value=0)
        self.p_oe = Pin(config.PIN_OE, Pin.OUT, value=1) # Start disabled
        
        # Initialize Address Pins
        self.addr_pins = [Pin(p, Pin.OUT, value=0) for p in [config.PIN_A, config.PIN_B, config.PIN_C, config.PIN_D, config.PIN_E]]
        
        # Initialize Data Pins
        self.p_r1 = Pin(config.PIN_R1, Pin.OUT, value=0)
        self.p_g1 = Pin(config.PIN_G1, Pin.OUT, value=0)
        self.p_b1 = Pin(config.PIN_B1, Pin.OUT, value=0)
        self.p_r2 = Pin(config.PIN_R2, Pin.OUT, value=0)
        self.p_g2 = Pin(config.PIN_G2, Pin.OUT, value=0)
        self.p_b2 = Pin(config.PIN_B2, Pin.OUT, value=0)
        
        # Initialize PicoGraphics (RGB565 is 2 bytes per pixel, 65k colors)
        from picographics import PEN_RGB565
        self.graphics = PicoGraphics(DISPLAY_INTERSTATE75_64X64, pen_type=PEN_RGB565)
        
        # Triple buffering: allocate buffers (64 * 64 * 2 bytes = 8KB each)
        self.display_buffer = bytearray(8192)   # What Core 1 reads
        self.processed_buffer = bytearray(8192) # Core 0 work buffer
        self.clean_buffer = bytearray(8192)     # Clean artwork storage
        
        # Initialize BCM run control
        self.running_flag = bytearray(1)
        self.running_flag[0] = 0
        # Live brightness: Core 0 writes 0-100, Core 1 reads each frame
        self.brightness_scale = bytearray(1)
        self.brightness_scale[0] = int(config.BRIGHTNESS * 100) 
        
        # Pre-calculate Gamma Lookup Tables (LUTs)
        # This makes colors look "natural" on LEDs by correcting non-linear perception.
        self.gamma_r = bytearray([int(pow(i/31, config.GAMMA) * 31) for i in range(32)])
        self.gamma_g = bytearray([int(pow(i/63, config.GAMMA) * 63) for i in range(64)])
        self.gamma_b = bytearray([int(pow(i/31, config.GAMMA) * 31) for i in range(32)])

        # Start Core 1 render thread
        self.thread_running = True
        _thread.start_new_thread(self._display_thread, ())

    def rebuild_gamma_luts(self):
        """Rebuild gamma lookup tables from config.GAMMA and config.CONTRAST."""
        c = config.CONTRAST  # 1.0 = neutral
        self.gamma_r = bytearray([min(31, max(0, int(((pow(i/31, config.GAMMA) * 31) - 15) * c + 15))) for i in range(32)])
        self.gamma_g = bytearray([min(63, max(0, int(((pow(i/63, config.GAMMA) * 63) - 31) * c + 31))) for i in range(64)])
        self.gamma_b = bytearray([min(31, max(0, int(((pow(i/31, config.GAMMA) * 31) - 15) * c + 15))) for i in range(32)])

    def _display_thread(self):
        # Local variable lookups to stay completely allocation-free
        width = self.width
        height = self.height
        buf = self.display_buffer
        flag = self.running_flag
        bscale = self.brightness_scale  # Shared with Core 0 for live brightness
        
        # Core 1 will enter this native compiler loop once and stay in machine code forever
        self._update_display_viper_loop(buf, flag, bscale, width, height)

    def clear(self):
        self.graphics.set_pen(0)
        self.graphics.clear()

    def save_clean_frame(self):
        # Save current canvas state to clean_buffer (avoids redrawing backgrounds/art)
        src = memoryview(self.graphics)
        self.clean_buffer[:] = src

    def restore_clean_frame(self):
        # Restore canvas to the saved clean state (clears temporary elements like clocks)
        dest = memoryview(self.graphics)
        dest[:] = self.clean_buffer

    def draw_text(self, text, x, y, color):
        # Use our gorgeous 3x5 font if possible
        try:
            r, g, b = color
            # Cache the pen for this color to prevent allocation overhead
            if not hasattr(self, "_last_text_color") or self._last_text_color != color:
                self._last_text_color = color
                self._text_pen = self.graphics.create_pen(r, g, b)
            self.graphics.set_pen(self._text_pen)
            
            curr_x = x
            upper_text = text.upper()
            
            for char in upper_text:
                if char in FONT:
                    bitmap = FONT[char]
                    for row_idx in range(5):
                        row_val = bitmap[row_idx]
                        if row_val & 0b100:
                            self.graphics.pixel(curr_x, y + row_idx)
                        if row_val & 0b010:
                            self.graphics.pixel(curr_x + 1, y + row_idx)
                        if row_val & 0b001:
                            self.graphics.pixel(curr_x + 2, y + row_idx)
                    curr_x += 4 # 3 pixels width + 1 pixel spacing
                else:
                    self.graphics.text(char, curr_x, y, scale=1)
                    curr_x += 6
        except Exception:
            r, g, b = color
            pen = self.graphics.create_pen(r, g, b)
            self.graphics.set_pen(pen)
            self.graphics.text(text, x, y, wordwrap=64, scale=1)

    def transition_slide(self, speed=4, on_step=None):
        # The NEW image is currently in self.graphics
        # The OLD image is currently in self.clean_buffer
        new_img = bytearray(self.width * self.height * 2)
        new_img[:] = memoryview(self.graphics)
        old_img = self.clean_buffer
        
        # Slide from right to left (offset 0 to 64)
        for x_off in range(0, self.width + 1, speed):
            self._composite_slide_viper(old_img, new_img, x_off)
            self.update_display()
            # Allow caller to do work (BLE polling, watchdog feeding) between steps
            if on_step:
                on_step()
            # Explicit frame pacing so the slide is always visible.
            # ~30 FPS between steps keeps the animation smooth regardless of
            # how fast compositing runs or what else the caller does.
            time.sleep_ms(33)
            
        # Finalize by saving the new state as the clean base
        self.save_clean_frame()
        # Explicit cleanup to avoid memory fragmentation
        del new_img
        gc.collect()

    @micropython.viper
    def get_bottom_brightness(self) -> int:
        # High-speed brightness sampler for the bottom 8 rows of the artwork.
        # Reads from self.graphics (logical coords, big-endian) to avoid rotation effects.
        p_buf = ptr16(self.graphics)
        
        total_brightness = 0
        count = 0
        
        # Sample the bottom 8 rows (row 56 to 63) in logical space
        # width = 64, start index = 56 * 64 = 3584
        for i in range(3584, 4096, 2): # Sample every 2nd pixel for speed
            raw = int(p_buf[i])
            # Byte-swap from big-endian (PicoGraphics native) to LE
            val = ((raw & 0xFF) << 8) | (raw >> 8)
            # Extract channels (RRRRRGGGGGGBBBBB)
            r = (val >> 11) & 0x1F
            g = (val >> 5) & 0x3F
            b = val & 0x1F
            
            # Simple brightness approximation (weighted average)
            # Max possible value here is 31 + 63 + 31 = 125
            total_brightness += (r + g + b)
            count += 1
            
        return total_brightness // count

    @micropython.viper
    def get_region_brightness(self, x: int, y: int, w: int, h: int) -> int:
        """Sample average brightness of a rectangular region in logical space.
        Used to pick a contrasting color for overlays (clock, etc.)."""
        p_buf = ptr16(self.graphics)
        
        total_brightness = 0
        count = 0
        
        for row in range(h):
            row_start = (y + row) * 64 + x
            for col in range(w):
                raw = int(p_buf[row_start + col])
                # Byte-swap from big-endian (PicoGraphics native) to LE
                val = ((raw & 0xFF) << 8) | (raw >> 8)
                r = (val >> 11) & 0x1F
                g = (val >> 5) & 0x3F
                b = val & 0x1F
                total_brightness += (r + g + b)
                count += 1
            
        if count == 0:
            return 0
        return total_brightness // count

    @micropython.viper
    def _composite_slide_viper(self, old_buf, new_buf, x_off: int):
        p_graphics = ptr16(self.graphics)
        p_old = ptr16(old_buf)
        p_new = ptr16(new_buf)
        
        width = 64
        height = 64
        
        for y in range(height):
            row_idx = y * width
            for x in range(width):
                # Calculate split point
                if x < (width - x_off):
                    # Show LHS of the OLD image shifted left
                    p_graphics[row_idx + x] = p_old[row_idx + x + x_off]
                else:
                    # Show LHS of the NEW image pulling in from right
                    p_graphics[row_idx + x] = p_new[row_idx + (x - (width - x_off))]

    def update_display(self):
        # 1. Process canvas into the hidden work buffer
        self._process_frame_viper(
            self.graphics, 
            self.processed_buffer, 
            self.gamma_r, 
            self.gamma_g, 
            self.gamma_b
        )
        # 2. Fast Flip: Atomic-style bulk copy into the live display buffer
        # This prevents Core 1 from seeing a partially-updated frame.
        self.display_buffer[:] = self.processed_buffer

    @micropython.viper
    def _process_frame_viper(self, src, dest, lut_r, lut_g, lut_b):
        p_src = ptr16(src)
        p_dest = ptr16(dest)
        p_r = ptr8(lut_r)
        p_g = ptr8(lut_g)
        p_b = ptr8(lut_b)
        
        W = 64
        
        for y in range(W):
            src_row = y * W
            for x in range(W):
                i = src_row + x
                
                # 1. Byte-swap to standardize from Big-Endian to Little-Endian (RRRRRGGGGGGBBBBB)
                raw = int(p_src[i])
                val = ((raw & 0xFF) << 8) | (raw >> 8)
                
                # 2. De-construct channels
                r = (val >> 11) & 0x1F
                g = (val >> 5) & 0x3F
                b = val & 0x1F
                
                # 3. Apply Gamma correction
                r_new = int(p_r[r])
                g_new = int(p_g[g])
                b_new = int(p_b[b])
                
                # 4. Rotate 90° CCW: src(x,y) → dst(y, W-1-x)
                j = y + (W - 1 - x) * W
                
                # 5. Re-pack in standardized LE format, writing to rotated position
                p_dest[j] = (r_new << 11) | (g_new << 5) | b_new

    def stop(self):
        self.running_flag[0] = 1 # Signal the Viper loop to exit

    @micropython.viper
    def _update_display_viper_loop(self, buf, flag, bscale, width: int, height: int):
        # Cast pointers for raw access speed (16-bit access for RGB565)
        p_buf = ptr16(buf)
        p_flag = ptr8(flag)
        p_bscale = ptr8(bscale)
        
        # SIO GPIO registers for RP2350 (Pico 2 / Pico 2 W)
        sio_set = ptr32(0xd0000018)
        sio_clr = ptr32(0xd0000020)
        
        # Exact bitmasks for RP2350 GPIO mapping:
        DATA_MASK = 828
        CLK_MASK = 2048
        LAT_MASK = 4096
        OE_MASK = 8192
        ADDR_MASK = 5571584
        
        half_height = height // 2
        
        # Dedicated Core 1 Loop: 5-Plane BCM for RGB565 (32 levels per channel)
        while int(p_flag[0]) == 0:
            # Read live brightness scale: 0-100 mapped to BCM base multiplier
            b_mult = int(p_bscale[0]) * 60 // 100  # Convert 0-100 to 0-60 scale
            p0 = 16 * b_mult
            p1 = 8 * b_mult
            p2 = 4 * b_mult
            p3 = 2 * b_mult
            p4 = 1 * b_mult
            
            for plane in range(5):
                # Select bitmask and delay for this BCM plane (RGB565 positions)
                # Standardized LE RRRRRGGGGGGBBBBB mapping
                m_r = 0; m_g = 0; m_b = 0; hold_time = 0
                
                if plane == 0: # MSB (Weight 16)
                    m_r = 0x8000; m_g = 0x0400; m_b = 0x0010; hold_time = p0
                elif plane == 1: # Weight 8
                    m_r = 0x4000; m_g = 0x0200; m_b = 0x0008; hold_time = p1
                elif plane == 2: # Weight 4
                    m_r = 0x2000; m_g = 0x0100; m_b = 0x0004; hold_time = p2
                elif plane == 3: # Weight 2
                    m_r = 0x1000; m_g = 0x0080; m_b = 0x0002; hold_time = p3
                else: # LSB (Weight 1)
                    m_r = 0x0800; m_g = 0x0040; m_b = 0x0001; hold_time = p4

                for row in range(half_height):
                    idx1 = row * width
                    idx2 = (row + half_height) * width
                    
                    # 1. Shift in 64 columns
                    for col in range(width):
                        px1 = int(p_buf[idx1 + col])
                        px2 = int(p_buf[idx2 + col])
                        
                        set_mask = 0
                        if px1 & m_r: set_mask |= 4
                        if px1 & m_g: set_mask |= 8
                        if px1 & m_b: set_mask |= 16
                        if px2 & m_r: set_mask |= 32
                        if px2 & m_g: set_mask |= 256
                        if px2 & m_b: set_mask |= 512
                        
                        sio_clr[0] = DATA_MASK
                        if set_mask: sio_set[0] = set_mask
                        
                        # Ultra-fast clock pulse
                        sio_set[0] = CLK_MASK
                        sio_clr[0] = CLK_MASK
                    
                    # 2. Latch and Address
                    sio_set[0] = OE_MASK # OE High (Disable)
                    sio_set[0] = LAT_MASK
                    
                    addr_val = 0
                    if row & 1:  addr_val |= 1024
                    if row & 2:  addr_val |= 65536
                    if row & 4:  addr_val |= 262144
                    if row & 8:  addr_val |= 1048576
                    if row & 16: addr_val |= 4194304
                    
                    sio_clr[0] = ADDR_MASK
                    if addr_val: sio_set[0] = addr_val
                    
                    sio_clr[0] = LAT_MASK
                    
                    # 3. Illuminate
                    if hold_time > 0:
                        sio_clr[0] = OE_MASK # OE Low (Enable)
                        t = hold_time
                        while t > 0: t -= 1
                        sio_set[0] = OE_MASK # OE High (Disable)


