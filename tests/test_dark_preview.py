import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image

from scripts.preview_e6_dark import check_display_ready, dark_frame


class DarkPreviewTests(unittest.TestCase):
    def test_inverts_black_white_and_keeps_colored_pigments(self):
        image = Image.new("RGB", (20, 20), "white")
        image.putpixel((1, 1), (0, 0, 0))
        for x, color in ((5, (255, 0, 0)), (9, (0, 0, 255)), (13, (255, 255, 0))):
            image.putpixel((x, 10), color)
        frame = dark_frame(image)
        self.assertEqual(frame.getpixel((1, 1)), (255, 255, 255))
        self.assertEqual(frame.getpixel((19, 19)), (0, 0, 0))
        for x, color in ((5, (255, 0, 0)), (9, (0, 0, 255)), (13, (255, 255, 0))):
            self.assertEqual(frame.getpixel((x, 10)), color)
            self.assertEqual(frame.getpixel((x - 1, 10)), (255, 255, 255))

    @patch("scripts.preview_e6_dark.subprocess.run")
    def test_rejects_a_timer_that_would_replace_the_preview(self, run):
        run.return_value = Mock(stdout="active\n", returncode=0, stderr="")
        with self.assertRaisesRegex(ValueError, "must be inactive"):
            check_display_ready(Path("/unused"))

    @patch("scripts.preview_e6_dark.subprocess.run")
    def test_requires_minimum_physical_refresh_interval(self, run):
        run.return_value = Mock(stdout="inactive\n", returncode=3, stderr="")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "frame.png"
            path.write_text('{"started_at":1000}')
            with self.assertRaisesRegex(ValueError, "Wait another"):
                check_display_ready(path, now=1100)
            check_display_ready(path, now=1180)


if __name__ == "__main__":
    unittest.main()
