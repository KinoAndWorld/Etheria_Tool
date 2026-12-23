"""Build with the project venv. Only ship named app assets and runtime packages."""
import argparse
from hashlib import file_digest
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from etheria_tool import __version__

BUILD = ROOT / ".build"
BASE = Path(sys.base_prefix)
SITE = Path(sys.prefix) / "Lib/site-packages"
PACKAGES = """_yaml certifi charset_normalizer colorama colorlog cv2 flatbuffers google
idna maa MaaAgentBinary numpy numpy.libs omegaconf onnxruntime packaging PIL pyclipper
PySide6 pywin32_system32 rapidocr requests shapely shapely.libs shiboken6 strenum tqdm
urllib3 win32 win32com win32comext yaml pythoncom.py six.py pywin32.pth""".split()


def copy(src, dst):
    if src.is_file():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    else:
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns(
            "__pycache__", "*.pyc", "*.pyo", "*.log", "tests", "test", "demos", "examples",
            "direct_url.json", "*.pdb", "*.mp4", "*.sqlite3", ".git"))


def runtime(dest):
    if sys.version_info[:2] != (3, 11) or sys.maxsize < 2**32 or sys.prefix == sys.base_prefix:
        raise SystemExit("Use the project's Python 3.11 x64 venv.")
    for name in ["python.exe","pythonw.exe","python3.dll","python311.dll","LICENSE.txt","DLLs"]:
        copy(BASE / name, dest / name)
    for item in (BASE / "Lib").iterdir():
        if item.name not in ("site-packages","__pycache__","test","idlelib","tkinter","turtledemo","ensurepip","venv","lib2to3"):
            copy(item, dest / "Lib" / item.name)
    for dll in (SITE / "PySide6").glob("*140*.dll"):
        copy(dll, dest / dll.name)
    for name in PACKAGES:
        copy(SITE / name, dest / "Lib/site-packages" / name)
    for item in SITE.glob("*.dist-info"):
        if not item.name.lower().startswith(("pip-", "setuptools-")):
            copy(item, dest / "Lib/site-packages" / item.name)
    (dest / "python311._pth").write_text(
        ".\nLib\nDLLs\nLib/site-packages\nLib/site-packages/win32\nLib/site-packages/win32/lib\nLib/site-packages/pywin32_system32\n..\n",
        encoding="ascii")
    for file in (dest/"Lib/site-packages/pywin32_system32").glob("*.dll"):
        copy(file, dest/file.name)
    if len(list((dest/"Lib/site-packages/rapidocr/models").glob("*.onnx"))) < 3:
        raise RuntimeError("Missing offline OCR models")


def stage(dest):
    if not (dest / "runtime").exists():
        runtime(dest / "runtime")
    for pattern in ("etheria_tool/*.py", "etheria_tool/*.npz", "etheria_tool/desktop.qss",
                    "etheria_tool/automation/*.py","etheria_tool/automation/story_assets/image/*.png",
                    "battle_data.py","battle_sim.py","fixtures/roster-2026-11-19.md","requirements-desktop.txt","launcher/assistant.ico",
                    "p0/__init__.py","p0/engine.py","p1/__init__.py","p1/engine.py","p2/__init__.py",
                    "p2/models.py","p2/ensemble.py","p7/__init__.py","p7/engine.py","p7/report.py"):
        for file in ROOT.glob(pattern):
            copy(file, dest/file.relative_to(ROOT))
    subprocess.run([str(Path(os.environ["WINDIR"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"),
                    "/nologo","/codepage:65001","/define:BUNDLED","/target:winexe","/optimize+",
                    "/platform:x64",f"/win32icon:{ROOT / 'launcher' / 'assistant.ico'}",f"/out:{dest/'伊瑟助手.exe'}",
                    str(ROOT/"launcher/Launcher.cs")],cwd=ROOT,check=True)


def smoke(dest):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONNOUSERSITE="1",
               PATH=os.environ["WINDIR"] + r"\System32;" + os.environ["WINDIR"])
    code = (ROOT / "launcher/smoke.py").read_text(encoding="utf8")
    subprocess.run([str(dest/"runtime/python.exe"),"-B","-X","utf8","-c",code],
                   cwd=dest,env=env,check=True,timeout=100)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage-only",action="store_true")
    parser.add_argument("--check",type=Path)
    parser.add_argument("--compiler",type=Path,default=BUILD/"inno/ISCC.exe")
    args = parser.parse_args()
    if args.check:
        smoke(args.check.resolve())
    else:
        BUILD.mkdir(exist_ok=True)
        dest = Path(tempfile.mkdtemp(prefix="release-", dir=BUILD))
        print(dest,flush=True)
        stage(dest)
        smoke(dest)
        if not args.stage_only:
            subprocess.run([str(args.compiler),"/Q",f"/DSourceRoot={dest}",f"/DVersion={__version__}",
                            str(ROOT/"launcher/setup.iss")],cwd=ROOT,check=True)
            exe = ROOT / "dist" / f"EtheriaAssistant-{__version__}-win64-Setup.exe"
            with exe.open("rb") as f:
                digest = file_digest(f, "sha256").hexdigest()
            (exe.parent/"SHA256SUMS.txt").write_text(f"{digest}  {exe.name}\n", encoding="ascii")
            guide = (ROOT/"launcher/使用与反馈.md").read_text(encoding="utf8")
            (exe.parent/"使用与反馈.md").write_text(guide.replace("@VERSION@", __version__), encoding="utf8")
            print(exe)
