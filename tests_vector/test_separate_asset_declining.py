"""분리자산(prior_accumulated) 회귀 가드.

분리자산 = 전기말 누계만 알고 당기만 계산하는 경로(기중 인수/시스템 이전). 과거 정률은
prior_accumulated를 조용히 무시하고 전체 스케줄을 반환하는 버그가 있었다(2026-06-16 수정).

불변식: 분리자산 당기 결과 == 전체 계산의 해당 연도 (전년말 누계를 prior로 주면). 전체
계산은 손계산 골든(test_declining_golden_handcalc)으로 검증됐으므로 이게 외부기준 가드다.
core 분리자산과의 대조는 core 박제(2026-11-19)와 함께 내렸다.
"""
import pytest

from vcore import declining_balance, separate_asset, straight_line

COST, LIFE = 10_000_000, 5


@pytest.mark.parametrize("declining", [False, True])
@pytest.mark.parametrize("year", [2027, 2028, 2029, 2030])
def test_vcore_separate_asset_matches_full_schedule(declining, year):
    """vcore 분리자산 당기 == 전체 계산의 그 해 (정액·정률, 종료해 포함) — 당기 1행만."""
    mod = declining_balance if declining else straight_line
    full = {r.fiscal_year: r for r in mod.schedule(COST, LIFE, 2026, 1, 12)}
    prior = full[year - 1].accumulated                 # 전년말 누계
    v = [(r.fiscal_year, r.months, r.depreciation, r.accumulated, r.book_value)
         for r in separate_asset.schedule_separate_asset(
             COST, LIFE, 2026, 1, prior, year, 12, declining)]
    f = full[year]
    assert v == [(year, f.months, f.depreciation, f.accumulated, f.book_value)]


def test_vcore_separate_asset_rejects_non_december():
    with pytest.raises(ValueError):
        separate_asset.schedule_separate_asset(COST, LIFE, 2026, 1, 4_000_000, 2028, 3, True)
