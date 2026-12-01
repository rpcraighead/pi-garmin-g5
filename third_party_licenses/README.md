# G5 Desktop third-party notices and source

G5 Desktop source is MIT licensed. Standalone archives contain separately licensed components:

| Component | Upstream source |
| --- | --- |
| pygame-ce 2.5.8 (LGPL 2.1) | https://github.com/pygame-community/pygame-ce/tree/2.5.8 |
| pySerial 3.5 (BSD) | https://github.com/pyserial/pyserial/tree/v3.5 |
| PyInstaller 6.22.0 bootloader (GPL with distribution exception) | https://github.com/pyinstaller/pyinstaller/tree/v6.22.0 |
| CPython (PSF and bundled third-party licenses) | https://www.python.org/downloads/source/ |
| SDL 2, SDL_ttf, SDL_image, SDL_mixer and supporting libraries supplied by the pygame-ce wheel | https://github.com/pygame-community/pygame-ce/tree/2.5.8/buildconfig |

The corresponding source and build inputs for the Python libraries are also available from their published PyPI distributions at the pinned versions in `requirements-desktop-build.txt`. The pygame-ce build configuration lists the native library sources and versions used by its wheels. No application-specific changes were made to these libraries. The application's source and instructions let you install different compatible copies, run the Python application directly with them, or rebuild the executable on your own machine.
