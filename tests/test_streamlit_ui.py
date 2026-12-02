# -*- coding: utf-8 -*-
import os
import pathlib
import sys
import unittest

from streamlit.testing.v1 import AppTest

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class StreamlitAppTests(unittest.TestCase):
    def setUp(self):
        self._old_cfg_env = os.environ.get("SKYDBVAL_CONFIG")
        os.environ["SKYDBVAL_CONFIG"] = str(ROOT / "config.example.json")

    def tearDown(self):
        if self._old_cfg_env is None:
            os.environ.pop("SKYDBVAL_CONFIG", None)
        else:
            os.environ["SKYDBVAL_CONFIG"] = self._old_cfg_env

    def test_all_pages_render_without_exception(self):
        app_file = str(ROOT / "streamlit_app.py")
        at = AppTest.from_file(app_file, default_timeout=20).run()
        self.assertFalse(at.exception, f"Dashboard exception: {at.exception}")

        for rel_page in [
            "app_pages/update_runner.py",
            "app_pages/shadow_replay.py",
            "app_pages/origin_simulator.py",
            "app_pages/history.py",
            "app_pages/settings.py",
        ]:
            at = at.switch_page(rel_page).run()
            self.assertFalse(at.exception, f"{rel_page} exception: {at.exception}")


if __name__ == "__main__":
    unittest.main()
