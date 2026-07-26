# AI 결과 임시 캐시
"""만료 시간과 최대 개수를 가진 메모리 캐시"""

from __future__ import annotations

from dataclasses import dataclass
from time import monotonic
from typing import Generic, TypeVar


T = TypeVar("T")


@dataclass
class _Entry(Generic[T]):
    # 캐시 항목
    value: T
    expires_at: float


class ExpiringCache(Generic[T]):
    # 만료 캐시
    def __init__(self, max_items: int = 128, ttl_seconds: int = 1800):
        self.max_items = max_items
        self.ttl_seconds = ttl_seconds
        self._items: dict[str, _Entry[T]] = {}

    def get(self, key: str) -> T | None:
        # 캐시 조회
        entry = self._items.get(key)
        if entry is None:
            return None
        if entry.expires_at <= monotonic():
            self._items.pop(key, None)
            return None
        return entry.value

    def set(self, key: str, value: T) -> None:
        # 캐시 저장
        self._items[key] = _Entry(value=value, expires_at=monotonic() + self.ttl_seconds)
        while len(self._items) > self.max_items:
            self._items.pop(next(iter(self._items)))
