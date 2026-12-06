from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from .config import AIProviderConfig
from .schemas import AIProviderUsage, AIStatus, AISourceType, MemoCategory, MemoItem


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _compute_ai_status(used_percent: float) -> AIStatus:
    if used_percent >= 90.0:
        return "EXHAUSTED"
    if used_percent >= 70.0:
        return "WARNING"
    return "NORMAL"


def _format_remaining_label(used_percent: float) -> str:
    remaining = max(0, round(100 - used_percent))
    if used_percent >= 90.0:
        grade = "쿨다운/부족"
    elif used_percent >= 70.0:
        grade = "주의"
    else:
        grade = "여유"
    return f"잔여 {remaining}% · {grade}"


class Database:
    """SQLite WAL 기반 영속 데이터 저장소."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            self.db_path,
            check_same_thread=False,
            isolation_level=None,
        )
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.execute("PRAGMA synchronous=NORMAL;")
            cur.execute("PRAGMA foreign_keys=ON;")
            cur.executescript(
                """
                CREATE TABLE IF NOT EXISTS memos (
                    id TEXT PRIMARY KEY,
                    content TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'memo',
                    is_pinned INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_memos_sort
                ON memos (is_pinned DESC, created_at DESC);

                CREATE TABLE IF NOT EXISTS ai_providers (
                    provider_id TEXT PRIMARY KEY,
                    display_name TEXT NOT NULL,
                    used_percent REAL NOT NULL DEFAULT 0.0,
                    remaining_label TEXT,
                    reset_at TEXT,
                    window_hours REAL NOT NULL DEFAULT 5.0,
                    token_budget INTEGER NOT NULL DEFAULT 800000,
                    auto_used_percent REAL NOT NULL DEFAULT 0.0,
                    manual_offset_percent REAL NOT NULL DEFAULT 0.0,
                    metrics_label TEXT,
                    source_type TEXT NOT NULL DEFAULT 'manual',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS system_state (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            # 기존 SQLite DB 호환용 컬럼 마이그레이션
            cols = {
                row["name"]
                for row in cur.execute("PRAGMA table_info(ai_providers)").fetchall()
            }
            migrations = {
                "token_budget": "INTEGER NOT NULL DEFAULT 800000",
                "auto_used_percent": "REAL NOT NULL DEFAULT 0.0",
                "manual_offset_percent": "REAL NOT NULL DEFAULT 0.0",
                "metrics_label": "TEXT",
            }
            for col_name, col_def in migrations.items():
                if col_name not in cols:
                    cur.execute(f"ALTER TABLE ai_providers ADD COLUMN {col_name} {col_def}")

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def seed_ai_providers(self, providers: Iterable[AIProviderConfig]) -> None:
        now_iso = utc_now().isoformat()
        provider_list = list(providers)
        configured_ids = {item.provider_id for item in provider_list}
        with self._lock:
            # 이전 단일 기본 시드(antigravity-main)가 미사용 상태로 남아 있으면 정리
            if "antigravity-main" not in configured_ids:
                self._conn.execute(
                    "DELETE FROM ai_providers WHERE provider_id = 'antigravity-main' AND used_percent = 0.0"
                )
            for item in provider_list:
                existing = self._conn.execute(
                    "SELECT provider_id FROM ai_providers WHERE provider_id = ?",
                    (item.provider_id,),
                ).fetchone()
                if existing is None:
                    self._conn.execute(
                        """
                        INSERT INTO ai_providers
                        (provider_id, display_name, used_percent, remaining_label, reset_at, window_hours, token_budget, auto_used_percent, manual_offset_percent, metrics_label, source_type, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, 0.0, 0.0, NULL, ?, ?)
                        """,
                        (
                            item.provider_id,
                            item.display_name,
                            0.0,
                            _format_remaining_label(0.0),
                            None,
                            item.window_hours,
                            item.token_budget,
                            "manual",
                            now_iso,
                        ),
                    )
                else:
                    self._conn.execute(
                        "UPDATE ai_providers SET display_name = ?, window_hours = ?, token_budget = ? WHERE provider_id = ?",
                        (item.display_name, item.window_hours, item.token_budget, item.provider_id),
                    )

    # --- System State ---
    def get_state(self, key: str, default: object = None) -> object:
        with self._lock:
            row = self._conn.execute(
                "SELECT value_json FROM system_state WHERE key = ?",
                (key,),
            ).fetchone()
            if row is None:
                return default
            return json.loads(row["value_json"])

    def set_state(self, key: str, value: object) -> None:
        now_iso = utc_now().isoformat()
        payload = json.dumps(value, ensure_ascii=False)
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO system_state (key, value_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value_json = excluded.value_json,
                    updated_at = excluded.updated_at
                """,
                (key, payload, now_iso),
            )

    # --- Memos ---
    def list_memos(self, limit: int = 50) -> list[MemoItem]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, content, category, is_pinned, created_at
                FROM memos
                ORDER BY is_pinned DESC, created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [
                MemoItem(
                    id=row["id"],
                    content=row["content"],
                    category=row["category"],
                    isPinned=bool(row["is_pinned"]),
                    createdAt=datetime.fromisoformat(row["created_at"]),
                )
                for row in rows
            ]

    def count_memos(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS cnt FROM memos").fetchone()
            return int(row["cnt"]) if row else 0

    def create_memo(self, content: str, category: MemoCategory = "memo") -> MemoItem:
        memo_id = f"{int(utc_now().timestamp() * 1000)}-{uuid.uuid4().hex[:8]}"
        created_at = utc_now()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO memos (id, content, category, is_pinned, created_at)
                VALUES (?, ?, ?, 0, ?)
                """,
                (memo_id, content.strip(), category, created_at.isoformat()),
            )
        return MemoItem(
            id=memo_id,
            content=content.strip(),
            category=category,
            isPinned=False,
            createdAt=created_at,
        )

    def update_memo(
        self,
        memo_id: str,
        *,
        is_pinned: bool | None = None,
        content: str | None = None,
        category: MemoCategory | None = None,
    ) -> MemoItem | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT id, content, category, is_pinned, created_at FROM memos WHERE id = ?",
                (memo_id,),
            ).fetchone()
            if row is None:
                return None

            new_content = content.strip() if content is not None else row["content"]
            new_category = category if category is not None else row["category"]
            new_pinned = int(is_pinned) if is_pinned is not None else row["is_pinned"]

            self._conn.execute(
                """
                UPDATE memos
                SET content = ?, category = ?, is_pinned = ?
                WHERE id = ?
                """,
                (new_content, new_category, new_pinned, memo_id),
            )
            return MemoItem(
                id=row["id"],
                content=new_content,
                category=new_category,
                isPinned=bool(new_pinned),
                createdAt=datetime.fromisoformat(row["created_at"]),
            )

    def delete_memo(self, memo_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM memos WHERE id = ?", (memo_id,))
            return cur.rowcount > 0

    # --- AI Usage ---
    def get_ai_provider_meta(self, provider_id: str) -> tuple[int, float]:
        """(token_budget, manual_offset_percent)를 반환합니다."""
        with self._lock:
            row = self._conn.execute(
                "SELECT token_budget, manual_offset_percent FROM ai_providers WHERE provider_id = ?",
                (provider_id,),
            ).fetchone()
            if row is None:
                return 800000, 0.0
            return int(row["token_budget"] or 800000), float(row["manual_offset_percent"] or 0.0)

    def list_ai_providers(self) -> list[AIProviderUsage]:
        now = utc_now()
        result: list[AIProviderUsage] = []
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT provider_id, display_name, used_percent, remaining_label, metrics_label, reset_at, source_type, updated_at
                FROM ai_providers
                ORDER BY rowid ASC
                """
            ).fetchall()

            for row in rows:
                used = float(row["used_percent"])
                reset_at = (
                    datetime.fromisoformat(row["reset_at"]) if row["reset_at"] else None
                )
                source_type: AISourceType = row["source_type"]
                remaining_label = row["remaining_label"]
                metrics_label = row["metrics_label"]
                updated_at = datetime.fromisoformat(row["updated_at"])

                # 리셋 시각이 도래한 경우 자동 초기화
                if reset_at is not None and reset_at <= now:
                    used = 0.0
                    reset_at = None
                    source_type = "auto_reset"
                    remaining_label = _format_remaining_label(0.0)
                    metrics_label = None
                    updated_at = now
                    self._conn.execute(
                        """
                        UPDATE ai_providers
                        SET used_percent = 0.0,
                            auto_used_percent = 0.0,
                            manual_offset_percent = 0.0,
                            remaining_label = ?,
                            metrics_label = NULL,
                            reset_at = NULL,
                            source_type = 'auto_reset',
                            updated_at = ?
                        WHERE provider_id = ?
                        """,
                        (remaining_label, updated_at.isoformat(), row["provider_id"]),
                    )

                reset_in_sec = (
                    max(0, int((reset_at - now).total_seconds()))
                    if reset_at is not None
                    else None
                )
                result.append(
                    AIProviderUsage(
                        providerId=row["provider_id"],
                        displayName=row["display_name"],
                        usedPercent=round(used, 1),
                        remainingLabel=remaining_label or _format_remaining_label(used),
                        metricsLabel=metrics_label,
                        resetAt=reset_at,
                        resetInSeconds=reset_in_sec,
                        status=_compute_ai_status(used),
                        sourceType=source_type,
                        updatedAt=updated_at,
                    )
                )
        return result

    def upsert_ai_usage(
        self,
        *,
        provider_id: str,
        used_percent: float,
        reset_at: datetime | None,
        source_type: AISourceType,
        remaining_label: str | None = None,
        display_name: str | None = None,
        auto_used_percent: float | None = None,
        manual_offset_percent: float | None = None,
        metrics_label: str | None = None,
        preserve_metrics_if_none: bool = False,
    ) -> AIProviderUsage:
        now = utc_now()
        clamped = round(min(100.0, max(0.0, used_percent)), 1)
        label = remaining_label or _format_remaining_label(clamped)
        reset_iso = reset_at.astimezone(timezone.utc).isoformat() if reset_at else None

        with self._lock:
            existing = self._conn.execute(
                """
                SELECT display_name, auto_used_percent, manual_offset_percent, metrics_label
                FROM ai_providers WHERE provider_id = ?
                """,
                (provider_id,),
            ).fetchone()
            resolved_name = display_name or (existing["display_name"] if existing else provider_id)
            resolved_auto = (
                round(max(0.0, auto_used_percent), 2)
                if auto_used_percent is not None
                else (float(existing["auto_used_percent"]) if existing else 0.0)
            )
            if manual_offset_percent is not None:
                resolved_offset = round(manual_offset_percent, 2)
            elif source_type == "manual":
                resolved_offset = round(clamped - resolved_auto, 2)
            else:
                resolved_offset = float(existing["manual_offset_percent"]) if existing else 0.0

            resolved_metrics = (
                existing["metrics_label"]
                if (preserve_metrics_if_none and metrics_label is None and existing is not None)
                else metrics_label
            )

            if existing is None:
                self._conn.execute(
                    """
                    INSERT INTO ai_providers
                    (provider_id, display_name, used_percent, remaining_label, reset_at, window_hours, token_budget, auto_used_percent, manual_offset_percent, metrics_label, source_type, updated_at)
                    VALUES (?, ?, ?, ?, ?, 5.0, 800000, ?, ?, ?, ?, ?)
                    """,
                    (
                        provider_id,
                        resolved_name,
                        clamped,
                        label,
                        reset_iso,
                        resolved_auto,
                        resolved_offset,
                        resolved_metrics,
                        source_type,
                        now.isoformat(),
                    ),
                )
            else:
                self._conn.execute(
                    """
                    UPDATE ai_providers
                    SET used_percent = ?,
                        remaining_label = ?,
                        reset_at = ?,
                        auto_used_percent = ?,
                        manual_offset_percent = ?,
                        metrics_label = ?,
                        source_type = ?,
                        updated_at = ?
                    WHERE provider_id = ?
                    """,
                    (
                        clamped,
                        label,
                        reset_iso,
                        resolved_auto,
                        resolved_offset,
                        resolved_metrics,
                        source_type,
                        now.isoformat(),
                        provider_id,
                    ),
                )

        reset_in_sec = (
            max(0, int((reset_at.astimezone(timezone.utc) - now).total_seconds()))
            if reset_at is not None
            else None
        )
        return AIProviderUsage(
            providerId=provider_id,
            displayName=resolved_name,
            usedPercent=clamped,
            remainingLabel=label,
            metricsLabel=resolved_metrics,
            resetAt=reset_at,
            resetInSeconds=reset_in_sec,
            status=_compute_ai_status(clamped),
            sourceType=source_type,
            updatedAt=now,
        )
