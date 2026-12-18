"""Builds ZEHEN for the Microsoft Store: one MSIX package with Python and every library inside, which the Store signs.
The GitHub installer (installer/zehen_setup.py) is untouched by this; the Store copy updates through the Store
(ZEHEN never updates itself when it runs packaged).

Run:  python store/build_store.py            -> build/store/ZEHEN-<version>.msix
      python store/build_store.py --reuse    (skip the freeze, repack the last one)
Needs PyInstaller and the Windows SDK (makeappx.exe). Identity values come from store/identity.json, copied from
Partner Center > ZEHEN > Product identity once the name is reserved; until then a test identity is used."""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "build" / "store"
LAYOUT = OUT / "layout"
sys.path.insert(0, str(ROOT / "tools"))
from make_icon import buddy  # noqa: E402  (the furry buddy, painted by ZEHEN's own renderer)

version = re.search(r'^VERSION = "(\d+\.\d+\.\d+)"', (ROOT / "zehen.py").read_text(encoding="utf-8"), re.M).group(1)
ident_file = Path(__file__).with_name("identity.json")
ident = json.loads(ident_file.read_text()) if ident_file.exists() else \
    {"Name": "ZEHEN.Test", "Publisher": "CN=ZEHEN-Test", "PublisherDisplayName": "ZEHEN"}

if "--reuse" not in sys.argv:  # freeze zehen.py with every library it can use, offline brain included
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--onedir", "--windowed", "--noupx",
                    "--name", "ZEHEN", "--icon", str(ROOT / "zehen.ico"),
                    *[x for f in ("hand_landmarker.task", "zehen.ico", "requirements.txt")
                      for x in ("--add-data", f"{ROOT / f};.")],
                    *[x for m in ("mediapipe", "kokoro_onnx", "espeakng_loader", "vosk", "livekit", "faster_whisper",
                                  "uiautomation", "llama_cpp") for x in ("--collect-all", m)],
                    "--collect-submodules", "winrt", "--exclude-module", "torch",
                    "--distpath", str(OUT / "dist"), "--workpath", str(OUT / "work"), "--specpath", str(OUT),
                    str(ROOT / "zehen.py")], check=True)

shutil.rmtree(LAYOUT, ignore_errors=True)
shutil.copytree(OUT / "dist" / "ZEHEN", LAYOUT)
(LAYOUT / "Assets").mkdir()
art = buddy()
for name, size in (("Square44x44Logo", 44), ("Square150x150Logo", 150), ("StoreLogo", 50)):
    art.resize((size, size)).save(LAYOUT / "Assets" / f"{name}.png")
    art.resize((size * 2, size * 2)).save(LAYOUT / "Assets" / f"{name}.scale-200.png")
art.resize((44, 44)).save(LAYOUT / "Assets" / "Square44x44Logo.targetsize-44_altform-unplated.png")  # taskbar, no plate

(LAYOUT / "AppxManifest.xml").write_text(f"""<?xml version="1.0" encoding="utf-8"?>
<Package xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10"
         xmlns:uap="http://schemas.microsoft.com/appx/manifest/uap/windows10"
         xmlns:rescap="http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities"
         IgnorableNamespaces="uap rescap">
  <Identity Name="{ident['Name']}" Publisher="{ident['Publisher']}" Version="{version}.0" ProcessorArchitecture="x64"/>
  <Properties>
    <DisplayName>ZEHEN</DisplayName>
    <PublisherDisplayName>{ident['PublisherDisplayName']}</PublisherDisplayName>
    <Logo>Assets\\StoreLogo.png</Logo>
  </Properties>
  <Dependencies>
    <TargetDeviceFamily Name="Windows.Desktop" MinVersion="10.0.19041.0" MaxVersionTested="10.0.26100.0"/>
  </Dependencies>
  <Resources>
    <Resource Language="en-us"/>
  </Resources>
  <Applications>
    <Application Id="ZEHEN" Executable="ZEHEN.exe" EntryPoint="Windows.FullTrustApplication">
      <uap:VisualElements DisplayName="ZEHEN" Description="Free AI voice agent for Windows: say Hey Zehen."
                          BackgroundColor="transparent" Square150x150Logo="Assets\\Square150x150Logo.png"
                          Square44x44Logo="Assets\\Square44x44Logo.png"/>
    </Application>
  </Applications>
  <Capabilities>
    <rescap:Capability Name="runFullTrust"/>
    <DeviceCapability Name="microphone"/>
    <DeviceCapability Name="webcam"/>
  </Capabilities>
</Package>
""", encoding="utf-8")

kits = Path(r"C:\Program Files (x86)\Windows Kits\10\bin")
makeappx = sorted(kits.glob("10.*/x64/makeappx.exe"))[-1]
msix = OUT / f"ZEHEN-{version}.msix"
subprocess.run([str(makeappx), "pack", "/o", "/d", str(LAYOUT), "/p", str(msix)], check=True, stdout=subprocess.DEVNULL)
print(f"{msix}  ({msix.stat().st_size / 1e6:.0f} MB, identity {ident['Name']})")
