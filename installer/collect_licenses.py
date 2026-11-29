"""Include license texts and the versions of the bundled distributions."""

import sys
from importlib.metadata import distributions
from pathlib import Path
from shutil import copy2, copytree


NOTICE_PACKAGES = {
    "charset_normalizer", "img2pdf", "lxml", "numpy", "packaging", "pikepdf",
    "pillow", "pillow_heif", "psutil", "pyinstaller", "pymupdf", "pyside6_essentials",
    "pyside6_addons", "python_docx", "pyyaml", "reportlab", "send2trash",
    "shiboken6", "typing_extensions",
}


def collect_licenses(bundle: Path) -> None:
    installer = Path(__file__).resolve().parent
    notices = bundle / "licenses"
    copytree(installer / "licenses", notices, dirs_exist_ok=True)
    copy2(installer.parent / "LICENSE", bundle / "LICENSE.txt")
    copy2(installer / "THIRD_PARTY_NOTICES.md", notices)
    copy2(Path(sys.base_prefix) / "LICENSE.txt", notices / "Python-LICENSE.txt")

    python_version = ".".join(map(str, sys.version_info[:3]))
    source_urls = [f"Python {python_version} https://www.python.org/downloads/release/python-{python_version.replace('.', '')}/"]
    for package in sorted(distributions(), key=lambda dist: dist.name.casefold()):
        name = package.name
        if name.casefold().replace("-", "_") not in NOTICE_PACKAGES:
            continue
        source_urls.append(f"{name} {package.version} https://pypi.org/project/{name}/{package.version}/#files")
        for file in package.files or ():
            metadata_dir, *relative_path = file.parts
            if not metadata_dir.endswith(".dist-info") or not relative_path:
                continue
            if relative_path[-1] == "LicenseRef-Qt-Commercial.txt":
                continue
            if relative_path[0] != "licenses" and not file.name.lower().startswith(("license", "copying", "notice")):
                continue
            target = notices / name / Path(*relative_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            copy2(file.locate(), target)
    (notices / "versions-and-source.txt").write_text("\n".join(source_urls) + "\n", encoding="utf-8")


if __name__ == "__main__":
    collect_licenses(Path(sys.argv[1]))
