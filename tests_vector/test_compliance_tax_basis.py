"""적법성 점검 확대(2026-12-23) — 계산은 맞지만 세법 기준과 다른 자산을 '확인할 자산'으로 올린다. 판정은 바꾸지 않는다."""
import openpyxl
import pytest

from depverify import api
from depverify.compliance import BUILDING_LIFE, CHECKED, check_all, check_tax_basis, summary_lines
from depverify.verdict import verify_asset
from vcore.declining_balance import schedule as db
from vcore.straight_line import schedule as sl

from tests_vector.test_standard_form import _row, _write_form


def _a(account, life, method="정액법", intang=False, acq=(2024, 1), fy=2025, **over):
    row = {r.fiscal_year: r for r in (db if method == "정률법" else sl)(100_000_000, life, *acq)}[fy]
    a = dict(fy=fy, fye=12, intang=intang, cost=100_000_000, life=life, method=method, acq_y=acq[0], acq_m=acq[1],
             prev_acc=row.accumulated - row.depreciation, disposed=False, exp_dep=row.depreciation,
             exp_acc=row.accumulated, exp_bk=row.book_value, account=account, asset_code="1", asset_name="자산")
    a.update(over)
    return a


@pytest.mark.parametrize("asset,issue", [
    (_a("건물", 20, "정률법"), "건축물 정률법"),
    (_a("구축물", 20, "정률법"), "건축물 정률법"),
    (_a("건물", 5), "내용연수범위 밖"),
    (_a("건물", 28), "내용연수범위 밖"),
    (_a("비품", 20), "내용연수범위 밖"),
    (_a("비품", 7), "내용연수범위 밖"),
    (_a("공구와기구", 3), "내용연수범위 밖"),
    (_a("기계장치", 30), "내용연수범위 밖"),
    (_a("토지", 40), "상각하지 않는 자산에 상각비 계상"),
    (_a("건설중인자산", 5), "상각하지 않는 자산에 상각비 계상"),
    (_a("특허권", 5, intang=True), "무형자산 법정 내용연수와 다름"),
    (_a("영업권(합병)", 10, intang=True), "무형자산 법정 내용연수와 다름"),
    (_a("프랜차이즈", 3, intang=True), "유사 무형자산(1/n 상각) 해당 여부"),
    (_a("주파수이용권", 10, intang=True), "사용기간 균등 상각 대상 무형자산"),
])
def test_flagged_but_verdict_unchanged(asset, issue):
    assert verify_asset(asset).status == "일치"          # 재계산은 통과한다 — 이 점검이 필요한 이유
    assert [f.issue for f in check_tax_basis([asset])] == [issue]


@pytest.mark.parametrize("asset", [
    _a("건물", 20), _a("건물", 40), _a("건물", 10), _a("건물부속설비", 5), _a("구축물", 20),
    _a("비품", 5), _a("비품", 4), _a("비품", 6, "정률법"), _a("기계장치", 8, "정률법"), _a("시설장치", 5),
    _a("토지", 40, exp_dep=0), _a("비품", 20, exp_dep=0),
    _a("특허권", 7, intang=True), _a("영업권", 5, intang=True), _a("산업재산권", 5, intang=True),
    _a("산업재산권", 7, intang=True), _a("광업권", 20, intang=True),
    _a("특허권", 10, intang=True, acq=(2015, 3), fy=2024),          # 개정 전 10년
    _a("프랜차이즈", 5, intang=True), _a("소프트웨어", 3, intang=True), _a("개발비", 3, intang=True), _a("기타무형자산", 3, intang=True),
    _a("프랜차이즈", 3, intang=True, fy=2024),                       # 2025년 개정 전 사업연도
    _a("", 20),                                                      # 계정과목을 모르면 추측하지 않는다
])
def test_not_flagged(asset):
    assert check_tax_basis([asset]) == []


def test_patent_acquired_after_2015_amendment_needs_seven_years():
    assert check_tax_basis([_a("특허권", 10, intang=True, acq=(2015, 4), fy=2024)])


def test_building_range_is_the_union_of_byeolpyo5():
    assert (min(BUILDING_LIFE), max(BUILDING_LIFE)) == (8, 50)
    assert not BUILDING_LIFE & {7, 13, 14, 26, 29, 51}


def test_vehicle_is_reported_once():
    """차량은 업무용승용차 점검이 본다 — 같은 자산을 내용연수범위로 또 올리지 않는다."""
    assert len(check_all([_a("차량운반구", 8, exp_dep=1_000_000)])) == 1


def test_clean_summary_names_what_was_checked():
    line, = summary_lines([])
    assert CHECKED in line and "확인할 후보 없음" in line


def test_reaches_report_and_screen(tmp_path):
    """양식 → 실행 → 요약·화면·보고서까지. 종료코드는 바뀌지 않는다(판정이 아니다)."""
    a = _a("건물", 20, "정률법")
    path = _write_form(tmp_path, [_row(**{k: a[k] for k in ("account", "intang", "cost", "life", "method", "acq_y", "acq_m",
                                                "prev_acc", "exp_dep", "exp_acc", "exp_bk", "asset_name")})])
    r = api.run(path, 2025)
    assert r.exit_code == 0 and r.result.counts()["일치"] == 1
    assert any("건축물 정률법" in x for x in r.to_dict()["compliance"]["lines"])
    out = tmp_path / "r.xlsx"
    r.write_report(str(out))
    cells = [c for row in openpyxl.load_workbook(out)["적법성점검"].iter_rows(values_only=True) for c in row if c]
    assert "건축물 정률법" in cells and any(CHECKED in str(c) for c in cells)
