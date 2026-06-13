# matrix_ui.py - Optimized Software Driver for Seengreat Rev 3.8
from machine import Pin
from picographics import PicoGraphics, DISPLAY_INTERSTATE75_64X64
import config
import time
import micropython
import _thread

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
        
        # Initialize PicoGraphics (RGB332 is 1 byte per pixel, extremely fast to parse)
        from picographics import PEN_RGB332
        self.graphics = PicoGraphics(DISPLAY_INTERSTATE75_64X64, pen_type=PEN_RGB332)
        
        # Double buffering: allocate buffers
        self.display_buffer = bytearray(self.width * self.height)
        self.clean_buffer = bytearray(self.width * self.height)
        
        # Shared run control flag bytearray (prevents Python lookups in Viper)
        self.running_flag = bytearray(1)
        self.running_flag[0] = 0 # 0 means running
        
        # Start Core 1 render thread
        self.thread_running = True
        _thread.start_new_thread(self._display_thread, ())

    def _display_thread(self):
        # Local variable lookups to stay completely allocation-free
        width = self.width
        height = self.height
        buf = self.display_buffer
        flag = self.running_flag
        
        # Pre-calculate BCM delays (Viper handles ints much better than floats)
        b_mult = int(config.BRIGHTNESS * 200)
        p0 = 4 * b_mult
        p1 = 2 * b_mult
        p2 = 1 * b_mult
        
        # Core 1 will enter this native compiler loop once and stay in machine code forever
        self._update_display_viper_loop(buf, flag, width, height, p0, p1, p2)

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
        r, g, b = color
        pen = self.graphics.create_pen(r, g, b)
        self.graphics.set_pen(pen)
        self.graphics.text(text, x, y, wordwrap=64, scale=1)

    def update_display(self):
        # Atomic double buffer flip: copy canvas to Core 1 background display buffer
        src = memoryview(self.graphics)
        self.display_buffer[:] = src

    def stop(self):
        self.running_flag[0] = 1 # Signal the Viper loop to exit

    @micropython.viper
    def _update_display_viper_loop(self, buf, flag, width: int, height: int, p0_delay: int, p1_delay: int, p2_delay: int):
        # Cast pointers for raw access speed
        p_buf = ptr8(buf)
        p_flag = ptr8(flag)
        
        # SIO GPIO registers for RP2350 (Pico 2 / Pico 2 W)
        # Note: RP2350 shifted the SIO offsets compared to RP2040.
        # GPIO_OUT_SET offset is 0x18, GPIO_OUT_CLR offset is 0x20.
        sio_set = ptr32(0xd0000018)
        sio_clr = ptr32(0xd0000020)
        
        # Exact bitmasks for RP2350 GPIO mapping:
        # DATA_MASK: GP2(4) + GP3(8) + GP4(16) + GP5(32) + GP8(256) + GP9(512) = 828
        DATA_MASK = 828
        
        # CONTROL_MASKS: CLK=GP11(2048), LAT=GP12(4096), OE=GP13(8192)
        CLK_MASK = 2048
        LAT_MASK = 4096
        OE_MASK = 8192
        
        # ADDR_MASK: A=GP10(1024), B=GP16(65536), C=GP18(262144), D=GP20(1048576), E=GP22(4194304) = 5571584
        ADDR_MASK = 5571584
        
        half_height = height // 2
        
        # Dedicated Core 1 Loop: 3-Plane BCM for 8-level shading per channel
        while int(p_flag[0]) == 0:
            for plane in range(3):
                # Select bitmask and delay for this BCM plane
                bit_mask_high = 0
                bit_mask_mid = 0
                bit_mask_low = 0
                hold_time = 0
                
                if plane == 0: # MSB (Weight 4)
                    bit_mask_high = 0x80 # Red MSB
                    bit_mask_mid  = 0x10 # Green MSB
                    bit_mask_low  = 0x02 # Blue MSB
                    hold_time = p0_delay
                elif plane == 1: # MID (Weight 2)
                    bit_mask_high = 0x40 # Red Mid
                    bit_mask_mid  = 0x08 # Green Mid
                    bit_mask_low  = 0x01 # Blue LSB
                    hold_time = p1_delay
                else: # LSB (Weight 1)
                    bit_mask_high = 0x20 # Red LSB
                    bit_mask_mid  = 0x04 # Green LSB
                    # Balance Blue: Include Blue LSB (0x01) in Plane 2 as well.
                    # This gives Blue LSB a total weight of 3 (Plane 1 + Plane 2),
                    # helping it match the luminance steps of Red/Green.
                    bit_mask_low  = 0x01 
                    hold_time = p2_delay

                for row in range(half_height):
                    idx1 = row * width
                    idx2 = (row + half_height) * width
                    
                    # 1. Shift in 64 columns
                    for col in range(width):
                        p1 = int(p_buf[idx1 + col])
                        p2 = int(p_buf[idx2 + col])
                        
                        set_mask = 0
                        if p1 & bit_mask_high: set_mask |= 4
                        if p1 & bit_mask_mid:  set_mask |= 8
                        if p1 & bit_mask_low:  set_mask |= 16
                        if p2 & bit_mask_high: set_mask |= 32
                        if p2 & bit_mask_mid:  set_mask |= 256
                        if p2 & bit_mask_low:  set_mask |= 512
                        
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


    def show_image_data(self, jpeg_file):
        pass


