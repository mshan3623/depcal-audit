"""그 밖의 유사 무형자산 1/n 상각 — 시행령 §24①2차목·§26①9 (2025-02-28 신설, 부칙 제35350호 제6조).

기대값은 문언에서 직접 센다: 적용 사업연도(2025-02-28이 속하는 사업연도) 전은 별표4 정액, 그 해부터
취득원가 ÷ 내용연수 × 경과월수 ÷ 12.
"""
import openpyxl
import pytest

from asset_schedule_generator import AssetInput, generate_depreciation_schedule
from depverify.verdict import verify_asset
from vcore import intangible, straight_line
from vcore.monthly_schedule import monthly_events

COST = 100_000_000


def _rows(*args):
    return {r.fiscal_year: r for r in intangible.schedule_similar_intangible(*args)}


def test_acquired_after_amendment_is_one_over_n():
    r = _rows(COST, 3, 2025, 1)
    assert [r[y].depreciation for y in (2025, 2026, 2027)] == [33_333_333, 33_333_333, 33_332_334]
    assert r[2027].book_value == 1000


def test_asset_held_before_amendment_switches_in_fy2025():
    """2023-01 취득 7년: 2023·2024는 별표4(0.142), 2025부터 1/7. 누계는 이어지고 마지막 해가 잔액을 정리한다."""
    r = _rows(COST, 7, 2023, 1)
    assert [r[y].depreciation for y in (2023, 2024, 2025)] == [14_200_000, 14_200_000, 14_285_714]
    assert sorted(r) == list(range(2023, 2030)) and r[2029].book_value == 1000


@pytest.mark.parametrize("fye,first", [(12, 2025), (3, 2025), (2, 2025), (1, 2026)])
def test_first_applied_year_is_the_year_containing_2025_02_28(fye, first):
    """1월 결산은 2025-02-28이 FY2026(2025-02~2026-01)에 든다."""
    assert intangible.similar_first_fiscal_year(fye) == first
    r = _rows(COST, 7, 2022, 1, fye)
    assert r[first - 1].depreciation == 14_200_000 and r[first].depreciation == 14_285_714


@pytest.mark.parametrize("life", [5, 8, 10, 20])
def test_same_as_byeolpyo4_where_rates_coincide(life):
    for cost in range(COST, COST + 20):                    # 끝수(4사5입)까지 같다
        assert intangible.schedule_similar_intangible(cost, life, 2023, 7) == straight_line.schedule(cost, life, 2023, 7)


@pytest.mark.parametrize("fye", [1, 6, 12])
@pytest.mark.parametrize("life", [2, 3, 7, 9, 21, 30, 60])
@pytest.mark.parametrize("acq_year", [1990, 2004, 2024, 2025, 2026])
def test_schedule_invariants(life, acq_year, fye):
    """합 = 원가 − 1,000, 음수·0원 꼬리 없음, 월별 경로와 연도별 경로가 같다."""
    rows = intangible.schedule_similar_intangible(COST, life, acq_year, 4, fye)
    assert sum(r.depreciation for r in rows) == COST - 1000 and rows[-1].book_value == 1000
    assert all(r.depreciation > 0 for r in rows)
    by_fy = {}
    for m in monthly_events(COST, life, acq_year, 4, fye, similar_intangible=True):
        by_fy[m.fiscal_year] = by_fy.get(m.fiscal_year, 0) + m.amount
    assert by_fy == {r.fiscal_year: r.depreciation for r in rows}


def test_disposal_through_disposal_month():
    rows = intangible.schedule_full_disposal_similar_intangible(COST, 3, 2025, 1, 2026, 6)
    assert [r.depreciation for r in rows] == [33_333_333, 33_333_333 // 12 * 6]


@pytest.mark.parametrize("life", [0, 61, True, 3.0])
def test_life_guard(life):
    with pytest.raises(ValueError, match="내용연수"):
        intangible.schedule_similar_intangible(COST, life, 2025, 1)


@pytest.mark.parametrize("kw", [dict(inc=(10_000_000, 2027, 3)), dict(disp=(40_000_000, 2027, 3)),
                                dict(declining=True), dict(development_cost=True)])
def test_unestablished_combinations_are_rejected(kw):
    with pytest.raises(ValueError, match="유사 무형자산"):
        monthly_events(COST, 5, 2026, 1, similar_intangible=True, **kw)


# ── depverify ────────────────────────────────────────────────────────────

def _asset(account="기타무형자산", fy=2025, dep=33_333_333, prev=0, life=3, acq_y=2025, **over):
    a = dict(fy=fy, fye=12, intang=True, cost=COST, life=life, method="정액법", acq_y=acq_y, acq_m=1,
             prev_acc=prev, disposed=False, exp_dep=dep, exp_acc=prev + dep, exp_bk=COST - prev - dep,
             account=account, asset_code="1", asset_name="권리금")
    a.update(over)
    return a


def test_verdict_uses_one_over_n_from_fy2025():
    assert verify_asset(_asset()).status == "일치"
    wrong = verify_asset(_asset(dep=33_300_000))          # 개정 전 방식(별표4)
    assert (wrong.status, wrong.d_dep) == ("차이", 33_333)


def test_verdict_keeps_byeolpyo4_before_fy2025():
    assert verify_asset(_asset(fy=2024, acq_y=2024, dep=33_300_000)).status == "일치"
    assert verify_asset(_asset(fy=2024, acq_y=2024)).status == "차이"


@pytest.mark.parametrize("account", ["소프트웨어", "라이선스", "라이센스", "소프트웨어(무형)"])
def test_software_and_license_are_one_over_n(account):
    """사용자 결정 2026-12-23 (등록부 나-3) — FY2025부터 1/n, FY2024까지 별표4."""
    assert verify_asset(_asset(account=account)).status == "일치"
    assert verify_asset(_asset(account=account, dep=33_300_000)).status == "차이"
    assert verify_asset(_asset(account=account, fy=2024, acq_y=2024, dep=33_300_000)).status == "일치"


def test_other_intangibles_stay_on_byeolpyo4():
    assert verify_asset(_asset(account="프랜차이즈", dep=33_300_000)).status == "일치"


def test_five_year_software_ledger_rounding_is_unchanged():
    """12,345,678 ÷ 5 = 2,469,135.6 — 더존 실측 규칙(4사5입) 2,469,136이 FY2025 뒤에도 '일치'여야 한다."""
    a = _asset(account="소프트웨어", cost=12_345_678, life=5, dep=2_469_136, exp_bk=12_345_678 - 2_469_136)
    assert verify_asset(a).status == "일치"


def test_merged_five_year_software_is_still_verified():
    """합병 승계 거절은 1/n 금액이 별표4와 다른 연수에만 — 5년은 종전처럼 별표4 승계 규칙으로 대조한다."""
    kw = dict(fy=2026, acq_y=2024, prev=40_000_000, dep=20_000_000, merger=(2025, 6))
    assert verify_asset(_asset(account="소프트웨어", life=5, **kw)).status == "일치"
    assert verify_asset(_asset(account="소프트웨어", life=3, **kw)).status == "검증불능"


def test_verdict_disposal_and_merger():
    a = _asset(fy=2026, prev=33_333_333, dep=16_666_662, disposed=True, disp_y=2026, disp_m=6, exp_bk=0)
    assert verify_asset(a).status == "일치"
    v = verify_asset(_asset(fy=2026, prev=33_333_333, merger=(2025, 6)))
    assert v.status == "검증불능" and "유사 무형자산" in v.reason
    first = verify_asset(_asset(fy=2025, acq_y=2023, prev=66_600_000, merger=(2024, 6)))   # 적용 첫 해부터
    assert "유사 무형자산" in first.reason


# ── 상각명세서 생성기·웹·CLI ─────────────────────────────────────────────

def test_excel_generator(tmp_path):
    path = generate_depreciation_schedule("권리금", "2025-01-01", COST, 3, "유사무형자산", "정액법",
                                          output_path=str(tmp_path / "s.xlsx"))
    ws = openpyxl.load_workbook(path).worksheets[1]
    by = {r[0]: r[2] for r in ws.iter_rows(values_only=True) if isinstance(r[0], int)}
    assert by[2025] == 33_333_333


@pytest.mark.parametrize("over,msg", [
    (dict(depreciation_method="정률법"), "정액"),
    (dict(increase_date="2027-03-01", increase_amount=10_000_000), "자본적지출"),
    (dict(disposal_date="2027-03-31", disposal_amount=40_000_000), "부분"),
])
def test_generator_guards(over, msg):
    kw = dict(asset_name="권리금", acquisition_date="2026-01-01", acquisition_cost=COST, useful_life=3,
              asset_type="유사무형자산", depreciation_method="정액법")
    ok, message = AssetInput(**{**kw, **over}).validate()
    assert not ok and msg in message


def test_web_offers_and_accepts_the_type(tmp_path, monkeypatch):
    import dep_cal_web
    monkeypatch.setattr(dep_cal_web, "OUTPUT_FOLDER", tmp_path)
    client = dep_cal_web.app.test_client()
    assert 'value="유사무형자산"' in client.get("/").get_data(as_text=True)
    r = client.post("/calculate", json={
        "asset_name": "권리금", "acquisition_date": "2026-01-01", "acquisition_cost": COST,
        "useful_life": 3, "asset_type": "유사무형자산", "depreciation_method": "정액법"})
    assert r.status_code == 200, r.get_json()


def test_cli_offers_the_type(monkeypatch):
    import depcal
    answers = iter(["권리금", "2026-01-01", "100,000,000", "4", "3", "y", "2026-09-30", ""])
    monkeypatch.setattr("builtins.input", lambda _="": next(answers))
    info = depcal.collect_asset_info()
    assert (info["asset_type"], info["depreciation_method"]) == ("유사무형자산", "정액법")
    assert info["increase_date"] is None and info["disposal_amount"] is None
