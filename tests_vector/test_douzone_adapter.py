"""더존 어댑터 환산 — 대장 표시 규약은 어댑터에서 표준 뜻으로 바뀌고, 판정에는 규약이 없다 (입력 일반화 2단계, 다-4).

더존은 무형자산(직접상각)의 '당기말상각누계액' 칸에 당기분만 싣는다(실측 14행 전부 = 당기상각비범위액).
어댑터는 전기말누계를 더해 진짜 누계로 환산하고 원문을 exp_acc_ledger에 남긴다.
"""
from depverify.reader import douzone_to_standard, read_ledger
from depverify.record import check_record
from depverify.report import _rows
from depverify.verdict import verify_all, verify_asset

from tests_vector.test_depverify_completeness import _asset_row, _write

# 소프트웨어 6,000,000 / 5년 / 2022-04 취득, FY2025: 전기말누계 = 9+12+12 = 33개월 = 3,300,000
# 당기 1,200,000 → 진짜 누계 4,500,000, 장부 1,500,000. 더존 누계 칸 원문 = 1,200,000(당기분)
SW = dict(계정과목="소프트웨어", 기초가액=2_700_000, 전기말장부가액=2_700_000)


def _sw_row(**over):
    row = _asset_row("소프트웨어", 0, 3_300_000, 1_200_000, 1_200_000, 1_500_000, **SW)
    row.update(over)
    return row


def test_intangible_accumulated_is_converted_and_raw_kept(tmp_path):
    assets, unreadable, _, _ = read_ledger(_write(tmp_path, [_sw_row()]), 2025)
    assert unreadable == []
    (a,) = assets
    check_record(a)
    assert a["cost"] == 6_000_000
    assert (a["exp_acc"], a["exp_acc_ledger"]) == (4_500_000, 1_200_000)
    assert verify_asset(a).status == "일치"


def test_tangible_is_not_converted(tmp_path):
    row = _asset_row("비품", 12_000_000, 4_200_000, 2_400_000, 6_600_000, 5_400_000)
    (a,), _, _, _ = read_ledger(_write(tmp_path, [row]), 2025)
    assert a["exp_acc"] == 6_600_000 and "exp_acc_ledger" not in a


def test_intangible_row_breaking_the_display_rule_stops(tmp_path):
    """누계 칸이 당기분이 아니면(예: 진짜 누계를 적음) 더존 규약으로 읽을 수 없다 — 이중 가산하지 않는다."""
    assets, unreadable, _, _ = read_ledger(_write(tmp_path, [_sw_row(당기말상각누계액=4_500_000)]), 2025)
    assert assets == []
    (_, why), = unreadable
    assert why.startswith("표시규약불일치")


def test_verdict_has_no_intangible_display_rule():
    """표준 뜻으로 담긴 레코드면 무형·유형이 같은 식으로 판정된다(개발비가 아닌 정액 무형 = 별표4 정액).

    판정에 더존 표시 규약이 남아 있으면 같은 수치에서 무형만 다른 Δ가 나온다.
    """
    cases = [
        dict(exp_dep=1_200_000, exp_acc=4_500_000, exp_bk=1_500_000, prev_acc=3_300_000),  # 일치
        dict(exp_dep=1_200_000, exp_acc=4_400_000, exp_bk=1_600_000, prev_acc=3_200_000),  # 승계차
        dict(exp_dep=0, exp_acc=5_999_000, exp_bk=1000, prev_acc=5_999_000, fy=2030),        # 비망 유지
        dict(exp_dep=600_000, exp_acc=3_900_000, exp_bk=0, prev_acc=3_300_000,
             disposed=True, disp_y=2025, disp_m=6),                                          # 양도
    ]
    for c in cases:
        base = {"fy": 2025, "fye": 12, "cost": 6_000_000, "life": 5, "method": "정액법",
                "acq_y": 2022, "acq_m": 4, "disposed": False, "account": "비품",
                "asset_code": "1", "asset_name": "x", **c}
        tang, intang = verify_asset({**base, "intang": False}), verify_asset({**base, "intang": True})
        assert tang == intang, c


def test_merger_year_intangible_is_unverifiable_next_year_is_not():
    a = {"fy": 2025, "fye": 12, "intang": True, "cost": 6_000_000, "life": 5, "method": "정액법",
         "acq_y": 2022, "acq_m": 4, "disposed": False, "prev_acc": 3_300_000,
         "exp_dep": 1_200_000, "exp_acc": 4_500_000, "exp_bk": 1_500_000, "account": "소프트웨어"}
    v = verify_asset({**a, "merger": (2025, 6)})
    assert v.status == "검증불능" and "무형 합병연도" in v.reason
    assert "합병" not in verify_asset({**a, "merger": (2024, 6)}).reason


def test_report_shows_raw_ledger_value_for_converted_rows(tmp_path):
    row_t = _asset_row("비품", 12_000_000, 4_200_000, 2_400_000, 6_600_000, 5_400_000)
    assets, _, _, _ = read_ledger(_write(tmp_path, [_sw_row(), row_t]), 2025)
    rows = {r[4]: r for r in _rows(verify_all(assets))}
    assert "대장 칸 원문 1,200,000원(당기분)" in rows["소프트웨어"][1]
    assert "원문" not in rows["비품"][1]


def test_conversion_is_idempotent_guarded():
    """이미 환산한 레코드를 다시 넣으면 누계 칸 ≠ 당기분이라 멈춘다 — 조용한 이중 가산이 없다."""
    a = {"intang": True, "disposed": False, "exp_dep": 1_200_000, "exp_acc": 1_200_000, "prev_acc": 3_300_000}
    assert douzone_to_standard(a) is None and a["exp_acc"] == 4_500_000
    assert douzone_to_standard(a).startswith("표시규약불일치")
