"""검증 결과 보고서 — 요약 텍스트(stdout) + Excel(자산별·요약·적법성점검·고지).

보고서 원칙: 검증불능·차이를 앞세워 감사인이 예외부터 보게 한다.
숫자는 원단위 그대로(반올림·축약 없음).
"""
from typing import Optional

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font

from asset_schedule_generator import neutralize_formulas
from depverify.compliance import CHECKED, unchecked_note
from depverify.explain import explain
from depverify.reader import ControlTotal
from depverify.verdict import RunResult

#: 산출물에 반드시 동행해야 하는 용도·한계 고지.
#: 이 표는 감사조서에 붙을 수 있다 — 읽는 사람이 도구의 지위를 오해하면 그 자체가 위험이다.
DISCLAIMER = [
    "이 보고서는 감사인의 판단과 감사절차를 보조하는 참고자료이며, 그것을 대체하지 않습니다.",
    "'검증불능'은 문제없음이 아니라 '이 도구가 확인하지 못함'입니다 — 반드시 개별 확인하십시오.",
    "'허용차'는 일치가 아닙니다. 감사인이 설정한 범위 내라는 뜻이며 개별 확인 대상입니다.",
    "검증 범위는 법인세법 [별표 4] 준용 상각(정액·정률·무형 직접상각)과 더존 대장·표준 입력 양식에 한정됩니다.",
    "범위 밖(별도 검토 필요): 세무조정(상각부인액·시인부족액), 감가상각의제, 업무용승용차 특례,",
    "  중고자산 수정내용연수, 상각방법 변경 신고, K-IFRS 회계상각, 사업연도 변경으로 12개월",
    "  미만 사업연도가 끼는 경우(§26⑧ 안분 — 신설법인 첫해는 정상 계산. 소멸법인 최종기 대장은",
    "  이 도구가 짧은 사업연도로 계산하지 않음).",
    "합병 승계자산은 --merger-registration·--merger-prefix로 지정해야 등기월 다음 달부터 계산합니다 —",
    "  지정하지 않으면 대장 기재 월수를 그대로 대조하므로 등기월 전후 이중상각을 잡지 못합니다.",
    "본 소프트웨어는 Apache-2.0 라이선스로 어떠한 보증도 없이 제공됩니다.",
]

_STATUS_ORDER = {"검증불능": 0, "차이": 1, "허용차": 2, "일치": 3}

_HEADERS = ["판정", "설명", "사유/비고", "자산코드", "자산명", "취득", "양도",
            "상각방법", "무형", "취득원가", "내용연수",
            "Δ당기상각", "Δ누계", "Δ장부가",
            "시스템 당기상각", "시스템 누계", "시스템 장부가"]


def _with_ledger_note(a: dict, text: str) -> str:
    """어댑터가 누계를 환산한 자산이면 대장 원문을 함께 적는다 — 조서와 대장을 맞대 보는 사람이 헷갈리지 않게."""
    if "exp_acc_ledger" not in a:
        return text
    note = (f"[무형자산 누계: 대장 칸 원문 {a['exp_acc_ledger']:,}원(당기분) + 전기말상각누계액 "
            f"{a['prev_acc']:,}원 = {a['exp_acc']:,}원으로 비교]")
    return f"{text} {note}" if text else note


def _rows(result: RunResult):
    items = sorted(result.items,
                   key=lambda it: _STATUS_ORDER.get(it[1].status, 9))
    for a, v in items:
        yield [
            v.status,
            # 사유 코드만으로는 조서를 읽는 사람이 뜻을 알기 어렵다 — 무슨 뜻이고 무엇을 확인할지를 옆에 적는다
            _with_ledger_note(a, explain(v.status, v.reason, v.d_dep, v.d_acc, v.d_bk)),
            v.reason or v.note,
            a.get("asset_code", ""), a.get("asset_name", ""),
            f"{a['acq_y']}-{a['acq_m']:02d}" if "acq_y" in a else "",
            f"{a['disp_y']}-{a['disp_m']:02d}" if a.get("disposed") else "",
            a.get("method", ""), "무형" if a.get("intang") else "",
            a.get("cost", ""), a.get("life", ""),
            v.d_dep, v.d_acc, v.d_bk,
            a.get("exp_dep", ""), a.get("exp_acc", ""), a.get("exp_bk", ""),
        ]


_COMPARE_SHEET = "상각비비교"
_COMPARE_HEADERS = ["판정", "자산코드", "자산명", "계정과목", "취득", "상각방법", "내용연수", "취득원가",
                    "회사 계상 상각비 (대장)", "재계산 상각비", "차이 (회사 − 재계산)", "상각비 과대/과소",
                    "회사 상각누계액 (대장)", "재계산 상각누계액", "누계액 차이 (회사 − 재계산)",
                    "회사 장부가액 (대장)", "재계산 장부가액", "장부가액 차이 (회사 − 재계산)"]
_COMPARE_AMOUNT_COLS = (8, 9, 10, 12, 13, 14, 15, 16, 17)        # 0부터 — 합계·숫자 서식 대상


def _compare_rows(result: RunResult):
    """자산별 당기 상각비·상각누계액·장부가액 — 회사가 대장에 적은 금액 vs 이 도구가 다시 계산한 금액.

    재계산 금액 = 대장 금액 + Δ(Δ = 재계산 − 대장). 검증불능은 재계산을 하지 못한 자산이라
    재계산·차이 칸을 비운다 — 0으로 채우면 '차이 없음'으로 읽힌다.
    누계액·장부가액은 판정과 같은 표준 뜻으로 비교한다: 누계는 진짜 누계(더존 무형자산은 누계 칸 원문이
    당기분이라 전기말누계를 더한 값 — 원문은 자산별 시트 설명 열), 전부 양도한 자산은 장부가 0.
    """
    items = sorted(result.items, key=lambda it: _STATUS_ORDER.get(it[1].status, 9))
    for a, v in items:
        def pair(key, d):
            company = a.get(key)
            if v.status == "검증불능" or company is None:
                return [company, None, None]
            return [company, company + d, -d]
        dep, acc, book = pair("exp_dep", v.d_dep), pair("exp_acc", v.d_acc), pair("exp_bk", v.d_bk)
        diff = dep[2]
        yield [
            v.status, a.get("asset_code", ""), a.get("asset_name", ""), a.get("account", ""),
            f"{a['acq_y']}-{a['acq_m']:02d}" if "acq_y" in a else "",
            a.get("method", ""), a.get("life", ""), a.get("cost", ""),
            *dep, "" if not diff else ("과대" if diff > 0 else "과소"),
            *acc, *book,
        ]


def _write_compare_sheet(wb, result: RunResult) -> None:
    ws = wb.create_sheet(_COMPARE_SHEET)
    ws.append(_COMPARE_HEADERS)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    rows = list(_compare_rows(result))
    for row in rows:
        ws.append(row)
    done = [r for r in rows if r[9] is not None]
    skipped = [r for r in rows if r[9] is None]
    ws.append([])
    def total_row(label, rows_, cols):
        line = [label] + [""] * (len(_COMPARE_HEADERS) - 1)
        for i in cols:
            vals = [r[i] for r in rows_]
            line[i] = sum(vals) if all(x is not None for x in vals) else ""
        return line
    ws.append(total_row(f"합계 — 대조한 자산 {len(done)}건", done, _COMPARE_AMOUNT_COLS))
    ws.cell(row=ws.max_row, column=1).font = Font(bold=True)
    if skipped:
        ws.append(total_row(f"검증불능 {len(skipped)}건 — 재계산하지 못함 (위 합계에 없음)", skipped, (8, 12, 15)))
    ws.append([])
    ws.append(["차이 = 회사(대장) 금액 − 재계산 금액. 상각비 차이가 양수(과대)면 회사가 더 많이, 음수(과소)면 더 적게 계상한 것입니다."])
    ws.append(["'자산별' 시트의 Δ는 부호가 반대입니다(재계산 − 회사)."])
    ws.append(["상각누계액은 무형자산도 진짜 누계로 비교합니다 — 더존 대장은 무형자산의 누계 칸에 당기 상각분만 적으므로 전기말상각누계액을 더한 금액입니다. 전부 양도한 자산은 장부가액이 0입니다."])
    ws.append(["검증불능 행 가운데 대장에서 읽는 단계에 멈춘 자산은 대장 칸에 적힌 금액 그대로입니다(더존 무형자산이면 누계 칸이 당기 상각분)."])
    ws.append(["재계산 상각비는 법인세법 [별표 4] 상각률로 이 도구가 다시 계산한 당기 상각비입니다 — 세무조정·K-IFRS 금액이 아닙니다."])
    for col in "HIJKMNOPQR":
        for cell in ws[col][1:]:
            cell.number_format = "#,##0"
    for w, c in (("A", 10), ("B", 12), ("C", 30), ("D", 14), ("E", 10), ("F", 10), ("G", 9),
                 ("H", 16), ("I", 22), ("J", 16), ("K", 20), ("L", 16),
                 ("M", 22), ("N", 18), ("O", 24), ("P", 20), ("Q", 18), ("R", 26)):
        ws.column_dimensions[w].width = c
    ws.freeze_panes = "A2"


def summary_text(result: RunResult, fy: int, meta: Optional[dict] = None,
                 control: Optional[ControlTotal] = None) -> str:
    c = result.counts()
    total = sum(c.values())
    basis = (f"±{result.tolerance:,}원 (감사인 설정)" if result.tolerance
             else "원단위 완전일치")
    lines = [
        f"FY{fy} 검증 결과: 자산 {total}건 (구조행 {result.structural_skips}건 제외)",
        f"  허용차 기준: {basis}",
        f"  일치 {c['일치']}건 / 허용차 {c['허용차']}건 / 차이 {c['차이']}건 / 검증불능 {c['검증불능']}건",
    ]
    if c["차이"] or c["검증불능"]:
        lines.append("  ⚠ 예외 자산 — 보고서의 상단 행 확인:")
        for a, v in result.items:
            if v.status in ("차이", "검증불능"):
                who = a.get("asset_name") or a.get("asset_code") or "(식별정보 없음)"
                detail = v.reason if v.status == "검증불능" else \
                    f"Δ당기상각 {v.d_dep:+,} / Δ누계 {v.d_acc:+,} / Δ장부 {v.d_bk:+,}"
                lines.append(f"    [{v.status}] {who}: {detail}")
                if v.note:
                    lines.append(f"       {v.note}")
    elif total == 0:
        lines.append("  ⚠ 읽은 자산이 0건입니다 — 검증한 것이 없습니다(시트·헤더 확인)")
    elif c["허용차"] == 0:
        if control is not None and not control.matched:
            # '전 자산'은 대장 전체를 읽었을 때만 말할 수 있다 — 대사가 성립하지 않으면
            # 읽은 행만의 결과다(감사 2026-09-23 M2: [완전성] 불일치 바로 아래 찍혔다).
            lines.append("  읽은 자산은 예외 없음 — 단 대장 합계 대사가 성립하지 않아 "
                         "누락 여부는 미확인([완전성] 참조)")
        else:
            lines.append("  예외 없음 — 전 자산 시스템 산출값과 일치")
    # 허용차는 일치로 뭉개지 않고 항상 별도 열거한다 (V1-3)
    if c["허용차"]:
        lines.append("  허용차 내 차이 — 일치가 아님, 개별 확인 필요:")
        for a, v in result.items:
            if v.status == "허용차":
                who = a.get("asset_name") or a.get("asset_code") or "(식별정보 없음)"
                lines.append(
                    f"    [허용차] {who}: {v.note} "
                    f"(Δ당기상각 {v.d_dep:+,} / Δ누계 {v.d_acc:+,} / Δ장부 {v.d_bk:+,})")
    if meta:
        lines.append("")
        lines.append(f"  엔진 {meta['엔진 버전']} (rev {meta['소스 리비전']}) / 실행 {meta['실행 일시']}")
        lines.append(f"  대장 {meta['대장 파일']}  SHA-256 {meta['대장 SHA-256'][:16]}…")
    lines.append("")
    lines.append("  ※ 이 결과는 감사인의 판단을 대체하지 않습니다. '검증불능'은 문제없음이 아니라")
    lines.append("     확인하지 못했다는 뜻입니다. 상세 고지는 보고서 '고지' 시트를 보십시오.")
    return "\n".join(lines)


def write_xlsx(result: RunResult, fy: int, out_path: str,
               meta: Optional[dict] = None, findings: Optional[list] = None,
               control: Optional[ControlTotal] = None, unchecked: int = 0) -> str:
    wb = Workbook()
    ws = wb.active
    ws.title = "자산별"
    ws.append(_HEADERS)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for row in _rows(result):
        ws.append(row)
    ws.column_dimensions["B"].width = 70          # 설명 — 문장이라 넓게, 줄바꿈
    ws.column_dimensions["C"].width = 40
    for cell in ws["B"][1:]:
        cell.alignment = Alignment(wrap_text=True, vertical="top")

    _write_compare_sheet(wb, result)

    c = result.counts()
    ws2 = wb.create_sheet("요약")
    ws2.append(["FY", fy])
    # 완전성을 판정 건수보다 먼저 싣는다 — stdout과 같은 순서. 이 시트가 감사조서에 붙는데,
    # 종전엔 통제합계 불일치(exit 1)인 실행도 여기서는 깨끗해 보였다(감사 2026-09-23 M2).
    if control is not None:
        ws2.append(["완전성(합계 대사)", control.status, control.line()])
        if control.found:
            ws2.append(["", "당기상각", "누계", "장부가"])
            keys = ("exp_dep", "exp_acc", "exp_bk")
            ws2.append([f"대장 합계행 '{control.label}'", *(control.ledger[k] for k in keys)])
            ws2.append([f"자산행 합 ({control.rows_summed}건)", *(control.summed[k] for k in keys)])
            ws2.append(["Δ (합계행 − 자산행 합)", *(control.deltas[k] for k in keys)])
        ws2.append([])
    for k in ("일치", "허용차", "차이", "검증불능"):
        ws2.append([k, c[k]])
    ws2.append(["구조행 스킵", result.structural_skips])
    ws2.append([])
    ws2.append(["검증 기준", "vcore 재계산 vs 시스템 산출값 원단위 대조"])
    ws2.append(["허용차 기준",
                f"±{result.tolerance:,}원 (감사인 설정) — 일치 아님, 별도 분류"
                if result.tolerance else "원단위 완전일치 (허용차 설정 없음)"])
    ws2.append(["스코프", "법인세법 준용 상각(별표4)·더존 대장·표준 입력 양식 — K-IFRS 자체 추정 상각 제외"])

    # 출처(provenance) — 이 표가 어느 엔진·어느 파일에서 나왔는지. 재현성의 근거다.
    if meta:
        ws2.append([])
        ws2.append(["── 실행 출처 (재현성) ──"])
        ws2.cell(row=ws2.max_row, column=1).font = Font(bold=True)
        for k, v in meta.items():
            ws2.append([k, v])

    # 적법성 점검 — 재계산 '일치'와 별개 축이므로 시트를 나눠 오해를 막는다
    ws4 = wb.create_sheet("적법성점검")
    ws4.append(["점검 항목", "자산명", "계정과목", "관측된 값", "법령 근거"])
    for cell in ws4[1]:
        cell.font = Font(bold=True)
    if findings:
        for f in findings:
            ws4.append([f.issue, f.asset_name, f.account, f.detail, f.basis])
    else:
        ws4.append(["(전 항목)", "-", "-", "확인할 후보 없음" + unchecked_note(unchecked), "-"])
    ws4.append([])
    ws4.append([f"점검한 항목: {CHECKED}"])
    ws4.append([])
    ws4.append(["※ 이 시트는 판정이 아니라 검토 지원입니다. 업무용승용차 해당 여부는 "
                "「개별소비세법」 §1②3호 승용자동차 여부(화물·승합 9인승↑·경차 제외)와 "
                "운수업 등 영업용·연구개발용 제외 요건(시행령 §50조의2 ①)으로 감사인이 확정합니다."])
    ws4.append(["※ 세법 기준 점검입니다. 회계 목적 내용연수를 쓴 자산, 승인받은 내용연수(시행령 §29), 중고자산 "
                "수정내용연수(§29의2), 조세특례제한법 가속상각이면 오류가 아닐 수 있습니다. 당기 상각비가 0인 자산은 보지 않습니다(업무용승용차 제외)."])
    for w, c in (("A", 26), ("B", 34), ("C", 16), ("D", 60), ("E", 40)):
        ws4.column_dimensions[w].width = c

    ws3 = wb.create_sheet("고지")
    ws3.append(["용도 및 한계 고지"])
    ws3.cell(row=1, column=1).font = Font(bold=True)
    ws3.append([])
    for line in DISCLAIMER:
        ws3.append([line])
    ws3.column_dimensions["A"].width = 110

    neutralize_formulas(wb)                  # 대장 자산명이 '='로 시작해도 수식이 되지 않게
    wb.save(out_path)
    return out_path
