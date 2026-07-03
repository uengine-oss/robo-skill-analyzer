"""NDJSON 이벤트 스트림 — 현행 프론트 계약 형식 1:1 재현 (승계·정제).

승계: robo-data-analyzer shared/log/ndjson_stream.py + shared/workflow/graph_stream.py.
이벤트: phase_event · node_event{op,label,labels,id,props} · relationship_event{op,rel_type,
from:{id},to:{id},props} · message · stream_end(종료 센티넬). (contracts/ndjson-contract.md)
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional


class NDJSONSink:
    """NDJSON 이벤트를 파일에 append. path=None이면 no-op(그래프만 적재)."""

    def __init__(self, path: Optional[str] = None):
        self._path = Path(path) if path else None
        if self._path is not None:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._fh = self._path.open("w", encoding="utf-8")
        else:
            self._fh = None

    def _emit(self, event: dict) -> None:
        if self._fh is None:
            return
        self._fh.write(json.dumps(event, ensure_ascii=False) + "\n")
        self._fh.flush()

    # ── 이벤트 (현행 형식) ──────────────────────────────────
    def phase_event(self, event: str, **kw) -> None:
        self._emit({"type": "phase_event", "event": event, **kw})

    def message(self, content: str) -> None:
        self._emit({"type": "message", "content": content})

    def node_event(self, label: str, node_id: str, props: dict,
                   labels: Optional[list] = None) -> None:
        self._emit({
            "type": "node_event", "op": "merge",
            "label": label,
            "labels": labels or [label],
            "id": node_id,
            "props": props or {},
        })

    def relationship_event(self, rel_type: str, from_id: str, to_id: str,
                           props: Optional[dict] = None) -> None:
        ev = {
            "type": "relationship_event", "op": "merge", "rel_type": rel_type,
            "from": {"id": from_id}, "to": {"id": to_id},
        }
        if props:
            ev["props"] = props
        self._emit(ev)

    def stream_end(self) -> None:
        self._emit({"type": "stream_end"})

    def close(self) -> None:
        if self._fh is not None:
            self.stream_end()
            self._fh.close()
            self._fh = None
