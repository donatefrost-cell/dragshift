# Third-party notices for DragShift 0.2.0

DragShift is licensed under the GNU Affero General Public License, version 3.
The installer and corresponding application source, including its build scripts,
are available on the [DragShift release page](https://github.com/donatefrost-cell/dragshift/releases/tag/v0.2.0).

The installed `licenses` directory contains the license notices from the bundled
libraries. `versions-and-source.txt` lists the versions and their upstream releases.
Download source distributions from the corresponding release pages.

| Component | License used | Corresponding source |
| --- | --- | --- |
| Qt 6.12.0 | LGPL‑3.0 | [Qt 6.12.0 source archives](https://download.qt.io/archive/qt/6.12/6.12.0/) |
| PySide6 and Shiboken6 6.12.0 | LGPL‑3.0 | [Qt for Python 6.12.0 source archive](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.0-src/) |
| PyMuPDF 2.0 and MuPDF 1.28.5 | AGPL‑3.0 | [PyMuPDF source distribution, including the MuPDF build sources](https://pypi.org/project/PyMuPDF/2.0/#files) |
| pillow-heif 1.8.1 and its HEIF libraries | BSD‑3‑Clause, LGPL and GPL | [Windows wheel license notices and corresponding source links](https://github.com/bigcat88/pillow_heif/blob/v1.8.1/LICENSES_bundled.txt) |
| PyInstaller 6.22.3 bootloader | GPL with the PyInstaller bootloader exception | [PyInstaller 6.22.3 source](https://pypi.org/project/PyInstaller/6.22.3/#files) |
| Inno Setup 6.7.4 | Inno Setup license | [Inno Setup 6.7.4 source](https://github.com/jrsoftware/issrc/tree/is-6_7_4) |

The Qt and Qt for Python libraries are dynamically loaded from the installed
`_internal` directory. You may replace those libraries with interface-compatible
builds and run the result. You may reverse-engineer the application to debug
modifications to these libraries as permitted by the LGPL.
