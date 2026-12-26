"""The license texts in FogLaunch.exe: complete, and a missing one fails the build."""

import contextlib
import io
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import build_exe

try:
    import tkinter as tk

    from fog_launch import gui
except ImportError:  # Python built without Tk
    gui = None

ROOT = Path(__file__).resolve().parent.parent
NOTICE = (ROOT / "THIRD_PARTY.md").read_text(encoding="utf-8")
# What PyInstaller 6.11.1 packs with Python 3.12, one file per rule
FILES = ["python312.dll", "base_library.zip", "PYZ.pyz", "_socket.pyd", "tcl86t.dll", "tk86t.dll", "_tkinter.pyd",
         "_tcl_data\\init.tcl", "_tk_data\\tk.tcl", "tcl8\\8.5\\msgcat-1.6.1.tm", "pyiboot01_bootstrap",
         "pyi_rth__tkinter", "libcrypto-3.dll", "libssl-3.dll", "libffi-8.dll", "_bz2.pyd", "_lzma.pyd", "_decimal.pyd",
         "VCRUNTIME140.dll", "ucrtbase.dll", "api-ms-win-crt-heap-l1-1-0.dll", "zlib1.dll", "fog_launch",
         "fog_launch\\assets\\icon.ico", "licenses.txt"]


def texts():
    """The kept texts as they are; for the two of the build machine the words the check looks for."""
    found = {name: build_exe.kept_text(name) for name in build_exe.KEPT}
    for part in build_exe.PARTS:
        if part.text not in build_exe.KEPT:
            found[part.text] = found.get(part.text, "") + part.marker + "\n"
    return found


class LicenseTests(unittest.TestCase):
    def test_every_part_named_as_packed_has_a_text(self):
        parts = {part.name: part for part in build_exe.PARTS}
        named = build_exe.packed_in_notice(NOTICE)
        self.assertEqual(set(named), set(parts) - build_exe.NOT_IN_RELEASE)
        content = build_exe.compose(texts())
        for name in named:
            self.assertIn(parts[name].marker, content, name)

    def test_a_release_build_packs_exactly_the_named_parts(self):
        found = build_exe.check(FILES, ["fog_launch.gui", "json.decoder", "_pyi_rth_utils"], texts())
        self.assertEqual(set(found), set(build_exe.packed_in_notice(NOTICE)))
        build_exe.check_named(found, NOTICE)

    def test_a_part_without_its_text_fails(self):
        for part in build_exe.PARTS:
            if part.name in build_exe.NOT_IN_RELEASE:
                continue
            with self.subTest(part.name):
                without = texts()
                without[part.text] = without[part.text].replace(part.marker, "")
                with self.assertRaisesRegex(build_exe.Missing, re.escape(part.name)):
                    build_exe.check(FILES, [], without)

    def test_an_unknown_file_or_package_fails(self):
        with self.assertRaisesRegex(build_exe.Missing, "sqlite3.dll"):
            build_exe.check([*FILES, "sqlite3.dll"], [], texts())
        with self.assertRaisesRegex(build_exe.Missing, "requests"):
            build_exe.check(FILES, ["requests.api"], texts())

    def test_a_part_the_notice_does_not_name_fails(self):
        with self.assertRaisesRegex(build_exe.Missing, "Expat"):
            build_exe.check_named(["Python", "Expat"], NOTICE)

    def test_a_missing_or_changed_kept_text_fails(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in build_exe.KEPT:
                with self.assertRaisesRegex(build_exe.Missing, "is missing"):
                    build_exe.kept_text(name, Path(folder))
                shutil.copy(ROOT / "licenses" / name, folder)
                with open(Path(folder) / name, "ab") as file:
                    file.write(b"x")
                with self.assertRaisesRegex(build_exe.Missing, "not the published text"):
                    build_exe.kept_text(name, Path(folder))
            with self.assertRaisesRegex(build_exe.Missing, "LICENSE.txt"):
                build_exe.python_text(folder)

    def test_a_missing_text_ends_the_build_with_an_error(self):
        with mock.patch.object(build_exe, "collect", side_effect=build_exe.Missing("no text")), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(build_exe.main(["--other-python"]), 1)
        self.assertIn("no text", out.getvalue())

    @unittest.skipUnless(sys.platform == "win32", "Python for Windows only")
    def test_this_python_brings_its_own_texts(self):
        content = build_exe.python_text()
        for part in build_exe.PARTS:
            if part.text == build_exe.WINDOWS_PYTHON and part.name not in build_exe.NOT_IN_RELEASE:
                self.assertIn(part.marker, content, part.name)

    def test_both_workflows_build_the_same_way(self):
        steps = []
        for name in ("tests.yml", "release.yml"):
            content = (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")
            steps.append(re.findall(r"pip install (pyinstaller\S+)\s+python (build_exe\.py.*)", content))
        self.assertEqual(steps[0], steps[1])
        self.assertEqual(len(steps[0]), 1)


@unittest.skipIf(gui is None, "needs tkinter")
class LicenseWindowTests(unittest.TestCase):
    def test_the_packed_texts_are_shown_first(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(gui, "ASSETS", Path(folder) / "fog_launch" / "assets"):
            with self.assertRaises(gui.FogError):
                gui.license_text()
            (Path(folder) / "licenses.txt").write_text("all texts", encoding="utf-8")
            self.assertEqual(gui.license_text(), "all texts")

    def test_a_copy_from_source_shows_its_own_files(self):
        content = gui.license_text()
        self.assertIn("Terms of use", content)
        self.assertIn("Third-party parts", content)

    def test_the_window_shows_the_text(self):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"no display: {error}")
        try:
            gui.apply_style(root)
            window = gui.LicenseWindow(root, "Some text")
            root.update()
            self.assertEqual(window.text.get("1.0", "end").strip(), "Some text")
            self.assertEqual(str(window.text.cget("state")), "disabled")
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
