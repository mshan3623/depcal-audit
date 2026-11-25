"""슬림 엔진(vcore) ↔ 레퍼런스 엔진(core) 회귀 가드.

레퍼런스 = 박제한 core가 낸 값의 스냅샷(`core_snapshot`, 2026-11-19). core를 직접 부르지 않는다.

검증 1: 모든 (취득원가·내용연수·취득월·결산월) 조합에서 회계연도별
        (연도, 개월, 당기상각, 누계, 기말장부) 벡터가 레퍼런스와 1원 단위 일치.
검증 2: calendar-shift 등가성 — 임의 결산월(F,M) shape == 표준형(12, M_std) shape.
"""
import pytest

from core_snapshot import reference
from vcore import straight_line, declining_balance, capex, disposal, intangible
from vcore.projection import standard_acq_month

METHODS = {
    "straight_line": ("straight_line", straight_line),
    "declining_balance": ("declining_balance", declining_balance),
}

COSTS = [12_000_000, 10_000_000, 7_000_000, 99_999_999]
LIVES = [4, 5, 10]
FYES = [12, 9, 6, 3, 1]
ACQ_MONTHS = list(range(1, 13))
ACQ_YEAR = 2026


def _reference_rows(method_enum, cost, life, acq_month, fye):
    return reference("yearly", method_enum, cost, life, f"{ACQ_YEAR:04d}-{acq_month:02d}-01", fye)


def _slim_rows(mod, cost, life, acq_month, fye):
    return [(r.fiscal_year, r.months, r.depreciation, r.accumulated, r.book_value)
            for r in mod.schedule(cost, life, ACQ_YEAR, acq_month, fiscal_end_month=fye)]


@pytest.mark.parametrize("method", list(METHODS))
@pytest.mark.parametrize("fye", FYES)
@pytest.mark.parametrize("acq_month", ACQ_MONTHS)
def test_slim_matches_reference(method, fye, acq_month):
    """슬림 엔진이 레퍼런스와 회계연도 단위 1원까지 일치 (cost×life 전 조합)."""
    menum, mod = METHODS[method]
    for cost in COSTS:
        for life in LIVES:
            ref = _reference_rows(menum, cost, life, acq_month, fye)
            got = _slim_rows(mod, cost, life, acq_month, fye)
            assert got == ref, (
                f"{method} cost={cost} life={life} 결산월={fye} 취득월={acq_month}\n"
                f"  REF={ref}\n  GOT={got}")


@pytest.mark.parametrize("method", list(METHODS))
@pytest.mark.parametrize("fye", FYES)
@pytest.mark.parametrize("acq_month", ACQ_MONTHS)
def test_calendar_shift_equivalence(method, fye, acq_month):
    """임의 (결산월 F, 취득월 M) shape == 표준형(12월결산, M_std) shape."""
    _, mod = METHODS[method]
    m_std = standard_acq_month(fye, acq_month)
    for cost in COSTS:
        for life in LIVES:
            a = [(r.months, r.depreciation, r.book_value)
                 for r in mod.schedule(cost, life, ACQ_YEAR, acq_month, fiscal_end_month=fye)]
            b = [(r.months, r.depreciation, r.book_value)
                 for r in mod.schedule(cost, life, ACQ_YEAR, m_std, fiscal_end_month=12)]
            assert a == b, (
                f"{method} 등가성 깨짐 cost={cost} life={life} 결산월={fye} "
                f"취득월={acq_month} (M_std={m_std})")


INC_AMTS = [3_000_000, 5_000_000]
INC_OFFSETS = [5, 13, 27, 40]   # 취득 후 증가 시점(개월)
_CAPEX_ACQ = (2026, 4)


CAPEX_FNS = {
    "straight_line": ("straight_line", capex.schedule_with_increase),
    "declining_balance": ("declining_balance", capex.schedule_with_increase_declining),
}


def _ref_capex_rows(method_enum, cost, life, acq, inc_amt, inc, fye):
    return reference("yearly", method_enum, cost, life, f"{acq[0]:04d}-{acq[1]:02d}-01", fye,
                     increase=(inc_amt, f"{inc[0]:04d}-{inc[1]:02d}-01"))


@pytest.mark.parametrize("method", list(CAPEX_FNS))
@pytest.mark.parametrize("fye", FYES)
@pytest.mark.parametrize("k", INC_OFFSETS)
def test_capex_matches_reference(method, fye, k):
    """자본적지출(정액·정률) 슬림이 레퍼런스와 회계연도 1원 일치."""
    menum, fn = CAPEX_FNS[method]
    for cost in [10_000_000, 12_000_000, 7_000_000]:
        for life in [4, 5]:
            if k >= life * 12 - 1:
                continue
            for inc_amt in INC_AMTS:
                idx = (_CAPEX_ACQ[0] * 12 + _CAPEX_ACQ[1]) + k
                inc = (idx // 12, idx % 12 + 1)
                ref = _ref_capex_rows(menum, cost, life, _CAPEX_ACQ, inc_amt, inc, fye)
                got = [(r.fiscal_year, r.months, r.depreciation, r.accumulated, r.book_value)
                       for r in fn(cost, life, _CAPEX_ACQ[0], _CAPEX_ACQ[1],
                                   inc_amt, inc[0], inc[1], fye)]
                assert got == ref, (
                    f"{method} capex cost={cost} life={life} 결산월={fye} 증가={inc_amt}@k{k}\n"
                    f"  REF={ref}\n  GOT={got}")


DISPOSAL_FNS = {
    "straight_line": ("straight_line", disposal.schedule_full_disposal),
    "declining_balance": ("declining_balance", disposal.schedule_full_disposal_declining),
}
DISP_OFFSETS = [3, 10, 18, 30, 45]   # 취득 후 양도 시점(개월)


def _ref_disposal_rows(method_enum, cost, life, acq, disp, fye):
    return reference("yearly", method_enum, cost, life, f"{acq[0]:04d}-{acq[1]:02d}-01", fye,
                     disposal=(0, f"{disp[0]:04d}-{disp[1]:02d}-01"))


@pytest.mark.parametrize("method", list(DISPOSAL_FNS))
@pytest.mark.parametrize("fye", FYES)
@pytest.mark.parametrize("d", DISP_OFFSETS)
def test_full_disposal_matches_reference(method, fye, d):
    """전체양도(정액·정률) 슬림이 레퍼런스와 회계연도 1원 일치."""
    menum, fn = DISPOSAL_FNS[method]
    acq = (2026, 4)
    idx = (acq[0] * 12 + acq[1]) + d
    disp = (idx // 12, idx % 12 + 1)
    # core·vcore 모두 양도월 포함(더존식) → 동일 양도월 사용
    disp_v = disp
    for cost in [10_000_000, 12_000_000, 7_000_000]:
        for life in [4, 5]:
            ref = _ref_disposal_rows(menum, cost, life, acq, disp, fye)
            got = [(r.fiscal_year, r.months, r.depreciation, r.accumulated, r.book_value)
                   for r in fn(cost, life, acq[0], acq[1], disp_v[0], disp_v[1], fye)]
            assert got == ref, (
                f"{method} 전체양도 cost={cost} life={life} 결산월={fye} 양도={disp}(d={d})\n"
                f"  REF={ref}\n  GOT={got}")


PARTIAL_FNS = {
    "straight_line": ("straight_line", disposal.schedule_partial_disposal),
    "declining_balance": ("declining_balance", disposal.schedule_partial_disposal_declining),
}
DISP_AMTS = [3_000_000, 5_000_000]


def _ref_partial_rows(method_enum, cost, life, acq, disp_amt, disp, fye):
    return reference("yearly", method_enum, cost, life, f"{acq[0]:04d}-{acq[1]:02d}-01", fye,
                     disposal=(disp_amt, f"{disp[0]:04d}-{disp[1]:02d}-01"))


@pytest.mark.parametrize("method", list(PARTIAL_FNS))
@pytest.mark.parametrize("fye", FYES)
@pytest.mark.parametrize("d", [10, 18, 30, 45])
def test_partial_disposal_matches_reference(method, fye, d):
    """부분양도(정액·정률) 슬림이 레퍼런스와 회계연도 1원 일치."""
    menum, fn = PARTIAL_FNS[method]
    acq = (2026, 4)
    idx = (acq[0] * 12 + acq[1]) + d
    disp = (idx // 12, idx % 12 + 1)
    # core·vcore 모두 양도월 포함(더존식) → 동일 양도월 사용
    disp_v = disp
    for cost in [10_000_000, 12_000_000]:
        for life in [4, 5]:
            if d >= life * 12:
                continue
            for damt in DISP_AMTS:
                ref = _ref_partial_rows(menum, cost, life, acq, damt, disp, fye)
                got = [(r.fiscal_year, r.months, r.depreciation, r.accumulated, r.book_value)
                       for r in fn(cost, life, acq[0], acq[1], damt, disp_v[0], disp_v[1], fye)]
                assert got == ref, (
                    f"{method} 부분양도 cost={cost} life={life} 결산월={fye} "
                    f"양도액={damt} 양도={disp}(d={d})\n  REF={ref}\n  GOT={got}")


@pytest.mark.parametrize("fye", FYES)
@pytest.mark.parametrize("life", [3, 4, 5, 6, 7, 9, 10])
def test_intangible_uses_byeolpyo4_rate(fye, life):
    """무형자산 = 별표4 정액 상각률 (= 유형 정액 슬림). 1/내용연수 직접 나눗셈 아님."""
    for cost in [12_000_000, 10_000_000, 7_000_000]:
        intang = intangible.schedule(cost, life, 2026, 4, fye)
        tangible = straight_line.schedule(cost, life, 2026, 4, fye)
        assert [(r.fiscal_year, r.depreciation, r.book_value) for r in intang] == \
               [(r.fiscal_year, r.depreciation, r.book_value) for r in tangible]


def test_intangible_byeolpyo4_differs_from_one_over_n():
    """6년(별표4=0.166≠1/6) 무형 상각액은 별표4 기준 — 1/n 직접나눗셈과 다름을 못박음."""
    rows = intangible.schedule(12_000_000, 6, 2026, 1, 12)   # 1월 취득 → 첫해 12개월
    # 별표4: round(12,000,000 × 0.166) = 1,992,000 (1/6 직접이면 2,000,000)
    assert rows[0].depreciation == 1_992_000


def test_final_book_value_is_memorandum():
    """모든 케이스에서 최종 장부가액 = 비망가 1,000원."""
    for _, mod in METHODS.values():
        for cost in COSTS:
            for life in LIVES:
                for fye in FYES:
                    rows = mod.schedule(cost, life, ACQ_YEAR, 4, fiscal_end_month=fye)
                    assert rows[-1].book_value == 1000


# 이벤트 동등성은 위에서 4·5년만 본다. 별표4 정액률 × 연수 > 1인 연수(30·41년)와 정률 5% 교차가
# 내용연수보다 먼저 오는 연수에서 종료 규칙이 갈릴 수 있으므로 긴 연수를 따로 건다(평가 2026-11-10 P4).
LONG_LIVES = [7, 14, 30, 41]
_LONG_ACQ = (2026, 4)


def _long_offsets(life):
    """취득 후 이벤트 시점(개월) — 초반·중반·종료 직전(종료해 포함)."""
    return sorted({5, 13, 40, life * 6, life * 12 - 14, life * 12 - 3})


def _long_ym(k):
    idx = _LONG_ACQ[0] * 12 + _LONG_ACQ[1] + k
    return idx // 12, idx % 12 + 1


def _slim_event_rows(fn, *args):
    return [(r.fiscal_year, r.months, r.depreciation, r.accumulated, r.book_value) for r in fn(*args)]


@pytest.mark.parametrize("method", list(METHODS))
@pytest.mark.parametrize("fye", [12, 6, 3])
@pytest.mark.parametrize("life", LONG_LIVES)
def test_events_match_reference_long_lives(method, fye, life):
    """증가·전체양도·부분양도(정액·정률)가 긴 연수에서도 레퍼런스와 1원 일치. 거절도 같이 한다."""
    acq = _LONG_ACQ
    compared = 0
    for cost in [10_000_000, 12_345_678]:
        for k in _long_offsets(life):
            ym = _long_ym(k)
            cases = [("전체양도",
                      lambda: _ref_disposal_rows(DISPOSAL_FNS[method][0], cost, life, acq, ym, fye),
                      lambda: _slim_event_rows(DISPOSAL_FNS[method][1], cost, life, *acq, *ym, fye))]
            for amt in [3_000_000, 5_000_000]:
                cases.append((f"증가 {amt}",
                              lambda amt=amt: _ref_capex_rows(CAPEX_FNS[method][0], cost, life, acq,
                                                              amt, ym, fye),
                              lambda amt=amt: _slim_event_rows(CAPEX_FNS[method][1], cost, life, *acq,
                                                               amt, *ym, fye)))
                cases.append((f"부분양도 {amt}",
                              lambda amt=amt: _ref_partial_rows(PARTIAL_FNS[method][0], cost, life, acq,
                                                                amt, ym, fye),
                              lambda amt=amt: _slim_event_rows(PARTIAL_FNS[method][1], cost, life, *acq,
                                                               amt, *ym, fye)))
            for name, ref_fn, slim_fn in cases:
                where = f"{method} {name} cost={cost} life={life} 결산월={fye} 시점=k{k}"
                ref = ref_fn()
                if ref is None:                           # 레퍼런스가 거절한 입력(상각 종료 후 증가 등)
                    with pytest.raises(ValueError):       # — 둘 다 거절해야 한다
                        slim_fn()
                    continue
                assert slim_fn() == ref, where
                compared += 1
    assert compared >= 50                                 # 거절만 하다 끝나면 검사가 비어 있는 것
