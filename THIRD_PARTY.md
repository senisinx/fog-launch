# Third-party parts

Fog Launch's own code uses only Python's standard library. These parts come from others and keep their
own licenses:

| Part | Where it comes in | License |
| --- | --- | --- |
| [Legendary](https://github.com/legendary-gl/legendary) | Downloaded separately (button in the settings or `get_legendary.py`), not part of Fog Launch | GPL-3.0 |
| [Python](https://www.python.org/) | Packed into `FogLaunch.exe` | Python Software Foundation License |
| [Tcl/Tk](https://www.tcl-lang.org/) | Packed into `FogLaunch.exe` for the window | Tcl/Tk license (BSD-style) |
| [PyInstaller](https://pyinstaller.org/) | Its bootloader and run-time hooks start `FogLaunch.exe` | GPL-2.0 with an exception that allows packed programs under any license; the hooks Apache-2.0 |
| [OpenSSL](https://www.openssl.org/) | Packed into `FogLaunch.exe` with Python | Apache-2.0 |
| [libffi](https://github.com/libffi/libffi) | Packed into `FogLaunch.exe` with Python | MIT |
| [bzip2](https://sourceware.org/bzip2/) | Packed into `FogLaunch.exe` with Python | bzip2 license (BSD-style) |
| [zlib](https://zlib.net/) | Packed into `FogLaunch.exe` with Python and in the bootloader | zlib license |
| [XZ Utils (liblzma)](https://tukaani.org/xz/) | Packed into `FogLaunch.exe` with Python | Public domain |
| [libmpdec](https://www.bytereef.org/mpdecimal/) | Packed into `FogLaunch.exe` with Python | BSD-2-Clause |
| [LibTomMath](https://www.libtom.net/LibTomMath/) | Packed into `FogLaunch.exe` with Tcl | Unlicense (public domain) |
| Microsoft C runtime | Packed into `FogLaunch.exe` with Python | Microsoft's terms for distributable code |

The full license texts are inside `FogLaunch.exe`: Settings, "Licenses…". `build_exe.py` puts them there and fails when
one is missing. The texts Python for Windows does not bring are kept in `licenses/`; where each is from is written in
`build_exe.py`.

Fog Launch talks to Legendary only by starting it as a separate program.
