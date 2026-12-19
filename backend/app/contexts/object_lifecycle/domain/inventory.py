"""对象审计只计算候选清单，不授予删除权限。"""

from collections import Counter
from dataclasses import dataclass

from .retention import ObjectCleanupCandidate


@dataclass(frozen=True)
class ObjectReferences:
    # 会话、处理中的任务和多个所有者的共享引用一律保护。
    counts: Counter[tuple[str, str]]
    expired: list[ObjectCleanupCandidate]

    def candidates(self) -> list[ObjectCleanupCandidate]:
        return [c for c in self.expired if self.counts[c.bucket, c.object_key] == 1]
