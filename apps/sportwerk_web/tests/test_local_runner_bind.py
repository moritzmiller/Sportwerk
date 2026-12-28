from __future__ import annotations

import os
import runpy
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import app as app_entrypoint

run_sportwerk_main = runpy.run_path(
    Path(__file__).resolve().parents[1] / "scripts" / "run-sportwerk.py"
)["main"]


class LocalRunnerBindTests(unittest.TestCase):
    def test_app_entrypoint_binds_to_loopback_by_default(self) -> None:
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("HOST", None)
            with patch.object(app_entrypoint.app, "run") as run_server, patch.object(
                app_entrypoint, "ensure_instance_dirs"
            ):
                self.assertEqual(app_entrypoint.main(), 0)

        run_server.assert_called_once_with(host="127.0.0.1", port=5000, debug=False)

    def test_script_runner_binds_to_loopback_by_default(self) -> None:
        fake_app = SimpleNamespace(app=SimpleNamespace(run=Mock()), ensure_instance_dirs=Mock())
        with (
            patch.dict(os.environ, {}, clear=False),
            patch.dict(sys.modules, {"app": fake_app}),
            patch.object(sys, "argv", ["run-sportwerk.py"]),
        ):
            os.environ.pop("HOST", None)
            self.assertEqual(run_sportwerk_main(), 0)

        fake_app.app.run.assert_called_once_with(host="127.0.0.1", port=5000, debug=False)

    def test_script_runner_allows_an_explicit_host_override(self) -> None:
        fake_app = SimpleNamespace(app=SimpleNamespace(run=Mock()), ensure_instance_dirs=Mock())
        with (
            patch.dict(os.environ, {"HOST": "0.0.0.0"}),
            patch.dict(sys.modules, {"app": fake_app}),
            patch.object(sys, "argv", ["run-sportwerk.py"]),
        ):
            self.assertEqual(run_sportwerk_main(), 0)

        fake_app.app.run.assert_called_once_with(host="0.0.0.0", port=5000, debug=False)


if __name__ == "__main__":
    unittest.main()
