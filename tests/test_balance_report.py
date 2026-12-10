"""数值曲线文档的一致性测试：文档必须和代码常量对得上。

`裂界炉心_数值与曲线总览.md` 是由 `tools/make_balance_report.py` 生成的。
只要有人改了调参常量却忘了重新生成，这条测试就会失败，避免策划拿到过期数据。

运行：
    .\\.venv-dev\\Scripts\\python.exe tests\\test_balance_report.py
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

_SPEC = importlib.util.spec_from_file_location(
    "make_balance_report", ROOT / "tools" / "make_balance_report.py")
assert _SPEC is not None and _SPEC.loader is not None
report = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(report)

DOC = ROOT / "docs" / "裂界炉心_数值与曲线总览.md"


def test_doc_exists() -> None:
    assert DOC.exists(), "缺少 裂界炉心_数值与曲线总览.md"


def test_doc_matches_current_code() -> None:
    """文档内容必须等于「现在重新生成」的内容。"""
    assert DOC.exists(), "缺少 裂界炉心_数值与曲线总览.md"
    generated = report.build()
    on_disk = DOC.read_text(encoding="utf-8")
    if generated == on_disk:
        return
    expected = generated.splitlines()
    actual = on_disk.splitlines()
    for index, (left, right) in enumerate(zip(expected, actual)):
        if left != right:
            raise AssertionError(
                f"文档与代码不一致（第 {index + 1} 行）：\n"
                f"  文档: {left}\n  代码: {right}\n"
                "请运行 tools/make_balance_report.py 重新生成")
    raise AssertionError(
        f"文档长度与代码不一致：文档 {len(actual)} 行，代码 {len(expected)} 行；"
        "请运行 tools/make_balance_report.py 重新生成")


def test_doc_covers_required_sections() -> None:
    """策划要查的四条曲线都要在文档里。"""
    text = DOC.read_text(encoding="utf-8")
    for keyword in ("敌潮分阶段表", "难度倍率分阶段表", "等级与经验", "商店定价",
                    "休息台与锻造台", "三件流派神器", "数值平衡改进提案》落地对照"):
        assert keyword in text, f"文档缺少「{keyword}」小节"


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
