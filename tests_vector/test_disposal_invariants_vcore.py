"""양도·회계기간 불변식 — core 전용이던 검사를 실행 엔진(vcore)에 건다 (평가 2026-11-10 P5).

`archive/tests/`의 `test_disposal_invariants.py`(84건)와 `test_fiscal_period_view.py`(17건)는 core
오라클만 부른다(2026-11-19 core와 함께 박제). core를 박제하면 그 불변식이 지키는 대상이 없어지므로, 같은 성질을 운영 경로의 단일 진입점
`monthly_events`에 건다. 좌표는 core 쪽(5년·12월 결산)에 긴 연수와 임의 결산월을 더했다.

대원칙 (더존식: 양도월 포함):
  - 양도는 그 달의 장부가를 들여다볼 뿐이다 — 양도월까지의 모든 달은 양도가 없을 때와 같다.
  - 전부양도 스케줄의 마지막 달 = 양도월.
  - 부분양도: 제거 누계 = 4사5입(양도월말 누계 × 양도액 ÷ 취득가액), 잔류 = 차감.
  - 부분양도 잔류분은 1,000 × 잔류비율에서 끝난다.
여기서 기대값은 엔진 함수를 부르지 않고 정수 산술로 다시 쓴다.
"""
import pytest

from vcore.monthly_schedule import (
    monthly_events, monthly_full_disposal, monthly_partial_disposal, monthly_schedule,
)
from vcore.projection import first_fiscal_year

COST = 100_000_000
ACQ = (2022, 1)
INC = (20_000_000, 2023, 6)

# (내용연수, 정률 여부, 결산월) — 5년은 core 쪽 좌표, 30·41년은 정액률 × 연수 > 1 인 연수
GRID = [(5, False, 12), (5, True, 12), (5, False, 3), (5, True, 6),
        (30, False, 12), (41, False, 9), (14, True, 12)]
DISP_MONTHS = [(2025, 4), (2025, 1), (2025, 12), (2025, 6)]
PARTIALS = [(30_000_000, 2025, 4), (50_000_000, 2025, 6), (70_000_000, 2025, 12), (25_000_000, 2025, 1)]
# (진입점, 증가) — 운영 경로는 `monthly_events`, 연도별 API(`schedule_*`, depverify가 소비)는 사건별
# 전용 함수(`disposal.months_*`)를 탄다. 같은 사건의 구현이 둘이므로 둘 다 건다.
PATHS = [("events", None), ("events", INC), ("single", None)]
PATH_IDS = ["통합진입점", "통합진입점+증가", "사건별경로"]


def _run(life, declining, fye, inc=None, disp=None, development_cost=False, entry="events"):
    if entry == "single":                              # 사건별 전용 함수 (증가 없는 경우만)
        if disp is None:
            return monthly_schedule(COST, life, *ACQ, fye, declining)
        amount, dy, dm = disp
        if amount is None:
            return monthly_full_disposal(COST, life, *ACQ, dy, dm, fye, declining)
        return monthly_partial_disposal(COST, life, *ACQ, amount, dy, dm, fye, declining)
    return monthly_events(COST, life, *ACQ, fye, declining, inc=inc, disp=disp,
                          development_cost=development_cost)


def _upto(cal, year, month):
    """(year, month)까지의 (연, 월, 상각액, 누계, 장부가)."""
    return [(c.year, c.month, c.amount, c.acc, c.book) for c in cal if (c.year, c.month) <= (year, month)]


def _at(cal, year, month):
    return next(c for c in cal if (c.year, c.month) == (year, month))


def _next_month(year, month):
    return (year, month + 1) if month < 12 else (year + 1, 1)


def _half_up(num, den):
    return (2 * num + den) // (2 * den)


@pytest.mark.parametrize("life,declining,fye", GRID)
@pytest.mark.parametrize("entry,inc", PATHS, ids=PATH_IDS)
@pytest.mark.parametrize("dy,dm", DISP_MONTHS)
def test_full_disposal_leaves_past_months_untouched_and_ends_at_disposal_month(life, declining, fye, entry, inc,
                                                                               dy, dm):
    normal = _run(life, declining, fye, inc, entry=entry)
    disposed = _run(life, declining, fye, inc, disp=(None, dy, dm), entry=entry)
    assert _upto(disposed, dy, dm) == _upto(normal, dy, dm)
    assert (disposed[-1].year, disposed[-1].month) == (dy, dm)


@pytest.mark.parametrize("life", [5, 4, 20])     # 4년 = 2025-12가 상각 종료월
@pytest.mark.parametrize("fye", [12, 3])
@pytest.mark.parametrize("dy,dm", DISP_MONTHS)
def test_development_cost_full_disposal_same_invariants(life, fye, dy, dm):
    """개발비(1/n)도 전부양도는 같은 성질 — core 무형 경로(1/n) 검사의 자리를 잇는다."""
    normal = _run(life, False, fye, development_cost=True)
    disposed = _run(life, False, fye, disp=(None, dy, dm), development_cost=True)
    assert _upto(disposed, dy, dm) == _upto(normal, dy, dm)
    assert (disposed[-1].year, disposed[-1].month) == (dy, dm)


@pytest.mark.parametrize("life,declining,fye", GRID)
@pytest.mark.parametrize("entry,inc", PATHS, ids=PATH_IDS)
@pytest.mark.parametrize("amount,dy,dm", PARTIALS)
def test_partial_disposal_invariants(life, declining, fye, entry, inc, amount, dy, dm):
    basis = COST + (inc[0] if inc else 0)
    normal = _run(life, declining, fye, inc, entry=entry)
    partial = _run(life, declining, fye, inc, disp=(amount, dy, dm), entry=entry)

    # 1. 양도월까지는 양도가 없을 때와 같다
    assert _upto(partial, dy, dm) == _upto(normal, dy, dm)

    # 2. 분배 무결성 — 익월 기초(= 익월말 − 익월 상각액)가 잔류분
    before = _at(normal, dy, dm)
    after = _at(partial, *_next_month(dy, dm))
    removed_acc = _half_up(before.acc * amount, basis)
    assert after.acc - after.amount == before.acc - removed_acc
    assert after.acc + after.book == basis - amount            # 잔류 취득가액

    # 3. 잔류분은 1,000 × 잔류비율에서 끝난다
    assert partial[-1].book == 1000 - _half_up(1000 * amount, basis)
    assert all(c.amount >= 0 for c in partial)


# ── 회계기간 (archive/tests/test_fiscal_period_view.py 의 엔진 쪽 성질) ──────────────────

@pytest.mark.parametrize("fye,first_fy,first_months", [
    (12, 2025, 10),   # 2025-03 ~ 2025-12
    (3, 2025, 1),     # FY2025 = 2024-04 ~ 2025-03
    (6, 2025, 4),
    (9, 2025, 7),
    (1, 2026, 11),    # FY2026 = 2025-02 ~ 2026-01
])
def test_first_fiscal_period_months_by_end_month(fye, first_fy, first_months):
    """결산월에 따라 첫 회계기간의 상각 개월수가 달라진다. 라벨은 결산일이 속한 연도(한국 관행)."""
    cal = monthly_events(12_000_000, 5, 2025, 3, fye)
    assert first_fiscal_year(2025, 3, fye) == first_fy
    assert cal[0].fiscal_year == first_fy
    assert sum(1 for c in cal if c.fiscal_year == first_fy) == first_months


@pytest.mark.parametrize("fye", [12, 3, 6, 9, 1])
def test_fiscal_year_label_follows_closing_month(fye):
    """모든 달의 회계연도 라벨 = 그 달 이후 처음 오는 결산일의 연도."""
    for c in monthly_events(12_000_000, 5, 2025, 3, fye):
        assert c.fiscal_year == (c.year if c.month <= fye else c.year + 1)


@pytest.mark.parametrize("fye", [12, 3, 6, 9, 1])
def test_full_fiscal_period_sum_equals_annual_standard(fye):
    """12개월짜리 회계기간의 합 = 연 상각액 (1,200만 × 5년 정액률 0.200 = 240만)."""
    cal = monthly_events(12_000_000, 5, 2025, 3, fye)
    totals, counts = {}, {}
    for c in cal:
        totals[c.fiscal_year] = totals.get(c.fiscal_year, 0) + c.amount
        counts[c.fiscal_year] = counts.get(c.fiscal_year, 0) + 1
    full = [fy for fy, n in counts.items() if n == 12]
    assert full
    for fy in full:
        assert totals[fy] == 2_400_000, f"FY{fy} 결산월={fye}"
