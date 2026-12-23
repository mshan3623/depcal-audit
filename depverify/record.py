"""표준 자산 레코드 — 대장 리더(어댑터)와 판정(verdict) 사이의 유일한 인터페이스.

대장이 어느 회계프로그램에서 왔든, 리더는 자산행 하나를 이 레코드(dict) 하나로 바꿔 넘긴다.
판정·보고서·적법성 점검은 이 레코드만 보고 원 대장의 열 이름이나 표시 방식을 모른다.
그래서 **필드의 뜻은 대장의 열이 아니라 이 정의를 따른다** — 어댑터가 대장 표시를 이 뜻으로
바꿔 담을 책임을 진다(예: 더존 무형자산은 기초가액이 장부가라 취득원가를 재구성해 `cost`에 담는다).

회사 기재값(`exp_*`)도 마찬가지다. 대장마다 표시 방식이 달라도(더존 무형은 누계 칸에 당기분만 싣는다)
어댑터가 아래 뜻으로 환산해 담고, 판정은 이 뜻 하나로만 비교한다 — 대장별 대조 규약이 판정에 없다
(입력 일반화 2단계, docs/IMPROVEMENT_PLAN_2026-12-01_INPUT_GENERALIZATION.md (비공개 문서)).

`check_record`는 데이터 검증이 아니라 **어댑터 계약 검사**다. 대장 셀이 이상한 것은 리더가
검증불능 사유로 분류해야 하고, 여기까지 온 레코드가 계약을 어기면 어댑터 코드의 결함이다.
"""
METHODS = ("정액법", "정률법")

# 필드 → (타입, 뜻). 순서는 보고서·문서에서 읽기 좋은 순서.
FIELDS = {
    # 사업연도
    "fy":         (int,  "검증 대상 사업연도 — 결산월이 속한 연도"),
    "fye":        (int,  "결산월 (1~12)"),
    # 상각 입력
    "intang":     (bool, "무형자산 여부 — True면 직접상각(유형 별표4와 같은 정액 함수, 개발비·유사 무형자산은 1/n)"),
    "cost":       (int,  "취득원가(원). 무형도 장부가가 아니라 원가 — 어댑터가 재구성해 담는다"),
    "life":       (int,  "내용연수(년) — 대장 기재값. 범위 검사는 엔진 가드 몫"),
    "method":     (str,  "상각방법 — METHODS 중 하나"),
    "acq_y":      (int,  "취득연도"),
    "acq_m":      (int,  "취득월 (1~12) — 월할 상각 개시월"),
    "prev_acc":   (int,  "전기말 상각누계액(원). 당기 신규취득은 0. 무형은 누계로 환산(원가 − 전기말 장부가)"),
    "disposed":   (bool, "당기 전부양도 여부 — True면 disp_y·disp_m 필수"),
    # 회사 계상액 — 대조 대상. 어댑터가 표준 뜻으로 환산해 담는다
    "exp_dep":    (int,  "회사 계상 당기 상각비(원)"),
    "exp_acc":    (int,  "회사 당기말 상각누계액(원) — 진짜 누계(무형 포함). 전부양도 자산은 양도 시점 누계"),
    "exp_bk":     (int,  "회사 당기말 장부가액(원) — 전부양도 자산은 0"),
    # 식별
    "account":    (str,  "계정과목 — 공란이면 ''. 개발비·업무용승용차 판별에 쓰인다"),
    "asset_code": ((str, type(None)), "자산코드 — 없으면 None"),
    "asset_name": ((str, type(None)), "자산명 — 없으면 None. 합병 승계 접두 매칭에 쓰인다"),
}

# 조건부 필드 — 있을 때만 검사한다.
OPTIONAL_FIELDS = {
    "disp_y":     (int,  "양도연도 — disposed일 때만"),
    "disp_m":     (int,  "양도월 (1~12) — disposed일 때만. 양도월까지 월할 상각"),
    "exp_acc_ledger": (int, "대장 누계 칸 원문 — 어댑터가 exp_acc를 환산했을 때만(더존 무형 = 당기분). 보고서 표시용"),
    "merger":     (tuple, "합병 승계 등기 (연, 월) — 사용자가 지정할 때만 붙는다(tag_merger_succession)"),
}


class RecordContractError(Exception):
    """어댑터가 계약을 어긴 레코드를 만들었다 — 대장 탓이 아니라 코드 결함.

    ValueError를 상속하지 않는다: api.run은 ValueError를 사용자 입력 오류로 바꿔 보여 주므로,
    코드 결함이 '대장을 확인하세요'로 둔갑하지 않게 한다.
    """


def _typename(t) -> str:
    return " | ".join(x.__name__ for x in t) if isinstance(t, tuple) else t.__name__


def _type_ok(v, t) -> bool:
    # bool은 int의 하위형이라 int 필드에 True가 들어와도 통과해 버린다 — 막는다
    if t is int:
        return isinstance(v, int) and not isinstance(v, bool)
    return isinstance(v, t)


def check_record(a: dict) -> None:
    """레코드 하나가 계약을 지키는지 검사한다. 어기면 RecordContractError."""
    who = a.get("asset_code") or a.get("asset_name") or "?"
    problems = []
    for k, (t, _) in FIELDS.items():
        if k not in a:
            problems.append(f"{k} 없음")
        elif not _type_ok(a[k], t):
            problems.append(f"{k}={a[k]!r} ({_typename(t)} 아님)")
    for k, (t, _) in OPTIONAL_FIELDS.items():
        if k in a and not _type_ok(a[k], t):
            problems.append(f"{k}={a[k]!r} ({_typename(t)} 아님)")
    unknown = sorted(set(a) - set(FIELDS) - set(OPTIONAL_FIELDS))
    if unknown:
        problems.append(f"정의에 없는 필드 {unknown}")
    if not problems:
        if a["method"] not in METHODS:
            problems.append(f"method={a['method']!r} (지원: {METHODS})")
        for k in ("fye", "acq_m"):
            if not 1 <= a[k] <= 12:
                problems.append(f"{k}={a[k]} (1~12 아님)")
        if a["disposed"]:
            if "disp_y" not in a or "disp_m" not in a:
                problems.append("disposed인데 disp_y/disp_m 없음")
            elif not 1 <= a["disp_m"] <= 12:
                problems.append(f"disp_m={a['disp_m']} (1~12 아님)")
        elif "disp_y" in a or "disp_m" in a:
            problems.append("보유 자산인데 disp_y/disp_m 있음")
    if problems:
        raise RecordContractError(f"표준 레코드 계약 위반 [{who}]: " + "; ".join(problems))
