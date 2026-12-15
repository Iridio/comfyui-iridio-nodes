import os
import sys
import unittest

sys.path.insert(0, os.environ["COMFYUI_PATH"])
from comfy.cli_args import args
args.cpu = True

from iridio_test_support import module


class LatentResolutionTest(unittest.TestCase):
    def setUp(self):
        self.feature = module("latent_resolution")

    def test_default_and_inactive_refining(self):
        self.assertEqual(self.feature.resolve_dimensions("Krea 2 Raw", "1 pass", 912, 1216, 9, 0),
                         (912, 1216, 912, 1216))

    def test_two_passes_for_both_profiles(self):
        for profile in ("Krea 2 Raw", "Krea 2 Turbo"):
            self.assertEqual(self.feature.resolve_dimensions(profile, "2 passes", 912, 1216, 1152, 1536),
                             (912, 1216, 1152, 1536))

    def test_custom_eight_pixel_grid(self):
        for profile in ("Krea 2 Raw", "Krea 2 Turbo"):
            for dims in ((1080, 1440, 1440, 1928), (768, 1016, 1080, 1440)):
                self.assertEqual(self.feature.resolve_dimensions(profile, "2 passes", *dims), dims)
            with self.assertRaisesRegex(ValueError, "Refine Width must be a multiple of 8"):
                self.feature.resolve_dimensions(profile, "2 passes", 912, 1216, 1084, 1440)

    def test_invalid_dimensions_modes_and_profiles(self):
        for profile, mode, width, height, refine_width, refine_height in (
            ("Krea 2 Raw", "1 pass", 1084, 1440, 0, 0),
            ("Krea 2 Raw", "1 pass", 1080, 1350, 0, 0),
            ("Krea 2 Raw", "2 passes", 912, 1216, 16, 48),
            ("Krea 2 Turbo", "1 pass", 0, 1216, 0, 0),
            ("Krea 2 Raw", "1 pass", 912.5, 1216, 0, 0),
            ("Krea 2 Raw", "1 pass", 912, 999999, 0, 0),
            ("Other", "1 pass", 912, 1216, 0, 0),
            ("Krea 2 Raw", "3 passes", 912, 1216, 0, 0),
        ):
            with self.subTest(profile=profile, mode=mode, width=width):
                with self.assertRaises(ValueError):
                    self.feature.resolve_dimensions(profile, mode, width, height, refine_width, refine_height)

    def test_catalogue_and_latent_metadata(self):
        profiles = self.feature.CATALOGUE["profiles"]
        self.assertEqual(set(profiles), {"Krea 2 Raw", "Krea 2 Turbo"})
        for profile in profiles.values():
            self.assertEqual(set(profile["aspects"]), {"1:1", "4:5", "3:4", "2:3", "9:16", "16:9"})
            for aspect, options in profile["aspects"].items():
                a, b = map(int, aspect.split(":"))
                self.assertEqual(len(set(map(tuple, options["generation"]))), 4)
                self.assertEqual(len(set(map(tuple, options["refining"]))), 3)
                for w, h in options["generation"] + options["refining"]:
                    self.assertEqual(w * b, h * a)
                    self.assertEqual((w % 16, h % 16), (0, 0))
        result = self.feature.LatentResolution.execute("Krea 2 Raw", "2 passes", 912, 1216, 1152, 1536)
        latent, *sizes = result.result
        self.assertEqual(sizes, [912, 1216, 1152, 1536])
        self.assertEqual(tuple(latent["samples"].shape), (1, 4, 152, 114))
        self.assertEqual(latent["downscale_ratio_spacial"], 8)
