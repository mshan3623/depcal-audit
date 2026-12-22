"""depverify 실행 진입점 — 명령줄과 화면(브라우저)이 함께 쓰는 한 벌.

명령줄(`__main__`)은 인자를 해석해 `run()`을 부르고 결과를 글자로 찍는다. 화면은 `inspect()`로
통합문서를 훑어 시트·열을 고르게 한 뒤 같은 `run()`을 부르고 `Run.to_dict()`를 그린다. 읽기·판정·
완전성 대사·출처 수집의 순서와 거부 조건이 여기 한 곳에 있어야 두 진입점의 판정이 갈리지 않는다
(같은 판단을 두 벌로 둔 사고가 이 저장소에서 여러 번 났다 — INCIDENTS.md).

이 모듈은 아무것도 출력하지 않는다. 실행 오류(명령줄 종료코드 2)는 `UsageError`로 올린다.
"""
import json
import os
import re
from dataclasses import asdict, dataclass, field
from typing import List, Optional, Tuple

import pandas as pd

from depverify.compliance import check_vehicles, summary_lines
from depverify.provenance import collect
from depverify.reader import (DOUZONE_COLUMNS, REQUIRED_COLUMNS, ControlTotal, other_ledger_sheets,
                              read_ledger, tag_merger_succession)
from depverify.report import _HEADERS, _rows, DISCLAIMER, summary_text, write_xlsx
from depverify.standard_form import FORM_NAME, is_standard_form, read_standard, standard_sheets
from depverify.verdict import RunResult, verify_all


class UsageError(ValueError):
    """입력·지정이 잘못돼 검증을 시작할 수 없다 — 명령줄 종료코드 2, 화면에서는 입력 오류."""


DOUZONE_FORM = "더존 고정자산관리대장"


def _form_of(headers, mapping: Optional[dict]) -> Optional[str]:
    """시트 머리글로 양식을 가른다 — 더존 / 표준 입력 양식 / 어느 쪽도 아님(None).

    두 양식의 머리글은 서로 겹치지 않는 열을 가지므로 추정이 아니다. 둘 다로 읽히면 고르지 않는다.
    """
    headers = {str(h) for h in headers}
    cols = {**DOUZONE_COLUMNS, **(mapping or {})}
    douzone = all(cols[k] in headers for k in REQUIRED_COLUMNS)
    standard = is_standard_form(headers)
    if douzone and standard:
        raise UsageError(f"머리글이 {DOUZONE_FORM}와 {FORM_NAME} 둘 다로 읽힙니다 — 한 가지 양식만 쓰세요")
    if standard and mapping:
        raise UsageError(f"--mapping은 {DOUZONE_FORM}에만 씁니다 — {FORM_NAME}은 머리글을 그대로 두세요")
    return DOUZONE_FORM if douzone else FORM_NAME if standard else None


def _other_sheets(path: str, chosen, mapping: Optional[dict]) -> List[str]:
    """검증 대상 말고 대장 모양(더존 또는 표준 입력 양식)인 시트 — 통합문서 순서대로."""
    douzone = set(other_ledger_sheets(path, chosen, mapping))
    standard = set(standard_sheets(path))
    with pd.ExcelFile(path) as xl:
        names = xl.sheet_names
    name = names[chosen] if isinstance(chosen, int) else chosen
    return [n for n in names if n != name and (n in douzone or n in standard)]


def infer_fy(path: str) -> Optional[int]:
    # 파일명에서만 찾는다 — 경로 전체를 보면 상위 폴더명(audit_20231231/)이 이겨 전 자산이
    # '차이'로 뜬다(감사 2026-09-23).
    m = re.search(r"_(\d{4})1231", os.path.basename(path))
    return int(m.group(1)) if m else None


def load_mapping(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        raise UsageError(f"--mapping 파일을 읽을 수 없습니다 — {e}")


# 사유·안내 문구에 섞인 명령줄 옵션 이름 → 화면의 입력 칸 이름. 긴 것부터 바꾼다.
_SCREEN_TERMS = [
    ("--merger-registration", "합병 등기월"), ("--merger-prefix", "승계자산 접두"),
    ("--tolerance", "허용차"), ("--mapping", "열 지정"), ("--sheet", "시트 선택"),
    ("--fye", "결산월"), ("--fy", "회계연도"), ("--out", "보고서 파일"),
]


def screen_text(text: str) -> str:
    """명령줄 옵션 이름을 화면의 입력 칸 이름으로 바꾼다. 화면에는 `--fy`를 칠 곳이 없다."""
    for flag, label in _SCREEN_TERMS:
        text = text.replace(flag, label)
    return text


def _for_screen(value):
    if isinstance(value, str):
        return screen_text(value)
    if isinstance(value, dict):
        return {k: _for_screen(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_for_screen(v) for v in value]
    return value


def inspect(path: str, mapping: Optional[dict] = None) -> dict:
    """통합문서를 훑는다 — 시트마다 머리글과 빠진 필수 열. 화면이 시트·열을 고르게 하는 재료."""
    cols = {**DOUZONE_COLUMNS, **(mapping or {})}
    try:
        xl = pd.ExcelFile(path)
    except Exception as e:
        raise UsageError("엑셀 파일을 열 수 없습니다 — .xlsx 형식인지, 암호가 걸려 있지 않은지 확인하세요 "
                         f"({type(e).__name__}: {e})")
    with xl:
        sheets = []
        for name in xl.sheet_names:
            headers = [str(c) for c in pd.read_excel(xl, sheet_name=name, nrows=0).columns]
            form = _form_of(headers, mapping)
            # 빠진 열 목록은 더존 열 지정 화면의 재료다 — 표준 입력 양식 시트는 빠진 것이 없다
            missing_keys = [] if form == FORM_NAME else [k for k in REQUIRED_COLUMNS if cols[k] not in headers]
            sheets.append({"name": name, "headers": headers, "missing_keys": missing_keys,
                           "missing": [cols[k] for k in missing_keys], "is_ledger": form is not None,
                           "form": form})
    return {"file": os.path.basename(path), "inferred_fy": infer_fy(path), "sheets": sheets,
            "columns": cols, "required": list(REQUIRED_COLUMNS),
            "purpose": {k: v.split(" — ")[0] for k, v in REQUIRED_COLUMNS.items()}}


@dataclass
class Run:
    """대장 1건 실행 결과 일체. 명령줄은 글자로, 화면은 `to_dict()`로 같은 내용을 보여 준다."""
    fy: int
    result: RunResult
    meta: dict
    control: ControlTotal
    findings: list
    unchecked: int                                           # 판정하지 못한 행 수(적법성 점검 밖)
    other_sheets: List[str] = field(default_factory=list)    # 이 실행이 검증하지 않은 대장 시트
    merger: Optional[Tuple[int, int]] = None
    merger_prefix: Optional[str] = None
    merger_count: int = 0

    @property
    def exit_code(self) -> int:
        # 합계 대사 불일치는 '차이'와 같은 무게다 — 대장에 있는 행을 못 읽었다는 뜻이라
        # 판정 결과 자체가 불완전하다. 합계행이 없어 대사 불가인 경우는 실패로 보지 않는다
        # (미검증이지 불일치가 아니다 — 보고서 첫 줄에 그렇게 적힌다). 합계행을 찾았는데 금액을
        # 못 읽은 것은 실패다 — 이것까지 '없음'으로 보면 게이트가 조용히 꺼진다(INC-21).
        # 읽은 자산이 0건이면 검증한 것이 없다 — exit 0만 보는 배치가 빈 대장을 통과로 읽지 않게 한다.
        c = self.result.counts()
        return 1 if (c["차이"] or c["검증불능"] or self.control.failed or not self.result.items) else 0

    def summary(self) -> str:
        return summary_text(self.result, self.fy, self.meta, self.control)

    def compliance_lines(self) -> List[str]:
        return summary_lines(self.findings, unchecked=self.unchecked)

    def write_report(self, out_path: str) -> str:
        return write_xlsx(self.result, self.fy, out_path, self.meta, self.findings, self.control,
                          unchecked=self.unchecked)

    def to_dict(self) -> dict:
        """화면용 — JSON으로 넘길 수 있는 값만, 문구는 화면 용어로(`screen_text`)."""
        c = self.control
        return _for_screen({
            "fy": self.fy,
            "ok": self.exit_code == 0,
            "counts": self.result.counts(),
            "structural_skips": self.result.structural_skips,
            "tolerance": self.result.tolerance,
            "control": {"status": c.status, "line": c.line(), "found": c.found, "label": c.label,
                        "ledger": c.ledger, "summed": c.summed, "deltas": c.deltas,
                        "rows_summed": c.rows_summed, "rows_unsummed": c.rows_unsummed},
            "headers": _HEADERS,
            "rows": [dict(zip(_HEADERS, row)) for row in _rows(self.result)],
            "summary": self.summary(),
            "compliance": {"lines": self.compliance_lines(),
                           "findings": [asdict(f) for f in self.findings]},
            "other_sheets": self.other_sheets,
            "merger_count": self.merger_count,
            "meta": self.meta,
            "disclaimer": DISCLAIMER,
        })


def run(path: str, fy: int, fye: int = 12, sheet=None, mapping: Optional[dict] = None,
        mapping_path: Optional[str] = None, merger: Optional[Tuple[int, int]] = None,
        merger_prefix: Optional[str] = None, tolerance: int = 0) -> Run:
    """대장 한 시트를 읽어 판정한다.

    sheet — 이름 또는 순번. None이면 첫 시트인데, 대장 모양 시트가 더 있으면 거부한다.
    merger — 합병 등기 (연, 월). `merger_prefix`로 시작하는 자산명만 승계자산으로 본다.
    """
    if not 1 <= fye <= 12:
        raise UsageError(f"--fye는 1~12여야 합니다 ({fye})")
    if tolerance < 0:
        raise UsageError("--tolerance는 0 이상이어야 합니다")
    if (merger is None) != (not merger_prefix):
        raise UsageError("--merger-registration과 --merger-prefix는 함께 지정하세요")
    chosen = 0 if sheet is None else sheet
    try:
        # 양식은 머리글로 가른다. 어느 쪽도 아니면 더존 리더가 빠진 열을 이유와 함께 알린다.
        form = _form_of(pd.read_excel(path, sheet_name=chosen, nrows=0).columns, mapping) or DOUZONE_FORM
        if form == FORM_NAME:
            assets, unreadable, structural, control = read_standard(path, fy, fye=fye, sheet=chosen)
        else:
            assets, unreadable, structural, control = read_ledger(path, fy, fye=fye, mapping=mapping,
                                                                  sheet=chosen)
    except (FileNotFoundError, ValueError) as e:
        raise UsageError(str(e))

    # 한 실행은 한 시트만 검증한다. 대장 시트가 더 있는데 말없이 첫 시트만 보고 "전 자산 일치"라고
    # 하면 나머지 시트가 흔적 없이 빠진다 — 고르게 하고, 고른 뒤에도 남은 시트를 적는다.
    others = _other_sheets(path, chosen, mapping)
    if others and sheet is None:
        raise UsageError(f"통합문서에 대장 시트가 더 있습니다: {others} — 한 번에 한 시트만 검증합니다. "
                         f"--sheet로 시트를 지정해 시트마다 따로 실행하세요")

    n = 0
    if merger:
        n = tag_merger_succession(assets, merger_prefix, *merger)
        if n == 0:
            # 접두 오타일 수 있다 — 조용히 무시하면 승계 판정이 꺼진 채 '일치'가 나온다
            raise UsageError(f"자산명이 '{merger_prefix}'로 시작하는 행이 없습니다 (--merger-prefix 확인)")

    result = verify_all(assets, structural_skips=structural, unreadable=unreadable, tolerance=tolerance)
    # 출처 정보는 판정 직후 수집한다 — 보고서와 요약이 같은 값을 쓴다.
    meta = collect(path, fy, fye, tolerance, sheet=chosen, mapping_path=mapping_path)
    meta["대장 형식"] = form                # 같은 판정 규칙이라도 어느 어댑터가 읽었는지는 재현에 필요하다
    if form == FORM_NAME:
        meta["컬럼 매핑"] = f"해당 없음 — {FORM_NAME}(열 고정)"
    if mapping and not mapping_path:
        # 화면에서 맞춘 열 — 파일이 없으니 내용 자체를 적는다(같은 대장도 매핑에 따라 판정이 달라진다)
        meta["컬럼 매핑"] = "화면 지정: " + ", ".join(f"{DOUZONE_COLUMNS[k]} ← {v}" for k, v in sorted(mapping.items()))
    if others:
        meta["검증하지 않은 시트"] = ", ".join(others)
    if merger:                             # 재현성 — 같은 대장도 이 설정에 따라 판정이 달라진다
        meta["합병 승계"] = (f"등기 {merger[0]}-{merger[1]:02d}, 접두 '{merger_prefix}' "
                         f"— 등기월 다음 달부터 상각")

    # 적법성 점검 — 재계산 대조가 원리적으로 못 잡는 축(대장이 법령에 어긋난 방법을
    # 써도 그 방법대로 맞으면 '일치'가 난다). 판정이 아니라 검토 지원이다.
    return Run(fy=fy, result=result, meta=meta, control=control, findings=check_vehicles(assets),
               unchecked=len(unreadable), other_sheets=others, merger=merger,
               merger_prefix=merger_prefix, merger_count=n)


# ── 화면(브라우저 작업자)용 — 예외를 넘기지 않고 JSON 글자 하나로 돌려준다 ─────────────────

def _json(fn) -> str:
    try:
        body = {"ok": True, "value": fn()}
    except UsageError as e:
        body = {"ok": False, "kind": "usage", "message": screen_text(str(e))}
    except Exception as e:                # 화면이 멈추지 않게 — 원인은 그대로 보여 준다
        body = {"ok": False, "kind": "crash", "message": f"{type(e).__name__}: {e}"}
    return json.dumps(body, ensure_ascii=False)


def inspect_json(path: str, mapping_json: str = "") -> str:
    return _json(lambda: inspect(path, json.loads(mapping_json) if mapping_json else None))


def run_json(path: str, report_path: str, fy: int, fye: int = 12, sheet=None,
             tolerance: int = 0, merger_year: Optional[int] = None,
             merger_month: Optional[int] = None, merger_prefix: Optional[str] = None,
             mapping_json: str = "") -> str:
    """검증하고 보고서를 `report_path`에 쓴 뒤 `Run.to_dict()`를 JSON으로 돌려준다."""
    def go():
        merger = (merger_year, merger_month) if merger_year and merger_month else None
        r = run(path, fy, fye=fye, sheet=sheet, tolerance=tolerance, merger=merger,
                merger_prefix=merger_prefix or None,
                mapping=json.loads(mapping_json) if mapping_json else None)
        r.write_report(report_path)
        return r.to_dict()
    return _json(go)
