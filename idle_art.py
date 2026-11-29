"""Palette-driven abstract gradient artwork for the inactive display."""

import math
import micropython
from array import array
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
_LAVA_COUNT = 16
# Viper record: offset x/y, quarter-pixel x/y radii, RGB, active flag.
_LAVA_BLOBS = array('H', [0] * (_LAVA_COUNT * 8))
_LAVA_X = [0] * _LAVA_COUNT
_LAVA_Y = [0] * _LAVA_COUNT
_LAVA_VX = [0] * _LAVA_COUNT
_LAVA_VY = [0] * _LAVA_COUNT
_LAVA_MASS = [0] * _LAVA_COUNT  # Radius squared, a 2D volume approximation.
_LAVA_RED = [0] * _LAVA_COUNT
_LAVA_GREEN = [0] * _LAVA_COUNT
_LAVA_BLUE = [0] * _LAVA_COUNT
_LAVA_COLOR_UNIT = 256
_LAVA_DELAY = [i * 45 for i in range(_LAVA_COUNT)]
_LAVA_PARENT = list(range(_LAVA_COUNT))
_LAVA_SHAPE = [random.getrandbits(8) for _ in range(_LAVA_COUNT)]
_LAVA_LAST_PHASE = None

def _spawn_lava(i, scale):
    """Create a random blob just below the screen, using the current palette."""
    radius = max(5, 16 - scale * 2 + random.getrandbits(3))
    shade = random.getrandbits(8)
    _LAVA_MASS[i] = radius * radius
    _LAVA_X[i] = (6 + random.getrandbits(6) % 52) * 64
    _LAVA_Y[i] = (64 + radius * 6 // 5 + 1) * 64
    _LAVA_VX[i] = random.getrandbits(4) - 8
    _LAVA_VY[i] = -(8 + random.getrandbits(5))
    _LAVA_RED[i] = _PIXEL_RAMPS[shade] * _LAVA_COLOR_UNIT
    _LAVA_GREEN[i] = _PIXEL_RAMPS[256 + shade] * _LAVA_COLOR_UNIT
    _LAVA_BLUE[i] = _PIXEL_RAMPS[512 + shade] * _LAVA_COLOR_UNIT
    _LAVA_PARENT[i] = i
    _LAVA_SHAPE[i] = random.getrandbits(8)

def _lava_root(i):
    while _LAVA_PARENT[i] != i:
        i = _LAVA_PARENT[i]
    return i

def _merge_lava(i, j):
    """Join blobs without deleting either lobe or abruptly changing pigment."""
    a = _lava_root(i)
    b = _lava_root(j)
    if a != b:
        _LAVA_PARENT[b] = a
        for k in range(_LAVA_COUNT):
            if _LAVA_MASS[k]:
                _LAVA_PARENT[k] = _lava_root(k)

def _settle_lava_groups():
    """Gently blend pigments and pull joined lobes toward a shared center."""
    for root in range(_LAVA_COUNT):
        if not _LAVA_MASS[root] or _lava_root(root) != root:
            continue
        members = []
        total = 0
        x = y = vx = vy = 0
        for i in range(_LAVA_COUNT):
            if _LAVA_MASS[i] and _lava_root(i) == root:
                mass = _LAVA_MASS[i]
                members.append(i)
                total += mass
                x += _LAVA_X[i] * mass
                y += _LAVA_Y[i] * mass
                vx += _LAVA_VX[i] * mass
                vy += _LAVA_VY[i] * mass
        if len(members) < 2:
            continue
        x //= total; y //= total; vx //= total; vy //= total
        for i in members:
            # Pull together smoothly; keep each lobe's mass and render it as
            # a connected metaball rather than abruptly replacing two circles.
            _LAVA_X[i] += (x - _LAVA_X[i]) // 32
            _LAVA_Y[i] += (y - _LAVA_Y[i]) // 32
            _LAVA_VX[i] = vx
            _LAVA_VY[i] = vy
        # Each transfer is exactly mass-conserving: amount per unit mass is
        # a common multiple of both masses, so no pigment is created or lost.
        for j in members[1:]:
            i = members[0]
            a = _LAVA_MASS[i]
            b = _LAVA_MASS[j]
            u = a
            v = b
            while v:
                u, v = v, u % v
            for values in (_LAVA_RED, _LAVA_GREEN, _LAVA_BLUE):
                delta = values[j] - values[i]
                quantum_i = b // u
                quantum_j = a // u
                count = abs(delta) * u // (32 * (a + b))
                if count:
                    if delta > 0:
                        values[i] += quantum_i * count
                        values[j] -= quantum_j * count
                    else:
                        values[i] -= quantum_i * count
                        values[j] += quantum_j * count

def _step_lava(scale, density):
    """Move blobs upward and replace them only after they leave the top."""
    active = sum(1 for mass in _LAVA_MASS if mass)
    for i in range(_LAVA_COUNT):
        if not _LAVA_MASS[i]:
            if _LAVA_DELAY[i] > 0:
                _LAVA_DELAY[i] -= 1
            elif active < density:
                _spawn_lava(i, scale)
                active += 1
            continue
        x = _LAVA_X[i] + _LAVA_VX[i]
        y = _LAVA_Y[i] + _LAVA_VY[i]
        if x < 0:
            x = 0
            _LAVA_VX[i] = abs(_LAVA_VX[i])
        elif x > 63 * 64:
            x = 63 * 64
            _LAVA_VX[i] = -abs(_LAVA_VX[i])
        _LAVA_X[i], _LAVA_Y[i] = x, y
    # Connect substantially overlapping lobes. They remain linked while
    # their shape and pigment blend gradually over subsequent frames.
    for i in range(_LAVA_COUNT):
        if not _LAVA_MASS[i]:
            continue
        for j in range(i + 1, _LAVA_COUNT):
            if not _LAVA_MASS[j]:
                continue
            radius_i = min(31, int(math.sqrt(_LAVA_MASS[i])))
            radius_j = min(31, int(math.sqrt(_LAVA_MASS[j])))
            dx = (_LAVA_X[i] - _LAVA_X[j]) // 64
            dy = (_LAVA_Y[i] - _LAVA_Y[j]) // 64
            threshold = (radius_i + radius_j) * 2 // 5
            if dx * dx + dy * dy <= threshold * threshold:
                _merge_lava(i, j)

    _settle_lava_groups()

    # Recycle a connected group only once all lobes have left the screen;
    # this keeps the root and its permanently mixed pigment valid throughout.
    for root in range(_LAVA_COUNT):
        if not _LAVA_MASS[root] or _lava_root(root) != root:
            continue
        all_offscreen = True
        for i in range(_LAVA_COUNT):
            if _LAVA_MASS[i] and _lava_root(i) == root:
                radius = min(31, int(math.sqrt(_LAVA_MASS[i])))
                if _LAVA_Y[i] + (radius * 6 // 5 + 2) * 64 >= 0:
                    all_offscreen = False
                    break
        if all_offscreen:
            # Reset parent pointers for the whole connected component before
            # any freed slot can respawn and participate in another group.
            for i in range(_LAVA_COUNT):
                if _LAVA_MASS[i] and _lava_root(i) == root:
                    _LAVA_MASS[i] = 0
                    _LAVA_DELAY[i] = 35 + random.getrandbits(7)
            for i in range(_LAVA_COUNT):
                if _lava_root(i) == root:
                    _LAVA_PARENT[i] = i

def _advance_lava(phase, scale, density):
    """Advance by phase increments, bounded after pauses or mode changes."""
    global _LAVA_LAST_PHASE
    phase_fp = int(phase) & 0xfffffffff
    tick = phase_fp >> 16
    if _LAVA_LAST_PHASE is None:
        steps = 0
    else:
        steps = (tick - _LAVA_LAST_PHASE) & 0xfffff
        if steps > 10:
            steps = 0  # Do not jump or simulate a long backlog after a reset.
    _LAVA_LAST_PHASE = tick
    for _ in range(steps):
        _step_lava(scale, density)
    for i in range(_LAVA_COUNT):
        base = i * 8
        _LAVA_BLOBS[base + 7] = 1 if _LAVA_MASS[i] else 0
        if _LAVA_MASS[i]:
            _LAVA_BLOBS[base] = max(0, (_LAVA_X[i] + 32 * 64) // 16)
            _LAVA_BLOBS[base + 1] = max(0, (_LAVA_Y[i] + 32 * 64) // 16)
            radius = min(26, int(math.sqrt(_LAVA_MASS[i]))) * 4
            # Slowly changing aspect ratios make individual lobes organic.
            wobble = _motion_wave(phase_fp, 7, _LAVA_SHAPE[i]) - 128
            _LAVA_BLOBS[base + 2] = max(8, radius + wobble * radius // 640)
            _LAVA_BLOBS[base + 3] = max(8, radius - wobble * radius // 640)
            _LAVA_BLOBS[base + 4] = _LAVA_RED[i] // _LAVA_COLOR_UNIT
            _LAVA_BLOBS[base + 5] = _LAVA_GREEN[i] // _LAVA_COLOR_UNIT
            _LAVA_BLOBS[base + 6] = _LAVA_BLUE[i] // _LAVA_COLOR_UNIT

def _motion_wave(tick, shift, seed):
    """Sample a seeded periodic oscillator from a 16-bit fixed-point phase."""
    index = ((tick >> (shift + 16)) + seed) & 255
    fraction = tick & ((1 << (shift + 16)) - 1)
    a = _WAVE[index]
    b = _WAVE[(index + 1) & 255]
    return a + ((b - a) * fraction // (1 << (shift + 16)))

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
    """Render soft merging, colored blobs over a black background."""
    pixels = ptr8(frame)
    centers = ptr16(blobs)
    offset = 0
    for y in range(64):
        for x in range(64):
            field = 0
            weighted_red = 0
            weighted_green = 0
            weighted_blue = 0
            for i in range(16):
                base = i * 8
                if int(centers[base + 7]):
                    cx = int(centers[base]) - 128
                    cy = int(centers[base + 1]) - 128
                    radius_x = int(centers[base + 2])
                    radius_y = int(centers[base + 3])
                    dx = x * 4 - cx
                    dy = y * 4 - cy
                    distance = (dx * dx * 256 // (radius_x * radius_x)
                                + dy * dy * 256 // (radius_y * radius_y))
                    if distance < 256:
                        influence = 255 - distance
                        influence = influence * influence // 255
                        field += influence
                        weighted_red += influence * int(centers[base + 4])
                        weighted_green += influence * int(centers[base + 5])
                        weighted_blue += influence * int(centers[base + 6])

            pixel = 0
            if field > 24:
                brightness = (field - 24) * 2
                if brightness > 255:
                    brightness = 255
                red = (weighted_red // field) * brightness // 255
                green = (weighted_green // field) * brightness // 255
                blue = (weighted_blue // field) * brightness // 255
                pixel = ((red >> 3) << 11) | ((green >> 2) << 5) | (blue >> 3)
            pixels[offset] = pixel >> 8
            pixels[offset + 1] = pixel & 255
            offset += 2

def render_gradient(frame, phase, palette_index=0, speed=1.0, scale=1, palette_phase=None, mode=0, density=6):
    """Render shifting abstract gradient forms into a writable RGB565 frame.

    ``phase`` is an animation counter. ``palette_index`` selects
    one of four curated palettes, or 4 to cycle slowly through all palettes.
    The caller advances ``phase`` according to speed (0.1..10). ``scale``
    controls the size of the forms (1..5). Mode 1 is a black-background lava
    lamp; mode 0 is the full-screen gradient. Density is the maximum number
    of active lava lobes, from 1 to 16; lowering it stops new spawning until
    existing lobes exit naturally.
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
    phase_fp = int(phase) & 0xfffffffff
    phase_x = _motion_wave(phase_fp, 5, _SEEDS[0])
    phase_y = _motion_wave(phase_fp, 6, _SEEDS[1])
    phase_diag = _motion_wave(phase_fp, 7, _SEEDS[2])
    # Viper native emitters accept at most four arguments. Pack the integer
    # parameters and combine the RGB lookup tables in one reusable buffer.
    _PIXEL_RAMPS[0:256] = _ACTIVE_RAMPS[0]
    _PIXEL_RAMPS[256:512] = _ACTIVE_RAMPS[1]
    _PIXEL_RAMPS[512:768] = _ACTIVE_RAMPS[2]
    if mode == 1:
        _advance_lava(phase_fp, shape_scale, max(1, min(_LAVA_COUNT, int(density))))
        _render_lava(frame, _PIXEL_RAMPS, _LAVA_BLOBS, shape_scale)
    else:
        params = phase_x | (phase_y << 8) | (phase_diag << 16) | (shape_scale << 24)
        _render_pixels(frame, _WAVE, _PIXEL_RAMPS, params)


def palette_count():
    """Return the number of curated palettes plus the automatic-cycle option."""
    return len(_PALETTES) + 1
