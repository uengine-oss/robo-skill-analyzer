"""antlr node type → 역할 분류 (현행 shared/lang/ontology_roles.yaml 승계·정제).

role_of(type, lang) → module/data_type/function/variable/constant/internal (없으면 None).
★Neo4j 라벨은 노드의 antlr type 그대로(reader가 직결). role은 "어느 종류/엣지/internal(노드X)"
분류 전용. EXT_TO_LANG = 확장자→언어(antlr가 emit하는 java/c/python).
"""
from __future__ import annotations

EXT_TO_LANG: dict[str, str] = {"java": "java", "c": "c", "h": "c", "py": "python"}

# 역할 → 언어 → node type 목록 (Framework). DBMS는 확장자 게이트로 별도 경로.
_ROLES: dict[str, dict[str, list[str]]] = {
    "module":    {"java": ["CLASS", "INTERFACE"], "c": ["FILE"], "python": ["CLASS", "FILE"]},
    "data_type": {"c": ["STRUCT", "UNION", "ENUM"]},
    "function":  {"java": ["METHOD"], "c": ["FUNCTION"], "python": ["METHOD", "FUNCTION"]},
    "variable":  {"java": ["FIELD"], "c": ["FIELD", "MEMBER", "GLOBAL_VARIABLE"],
                  "python": ["FIELD", "VARIABLE"]},
    "constant":  {"java": ["CONSTANT_FIELD"], "c": ["DEFINE", "CONSTANT_FIELD"],
                  "python": ["CONSTANT_FIELD"]},
    "internal":  {"java": ["FILE", "FUNCTION_CALL", "NEW_INSTANCE", "IMPORT"],
                  "c": ["FUNCTION_CALL", "INCLUDE", "TYPEDEF", "ENUM_CONSTANT"],
                  "python": ["FUNCTION_CALL", "NEW_INSTANCE", "IMPORT"]},
}


def role_of(node_type: str, lang: str) -> str | None:
    for role, langs in _ROLES.items():
        if node_type in (langs.get(lang) or []):
            return role
    return None
