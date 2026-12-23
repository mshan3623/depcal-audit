"""자산별 판정 엔진 — verify_ledger.compare()의 비교 의미론을 판정 4분류로 일반화.

입력 단위는 표준 자산 레코드(depverify/record.py). 대장 표시 방식은 어댑터(리더)가 이미 표준 뜻으로
환산해 넘긴다 — 이 모듈에는 대장 종류별 규약이 없다(입력 일반화 2단계).

판정:
  일치     — 당기상각·누계·장부가 1원 일치
  허용차   — 전기말누계 승계차 ±2원 (대장의 전기말누계가 독립재계산과 다른 채로
             넘어왔고 당기 종료년 정산에서 흡수된 행 — 비고에 근거 명시),
             또는 감사인이 tolerance를 설정한 경우 그 범위 내 차이 (일치로 뭉개지 않음)
  차이     — 불일치 (Δ당기상각/Δ누계/Δ장부 부호·금액 보고)
  검증불능 — 재계산 자체가 불가. 사유 코드:
             가드발동(엔진 입력 가드 ValueError 원문), 스코프외-상각방법,
             필드결손(리더에서 분류), 스코프외-당기증가조합(리더에서 분류),
             누계연결불일치(전기말누계 + 당기상각 ≠ 당기말누계 — 나머지가 맞아도 일치가 아니다)

비교 의미론(표준 레코드 뜻 — 무형·유형 공통):
  - 누계는 진짜 누계와, 장부가는 장부가와 대조한다
  - 전액양도: 장부가액=0(자산 제거) → 누계는 양도 시점 누계와, 장부가는 0과 대조
  - 스케줄에 FY 행 없음(상각 종료 후 등): 계속 보유 자산은 비망 1,000 유지
    (당기 0/누계 취득가-1,000/장부 1,000, B사 대장 실측), 그 외는 0이어야 일치
"""
from dataclasses import dataclass, field
from typing import List, Optional

from depverify.diagnose import likely_cause
from depverify.reader import is_development_cost, is_similar_intangible
from vcore.declining_balance import schedule as db_schedule
from vcore.disposal import (schedule_extinction, schedule_extinction_declining,
                            schedule_full_disposal, schedule_full_disposal_declining)
from vcore.separate_asset import schedule_merger_succession
from vcore.intangible import (schedule_development_cost,
                              schedule_full_disposal_development_cost,
                              schedule_full_disposal_similar_intangible,
                              one_over_n_equals_byeolpyo4, schedule_similar_intangible,
                              similar_first_fiscal_year)
from vcore.straight_line import schedule as sl_schedule


@dataclass
class Verdict:
    status: str                     # 일치 | 허용차 | 차이 | 검증불능
    d_dep: int = 0                  # Δ당기상각 (vcore − 시스템)
    d_acc: int = 0                  # Δ누계
    d_bk: int = 0                   # Δ장부가
    reason: str = ""                # 검증불능 사유 코드
    note: str = ""                  # 허용차 비고, 차이의 추정 원인


def _merger_prior(a: dict, merger: tuple, declining: bool, fye: int) -> int:
    """존속법인이 승계하는 누계. 합병연도면 전기말누계(소멸법인 직전 사업연도 말) + 소멸법인
    최종 의제사업연도분(그 사업연도 개시~등기월, §26⑧ 짧은 사업연도 — schedule_extinction).
    합병 다음 해부터는 대장의 전기말누계(존속법인 장부)가 곧 기초다."""
    my, mm = merger
    if a["fy"] != my:
        return a["prev_acc"]
    fn = schedule_extinction_declining if declining else schedule_extinction
    ext = fn(a["cost"], a["life"], a["acq_y"], a["acq_m"], my, mm, fye)
    last = ext[-1] if ext else None
    return a["prev_acc"] + (last.depreciation if last and last.fiscal_year == a["fy"] else 0)


def _succession_schedule(a: dict, merger: tuple, declining: bool, fye: int):
    """합병 승계자산 당기 스케줄 — 등기월 다음 달부터(사용자 결정 2026-08-27, INC-23)."""
    my, mm = merger
    return schedule_merger_succession(a["cost"], a["life"], a["acq_y"], a["acq_m"],
                                      _merger_prior(a, merger, declining, fye), my, mm,
                                      a["fy"], fye, declining)


def verify_asset(a: dict, tolerance: int = 0) -> Verdict:
    """자산 1건 판정 — 재계산 대조(`_compare`)를 통과한 행은 전기말누계의 연결까지 확인한다.

    재계산은 취득부터 독립으로 하므로 대장의 전기말상각누계액을 쓰지 않는다. 대조 대상(당기상각·누계·
    장부가)만 맞으면 전기말누계에 무엇이 적혀 있어도 '일치'였다(평가 2026-12-23, INC-29).
    전기말누계 + 당기상각 = 당기말누계는 양도 행까지 성립한다(A사 3개년 99건 위반 0).
    '차이'는 덮지 않는다 — 이미 예외이고 Δ 금액이 더 쓸모 있다. 합병연도 승계자산은 소멸법인 최종기분이
    사이에 있어 식이 성립하지 않으며, `_merger_prior`가 전기말누계를 기초로 써서 이미 대조한다.
    """
    v = _compare(a, tolerance)
    if v.status == "차이":
        v.note = likely_cause(a, v.d_dep, v.d_acc)      # 추정일 뿐 판정은 그대로다
    merger = a.get("merger")
    if v.status not in ("일치", "허용차") or (merger and a["fy"] == merger[0]):
        return v
    gap = a["prev_acc"] + a["exp_dep"] - a["exp_acc"]
    if gap == 0:
        return v
    if abs(gap) > tolerance:
        return Verdict("검증불능", reason=f"누계연결불일치(전기말누계 {a['prev_acc']:,} + 당기상각 {a['exp_dep']:,}"
                                       f" − 당기말누계 {a['exp_acc']:,} = {gap:+,})")
    note = f"전기말누계 연결 차이 {gap:+,}원(설정 ±{tolerance:,}원)"
    return Verdict("허용차", d_dep=v.d_dep, d_acc=v.d_acc, d_bk=v.d_bk,
                   note=f"{v.note} · {note}" if v.note else note)


def _compare(a: dict, tolerance: int = 0) -> Verdict:
    """익명 자산 dict 1건을 vcore 재계산과 대조해 판정한다.

    tolerance: 감사인이 설정한 허용 오차(원, 기본 0 = 원단위 완전일치).
               0 초과 시 Δ 전부가 이 범위 안이면 '허용차'로 분류한다 — '일치'가 아니다.
    """
    method = a.get("method", "정액법")
    if method not in ("정액법", "정률법"):
        return Verdict("검증불능", reason=f"스코프외-상각방법({method})")

    fy, cost, life = a["fy"], a["cost"], a["life"]
    intang, disposed = a["intang"], a["disposed"]
    fye = a.get("fye", 12)
    if intang and method == "정률법":
        # 무형은 정액(별표4, 개발비만 1/n)뿐이다. 종전엔 말없이 정액으로 재계산해 '일치'를 냈다 —
        # 적힌 방법과 다른 방법으로 계산한 결과를 일치라고 하지 않는다.
        return Verdict("검증불능", reason="무형정률법(무형자산은 정액법만 가능 — 상각방법 또는 자산구분 확인)")
    declining = method == "정률법"
    # 개발비(시행령 §26①6)는 별표4가 아니라 취득가액 ÷ 신고내용연수의 경과월수 비례다.
    # 계정과목으로만 가린다 — 자산명의 '개발'은 소프트웨어 등 다른 무형에도 흔하다.
    # 판정은 reader.is_development_cost 한 곳(무형 사전과 같은 정규화 키, 감사 M3).
    development_cost = intang and is_development_cost(a.get("account"))

    # 유사 무형자산(§26①9)은 2025-02-28이 속하는 사업연도부터 1/n — 그 전 해는 같은 함수가 별표4로 계산한다.
    # 합병 승계는 1/n 규칙이 없어 멈추되, 두 방식의 금액이 같은 연수(5년 등)는 별표4 승계 규칙으로 검증한다.
    similar = intang and is_similar_intangible(a.get("account"))

    merger = a.get("merger")
    if merger and (disposed or development_cost or (similar and fy >= similar_first_fiscal_year(fye)
                                                       and not one_over_n_equals_byeolpyo4(life))):
        return Verdict("검증불능", reason="스코프외-합병승계 자산의 "
                       + ("양도" if disposed else "개발비" if development_cost else "유사 무형자산")
                       + "(재계산 규칙 미확립)")
    if merger and intang and fy == merger[0]:
        # 합병연도 무형: 승계 누계에 소멸법인 최종기분이 들어가는데, 더존이 무형 누계 칸(당기분)에 그 몫을
        # 싣는지 실측 앵커가 0건이다(합병 실측 5건은 전부 유형 정률). 종전엔 '당기분 = 존속법인분'으로
        # 가정해 대조했다 — 근거 없는 가정이라 멈춘다. 다음 해부터는 대장 전기말누계가 기초라 대조한다.
        return Verdict("검증불능", reason="스코프외-합병승계 자산의 무형 합병연도(재계산 규칙 미확립)")
    if merger and merger < (a["acq_y"], a["acq_m"]):
        # 승계자산은 소멸법인이 등기 전에 취득한 자산이다. 등기월이 취득월보다 앞서면 입력 오류인데,
        # 그대로 두면 '합병 다음 해' 경로로 빠져 12개월 이중상각이 다시 '일치'가 된다(INC-23 재발).
        return Verdict("검증불능", reason=f"가드발동: 합병 등기월({merger[0]}-{merger[1]:02d})이 취득월"
                       f"({a['acq_y']}-{a['acq_m']:02d})보다 앞섭니다 — --merger-registration 확인")

    if disposed and (a["disp_y"], a["disp_m"]) > (fy, fye):
        # 결산일 뒤의 처분은 당기 대장에서 아직 보유다. 그대로 두면 장부가 전액이 '차이'로 떠 원인을 가린다.
        return Verdict("검증불능", reason=f"가드발동: 처분({a['disp_y']}-{a['disp_m']:02d})이 검증 회계연도 FY{fy} "
                                       f"종료 뒤입니다 — 처분일 또는 --fy·--fye 확인")

    try:
        if merger:
            sch = _succession_schedule(a, merger, declining, fye)
        elif development_cost and disposed:
            sch = schedule_full_disposal_development_cost(cost, life, a["acq_y"], a["acq_m"],
                                                          a["disp_y"], a["disp_m"], fye)
        elif development_cost:
            sch = schedule_development_cost(cost, life, a["acq_y"], a["acq_m"], fye)
        elif similar and disposed:
            sch = schedule_full_disposal_similar_intangible(cost, life, a["acq_y"], a["acq_m"],
                                                            a["disp_y"], a["disp_m"], fye)
        elif similar:
            sch = schedule_similar_intangible(cost, life, a["acq_y"], a["acq_m"], fye)
        elif disposed:
            fn = schedule_full_disposal_declining if declining else schedule_full_disposal
            sch = fn(cost, life, a["acq_y"], a["acq_m"], a["disp_y"], a["disp_m"], fye)
        else:
            fn = db_schedule if declining else sl_schedule
            sch = fn(cost, life, a["acq_y"], a["acq_m"], fye)
    except ValueError as e:
        return Verdict("검증불능", reason=f"가드발동: {e}")

    cur = next((x for x in sch if x.fiscal_year == fy), None)
    exp_dep, exp_acc, exp_bk = a["exp_dep"], a["exp_acc"], a["exp_bk"]
    if merger and cur is None:
        # 등기월 = 결산월 — 그해는 소멸법인이 전부 상각, 존속법인 당기 0. 누계는 승계분 그대로.
        prior = _merger_prior(a, merger, declining, fye)
        d_dep, d_bk = -exp_dep, (cost - prior) - exp_bk
        d_acc = prior - exp_acc
    elif cur is None:
        # 상각 종료 후 계속 보유: 비망 1,000 유지 — 당기 0 / 누계 취득가-1,000 / 장부 1,000
        # (B사 대장 실측, 정액·정률·무형 동일. 무형은 어댑터가 누계를 전기말누계+당기분으로 환산해 둔다)
        if not disposed and exp_dep == 0 and exp_acc == cost - 1000 and exp_bk == 1000:
            return Verdict("일치")
        if disposed:
            # 상각완료(또는 전기) 후 양도. 아래 식 `d_bk = cost - exp_bk`는 "장부가액이
            # 취득원가여야 일치"라는 뜻이라, 자산이 제거돼 장부 0인 대장은 **무엇을 적든
            # 항상 '차이'**가 된다(감사 G7: Δ장부 +취득원가). 더존이 이 상황을 어떻게
            # 표시하는지에 대한 실측 앵커가 0건이므로 비교식을 세울 수 없다 — 틀린 사유의
            # 경보로 감사인 시간을 태우느니 모른다고 말한다.
            return Verdict("검증불능",
                           reason="비교식미확립(상각완료·전기 양도 — 대장 표시 규약 실측 앵커 0건)")
        if sch and fy > sch[-1].fiscal_year:
            # 상각 종료 후 보유인데 위의 비망 표시가 아니다 — 기대값은 당기 0 / 누계 취득가−1,000 /
            # 장부 1,000. 종전 식(`cost - exp_bk`)은 "장부가 = 취득원가"일 때만 0이 되어, 내용연수가
            # 지나도록 한 번도 상각하지 않은 자산(0 / 0 / 원가)이 '일치'로 나왔다(평가 2026-11-10).
            d_dep, d_bk = -exp_dep, 1000 - exp_bk
            d_acc = (cost - 1000) - exp_acc
        elif sch and fy < sch[0].fiscal_year:
            # 취득이 검증 회계연도 뒤다. 그 해 대장에 있을 수 없는 행이고, 실제로는 --fy·--fye를
            # 잘못 준 경우가 대부분이다. 종전엔 0 / 0 / 원가면 '일치'라 틀린 연도 지정이 통과로 보였다.
            return Verdict("검증불능",
                           reason=f"가드발동: 취득({a['acq_y']}-{a['acq_m']:02d})이 검증 회계연도 FY{fy} "
                                  f"종료 뒤입니다 — --fy·--fye 확인")
        else:
            d_dep, d_acc, d_bk = -exp_dep, -exp_acc, cost - exp_bk
    else:
        d_dep = cur.depreciation - exp_dep
        # 전액양도: 대장 장부가액은 0(자산 제거, A사 FY2025 양도 11건 실측) — 0과 직접 대조한다.
        # 종전 식 `cur.book_value - (cost - exp_acc)`는 누계 차이의 부호 반전이라 장부가 열을
        # 전혀 읽지 않았다: 양도 행 장부가에 무엇이 적혀 있어도 누계만 맞으면 '일치'였다.
        d_bk = -exp_bk if disposed else cur.book_value - exp_bk
        d_acc = cur.accumulated - exp_acc

    if d_dep == 0 and d_acc == 0 and d_bk == 0:
        return Verdict("일치")

    if cur is not None:
        # 전기말누계 승계차: 대장의 전기말누계가 vcore 독립재계산과 다른 채로 넘어왔는데,
        # 당기가 양쪽 다 상각 종료년(정산행 = 취득가-비망-전기말누계)이라 그 승계차가
        # 당기상각에 1:1 전이되고 누계·장부가는 정산에서 흡수돼 일치하는 행.
        # 실측 원인(A사 FY2025 자산②): 더존이 자산을 분할하며 원자산 누계를
        # 취득가 비례로 배분 — 총액은 보존되나 자녀별 절사 반복으로 자녀수-1원까지 벌어짐.
        # 상한 2는 실물(2분할)에서 관측된 범위이며 근거 있는 일반값이 아니다.
        #
        # ★ 재검증 조건(감사 G15 — 만료 없는 허용목록 금지): 이 상한은 **분할 자녀수−1**이
        #   경험적 상한이라는 관찰에서 나왔고 표본은 1개사(A사) 1건뿐이다. 대장 표본이
        #   3개사 이상이 되면 그 시점에 상한을 재실측한다 — 3분할 자산이 하나라도 나오면
        #   2로는 부족하다(자녀수−1 = 2가 아니라 그 이상). 표본 확대 전까지 이 값을
        #   올리지 말 것: 근거 없이 넓힌 허용목록은 차이를 통과시키는 구멍이 된다.
        #   추적: docs/IMPROVEMENT_PLAN_2026-09-05.md (비공개 문서) 트랙 B2(실대장 표본 5~10개사).
        # d_dep == carry_gap 은 두 정산식에서 따라오는 항등식(원인은 전기, 당기 아님).
        prev_acc = a["prev_acc"]
        carry_gap = prev_acc - (cur.accumulated - cur.depreciation)   # 대장 − vcore
        if (exp_dep == cost - 1000 - prev_acc          # 대장 당기 = 종료년 정산행
                and cur.accumulated == cost - 1000     # vcore도 당기가 종료년
                and abs(carry_gap) <= 2 and d_acc == 0 and d_bk == 0):
            return Verdict("허용차", d_dep=d_dep,
                           note=f"전기말누계 승계차({carry_gap:+d}원) — 전기 이전 발생, "
                                f"당기 종료년 정산에서 흡수(누계·장부 일치)")

    # 감사인 설정 threshold — 범위 내 차이는 '허용차'로 별도 표기(일치로 뭉개지 않음)
    if tolerance > 0 and max(abs(d_dep), abs(d_acc), abs(d_bk)) <= tolerance:
        return Verdict("허용차", d_dep=d_dep, d_acc=d_acc, d_bk=d_bk,
                       note=f"허용차 내 차이(설정 ±{tolerance:,}원)")

    return Verdict("차이", d_dep=d_dep, d_acc=d_acc, d_bk=d_bk)


@dataclass
class RunResult:
    """대장 1건 실행 결과 — 자산별 (dict, Verdict) 쌍과 구조행 스킵 수."""
    items: List[tuple] = field(default_factory=list)   # (asset dict, Verdict)
    structural_skips: int = 0                          # 소계/합계 등 비자산 행
    tolerance: int = 0                                 # 적용된 허용차 설정(원)

    def counts(self) -> dict:
        c = {"일치": 0, "허용차": 0, "차이": 0, "검증불능": 0}
        for _, v in self.items:
            c[v.status] += 1
        return c


def verify_all(assets: List[dict], structural_skips: int = 0,
               unreadable: Optional[List[tuple]] = None,
               tolerance: int = 0) -> RunResult:
    """자산 dict 리스트 일괄 판정. unreadable = 리더가 분류한 (부분 dict, 사유) 목록."""
    r = RunResult(structural_skips=structural_skips, tolerance=tolerance)
    for a in assets:
        r.items.append((a, verify_asset(a, tolerance=tolerance)))
    for partial, reason in (unreadable or []):
        r.items.append((partial, Verdict("검증불능", reason=reason)))
    return r
