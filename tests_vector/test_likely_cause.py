"""'차이' 원인 추정(depverify/diagnose.py) — 맞아떨어질 때만 말하고, 판정·Δ는 바꾸지 않는다."""
import random

import pytest

from depverify import api
from depverify.verdict import verify_asset
from vcore.capex import schedule_with_increase
from vcore.declining_balance import schedule as db
from vcore.straight_line import schedule as sl

from tests_vector.test_standard_form import _row, _write_form

C = 100_000_000


def _a(dep, prev, life=5, cost=C, method="정액법", acq=(2022, 1), fy=2024, **over):
    a = dict(fy=fy, fye=12, intang=False, cost=cost, life=life, method=method, acq_y=acq[0], acq_m=acq[1],
             prev_acc=prev, disposed=False, exp_dep=dep, exp_acc=prev + dep, exp_bk=cost - prev - dep,
             account="기계장치", asset_code="1", asset_name="자산")
    a.update(over)
    return a


def _note(a):
    v = verify_asset(a)
    assert v.status == "차이"
    return v.note


@pytest.mark.parametrize("life", [6, 7, 15, 30])
def test_one_over_n_ledger(life):
    y = C // life
    assert f"1/{life}" in _note(_a(y, 2 * y, life))


def test_one_over_n_with_monthly_truncation():
    """월 상각액을 원 미만 절사해 쌓는 회사도 같은 계산으로 본다."""
    m = C // 7 // 12
    assert "1/7" in _note(_a(12 * m, 18 * m, 7, acq=(2022, 7)))


def test_byeolpyo4_on_an_account_that_should_be_one_over_n():
    n = _note(_a(33_300_000, 0, 3, acq=(2025, 1), fy=2025, intang=True, account="기타무형자산"))
    assert "별표4 상각률" in n and "§26①6·9" in n


def test_skipped_year_straight_line():
    n = _note(_a(20_000_000, 20_000_000))
    assert "약 1년분" in n and "20,000,000원" in n


def test_skipped_year_still_depreciating_after_life():
    """5년 자산이 한 해를 건너뛰어 6년째에 마지막 상각을 한다."""
    assert "약 1년분" in _note(_a(19_999_000, 80_000_000, acq=(2019, 1)))


def test_skipped_year_declining():
    book = C - 45_100_000
    assert "전기 이전" in _note(_a(book * 451 // 1000, 45_100_000, method="정률법"))


def test_prior_over_depreciation():
    assert "더 상각" in _note(_a(20_000_000, 50_000_000))


def test_prior_capex_statutory_formula():
    """2023년 자본적지출 5천만 — 문언식((원가+증가액) × 상각률)."""
    assert "자본적지출" in _note(_a(30_000_000, 50_000_000, cost=150_000_000))


def test_prior_capex_remaining_life_formula():
    """같은 자산을 이 엔진(잔여 내용연수 배분) 식으로 상각한 대장."""
    r = {x.fiscal_year: x for x in schedule_with_increase(C, 5, 2022, 1, 50_000_000, 2023, 7)}
    n = _note(_a(r[2024].depreciation, r[2023].accumulated, cost=150_000_000))
    assert "남은 내용연수(36개월)" in n and "자본적지출" in n


def test_no_current_year_charge():
    assert "계상하지 않은" in _note(_a(0, 40_000_000))


def test_disposed_asset_with_skipped_year():
    assert "약 1년분" in _note(_a(10_000_000, 20_000_000, disposed=True, disp_y=2024, disp_m=6, exp_bk=0))


def test_unexplained_difference_stays_silent():
    """짚이는 계산이 없으면 말하지 않는다 — 무작위로 틀린 당기 상각비 2,000건."""
    rnd = random.Random(1223)
    spoke = []
    for _ in range(2000):
        life, method = rnd.choice([3, 5, 6, 8, 10, 20, 30]), rnd.choice(["정액법", "정률법"])
        acq = (rnd.choice([2022, 2023, 2024]), rnd.randint(1, 12))
        row = {r.fiscal_year: r for r in (db if method == "정률법" else sl)(C, life, *acq)}.get(2024)
        if row is None or row.depreciation < 100_000:
            continue
        a = _a(row.depreciation + rnd.choice([-1, 1]) * rnd.randint(200_000, 900_000),
               row.accumulated - row.depreciation, life, method=method, acq=acq)
        v = verify_asset(a)
        assert v.status == "차이" and v.d_dep == row.depreciation - a["exp_dep"]
        if v.note:
            spoke.append((life, method, acq, v.note))
    assert spoke == []


def test_too_small_to_tell_the_rates_apart():
    """소액이라 별표4와 1/n의 차이가 끝수 허용폭만 하면 1/n이라고 말하지 않는다(3,320 / 3,333, 회사 3,325)."""
    assert _note(_a(3_325, 0, 6, cost=20_000, acq=(2024, 1))) == ""


def test_written_down_to_zero_is_not_blamed_on_the_rate():
    """비망가 1,000원까지 상각한 대장 — 상각률은 별표4 그대로라 상각률 탓으로 적지 않는다."""
    assert _note(_a(17_000_000, 83_000_000, 6, acq=(2019, 1))) == ""


def test_wrong_prior_and_wrong_charge_stays_silent():
    """전기 누계도 당기 상각비도 어느 계산과 맞지 않으면 말하지 않는다."""
    assert _note(_a(21_234_567, 30_000_000)) == ""


def test_matching_asset_has_no_note():
    assert verify_asset(_a(20_000_000, 40_000_000)).note == ""


def test_note_reaches_summary_and_screen(tmp_path):
    path = _write_form(tmp_path, [_row(account="기계장치", cost=C, life=5, acq_y=2022, acq_m=1, prev_acc=20_000_000,
                            exp_dep=20_000_000, exp_acc=40_000_000, exp_bk=60_000_000, asset_name="선반")])
    r = api.run(path, 2024)
    assert r.exit_code == 1
    assert "약 1년분" in r.summary() and "약 1년분" in r.to_dict()["rows"][0]["사유/비고"]
