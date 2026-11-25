#!/usr/bin/env python3
"""스냅샷(`tests_vector/fixtures/core_reference_snapshot.json`)이 박제한 core의 산출과 같은지 다시 계산한다.

스냅샷은 2026-11-19 박제 직전, 동등성 테스트 두 파일(`test_slim_vs_reference`·`test_golden_core_vs_vcore`)이
core에 넣던 입력과 core가 낸 값을 그대로 기록한 것이다. 각 항목이 입력을 전부 담고 있으므로 이 스크립트는
격자를 따로 갖지 않는다 — 항목마다 core를 다시 돌려 대조만 한다.

사용(저장소 루트에서): python3 archive/verify_core_snapshot.py     → 불일치 0이면 exit 0
"""
import json
import logging
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [_HERE, os.path.dirname(_HERE)]          # core(여기) · vcore(core가 일부 경로를 위임)

from core.dep_common import AssetFinancials, AssetInfo, DepreciationMethod   # noqa: E402
from core.depreciation_engine import calculate_depreciation_enhanced         # noqa: E402

_METHOD = {"straight_line": DepreciationMethod.STRAIGHT_LINE,
           "declining_balance": DepreciationMethod.DECLINING_BALANCE,
           "intangible": DepreciationMethod.INTANGIBLE}
_INFO = AssetInfo(asset_id="A", asset_name="자산", asset_category="비품")


def compute(rec):
    kw = {}
    if rec["increase"]:
        kw.update(increase_amount=rec["increase"][0], increase_date=rec["increase"][1])
    if rec["disposal"]:
        kw.update(disposal_amount=rec["disposal"][0], disposal_date=rec["disposal"][1])
    fin = AssetFinancials(cost=rec["cost"], life_in_years=rec["life"], start_date=rec["start"],
                          method=_METHOD[rec["method"]], **kw)
    try:
        r = calculate_depreciation_enhanced(fin, _INFO, fiscal_year_end_month=rec["fye"])
    except ValueError:
        return None
    if rec["view"] == "yearly":
        return [[s.year, s.months_count, s.yearly_depreciation, s.accumulated_depreciation,
                 s.ending_book_value] for s in r.yearly_summary]
    return [[m.year, m.month, m.numeric_depreciation, m.accumulated_depreciation, m.book_value]
            for m in r.schedule]


def main():
    path = os.path.join(os.path.dirname(_HERE), "tests_vector", "fixtures", "core_reference_snapshot.json")
    with open(path, encoding="utf-8") as fh:
        records = json.load(fh)
    logging.disable(logging.CRITICAL)                       # core는 거절한 입력마다 로그를 남긴다
    bad = [{k: v for k, v in rec.items() if k != "rows"} for rec in records if compute(rec) != rec["rows"]]
    for b in bad[:20]:
        print("불일치", b)
    print(f"{len(records)}건 중 불일치 {len(bad)}건")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
