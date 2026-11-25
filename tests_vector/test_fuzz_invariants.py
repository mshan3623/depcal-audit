"""무작위 입력 불변식 — 2026-11-10 평가에서 일회성으로 돌린 퍼징을 상시 가드로 둔다.

격자 테스트는 정한 좌표만 본다. 여기서는 시드를 고정한 무작위 입력(내용연수 2~60 전 범위,
이벤트 조합 포함)으로 "어떤 입력에도 성립해야 하는 성질" 세 가지를 건다:
  1. 원가 보존 — 매월 누계 + 장부가 = 그 시점 취득가액(원가 → +증가액 → −양도액).
  2. 결산월 이동 불변 — 임의 (결산월, 취득월)의 월별 벡터 == 표준형(12월 결산, M_std) 벡터.
  3. 분리자산 당기 == 전체 계산의 그 해 당기.
엔진이 거절하는 입력(ValueError)은 건너뛴다 — 거절 자체는 test_input_guards가 본다.
"""
import random

import pytest

from vcore import declining_balance, straight_line
from vcore.monthly_schedule import monthly_events
from vcore.projection import standard_acq_month
from vcore.separate_asset import schedule_separate_asset

_N = 400            # 파라미터당 무작위 건수
_ACQ_YEAR = 2020


def _ym(acq_month, offset):
    idx = _ACQ_YEAR * 12 + (acq_month - 1) + offset
    return idx // 12, idx % 12 + 1


def _random_case(rng):
    """(cost, life, acq_month, fye, inc 오프셋·금액, disp 오프셋·금액) — 이벤트는 각각 있을 수도 없을 수도."""
    cost = rng.choice([rng.randint(1_001, 50_000), rng.randint(1_000_000, 999_999_999)])
    life = rng.randint(2, 60)
    n = life * 12
    inc = (rng.randint(1, n + 6), rng.randint(1, cost)) if rng.random() < 0.6 else None
    disp = None
    if rng.random() < 0.7:
        lo = inc[0] if inc else 0                      # 양도는 증가 이후(같은 달 허용)
        basis = cost + (inc[1] if inc else 0)
        amount = None if rng.random() < 0.3 else rng.randint(1, basis)   # None = 전부양도
        disp = (rng.randint(lo, n + 12), amount)
    return cost, life, rng.randint(1, 12), rng.randint(1, 12), inc, disp


def _events(cost, life, acq_month, fye, inc, disp, declining):
    return monthly_events(
        cost, life, _ACQ_YEAR, acq_month, fye, declining,
        inc=None if inc is None else (inc[1], *_ym(acq_month, inc[0])),
        disp=None if disp is None else (disp[1], *_ym(acq_month, disp[0])))


@pytest.mark.parametrize("declining", [False, True])
def test_cost_is_conserved_every_month(declining):
    """누계 + 장부가는 취득가액 단계(원가, +증가, −양도)만 밟고, 상각액·잔액은 음수가 없다."""
    rng = random.Random(20261110 + declining)
    checked = 0
    for _ in range(_N):
        cost, life, acq_month, fye, inc, disp = case = _random_case(rng)
        try:
            cal = _events(*case, declining)
        except ValueError:
            continue
        checked += 1
        steps = [cost]
        if inc:
            steps.append(steps[-1] + inc[1])
        if disp and disp[1] is not None and disp[1] < steps[-1]:
            steps.append(steps[-1] - disp[1])
        at = 0
        for c in cal:
            assert c.amount >= 0 and c.acc >= 0 and c.book >= 0, f"음수 {case} {c}"
            while at < len(steps) - 1 and c.acc + c.book != steps[at]:
                at += 1                                 # 단계는 앞으로만 간다
            assert c.acc + c.book == steps[at], f"원가 보존 위반 {case} {c}"
    assert checked > _N // 2                            # 거절만 하다 끝나면 검사가 비어 있는 것


@pytest.mark.parametrize("declining", [False, True])
def test_fiscal_year_end_shift_is_invariant(declining):
    """임의 결산월의 월별 (상각액, 누계, 장부가) 벡터 == 표준형(12월 결산, M_std)의 벡터."""
    rng = random.Random(20261111 + declining)
    checked = 0
    for _ in range(_N):
        cost, life, acq_month, fye, inc, disp = case = _random_case(rng)
        m_std = standard_acq_month(fye, acq_month)
        try:
            got = _events(*case, declining)
        except ValueError:
            with pytest.raises(ValueError):             # 거절도 결산월과 무관해야 한다
                _events(cost, life, m_std, 12, inc, disp, declining)
            continue
        checked += 1
        std = _events(cost, life, m_std, 12, inc, disp, declining)
        assert [(c.amount, c.acc, c.book) for c in got] == \
               [(c.amount, c.acc, c.book) for c in std], f"결산월 이동 불변 위반 {case}"
    assert checked > _N // 2


@pytest.mark.parametrize("mod,declining", [(straight_line, False), (declining_balance, True)])
def test_separate_asset_current_equals_full_schedule(mod, declining):
    """전기말 누계를 넘겨 받은 분리자산의 당기 == 처음부터 계산한 스케줄의 그 해 (12월 결산)."""
    rng = random.Random(20261112 + declining)
    for _ in range(_N):
        cost = rng.randint(1_000_000, 999_999_999)
        life, acq_month = rng.randint(2, 60), rng.randint(1, 12)
        full = mod.schedule(cost, life, _ACQ_YEAR, acq_month, 12)
        i = rng.randrange(1, len(full))
        got = schedule_separate_asset(cost, life, _ACQ_YEAR, acq_month, full[i - 1].accumulated,
                                      full[i].fiscal_year, 12, declining)
        assert [(r.depreciation, r.accumulated, r.book_value) for r in got] == \
               [(full[i].depreciation, full[i].accumulated, full[i].book_value)], \
            f"분리자산 불일치 cost={cost} life={life} 취득월={acq_month} FY{full[i].fiscal_year}"
