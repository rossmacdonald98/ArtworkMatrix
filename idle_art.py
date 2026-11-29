"""Palette-driven abstract gradient artwork for the inactive display."""

import math
import micropython
try:
    import urandom as random
except ImportError:
    import random

_WIDTH = 64
_HEIGHT = 64
_FRAME_BYTES = _WIDTH * _HEIGHT * 2
_PALETTES = (
    # Deep indigo, electric blue, lavender, and warm peach.
    ((12, 18, 52), (36, 91, 185), (151, 113, 205), (245, 164, 132)),
    # Midnight teal, ocean blue, aqua, and sea-glass green.
    ((8, 31, 43), (22, 91, 126), (51, 177, 184), (170, 215, 169)),
    # Aubergine, magenta, rose, and amber.
    ((35, 15, 49), (111, 40, 124), (218, 87, 132), (245, 179, 105)),
    # Forest, jade, soft lime, and pale gold.
    ((16, 39, 34), (30, 105, 79), (113, 174, 100), (224, 202, 125)),
)

# Tiny easing lookup avoids per-pixel trigonometry during each frame.
_EASE = bytearray(256)
_WAVE = bytearray(256)
for _i in range(256):
    _t = _i / 255
    _EASE[_i] = int((_t * _t * (3 - 2 * _t)) * 255)
    _WAVE[_i] = int((math.sin(_t * 2 * math.pi) + 1) * 127.5)

_PALETTE_RAMPS = []
for _palette in _PALETTES:
    _ramps = (bytearray(256), bytearray(256), bytearray(256))
    for _i in range(256):
        _scaled = _i * 3
        _segment = _scaled >> 8
        _fraction = _EASE[_scaled & 255]
        if _segment >= 3:
            _start = _palette[3]
            _end = _start
            _fraction = 0
        else:
            _start = _palette[_segment]
            _end = _palette[_segment + 1]
        for _channel in range(3):
            _ramps[_channel][_i] = _start[_channel] + (
                (_end[_channel] - _start[_channel]) * _fraction // 255
            )
    _PALETTE_RAMPS.append(_ramps)

_ACTIVE_RAMPS = (bytearray(256), bytearray(256), bytearray(256))
_PIXEL_RAMPS = bytearray(768)
_PALETTE_BLEND_PHASE = -1
_PALETTE_BLEND_INDEX = -1
_SEEDS = tuple(random.getrandbits(8) for _ in range(8))
_LAVA_BLOBS = bytearray(12)

def _motion_wave(tick, shift, seed):
    """Sample a seeded periodic oscillator with sub-step interpolation."""
    index = ((tick >> shift) + seed) & 255
    fraction = tick & ((1 << shift) - 1)
    a = _WAVE[index]
    b = _WAVE[(index + 1) & 255]
    return a + ((b - a) * fraction // (1 << shift))

@micropython.viper
def _render_pixels(frame, wave, ramps, params: int):
    """Render 64x64 big-endian RGB565 pixels using native integer arithmetic."""
    pixels = ptr8(frame)
    waves = ptr8(wave)
    colors = ptr8(ramps)

    phase_x = params & 255
    phase_y = (params >> 8) & 255
    phase_diag = (params >> 16) & 255
    frequency = (params >> 24) & 7
    glow_r = int(colors[192])
    glow_g = int(colors[448])
    glow_b = int(colors[704])
    offset = 0

    for y in range(64):
        wave_y = (y * frequency * 2 - phase_y) & 255
        for x in range(64):
            wave_x = (x * frequency * 2 + phase_x) & 255
            wave_diag = (x * frequency + y * frequency + phase_diag) & 255
            position = (int(waves[wave_x]) + int(waves[wave_y]) + int(waves[wave_diag])) // 3

            glow = int(waves[(x * 2 - y + phase_y) & 255]) - 220
            if glow < 0:
                glow = -glow
            glow = 255 - glow * 4
            if glow < 0:
                glow = 0

            red = int(colors[position]) + (glow * glow_r // 255) // 3
            green = int(colors[256 + position]) + (glow * glow_g // 255) // 3
            blue = int(colors[512 + position]) + (glow * glow_b // 255) // 3
            if red > 255:
                red = 255
            if green > 255:
                green = 255
            if blue > 255:
                blue = 255

            pixel = ((red >> 3) << 11) | ((green >> 2) << 5) | (blue >> 3)
            pixels[offset] = pixel >> 8
            pixels[offset + 1] = pixel & 255
            offset += 2

@micropython.viper
def _render_lava(frame, ramps, blobs, scale: int):
    """Render four soft merging, colored blobs over a black background."""
    pixels = ptr8(frame)
    colors = ptr8(ramps)
    centers = ptr8(blobs)
    # Scale 1 gives broad forms; scale 5 gives smaller forms.
    radius = 23 - scale * 2
    radius_sq = radius * radius
    offset = 0
    for y in range(64):
        for x in range(64):
            field = 0
            weighted_color = 0
            for i in range(4):
                cx = int(centers[i * 3])
                cy = int(centers[i * 3 + 1])
                dx = x * 4 - cx
                dy = y * 4 - cy
                distance_sq = dx * dx + dy * dy
                if distance_sq < radius_sq * 16:
                    influence = (radius_sq * 16 - distance_sq) * 255 // (radius_sq * 16)
                    influence = influence * influence // 255
                    field += influence
                    weighted_color += influence * int(centers[i * 3 + 2])

            pixel = 0
            if field > 45:
                position = weighted_color // field
                brightness = (field - 45) * 3
                if brightness > 255:
                    brightness = 255
                red = int(colors[position]) * brightness // 255
                green = int(colors[256 + position]) * brightness // 255
                blue = int(colors[512 + position]) * brightness // 255
                pixel = ((red >> 3) << 11) | ((green >> 2) << 5) | (blue >> 3)
            pixels[offset] = pixel >> 8
            pixels[offset + 1] = pixel & 255
            offset += 2

def render_gradient(frame, phase, palette_index=0, speed=1, scale=1, palette_phase=None, mode=0):
    """Render shifting abstract gradient forms into a writable RGB565 frame.

    ``phase`` is an animation counter. ``palette_index`` selects
    one of four curated palettes, or 4 to cycle slowly through all palettes.
    The caller advances ``phase`` according to speed (1..10). ``scale``
    controls the size of the forms (1..5). Mode 1 is a black-background lava
    lamp; mode 0 is the full-screen gradient.
    """
    if len(frame) < _FRAME_BYTES:
        raise ValueError("idle-art framebuffer must contain at least 8192 bytes")

    palette_choice = int(palette_index)
    global _PALETTE_BLEND_PHASE, _PALETTE_BLEND_INDEX
    if palette_phase is None:
        palette_phase = phase
    blend_phase = int(palette_phase) & 1023
    if palette_choice == 4:
        if blend_phase != _PALETTE_BLEND_PHASE or palette_choice != _PALETTE_BLEND_INDEX:
            palette_position = blend_phase >> 8
            palette_a = _PALETTE_RAMPS[palette_position]
            palette_b = _PALETTE_RAMPS[(palette_position + 1) % len(_PALETTE_RAMPS)]
            blend = blend_phase & 255
            for i in range(256):
                _ACTIVE_RAMPS[0][i] = (palette_a[0][i] * (256 - blend) + palette_b[0][i] * blend) >> 8
                _ACTIVE_RAMPS[1][i] = (palette_a[1][i] * (256 - blend) + palette_b[1][i] * blend) >> 8
                _ACTIVE_RAMPS[2][i] = (palette_a[2][i] * (256 - blend) + palette_b[2][i] * blend) >> 8
            _PALETTE_BLEND_PHASE = blend_phase
            _PALETTE_BLEND_INDEX = palette_choice
    else:
        palette_index = max(0, min(3, palette_choice))
        if palette_index != _PALETTE_BLEND_INDEX:
            palette_a = _PALETTE_RAMPS[palette_index]
            _ACTIVE_RAMPS[0][:] = palette_a[0]
            _ACTIVE_RAMPS[1][:] = palette_a[1]
            _ACTIVE_RAMPS[2][:] = palette_a[2]
            _PALETTE_BLEND_INDEX = palette_index
            _PALETTE_BLEND_PHASE = blend_phase
    shape_scale = max(1, min(5, int(scale)))
    # Different powers-of-two periods make every oscillator continuous at
    # the shared 2**20 phase wrap, with seeded offsets for varied motion.
    tick = int(phase) & 0xfffff
    phase_x = _motion_wave(tick, 5, _SEEDS[0])
    phase_y = _motion_wave(tick, 6, _SEEDS[1])
    phase_diag = _motion_wave(tick, 7, _SEEDS[2])
    # Viper native emitters accept at most four arguments. Pack the integer
    # parameters and combine the RGB lookup tables in one reusable buffer.
    _PIXEL_RAMPS[0:256] = _ACTIVE_RAMPS[0]
    _PIXEL_RAMPS[256:512] = _ACTIVE_RAMPS[1]
    _PIXEL_RAMPS[512:768] = _ACTIVE_RAMPS[2]
    if mode == 1:
        # Independent seeded horizontal/vertical oscillations create slow,
        # non-repeating-looking paths and let neighboring blobs merge.
        for i in range(4):
            xwave = _motion_wave(tick, 6 + (i & 1), _SEEDS[i])
            ywave = _motion_wave(tick, 7 + (i & 1), _SEEDS[i + 4])
            _LAVA_BLOBS[i * 3] = 32 + xwave * 188 // 255
            _LAVA_BLOBS[i * 3 + 1] = 16 + ywave * 220 // 255
            _LAVA_BLOBS[i * 3 + 2] = 90 + i * 45
        _render_lava(frame, _PIXEL_RAMPS, _LAVA_BLOBS, shape_scale)
    else:
        params = phase_x | (phase_y << 8) | (phase_diag << 16) | (shape_scale << 24)
        _render_pixels(frame, _WAVE, _PIXEL_RAMPS, params)


def palette_count():
    """Return the number of curated palettes plus the automatic-cycle option."""
    return len(_PALETTES) + 1
