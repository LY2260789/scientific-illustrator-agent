"""Small, synchronous bridge to a local Adobe Illustrator, on Windows and macOS.

Windows talks to ``Illustrator.Application`` through COM (``pywin32``); macOS
talks to Illustrator through ``osascript`` and AppleScript's ``do javascript``
command. Both transports expose the same ``IllustratorClient`` API, and the one
used is chosen from ``sys.platform`` at connect time. The macOS application is
discovered dynamically (bundle identifier + installed version), so no version
number or localized application name is ever hard-coded.

Use one client on one thread. Disconnect releases references; it never quits
Illustrator. Mutations target the document created by this client, not selection.
"""

from __future__ import annotations

import json
import logging
import math
import os
import plistlib
import re
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Optional

LOGGER = logging.getLogger(__name__)

#: Stable bundle identifier shared by every Adobe Illustrator release.
ILLUSTRATOR_BUNDLE_ID = "com.adobe.illustrator"

#: ExtendScript global that keeps a reference to the document this client owns.
#: ``$.global`` persists across separate ``do javascript`` calls in one session.
MAC_OWNED_DOCUMENT_GLOBAL = "__SIA_OWNED_DOCUMENT__"

#: Default Apple event timeout for a single JSX call, in seconds. Illustrator can
#: legitimately take a while to launch or to finish a heavy batch, so this is far
#: larger than the transport timeout used by the guarded render client.
DEFAULT_APPLE_TIMEOUT = 300


class IllustratorError(RuntimeError):
    """Actionable failure in the local Illustrator bridge."""


def jsx_literal(value: Any) -> str:
    """Encode data as ES3-compatible literals, including Unicode and paths."""
    return json.dumps(value, ensure_ascii=True, allow_nan=False)


def describe_com_error(exc: Exception) -> str:
    """Explain common HRESULTs without guessing that Illustrator is absent."""
    code = getattr(exc, "hresult", 0) & 0xFFFFFFFF
    hints = {
        0x80040154: "COM class not registered: Illustrator may be missing or its COM registration is damaged. Check installation/repair.",
        0x800401F3: "Invalid COM ProgID: Illustrator.Application is not registered. Check Illustrator installation/repair.",
        0x80080005: "Illustrator startup failed. Launch Illustrator manually and resolve startup/sign-in dialogs.",
        0x80010001: "Illustrator rejected the call. Close modal dialogs and wait until Illustrator is idle.",
        0x8001010A: "Illustrator is busy. Close dialogs and retry when idle.",
        0x800706BA: "Illustrator COM server is unavailable. Check whether Illustrator exited or crashed.",
        0x80010105: "Illustrator reported a server-side exception. Inspect JSX diagnostics and application state before retrying.",
        0x80020003: "Requested COM member is unavailable. Check Illustrator version and scripting support.",
    }
    return f"{hints.get(code, 'Check Illustrator startup, modal dialogs, COM registration and scripting support.')} HRESULT=0x{code:08X}; {exc}"


def describe_apple_script_error(message: str) -> str:
    """Explain common AppleScript/Apple event error numbers from macOS."""
    text = (message or "").strip()
    hints = {
        "-1743": "Automation permission denied. Allow this host under System Settings > Privacy & Security > Automation > Adobe Illustrator, then retry.",
        "-1728": "The Apple event could not resolve its target (Illustrator not installed/registered, or the referenced object/file was not found).",
        "-1712": "The Apple event timed out. Illustrator may be launching, busy with a batch, or showing a modal dialog; wait and retry.",
        "-1708": "The Apple event could not be handled by this Illustrator version.",
        "-1700": "AppleScript could not coerce a value to the expected type (often a file reference).",
        "-2700": "ExtendScript reported a runtime error while executing the JSX.",
        "-128": "The operation was cancelled by the user.",
        "-600": "Illustrator is not running or is otherwise not responding.",
        "-609": "The connection to Illustrator is invalid. Reconnect after Illustrator is responsive.",
        "-610": "No user interaction was allowed while executing the Apple event.",
    }
    for code, hint in hints.items():
        if code in text:
            return f"{hint} AppleScript error: {text}"
    return text or "Unknown AppleScript error."


def _applescript_string(value: str) -> str:
    """Quote a value as an AppleScript string literal.

    AppleScript doubles embedded double quotes and treats a backslash literally;
    it has no backslash escape sequences in string literals.
    """
    return '"' + str(value).replace('"', '""') + '"'


def _read_macos_app(app_path: Path) -> Optional[dict[str, Any]]:
    """Read identity fields from an .app bundle without launching it."""
    plist = app_path / "Contents" / "Info.plist"
    if not plist.is_file():
        return None
    try:
        with plist.open("rb") as stream:
            data = plistlib.load(stream)
    except Exception:  # A malformed bundle should not abort discovery.
        return None
    return {
        "path": str(app_path),
        "bundle_id": str(data.get("CFBundleIdentifier", "") or ""),
        "name": str(data.get("CFBundleDisplayName") or data.get("CFBundleName") or app_path.stem),
        "version": str(data.get("CFBundleShortVersionString") or data.get("CFBundleVersion") or ""),
    }


def _version_key(version: str) -> tuple:
    parts = re.split(r"[.\-]", version or "")
    numbers = []
    for part in parts[:4]:
        try:
            numbers.append(int(part))
        except ValueError:
            numbers.append(0)
    return tuple(numbers)


def _looks_like_bundle_id(value: str) -> bool:
    """True for reverse-DNS bundle identifiers such as com.adobe.illustrator."""
    if not value or value.lower().endswith(".app") or "/" in value or " " in value:
        return False
    return bool(re.match(r"^[A-Za-z][A-Za-z0-9_-]*(\.[A-Za-z0-9_-]+)+$", value))


def detect_illustrator_app() -> Optional[dict[str, Any]]:
    """Find the installed Illustrator on macOS, newest version first.

    Resolution order: the ``SCIENTIFIC_ILLUSTRATOR_APP`` override (a ``.app``
    path, bundle identifier or application name), then ``Adobe Illustrator*.app``
    bundles under ``/Applications`` and ``~/Applications``. Returns ``None`` when
    no installation is found.
    """
    override = os.environ.get("SCIENTIFIC_ILLUSTRATOR_APP", "").strip()
    if override:
        expanded = Path(override).expanduser()
        if expanded.suffix.lower() == ".app":
            # A .app path must exist and expose an Info.plist; nothing else to infer.
            return _read_macos_app(expanded) if expanded.exists() else None
        if _looks_like_bundle_id(override):
            return {"path": "", "bundle_id": override, "name": override, "version": ""}
        return {"path": "", "bundle_id": "", "name": override, "version": ""}

    candidates: list[dict[str, Any]] = []
    seen: set[str] = set()
    for base in ("/Applications", str(Path.home() / "Applications")):
        # Illustrator installs either as "Adobe Illustrator 2027.app" directly or
        # nested inside a version folder as "Adobe Illustrator 2027/Adobe Illustrator.app".
        for pattern in ("Adobe Illustrator*.app", "Adobe Illustrator*/*.app"):
            try:
                matches = list(Path(base).glob(pattern))
            except OSError:
                continue
            for app_path in matches:
                info = _read_macos_app(app_path)
                if not info or info["path"] in seen:
                    continue
                looks_like = (
                    info["bundle_id"] == ILLUSTRATOR_BUNDLE_ID
                    or "illustrator" in info["name"].lower()
                    or "illustrator" in app_path.name.lower()
                )
                if looks_like:
                    seen.add(info["path"])
                    candidates.append(info)
    if not candidates:
        return None
    candidates.sort(key=lambda item: _version_key(item.get("version", "")), reverse=True)
    return candidates[0]


class IllustratorClient:
    """Dispatch Illustrator.Application (Windows) or AppleScript (macOS).

    The public methods are the same on both platforms: ``connect``,
    ``disconnect``, ``get_version``, ``execute_jsx``, ``create_document``,
    ``get_active_document``, ``save_document`` and ``health_check``.
    """

    def __init__(self, apple_timeout: int = DEFAULT_APPLE_TIMEOUT) -> None:
        self._platform = sys.platform
        # Windows COM state.
        self._app: Any = None
        self._document: Any = None
        self._pythoncom: Any = None
        # macOS AppleScript state.
        self._apple_app: Optional[dict[str, Any]] = None
        self._apple_target: Optional[str] = None
        self._apple_timeout = int(apple_timeout)
        # Shared state.
        self._owned = False
        # Unique per-client ExtendScript global so concurrent clients/processes
        # sharing one Illustrator session never read or clobber each other's doc.
        self._owned_key = f"{MAC_OWNED_DOCUMENT_GLOBAL}_{uuid.uuid4().hex}"
        self._thread_id: Optional[int] = None

    def _check_thread(self) -> None:
        if self._thread_id is not None and self._thread_id != threading.get_ident():
            raise IllustratorError("Use IllustratorClient only on the thread that connected it.")

    # ---------------------------------------------------------------- connect
    def connect(self) -> "IllustratorClient":
        """Connect or launch Illustrator without opening or modifying documents."""
        self._check_thread()
        if self._platform == "win32":
            return self._connect_windows()
        if self._platform == "darwin":
            return self._connect_macos()
        raise IllustratorError(
            f"Unsupported platform {self._platform!r}: Illustrator automation supports Windows (COM) and macOS (AppleScript)."
        )

    def _connect_windows(self) -> "IllustratorClient":
        if self._app is not None:
            return self
        try:
            import pythoncom
            import win32com.client
        except ImportError as exc:
            raise IllustratorError("pywin32 is missing: run python -m pip install -r requirements.txt") from exc
        try:
            pythoncom.CoInitialize()
            self._pythoncom = pythoncom
            self._thread_id = threading.get_ident()
            self._app = win32com.client.Dispatch("Illustrator.Application")
            LOGGER.info("Connected to Illustrator %s", self.get_version())
        except Exception as exc:
            self.disconnect()
            raise IllustratorError(f"Cannot connect to Illustrator: {describe_com_error(exc)}") from exc
        return self

    def _connect_macos(self) -> "IllustratorClient":
        if self._apple_target is not None:
            return self
        app = detect_illustrator_app()
        if app is None:
            raise IllustratorError(
                "Adobe Illustrator was not found. Install Illustrator, or set SCIENTIFIC_ILLUSTRATOR_APP "
                "to its .app path, bundle identifier or application name."
            )
        self._thread_id = threading.get_ident()
        self._apple_app = app
        if app.get("bundle_id"):
            self._apple_target = "application id " + _applescript_string(app["bundle_id"])
        else:
            self._apple_target = "application " + _applescript_string(app["name"])
        LOGGER.info("Connecting to %s (%s) via AppleScript", app.get("name"), app.get("version") or "unknown version")
        try:
            # Suppress modal alerts so scripting never blocks on a dialog such as the
            # New Document dialog some Illustrator builds show when opening a document.
            try:
                self._run_jsx_apple("app.userInteractionLevel = UserInteractionLevel.DONTDISPLAYALERTS; 0;")
            except Exception:
                LOGGER.debug("Could not suppress Illustrator alert dialogs", exc_info=True)
            # Probing here launches Illustrator if it is not already running.
            LOGGER.info("Connected to Illustrator %s", self.get_version())
        except Exception:
            self._thread_id = None
            self._apple_target = None
            self._apple_app = None
            raise
        return self

    def disconnect(self) -> None:
        """Release this client's references; leave Illustrator and documents open."""
        self._check_thread()
        self._owned = False
        self._document = None
        self._app = None
        self._apple_target = None
        self._apple_app = None
        if self._pythoncom is not None:
            self._pythoncom.CoUninitialize()
        self._pythoncom = None
        self._thread_id = None

    # ------------------------------------------------------------- accessors
    def _require_app(self) -> Any:
        self._check_thread()
        if self._app is None:
            raise IllustratorError("Not connected. Call connect() first.")
        return self._app

    def _require_apple(self) -> str:
        self._check_thread()
        if self._apple_target is None:
            raise IllustratorError("Not connected. Call connect() first.")
        return self._apple_target

    def _has_owned_document(self) -> bool:
        if self._platform == "win32":
            return self._document is not None
        return self._owned

    def get_version(self) -> str:
        """Read the actual installed application version."""
        if self._platform != "win32":
            self._require_apple()
            return self._run_jsx_apple("app.version;").strip()
        try:
            return str(self._require_app().Version)
        except IllustratorError:
            raise
        except Exception as exc:
            raise IllustratorError(f"Cannot read Illustrator version: {describe_com_error(exc)}") from exc

    # -------------------------------------------------------------- macOS I/O
    def _run_jsx_apple(self, script: str) -> str:
        """Execute JSX through ``osascript`` and return its last-expression result."""
        target = self._require_apple()
        try:
            temp = tempfile.NamedTemporaryFile(
                mode="w", prefix="sia_jsx_", suffix=".jsx", delete=False, encoding="utf-8"
            )
        except OSError as exc:
            raise IllustratorError(f"Could not create a temporary JSX file: {exc}") from exc
        temp_path = temp.name
        try:
            try:
                with temp as stream:
                    stream.write(script)
            except OSError as exc:
                raise IllustratorError(f"Could not write the temporary JSX file: {exc}") from exc
            command = [
                "osascript",
                "-e", "on run argv",
                "-e", "set jsxFile to (POSIX file (item 1 of argv))",
                "-e", f"with timeout of {self._apple_timeout} seconds",
                "-e", f"tell {target} to return do javascript file jsxFile",
                "-e", "end timeout",
                "-e", "end run",
                "--", temp_path,
            ]
            try:
                completed = subprocess.run(
                    command,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=self._apple_timeout + 10,
                )
            except FileNotFoundError as exc:
                raise IllustratorError("osascript was not found; macOS AppleScript automation is unavailable.") from exc
            except subprocess.TimeoutExpired as exc:
                raise IllustratorError(
                    f"The AppleScript bridge timed out after {self._apple_timeout + 10}s. "
                    "Illustrator may be launching, busy, or showing a modal dialog."
                ) from exc
            except OSError as exc:
                raise IllustratorError(f"Could not run osascript: {exc}") from exc
            if completed.returncode != 0:
                LOGGER.error("do javascript failed: %s", (completed.stderr or "").strip())
                raise IllustratorError(
                    "Illustrator rejected the JSX request. " + describe_apple_script_error(completed.stderr)
                )
            stdout = completed.stdout or ""
            return stdout[:-1] if stdout.endswith("\n") else stdout
        finally:
            try:
                os.unlink(temp_path)
            except OSError:
                pass

    # ------------------------------------------------------------- execution
    def execute_jsx(self, script: str, *, owned_document: bool = True) -> str:
        """Execute trusted internal JSX, with errors and timings in the log.

        This is a developer escape hatch, not an agent-facing arbitrary-JS tool.
        Scripts are not retried: a failed call may already have made changes.
        """
        started = time.perf_counter()
        if self._platform == "win32":
            return self._execute_jsx_windows(script, owned_document, started)
        return self._execute_jsx_macos(script, owned_document, started)

    def _execute_jsx_windows(self, script: str, owned_document: bool, started: float) -> str:
        app = self._require_app()
        if not script.strip():
            raise ValueError("JSX cannot be empty")
        LOGGER.debug("Generated JSX:\n%s", script)
        try:
            if owned_document:
                if not self._has_owned_document():
                    raise IllustratorError("Create a new owned document before drawing or saving.")
                self._document.Activate()
            result = str(app.DoJavaScript(script))
            LOGGER.info("DoJavaScript succeeded in %.3fs; result=%s", time.perf_counter() - started, result)
            return result
        except IllustratorError:
            raise
        except Exception as exc:
            LOGGER.exception("DoJavaScript failed after %.3fs", time.perf_counter() - started)
            raise IllustratorError(
                "DoJavaScript unavailable or execution failed. Check scripting support, JSX syntax/API and modal dialogs. "
                + describe_com_error(exc)
            ) from exc

    def _owned_document_prefix(self) -> str:
        """JSX that re-activates this client's owned document, or fails safely."""
        name = jsx_literal(self._owned_key)
        return (
            "(function(){var d=$.global[" + name + "];var live=false;"
            "for(var i=0;i<app.documents.length;i++){if(app.documents[i]===d){live=true;break;}}"
            "if(!live)throw new Error('Create a new owned document before drawing or saving.');"
            "try{d.activate();}catch(e){throw new Error('Could not activate the owned document: '+e.message);}"
            "if(app.activeDocument!==d)throw new Error('The owned document could not be activated.');"
            "return 0;}());\n"
        )

    def _execute_jsx_macos(self, script: str, owned_document: bool, started: float) -> str:
        self._require_apple()
        if not script.strip():
            raise ValueError("JSX cannot be empty")
        if owned_document:
            if not self._has_owned_document():
                raise IllustratorError("Create a new owned document before drawing or saving.")
            script = self._owned_document_prefix() + script
        LOGGER.debug("Generated JSX:\n%s", script)
        try:
            result = self._run_jsx_apple(script)
        except IllustratorError:
            raise
        except Exception as exc:
            LOGGER.exception("do javascript failed after %.3fs", time.perf_counter() - started)
            raise IllustratorError("do javascript failed. " + describe_apple_script_error(str(exc))) from exc
        LOGGER.info("do javascript succeeded in %.3fs; result=%s", time.perf_counter() - started, result)
        return result

    # -------------------------------------------------------------- documents
    def create_document(self, width: float = 520, height: float = 300) -> Any:
        """Create a fresh RGB document in points and track it as owned.

        Returns the Windows COM document reference; on macOS the document is
        tracked internally and ``None`` is returned (callers use ``execute_jsx``).
        """
        if not all(math.isfinite(v) and 1 <= v <= 16383 for v in (width, height)):
            raise ValueError("Document dimensions must be finite and between 1 and 16383 pt")
        if self._platform == "win32":
            self.execute_jsx(
                f"app.documents.add(DocumentColorSpace.RGB, {jsx_literal(width)}, {jsx_literal(height)}); app.activeDocument.name;",
                owned_document=False,
            )
            try:
                self._document = self._require_app().ActiveDocument
                return self._document
            except Exception as exc:
                raise IllustratorError(f"Document created but reference retrieval failed: {describe_com_error(exc)}") from exc
        self._require_apple()
        name = jsx_literal(self._owned_key)
        script = (
            "app.userInteractionLevel = UserInteractionLevel.DONTDISPLAYALERTS;"
            f"(function(){{var d=app.documents.add(DocumentColorSpace.RGB, {jsx_literal(width)}, {jsx_literal(height)});"
            f"$.global[{name}]=d;return d.name;}}());"
        )
        self._run_jsx_apple(script)
        self._owned = True
        return None

    def get_active_document(self) -> Any:
        """Return a read-only caller reference or None; does not adopt ownership."""
        if self._platform != "win32":
            self._require_apple()
            result = self._run_jsx_apple("app.documents.length ? app.activeDocument.name : '';").strip()
            return result or None
        app = self._require_app()
        try:
            return app.ActiveDocument if app.Documents.Count else None
        except Exception as exc:
            raise IllustratorError(f"Cannot inspect active document: {describe_com_error(exc)}") from exc

    def save_document(self, path: Path) -> Path:
        """Save owned artwork to a new .ai path; refuse existing destinations."""
        destination = Path(path).expanduser().resolve()
        if destination.suffix.lower() != ".ai":
            raise ValueError("Save destination must have an .ai extension")
        if destination.exists():
            raise FileExistsError(f"Refusing to overwrite: {destination}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        self.execute_jsx(
            "(function () { var target = new File(" + jsx_literal(destination.as_posix()) + ");"
            "if (target.exists) throw new Error('Destination already exists');"
            "var options = new IllustratorSaveOptions(); options.pdfCompatible = true;"
            "app.activeDocument.saveAs(target, options); return target.fsName; }());"
        )
        if not destination.is_file() or destination.stat().st_size == 0:
            raise IllustratorError(f"saveAs returned but output is absent/empty: {destination}")
        return destination

    def health_check(self) -> dict[str, Any]:
        """Check version and read-only scripting connectivity."""
        return {"version": self.get_version(), "jsx_version": self.execute_jsx("app.version;", owned_document=False)}

    def __enter__(self) -> "IllustratorClient":
        return self.connect()

    def __exit__(self, *args: Any) -> None:
        self.disconnect()
