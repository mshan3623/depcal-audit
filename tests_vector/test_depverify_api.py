"""depverify.api — 명령줄과 화면이 함께 쓰는 진입점 (화면 계획 1단계, 2026-11-25).

판정 로직은 test_depverify*.py가 검사한다. 여기서는 진입점 계약만: 화면이 받는 값이 JSON으로
넘어가는가, 화면 문구에 명령줄 옵션 이름이 남지 않는가, 거부 조건이 명령줄과 같은가.
"""
import json
import re

import pytest
from openpyxl import Workbook

from depverify import api
from depverify.__main__ import main

HEADER = ["계정과목", "Code.1", "자산명", "취득일자", "기초가액", "전기말상각누계액",
          "신규취득및증가", "연수", "상감법", "당기상각비범위액", "당기말상각누계액",
          "당기말장부가액", "구분", "양도/폐기일"]
# 손계산: 12,000,000 / 5년 / 2022-01 → 연 2,400,000. 2024-07 취득 2,400,000 / 2년 → 6개월 600,000
ROWS = [
    ["비품", "A-001", "책상", "2022-01-01", 12000000, 4800000, 0, 5, "정액법",
     2400000, 7200000, 4800000, "미상각분", None],
    ["비품", "A-002", "의자", "2024-07-01", 0, 0, 2400000, 2, "정액법",
     600000, 600000, 1800000, "미상각분", None],
]


def _book(tmp_path, rows=ROWS, name="대장_20241231.xlsx", extra_sheets=()):
    wb = Workbook()
    ws = wb.active
    ws.title = "대장"
    ws.append(HEADER)
    for r in rows:
        ws.append(r)
    for title, with_header in extra_sheets:
        s = wb.create_sheet(title)
        s.append(HEADER if with_header else ["메모"])
    path = tmp_path / name
    wb.save(path)
    return str(path)


def test_run_matches_and_reports(tmp_path):
    r = api.run(_book(tmp_path), 2024)
    assert r.exit_code == 0 and r.result.counts()["일치"] == 2
    out = r.write_report(str(tmp_path / "보고서.xlsx"))
    assert (tmp_path / "보고서.xlsx").stat().st_size > 0 and out.endswith("보고서.xlsx")


def test_cli_and_api_agree_on_exit_code(tmp_path, capsys):
    bad = [ROWS[0][:9] + [2400001] + ROWS[0][10:], ROWS[1]]
    for rows, code in ((ROWS, 0), (bad, 1)):
        path = _book(tmp_path, rows)
        assert api.run(path, 2024).exit_code == code
        assert main([path, "--out", str(tmp_path / "r.xlsx")]) == code
    capsys.readouterr()


def test_to_dict_is_json_and_has_no_command_line_terms(tmp_path):
    """화면에는 `--fy`를 칠 곳이 없다 — 사유·고지·요약 어디에도 옵션 이름이 남지 않는다."""
    path = _book(tmp_path)
    d = api.run(path, 2023, merger=(2022, 6), merger_prefix="책").to_dict()   # 의자: 취득이 FY 뒤
    text = json.dumps(d, ensure_ascii=False)
    assert not re.search(r"--[a-z]", text), re.findall(r".{20}--[a-z-]+", text)
    reasons = [row["사유/비고"] for row in d["rows"] if row["판정"] == "검증불능"]
    assert any("회계연도·결산월 확인" in r for r in reasons)
    assert d["ok"] is False and d["counts"]["검증불능"] >= 1 and d["merger_count"] == 1
    assert set(d["rows"][0]) == set(d["headers"]) and "설명" in d["headers"]


def test_inspect_lists_sheets_and_missing_columns(tmp_path):
    path = _book(tmp_path, extra_sheets=[("표지", False)])
    d = api.inspect(path)
    assert d["inferred_fy"] == 2024 and d["file"] == "대장_20241231.xlsx"
    ledger, cover = d["sheets"]
    assert ledger["is_ledger"] and ledger["missing"] == []
    assert not cover["is_ledger"] and "취득일자" in cover["missing"]
    json.dumps(d, ensure_ascii=False)


def test_inspect_rejects_non_workbook(tmp_path):
    p = tmp_path / "대장.xlsx"
    p.write_text("엑셀이 아님", encoding="utf-8")
    with pytest.raises(api.UsageError, match="엑셀 파일을 열 수 없습니다"):
        api.inspect(str(p))


def test_second_ledger_sheet_must_be_chosen_then_is_recorded(tmp_path):
    path = _book(tmp_path, extra_sheets=[("무형", True)])
    with pytest.raises(api.UsageError, match="대장 시트가 더 있습니다"):
        api.run(path, 2024)
    r = api.run(path, 2024, sheet="대장")
    assert r.other_sheets == ["무형"] and r.meta["검증하지 않은 시트"] == "무형"


def test_usage_errors_match_command_line(tmp_path):
    path = _book(tmp_path)
    with pytest.raises(api.UsageError, match="시작하는 행이 없습니다"):
        api.run(path, 2024, merger=(2024, 3), merger_prefix="없는접두")
    with pytest.raises(api.UsageError, match="함께 지정"):
        api.run(path, 2024, merger=(2024, 3))
    with pytest.raises(api.UsageError, match="0 이상"):
        api.run(path, 2024, tolerance=-1)
    with pytest.raises(api.UsageError):
        api.run(str(tmp_path / "없는파일.xlsx"), 2024)


def test_json_wrappers_never_raise_and_use_screen_terms(tmp_path):
    path, rep = _book(tmp_path, extra_sheets=[("무형", True)]), str(tmp_path / "r.xlsx")
    bad = json.loads(api.run_json(path, rep, 2024))
    assert bad == {"ok": False, "kind": "usage", "message": bad["message"]}
    assert "시트 선택" in bad["message"] and "--sheet" not in bad["message"]
    good = json.loads(api.run_json(path, rep, 2024, sheet="대장"))
    assert good["ok"] and good["value"]["counts"]["일치"] == 2 and (tmp_path / "r.xlsx").exists()
    assert json.loads(api.inspect_json(str(tmp_path / "없음.xlsx")))["kind"] == "usage"


def test_baked_source_revision_is_used_when_git_is_absent(monkeypatch):
    from depverify.provenance import source_revision
    monkeypatch.setenv("DEPVERIFY_SOURCE_REVISION", "abc1234")
    assert source_revision() == "abc1234"


# ── 쉬운 설명·열 맞추기 (계획 3단계) ───────────────────────────────────────────

def test_every_reason_code_in_source_has_a_plain_explanation():
    """코드가 내는 검증불능 사유 앞머리 전부에 설명이 있다 — 새 사유를 더하고 설명을 빠뜨리면 여기서 걸린다."""
    import os
    from depverify.explain import REASONS, explain
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    found = set()
    for f in ("reader.py", "verdict.py", "standard_form.py"):
        src = open(os.path.join(root, "depverify", f), encoding="utf-8").read()
        for m in re.finditer(r'(?:\(ident, |reason=|return None, None, )\(?f?"([^"]*)"', src):
            found.add(re.split(r"[(:{ ]", m.group(1))[0])
        # 어댑터 환산(douzone_to_standard)은 사유를 그냥 return한다 — 사유 코드 모양 `코드(…)`만 잡는다
        for m in re.finditer(r'return \(?f?"([^"\s(]+)\(', src):
            found.add(m.group(1))
    assert len(found) >= 17, found
    for code in found:
        assert any(code.startswith(k) for k in REASONS), f"설명 없는 사유 코드: {code}"
        assert "→" in explain("검증불능", code + "(예시)")


def test_difference_explanation_states_direction_in_won():
    from depverify.explain import explain
    text = explain("차이", "", d_dep=-100_000, d_acc=-100_000, d_bk=100_000)
    assert "당기 상각비가 다시 계산한 값보다 100,000원 많습니다" in text
    assert "장부가액이 다시 계산한 값보다 100,000원 적습니다" in text
    assert explain("일치") == "" and "일치는 아닙니다" in explain("허용차", "", d_dep=1)


def test_renamed_column_is_matched_from_the_screen_and_recorded(tmp_path):
    """머리글이 다른 대장: inspect가 빠진 열을 키로 알려 주고, 화면이 맞춘 매핑으로 돌면 출처에 남는다."""
    wb = Workbook()
    ws = wb.active
    ws.append(["취득일" if h == "취득일자" else h for h in HEADER])
    for r in ROWS:
        ws.append(r)
    path = str(tmp_path / "대장_20241231.xlsx")
    wb.save(path)
    info = json.loads(api.inspect_json(path))["value"]
    sheet = info["sheets"][0]
    assert sheet["missing_keys"] == ["acq_date"] and not sheet["is_ledger"]
    assert info["purpose"]["acq_date"] == "취득일자"
    mapping = json.dumps({"acq_date": "취득일"})
    assert json.loads(api.inspect_json(path, mapping))["value"]["sheets"][0]["is_ledger"]
    out = json.loads(api.run_json(path, str(tmp_path / "r.xlsx"), 2024, mapping_json=mapping))["value"]
    assert out["counts"]["일치"] == 2 and out["meta"]["컬럼 매핑"] == "화면 지정: 취득일자 ← 취득일"


def test_report_workbook_carries_the_plain_explanation(tmp_path):
    """조서에 붙는 것은 엑셀이다 — 화면에만 있던 쉬운 설명이 자산별 시트에도 들어간다."""
    from openpyxl import load_workbook
    bad = [ROWS[0][:9] + [2500000] + ROWS[0][10:], ROWS[1]]
    out = api.run(_book(tmp_path, bad), 2024).write_report(str(tmp_path / "r.xlsx"))
    rows = list(load_workbook(out)["자산별"].iter_rows(values_only=True))
    assert rows[0][:3] == ("판정", "설명", "사유/비고")
    assert rows[1][0] == "차이" and "당기 상각비가 다시 계산한 값보다 100,000원 많습니다" in rows[1][1]
    assert rows[2][0] == "일치" and not rows[2][1]


def by_name(rows, name):
    return next(r for r in rows if r[2] == name)


def test_comparison_sheet_lists_company_vs_recalculated_depreciation(tmp_path):
    """「상각비비교」 시트 — 자산별 회사 계상 상각비 vs 재계산 상각비. 검증불능은 0이 아니라 빈칸."""
    from openpyxl import load_workbook
    over = ROWS[0][:9] + [2500000] + ROWS[0][10:]                      # 책상: 100,000 과대
    under = ["비품", "A-003", "선반", "2024-07-01", 0, 0, 2400000, 2, "정액법", 599999, 599999, 1800001, "미상각분", None]
    scrap = ["비품", "A-004", "서버", "2021-01-01", 5000000, 3000000, 0, 5, "정액법", 500000, 3500000, 0, "폐기자산", "2024-06-30"]
    out = api.run(_book(tmp_path, [over, ROWS[1], under, scrap]), 2024).write_report(str(tmp_path / "r.xlsx"))
    wb = load_workbook(out)
    assert wb.sheetnames[:2] == ["자산별", "상각비비교"]
    rows = list(wb["상각비비교"].iter_rows(values_only=True))
    assert rows[0][8:12] == ("회사 계상 상각비 (대장)", "재계산 상각비", "차이 (회사 − 재계산)", "상각비 과대/과소")
    assert rows[0][12:18] == ("회사 상각누계액 (대장)", "재계산 상각누계액", "누계액 차이 (회사 − 재계산)",
                              "회사 장부가액 (대장)", "재계산 장부가액", "장부가액 차이 (회사 − 재계산)")
    # 책상: 대장 누계 7,200,000 / 장부 4,800,000은 맞고 당기만 100,000 과대
    assert by_name(rows, "책상")[12:18] == (7_200_000, 7_200_000, 0, 4_800_000, 4_800_000, 0)
    # 선반: 당기 1원 과소 → 누계 1원 과소, 장부가 1원 과대
    assert by_name(rows, "선반")[12:18] == (599_999, 600_000, -1, 1_800_001, 1_800_000, 1)
    assert by_name(rows, "서버")[12:18] == (3_500_000, None, None, 0, None, None)
    by = {r[2]: r for r in rows[1:] if r[2]}
    assert by["책상"][8:12] == (2_500_000, 2_400_000, 100_000, "과대")
    assert by["선반"][8:12] == (599_999, 600_000, -1, "과소")
    assert by["의자"][8:12] == (600_000, 600_000, 0, None)
    assert by["서버"][8:12] == (500_000, None, None, None)              # 재계산 못 함 — 0으로 채우지 않는다
    total = next(r for r in rows if r[0] and str(r[0]).startswith("합계"))
    assert total[0] == "합계 — 대조한 자산 3건" and total[8:11] == (3_699_999, 3_600_000, 99_999)
    assert total[12:18] == (8_399_999, 8_400_000, -1, 8_400_001, 8_400_000, 1)
    skipped = next(r for r in rows if r[0] and str(r[0]).startswith("검증불능 1건"))
    assert (skipped[8], skipped[12], skipped[15]) == (500_000, 3_500_000, 0)
    # 자산별 시트의 검증불능 행에도 대장 금액이 실린다
    a = {r[4]: r for r in wb["자산별"].iter_rows(values_only=True)}
    assert a["서버"][14] == 500_000
