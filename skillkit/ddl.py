"""DDL 파싱 — sqlglot 다방언 + Oracle 정규화 + COMMENT ON. 원본 shared/ddl/parser.py 승계.

CREATE TABLE/VIEW·ALTER FK → skillkit 노드/엣지 dict:
- 노드: `{label:"TABLE"|"COLUMN"|"SCHEMA", id, props}`. TABLE id=fqn(db,schema,name)(zapamcom=테이블명).
- 엣지: `{rel_type:"HAS_COLUMN"|"FK"|"BELONGS_TO", from_id, to_id, props?}`.

LLM 0. R/W 링킹(regex_link)의 entity→테이블 해소 대상 = 이 TABLE 노드(FR-010).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import sqlglot
import sqlglot.expressions as exp

from skillkit.ids import fqn

_DIALECT_MARKERS = [
    ("oracle",   re.compile(r"\bN?VARCHAR2\b|\bNUMBER\s*\(|\bTABLESPACE\b|\bNOLOGGING\b", re.I)),
    ("postgres", re.compile(r"\bSERIAL\b|\bBIGSERIAL\b|\bBYTEA\b", re.I)),
    ("mysql",    re.compile(r"\bENGINE\s*=|\bAUTO_INCREMENT\b", re.I)),
]
_COMMENT_ON_STMT = re.compile(r"COMMENT\s+ON\s+(?:TABLE|VIEW|COLUMN)\s+[\w.\"]+\s+IS\s+'(?:[^']|'')*'\s*;?", re.I)
_VARCHAR_LEN_UNIT = re.compile(r"(N?VARCHAR2?\s*\(\s*\d+)\s+(?:BYTE|CHAR)\s*\)", re.I)
_STORAGE_OPTS = re.compile(
    r"\bTABLESPACE\s+\"?\w+\"?|\bSTORAGE\s*\([^)]*\)|\bPCT(?:FREE|USED)\s+\d+"
    r"|\b(?:INI|MAX)TRANS\s+\d+|\b(?:NO)?LOGGING\b", re.I)
_SLASH_TERM = re.compile(r"^\s*/\s*$", re.M)
_COMMENT_TABLE = re.compile(r"COMMENT\s+ON\s+(?:TABLE|VIEW)\s+([\w.\"]+)\s+IS\s+'((?:[^']|'')*)'", re.I)
_COMMENT_COLUMN = re.compile(r"COMMENT\s+ON\s+COLUMN\s+([\w.\"]+)\s+IS\s+'((?:[^']|'')*)'", re.I)
_SEARCH_PATH = re.compile(r"search_path\s*(?:=|TO)\s*([^\s,;]+)", re.I)


@dataclass
class DDLResult:
    nodes: list[dict] = field(default_factory=list)
    edges: list[dict] = field(default_factory=list)
    files_ok: int = 0
    files_failed: int = 0


def _detect_dialect(sql: str):
    for name, pat in _DIALECT_MARKERS:
        if pat.search(sql):
            return name
    return None


def _normalize(sql: str, dialect):
    eff = dialect or _detect_dialect(sql)
    sql = _COMMENT_ON_STMT.sub("", sql)
    sql = _VARCHAR_LEN_UNIT.sub(r"\1)", sql)
    sql = _STORAGE_OPTS.sub("", sql)
    sql = _SLASH_TERM.sub("", sql)
    return sql, eff


def _segs(ref: str):
    return [s.strip('"').lower() for s in ref.split(".") if s.strip('"')]


def _extract_comment_on(sql: str):
    tc, cc = {}, {}
    for m in _COMMENT_TABLE.finditer(sql):
        r = _segs(m.group(1))
        if r:
            tc[r[-1]] = m.group(2).replace("''", "'")
    for m in _COMMENT_COLUMN.finditer(sql):
        r = _segs(m.group(1))
        if len(r) >= 2:
            cc[(r[-2], r[-1])] = m.group(2).replace("''", "'")
    return tc, cc


def _join_comments(comments):
    if not comments:
        return ""
    return " ".join(s.strip() for c in comments for s in [(c or "").strip()]
                    if s and any(ch.isalnum() for ch in s))


def parse_ddl_file(path: Path, *, db: str = "", default_schema: str = "", dialect=None) -> DDLResult:
    """DDL 파일 1개 → TABLE/COLUMN/SCHEMA 노드 + HAS_COLUMN/FK/BELONGS_TO 엣지."""
    res = DDLResult()
    try:
        sql = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        res.files_failed = 1
        return res
    tc, cc = _extract_comment_on(sql)
    norm, eff = _normalize(sql, dialect)
    try:
        statements = sqlglot.parse(norm, dialect=eff)
    except Exception:  # noqa: BLE001 — 파싱 실패 파일 격리
        res.files_failed = 1
        return res

    seen_schema, seen_table = set(), set()
    cur_schema = default_schema
    for stmt in statements:
        if stmt is None:
            continue
        if isinstance(stmt, (exp.Set, exp.Command)):
            m = _SEARCH_PATH.search(stmt.sql())
            if m:
                cur_schema = m.group(1).strip().strip('"').strip("'")
        elif isinstance(stmt, exp.Create):
            _handle_create(stmt, db, cur_schema, tc, cc, res, seen_schema, seen_table)
        elif isinstance(stmt, exp.Alter):
            _handle_alter(stmt, db, cur_schema, res)
    res.files_ok = 1
    return res


def parse_ddl_dir(ddl_dir: Path, *, db: str = "") -> DDLResult:
    """디렉토리의 .sql/.ddl 전부 파싱해 합산."""
    agg = DDLResult()
    for f in sorted(Path(ddl_dir).rglob("*")):
        if f.suffix.lower() in (".sql", ".ddl") and f.is_file():
            r = parse_ddl_file(f, db=db)
            agg.nodes += r.nodes
            agg.edges += r.edges
            agg.files_ok += r.files_ok
            agg.files_failed += r.files_failed
    return agg


def _handle_create(stmt, db, default_schema, tc, cc, res, seen_schema, seen_table):
    kind = (stmt.args.get("kind") or "").upper()
    if kind == "SCHEMA":
        node = stmt.this
        name = (node.db or node.name) if isinstance(node, exp.Table) else getattr(node, "name", "")
        if name and name not in seen_schema:
            seen_schema.add(name)
            res.nodes.append({"label": "SCHEMA", "id": fqn(db, name), "props": {"name": name, "db": db}})
        return
    if kind not in ("TABLE", "VIEW"):
        return
    node = stmt.this
    if isinstance(node, exp.Schema):
        tab, col_container = node.this, node
    elif isinstance(node, exp.Table):
        tab, col_container = node, None
    else:
        return
    if not isinstance(tab, exp.Table):
        return

    table_name = tab.name
    schema_name = tab.db or default_schema or ""
    if schema_name and schema_name not in seen_schema:
        seen_schema.add(schema_name)
        res.nodes.append({"label": "SCHEMA", "id": fqn(db, schema_name), "props": {"name": schema_name, "db": db}})

    raw_comment = _join_comments(stmt.comments)
    description = tc.get(table_name.lower(), "") or raw_comment
    tid = fqn(db, schema_name, table_name)
    if (schema_name, table_name) not in seen_table:
        seen_table.add((schema_name, table_name))
        res.nodes.append({"label": "TABLE", "id": tid, "props": {
            "name": table_name, "schema": schema_name, "db": db,
            "description": description, "description_source": "ddl" if description else "",
            "comment": raw_comment, "table_type": kind}})
        if schema_name:
            res.edges.append({"rel_type": "BELONGS_TO", "from_id": tid, "to_id": fqn(db, schema_name)})

    if col_container is None:
        return
    pk_cols = set()
    for pk in col_container.find_all(exp.PrimaryKey):
        for ident in pk.expressions:
            pk_cols.add(ident.name.lower())
    for ce in col_container.expressions:
        if isinstance(ce, exp.ColumnDef):
            _handle_column(ce, table_name, tid, pk_cols, cc, res)
    for fk in col_container.find_all(exp.ForeignKey):
        _handle_fk(fk, db, schema_name, table_name, default_schema, res)


def _handle_column(col, table_name, tid, pk_cols, cc, res):
    name = col.name
    dtype = col.args.get("kind")
    is_pk = name.lower() in pk_cols
    is_unique = is_nn = False
    default = None
    for cons in col.args.get("constraints") or []:
        k = getattr(cons, "kind", None)
        if isinstance(k, exp.PrimaryKeyColumnConstraint):
            is_pk = True
        elif isinstance(k, exp.UniqueColumnConstraint):
            is_unique = True
        elif isinstance(k, exp.NotNullColumnConstraint) and not k.args.get("allow_null"):
            is_nn = True
        elif isinstance(k, exp.DefaultColumnConstraint):
            default = k.this.sql() if k.this is not None else None
    raw = _join_comments(col.comments)
    desc = cc.get((table_name.lower(), name.lower()), "") or raw
    cid = fqn(tid, name)
    res.nodes.append({"label": "COLUMN", "id": cid, "props": {
        "name": name, "dtype": dtype.sql() if dtype is not None else "UNKNOWN",
        "nullable": not (is_nn or is_pk), "is_pk": is_pk, "is_unique": is_unique,
        "default": default or "", "description": desc, "comment": raw}})
    res.edges.append({"rel_type": "HAS_COLUMN", "from_id": tid, "to_id": cid})


def _handle_fk(fk, db, from_schema, from_table, default_schema, res):
    ref = fk.args.get("reference")
    if not isinstance(ref, exp.Reference) or not isinstance(ref.this, exp.Schema):
        return
    tgt = ref.this.this
    if not isinstance(tgt, exp.Table):
        return
    to_schema = tgt.db or default_schema or ""
    from_cols = [c.name for c in fk.expressions if isinstance(c, exp.Identifier)]
    to_cols = [c.name for c in ref.this.expressions if isinstance(c, exp.Identifier)]
    if not from_cols or len(from_cols) != len(to_cols):
        return
    for fc, tcol in zip(from_cols, to_cols):
        res.edges.append({"rel_type": "FK", "from_id": fqn(db, from_schema, from_table),
                          "to_id": fqn(db, to_schema, tgt.name),
                          "props": {"from_column": fc, "to_column": tcol}})


def _handle_alter(stmt, db, default_schema, res):
    t = stmt.this
    if not isinstance(t, exp.Table):
        return
    fs = t.db or default_schema or ""
    for action in stmt.args.get("actions", []) or []:
        for fk in action.find_all(exp.ForeignKey):
            _handle_fk(fk, db, fs, t.name, default_schema, res)
