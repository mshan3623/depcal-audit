"""적법성 점검 — 재계산 대조가 원리적으로 잡지 못하는 축.

`verdict.py`는 "대장에 적힌 방법·연수대로 다시 계산하면 회사 값이 나오는가"를 본다.
그래서 **대장이 법령에 어긋난 방법을 쓰고 있어도, 그 방법대로 계산이 맞으면 '일치'가
나온다.** 계산은 맞고 적법성은 틀린 거짓 일치다.

항목은 두 묶음이다. ⓐ 업무용승용차(`check_vehicles`, 아래 설명) ⓑ 그 밖의 세법 상각 기준(`check_tax_basis`,
2026-12-23) — 건축물 정률법, 법정 내용연수·내용연수범위(시행규칙 별표3·5·6), 상각하지 않는 자산, 2025년 신설
유사 무형자산 해당 여부. ⓑ는 회사가 회계 목적 내용연수를 썼다면 정상일 수 있어 역시 '확인할 자산'일 뿐이다.

업무용승용차 (법인세법 §27조의2, 시행령 §50조의2).

  시행령 §50조의2 ③
    "업무용승용차는 제26조제1항제2호 및 제28조제1항제2호에도 **불구하고** 정액법을
     상각방법으로 하고 내용연수를 5년으로 하여 계산한 금액을 감가상각비로 하여 손금에
     산입**하여야 한다**."

  → 정률법을 신고한 법인이라도, 신고 내용연수와 무관하게 승용차는 5년 정액이 **강제**다.
    상각범위액 계산 자체를 규율하므로 이 엔진의 스코프 안이다(800만원 한도·이월 추인은
    세무조정 영역이라 범위 밖 — 아래 참고 안내만 한다).

**판정이 아니라 검토 지원이다.** 대장만으로는 업무용승용차 해당 여부를 확정할 수 없다:
  - 대상은 「개별소비세법」 §1②3호 승용자동차 — 화물차·승합차(9인승 이상)·경차는 제외
  - 운수업·자동차판매업 등에서 직접 사용하는 영업용, 연구개발용은 제외 (시행령 §50조의2 ①)
  - 계정과목·자산명은 회사가 붙인 이름일 뿐 차종을 확정하지 않는다
따라서 후보를 **뽑아 보여주고 근거를 제시**하며, 해당 여부와 결론은 감사인이 판단한다.
"""
from dataclasses import dataclass
from typing import List, Optional

from depverify.reader import account_key, is_development_cost, is_similar_intangible
from vcore.intangible import one_over_n_equals_byeolpyo4, similar_first_fiscal_year
from vcore.rate_table import STATUTORY_PERMILLE, straight_line_annual

#: 업무용승용차 후보를 뽑는 계정과목·자산명 힌트. 넓게 잡아 후보를 놓치지 않고,
#: 해당 여부 판단은 감사인에게 맡긴다(좁게 잡아 놓치는 쪽이 감사에서 더 위험하다).
VEHICLE_HINTS = ("차량운반구", "차량", "승용차", "승용자동차", "자동차")

#: 시행령 §50조의2 ③이 강제하는 상각 요건
REQUIRED_METHOD = "정액법"
REQUIRED_LIFE = 5

#: 5년 정액 강제는 2016.1.1 이후 개시 사업연도에 취득한 차량부터다(2016.2.12 시행령 부칙
#: 적용례). 그 전에 취득해 정률법으로 상각해 온 차량은 종전 방법이 적법하다 — 조건 없이
#: 점검하면 비망가로 보유 중인 2015년 이전 차량이 '요건 불일치'로 뜬다(외부 평가 2026-09-26).
#: 결산월이 12월이 아니면 2016년 초 취득분도 2015년 개시 사업연도일 수 있으나, 그 경계는
#: 후보로 남겨 감사인이 판단한다(놓치는 쪽이 더 위험하다).
FORCED_FROM_YEAR = 2016

#: 법 §27조의2 ③ 감가상각비 손금 한도(업무사용금액 기준). 부동산임대업 주업 등은 400만원(⑤).
ANNUAL_DEDUCTION_CAP = 8_000_000


@dataclass
class Finding:
    asset_name: str
    account: str
    issue: str          # 점검 항목
    detail: str         # 관측된 값
    basis: str          # 법령 근거


def _is_vehicle_candidate(a: dict) -> bool:
    text = f"{a.get('account') or ''} {a.get('asset_name') or ''}"
    return any(h in text for h in VEHICLE_HINTS)


def check_vehicles(assets: List[dict]) -> List[Finding]:
    """업무용승용차 후보 중 상각방법·내용연수가 법정 요건과 다른 자산을 뽑는다.

    무형자산은 대상이 아니므로 제외한다.
    """
    out: List[Finding] = []
    for a in assets:
        if a.get("intang") or not _is_vehicle_candidate(a):
            continue
        name = a.get("asset_name") or a.get("asset_code") or "(식별정보 없음)"
        account = a.get("account") or ""
        method, life = a.get("method"), a.get("life")

        wrong = []
        acq_y = a.get("acq_y")
        forced = acq_y is None or acq_y >= FORCED_FROM_YEAR   # 취득연도 미상은 후보로 남긴다
        if forced and method and method != REQUIRED_METHOD:
            wrong.append(f"상각방법 {method}")
        if forced and life is not None and life != REQUIRED_LIFE:
            wrong.append(f"내용연수 {life}년")
        if wrong:
            out.append(Finding(
                name, account, "업무용승용차 상각 요건 불일치",
                f"{' · '.join(wrong)} (법정: {REQUIRED_METHOD} {REQUIRED_LIFE}년, "
                f"취득 {a.get('acq_y')}-{a.get('acq_m'):02d})",
                "법인세법 시행령 §50조의2 ③"))

        dep = a.get("exp_dep") or 0
        if dep > ANNUAL_DEDUCTION_CAP:
            out.append(Finding(
                name, account, "감가상각비 손금 한도 초과 가능",
                f"당기상각 {dep:,}원 > {ANNUAL_DEDUCTION_CAP:,}원. "
                f"업무사용비율을 곱한 금액 기준으로 판단하며 초과분은 이월 손금산입 대상",
                "법인세법 §27조의2 ③ (부동산임대업 주업 등은 400만원 — 같은 조 ⑤)"))
    return out


# ── 그 밖의 세법 상각 기준 ────────────────────────────────────────────────

#: 무형자산의 법정 내용연수 — 시행규칙 [별표 3] (신고로 고를 수 없는 고정값, 2025-03-21 개정본 대조)
STATUTORY_INTANGIBLE_LIFE = {
    **dict.fromkeys(("영업권", "디자인권", "의장권", "실용신안권", "상표권"), (5,)),
    "특허권": (7,),
    "산업재산권": (5, 7),                 # 특허·실용신안·디자인·상표권을 묶은 계정 — 어느 쪽인지 알 수 없다
    **dict.fromkeys(("어업권", "양식업권", "채취권", "유료도로관리권", "수리권", "전기가스공급시설이용권",
                     "공업용수도시설이용권", "수도시설이용권", "열공급시설이용권"), (10,)),
    **dict.fromkeys(("광업권", "전신전화전용시설이용권", "전용측선이용권", "하수종말처리장시설관리권",
                     "수도시설관리권"), (20,)),
    "철도시설관리권": (30,),
    "댐사용권": (50,),
}
#: 특허권은 2015-03 시행규칙 개정으로 10년 → 7년(개정 후 취득분부터). 그 전 취득분은 둘 다 받아들인다.
PATENT_OLD_LIFE, PATENT_CHANGED = 10, (2015, 3)

#: 사용기간·등록기간으로 균등 상각하는 무형자산 (시행령 §26①7·8) — 이 도구는 별표4로 계산한다
PERIOD_BASED = ("사용수익기부자산가액", "사용수익기부자산", "주파수이용권", "공항시설관리권", "항만시설관리권")

#: [별표 5] 구분 1 — 공구·기구·금형·비품 4~6년 (차량은 업무용승용차 점검이 따로 본다)
TOOL_ACCOUNTS = {"비품", "집기비품", "공구", "기구", "공구와기구", "공구기구", "공기구", "공기구비품",
                 "공구기구비품", "금형"}
TOOL_LIFE = range(4, 7)
#: [별표 5] 구분 3·4와 비고 3의 범위를 모두 합친 것. 대장으로는 건물 구조를 알 수 없어, 어떤 구조로도
#: 나올 수 없는 연수만 올린다.
BUILDING_LIFE = {*range(8, 13), *range(15, 26), *range(30, 51)}
#: [별표 6] 업종별 자산 전체 범위(4년의 하한 3 ~ 20년의 상한 25). 업종을 모르므로 전체 범위 밖만 올린다.
INDUSTRY_LIFE = range(3, 26)

#: 점검 항목 이름 — 요약·보고서가 '무엇을 봤는지' 적는 데 쓴다
CHECKED = ("업무용승용차 점검, 건축물 정률법, 무형자산 법정 내용연수, 내용연수범위, 상각하지 않는 자산, "
           "유사 무형자산(2025년 신설) 해당 여부")


def _check_intangible(a: dict, key: str) -> Optional[tuple]:
    life = a["life"]
    if key in PERIOD_BASED:
        return ("사용기간 균등 상각 대상 무형자산",
                "사용수익기간·등록기간으로 균등 상각하는 자산인데 이 도구는 별표4 정액으로 재계산했습니다 — "
                "'일치'·'차이' 모두 따로 확인하세요", "법인세법 시행령 §26①7·8")
    legal = STATUTORY_INTANGIBLE_LIFE.get(key)
    if legal:
        if key in ("특허권", "산업재산권") and (a["acq_y"], a["acq_m"]) <= PATENT_CHANGED:
            legal = (*legal, PATENT_OLD_LIFE)
        if life not in legal:
            return ("무형자산 법정 내용연수와 다름",
                    f"내용연수 {life}년 (법정: {'·'.join(map(str, legal))}년)",
                    "법인세법 시행령 §28①1, 시행규칙 [별표 3]")
        return None
    if is_development_cost(key) or is_similar_intangible(key) or a["fy"] < similar_first_fiscal_year(a.get("fye", 12)):
        return None
    if life not in STATUTORY_PERMILLE or one_over_n_equals_byeolpyo4(life):
        return None                                    # 두 방식의 금액이 같은 연수(5·8·10년 등)
    return ("유사 무형자산(1/n 상각) 해당 여부",
            f"내용연수 {life}년 — 이 도구는 별표4로 재계산했습니다(연 {straight_line_annual(a['cost'], life):,}원). "
            f"'그 밖의 유사 무형자산'이면 취득원가 ÷ 내용연수(연 {a['cost'] // life:,}원)입니다",
            "법인세법 시행령 §24①2차목·§26①9 (2025-02-28이 속하는 사업연도부터)")


def _check_tangible(a: dict, key: str) -> List[tuple]:
    life = a["life"]
    building = any(w in key for w in ("건물", "구축물", "건축물"))
    if key == "토지" or "건설중" in key or "건설가" in key:
        return [("상각하지 않는 자산에 상각비 계상", f"당기상각 {a['exp_dep']:,}원",
                 "법인세법 §23①, 시행령 §24③ (토지, 건설 중인 자산)")]
    out = []
    if building and a["method"] == "정률법":
        out.append(("건축물 정률법", "상각방법 정률법 (건축물은 정액법만 가능)", "법인세법 시행령 §26①1"))
    if building:
        # 부속설비를 건물과 나눠 업종별 자산으로 처리하면 별표6을 쓸 수 있다(별표5 비고 2)
        allowed = life in BUILDING_LIFE or ("부속" in key and life in INDUSTRY_LIFE)
        span, basis = "8~12·15~25·30~50년", "시행규칙 [별표 5]"
    elif key in TOOL_ACCOUNTS:
        allowed, span, basis = life in TOOL_LIFE, "4~6년", "시행규칙 [별표 5]"
    else:
        allowed, span, basis = life in INDUSTRY_LIFE, "업종 전체 3~25년", "시행규칙 [별표 6]"
    if not allowed:
        out.append(("내용연수범위 밖", f"내용연수 {life}년 (범위: {span})", f"법인세법 시행령 §28①2, {basis}"))
    return out


def check_tax_basis(assets: List[dict]) -> List[Finding]:
    """업무용승용차 말고 세법 상각 기준과 다른 자산. 당기 상각비가 0이면 당기 손금에 영향이 없어 뺀다."""
    out: List[Finding] = []
    for a in assets:
        key = account_key(a.get("account"))
        if not a.get("exp_dep") or not key or (not a.get("intang") and _is_vehicle_candidate(a)):
            continue
        if a["intang"]:
            hit = _check_intangible(a, key)
            hits = [hit] if hit else []
        else:
            hits = _check_tangible(a, key)
        name = a.get("asset_name") or a.get("asset_code") or "(식별정보 없음)"
        out += [Finding(name, a["account"], *h) for h in hits]
    return out


def check_all(assets: List[dict]) -> List[Finding]:
    return check_vehicles(assets) + check_tax_basis(assets)


def unchecked_note(unchecked: int) -> str:
    """점검은 읽을 수 있는 자산만 본다 — 검증불능 행은 차량이어도 빠진다(감사 2026-09-23)."""
    return f" — 단 검증불능 {unchecked}건은 점검하지 못함" if unchecked else ""


def summary_lines(findings: List[Finding], unchecked: int = 0) -> List[str]:
    """stdout·화면 공용 요약. 점검 항목이 없어도 '검사했다'는 사실을 남긴다."""
    if not findings:
        return ["  적법성 점검: 확인할 후보 없음" + unchecked_note(unchecked) + f" ({CHECKED})"]
    lines = [f"  ⚠ 적법성 점검: {len(findings)}건 — 재계산 '일치'와 별개로 확인 필요"
             + unchecked_note(unchecked)]
    for f in findings:
        lines.append(f"    [{f.issue}] {f.asset_name} ({f.account})")
        lines.append(f"       {f.detail}")
        lines.append(f"       근거: {f.basis}")
    return lines
