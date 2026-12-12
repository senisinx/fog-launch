"""The window: unsaved preset edits, and that it opens at all.

Skipped where Python has no Tk; the smoke test also needs a display (CI runs
it under xvfb on Linux and directly on Windows).
"""

import itertools
import os
import stat
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

from fog_launch import ini
from fog_launch.i18n import set_language
from fog_launch.store import Cancelled, FileLock, FogError

from .test_fog_launch import Sandbox

REAL_SLEEP = time.sleep  # Sandbox turns the waits of a launch off; one test here needs them

try:
    import tkinter as tk

    from fog_launch import gui
except ImportError:  # Python built without Tk
    gui = None


@unittest.skipIf(gui is None, "needs tkinter")
class UnsavedEditTests(unittest.TestCase):
    def tab(self, edited="changed", shown="loaded", text="file text", choice="High"):
        loads = []
        value = [choice]
        tab = SimpleNamespace(
            live="Current game settings",
            text=text,
            shown=shown,
            edited=lambda: edited,
            manager=SimpleNamespace(presets=lambda kind: ["High", "Low"]),
            chooser=SimpleNamespace(configure=lambda **_: None),
            choice=SimpleNamespace(get=lambda: value[0], set=lambda new: value.__setitem__(0, new)),
            load=lambda quiet=False: loads.append(quiet),
            kind="graphics",
        )
        tab.dirty = lambda: gui.PresetTab.dirty(tab)
        return tab, loads, value

    def test_unsaved_edits_survive_a_refresh(self):
        tab, loads, _ = self.tab()
        gui.PresetTab.refresh(tab)
        self.assertEqual(loads, [])

    def test_an_unchanged_preset_is_read_again(self):
        tab, loads, _ = self.tab(edited="same", shown="same")
        gui.PresetTab.refresh(tab)
        self.assertEqual(loads, [True])

    def test_a_deleted_preset_is_left_even_with_edits(self):
        tab, loads, value = self.tab(choice="Gone")
        gui.PresetTab.refresh(tab)
        self.assertEqual(value[0], tab.live)
        self.assertEqual(loads, [True])

    def test_nothing_loaded_is_never_dirty(self):
        tab, _, _ = self.tab(text="")
        self.assertFalse(gui.PresetTab.dirty(tab))


@unittest.skipIf(gui is None, "needs tkinter")
class WindowSmokeTest(unittest.TestCase):
    def test_the_window_opens_and_closes(self):
        try:
            probe = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"no display: {error}")
        probe.destroy()
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"FOG_LAUNCH_HOME": home}), \
                mock.patch.object(gui, "better_together_dir", return_value=None):
            app = gui.App(gui.Manager())
            try:
                app.update()
                self.assertEqual(len(app.tabs), 5)
                app.refresh()
                app.update()
            finally:
                app.close()


@unittest.skipIf(gui is None, "needs tkinter")
class WindowTests(Sandbox):
    """The real window on the sandbox's folders, with every question answered by the test."""

    def setUp(self):
        super().setUp()
        try:
            probe = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"no display: {error}")
        probe.destroy()
        self.boxes = []
        for name in ("showerror", "showinfo", "showwarning"):
            patch = mock.patch.object(gui.messagebox, name, lambda *args, **_: self.boxes.append(args[1]))
            patch.start()
            self.addCleanup(patch.stop)
        self.answer = True
        self.asked = []
        patch = mock.patch.object(gui, "confirm", lambda question, *_, **__: self.asked.append(question) or self.answer)
        patch.start()
        self.addCleanup(patch.stop)
        self.manager.config.data["language"] = "en"
        self.addCleanup(set_language, "en")
        self.app = gui.App(self.manager)
        self.gone = []
        destroy = self.app.destroy
        self.app.destroy = lambda: (self.gone.append(True), destroy())
        self.addCleanup(lambda: self.gone or destroy())
        self.app.update()

    def pump(self, done, seconds=10):
        end = time.monotonic() + seconds
        while not done():
            self.assertLess(time.monotonic(), end, "the window did not get there in time")
            if not self.gone:
                self.app.update()
            REAL_SLEEP(0.01)

    def lines(self):
        return self.app.log.get("1.0", "end-1c").splitlines()

    def test_the_log_keeps_only_the_newest_lines(self):
        for number in range(gui.LOG_LINES * 2 + 500):
            self.app.events.put(("log", f"line {number}\n"))
        self.pump(self.app.events.empty)
        self.app.update()
        lines = self.lines()
        self.assertEqual(len(lines), gui.LOG_LINES)
        self.assertEqual(lines[-1], f"line {gui.LOG_LINES * 2 + 499}")
        self.assertEqual(lines[0], f"line {gui.LOG_LINES + 500}")
        self.app.write_log("one more\n")
        self.assertEqual((len(self.lines()), self.lines()[-1]), (gui.LOG_LINES, "one more"))

    def test_log_lines_come_before_the_end_of_their_job(self):
        self.app.events.put(("log", "first\n"))
        self.app.events.put(("fail", "it failed"))
        self.app.events.put(("log", "after\n"))
        self.pump(self.app.events.empty)
        self.assertEqual(self.lines(), ["first", "it failed", "after"])
        self.assertEqual(self.boxes, ["it failed"])
        self.assertEqual(str(self.app.status_label.cget("style")), "Bad.Pill.TLabel")
        self.app.say("fine again")
        self.assertEqual(str(self.app.status_label.cget("style")), "Good.Pill.TLabel")
        self.assertEqual(str(self.app.status_dot.cget("style")), "Good.Dot.TLabel")

    def test_the_round_surfaces_are_drawn_smoothly_and_large_enough(self):
        rows = gui.dots(14, 14, "#000000", [("box", 0, 0, 14, 14, 6, "#ffffff")])
        self.assertEqual((rows[7][7], rows[0][7]), ("#ffffff", "#ffffff"))
        self.assertNotIn(rows[0][0], ("#ffffff", rows[1][1]), "the corner fades out instead of ending in a step")
        self.assertEqual(rows[0][0], rows[13][13])
        # ttk copies a stretched picture's middle piece by piece; from a tiny picture that freezes Tk on Windows
        for key in ("button", "accent focus", "field", "call"):
            picture = self.app.fog_pictures[key]
            self.assertEqual((picture.width(), picture.height()), gui.BOX)
        self.assertGreaterEqual(min(gui.BOX) - 2 * gui.RADIUS, 16)
        style = gui.ttk.Style(self.app)
        self.assertIn("Fog.button", str(style.layout("TButton")))
        self.assertIn("Fog.switch", str(style.layout("TCheckbutton")))
        self.assertNotIn("field", str(style.layout("Treeview")), "lists have no frame")

    def test_the_sidebar_shows_one_page_at_a_time(self):
        app = self.app
        self.assertEqual([entry.label.cget("text") for entry in app.nav],
                         ["Profiles", "Launch sequences", "Graphics", "Input", "Settings", "Log"])
        self.assertEqual((app.page, app.page_title.cget("text")), (0, "Profiles"))
        app.nav[4].press()
        self.assertEqual((app.page, app.page_title.cget("text")), (4, "Settings"))
        self.assertEqual([entry.chosen for entry in app.nav], [False, False, False, False, True, False])
        self.assertTrue(app.bind("<Control-Key-6>"), "Ctrl+1 … Ctrl+6 choose a page too")
        app.show_page(5)
        self.assertIs(app.shown_pages[app.page], app.log_page)
        self.assertEqual(len(app.tabs), 5, "the log is a page, not one of the tabs that are refreshed")

    def test_the_hint_names_the_next_step_and_leads_there(self):
        app = self.app
        self.assertEqual(app.next_step(), ("No profiles yet. Create one, then sign it in to Epic.", 0))
        self.assertTrue(app.call.winfo_manager())
        self.manager.create_profile("one")
        app.refresh()
        self.assertEqual(app.next_step()[0], 'No profile is signed in yet. Select one and press "Sign in…".')
        self.runner.sign_in("one")
        self.manager.config.data["game_dir"] = None
        app.refresh()
        self.assertEqual(app.next_step(), ("Choose the Dead by Daylight folder in the settings first.", 4))
        app.follow_hint()
        self.assertEqual(app.page, 4)
        self.manager.set_game_dir(self.game)
        app.refresh()
        self.assertIsNone(app.next_step())
        self.assertFalse(app.call.winfo_manager(), "nothing left to do: the hint is gone")
        self.manager.config.data["legendary"] = str(self.root / "missing.exe")
        with mock.patch.object(type(self.manager), "find_legendary", side_effect=FogError("x")):
            self.assertEqual(app.next_step(), ("Legendary is missing. Download it in the settings.", 4))

    def test_an_entry_of_a_sequence_can_be_kept_on_top(self):
        self.manager.create_profile("one")
        with mock.patch.object(gui.Dialog, "wait_window"):
            dialog = gui.SequenceEntry(self.app, self.manager, self.app.tracker,
                                       {"profile": "one", "position": [10, 20, 480, 270], "on_top": True})
            self.assertTrue(dialog.on_top.get())
            self.assertEqual(dialog.collect()["on_top"], True)
            dialog.on_top.set(False)
            self.assertEqual(dialog.collect()["on_top"], False)
            dialog.destroy()
        self.manager.save_sequence("pip", [{"profile": "one", "position": [10, 20, 480, 270], "on_top": True}], 0)
        self.app.refresh()
        tab = self.app.tabs[1]
        tab.names.selection_set(0)
        tab.show_entries()
        self.assertEqual(tab.tree.item(tab.tree.get_children()[0], "values")[-1], "10,20  480×270 · on top")

    def test_updating_is_not_offered_while_a_job_runs(self):
        calls = []
        self.app.update_nav.command = lambda: calls.append(1)
        self.app.set_busy(True)
        self.app.update_nav.press()
        self.assertEqual(calls, [])
        self.app.set_busy(False)
        self.app.update_nav.press()
        self.assertEqual(calls, [1])

    def test_the_selected_row_is_the_profile_that_is_used(self):
        self.signed_in("bravo", "delta")
        self.app.refresh()
        tab = self.app.tabs[0]
        tab.tree.selection_set(tab.tree.get_children()[1])
        self.assertEqual(tab.selected(), "delta")
        self.manager.create_profile("alpha")  # a folder appears without the list being read again
        self.assertEqual(tab.selected(), "delta")
        self.app.refresh()
        self.assertEqual(tab.selected(), "delta", "the selection follows the profile, not the row number")

    def test_closing_asks_first_while_a_job_runs_and_then_lets_it_stop(self):
        stopped = []

        def job(runner):
            while not runner.cancel.is_set():
                REAL_SLEEP(0.01)
            stopped.append(True)
            raise Cancelled()

        self.app.work("job", job, legendary=False)
        self.answer = False
        self.assertFalse(self.app.close())
        self.assertFalse(self.gone or stopped)
        self.answer = True
        self.assertTrue(self.app.close())
        self.pump(lambda: self.gone)
        self.assertEqual(stopped, [True])
        self.assertFalse(self.app.worker.is_alive())

    def test_closing_during_a_sequence_gives_the_settings_file_back_writable(self):
        self.signed_in("one", "two")
        text, encoding = self.manager.read_preset("graphics", None)
        self.manager.write_preset("graphics", "low", ini.graphics_to_text(text, {"width": 1280}), encoding)
        self.manager.save_sequence("duo", [{"profile": "one", "graphics": "low"}, {"profile": "two"}], 30)
        with mock.patch("fog_launch.runner.time.sleep", REAL_SLEEP):
            self.app.work("duo", lambda runner: runner.run_sequence("duo"))
            self.pump(lambda: not self.settings.stat().st_mode & stat.S_IWRITE)
            self.assertTrue(self.app.close())
            self.pump(lambda: self.gone)
        self.assertTrue(self.settings.stat().st_mode & stat.S_IWRITE)
        self.assertFalse((self.manager.config.dir / "locked.json").exists())
        self.app.runners[-1].finish()
        self.assertEqual([call["profile"] for call in self.calls() if call["args"][0] == "launch"], ["one"])

    def test_unsaved_preset_edits_are_asked_about(self):
        text, encoding = self.manager.read_preset("graphics", None)
        self.manager.write_preset("graphics", "low", ini.graphics_to_text(text, {"width": 1280}), encoding)
        self.app.refresh()
        tab = self.app.tabs[2]
        tab.variables["width"].set("1600")
        self.assertEqual(self.app.unsaved(), ["Graphics"])
        tab.choice.set("low")
        self.answer = False
        tab.switch()
        self.assertEqual((tab.choice.get(), tab.variables["width"].get()), (tab.live, "1600"))
        self.assertFalse(self.app.close(), "closing asks too")
        self.assertFalse(self.gone)
        tab.choice.set("low")
        self.answer = True
        tab.switch()
        self.assertEqual((tab.choice.get(), tab.variables["width"].get()), ("low", "1280"))
        self.assertEqual(self.app.unsaved(), [])
        self.assertEqual(len(self.asked), 3)

    def test_an_unreadable_settings_file_is_reported(self):
        self.manager.config.unreadable = self.manager.config.path.with_name("config.json.broken")
        self.app.first_start()
        self.assertEqual(len(self.boxes), 1)
        self.assertIn("config.json.broken", self.boxes[0])


class OneWindowTests(unittest.TestCase):
    def test_a_second_window_is_refused(self):
        if gui is None:
            self.skipTest("needs tkinter")
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"FOG_LAUNCH_HOME": home}):
            first = FileLock(os.path.join(home, "window.lock"))
            self.assertTrue(first.acquire())
            shown = []
            with mock.patch.object(gui.cli, "show_error", shown.append), mock.patch.object(gui, "App") as app, \
                    mock.patch.object(gui.time, "sleep"), \
                    mock.patch.object(gui.time, "monotonic", side_effect=itertools.count(0, 2).__next__):
                gui.main()
            app.assert_not_called()
            self.assertEqual(len(shown), 1)
            first.release()
            with mock.patch.object(gui, "App") as app:
                gui.main()
            app.assert_called_once()
            self.assertFalse(os.path.exists(os.path.join(home, "window.lock")))

    def test_a_lock_is_free_again_once_it_is_released(self):
        with tempfile.TemporaryDirectory() as home:
            one, two = FileLock(os.path.join(home, "x.lock")), FileLock(os.path.join(home, "x.lock"))
            self.assertTrue(one.acquire())
            self.assertTrue(one.acquire())
            self.assertFalse(two.acquire())
            one.release()
            self.assertTrue(two.acquire())
            two.release()
            self.assertFalse(os.path.exists(os.path.join(home, "x.lock")))


if __name__ == "__main__":
    unittest.main()
