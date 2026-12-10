"""把 assets/ 打成 assets.zip（仓库里只跟踪这一个文件）。

为什么：assets/ 有近 4000 个小文件（约 5 MB），GitHub 上传/克隆会被文件数拖死；
打成一个压缩包后仓库只有 100 来个文件，游戏首次取资源时自动解回 assets/
（见 src/riftcore/paths.py 的 ensure_assets）。

用法：
    ./.venv-dev/Scripts/python.exe tools/pack_assets.py          # 重新打包
    ./.venv-dev/Scripts/python.exe tools/pack_assets.py --check  # 只比对，不写
"""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
ARCHIVE = ROOT / "assets.zip"


def main(argv: list[str]) -> int:
    if not ASSETS.is_dir():
        print("没有 assets/ 目录：先跑 tools/unpack_assets.py 或重新生成素材")
        return 1
    files = sorted(path for path in ASSETS.rglob("*") if path.is_file())
    if "--check" in argv:
        if not ARCHIVE.is_file():
            print(f"缺少 {ARCHIVE.name}")
            return 1
        with zipfile.ZipFile(ARCHIVE) as bundle:
            packed = sorted(name for name in bundle.namelist() if not name.endswith("/"))
        expected = sorted(f"assets/{path.relative_to(ASSETS).as_posix()}" for path in files)
        if packed != expected:
            print(f"不一致：磁盘 {len(expected)} 个 / 包内 {len(packed)} 个")
            return 1
        print(f"一致：{len(expected)} 个文件")
        return 0
    with zipfile.ZipFile(ARCHIVE, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for path in files:
            bundle.write(path, f"assets/{path.relative_to(ASSETS).as_posix()}")
    size = ARCHIVE.stat().st_size / 1024 / 1024
    print(f"写出 {ARCHIVE.name}：{len(files)} 个文件 / {size:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
