<img src="fog_launch/assets/icon.png" alt="" width="96" align="right">

# Fog Launch

Starts Dead by Daylight (Epic Games version) with several Epic accounts from one installation: one profile
per account, launch sequences that start several profiles one after another, graphics and input presets per
profile, and window positions for each game. For Windows 10 and 11; the window is in English or German.

Fog Launch does the Epic part through [Legendary](https://github.com/legendary-gl/legendary), the
open-source replacement for the Epic Games Launcher, which you download separately.

## Start

**With the program file (no Python needed).** Download `FogLaunch.exe` from the
[newest release](https://github.com/senisinx/Fog-Launch/releases/latest), put it in a folder of its own and
start it. Windows SmartScreen may warn because the file is not signed; check that it came from this
repository, then choose **More info → Run anyway**. Then press **Settings → Download Legendary**.

**From the source.** Install [Python 3.11 or newer](https://www.python.org/downloads/windows/) (the normal
installer includes Tk, which the window needs), download this repository, and in its folder run:

```bash
python get_legendary.py
```

```bash
python -m fog_launch
```

or double-click `fog_launch.pyw`.

Dead by Daylight has to be installed through the Epic Games Launcher and started once before.

The window is laid out like Fog Translate: the pages (Profiles, Launch sequences, Graphics, Input, Settings)
are in a sidebar at the left, with the log and **Update Fog Launch…** at its bottom; `Ctrl+1` … `Ctrl+6`
choose a page too. The status is beside the page's name, and as long as something is missing before a game
can be launched, a line at the bottom names the next step, with **Show me** leading to its page.

## Checking the program file

`FogLaunch.exe` is built on GitHub from exactly the tagged source (`.github/workflows/release.yml`), never on
someone's PC. Each release lists its SHA-256 in `SHA256SUMS.txt`, and GitHub records where the file was built.
With the [GitHub CLI](https://cli.github.com/):

```bash
gh attestation verify FogLaunch.exe --repo senisinx/Fog-Launch
```

## Taking over Better Together

If [Better Together](https://github.com/Analagentin/Better-Together-Dead-By-Daylight-Launcher) was used on
the PC, Fog Launch offers on first start to take over its profiles, paths and launch presets
(later: **Settings → Take over from Better Together…**). There are two ways:

- **Use its profile folder as it is** (recommended). Nothing is copied or changed. The profiles stay signed
  in, and both programs keep working, unless you turn on encrypted sign-ins.
- **Copy the profiles to a new folder.** The originals stay untouched. Epic may sign one copy out once the
  other is used, so stop using Better Together afterwards.

Graphics and input presets need no import: both programs store them as files next to the game's settings
(`GameUserSettings.ini-<name>`, `Input.ini-<name>`), and Fog Launch lists what is there.

## Shortcuts and the command line

**Desktop shortcut** (on the Profiles and Launch sequences pages) puts a shortcut on the desktop that launches
a profile or a sequence without opening the window. The same works from the command line:

```bash
FogLaunch.exe --sequence "Duo"
```

```bash
FogLaunch.exe --profile "Main"
```

From the source: `pythonw -m fog_launch --sequence "Duo"`. Errors are shown in a message box; the log of the
last run is `last-run.log` in Fog Launch's data folder.

## Game windows

- **Arranging.** **Launch sequences → Arrange windows…** shows your monitors as Windows has them, with one
  rectangle per entry of the sequence. Drag a rectangle to move it and a corner to resize it; edges snap to
  the monitors and to each other. The layout buttons place all windows at once (side by side, stacked, as a
  grid, one per monitor), on one monitor or spread over all, and can keep them 16:9 so the game fills its
  window. **Take from running windows** copies where the games are now. **Same size as** picks another
  window to copy from: **Place** then puts the selected window right next to it in the same size, and
  **Take over size** resizes it where it stands. The window you worked on last is picked by itself.
- **Positions.** When the game window of a profile appears, Fog Launch moves it to its place, and again a few
  times while the game starts. A single entry's numbers can also be typed in its **Edit…** dialog. This works
  best with the display mode *Window* or *Borderless window*.
- **A small game over a large one.** **Always on top** in an entry's **Edit…** dialog keeps that game above
  the other windows. Give the large game the display mode *Borderless window* and the small one *Window*
  with a position. Windows is only asked to keep the window in front; the game itself is not touched.
  Keyboard and mouse go to the game you clicked last.
- **Running and closing.** The Profiles page shows which profiles have a game open. **Close game** and
  **Close all games** ask the window to close, the same as its X button.

Windows cannot tell which window belongs to which account. Fog Launch gives each new game window to the
oldest launch still waiting for one, so a game started some other way at the same time can confuse it.

## What it does on your PC

- **Profiles.** A profile is a folder in the profile folder you choose. Legendary is started with
  `XDG_CONFIG_HOME` pointing at it and keeps that account's sign-in in `<profile>/legendary/user.json`.
  **This file works like a password.** Do not share it or put it in a synced folder.
- **Encrypted sign-ins** (optional, **Settings**). The sign-in is then stored encrypted by Windows (DPAPI),
  tied to your Windows user on this PC. It is decrypted only while Legendary runs for that profile and
  encrypted again right after, because Legendary refreshes it. A window and desktop shortcuts may run at the
  same time: the sign-in is encrypted again by the last one that used it. This protects against copying the
  folder to another PC, not against programs running under your own Windows user. Better Together cannot use
  encrypted profiles.
- **Legendary check.** Before every use, Fog Launch checks Legendary's SHA-256 against the official builds it
  knows. Another file only runs after you confirm it once.
- **Signing in.** Either Legendary's own sign-in window, or Epic's page in your browser and the code it
  shows. Fog Launch never sees your password.
- **Launching.** `legendary launch Brill` (Epic's name for the game), by default with
  `--skip-version-check`, because the profiles share one installation record.
- **Presets.** A preset is a full copy of `GameUserSettings.ini` or `Input.ini`. In a launch sequence it is
  copied over the game's file and set read-only until the game has read it; the file from before is kept in
  Fog Launch's `backups` folder (the last ten). If a sequence is cut short (the PC is switched off, the
  program is ended), the next start makes the file writable again; a file you set read-only yourself is left
  alone. The editors only change keys that already exist in the file and leave every other line as it was.
- **Windows.** Game windows are found, moved and closed with Windows' ordinary window functions. Fog Launch
  opens no handle to the game's process.
- **Own files.** Settings, backups and the log are in `%APPDATA%\FogLaunch`. A settings file that cannot be
  read is kept as `config.json.broken` instead of being overwritten. Only one window opens at a time, because
  two would overwrite each other's settings; shortcuts still run beside it.
- **Closing.** Closing the window while a sequence runs asks first, then stops the sequence and gives the
  game's settings file back writable. Games that are already running stay open.
- **Network.** Fog Launch goes online only when you press **Update Fog Launch…** or **Download Legendary**.
  Otherwise Legendary talks to Epic, and the sign-in by code opens a page in your browser.

It does not touch the game's files (apart from the settings files above), memory or anti-cheat. Whether running several accounts at once is
acceptable is between you, Epic and Behaviour.

## Updating

**Update Fog Launch…** in the sidebar asks GitHub for the newest
[release](https://github.com/senisinx/Fog-Launch/releases), shows its notes and installs it after asking:

- `FogLaunch.exe` is replaced by the release's file once its SHA-256 matches `SHA256SUMS.txt`;
- a copy made with `git clone` moves forward to the release's tag;
- a copy from a ZIP download gets the release's `FogLaunch-source.zip` once its SHA-256 matches
  `SHA256SUMS.txt`, and only the files inside it are replaced.

Downloads show their progress in the status beside the page's name, stop when you press **Cancel**, and are tried again twice
after a dropped connection. Files are only taken from the releases of this repository, and a download is never redirected to an address
without HTTPS. Work on `main` that is not released yet is never installed. Profiles, settings and a `legendary.exe` next to
the program are not touched. Nothing is checked or downloaded in the background.

## Publishing a release

1. Raise `__version__` in `fog_launch/__init__.py` and merge that into `main`.
2. On GitHub: **Releases → Draft a new release**, tag `v` plus that version (for example `v0.3.0`), target
   `main`, **Publish release**.
3. The workflow *Release* runs the tests, builds `FogLaunch.exe` and `FogLaunch-source.zip` and attaches both
   with `SHA256SUMS.txt`. It stops if the tag does not match the version in the code. Until it is done (a few
   minutes), **Update Fog Launch…** answers that the new version is still being built.

## Layout

| File | Purpose |
| --- | --- |
| `fog_launch/core.py` | Profiles, presets, sequences, encrypted sign-ins, the Legendary check, taking over Better Together |
| `fog_launch/runner.py` | Runs Legendary and works through a launch sequence |
| `fog_launch/windows.py` | Finds, moves and closes game windows; lists the monitors |
| `fog_launch/arrange.py` | Layouts, snapping and the screen-to-picture mapping for arranging windows |
| `fog_launch/gui_arrange.py` | The window "Arrange windows" |
| `fog_launch/ini.py` | Reads and changes the game's settings files |
| `fog_launch/gui.py` | The window |
| `fog_launch/cli.py` | Command line, runs without window, desktop shortcuts |
| `fog_launch/i18n.py` | German texts; the English text is the key |
| `fog_launch/store.py` | Fog Launch's own settings file and the DPAPI encryption |
| `fog_launch/update.py` | Updates and the Legendary download: the only code that goes online |
| `get_legendary.py` | Downloads Legendary from the command line |
| `build_exe.py` | Builds `FogLaunch.exe` with the license texts of everything packed into it |

## Tests

```bash
python -m unittest discover -s tests -t .
```

They run on GitHub for every pull request, on Windows and Linux. The tests use a stand-in for Legendary
(`tests/fake_legendary.py`) and for the window functions, so they need neither an Epic account nor the game. A new or changed English text needs its German version in `fog_launch/i18n.py`; a test names
the missing ones.

## License

Free to use and to pass on unchanged; changes only with permission. See [LICENSE](LICENSE) and
[THIRD_PARTY.md](THIRD_PARTY.md). The full license texts of the packed parts are in the program: Settings, "Licenses…".
