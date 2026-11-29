"""Palette-driven abstract gradient artwork for the inactive display."""

import math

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
_PALETTE_BLEND_PHASE = -1
_PALETTE_BLEND_INDEX = -1

def render_gradient(frame, phase, palette_index=0, speed=1, scale=1, palette_phase=None):
    """Render shifting abstract gradient forms into a writable RGB565 frame.

    ``phase`` is a slowly incremented 0..255 value. ``palette_index`` selects
    one of four curated palettes, or 4 to cycle slowly through all palettes.
    ``speed`` controls motion (1..10) and ``scale`` controls the size of the
    overlapping abstract color forms (1..5).
    """
    if len(frame) < _FRAME_BYTES:
        raise ValueError("idle-art framebuffer must contain at least 8192 bytes")

    palette_choice = int(palette_index)
    global _PALETTE_BLEND_PHASE, _PALETTE_BLEND_INDEX
    if palette_phase is None:
        palette_phase = phase
    blend_phase = (int(palette_phase) & 255) >> 4
    if palette_choice == 4:
        if blend_phase != _PALETTE_BLEND_PHASE or palette_choice != _PALETTE_BLEND_INDEX:
            palette_position = blend_phase >> 6
            palette_a = _PALETTE_RAMPS[palette_position]
            palette_b = _PALETTE_RAMPS[(palette_position + 1) % len(_PALETTE_RAMPS)]
            blend = (blend_phase & 63) * 255 // 63
            for i in range(256):
                _ACTIVE_RAMPS[0][i] = (palette_a[0][i] * (255 - blend) + palette_b[0][i] * blend) // 255
                _ACTIVE_RAMPS[1][i] = (palette_a[1][i] * (255 - blend) + palette_b[1][i] * blend) // 255
                _ACTIVE_RAMPS[2][i] = (palette_a[2][i] * (255 - blend) + palette_b[2][i] * blend) // 255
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
    motion = max(1, min(10, int(speed)))
    shape_scale = max(1, min(5, int(scale)))
    # Cached small tables keep the per-pixel loop integer-only.
    phase_x = (int(phase) & 255) * motion // 2
    phase_y = (int(phase) & 255) * motion * 5 // 14
    frequency = shape_scale
    offset = 0

    for y in range(_HEIGHT):
        wave_y = (y * frequency * 2 - phase_y) & 255
        for x in range(_WIDTH):
            # Blended sine fields create layered, organic flowing color forms.
            wave_x = (x * frequency * 2 + phase_x) & 255
            wave_diag = (x * frequency + y * frequency + phase_y // 2 + 53) & 255
            field = (_WAVE[wave_x] + _WAVE[wave_y] + _WAVE[wave_diag]) // 3
            position = field
            red = _ACTIVE_RAMPS[0][position]
            green = _ACTIVE_RAMPS[1][position]
            blue = _ACTIVE_RAMPS[2][position]

            # Soft secondary glow adds depth without sharp boundaries.
            glow_wave = _WAVE[(x * 2 - y + phase_y) & 255]
            glow = max(0, 255 - abs(glow_wave - 220) * 4)
            red = min(255, red + glow * _ACTIVE_RAMPS[0][192] // 255 // 3)
            green = min(255, green + glow * _ACTIVE_RAMPS[1][192] // 255 // 3)
            blue = min(255, blue + glow * _ACTIVE_RAMPS[2][192] // 255 // 3)

            pixel = ((red >> 3) << 11) | ((green >> 2) << 5) | (blue >> 3)
            frame[offset] = pixel >> 8
            frame[offset + 1] = pixel & 255
            offset += 2


def palette_count():
    """Return the number of curated palettes plus the automatic-cycle option."""
    return len(_PALETTES) + 1
