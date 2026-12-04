"""Ordered motion picks shared by the motion panel and the Atlas export dialog."""

from __future__ import annotations

from collections.abc import Iterable

MotionKey = tuple[str, str]


class AtlasSelection:
    def __init__(self) -> None:
        self._keys: list[MotionKey] = []

    def keys(self) -> list[MotionKey]:
        return list(self._keys)

    def contains(self, key: MotionKey) -> bool:
        return key in self._keys

    def add(self, key: MotionKey) -> bool:
        if key in self._keys:
            return False
        self._keys.append(key)
        return True

    def discard(self, key: MotionKey) -> bool:
        if key not in self._keys:
            return False
        self._keys.remove(key)
        return True

    def clear(self) -> None:
        self._keys.clear()

    def set_keys(self, keys: Iterable[MotionKey]) -> None:
        self._keys = list(dict.fromkeys(keys))
