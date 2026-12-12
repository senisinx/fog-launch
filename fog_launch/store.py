"""Where Fog Launch keeps its own files, and how it writes them."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
from copy import deepcopy
from pathlib import Path
from typing import Any

APP_NAME = "Fog Launch"

DEFAULTS: dict[str, Any] = {
    "version": 1,
    "language": "auto",
    "library": None,
    "active": None,
    "game_dir": None,
    "settings_ini": None,
    "input_ini": None,
    "legendary": None,
    "launch_args": "",
    "skip_version_check": True,
    "encrypt_signins": False,
    "trusted_legendary": [],
    "sequences": {},
}

SYSTEM32_ONLY = 0x00000800  # LOAD_LIBRARY_SEARCH_SYSTEM32: never a DLL from the program's or the current folder


class FogError(Exception):
    """A problem the user can do something about.

    Holds the English text with `{placeholders}` and their values apart, so
    the window can show the same message in another language.
    """

    def __init__(self, template: str, **values: Any):
        self.template = template
        self.values = values
        super().__init__(template.format(**values) if values else template)


class Cancelled(Exception):
    """The user pressed Cancel while a job was running."""


class Cipher:
    """Encrypts the Epic sign-ins. This one is for systems without DPAPI."""

    available = False

    def protect(self, data: bytes) -> bytes:
        raise FogError("Encrypting the sign-ins is only possible on Windows.")

    def unprotect(self, data: bytes) -> bytes:
        raise FogError("Encrypting the sign-ins is only possible on Windows.")


class DpapiCipher(Cipher):
    """Windows' own encryption, tied to the signed-in Windows user (DPAPI).

    Only the same Windows user on the same PC can decrypt the data, and no
    password has to be stored for it.
    """

    available = True
    ENTROPY = b"Fog Launch sign-in"

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes

        class Blob(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

        self.ctypes = ctypes
        self.Blob = Blob
        self.crypt32 = ctypes.WinDLL("crypt32", use_last_error=True, winmode=SYSTEM32_ONLY)
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True, winmode=SYSTEM32_ONLY)
        self.kernel32.LocalFree.argtypes = [ctypes.c_void_p]

    def _blob(self, data: bytes) -> Any:
        buffer = self.ctypes.create_string_buffer(data, len(data))
        return self.Blob(len(data), self.ctypes.cast(buffer, self.ctypes.POINTER(self.ctypes.c_char))), buffer

    def _run(self, function: Any, data: bytes) -> bytes:
        source, _keep = self._blob(data)
        entropy, _keep_entropy = self._blob(self.ENTROPY)
        result = self.Blob()
        ui_forbidden = 0x1
        if not function(self.ctypes.byref(source), None, self.ctypes.byref(entropy), None, None, ui_forbidden,
                        self.ctypes.byref(result)):
            raise FogError("Windows could not encrypt or decrypt a sign-in (error {code}).",
                           code=self.ctypes.get_last_error())
        try:
            return self.ctypes.string_at(result.pbData, result.cbData)
        finally:
            self.kernel32.LocalFree(result.pbData)

    def protect(self, data: bytes) -> bytes:
        return self._run(self.crypt32.CryptProtectData, data)

    def unprotect(self, data: bytes) -> bytes:
        return self._run(self.crypt32.CryptUnprotectData, data)


def default_cipher() -> Cipher:
    if os.name == "nt":
        try:
            return DpapiCipher()
        except (OSError, AttributeError):
            pass
    return Cipher()


def data_dir() -> Path:
    """Folder for the configuration, backups and an optional Legendary copy."""
    override = os.environ.get("FOG_LAUNCH_HOME")
    if override:
        return Path(override).expanduser()
    if os.name == "nt":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / "FogLaunch"
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "fog-launch"


class FileLock:
    """A lock other Fog Launch processes see, held for as long as its file stays open.

    Windows and Linux drop it by themselves when the process ends, also after
    a crash, so a lock never has to be cleaned up by hand.
    """

    def __init__(self, path: Path, keep: bool = False):
        self.path = Path(path)
        self.keep = keep  # leave the file behind when released (a lock several processes wait for)
        self._file: Any = None

    @property
    def held(self) -> bool:
        return self._file is not None

    def acquire(self) -> bool:
        """Take the lock if no other process (and no other FileLock here) holds it."""
        if self._file is not None:
            return True
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            file = open(self.path, "a+b")
        except OSError:
            return False
        try:
            if os.name == "nt":
                import msvcrt

                file.seek(0)
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            file.close()
            return False
        self._file = file
        return True

    def release(self) -> None:
        file, self._file = self._file, None
        if file is None:
            return
        try:
            file.close()  # closing is what gives the lock back
        except OSError:
            pass
        if self.keep:
            return
        try:
            self.path.unlink()
        except OSError:
            pass  # another process took it in between: it is theirs now

    def __enter__(self) -> "FileLock":
        """Wait for the lock for a few seconds; go on without it rather than hang."""
        end = time.monotonic() + 5
        while not self.acquire() and time.monotonic() < end:
            time.sleep(0.02)
        return self

    def __exit__(self, *_error: object) -> None:
        self.release()


def write_bytes_atomic(path: Path, data: bytes) -> None:
    """Replace a file in one step, so a crash never leaves half a file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp_name, path)
    except BaseException:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def write_json(path: Path, data: Any) -> None:
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    write_bytes_atomic(path, text.encode("utf-8"))


def read_json(path: Path) -> Any:
    """Return the parsed file, or None when it is missing or unreadable."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


class Config:
    """The settings file. Unknown keys are kept, missing ones get defaults."""

    def __init__(self, directory: Path | None = None):
        self.dir = Path(directory) if directory else data_dir()
        self.path = self.dir / "config.json"
        loaded = read_json(self.path)
        self.data: dict[str, Any] = deepcopy(DEFAULTS)
        self.unreadable: Path | None = None  # where a settings file that could not be read was put aside
        if isinstance(loaded, dict):
            self.data.update(loaded)
        elif self.path.is_file():
            # Starting from defaults would overwrite it at the next save: keep what is there.
            aside = self.path.with_name(self.path.name + ".broken")
            try:
                shutil.copyfile(self.path, aside)
                self.unreadable = aside
            except OSError:
                self.unreadable = self.path
        self._tidy()

    def _tidy(self) -> None:
        """Bring hand-edited or damaged values back to the shape the program expects."""
        data = self.data
        sequences = data.get("sequences")
        data["sequences"] = {
            str(name): {**sequence, "entries": [
                entry for entry in (sequence.get("entries") if isinstance(sequence.get("entries"), list) else [])
                if isinstance(entry, dict) and isinstance(entry.get("profile"), str) and entry["profile"]
            ]}
            for name, sequence in (sequences.items() if isinstance(sequences, dict) else ())
            if isinstance(sequence, dict)
        }
        trusted = data.get("trusted_legendary")
        data["trusted_legendary"] = [v for v in trusted if isinstance(v, str)] if isinstance(trusted, list) else []
        for key in ("library", "active", "game_dir", "settings_ini", "input_ini", "legendary"):
            if not isinstance(data.get(key), str) or not data[key]:
                data[key] = None
        if not isinstance(data.get("launch_args"), str):
            data["launch_args"] = ""

    def get(self, key: str) -> Any:
        return self.data.get(key)

    def set(self, key: str, value: Any) -> None:
        self.data[key] = value
        self.save()

    def save(self) -> None:
        write_json(self.path, self.data)
