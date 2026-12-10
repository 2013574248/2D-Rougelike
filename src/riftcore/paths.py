"""资源与存档路径解析（同时支持「源码运行」与「PyInstaller 打包后运行」）。

打包成 exe 后，`Path(__file__)` 指向的是临时解包目录里的模块路径，
用 `parents[2]` 往上找根目录会指错地方。PyInstaller 会设置 `sys.frozen`
并把只读资源解到 `sys._MEIPASS`（onedir 模式就是 exe 旁边的 `_internal`），
所以两种情况的根目录必须分开算：

- `resource_root()`：只读资源（assets / data）。打包后 = `sys._MEIPASS`。
- `user_root()`：可写数据（saves / profile）。打包后 = exe 所在目录，
  不能写进 `_internal`（那里可能只读，而且重装会被清掉）。
"""

from __future__ import annotations

from pathlib import Path
import sys


def is_frozen() -> bool:
    """是不是 PyInstaller 打出来的 exe。"""
    return bool(getattr(sys, "frozen", False))


_ASSETS_UNPACKED = False


def ensure_assets(root: Path) -> None:
    """源码运行时，`assets/` 可能还没从 `assets.zip` 解出来。

    仓库里不带那 4000 个小文件（GitHub 上传吃不消），只带一个 `assets.zip`；
    第一次取资源时自动解到 `assets/`，之后直接命中，不再重复解压。
    打包后的 exe 里资源已经炸开在 `_internal`，不会走到这里。
    """
    global _ASSETS_UNPACKED
    if _ASSETS_UNPACKED or is_frozen():
        return
    target = root / "assets"
    if (target / "sprites").is_dir() and (target / "tiles").is_dir():
        _ASSETS_UNPACKED = True
        return
    archive = root / "assets.zip"
    if not archive.is_file():
        _ASSETS_UNPACKED = True          # 没有压缩包也没有解开的资源：交给调用方走兜底画法
        return
    import zipfile

    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as bundle:
        for name in bundle.namelist():
            if name.startswith("/") or ".." in Path(name).parts:
                continue                  # 不收绝对路径与上跳路径
            bundle.extract(name, target.parent)
    _ASSETS_UNPACKED = True


def resource_root() -> Path:
    """只读资源根目录（assets/、data/）。"""
    if is_frozen():
        bundle = getattr(sys, "_MEIPASS", None)
        if bundle:
            return Path(bundle)
        return Path(sys.executable).resolve().parent
    root = Path(__file__).resolve().parents[2]
    ensure_assets(root)
    return root


def user_root() -> Path:
    """可写目录（存档、局外档案）。源码运行时就是项目根目录。"""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def resource_path(*parts: str) -> Path:
    return resource_root().joinpath(*parts)


def user_path(*parts: str) -> Path:
    return user_root().joinpath(*parts)
