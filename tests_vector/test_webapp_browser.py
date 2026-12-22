"""브라우저판 종단 시험 — 실제 브라우저에서 화면을 조작해 명령줄과 같은 판정이 나오는지 본다.

`python ci/build_webapp.py`로 만든 dist/webapp/가 있고 playwright가 설치돼 있을 때만 돈다(없으면 skip).
웹 테스트가 JSON을 직접 넘겨 실제 화면 스크립트에 닿지 않던 빈칸(등록부 다-2)을 이 파일이 메운다.
"""
import functools
import http.server
import os
import threading

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.path.join(ROOT, "dist", "webapp")
SAMPLE = os.path.join(SITE, "sample", "샘플대장_20241231.xlsx")

sync_api = pytest.importorskip("playwright.sync_api", reason="playwright 미설치")
pytestmark = pytest.mark.skipif(not os.path.exists(os.path.join(SITE, "build.json")),
                                reason="dist/webapp 없음 — python ci/build_webapp.py")


@pytest.fixture(scope="module")
def site():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=SITE)
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.fixture(scope="module")
def page(site):
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page()
        pg.requests_seen, pg.console_errors = [], []
        pg.on("request", lambda r: pg.requests_seen.append(r.url))
        pg.on("console", lambda m: m.type == "error" and pg.console_errors.append(m.text))
        pg.on("pageerror", lambda e: pg.console_errors.append(str(e)))
        pg.goto(site + "/index.html")
        yield pg
        browser.close()


def _run(page, timeout=180_000):
    page.wait_for_selector("#run:not([disabled])", timeout=timeout)   # 문자열 평가는 CSP가 막는다
    page.click("#run")
    page.wait_for_selector("#result:not([hidden])", timeout=timeout)
    return page.evaluate("window.depverifyLast")


def test_sample_ledger_matches_command_line_result(page):
    """샘플 버튼 → 검증하기 → 화면의 판정이 같은 파일의 명령줄(api.run) 판정과 행 단위로 같다."""
    from depverify import api
    page.click("#sample")
    page.wait_for_selector("#step-options:not([hidden])", timeout=180_000)
    assert page.input_value("#fy") == "2024"                 # 파일 이름에서 추정
    shown = _run(page)
    expected = api.run(SAMPLE, 2024).to_dict()
    assert shown["counts"] == expected["counts"] == {"일치": 2, "허용차": 0, "차이": 1, "검증불능": 1}
    assert shown["rows"] == expected["rows"]
    assert shown["control"] == expected["control"] and shown["control"]["status"] == "일치"
    assert "확인이 필요한 항목이 있습니다" in page.inner_text("#verdict")
    assert page.locator("#exceptions tbody tr").count() == 2
    assert "-100,000" in page.inner_text("#exceptions")      # 복합기: 대장이 100,000 과대


def test_report_download_is_a_workbook(page, tmp_path):
    with page.expect_download() as d:
        page.click("#download")
    path = tmp_path / d.value.suggested_filename
    d.value.save_as(path)
    import openpyxl
    assert d.value.suggested_filename == "샘플대장_20241231_검증보고서.xlsx"
    wb = openpyxl.load_workbook(path)
    assert wb.sheetnames == ["자산별", "상각비비교", "요약", "적법성점검", "고지"]
    cmp_rows = {r[2]: r for r in wb["상각비비교"].iter_rows(values_only=True) if r[2]}
    assert cmp_rows["복합기"][8:12] == (1_300_000, 1_200_000, 100_000, "과대")
    assert cmp_rows["서버"][8:11] == (500_000, None, None)
    rows = list(wb["자산별"].iter_rows(values_only=True))
    assert rows[0][:3] == ("판정", "설명", "사유/비고")
    by_name = {r[4]: r[1] for r in rows[1:]}                 # 자산명 → 설명
    assert "당기 상각비가 다시 계산한 값보다 100,000원 많습니다" in by_name["복합기"]
    assert "직접 확인하세요" in by_name["서버"] and by_name["책상"] in (None, "")


def test_uploaded_file_and_wrong_year(page, tmp_path):
    """파일 선택 경로 + 연도를 틀리게 넣으면 통과가 아니라 '회계연도 확인' 안내가 뜬다."""
    page.set_input_files("#file", SAMPLE)
    page.wait_for_selector("#step-options:not([hidden])")
    page.fill("#fy", "2021")
    shown = _run(page)
    reasons = " ".join(r["사유/비고"] for r in shown["rows"])
    assert shown["ok"] is False and "회계연도·결산월 확인" in reasons and "--fy" not in reasons


def test_standard_form_link_and_upload_match_command_line(page, tmp_path):
    """표준 입력 양식 링크가 빈 양식을 주고, 옮겨 적은 양식을 올리면 명령줄과 같은 판정이 나온다(다-4 3단계)."""
    import openpyxl
    from depverify import api
    from depverify.standard_form import DATA_SHEET, is_standard_form
    from tests_vector.test_standard_form import _row, _write_form
    href = page.get_attribute("#template", "href")
    blank = openpyxl.load_workbook(os.path.join(SITE, href))
    assert is_standard_form([c.value for c in blank[DATA_SHEET][1]])

    path = _write_form(tmp_path, [_row(), _row(asset_name="의자", exp_dep=2_500_000)])
    page.set_input_files("#file", path)
    page.wait_for_selector("#step-options:not([hidden])")
    assert page.input_value("#fy") == "2025"
    shown = _run(page)
    expected = api.run(path, 2025).to_dict()
    assert shown["counts"] == expected["counts"] == {"일치": 1, "허용차": 0, "차이": 1, "검증불능": 0}
    assert shown["rows"] == expected["rows"]


def test_non_ledger_file_is_explained(page, tmp_path):
    import openpyxl
    wb = openpyxl.Workbook()
    wb.active.append(["이름", "금액"])
    other = tmp_path / "다른파일.xlsx"
    wb.save(other)
    page.set_input_files("#file", str(other))
    page.wait_for_selector("#file-error:not([hidden])")
    assert "대장 모양의 시트를 찾지 못했습니다" in page.inner_text("#file-error")
    assert page.is_hidden("#step-options")


def test_nothing_leaves_the_page_origin(page, site):
    """대장은 PC 밖으로 나가지 않는다 — 모든 요청이 이 사이트 안이고 스크립트 오류가 없다."""
    outside = [u for u in page.requests_seen if not u.startswith((site, "blob:", "data:"))]
    assert outside == []
    assert page.console_errors == []


# ── 3단계: 쉬운 설명, 열 맞추기, 추가 설정 ─────────────────────────────────────

def test_exceptions_lead_with_plain_explanation(page):
    page.click("#sample")
    page.wait_for_selector("#step-options:not([hidden])")
    _run(page)
    text = page.inner_text("#exceptions")
    assert "당기 상각비가 다시 계산한 값보다 100,000원 많습니다" in text       # 복합기
    assert "처분일까지의 상각비와 처분 후 잔액 제거를 직접 확인하세요" in text       # 서버(폐기)
    heads = page.locator("#exceptions th").all_inner_texts()
    assert heads[:3] == ["판정", "자산명", "설명"] and "Δ당기상각" not in heads
    assert page.is_hidden("#mapping")            # 표준 대장에는 열 맞추기가 보이지 않는다


def test_renamed_column_is_matched_on_screen(page, tmp_path):
    """머리글이 다른 대장 → 열 맞추기 → 같은 판정, 재현 정보에 매핑이 남는다."""
    import openpyxl
    wb = openpyxl.load_workbook(SAMPLE)
    ws = wb.active
    for cell in ws[1]:
        if cell.value == "취득일자":
            cell.value = "취득일"
    path = tmp_path / "열이름다름_20241231.xlsx"
    wb.save(path)
    page.set_input_files("#file", str(path))
    page.wait_for_selector("#mapping:not([hidden])")
    assert "「취득일자」에 해당하는 열" in page.inner_text("#mapping-rows")
    page.select_option("#mapping-rows select", "취득일")
    page.click("#mapping button")
    page.wait_for_selector("#step-options:not([hidden])")
    shown = _run(page)
    assert shown["counts"] == {"일치": 2, "허용차": 0, "차이": 1, "검증불능": 1}
    assert shown["meta"]["컬럼 매핑"] == "화면 지정: 취득일자 ← 취득일"


def test_tolerance_and_merger_inputs_reach_the_engine(page):
    page.click("#sample")
    page.wait_for_selector("#step-options:not([hidden])")
    page.click("#more summary")
    page.fill("#tolerance", "100000")
    shown = _run(page)
    assert shown["counts"]["허용차"] == 1 and shown["counts"]["차이"] == 0 and shown["tolerance"] == 100000
    page.fill("#tolerance", "0")
    page.fill("#merger-month", "2024-03")
    page.fill("#merger-prefix", "없는접두")
    page.click("#run")
    page.wait_for_selector("#run-error:not([hidden])")
    assert "시작하는 행이 없습니다" in page.inner_text("#run-error")
    assert "승계자산 접두" in page.inner_text("#run-error") and "--" not in page.inner_text("#run-error")
    page.fill("#merger-month", "")
    page.fill("#merger-prefix", "")


@pytest.mark.parametrize("blocked", ["**/wheels/**", "**/pyodide.asm*"])
@pytest.mark.parametrize("wait_first", [True, False])
def test_engine_load_failure_is_not_an_endless_wait(page, site, blocked, wait_first):
    """엔진을 못 불러왔으면 파일을 올려도 오류 안내가 남는다 — 종전엔 '불러오는 중'에 멈췄다(평가 2026-12-23)."""
    context = page.context.browser.new_context()
    try:
        pg = context.new_page()
        context.route(blocked, lambda r: r.abort())
        pg.goto(site + "/index.html")
        if wait_first:
            pg.wait_for_selector("#file-error:not([hidden])", timeout=60_000)
        pg.click("#sample")
        pg.wait_for_selector("#file-error:not([hidden])", timeout=60_000)
        pg.wait_for_timeout(500)
        assert "계산 엔진을 불러오지 못했습니다" in pg.inner_text("#file-error")
        assert pg.inner_text("#engine") == "" and pg.is_hidden("#step-options")
    finally:
        context.close()
