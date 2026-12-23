"""표준 입력 양식 — 어느 회계프로그램의 대장이든 이 양식으로 옮겨 적으면 검증한다 (입력 일반화 3단계, 다-4).

더존 대장은 열의 뜻을 대장 표시에서 거꾸로 읽어 내야 한다(무형 취득원가 재구성, 누계 칸 = 당기분 등).
이 양식은 뜻을 우리가 정했으므로 그런 해석이 없다 — 칸마다 표준 레코드(record.py)의 뜻을 그대로 적는다.

사용: `python -m depverify.standard_form 양식.xlsx` 로 빈 양식을 만든다. 검증은 더존 대장과 같은 명령이고,
머리글로 양식을 알아본다(depverify.api.run).

읽지 못하는 행은 더존 리더와 같이 조용히 버리지 않고 (부분 dict, 사유)로 분류한다.
"""
import re
import sys
from typing import List, Optional, Tuple

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font

from depverify.reader import (INTANGIBLE_ACCOUNTS, SUPPORTED_METHODS, AmbiguousDateCell, ControlTotal,
                              NonIntegerCell, _blank, _date_cell, _int_cell, _ledger_amounts, account_key)
from depverify.record import check_record

FORM_NAME = "표준 입력 양식"
DATA_SHEET = "자산"
GUIDE_SHEET = "작성안내"
TOTAL_LABEL = "합계"
KINDS = {"유형": False, "무형": True}

# 내부 키 → (머리글, 값 필수 여부, 작성법). 머리글은 더존 대장과 겹치지 않는 이름이 최소 하나씩 있어
# (취득원가·자산구분·취득일·처분일·당기상각비·당기증가액) 두 양식을 머리글만으로 가른다.
COLUMNS = {
    "asset_code": ("자산코드", False, "회사 자산코드. 보고서에서 자산을 찾는 데 쓴다."),
    "asset_name": ("자산명", False, "자산 이름. 맨 아래 합계 행은 이 칸에 '합계'라고 적는다."),
    "account": ("계정과목", False, "무형자산은 필수 — 이름으로 상각 방식이 갈린다('개발비'와 2025년 이후 '기타무형자산'·'소프트웨어'·'라이선스'는 1/n, 그 밖은 별표4 정액)."),
    "kind": ("자산구분", True, "'유형' 또는 '무형'."),
    "method": ("상각방법", True, "'정액법' 또는 '정률법'. 무형은 정액법."),
    "life": ("내용연수", True, "신고 내용연수(년, 정수)."),
    "acq_date": ("취득일", True, "2024-03-15 형식(글자 또는 엑셀 날짜 서식). 20240315 같은 숫자는 읽지 않는다."),
    "cost": ("취득원가", True, "원 단위 정수. 무형자산도 장부가액이 아니라 취득원가를 적는다."),
    "prev_acc": ("전기말상각누계액", True,
                 "원 단위 정수. 당기 취득 자산은 0. 무형자산은 취득원가 − 전기말 장부가액."),
    "capex": ("당기증가액", False, "당기 자본적지출(원). 비우거나 0. 0이 아니면 재계산하지 않는다(검증불능)."),
    "disp_date": ("처분일", False, "당기에 전부 처분한 자산만 적는다. 부분 처분은 지원하지 않는다."),
    "exp_dep": ("당기상각비", True, "회사가 계상한 당기 감가상각비(원)."),
    "exp_acc": ("당기말상각누계액", True,
                "당기말 누계(원). 무형자산도 진짜 누계(전기말상각누계액 + 당기상각비). 처분 자산은 처분 시점 누계."),
    "exp_bk": ("당기말장부가액", True, "당기말 장부가액(원). 처분 자산은 0."),
}
HEADERS = [h for h, _, _ in COLUMNS.values()]
_COLS = {k: h for k, (h, _, _) in COLUMNS.items()}


def is_standard_form(headers) -> bool:
    """머리글이 표준 입력 양식인가 — 열이 하나라도 빠지면 아니다(빠진 열을 공란으로 읽지 않는다)."""
    return set(HEADERS) <= {str(h) for h in headers}


def standard_sheets(path: str) -> List[str]:
    """통합문서에서 표준 입력 양식 모양인 시트 이름들."""
    with pd.ExcelFile(path) as xl:
        return [n for n in xl.sheet_names if is_standard_form(pd.read_excel(xl, sheet_name=n, nrows=0).columns)]


def write_template(path: str) -> None:
    """빈 양식 — 첫 시트는 머리글만 있는 입력 시트, 둘째 시트는 작성안내."""
    wb = Workbook()
    ws = wb.active
    ws.title = DATA_SHEET
    ws.append(HEADERS)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for col, h in zip("ABCDEFGHIJKLMN", HEADERS):
        ws.column_dimensions[col].width = max(12, len(h) * 2 + 4)
    ws.freeze_panes = "A2"

    guide = wb.create_sheet(GUIDE_SHEET)
    guide.append(["열", "필수", "작성법"])
    for cell in guide[1]:
        cell.font = Font(bold=True)
    for h, required, how in COLUMNS.values():
        guide.append([h, "필수" if required else "", how])
    guide.append([])
    for line in (
        "한 행에 자산 하나. 소계 행은 넣지 않는다. 맨 아래에 '합계' 행(자산명 칸에 '합계', 상각방법 칸은 비움)을",
        "  두고 회사 시스템의 당기상각비·당기말상각누계액·당기말장부가액 합계를 옮겨 적으면 빠진 행이 없는지 대사한다.",
        "금액은 원 단위 정수, 날짜는 2024-03-15 형식(글자 또는 엑셀 날짜 서식)으로 적는다.",
        "회사 장부가 세법(법인세법 별표4·월할)과 다른 기준으로 상각했다면 차이는 '세법 기준 대비 차이'다.",
    ):
        guide.append([line])
    guide.column_dimensions["A"].width = 18
    guide.column_dimensions["C"].width = 90
    wb.save(path)


def _ident(row) -> dict:
    return {k: None if _blank(row.get(_COLS[k])) else str(row.get(_COLS[k])).strip()
            for k in ("asset_code", "asset_name")}


def _row_to_asset(row, fy: int, fye: int) -> Tuple[Optional[dict], Optional[Tuple[dict, str]]]:
    """양식 1행 → (표준 레코드, None) 또는 (None, (부분 dict, 검증불능 사유))."""
    ident = _ident(row)
    method = "" if _blank(row.get(_COLS["method"])) else str(row.get(_COLS["method"])).strip()
    if method not in SUPPORTED_METHODS:
        return None, (ident, f"스코프외-상각방법({method})")
    kind = "" if _blank(row.get(_COLS["kind"])) else str(row.get(_COLS["kind"])).strip()
    if kind not in KINDS:
        return None, (ident, f"필드결손(자산구분 '{kind}' — '유형' 또는 '무형')")
    intang = KINDS[kind]

    try:
        cost = _int_cell(row.get(_COLS["cost"]), "취득원가")
        life = _int_cell(row.get(_COLS["life"]), "내용연수")
        prev_acc = _int_cell(row.get(_COLS["prev_acc"]), "전기말상각누계액")
        capex_cell = row.get(_COLS["capex"])
        capex = 0 if _blank(capex_cell) else _int_cell(capex_cell, "당기증가액")
        exp_dep = _int_cell(row.get(_COLS["exp_dep"]), "당기상각비")
        exp_acc = _int_cell(row.get(_COLS["exp_acc"]), "당기말상각누계액")
        exp_bk = _int_cell(row.get(_COLS["exp_bk"]), "당기말장부가액")
        dt = _date_cell(row.get(_COLS["acq_date"]), "취득일")
        disp_cell = row.get(_COLS["disp_date"])
        dp = None if _blank(disp_cell) else _date_cell(disp_cell, "처분일")
    except AmbiguousDateCell as e:
        return None, (ident, f"모호한날짜셀({e})")
    except NonIntegerCell as e:
        return None, (ident, f"비정수셀({e} — 원 단위 절사 금지)")
    except (ValueError, TypeError) as e:
        return None, (ident, f"필드결손({e})")

    if capex != 0:
        return None, (ident, f"스코프외-당기증가(당기증가액 {capex:,} — 자본적지출 재계산 미지원)")

    account = "" if _blank(row.get(_COLS["account"])) else str(row.get(_COLS["account"])).strip()
    key = account_key(account)
    if intang:
        # 무형은 계정과목이 개발비(1/n)와 그 밖(별표4 정액)을 가르는 유일한 신호다 — 비면 고르지 않는다
        if not key:
            return None, (ident, "계정과목공란-무형(개발비 판별 신호 없음)")
        if "개발비" in key and key != "개발비":
            return None, (ident, f"계정과목모호('{account}' — 개발비 여부 판별 불가)")
    elif key in INTANGIBLE_ACCOUNTS:
        return None, (ident, f"판별충돌(자산구분=유형 vs 계정과목 '{account}'=무형)")

    a = {
        "fy": fy, "fye": fye, "intang": intang, "cost": cost, "life": life,
        "acq_y": int(dt.year), "acq_m": int(dt.month), "disposed": dp is not None,
        "method": method, "prev_acc": prev_acc,
        "exp_dep": exp_dep, "exp_acc": exp_acc, "exp_bk": exp_bk,
        "account": account, **ident,
    }
    if dp is not None:
        a["disp_y"], a["disp_m"] = int(dp.year), int(dp.month)
    return a, None


def _is_total_row(row) -> bool:
    name = row.get(_COLS["asset_name"])
    return (_blank(row.get(_COLS["method"])) and not _blank(name)
            and re.sub(r"\s", "", str(name)) == TOTAL_LABEL)


def read_standard(path: str, fy: int, fye: int = 12,
                  sheet=0) -> Tuple[List[dict], List[Tuple[dict, str]], int, ControlTotal]:
    """양식 → (자산 목록, 검증불능 목록, 빈 행 수, 통제합계 대사). 더존 리더(read_ledger)와 같은 모양."""
    df = pd.read_excel(path, sheet_name=sheet)
    if not is_standard_form(df.columns):
        missing = [h for h in HEADERS if h not in {str(c) for c in df.columns}]
        raise ValueError(f"{FORM_NAME}의 열이 없습니다: {missing}")
    dup = sorted(h for h in HEADERS if f"{h}.1" in df.columns)
    if dup:
        raise ValueError(f"{FORM_NAME}에 중복 열: {dup} — 어느 열을 쓸지 정할 수 없습니다")

    assets, unreadable, blank_rows = [], [], 0
    sums = {"exp_dep": 0, "exp_acc": 0, "exp_bk": 0}
    rows_summed = rows_unsummed = 0
    control = unparsed_label = None
    for _, row in df.iterrows():
        if all(_blank(row.get(h)) for h in HEADERS):
            blank_rows += 1
            continue
        if _is_total_row(row):
            amounts = _ledger_amounts(row, _COLS, blank_is_zero=True)
            control = {"label": TOTAL_LABEL, **amounts} if amounts is not None else None
            unparsed_label = None if amounts is not None else TOTAL_LABEL
            continue
        amounts = _ledger_amounts(row, _COLS)
        if amounts is None:
            rows_unsummed += 1
        else:
            rows_summed += 1
            for k in sums:
                sums[k] += amounts[k]
        a, bad = _row_to_asset(row, fy, fye)
        if a is not None:
            check_record(a)                # 어댑터 계약 — 어기면 양식 탓이 아니라 코드 결함
            assets.append(a)
        else:
            if amounts is not None:
                bad[0].update(amounts)
            unreadable.append(bad)
    return assets, unreadable, blank_rows, ControlTotal(control, sums, rows_summed, rows_unsummed,
                                                        unparsed_label)


if __name__ == "__main__":
    if len(sys.argv) != 2 or not sys.argv[1].endswith(".xlsx"):
        print("사용: python -m depverify.standard_form 양식.xlsx", file=sys.stderr)
        sys.exit(2)
    write_template(sys.argv[1])
    print(f"빈 {FORM_NAME}: {sys.argv[1]}")
