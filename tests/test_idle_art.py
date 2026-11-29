"""Desktop regression tests; the Viper decorator/pointers are emulated here."""

import importlib.util
import pathlib
import sys
import types
import unittest


class IdleArtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = pathlib.Path(__file__).resolve().parents[1] / "idle_art.py"
        spec = importlib.util.spec_from_file_location("idle_art_test_module", path)
        cls.art = importlib.util.module_from_spec(spec)
        previous = sys.modules.get("micropython")
        sys.modules["micropython"] = types.SimpleNamespace(viper=lambda f: f)
        try:
            spec.loader.exec_module(cls.art)
        finally:
            if previous is None:
                del sys.modules["micropython"]
            else:
                sys.modules["micropython"] = previous
        cls.art.ptr8 = lambda value: value
        cls.art.ptr16 = lambda value: value

    def setUp(self):
        art = self.art
        art._LAVA_LAST_PHASE = None
        art._LAVA_MASS[:] = [0] * art._LAVA_COUNT
        art._LAVA_DELAY[:] = [0] * art._LAVA_COUNT
        art._LAVA_PARENT[:] = list(range(art._LAVA_COUNT))

    def test_lava_spawns_at_normal_speed(self):
        art = self.art
        frame = bytearray(8192)
        for frame_num in range(1, 51):
            art.render_gradient(frame, frame_num * 65536, 4, 1.0, 2, 0, 1, 3)
        self.assertEqual(art._LAVA_LAST_PHASE, 50)
        self.assertEqual(sum(bool(mass) for mass in art._LAVA_MASS), 3)

    def test_fractional_phase_advances_and_spawns(self):
        art = self.art
        frame = bytearray(8192)
        increment = int(0.1 * 65536)
        for frame_num in range(1, 102):
            art.render_gradient(frame, frame_num * increment, 0, 0.1, 2, 0, 1, 3)
        self.assertEqual(art._LAVA_LAST_PHASE, 10)
        self.assertEqual(sum(bool(mass) for mass in art._LAVA_MASS), 3)

    def test_lava_density_limit_and_gradient_frame(self):
        art = self.art
        frame = bytearray(8192)
        for frame_num in range(1, 4):
            art.render_gradient(frame, frame_num * 65536, 0, 1.0, 2, 0, 1, 16)
        self.assertEqual(sum(bool(mass) for mass in art._LAVA_MASS), 16)
        art.render_gradient(frame, 100 * 65536, 0, 1.0, 2, 0, 0, 16)
        self.assertTrue(any(frame))

    def test_phase_wrap_and_reset_do_not_run_a_backlog(self):
        art = self.art
        art._LAVA_LAST_PHASE = (1 << 20) - 2
        art._advance_lava(1 << 16, 2, 2)
        self.assertEqual(art._LAVA_LAST_PHASE, 1)
        self.assertEqual(sum(bool(mass) for mass in art._LAVA_MASS), 2)
        art._advance_lava(0, 2, 2)
        self.assertEqual(art._LAVA_LAST_PHASE, 0)
        self.assertEqual(sum(bool(mass) for mass in art._LAVA_MASS), 2)


if __name__ == "__main__":
    unittest.main()