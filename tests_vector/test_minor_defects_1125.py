"""등록부 「라. 하급 결함」 중 CLI·엑셀 생성기·웹 항목 (2026-11-25).

depverify 쪽 항목은 test_depverify.py 끝에 있다.
"""
import openpyxl
import pytest

import depcal
from asset_schedule_generator import AssetInput, generate_depreciation_schedule


def _input(**over):
    base = dict(asset_name="테스트", acquisition_date="2020-01-15", acquisition_cost=10_000_000,
                useful_life=5, asset_type="유형자산", depreciation_method="정액법")
    base.update(over)
    return AssetInput(**base)


# ── 처분금액 > 취득원가: 조용한 전부처분 → 거부 ────────────────────────────────

def test_disposal_amount_above_cost_is_rejected_not_read_as_full():
    ok, msg = _input(disposal_date="2022-06-30", disposal_amount=10_000_001).validate()
    assert not ok and "취득원가" in msg and "매각대금" in msg


def test_disposal_amount_equal_to_cost_is_full_disposal():
    assert _input(disposal_date="2022-06-30", disposal_amount=10_000_000).validate()[0]
    with_capex = dict(increase_date="2021-03-10", increase_amount=5_000_000, disposal_date="2022-06-30")
    assert _input(**with_capex, disposal_amount=15_000_000).validate()[0]
    assert not _input(**with_capex, disposal_amount=15_000_001).validate()[0]


# ── 같은 날 증가·처분: CLI만 거부 → 공통 검증 ──────────────────────────────────

def test_same_day_increase_and_disposal_is_rejected_at_the_shared_gate():
    same = dict(increase_date="2022-06-30", increase_amount=1_000_000, disposal_date="2022-06-30")
    ok, msg = _input(**same).validate()
    assert not ok and "앞서야" in msg
    assert _input(**{**same, "increase_date": "2022-06-29"}).validate()[0]


# ── 시트1 결산월, 기본 파일명 ──────────────────────────────────────────────────

def test_sheet1_shows_fiscal_year_end_month(tmp_path):
    out = generate_depreciation_schedule(
        asset_name="3월결산", acquisition_date="2020-01-15", acquisition_cost=10_000_000,
        useful_life=5, asset_type="유형자산", depreciation_method="정액법",
        output_path=str(tmp_path / "a.xlsx"), fiscal_year_end_month=3)
    ws = openpyxl.load_workbook(out).worksheets[0]
    rows = {r[1]: r[2] for r in ws.iter_rows(values_only=True)}
    assert rows["결산월"] == 3


def test_default_filenames_do_not_collide_within_a_second(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    kw = dict(asset_name="동시", acquisition_date="2020-01-15", acquisition_cost=10_000_000,
              useful_life=5, asset_type="유형자산", depreciation_method="정액법")
    assert len({generate_depreciation_schedule(**kw) for _ in range(3)}) == 3


# ── CLI 요약: 99.995% 이상 부분양도 ────────────────────────────────────────────

def test_summary_does_not_call_near_total_partial_disposal_full(capsys):
    info = dict(asset_name="거의전부", asset_type="유형자산", depreciation_method="정액법",
                acquisition_date="2020-01-15", acquisition_cost=10_000_000, useful_life=5,
                fiscal_year_end_month=12, increase_date=None, increase_amount=None,
                disposal_date="2022-06-30", disposal_amount=9_999_999, disposal_ratio=100.0)
    depcal.display_summary(info)
    out = capsys.readouterr().out
    assert "부분양도" in out and "전체양도" not in out


def test_summary_states_the_basis_the_engine_uses_when_capex_exists(capsys):
    info = dict(asset_name="증가후일부", asset_type="유형자산", depreciation_method="정액법",
                acquisition_date="2020-01-15", acquisition_cost=10_000_000, useful_life=5,
                fiscal_year_end_month=12, increase_date="2021-03-10", increase_amount=5_000_000,
                disposal_date="2022-06-30", disposal_amount=6_000_000, disposal_ratio=60.0)
    depcal.display_summary(info)
    assert "통합 취득원가 15,000,000원 대비 40.00%" in capsys.readouterr().out


# ── 웹: 한글 자산명 80자 ───────────────────────────────────────────────────────

def test_long_korean_asset_name_does_not_overflow_filename_limit():
    pytest.importorskip("flask")
    from dep_cal_web import _sanitize_asset_name
    name = _sanitize_asset_name("가" * 80)
    assert name == "가" * 60                      # 180바이트에서 글자 경계로 끊긴다
    full = f"depreciation_{name}_20261125_120000_abcdef12.xlsx"
    assert len(full.encode("utf-8")) <= 255
    assert _sanitize_asset_name("a" * 100) == "a" * 80
