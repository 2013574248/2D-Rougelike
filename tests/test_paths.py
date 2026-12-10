"""打包路径解析自检：源码运行与 PyInstaller 打包后，资源/存档根目录必须分开算。

打包成 exe 后 `Path(__file__)` 指向临时解包目录，再往上找两级就不再是项目根，
所以 app 与 audio 必须走 `riftcore.paths`，不能自己拼 `parents[2]`。
本用例把 `sys.frozen` / `sys._MEIPASS` 模拟出来，检查两者指向正确。
"""

from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from riftcore import paths  # noqa: E402


def test_source_mode_roots() -> None:
    """源码模式：资源根与可写根都是项目根，且指向真实存在的 assets/ 与 data/。"""
    assert not paths.is_frozen()
    root = paths.resource_root()
    assert (root / "assets" / "sprites").is_dir(), root
    assert (root / "data" / "items.json").is_file(), root
    assert paths.user_root() == root
    assert paths.resource_path("data", "items.json").is_file()


def test_frozen_mode_roots() -> None:
    """打包模式：只读资源取 _MEIPASS，可写目录取 exe 所在目录（两者必须分开）。"""
    fake_exe = ROOT / "dist" / "裂界炉心" / "裂界炉心.exe"
    fake_bundle = ROOT / "dist" / "裂界炉心" / "_internal"
    saved = (getattr(sys, "frozen", None), getattr(sys, "_MEIPASS", None), sys.executable)
    try:
        sys.frozen = True  # type: ignore[attr-defined]
        sys._MEIPASS = str(fake_bundle)  # type: ignore[attr-defined]
        sys.executable = str(fake_exe)
        assert paths.is_frozen()
        assert paths.resource_root() == fake_bundle
        assert paths.user_root() == fake_exe.parent
        # 存档绝不能写进 _internal（只读/可被覆盖）
        assert paths.user_root() != paths.resource_root()
    finally:
        if saved[0] is None:
            del sys.frozen  # type: ignore[attr-defined]
        else:
            sys.frozen = saved[0]  # type: ignore[attr-defined]
        if saved[1] is None:
            del sys._MEIPASS  # type: ignore[attr-defined]
        else:
            sys._MEIPASS = saved[1]  # type: ignore[attr-defined]
        sys.executable = saved[2]
    assert not paths.is_frozen()


def test_no_module_builds_its_own_root() -> None:
    """除 paths.py 外，任何模块都不许自己用 `__file__.parents[2]` 拼根目录。"""
    offenders = []
    for path in (ROOT / "src" / "riftcore").glob("*.py"):
        if path.name == "paths.py":
            continue
        text = path.read_text(encoding="utf-8")
        if "__file__).resolve().parents[2]" in text:
            offenders.append(path.name)
    assert not offenders, f"这些模块绕过了 paths.py：{offenders}"


def main() -> int:
    tests = [(name, value) for name, value in sorted(globals().items())
             if name.startswith("test_") and callable(value)]
    failures = 0
    for name, test in tests:
        try:
            test()
        except AssertionError as error:
            failures += 1
            print(f"FAIL {name}: {error}")
        except Exception as error:  # noqa: BLE001 - 测试运行器需要报告任何异常
            failures += 1
            print(f"ERROR {name}: {type(error).__name__}: {error}")
        else:
            print(f"PASS {name}")
    print(f"\n{len(tests) - failures}/{len(tests)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
