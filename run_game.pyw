"""裂界炉心 双击启动器（.pyw = 无控制台窗口）。

需要本机已装 Python + pygame（或用 .venv-dev）。想直接双击运行、不装 Python 的，
用 `tools/build_exe.py` 打出来的 `dist/裂界炉心/裂界炉心.exe`。
"""

from __future__ import annotations

import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
VENV_PYTHON = HERE / ".venv-dev" / "Scripts" / "python.exe"


def _fail(message: str) -> None:
    """无控制台窗口时的错误提示：写文件 + 退回到一个简单弹窗。"""
    try:
        (HERE / "启动失败.txt").write_text(message + "
", encoding="utf-8")
    except OSError:
        pass
    try:
        import tkinter  # noqa: F401  # 跟着标准库走，不一定装了
        from tkinter import messagebox
        messagebox.showerror("裂界炉心 启动失败", message)
    except Exception:  # noqa: BLE001 - 弹窗失败就算了，文件已经写了
        pass


def main() -> int:
    if getattr(sys, "frozen", False):
        # 打包后的 exe 不该走这里，直接跑本体
        from riftcore import GameApp
        GameApp().run()
        return 0
    src = HERE / "src"
    if not src.is_dir():
        _fail(f"找不到源码目录：{src}")
        return 1
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))
    try:
        import pygame  # noqa: F401
    except ImportError:
        _fail(
            "缺少 pygame。

"
            f"请用项目自带环境运行：
  {VENV_PYTHON}

"
            "或安装依赖：
  pip install pygame"
        )
        return 1
    from riftcore import GameApp
    GameApp().run()
    return 0


if __name__ == "__main__":
    os.chdir(HERE)
    sys.exit(main())
