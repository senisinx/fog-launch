"""Builds dist/FogLaunch.exe with the license texts of everything packed into it. Used by both workflows.

    python -m pip install pyinstaller==6.11.1
    python build_exe.py

The texts of Python for Windows and PyInstaller are taken from this machine's own copies, the others from `licenses/`.
Afterwards the finished exe is opened: a file that belongs to no part in PARTS, a part without its text, or one that
THIRD_PARTY.md does not name fails the build and removes the exe. The window shows the texts under Settings, "Licenses…".
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import re
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EXE = ROOT / "dist" / "FogLaunch.exe"
TEXTS_NAME = "licenses.txt"  # its name in the exe; read by gui.license_text
RELEASE_PYTHON = (3, 12)     # what the texts in licenses/ belong to

# Kept in the repository, exactly as published: file -> (where it is from, SHA-256)
KEPT = {
    "python-3.12.10.rst": ("https://github.com/python/cpython/blob/v3.12.10/Doc/license.rst",
                           "341832873fd316a37927e79385093fbbfd40a467428480835fe435a80cadf4e5"),
    "xz-5.2.5.txt": ("https://github.com/python/cpython-source-deps/blob/xz-5.2.5/COPYING",
                     "bcb02973ef6e87ea73d331b3a80df7748407f17efdb784b61b47e0e610d3bb5c"),
    "libtommath.txt": ("https://github.com/python/cpython-source-deps/blob/tcl-core-8.6.15.0/libtommath/LICENSE",
                       "2fa64b163659f41965c9815882a8296d3d03ff546b76153e11445f9bdecf955a"),
}
WINDOWS_PYTHON = "LICENSE.txt of Python for Windows"
PYINSTALLER = "COPYING.txt of PyInstaller"
PYINSTALLER_MODULES = {"_pyi_rth_utils"}  # packed next to its run-time hooks, covered by COPYING.txt


class Missing(Exception):
    """Something in the exe has no license text."""


@dataclass(frozen=True)
class Part:
    name: str      # as in THIRD_PARTY.md
    files: str     # which files in the exe hold it (regular expression)
    text: str      # which text covers it
    marker: str    # words that only the license of this part has in that text


PARTS = (
    Part("Python", r"python\d+\.dll|base_library\.zip|PYZ.*\.pyz|struct", WINDOWS_PYTHON,
         "PYTHON SOFTWARE FOUNDATION LICENSE VERSION 2"),
    Part("Tcl/Tk", r"tcl\d+t?\.dll|tk\d+t?\.dll|tcl\d+tk\d+\.dll|(_tcl_data|_tk_data|tcl\d)([\\/].*)?|_tkinter\.pyd",
         WINDOWS_PYTHON, "Regents of the University of"),
    Part("PyInstaller", r"pyi.*", PYINSTALLER, "Bootloader Exception"),
    Part("OpenSSL", r"lib(crypto|ssl)-3.*\.dll|_ssl\.pyd|_hashlib\.pyd", WINDOWS_PYTHON,
         "https://www.apache.org/licenses/"),
    Part("libffi", r"libffi-\d+\.dll|_ctypes\.pyd", WINDOWS_PYTHON, "libffi - Copyright"),
    Part("bzip2", r"_bz2\.pyd", WINDOWS_PYTHON, "Julian R Seward"),
    Part("Microsoft C runtime", r"(vcruntime\d+(_1)?|msvcp\d+|ucrtbase|api-ms-win-.*)\.dll", WINDOWS_PYTHON,
         "Microsoft Distributable Code"),
    Part("zlib", r"zlib1\.dll|python\d+\.dll|pyiboot01_bootstrap", "python-3.12.10.rst", "Jean-loup Gailly"),
    Part("libmpdec", r"_decimal\.pyd", "python-3.12.10.rst", "Stefan Krah"),
    Part("Expat", r"pyexpat\.pyd", "python-3.12.10.rst", "Expat maintainers"),
    Part("XZ Utils (liblzma)", r"_lzma\.pyd", "xz-5.2.5.txt", "liblzma is in the public domain"),
    Part("LibTomMath", r"libtommath\.dll|tcl\d+t?\.dll", "libtommath.txt", "The LibTom license"),
    Part("Zstandard", r"_zstd\.pyd", WINDOWS_PYTHON, "Meta Platforms"),
)
NOT_IN_RELEASE = {"Expat", "Zstandard"}  # known, but Python 3.12 has no Zstandard and Fog Launch uses no XML
OWN = re.compile(r"fog_launch([\\/].*)?|" + re.escape(TEXTS_NAME), re.I)


def kept_text(name: str, folder: Path = ROOT / "licenses") -> str:
    path = folder / name
    if not path.is_file():
        raise Missing(f"licenses/{name} is missing")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != KEPT[name][1]:
        raise Missing(f"licenses/{name} is not the published text ({KEPT[name][0]})")
    return data.decode("utf-8")


def python_text(prefix: str = sys.base_prefix) -> str:
    path = Path(prefix) / "LICENSE.txt"
    if not path.is_file():
        raise Missing(f"{path} is missing")
    return path.read_text(encoding="utf-8", errors="replace")


def pyinstaller_text() -> str:
    for file in importlib.metadata.distribution("pyinstaller").files or []:
        if file.name == "COPYING.txt":
            return Path(str(file.locate())).read_text(encoding="utf-8", errors="replace")
    raise Missing("PyInstaller's COPYING.txt is missing")


def collect() -> dict[str, str]:
    """Every text by the name PARTS uses for it."""
    return {WINDOWS_PYTHON: python_text(), PYINSTALLER: pyinstaller_text(), **{name: kept_text(name) for name in KEPT}}


def compose(texts: dict[str, str]) -> str:
    """The one file that goes into the exe."""
    line = "=" * 78
    blocks = [(ROOT / "LICENSE").read_text(encoding="utf-8"), (ROOT / "THIRD_PARTY.md").read_text(encoding="utf-8")]
    for name, text in texts.items():
        covers = ", ".join(part.name for part in PARTS if part.text == name and part.marker in text)
        origin = f"\nFrom: {KEPT[name][0]}" if name in KEPT else ""
        blocks.append(f"{line}\n{covers}\n{name}{origin}\n{line}\n\n{text}")
    return "\n\n".join(block.replace("\r\n", "\n").strip("\n") for block in blocks) + "\n"


def parts_of(files: list[str]) -> set[Part]:
    """The parts these files of the exe belong to. Missing when a file belongs to none."""
    found: set[Part] = set()
    unknown = []
    for name in files:
        parts = {part for part in PARTS if re.fullmatch(part.files, name, re.I)}
        if re.fullmatch(r"\w+\.pyd", name) and name[:-4] in sys.stdlib_module_names:
            parts.add(PARTS[0])  # a module of Python itself
        if not parts and not OWN.fullmatch(name):
            unknown.append(name)
        found |= parts
    if unknown:
        raise Missing("no license is known for: " + ", ".join(sorted(unknown)))
    return found


def check(files: list[str], modules: list[str], texts: dict[str, str]) -> list[str]:
    """The names of the packed parts, in the order of PARTS. Missing when a part has no text."""
    foreign = {name.split(".")[0] for name in modules} - sys.stdlib_module_names - PYINSTALLER_MODULES - {"fog_launch"}
    if foreign:
        raise Missing("no license is known for the packages: " + ", ".join(sorted(foreign)))
    found = parts_of(files)
    without = [part.name for part in PARTS if part in found and part.marker not in texts.get(part.text, "")]
    if without:
        raise Missing("no license text for: " + ", ".join(without))
    return [part.name for part in PARTS if part in found]


def packed_in_notice(notice: str) -> list[str]:
    """The parts THIRD_PARTY.md names as packed into the exe."""
    rows = (line.split("|") for line in notice.splitlines() if line.startswith("| ") and "`FogLaunch.exe`" in line)
    return [re.sub(r"\[([^]]*)\]\([^)]*\)", r"\1", row[1]).strip() for row in rows]


def check_named(parts: list[str], notice: str) -> None:
    unnamed = [name for name in parts if name not in packed_in_notice(notice)]
    if unnamed:
        raise Missing("THIRD_PARTY.md does not name: " + ", ".join(unnamed))


def check_exe(exe: Path, texts: dict[str, str]) -> list[str]:
    from PyInstaller.archive.readers import CArchiveReader

    archive = CArchiveReader(str(exe))
    files = [name for name, entry in archive.toc.items() if entry[-1] != "o"]  # "o": options of the bootloader
    modules = [name for file in files if file.endswith(".pyz") for name in archive.open_embedded_archive(file).toc]
    if TEXTS_NAME not in files or archive.extract(TEXTS_NAME) != compose(texts).encode("utf-8"):
        raise Missing(f"{TEXTS_NAME} is not in the exe")
    return check(files, modules, texts)


def build(release: bool = True) -> list[str]:
    texts = collect()
    import PyInstaller.__main__  # after the texts: the tests run without PyInstaller

    folder = ROOT / "build"
    folder.mkdir(exist_ok=True)
    (folder / TEXTS_NAME).write_bytes(compose(texts).encode("utf-8"))
    EXE.unlink(missing_ok=True)
    PyInstaller.__main__.run([
        "--noconfirm", "--clean", "--onefile", "--windowed", "--name", "FogLaunch",
        "--icon", str(ROOT / "fog_launch" / "assets" / "icon.ico"),
        "--add-data", f"{ROOT / 'fog_launch' / 'assets'};fog_launch/assets",
        "--add-data", f"{folder / TEXTS_NAME};.",
        "--distpath", str(EXE.parent), "--workpath", str(folder / "work"), "--specpath", str(folder),
        str(ROOT / "fog_launch.pyw"),
    ])
    try:
        parts = check_exe(EXE, texts)
        if release:
            check_named(parts, (ROOT / "THIRD_PARTY.md").read_text(encoding="utf-8"))
        return parts
    except Missing:
        EXE.unlink(missing_ok=True)
        raise


def main(arguments: list[str]) -> int:
    release = sys.version_info[:2] == RELEASE_PYTHON
    if not release and "--other-python" not in arguments:
        print("The release is built with Python %d.%d, and licenses/ holds its texts. Only to try the build out: "
              "python build_exe.py --other-python" % RELEASE_PYTHON)
        return 1
    try:
        parts = build(release)
    except Missing as error:
        print(f"Not built: {error}")
        return 1
    print("Packed, each with its license text: " + ", ".join(parts))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
