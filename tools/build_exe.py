"""把游戏打包成 Windows exe（PyInstaller，onedir + 无控制台）。

为什么是 onedir 而不是 onefile：
- 资源（assets/ 约 20MB 贴图 + 音频）放 onefile 会在每次启动时解压到临时目录，
  启动要好几秒；onedir 直接读 exe 旁边的 `_internal`，秒开。
- 玩家改 mod / 换贴图也方便。

产物：
    dist/裂界炉心/裂界炉心.exe          ← 双击即玩（不需要装 Python）
    dist/裂界炉心/_internal/            ← 运行时与资源（别删）
    dist/裂界炉心/saves/                ← 存档与局外档案（首次运行自动创建）

打包后自检（会写 selftest_report.txt，退出码 0 = 通过）：
    裂界炉心.exe --selftest
    或： tools\\build_exe.py --verify

用法：
    .\\.venv-dev\\Scripts\\python.exe tools\\build_exe.py            # 打包
    .\\.venv-dev\\Scripts\\python.exe tools\\build_exe.py --verify   # 打包 + 自检
    .\\.venv-dev\\Scripts\\python.exe tools\\build_exe.py --clean    # 只清理产物
"""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
APP_NAME = "裂界炉心"
DIST = ROOT / "dist"
BUILD = ROOT / "build"
ENTRY = ROOT / "main.py"
# 只读资源目录（打包进 _internal）
DATA_DIRS = ("assets", "data")


def clean() -> None:
    for path in (DIST / APP_NAME, BUILD / "pyinstaller"):
        if path.exists():
            shutil.rmtree(path)
            print(f"  已删除 {path.relative_to(ROOT)}")


def ensure_assets() -> None:
    """仓库里只带 assets.zip：先把 assets/ 解出来，否则打出来的包没有贴图。"""
    import zipfile

    target = ROOT / "assets"
    archive = ROOT / "assets.zip"
    if (target / "sprites").is_dir() or not archive.is_file():
        return
    with zipfile.ZipFile(archive) as bundle:
        bundle.extractall(ROOT)
    print(f"已从 {archive.name} 解出 assets/")


def build() -> Path:
    ensure_assets()
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("缺少 PyInstaller：先执行 ./.venv-dev/Scripts/python.exe -m pip install pyinstaller")
        raise SystemExit(1)

    args = [
        str(ENTRY),
        "--name", APP_NAME,
        "--noconfirm",
        "--clean",
        "--windowed",                       # 无控制台窗口
        "--onedir",
        "--paths", str(ROOT / "src"),
        "--distpath", str(DIST),
        "--workpath", str(BUILD / "pyinstaller"),
        "--specpath", str(BUILD / "pyinstaller"),
        # 只读资源：打包后落在 sys._MEIPASS（onedir 即 _internal/）
        "--add-data", f"{ROOT / 'assets'}{os.pathsep}assets",
        "--add-data", f"{ROOT / 'data'}{os.pathsep}data",
        # 这些库只有开发工具用，游戏本体不 import，显式排除能少打 30MB+
        "--exclude-module", "PIL",
        "--exclude-module", "numpy",
        "--exclude-module", "tkinter",
        "--exclude-module", "pytest",
    ]
    print("=== PyInstaller 打包 ===")
    print("  " + " ".join(args))
    result = subprocess.run([sys.executable, "-m", "PyInstaller", *args], cwd=ROOT)
    if result.returncode != 0:
        print("打包失败")
        raise SystemExit(result.returncode)
    exe = DIST / APP_NAME / f"{APP_NAME}.exe"
    if not exe.exists():
        print(f"打包流程结束但没找到 {exe}")
        raise SystemExit(1)
    size = sum(path.stat().st_size for path in (DIST / APP_NAME).rglob("*")
               if path.is_file())
    print(f"  产物：{exe.relative_to(ROOT)}（整个目录 {size / 1024 / 1024:.1f} MB）")
    return exe


def verify(exe: Path) -> int:
    """跑打包产物的无头自检，读它写出来的报告。"""
    report_file = exe.parent / "selftest_report.txt"
    if report_file.exists():
        report_file.unlink()
    print("=== 打包产物自检（无头 120 帧） ===")
    env = dict(os.environ)
    env.setdefault("SDL_VIDEODRIVER", "dummy")
    env.setdefault("SDL_AUDIODRIVER", "dummy")
    result = subprocess.run([str(exe), "--selftest"], cwd=exe.parent, env=env,
                            timeout=180)
    print(f"  退出码：{result.returncode}")
    if not report_file.exists():
        print("  没有生成 selftest_report.txt：exe 可能启动即崩")
        return 1
    text = report_file.read_text(encoding="utf-8")
    print("\n".join("  " + line for line in text.strip().splitlines()))
    if result.returncode != 0 or "SELFTEST PASS" not in text:
        return 1
    print("=== 自检通过 ===")
    return 0


def main(argv: list[str]) -> int:
    if "--clean" in argv:
        clean()
        return 0
    clean()
    exe = build()
    if "--verify" in argv:
        return verify(exe)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
