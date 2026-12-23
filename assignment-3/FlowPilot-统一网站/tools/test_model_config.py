"""Check model switching and credential precedence without network or private files."""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


SITE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("flowpilot_gateway_test", SITE / "server.py")
assert spec and spec.loader
gateway = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gateway)

SELECTED_MODEL = "deepseek-v4-flash-ga-260731"
SETTINGS = {
    "model": SELECTED_MODEL,
    "temperature": 0.6,
    "thinking": "disabled",
    "max_tokens": 8192,
    "timeout_s": 180,
}


class ModelConfigurationTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.workspace = Path(temporary.name)
        self.site = self.workspace / "site"
        self.site.mkdir()
        (self.site / "model-config.json").write_text(json.dumps(SETTINGS), encoding="utf-8")
        self.here_patch = patch.object(gateway, "HERE", self.site)
        self.workspace_patch = patch.object(gateway, "WORKSPACE", self.workspace)
        self.here_patch.start()
        self.workspace_patch.start()
        self.addCleanup(self.here_patch.stop)
        self.addCleanup(self.workspace_patch.stop)

    def test_both_workbenches_use_selected_model_and_keep_source_environment(self):
        original = {"ARK_API_KEY": "fake-ark-key", "ARK_MODEL": "old-model"}
        with patch.dict(os.environ, original, clear=True):
            for app in gateway.APPS:
                with self.subTest(app=app):
                    env = gateway.worker_environment(app)
                    self.assertEqual(env["LLM_MODEL"], SELECTED_MODEL)
                    self.assertEqual(env["LLM_EXEC_MODEL"], SELECTED_MODEL)
                    self.assertEqual(env["ARK_MODEL"], SELECTED_MODEL)
                    self.assertEqual(env["LLM_API_KEY"], original["ARK_API_KEY"])
                    self.assertEqual(env["LLM_EXEC_API_KEY"], original["ARK_API_KEY"])
                    self.assertEqual(env["LLM_BASE_URL"], "https://ark.cn-beijing.volces.com/api/v3")
                    self.assertEqual(env["LLM_TEMPERATURE"], "0.6")
                    self.assertEqual(env["LLM_THINKING"], "disabled")
                    self.assertEqual(env["LLM_MAX_TOKENS"], "8192")
                    self.assertEqual(env["LLM_TIMEOUT_S"], "180")
            self.assertEqual(dict(os.environ), original)

    def test_explicit_credentials_and_endpoints_survive_model_switch(self):
        original = {
            "LLM_API_KEY": "fake-planning-key", "LLM_EXEC_API_KEY": "fake-execution-key",
            "LLM_BASE_URL": "https://example.invalid/planning", "LLM_EXEC_BASE_URL": "https://example.invalid/execution",
            "LLM_MODEL": "old-planning", "LLM_EXEC_MODEL": "old-execution",
            "ARK_API_KEY": "fake-ark-key",
        }
        with patch.dict(os.environ, original, clear=True):
            for app in gateway.APPS:
                env = gateway.worker_environment(app)
                for variable in ("LLM_API_KEY", "LLM_EXEC_API_KEY", "LLM_BASE_URL", "LLM_EXEC_BASE_URL"):
                    self.assertEqual(env[variable], original[variable])
                self.assertEqual(env["LLM_MODEL"], SELECTED_MODEL)
                self.assertEqual(env["LLM_EXEC_MODEL"], SELECTED_MODEL)

    def test_private_project_configuration_is_left_for_worker_to_load(self):
        for relative, app in (("assignment-1-check/assignment-1", "assignment-1"), ("demo-workbench", "assignment-2")):
            directory = self.workspace / relative
            directory.mkdir(parents=True)
            (directory / ".env").write_text("# fake private project configuration\n", encoding="utf-8")
            with self.subTest(app=app), patch.dict(os.environ, {"ARK_API_KEY": "fake-ark-key"}, clear=True):
                env = gateway.worker_environment(app)
                self.assertNotIn("LLM_API_KEY", env)
                self.assertEqual(env["LLM_MODEL"], SELECTED_MODEL)

    def test_absent_site_config_preserves_existing_model(self):
        (self.site / "model-config.json").unlink()
        with patch.dict(os.environ, {"LLM_API_KEY": "fake-key", "LLM_MODEL": "existing-model"}, clear=True):
            env = gateway.worker_environment("assignment-1")
        self.assertEqual(env["LLM_MODEL"], "existing-model")

    def test_invalid_model_is_rejected(self):
        for model in ("", "   ", 123, []):
            with self.subTest(model=model):
                (self.site / "model-config.json").write_text(json.dumps({"model": model}), encoding="utf-8")
                with self.assertRaisesRegex(RuntimeError, "nonempty string"):
                    gateway.worker_environment("assignment-1")


if __name__ == "__main__":
    unittest.main()
