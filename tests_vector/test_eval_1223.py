"""정밀평가 2026-12-23 — 입력 칸 하나가 틀렸는데 '일치'로 남는 구멍을 막는다 (INC-29).

전기말상각누계액은 읽기만 하고 대조하지 않아, 120건을 100만원씩 틀리게 적어도 전부 '일치'였다. 아래 격자는
표준 입력 양식의 **모든 칸**을 하나씩 틀리게 한다 — 칸이 새로 생기면 변형을 정하기 전까지 실패한다.
"""
import openpyxl
import pytest

from depverify import api
from depverify.__main__ import main
from depverify.explain import explain
from depverify.reader import read_ledger
from depverify.standard_form import COLUMNS
from depverify.verdict import verify_all, verify_asset

from tests_vector.test_depverify import _asset, _disposed, _final_year
from tests_vector.test_depverify_completeness import _asset_row, _write
from tests_vector.test_douzone_adapter import _sw_row
from tests_vector.test_standard_form import _read, _row, _set, _write_form

# ── 모든 입력 칸 × 자산 종류: 틀린 값이 '일치'로 남지 않는다 ─────────────────────

KINDS = {
    "정액": {},
    "정률": dict(method="정률법", acq_y=2024, cost=10_000_000, prev_acc=4_510_000,
               exp_dep=2_475_990, exp_acc=6_985_990, exp_bk=3_014_010),
    "무형": dict(account="소프트웨어", intang=True),
    "개발비": dict(account="개발비", intang=True, life=3, cost=36_000_000, acq_y=2024, prev_acc=12_000_000,
                exp_dep=12_000_000, exp_acc=24_000_000, exp_bk=12_000_000),
    "양도": dict(disposed=True, disp_y=2025, disp_m=6, exp_dep=1_200_000, exp_acc=8_400_000, exp_bk=0),
    "비망보유": dict(acq_y=2015, prev_acc=11_999_000, exp_dep=0, exp_acc=11_999_000, exp_bk=1000),
}


def _plus(n):
    return lambda v: (v or 0) + n


WRONG = {
    "life": _plus(1), "cost": _plus(1_000_000), "prev_acc": _plus(1), "capex": _plus(1),
    "exp_dep": _plus(1), "exp_acc": _plus(1), "exp_bk": _plus(1),
    "acq_date": lambda v: v[:5] + "03-01",
    "disp_date": lambda v: "2025-07-15" if v else "2025-06-15",
    "method": lambda v: "정률법" if v == "정액법" else "정액법",
}
# 틀려도 금액이 달라지지 않는 칸 — 이유를 적은 것만 뺀다
NOT_AMOUNT = {"asset_code": "식별용", "asset_name": "식별용",
              "account": "판별 규칙은 test_standard_form", "kind": "정액 유형·무형은 같은 별표4 식"}
# 내용연수가 끝나 비망가로 남은 자산은 이 칸들이 당기 금액을 바꾸지 않는다
NO_EFFECT = {("비망보유", "life"), ("비망보유", "acq_date"), ("비망보유", "method")}


def _status(tmp_path, row):
    (_, v), = api.run(_write_form(tmp_path, [row]), 2025).result.items
    return v.status


def test_every_form_column_has_a_declared_perturbation():
    assert set(WRONG) | set(NOT_AMOUNT) == set(COLUMNS)


@pytest.mark.parametrize("kind", KINDS)
def test_no_single_wrong_cell_is_called_a_match(tmp_path, kind):
    assert _status(tmp_path, _row(**KINDS[kind])) == "일치"
    for key, wrong in WRONG.items():
        if (kind, key) in NO_EFFECT:
            continue
        row = _row(**KINDS[kind])
        i = list(COLUMNS).index(key)
        row[i] = wrong(row[i])
        assert _status(tmp_path, row) != "일치", f"{kind}: {COLUMNS[key][0]} 칸이 틀렸는데 일치"


# ── 전기말누계 + 당기상각 = 당기말누계 ────────────────────────────────────────

def test_broken_roll_forward_is_unverifiable_with_the_gap():
    v = verify_asset(_asset(prev_acc=5_200_000))
    assert v.status == "검증불능" and v.reason.startswith("누계연결불일치") and "+1,000,000" in v.reason
    assert "전기" in explain(v.status, v.reason)


def test_douzone_row_wrong_in_both_prior_columns_is_caught(tmp_path):
    """전기말누계·전기말장부가가 같이 틀리면 항등식 판별을 통과한다 — 종전엔 '일치'였다."""
    row = _asset_row("비품", 12_000_000, 5_200_000, 2_400_000, 6_600_000, 5_400_000)
    assert row["전기말장부가액"] == 6_800_000
    r = api.run(_write(tmp_path, [row]), 2024)
    (_, v), = r.result.items
    assert v.reason.startswith("누계연결불일치") and r.exit_code == 1


def test_real_difference_keeps_its_amounts():
    """이미 '차이'인 행은 금액(Δ)이 더 쓸모 있다 — 검증불능으로 덮지 않는다."""
    v = verify_asset(_asset(exp_dep=2_400_500))
    assert v.status == "차이" and v.d_dep == -500


def test_roll_forward_gap_within_tolerance_is_tolerance_not_match():
    v = verify_asset(_asset(prev_acc=4_200_003), tolerance=5)
    assert v.status == "허용차" and "+3" in v.note
    assert verify_asset(_asset(prev_acc=4_200_006), tolerance=5).status == "검증불능"
    # Δ는 허용차 안인데 전기말누계가 크게 틀린 행도 허용차로 넘기지 않는다
    assert verify_asset(_asset(exp_dep=2_400_001, prev_acc=5_200_000), tolerance=5).status == "검증불능"


def test_carry_gap_allowance_is_unchanged():
    assert verify_asset(_final_year(prev_acc=11_400_002, exp_dep=598_998)).status == "허용차"


# ── 처분일·상각방법·결산월 ────────────────────────────────────────────────

@pytest.mark.parametrize("fye, disp, status", [(12, (2025, 1), "검증불능"), (12, (2024, 6), "일치")])
def test_disposal_after_fiscal_year_end_is_unverifiable(fye, disp, status):
    v = verify_asset(_disposed(fye=fye, disp_y=disp[0], disp_m=disp[1]))
    assert v.status == status
    if status == "검증불능":
        assert "처분" in v.reason and "FY2024" in v.reason


def test_disposal_after_a_non_december_closing_month_is_unverifiable():
    v = verify_asset(_disposed(fye=3, disp_y=2024, disp_m=4))
    assert v.status == "검증불능" and "처분" in v.reason


def test_declining_intangible_is_not_silently_recomputed_as_straight_line():
    v = verify_asset(_asset(intang=True, method="정률법", account="소프트웨어"))
    assert v.status == "검증불능" and v.reason.startswith("무형정률법")


@pytest.mark.parametrize("fye", [0, 13])
def test_closing_month_out_of_range_is_a_usage_error(tmp_path, capsys, fye):
    path = _write_form(tmp_path, [_row()])
    with pytest.raises(api.UsageError, match="1~12"):
        api.run(path, 2025, fye=fye)
    assert main([path, "--fy", "2025", "--fye", str(fye)]) == 2
    assert "계약 위반" not in capsys.readouterr().err


# ── 상각비비교 시트 주석 ──────────────────────────────────────────────────

def test_compare_sheet_note_matches_what_it_shows(tmp_path):
    """판정한 무형은 진짜 누계, 판정하지 못한 행은 대장 원문 — 주석이 그대로 말한다."""
    path = _write(tmp_path, [_sw_row(), _sw_row(자산명="폐기SW", 구분="폐기")])
    out = api.run(path, 2025).write_report(str(tmp_path / "r.xlsx"))
    rows = list(openpyxl.load_workbook(out)["상각비비교"].iter_rows(values_only=True))
    by = {r[2]: r for r in rows if r[2]}
    assert by["소프트웨어"][12] == 4_500_000 and by["폐기SW"][12] == 1_200_000
    notes = " ".join(str(r[0]) for r in rows if r[0])
    assert "대장의 표시 방식 그대로" not in notes
    assert "전기말상각누계액을 더한" in notes and "검증불능 행" in notes
    assert "부호가 반대" in notes                       # 자산별 시트의 Δ = 재계산 − 회사


# ── 변이 검사에서 살아남은 가드 5곳 ──────────────────────────────────────────

def test_form_with_duplicate_column_is_refused(tmp_path):
    def dup(wb):
        ws = wb.active
        ws.cell(row=1, column=len(COLUMNS) + 1, value="취득원가")
    with pytest.raises(api.UsageError, match="중복 열"):
        api.run(_write_form(tmp_path, [_row()], extra=dup), 2025)


def test_form_row_with_unreadable_amount_makes_control_unreliable(tmp_path):
    _, _, _, c = _read(tmp_path, [_row(), _set(_row(), "당기상각비", None)], total=(4_800_000, 19_200_000, 4_800_000))
    assert c.rows_unsummed == 1 and not c.reliable and "1건이 합에서 빠져" in c.message()


def test_form_total_row_with_unreadable_amount_fails(tmp_path):
    r = api.run(_write_form(tmp_path, [_row()], total=("이백사십만", 9_600_000, 2_400_000)), 2025)
    assert r.control.status == "해석 불가" and r.exit_code == 1


def test_form_unverifiable_row_keeps_company_amounts(tmp_path):
    (partial, _), = _read(tmp_path, [_set(_row(), "당기증가액", 500_000)])[1]
    assert (partial["exp_dep"], partial["exp_acc"], partial["exp_bk"]) == (2_400_000, 9_600_000, 2_400_000)


def test_douzone_carried_asset_with_current_addition_is_unverifiable(tmp_path):
    row = _asset_row("비품", 12_000_000, 4_200_000, 2_400_000, 6_600_000, 5_400_000, 신규취득및증가=1_000_000)
    assets, unreadable, _, _ = read_ledger(_write(tmp_path, [row]), 2025)
    assert assets == [] and unreadable[0][1].startswith("스코프외-당기증가조합")
    assert verify_all(assets, unreadable=unreadable).counts()["검증불능"] == 1


# ── 설명서가 코드와 같은 말을 한다 ───────────────────────────────────────────

def test_quickstart_agrees_with_the_report(tmp_path):
    import os
    from depverify.reader import REQUIRED_COLUMNS
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, "docs", "QUICKSTART.md"), encoding="utf-8") as f:
        text = f.read()
    v = verify_asset(_asset(exp_dep=2_500_000))          # 회사가 100,000 많이 상각
    assert v.d_dep < 0 and "재계산값 − 회사값" in text and "회사값 − 재계산값**입니다" not in text
    out = api.run(_write_form(tmp_path, [_row()]), 2025).write_report(str(tmp_path / "r.xlsx"))
    sheets = openpyxl.load_workbook(out).sheetnames
    assert f"보고서 {len(sheets)}개 시트" in text and all(f"| **{s}** |" in text for s in sheets)
    table = text[text.index(f"필수 {len(REQUIRED_COLUMNS)}개 키"):text.index("선택 키")]
    assert all(f"| `{k}` |" in table for k in REQUIRED_COLUMNS)
