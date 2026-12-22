"""표준 입력 양식 — 더존 외 대장을 옮겨 적어 검증하는 양식 (입력 일반화 3단계, 다-4).

골든: 더존 대장(A사 골든 99건)을 표준 레코드로 읽어 양식에 옮겨 적고 다시 검증하면 더존 경로와 판정·Δ가 같다.
양식은 표준 레코드의 뜻을 그대로 적으므로, 어긋나면 어느 한쪽 어댑터의 결함이다.
"""
import json
import os
import subprocess
import sys

import openpyxl
import pytest

import verify_ledger
from depverify import api
from depverify.reader import douzone_to_standard, read_ledger
from depverify.standard_form import (COLUMNS, DATA_SHEET, FORM_NAME, HEADERS, GUIDE_SHEET, is_standard_form,
                                     read_standard, write_template)
from depverify.verdict import verify_all

from tests_vector.test_depverify_completeness import _asset_row, _write

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_GOLDEN = os.path.join(ROOT, "tests_vector", "fixtures", "douzone_golden_a.json")


def _form_row(a: dict) -> list:
    """표준 레코드 → 양식 한 행 (어댑터의 역방향 — 사람이 옮겨 적는 일을 흉내 낸다)."""
    cell = {
        "asset_code": a.get("asset_code"), "asset_name": a.get("asset_name"),
        "account": a.get("account") or ("소프트웨어" if a["intang"] else "비품"),
        "kind": "무형" if a["intang"] else "유형", "method": a.get("method", "정액법"),
        "life": a["life"], "acq_date": f"{a['acq_y']}-{a['acq_m']:02d}-01", "cost": a["cost"],
        "prev_acc": a["prev_acc"], "capex": None,
        "disp_date": f"{a['disp_y']}-{a['disp_m']:02d}-15" if a["disposed"] else None,
        "exp_dep": a["exp_dep"], "exp_acc": a["exp_acc"], "exp_bk": a["exp_bk"],
    }
    return [cell[k] for k in COLUMNS]


def _write_form(tmp_path, rows, name="양식_20251231.xlsx", total=None, extra=None):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = DATA_SHEET
    ws.append(HEADERS)
    for r in rows:
        ws.append(r)
    if total is not None:
        line = [None] * len(HEADERS)
        line[HEADERS.index("자산명")] = "합 계"
        for h, v in zip(("당기상각비", "당기말상각누계액", "당기말장부가액"), total):
            line[HEADERS.index(h)] = v
        ws.append(line)
    if extra:
        extra(wb)
    path = tmp_path / name
    wb.save(path)
    return str(path)


def _row(**over):
    a = {"asset_code": "1", "asset_name": "책상", "account": "비품", "intang": False, "method": "정액법",
         "life": 5, "acq_y": 2022, "acq_m": 1, "cost": 12_000_000, "prev_acc": 7_200_000,
         "disposed": False, "exp_dep": 2_400_000, "exp_acc": 9_600_000, "exp_bk": 2_400_000}
    a.update(over)
    return _form_row(a)


def _set(row, header, value):
    row[HEADERS.index(header)] = value
    return row


# ── 골든: 더존 경로 = 표준 양식 경로 ─────────────────────────────────────────

@pytest.mark.parametrize("fy", [2022, 2024, 2025])
def test_ledger_a_golden_transcribed_into_form_gives_same_verdicts(tmp_path, fy):
    with open(_GOLDEN, encoding="utf-8") as f:
        raw = [a for a in json.load(f) if a["fy"] == fy]
    records = []
    for i, a in enumerate(raw):
        a = {**a, "fye": 12, "method": "정액법", "account": "", "asset_code": str(i), "asset_name": f"자산{i}"}
        assert douzone_to_standard(a) is None
        records.append(a)
    expected = [(v.status, v.d_dep, v.d_acc, v.d_bk, v.note) for _, v in verify_all(records).items]

    r = api.run(_write_form(tmp_path, [_form_row(a) for a in records]), fy)
    got = [(v.status, v.d_dep, v.d_acc, v.d_bk, v.note) for _, v in r.result.items]
    assert r.meta["대장 형식"] == FORM_NAME
    assert got == expected and len(got) == len(raw)


@pytest.mark.parametrize("fy", [2022, 2024, 2025])
def test_real_ledger_transcribed_into_form_gives_same_verdicts(tmp_path, fy):
    """실대장(로컬 전용) — 계정과목·자산명까지 실제 값으로 옮겨 적는다."""
    path = verify_ledger.ledger_path(fy)
    if path is None:
        pytest.skip(f"{fy} 결산 대장 xlsx 없음 (로컬 전용 데이터)")
    douzone = api.run(path, fy)
    assets, _, _, _ = read_ledger(path, fy)
    form = api.run(_write_form(tmp_path, [_form_row(a) for a in assets]), fy)
    def key(r):
        return [(a["asset_name"], v.status, v.d_dep, v.d_acc, v.d_bk) for a, v in r.result.items]
    assert key(form) == key(douzone)


# ── 양식 알아보기 ─────────────────────────────────────────────────────────

def test_template_is_recognised_and_guide_sheet_is_not_a_ledger(tmp_path):
    path = str(tmp_path / "빈양식.xlsx")
    write_template(path)
    wb = openpyxl.load_workbook(path)
    assert wb.sheetnames == [DATA_SHEET, GUIDE_SHEET]
    assert is_standard_form([c.value for c in wb[DATA_SHEET][1]])
    info = api.inspect(path)
    assert [(s["name"], s["is_ledger"], s["form"]) for s in info["sheets"]] == [
        (DATA_SHEET, True, FORM_NAME), (GUIDE_SHEET, False, None)]
    guide = {r[0]: r[2] for r in wb[GUIDE_SHEET].iter_rows(min_row=2, values_only=True) if r[0] in HEADERS}
    assert set(guide) == set(HEADERS) and all(guide.values())


def test_template_command_writes_file(tmp_path):
    out = tmp_path / "양식.xlsx"
    subprocess.run([sys.executable, "-m", "depverify.standard_form", str(out)], cwd=ROOT, check=True,
                   capture_output=True)
    assert is_standard_form([c.value for c in openpyxl.load_workbook(out)[DATA_SHEET][1]])


def test_douzone_ledger_is_still_read_as_douzone(tmp_path):
    path = _write(tmp_path, [_asset_row("책상", 12_000_000, 4_200_000, 2_400_000, 6_600_000, 5_400_000)])
    assert api.run(path, 2025).meta["대장 형식"] == "더존 고정자산관리대장"


def test_missing_one_column_is_not_the_form(tmp_path):
    """열 하나라도 빠지면 양식이 아니다 — 빠진 열(예: 처분일)을 공란으로 읽으면 처분 자산이 보유로 계산된다."""
    def drop(wb):
        wb[DATA_SHEET].delete_cols(HEADERS.index("처분일") + 1)
    path = _write_form(tmp_path, [_row()], extra=drop)
    with pytest.raises(api.UsageError, match="표준 입력 양식에 옮겨 적으세요"):
        api.run(path, 2025)


def test_headers_of_both_forms_are_refused(tmp_path):
    def add_douzone(wb):
        ws = wb[DATA_SHEET]
        for i, h in enumerate(["Code.1", "취득일자", "기초가액", "신규취득및증가", "연수", "상감법",
                               "당기상각비범위액", "구분", "양도/폐기일"], start=len(HEADERS) + 1):
            ws.cell(row=1, column=i, value=h)
    with pytest.raises(api.UsageError, match="둘 다로 읽힙니다"):
        api.run(_write_form(tmp_path, [_row()], extra=add_douzone), 2025)


def test_mapping_is_refused_for_the_form(tmp_path):
    with pytest.raises(api.UsageError, match="--mapping은"):
        api.run(_write_form(tmp_path, [_row()]), 2025, mapping={"life": "내용연수"})


def test_second_ledger_sheet_of_either_form_must_be_chosen(tmp_path):
    def add_sheet(wb):
        ws = wb.create_sheet("둘째")
        ws.append(HEADERS)
    path = _write_form(tmp_path, [_row()], extra=add_sheet)
    with pytest.raises(api.UsageError, match="둘째"):
        api.run(path, 2025)
    assert api.run(path, 2025, sheet=DATA_SHEET).other_sheets == ["둘째"]


# ── 행 해석 ───────────────────────────────────────────────────────────────

def _read(tmp_path, rows, **kw):
    return read_standard(_write_form(tmp_path, rows, **kw), 2025)


def test_held_and_disposed_and_new_assets_verify(tmp_path):
    rows = [
        _row(),                                                                   # 보유
        _row(asset_name="의자", acq_y=2025, acq_m=7, cost=2_400_000, prev_acc=0,
             exp_dep=240_000, exp_acc=240_000, exp_bk=2_160_000),                 # 당기 취득
        _row(asset_name="복합기", disposed=True, disp_y=2025, disp_m=6,
             exp_dep=1_200_000, exp_acc=8_400_000, exp_bk=0),                     # 6월 처분
    ]
    assets, unreadable, _, control = _read(tmp_path, rows)
    assert unreadable == [] and control.status == "대사 불가"
    assert [v.status for _, v in verify_all(assets).items] == ["일치", "일치", "일치"]
    assert assets[2]["disposed"] and (assets[2]["disp_y"], assets[2]["disp_m"]) == (2025, 6)


def test_intangible_uses_true_accumulated_and_development_cost_by_account(tmp_path):
    rows = [
        _row(asset_name="소프트웨어", account="소프트웨어", intang=True, cost=6_000_000, acq_m=4,
             prev_acc=3_300_000, exp_dep=1_200_000, exp_acc=4_500_000,
             exp_bk=1_500_000, acq_y=2022),
        _row(asset_name="개발", account="개발비", intang=True, life=3, cost=36_000_000, acq_y=2024, acq_m=1,
             prev_acc=12_000_000, exp_dep=12_000_000, exp_acc=24_000_000, exp_bk=12_000_000),
    ]
    assets, unreadable, _, _ = _read(tmp_path, rows)
    assert unreadable == [] and "exp_acc_ledger" not in assets[0]
    assert [v.status for _, v in verify_all(assets).items] == ["일치", "일치"]


@pytest.mark.parametrize("header, value, code", [
    ("당기증가액", 500_000, "스코프외-당기증가"),
    ("자산구분", "기타", "필드결손"),
    ("상각방법", "생산량비례법", "스코프외-상각방법"),
    ("취득원가", 1_000_000.5, "비정수셀"),
    ("취득일", 20220101, "모호한날짜셀"),
    ("취득일", "01/02/2022", "모호한날짜셀"),
    ("당기상각비", None, "필드결손"),
    ("계정과목", "소프트웨어", "판별충돌"),               # 유형인데 무형 계정
])
def test_unreadable_rows_are_classified_not_dropped(tmp_path, header, value, code):
    assets, unreadable, _, _ = _read(tmp_path, [_set(_row(), header, value)])
    assert assets == []
    (_, why), = unreadable
    assert why.startswith(code), why


@pytest.mark.parametrize("account, code", [(None, "계정과목공란-무형"), ("개발비용", "계정과목모호")])
def test_intangible_needs_an_unambiguous_account(tmp_path, account, code):
    row = _set(_row(intang=True), "계정과목", account)
    (_, why), = _read(tmp_path, [row])[1]
    assert why.startswith(code), why


def test_zero_capex_and_blank_capex_are_the_same(tmp_path):
    assets, unreadable, _, _ = _read(tmp_path, [_set(_row(), "당기증가액", 0), _row()])
    assert len(assets) == 2 and unreadable == []


# ── 완전성: 합계 행 ──────────────────────────────────────────────────────

def test_total_row_reconciles(tmp_path):
    _, _, _, control = _read(tmp_path, [_row(), _row(asset_name="의자")],
                             total=(4_800_000, 19_200_000, 4_800_000))
    assert control.status == "일치" and control.rows_summed == 2


def test_total_row_mismatch_fails_the_run(tmp_path):
    path = _write_form(tmp_path, [_row()], total=(4_800_000, 19_200_000, 4_800_000))
    r = api.run(path, 2025)
    assert r.control.status == "불일치" and r.exit_code == 1


def test_blank_rows_are_skipped_and_counted(tmp_path):
    assets, unreadable, blank, _ = _read(tmp_path, [_row(), [None] * len(HEADERS), _row(asset_name="의자")])
    assert len(assets) == 2 and blank == 1 and unreadable == []
