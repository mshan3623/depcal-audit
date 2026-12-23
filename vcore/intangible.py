"""
dep_vector — 무형자산 슬림 코어 (직접상각법, 별표4 상각률)
========================================================

무형자산은 정액법으로 상각하되, 감가상각누계액 계정을 쓰지 않고 취득원가에서 직접
차감하는 직접상각법을 쓴다. 직접상각은 **표시(재무제표) 차이일 뿐 상각액·장부가는
정액법과 동일** — 엔진 수치에는 영향이 없다.

상각률은 법인세법 [별표4] 정액법 상각률을 사용한다 (= round(cost × 별표4율)).
  - 4·5·8·10년: 별표4율 = 1/내용연수 → 1/n 직접 나눗셈과 동일(과거 실무가 4·5년이라 무차이)
  - 3·6·7·9·11·12…년: 별표4율은 1/n을 소수 3자리 절사 → 1/n과 다름. **별표4가 정답.**
    (사용자 도메인 판단 2026-06-02: 무형도 별표4 상각률을 쓴다.)

따라서 무형자산 = 유형 정액법과 회계연도 수치 동일. 단 **개발비**(시행령 §26①6)와 **그 밖의
유사 무형자산**(§24①2차목·§26①9, 2025-02-28 신설)은 별표4가 아닌 1/n 경과월수 비례라 따로 둔다(아래). 단순취득·자본적지출·양도 모두
유형 정액법 슬림을 그대로 재사용한다.

주의: 무형 검증의 oracle은 별표4(=유형 정액 슬림)다. 과거 core/dep_intang_engine.py 의
무형 함수는 base_annual = int(cost // life) 로 1/n 직접 나눗셈이라 3·6·7·9년 등에서
별표4와 어긋났으나, 2026-06-16부터 core(depreciation_engine)의 무형 경로 전체가 유형
정액 함수를 재사용해 별표4로 통일됐다(core==vcore 1원 일치). dep_intang_engine 의 1/n
함수는 단위 테스트가 직접 호출하므로 잔존하나 실행 경로에서는 더 이상 쓰이지 않는다.
"""

from itertools import count
from typing import List

from vcore import straight_line, capex, disposal, monthly
from vcore.monthly import Month
from vcore.rate_table import STATUTORY_PERMILLE, straight_line_annual
from vcore.projection import (
    FiscalYearRow, first_fiscal_year, standard_acq_month, validate_asset_inputs,
)

# 무형자산 = 별표4 정액법. 직접상각은 표시 차이일 뿐 수치 동일 → 유형 정액 슬림 재사용.
schedule = straight_line.schedule
schedule_with_increase = capex.schedule_with_increase
schedule_full_disposal = disposal.schedule_full_disposal
schedule_partial_disposal = disposal.schedule_partial_disposal


# ── 개발비 (시행령 §26①6) ─────────────────────────────────────────────────
# 개발비는 별표4가 아니다: "20년의 범위에서 연단위로 신고한 내용연수에 따라 매 사업연도별
# 경과월수에 비례하여 상각". 즉 연 상각액 = 취득가액 ÷ 내용연수(1/n). 별표4율과 1/n은
# 4·5·8·10·20년에서만 같고 3·6·7·9년 등에서 갈린다(1억·3년: 별표4 33,300,000 vs
# 1/n 33,333,333 — 외부 평가 2026-09-26 ④). 일반 무형(영업권·특허권 등)은
# 계속 별표4 정액이다(§26①1 정액법 + 시행규칙 [별표 4] 상각률).
# 끝수·월할·종료해·비망 1,000원은 정액법 골격을 그대로 따른다(연 상각액 산식만 다르다).
DEVELOPMENT_COST_MAX_LIFE = 20


def development_cost_annual(cost: int, life_years: int) -> int:
    """개발비 연 상각액 = 절사(취득가액 ÷ 신고내용연수), 정수 산술.

    끝수 규칙은 §26①6에 없다. 상각범위액을 넘지 않는 절사로 정했다(사용자 결정 2026-10-14) —
    종전 4사5입은 2,912/18,240 조합에서 문언 비례값보다 1원 컸다. 끝수는 종료해가 흡수한다.
    """
    if isinstance(life_years, bool) or not isinstance(life_years, int) \
            or not 1 <= life_years <= DEVELOPMENT_COST_MAX_LIFE:
        raise ValueError(f"개발비 내용연수는 1~{DEVELOPMENT_COST_MAX_LIFE}년입니다 "
                         f"(시행령 §26①6, life_years={life_years!r})")
    return cost // life_years


def dev_monthly(cost: int, life_years: int, acq_month: int) -> List[Month]:
    """개발비 표준형 월별 — 정액 골격에 연 상각액만 1/n."""
    annual = development_cost_annual(cost, life_years)
    return monthly.standard_monthly(cost, life_years, acq_month,
                                    lambda book, miy: (annual * miy) // 12)


def schedule_development_cost(cost: int, life_years: int, acq_year: int, acq_month: int,
                              fiscal_end_month: int = 12) -> List[FiscalYearRow]:
    """개발비 회계연도별 상각표 (임의 결산월)."""
    validate_asset_inputs(cost, acq_month, fiscal_end_month)
    m_std = standard_acq_month(fiscal_end_month, acq_month)
    months = monthly.settle_terminal_evenly(dev_monthly(cost, life_years, m_std))
    return monthly.group(months, first_fiscal_year(acq_year, acq_month, fiscal_end_month))


def schedule_full_disposal_development_cost(cost: int, life_years: int, acq_year: int,
                                            acq_month: int, disp_year: int, disp_month: int,
                                            fiscal_end_month: int = 12) -> List[FiscalYearRow]:
    """개발비 전체양도(폐기) — 양도월까지 상각(더존식)."""
    return disposal._schedule_full_disposal(dev_monthly, cost, life_years, acq_year, acq_month,
                                            disp_year, disp_month, fiscal_end_month)


# ── 그 밖의 유사 무형자산 (시행령 §24①2차목 · §26①9) ──────────────────────────
# 2025-02-28 신설(대통령령 제35350호). "연 단위로 신고한 내용연수(기업회계기준에 따른 내용연수)에
# 따라 매 사업연도별 경과월수에 비례하여 상각" — 무신고면 5년 균등(§26④6). 부칙 제6조: 시행일이
# 속하는 사업연도에 감가상각하는 경우부터. 그 전 사업연도는 종전 규정(별표4 정액)이라, 이미 보유하던
# 자산은 적용 사업연도부터 연 상각액만 바뀌고 누계는 이어진다. 끝수는 개발비와 같이 절사한다.
# 단 별표4율이 정확히 1/n인 연수(5·8·10년 등)는 개정으로 달라질 금액이 없으므로 별표4 함수(4사5입, 더존 실측)를
# 그대로 쓴다 — 절사로 바꾸면 5년 소프트웨어의 약 40%가 FY2025부터 1원씩 어긋난다.
SIMILAR_INTANGIBLE_MAX_LIFE = 60      # 법정 상한은 없다 — 엔진 입력 범위(별표4와 같은 상한)


def one_over_n_equals_byeolpyo4(life_years: int) -> bool:
    """별표4 정액률이 정확히 1/n인 연수인가 (2·4·5·8·10·20·25·40·50년)."""
    return life_years in STATUTORY_PERMILLE and STATUTORY_PERMILLE[life_years][0] * life_years == 1000


def similar_first_fiscal_year(fiscal_end_month: int = 12) -> int:
    """유사 무형자산 1/n 상각을 처음 적용하는 사업연도 — 2025-02-28이 속하는 사업연도."""
    return first_fiscal_year(2025, 2, fiscal_end_month)


def similar_monthly(acq_year: int, acq_month: int, fiscal_end_month: int = 12):
    """유사 무형자산의 표준형 월별 함수를 만든다 — 적용 사업연도 전은 별표4, 그 뒤는 1/n."""
    old_years = (similar_first_fiscal_year(fiscal_end_month)
                 - first_fiscal_year(acq_year, acq_month, fiscal_end_month))

    def build(cost: int, life_years: int, acq_month_std: int) -> List[Month]:
        if isinstance(life_years, bool) or not isinstance(life_years, int) \
                or not 1 <= life_years <= SIMILAR_INTANGIBLE_MAX_LIFE:
            raise ValueError(f"유사 무형자산 내용연수는 1~{SIMILAR_INTANGIBLE_MAX_LIFE}년입니다 "
                             f"(life_years={life_years!r})")
        same = one_over_n_equals_byeolpyo4(life_years)
        old = straight_line_annual(cost, life_years) if same or old_years > 0 else 0
        new = old if same else cost // life_years
        index = count()                    # standard_monthly는 회계연도마다 순서대로 한 번 부른다

        def yearly(_book, months):
            annual = old if next(index) < old_years else new
            return (annual * months) // 12

        months = monthly.standard_monthly(cost, life_years, acq_month_std, yearly)
        # 별표4율 × n > 1인 연수는 내용연수보다 먼저 끝난다 — 0원 꼬리 해를 남기지 않는다(INC-11)
        while sum(m.amount for m in months if m.fy_index == months[-1].fy_index) == 0:
            months = [m for m in months if m.fy_index != months[-1].fy_index]
        return months

    return build


def schedule_similar_intangible(cost: int, life_years: int, acq_year: int, acq_month: int,
                                fiscal_end_month: int = 12) -> List[FiscalYearRow]:
    """유사 무형자산 회계연도별 상각표 (임의 결산월)."""
    validate_asset_inputs(cost, acq_month, fiscal_end_month)
    fn = similar_monthly(acq_year, acq_month, fiscal_end_month)
    months = fn(cost, life_years, standard_acq_month(fiscal_end_month, acq_month))
    return monthly.group(monthly.settle_terminal_evenly(months),
                         first_fiscal_year(acq_year, acq_month, fiscal_end_month))


def schedule_full_disposal_similar_intangible(cost: int, life_years: int, acq_year: int,
                                              acq_month: int, disp_year: int, disp_month: int,
                                              fiscal_end_month: int = 12) -> List[FiscalYearRow]:
    """유사 무형자산 전체양도(폐기) — 양도월까지 상각(더존식)."""
    validate_asset_inputs(cost, acq_month, fiscal_end_month)
    return disposal._schedule_full_disposal(similar_monthly(acq_year, acq_month, fiscal_end_month),
                                            cost, life_years, acq_year, acq_month,
                                            disp_year, disp_month, fiscal_end_month)
