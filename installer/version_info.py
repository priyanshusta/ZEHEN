"""Writes ZEHEN-Setup.exe's Windows file details (Properties > Details: publisher, product, version) from zehen.py's
VERSION, for PyInstaller's --version-file. Run: python installer/version_info.py build/version_info.txt"""
import re
import sys
from pathlib import Path

src = (Path(__file__).resolve().parent.parent / "zehen.py").read_text(encoding="utf-8")
v = re.search(r'^VERSION = "(\d+)\.(\d+)\.(\d+)"', src, re.M).groups()
n, dotted = tuple(map(int, v)) + (0,), ".".join(v)
details = {
    "CompanyName": "ZEHEN (open source)",  # the same publisher as its entry in Installed apps
    "FileDescription": "ZEHEN Setup",
    "FileVersion": dotted,
    "InternalName": "ZEHEN-Setup",
    "LegalCopyright": "Copyright (C) 2026 priyanshusta. AGPL-3.0, github.com/priyanshusta/ZEHEN",
    "OriginalFilename": "ZEHEN-Setup.exe",
    "ProductName": "ZEHEN",
    "ProductVersion": dotted,
}
Path(sys.argv[1]).write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={n}, prodvers={n}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable("040904B0", [{", ".join(f"StringStruct({k!r}, {s!r})" for k, s in details.items())}])]),
    VarFileInfo([VarStruct("Translation", [1033, 1200])]),
  ],
)
""", encoding="utf-8")
