"""存档（第 11 步）：版本字段、原子替换、校验和与备份。

策划案要求（§ 存档相关条目）：

- 保存点写入局外成长与解锁状态；
- 单局中断只恢复到当前房间开始前，避免重复刷奖励；
- 存档需要版本字段、临时文件原子替换、校验和与备份。

设计取舍：本模块只管「局外档案 + 单局快照」的落盘与恢复，
不关心游戏内怎么玩；游戏侧只提供/接收 dict。
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import shutil

SAVE_VERSION = 2
SAVE_FILE_NAME = "profile.json"
BACKUP_SUFFIX = ".bak"
CHECKSUM_FIELD = "checksum"


class SaveError(Exception):
    """存档损坏或版本不可用。"""


def _canonical(payload: dict[str, object]) -> bytes:
    """稳定的字节表示，用于算校验和（键排序、无空格）。"""
    body = {key: value for key, value in payload.items() if key != CHECKSUM_FIELD}
    return json.dumps(body, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def compute_checksum(payload: dict[str, object]) -> str:
    return hashlib.sha256(_canonical(payload)).hexdigest()


@dataclass(frozen=True, slots=True)
class SaveSnapshot:
    """一次存档的完整内容。"""

    meta: dict[str, object]
    run: dict[str, object] | None = None
    version: int = SAVE_VERSION
    checksum: str = ""

    def to_payload(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "version": self.version,
            "meta": self.meta,
            "run": self.run,
        }
        payload[CHECKSUM_FIELD] = compute_checksum(payload)
        return payload


def migrate_payload(payload: dict[str, object], version: int) -> dict[str, object]:
    """把旧版本存档升级到当前结构。

    只做「补齐缺失字段」这类安全迁移：不动已有值，不猜测内容。
    """
    if version >= SAVE_VERSION:
        return payload
    migrated = dict(payload)
    meta = migrated.get("meta")
    if not isinstance(meta, dict):
        meta = {}
    # v1 没有 allocation / milestones 字段：补成默认值。
    meta.setdefault("allocation", {})
    meta.setdefault("milestones_claimed", 0)
    meta.setdefault("total_battles", 0)
    meta.setdefault("best_area", 1)
    # v2 起增加了局内快照；v1 的档没有，恢复时会正常开局。
    migrated["meta"] = meta
    if "run" not in migrated:
        migrated["run"] = None
    migrated["version"] = SAVE_VERSION
    return migrated


class SaveStore:
    """负责读写存档目录：当前档 + 备份 + 校验。"""

    def __init__(self, directory: Path) -> None:
        self.directory = Path(directory)
        self.path = self.directory / SAVE_FILE_NAME
        self.backup_path = self.directory / (SAVE_FILE_NAME + BACKUP_SUFFIX)

    # ---- 写 ----
    def save(self, snapshot: SaveSnapshot) -> None:
        """原子写入：先写临时文件，再替换当前档，旧档转备份。"""
        self.directory.mkdir(parents=True, exist_ok=True)
        payload = snapshot.to_payload()
        tmp_path = self.directory / (SAVE_FILE_NAME + ".tmp")
        with tmp_path.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, ensure_ascii=False, sort_keys=True, indent=1)
            handle.flush()
            os.fsync(handle.fileno())
        if self.path.exists():
            # 保留上一份为备份，异常退出时还能回退。
            shutil.copyfile(self.path, self.backup_path)
        os.replace(tmp_path, self.path)

    # ---- 读 ----
    def load(self) -> SaveSnapshot | None:
        """读取当前档；损坏时回退备份；都不可用则返回 None。"""
        for candidate in (self.path, self.backup_path):
            snapshot = self._read_one(candidate)
            if snapshot is not None:
                return snapshot
        return None

    def _read_one(self, path: Path) -> SaveSnapshot | None:
        if not path.exists():
            return None
        try:
            with path.open("r", encoding="utf-8") as handle:
                payload = json.load(handle)
        except (OSError, json.JSONDecodeError):
            return None
        if not isinstance(payload, dict):
            return None
        version = payload.get("version")
        if not isinstance(version, int) or version > SAVE_VERSION:
            return None  # 未来版本的档不强行读，避免写坏。
        # 校验和针对磁盘上的原始内容，必须在迁移前核对。
        expected = payload.get(CHECKSUM_FIELD)
        if isinstance(expected, str) and expected != compute_checksum(payload):
            return None  # 校验和不符说明文件被改坏。
        payload = migrate_payload(payload, version)
        meta = payload.get("meta")
        run = payload.get("run")
        return SaveSnapshot(
            meta=meta if isinstance(meta, dict) else {},
            run=run if isinstance(run, dict) else None,
            # 返回迁移后的版本号：调用方看到的是「现在能用的结构」。
            version=int(payload.get("version", version)),
        )

    def delete(self) -> None:
        for path in (self.path, self.backup_path):
            if path.exists():
                path.unlink()