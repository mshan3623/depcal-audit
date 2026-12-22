"""표준 자산 레코드 계약 — 리더(어댑터)와 판정 사이의 인터페이스 (입력 일반화 1단계, 다-4).

계약을 어긴 레코드는 대장 탓이 아니라 어댑터 코드 결함이다. 그래서 검증불능으로 흘리지 않고
멈추며, 사용자 입력 오류(UsageError)로 둔갑하지 않아야 한다.
"""
import pytest

from depverify import api, reader
from depverify.record import FIELDS, OPTIONAL_FIELDS, RecordContractError, check_record

from tests_vector.test_depverify_completeness import _asset_row, _write


def _good(**over):
    a = {"fy": 2025, "fye": 12, "intang": False, "cost": 12_000_000, "life": 5,
         "method": "정액법", "acq_y": 2022, "acq_m": 4, "prev_acc": 4_200_000, "disposed": False,
         "exp_dep": 2_400_000, "exp_acc": 6_600_000, "exp_bk": 5_400_000,
         "account": "비품", "asset_code": "1", "asset_name": "자산A"}
    a.update(over)
    return a


def test_well_formed_record_passes():
    check_record(_good())
    check_record(_good(disposed=True, disp_y=2025, disp_m=6))
    check_record(_good(asset_code=None, asset_name=None, account=""))
    check_record(_good(merger=(2026, 2)))


@pytest.mark.parametrize("bad, why", [
    ({"cost": None}, "cost=None"),
    ({"cost": 1.5}, "cost=1.5"),
    ({"life": True}, "life=True"),                 # bool은 int 하위형 — 통과시키면 안 된다
    ({"intang": 0}, "intang=0"),
    ({"method": "연수합계법"}, "method="),
    ({"fye": 13}, "fye=13"),
    ({"acq_m": 0}, "acq_m=0"),
    ({"disposed": True}, "disp_y/disp_m 없음"),
    ({"disposed": True, "disp_y": 2025, "disp_m": 13}, "disp_m=13"),
    ({"disp_y": 2025, "disp_m": 6}, "보유 자산인데"),
    ({"surprise": 1}, "정의에 없는 필드"),
    ({"merger": [2026, 2]}, "merger="),
])
def test_contract_violations_are_named(bad, why):
    with pytest.raises(RecordContractError, match=why):
        check_record(_good(**bad))


@pytest.mark.parametrize("field", sorted(FIELDS))
def test_missing_required_field(field):
    a = _good()
    del a[field]
    with pytest.raises(RecordContractError, match=f"{field} 없음"):
        check_record(a)


def test_every_field_is_documented():
    for k, (_, meaning) in {**FIELDS, **OPTIONAL_FIELDS}.items():
        assert meaning.strip(), k


def test_reader_output_satisfies_contract(tmp_path):
    """더존 리더가 만드는 레코드가 계약을 지킨다 — 보유·양도·무형·당기신규."""
    rows = [
        _asset_row("보유", 12_000_000, 4_200_000, 2_400_000, 6_600_000, 5_400_000),
        _asset_row("양도", 12_000_000, 4_200_000, 600_000, 0, 0,
                   구분="양도자산", **{"양도/폐기일": "2025-03-15"}),
        _asset_row("신규", 0, 0, 900_000, 900_000, 11_100_000, 신규취득및증가=12_000_000,
                   취득일자="2025-04-01"),
        _asset_row("무형", 6_000_000, 2_000_000, 1_000_000, 1_000_000, 5_000_000,
                   계정과목="소프트웨어", 전기말장부가액=6_000_000),
    ]
    assets, unreadable, _, _ = reader.read_ledger(_write(tmp_path, rows), 2025)
    assert [a["asset_name"] for a in assets] == ["보유", "양도", "신규", "무형"], unreadable
    for a in assets:
        check_record(a)
    assert assets[3]["intang"] and assets[3]["cost"] == 8_000_000   # 무형 원가 재구성


def test_adapter_defect_stops_and_is_not_a_usage_error(tmp_path, monkeypatch):
    """어댑터가 계약을 어기면 멈춘다 — 검증불능으로 흘리거나 '대장을 확인하세요'로 둔갑하지 않는다."""
    orig = reader._row_to_asset

    def broken(*args):
        a, bad = orig(*args)
        if a is not None:
            a["cost"] = str(a["cost"])
        return a, bad

    monkeypatch.setattr(reader, "_row_to_asset", broken)
    path = _write(tmp_path, [_asset_row("보유", 12_000_000, 4_200_000, 2_400_000, 6_600_000,
                                        5_400_000)])
    assert not issubclass(RecordContractError, ValueError)
    with pytest.raises(RecordContractError, match="cost='12000000'"):
        api.run(path, 2025)
