"""식별자 조립 — fqn (현행 shared/neo4j/ids.py 승계·정제).

모든 노드의 식별키 = `id` 하나. 빈 구성요소는 생략하고 `.`로 결합한다.
"""
from __future__ import annotations


def fqn(*parts: object) -> str:
    """빈 구성요소(None·빈문자열) 생략 후 `.`로 결합.

    예: fqn("", "RWIS", "TB") -> "RWIS.TB" / fqn("db","sc","t","c") -> "db.sc.t.c".
    """
    segs = [str(p).strip() for p in parts if p is not None]
    return ".".join(s for s in segs if s)
