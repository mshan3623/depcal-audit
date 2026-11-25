"""감사 2026-10-14 T4 — 회귀망 보강.

1. M4: 소멸법인 최종 의제사업연도에도 §26⑥(5% 최초 도달 해에 잔존가액 정리)이 적용돼야 한다.
2. 뮤테이션 생존 6종(감사 M10) — 테스트가 닿지 않던 경계를 봉인한다.
"""
from vcore import declining_balance, disposal, intangible, straight_line
from vcore.rate_table import STATUTORY_PERMILLE

from tests_vector.test_declining_five_percent_statute import GRID, _statute

COST = 100_000_000
ACQ_YEAR = 2006


# ── M4: 소멸법인 최종기의 §26⑥ ─────────────────────────────────────────────

def _extinction_statute(life, acq_month, end_year, end_month):
    """소멸 의제사업연도의 문언 기대값 [(FY, 상각액)] — 12월 결산.

    그 전 해까지는 §26⑥ 참조모델로 검증된 연도별 표(`test_declining_five_percent_statute`).
    마지막 해: 상각범위액 = 기초 미상각잔액 × 상각률 × 월수 ÷ 12(§26⑧), 그 결과 미상각잔액이
    처음 취득가액의 5% 이하가 되면 잔존가액을 가산(§26⑥) — 의제사업연도도 사업연도다.
    """
    full = declining_balance.schedule(COST, life, ACQ_YEAR, acq_month)
    if (end_year, end_month) >= (full[-1].fiscal_year, 12) or end_year > full[-1].fiscal_year:
        return None                                    # 상각이 이미 끝난 뒤 — 이 테스트 밖
    prev = [r for r in full if r.fiscal_year < end_year]
    if end_year == full[-1].fiscal_year and end_month >= full[-1].months:
        return None                                    # 자연 종료월 이후 소멸 — 이 테스트 밖
    book = COST - (prev[-1].accumulated if prev else 0)
    _, permille = STATUTORY_PERMILLE[life]
    n = end_month - (acq_month - 1 if end_year == ACQ_YEAR else 0)
    dep = min(book * permille * n // 12000, book - 1000)
    if (book - dep) * 20 <= COST:
        dep = book - 1000
    return [(r.fiscal_year, r.depreciation) for r in prev] + [(end_year, dep)]


def test_extinction_settles_residual_in_short_final_year_when_crossing():
    """감사 재현 — 1억·20년·2020-01, 2039-11 소멸: 11개월 상각 후 4,963,880(4.96%) → 그 해에 정리."""
    rows = disposal.schedule_extinction_declining(COST, 20, 2020, 1, 2039, 11)
    assert (rows[-1].fiscal_year, rows[-1].book_value) == (2039, 1000)


def test_extinction_matches_statute_over_grid():
    bad, n = [], 0
    for life, acq_month in GRID:
        last = declining_balance.schedule(COST, life, ACQ_YEAR, acq_month)[-1].fiscal_year
        for end_year in (last - 1, last):
            for end_month in (1, 6, 11):
                exp = _extinction_statute(life, acq_month, end_year, end_month)
                if exp is None or end_year <= ACQ_YEAR:
                    continue
                n += 1
                got = [(r.fiscal_year, r.depreciation) for r in disposal.schedule_extinction_declining(
                    COST, life, ACQ_YEAR, acq_month, end_year, end_month)]
                if got != exp:
                    bad.append((life, acq_month, end_year, end_month, got[-1], exp[-1]))
    assert n > 3000
    assert bad == []


# ── 뮤테이션 생존 6종 봉인 (감사 M10) ──────────────────────────────────────
# core 쪽 봉인(M26~M28)과 core 하(下) 결함 가드는 core 박제(2026-11-19)와 함께 내렸다 — 태그 `core-oracle-final`.

# M06: 미상각잔액이 **정확히** 취득가액 5%인 해 — §26⑥ '이하'의 등호.
# 원가 20,000원은 비망가 1,000원이 곧 5%라 등호가 실제로 성립한다(정상 금액대에서는 탐색으로 못 찾음).
# `<`로 바뀌면 그 해에 끝나지 않고 상각 0원 꼬리 행이 내용연수 끝까지 붙는다.
EXACT_5PCT = [(43, 2), (45, 2), (46, 2), (46, 6)]


def test_vcore_settles_at_exact_five_percent():
    for life, m in EXACT_5PCT:
        got = [(r.fiscal_year, r.depreciation)
               for r in declining_balance.schedule(20_000, life, ACQ_YEAR, m)]
        assert got == _statute(20_000, life, m), (life, m)


# M14: 소멸 등기월 = 자연 종료월 — 짧은 사업연도 재계산이 아니라 자연 종료 스케줄 그대로.
def test_extinction_in_natural_final_month_is_the_natural_schedule():
    for life, m in ((3, 1), (5, 7), (7, 12)):
        natural = straight_line.schedule(12_345_678, life, 2020, m)
        end = (2020 * 12 + m - 1) + life * 12 - 1
        rows = disposal.schedule_extinction(12_345_678, life, 2020, m, end // 12, end % 12 + 1)
        assert [(r.fiscal_year, r.depreciation, r.book_value) for r in rows] == \
            [(r.fiscal_year, r.depreciation, r.book_value) for r in natural]


# M20: 개발비 연상각액 끝수 = 절사(사용자 결정 2026-10-14). §26①6에 끝수 규정이 없어 상각범위액을
# 넘지 않는 쪽으로 정했다 — 4사5입은 2,912/18,240 조합에서 문언 비례값보다 1원 컸다. 끝수는 종료해가 흡수.
def test_development_cost_annual_truncates():
    rows = intangible.schedule_development_cost(200_000_000, 3, 2026, 1)
    assert rows[0].depreciation == 66_666_666          # 200,000,000 ÷ 3 = 66,666,666.67 → 절사
    assert rows[-1].book_value == 1000 and sum(r.depreciation for r in rows) == 199_999_000


def test_development_cost_never_exceeds_proportional_amount():
    """연 상각액 ≤ 취득가액 × 경과월수 ÷ (내용연수 × 12) — 종료해 전까지 모든 해."""
    bad = []
    for cost in (10_000_001, 200_000_000, 123_456_789):
        for life in range(1, 21):
            for m in (1, 7):
                rows = intangible.schedule_development_cost(cost, life, 2026, m)
                for r in rows[:-1]:
                    if r.depreciation * life * 12 > cost * r.months:
                        bad.append((cost, life, m, r.fiscal_year, r.depreciation))
    assert bad == []
