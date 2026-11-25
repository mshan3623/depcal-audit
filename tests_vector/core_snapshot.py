"""박제한 core 오라클의 산출 스냅샷 — `fixtures/core_reference_snapshot.json` 조회.

core(레퍼런스 엔진)는 2026-11-19 박제됐다(`archive/core/`, 태그 `core-oracle-final`). core가 유일한
기대값이던 동등성 격자(`test_slim_vs_reference`·`test_golden_core_vs_vcore`)는 박제 직전 core가 낸
값을 그대로 떠 둔 이 스냅샷과 대조한다. 스냅샷이 core 산출과 같은지는
`archive/verify_core_snapshot.py`가 다시 계산해 확인한다.

격자를 넓혀 스냅샷에 없는 좌표를 물으면 KeyError로 실패한다 — 조용히 건너뛰지 않는다.
"""
import json
import os

_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "core_reference_snapshot.json")
_KEYS = ("view", "method", "cost", "life", "start", "fye", "increase", "disposal")


def _key(rec):
    return tuple(tuple(v) if isinstance(v, list) else v for v in (rec[k] for k in _KEYS))


with open(_PATH, encoding="utf-8") as _fh:
    _SNAPSHOT = {_key(r): r["rows"] for r in json.load(_fh)}


def reference(view, method, cost, life, start, fye, increase=None, disposal=None):
    """core가 낸 행 목록. core가 거절(ValueError)한 입력은 None.

    view: "yearly" = (회계연도, 개월, 당기상각, 누계, 기말장부) / "monthly" = (연, 월, 상각액, 누계, 장부가)
    method: "straight_line" | "declining_balance" | "intangible"
    increase·disposal: (금액, "YYYY-MM-DD") — 양도 금액 0은 전부양도.
    """
    rows = _SNAPSHOT[(view, method, cost, life, start, fye, increase, disposal)]
    return None if rows is None else [tuple(r) for r in rows]
