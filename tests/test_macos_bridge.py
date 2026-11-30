"""Offline checks for the macOS AppleScript bridge (no Illustrator required).

These tests exercise the transport, application discovery and ownership guards by
mocking ``subprocess.run`` so they pass on Windows and macOS alike.
"""

import os
import plistlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from illustrator import com_client  # noqa: E402
from illustrator.com_client import (  # noqa: E402
    IllustratorClient,
    IllustratorError,
    MAC_OWNED_DOCUMENT_GLOBAL,
    detect_illustrator_app,
    describe_apple_script_error,
)


def _darwin_client():
    client = IllustratorClient()
    client._platform = "darwin"
    client._apple_target = 'application id "com.adobe.illustrator"'
    return client


class AppleScriptHelpersTests(unittest.TestCase):
    def test_applescript_string_doubles_quotes_and_keeps_backslash(self):
        self.assertEqual(com_client._applescript_string('a"b\\c'), '"a""b\\c"')

    def test_describe_apple_script_error_maps_codes(self):
        self.assertIn("Automation permission", describe_apple_script_error("execution error (-1743)"))
        self.assertIn("timed out", describe_apple_script_error("AppleEvent timed out (-1712)"))
        self.assertIn("could not resolve its target", describe_apple_script_error("(-1728)"))
        self.assertEqual(describe_apple_script_error(""), "Unknown AppleScript error.")
        self.assertEqual(describe_apple_script_error("weird"), "weird")

    def test_version_key_orders_versions(self):
        versions = ["31.0.0", "27.9.1", "31.1.0"]
        self.assertEqual(sorted(versions, key=com_client._version_key), ["27.9.1", "31.0.0", "31.1.0"])


class DiscoveryTests(unittest.TestCase):
    def test_override_bundle_identifier(self):
        with patch.dict(os.environ, {"SCIENTIFIC_ILLUSTRATOR_APP": "com.adobe.illustrator"}):
            info = detect_illustrator_app()
        self.assertEqual(info["bundle_id"], "com.adobe.illustrator")

    def test_override_app_name(self):
        with patch.dict(os.environ, {"SCIENTIFIC_ILLUSTRATOR_APP": "Adobe Illustrator"}):
            info = detect_illustrator_app()
        self.assertEqual(info["name"], "Adobe Illustrator")
        self.assertEqual(info["bundle_id"], "")

    def test_override_reads_app_bundle(self):
        with tempfile.TemporaryDirectory() as directory:
            app_path = Path(directory) / "Adobe Illustrator 2099.app"
            contents = app_path / "Contents"
            contents.mkdir(parents=True)
            with (contents / "Info.plist").open("wb") as stream:
                plistlib.dump(
                    {
                        "CFBundleIdentifier": "com.adobe.illustrator",
                        "CFBundleDisplayName": "Adobe Illustrator",
                        "CFBundleShortVersionString": "99.0.0",
                    },
                    stream,
                )
            with patch.dict(os.environ, {"SCIENTIFIC_ILLUSTRATOR_APP": str(app_path)}):
                info = detect_illustrator_app()
        self.assertEqual(info["bundle_id"], "com.adobe.illustrator")
        self.assertEqual(info["version"], "99.0.0")
        self.assertEqual(info["name"], "Adobe Illustrator")


class TransportTests(unittest.TestCase):
    def test_run_jsx_returns_stripped_stdout_and_cleans_temp_file(self):
        client = _darwin_client()
        completed = subprocess.CompletedProcess(args=[], returncode=0, stdout="OK|3|0|\n", stderr="")
        seen = {}

        def fake_run(command, **kwargs):
            seen["path"] = command[-1]
            seen["existed"] = Path(command[-1]).is_file()
            seen["content"] = Path(command[-1]).read_text(encoding="utf-8")
            return completed

        with patch("illustrator.com_client.subprocess.run", side_effect=fake_run) as run:
            result = client._run_jsx_apple("app.version;")
            command = run.call_args.args[0]
            self.assertTrue(command[-1].endswith(".jsx"))
        self.assertEqual(result, "OK|3|0|")
        self.assertTrue(seen["existed"])          # existed while osascript ran
        self.assertEqual(seen["content"], "app.version;")
        self.assertEqual(command[0], "osascript")
        self.assertTrue(any("do javascript file" in part for part in command))
        self.assertTrue(any("com.adobe.illustrator" in part for part in command))
        self.assertFalse(Path(seen["path"]).exists())  # removed afterwards

    def test_run_jsx_raises_on_nonzero_exit(self):
        client = _darwin_client()
        completed = subprocess.CompletedProcess(args=[], returncode=1, stdout="", stderr="error (-1743)")
        with patch("illustrator.com_client.subprocess.run", return_value=completed):
            with self.assertRaisesRegex(IllustratorError, "Automation permission"):
                client._run_jsx_apple("app.version;")

    def test_run_jsx_raises_on_timeout(self):
        client = _darwin_client()
        with patch("illustrator.com_client.subprocess.run", side_effect=subprocess.TimeoutExpired("osascript", 1)):
            with self.assertRaisesRegex(IllustratorError, "timed out"):
                client._run_jsx_apple("app.version;")

    def test_get_version_uses_app_version_expression(self):
        client = _darwin_client()
        with patch.object(client, "_run_jsx_apple", return_value="31.0.0") as run:
            self.assertEqual(client.get_version(), "31.0.0")
        self.assertEqual(run.call_args.args[0], "app.version;")


class OwnershipTests(unittest.TestCase):
    def test_execute_requires_owned_document_before_touching_illustrator(self):
        client = _darwin_client()
        with patch.object(client, "_run_jsx_apple") as run:
            with self.assertRaisesRegex(IllustratorError, "Create a new owned document"):
                client.execute_jsx("app.activeDocument.close();")
        run.assert_not_called()

    def test_owned_execution_prefixes_activation_guard(self):
        client = _darwin_client()
        client._owned = True
        with patch.object(client, "_run_jsx_apple", return_value="") as run:
            client.execute_jsx("SENTINEL;")
        script = run.call_args.args[0]
        self.assertIn("Create a new owned document before drawing or saving", script)
        self.assertIn("app.activeDocument!==d", script)
        self.assertIn("activate", script)
        self.assertTrue(script.endswith("SENTINEL;"))

    def test_owned_global_key_is_unique_per_client(self):
        first, second = _darwin_client(), _darwin_client()
        self.assertNotEqual(first._owned_key, second._owned_key)
        self.assertTrue(first._owned_key.startswith(MAC_OWNED_DOCUMENT_GLOBAL))

    def test_create_document_stores_owned_reference(self):
        client = _darwin_client()
        with patch.object(client, "_run_jsx_apple", return_value="untitled") as run:
            client.create_document(200, 120)
        self.assertTrue(client._owned)
        script = run.call_args.args[0]
        self.assertIn("documents.add", script)
        self.assertIn(MAC_OWNED_DOCUMENT_GLOBAL, script)
        self.assertIn("DONTDISPLAYALERTS", script)

    def test_create_document_rejects_bad_dimensions_before_ios(self):
        client = _darwin_client()
        with patch.object(client, "_run_jsx_apple") as run:
            for value in (0, -1, float("nan"), 20000):
                with self.assertRaises(ValueError):
                    client.create_document(width=value)
        run.assert_not_called()


class PlatformDispatchTests(unittest.TestCase):
    def test_unsupported_platform_is_reported(self):
        client = IllustratorClient()
        client._platform = "linux"
        with self.assertRaisesRegex(IllustratorError, "Unsupported platform"):
            client.connect()

    def test_connect_macos_without_install_reports_missing(self):
        client = IllustratorClient()
        client._platform = "darwin"
        with patch("illustrator.com_client.detect_illustrator_app", return_value=None):
            with self.assertRaisesRegex(IllustratorError, "not found"):
                client.connect()


if __name__ == "__main__":
    unittest.main()
