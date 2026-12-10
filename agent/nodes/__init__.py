"""LangGraph 노드. 노드 하나당 파일 하나이며, 상태 dict를 받아 바뀐 필드만 돌려줍니다.

배치에 걸친 정보(기존 묶음, 게시글 풀)는 config["configurable"]["batch"]의 `Batch`에 있습니다.
"""
from __future__ import annotations

from ..batch import Batch


def batch_of(config) -> Batch:
    return config["configurable"]["batch"]
