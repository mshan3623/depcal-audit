"""'차이'의 원인 추정 — 회사 금액이 흔한 다른 계산과 맞아떨어지는지 본다.

판정에는 쓰지 않는다. 맞아떨어지는 계산이 있을 때만 비고에 '추정:'으로 적고, 없으면 빈 글자를 돌려준다
(근거 없이 원인을 지어내면 감사인을 엉뚱한 곳으로 보낸다). 보는 것:

  1. 당기 상각비를 아예 계상하지 않음
  2. 다른 상각률 — 취득원가 ÷ 내용연수(1/n), 또는 1/n이어야 할 자산의 별표4율
  3. 당기는 맞고 전기 이전 누계가 다름 — 상각을 건너뛴 해, 전기 자본적지출
  4. 남은 장부가를 남은 내용연수로 나눔 — 전기 자본적지출, 내용연수(추정) 변경
"""
from depverify.reader import is_development_cost, is_similar_intangible
from vcore.intangible import similar_first_fiscal_year
from vcore.projection import MEMORANDUM
from vcore.rate_table import STATUTORY_PERMILLE, declining_balance_amount, straight_line_annual


def _uses_one_over_n(a: dict) -> bool:
    """이 도구가 당기를 1/n으로 재계산한 자산인가."""
    if not a["intang"]:
        return False
    return is_development_cost(a.get("account")) or (
        is_similar_intangible(a.get("account")) and a["fy"] >= similar_first_fiscal_year(a.get("fye", 12)))


def _fits_rate(a: dict, num: int, den: int, before: int, through: int) -> bool:
    """취득부터 줄곧 연 `취득원가 × num/den`으로 상각한 당기분·누계와 맞는가.

    회사마다 월·연 단위 끝수 처리가 달라 지난 개월수만큼(월 1원)의 어긋남은 같은 계산으로 본다.
    """
    cost, tol = a["cost"], through
    for cap in (cost - MEMORANDUM, cost):              # 비망가를 남기는 회사와 0까지 가는 회사
        acc = min(cost * num * through // (den * 12), cap)
        if through >= a["life"] * 12:
            acc = cap                                  # 내용연수 끝에는 남은 금액을 정리한다
        prev = min(cost * num * before // (den * 12), cap)
        if abs(a["exp_acc"] - acc) <= tol and abs(a["exp_dep"] - (acc - prev)) <= tol:
            return True
    return False


def likely_cause(a: dict, d_dep: int, d_acc: int) -> str:
    """'차이'인 자산 하나의 추정 원인. Δ는 재계산 − 회사. 짚이는 것이 없으면 ''."""
    if a.get("merger"):
        return ""                                      # 상각 개시월 규약이 달라 아래 비교가 성립하지 않는다
    cost, life, prev, dep = a["cost"], a["life"], a["prev_acc"], a["exp_dep"]
    declining = a.get("method", "정액법") == "정률법"
    fy_end, acq = a["fy"] * 12 + a.get("fye", 12), a["acq_y"] * 12 + a["acq_m"]
    last = a["disp_y"] * 12 + a["disp_m"] if a["disposed"] else fy_end
    before = max(0, fy_end - 12 - acq + 1)             # 전기말까지 지난 개월수
    through = min(last - acq + 1, life * 12)           # 당기말(처분월)까지, 내용연수 한도
    in_year = last - max(fy_end - 12, acq - 1)         # 당기 보유 개월수
    if in_year <= 0:
        return ""
    ours_prev = (a["exp_acc"] + d_acc) - (dep + d_dep)

    if dep == 0 and d_dep > 0:
        return "추정: 당기 상각비를 계상하지 않은 자산입니다 — 의도한 미상각(결산조정)인지 누락인지 확인하세요"

    one_over_n = _uses_one_over_n(a)
    if not declining and life in STATUTORY_PERMILLE:
        rate = STATUTORY_PERMILLE[life][0]
        # 두 계산의 차이가 끝수 허용폭과 비슷하면 어느 쪽인지 가릴 수 없다
        if rate * life != 1000 and max(abs(d_dep), abs(d_acc)) > 2 * through:
            if one_over_n and _fits_rate(a, rate, 1000, before, through):
                return (f"추정: 별표4 상각률({life}년 {rate / 1000:.3f})로 계산한 금액과 맞습니다 — 이 도구는 이 계정을 취득원가 ÷ "
                        f"내용연수로 계산합니다(시행령 §26①6·9)")
            if _fits_rate(a, 1, life, before, through):
                return (f"추정: 취득원가 ÷ 내용연수(1/{life})로 계산한 금액과 맞습니다 — 별표4 상각률({life}년 "
                        f"{rate / 1000:.3f})과의 기준 차이이며, 회계 목적 상각이면 오류가 아닐 수 있습니다")

    gap = ours_prev - prev                             # 양수 = 회사가 전기까지 덜 상각했다
    remaining = cost - prev - MEMORANDUM
    if before == 0 or gap == 0 or remaining <= 0 or prev + dep != a["exp_acc"]:
        return ""
    left = life * 12 - before
    annual = 0
    if declining:
        def yearly(months):
            return declining_balance_amount(cost - prev, life, months)
    else:
        annual = cost // life if one_over_n else straight_line_annual(cost, life)

        def yearly(months):
            return annual * months // 12
    # 내용연수 중 부분월만 남은 해는 그 월수로, 내용연수가 지났으면 보유 월수로 상각한다
    months = min(in_year, left) if left > 0 else in_year
    if dep == min(yearly(months), remaining) or (0 < left <= in_year and dep == remaining):
        head = "추정: 당기 상각비는 대장의 전기말상각누계액을 기초로 하면 맞습니다 — 차이는 전기 이전에 생긴 것입니다. "
        if abs(gap) <= before:
            return head + f"{abs(gap):,}원이라 전기 이전의 끝수 처리 차이로 보입니다"
        if gap < 0:
            return head + (f"전기까지 {-gap:,}원 더 상각했습니다. 전기 초과상각, 취득일·내용연수 변경 여부를 확인하세요")
        years = round(gap / annual) if annual else 0
        if years and abs(gap - years * annual) <= before + MEMORANDUM:   # 마지막 해는 비망가만큼 적다
            return head + f"전기까지 {gap:,}원(약 {years}년분) 덜 상각했습니다. 상각을 건너뛴 해가 있는지 확인하세요"
        return head + (f"전기까지 {gap:,}원 덜 상각했습니다. 상각을 건너뛴 기간이 있거나, 전기 이전 자본적지출로 "
                       f"취득원가가 커진 자산일 수 있습니다")
    if not declining and left > in_year:
        for base in (cost - prev, remaining):
            if abs(dep - base * in_year // left) <= 12:
                return (f"추정: 남은 장부가를 남은 내용연수({left}개월)로 나눈 금액과 맞습니다 — 전기 이전 자본적지출이나 "
                        f"내용연수(회계추정) 변경이 있었는지 확인하세요")
    return ""
