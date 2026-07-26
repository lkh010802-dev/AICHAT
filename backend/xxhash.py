"""Small policy-friendly fallback for the single xxhash API used by LangSmith.

Some Windows application-control policies block xxhash's native ``.pyd``
extension. LangSmith only needs ``xxh3_128(...).digest()`` to derive a stable
identifier, so use a deterministic 128-bit standard-library hash instead.
"""

from __future__ import annotations

import hashlib


class _Hash128:
    def __init__(self, data: bytes = b"") -> None:
        self._data = bytearray(data)

    def update(self, data: bytes) -> None:
        self._data.extend(data)

    def digest(self) -> bytes:
        return hashlib.blake2b(bytes(self._data), digest_size=16).digest()

    def hexdigest(self) -> str:
        return self.digest().hex()


def xxh3_128(data: bytes = b"") -> _Hash128:
    return _Hash128(data)
