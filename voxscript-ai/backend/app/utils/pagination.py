"""
Pagination helper shared across list endpoints.
"""
from __future__ import annotations
import math


def total_pages(total: int, page_size: int) -> int:
    if page_size <= 0:
        return 0
    return math.ceil(total / page_size) if total > 0 else 0
