"""The icon that opens filing.io, made by the installer with the app's own Python:

    macOS    ~/Applications/filing.io.app (Launchpad, Spotlight; it can be dragged to the Dock)
    Windows  filing.io in the Start menu and on the desktop
    Linux    filing.io in the applications menu (~/.local/share/applications)

Each one only starts launch.py in the background and returns, so opening it again while filing.io runs opens the
browser again.

    python packaging/shortcuts.py            make them
    python packaging/shortcuts.py --remove   remove them
"""
from __future__ import annotations

import os
import plistlib
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent.parent          # the app's code: <home>/app
HOME = APP.parent                                      # ~/.filing-io
ICON = APP / "packaging" / "icon.png"
NAME = "filing.io"


def python(windowless: bool = False) -> Path:
    exe = Path(sys.executable)
    if windowless and os.name == "nt" and (exe.parent / "pythonw.exe").exists():
        return exe.parent / "pythonw.exe"                # no console window
    return exe


def launch() -> Path:
    return APP / "launch.py"


# ---------------------------------------------------------------- macOS

def mac_bundle(apps: Path = Path.home() / "Applications") -> Path:
    from PIL import Image
    app = apps / f"{NAME}.app"
    if app.exists():
        shutil.rmtree(app)
    (app / "Contents" / "MacOS").mkdir(parents=True)
    (app / "Contents" / "Resources").mkdir()
    plist = {"CFBundleName": NAME, "CFBundleDisplayName": NAME, "CFBundleIdentifier": "com.acquantlab.filing-io",
             "CFBundleExecutable": NAME, "CFBundleIconFile": "AppIcon", "CFBundlePackageType": "APPL",
             "CFBundleShortVersionString": "1.0", "CFBundleVersion": "1", "LSMinimumSystemVersion": "12.0",
             "LSUIElement": True}                       # no Dock icon of its own: the app lives in the browser
    with open(app / "Contents" / "Info.plist", "wb") as f:
        plistlib.dump(plist, f)
    exe = app / "Contents" / "MacOS" / NAME
    exe.write_text("#!/bin/sh\n# starts filing.io in the background and returns\n"
                   f"{shlex.quote(str(python()))} {shlex.quote(str(launch()))} >/dev/null 2>&1 &\n", encoding="utf-8")
    exe.chmod(0o755)
    # the macOS grid: the artwork is 824 of 1024 pixels, centred
    art = Image.open(ICON).convert("RGBA").resize((824, 824), Image.LANCZOS)
    canvas = Image.new("RGBA", (1024, 1024))
    canvas.paste(art, (100, 100), art)
    # named without a dot: macOS reads "filing.io" as a file "filing" of type "io", finds no icon and shows the
    # blank one
    canvas.save(app / "Contents" / "Resources" / "AppIcon.icns")
    return app


# ---------------------------------------------------------------- Linux

def _desktop_arg(s: str) -> str:
    """One argument of a desktop entry's Exec line (Desktop Entry Specification, "The Exec key")."""
    return '"' + "".join("\\" + c if c in '"`$\\' else c for c in s) + '"'


def linux_entry(apps: Path = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "applications") -> Path:
    apps.mkdir(parents=True, exist_ok=True)
    entry = apps / "filing-io.desktop"
    entry.write_text("[Desktop Entry]\nType=Application\nName=filing.io\n"
                     "Comment=Read SEC filings figure by figure, with the page of every figure\n"
                     f"Exec={_desktop_arg(str(python()))} {_desktop_arg(str(launch()))}\n"
                     f"Icon={ICON}\nTerminal=false\nCategories=Office;Finance;\nStartupNotify=false\n", encoding="utf-8")
    entry.chmod(0o755)
    if shutil.which("update-desktop-database"):
        subprocess.run(["update-desktop-database", str(apps)], capture_output=True)
    return entry


# ---------------------------------------------------------------- Windows

PS_SHORTCUTS = r"""
$ErrorActionPreference = 'Stop'
$shell = New-Object -ComObject WScript.Shell
foreach ($dir in @([Environment]::GetFolderPath('Programs'), [Environment]::GetFolderPath('Desktop'))) {
  $path = Join-Path $dir 'filing.io.lnk'
  if ($env:FIO_REMOVE) { Remove-Item -LiteralPath $path -ErrorAction SilentlyContinue; continue }
  $s = $shell.CreateShortcut($path)
  $s.TargetPath = $env:FIO_TARGET
  $s.Arguments = '"' + $env:FIO_SCRIPT + '"'
  $s.WorkingDirectory = $env:FIO_DIR
  $s.IconLocation = $env:FIO_ICON
  $s.Description = 'filing.io: SEC filings, read and cited'
  $s.Save()
  Write-Output $path
}
"""


def windows_shortcuts(remove: bool = False) -> list[str]:
    ico = HOME / "filing.io.ico"
    if not remove:
        from PIL import Image
        Image.open(ICON).convert("RGBA").save(ico, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    # the paths go through the environment, never into the script's text
    env = {**os.environ, "FIO_TARGET": str(python(windowless=True)), "FIO_SCRIPT": str(launch()), "FIO_DIR": str(HOME),
           "FIO_ICON": str(ico), "FIO_REMOVE": "1" if remove else ""}
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", PS_SHORTCUTS],
                       env=env, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit("could not make the shortcuts: " + (r.stderr or r.stdout).strip()[-500:])
    return [line for line in r.stdout.splitlines() if line.strip()]


def main() -> None:
    remove = "--remove" in sys.argv
    if sys.platform == "darwin":
        app = Path.home() / "Applications" / f"{NAME}.app"
        if remove:
            shutil.rmtree(app, ignore_errors=True)
        else:
            print(mac_bundle())
    elif os.name == "nt":
        print("\n".join(windows_shortcuts(remove)))
    else:
        entry = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "applications" / "filing-io.desktop"
        if remove:
            entry.unlink(missing_ok=True)
        else:
            print(linux_entry())


if __name__ == "__main__":
    main()
