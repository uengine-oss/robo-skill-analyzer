"""노드/엣지 속성 헬퍼 — 빈값 미저장 (현행 shared/neo4j/props.py 승계·정제).

헌법 VIII: 빈값 미저장. `SET n += nonempty(props)`로 비어있지 않은 키만 저장하되
0·False 같은 유효 falsy 값은 보존한다.
"""
from __future__ import annotations


def nonempty(props: dict) -> dict:
    """빈 문자열·None 키 제거. 0·False는 유지(유효 값)."""
    return {k: v for k, v in props.items() if v not in (None, "")}


def join_notes(*parts: str) -> str:
    """comment+annotations 등을 한 필드(notes)로 합침 — 빈 조각 제외, 개행 결합."""
    return "\n".join(p.strip() for p in parts if p and p.strip())
