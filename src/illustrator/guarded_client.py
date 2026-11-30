"""A bounded client for render jobs. The child owns COM, never the desktop app."""
from __future__ import annotations
import multiprocessing as mp
from pathlib import Path
import sys

from illustrator.com_client import IllustratorClient, IllustratorError

#: Per-call AppleScript timeout inside the guarded worker. Kept below the 60s
#: parent timeout so a slow call fails cleanly (IllustratorError) instead of the
#: parent killing the worker mid-AppleEvent, which can wedge a shared Illustrator.
GUARDED_APPLE_TIMEOUT = 45


def _check_window():
    if sys.platform != 'win32':
        return
    import win32gui
    import ctypes
    hung = ctypes.windll.user32.IsHungAppWindow
    hung.argtypes = [ctypes.c_void_p]
    windows = []
    def collect(hwnd, _):
        if win32gui.GetClassName(hwnd).lower() == 'illustrator':
            windows.append(hwnd)
    win32gui.EnumWindows(collect, None)
    if any(hung(hwnd) for hwnd in windows):
        raise IllustratorError('Illustrator is unresponsive. No drawing request was submitted.')


def _serve(channel):
    try:
        _check_window()
        with IllustratorClient(apple_timeout=GUARDED_APPLE_TIMEOUT) as client:
            channel.send((True, client.get_version()))
            while True:
                method, args, kwargs = channel.recv()
                if method == 'disconnect':
                    return
                _check_window()
                try:
                    result = getattr(client, method)(*args, **kwargs)
                    if method == 'create_document':
                        result = None  # The document reference stays in this apartment.
                    channel.send((True, result))
                except Exception as exc:
                    channel.send((False, str(exc)))
    except (EOFError, BrokenPipeError):
        pass
    except Exception as exc:
        try:
            channel.send((None, str(exc)))
        except (EOFError, OSError):
            pass
    finally:
        channel.close()


class GuardedIllustratorClient:
    """No command is retried. A timed-out operation may still be running in Illustrator."""
    def __init__(self, timeout=60, worker=_serve):
        self.timeout = timeout
        self.worker = worker
        self.process = self.channel = None
        self.version = None

    @property
    def available(self):
        return self.channel is not None

    def __enter__(self):
        ctx = mp.get_context('spawn')
        self.channel, child = ctx.Pipe()
        self.process = ctx.Process(target=self.worker, args=(child,), daemon=True)
        self.process.start()
        child.close()
        try:
            self.version = self._receive('connect')
        except BaseException:
            self._stop()
            raise
        return self

    def _stop(self):
        if self.channel is not None:
            self.channel.close()
            self.channel = None
        if self.process is not None:
            if self.process.is_alive():
                self.process.terminate()
            self.process.join(2)
            self.process = None

    def _receive(self, operation):
        try:
            if not self.channel.poll(self.timeout):
                self._stop()
                raise IllustratorError(f'Illustrator timed out during {operation} after {self.timeout}s. '
                                       'This client is stopped. Illustrator may still be processing the last request.')
            ok, value = self.channel.recv()
        except (EOFError, OSError) as exc:
            self._stop()
            raise IllustratorError(f'Illustrator worker disconnected during {operation}') from exc
        if ok is None:
            self._stop()
        if not ok:
            raise IllustratorError(value)
        return value

    def _call(self, operation, *args, **kwargs):
        if self.channel is None:
            raise IllustratorError('Illustrator client is stopped')
        try:
            self.channel.send((operation,args,kwargs))
        except (OSError, EOFError) as exc:
            self._stop()
            raise IllustratorError(f'Illustrator worker disconnected during {operation}') from exc
        return self._receive(operation)

    def create_document(self,*args):
        self._call('create_document',*args)

    def execute_jsx(self,script,*,owned_document=True):
        return self._call('execute_jsx',script,owned_document=owned_document)

    def save_document(self,path):
        return self._call('save_document',Path(path))

    def get_version(self):
        return self.version

    def __exit__(self,*exc):
        if self.channel is not None:
            try:
                self.channel.send(('disconnect',(),{}))
                self.process.join(2)
            except (OSError, EOFError):
                pass
        self._stop()
