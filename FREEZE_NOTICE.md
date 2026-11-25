# Code Freeze Notice

## Status: 🧊 박제 (2026-11-19) — `archive/core/`

> **2026-11-19 박제.** core는 대조 축에서 내려 `archive/core/`로 옮겼고 패키지로 설치하지 않는다. 실행 코드도
> 테스트도 core를 import하지 않는다. 살아 있는 마지막 커밋은 태그 `core-oracle-final`이다. 아래는 그 전까지의
> 동결·봉인 기록이며, 본문의 `core/…`·`tests/…` 경로는 지금 `archive/core/…`·`archive/tests/…`에 있다.
> 박제 뒤로 core는 고치지 않는다 — 아래 "수정 허용 사유"는 봉인 기간(2024-11-27 ~ 2026-11-19)의 규칙이다.

**Effective Date**: 2024-11-27 (v2.0.0 Production Release — 동결 발효일)
**Current Version**: `vcore/__init__.py`의 `__version__` — 손으로 적지 않는다(단일 진실원). Code Freeze 예외 이력은 아래 Version History 참조.
**Status**: 박제 — 실행 경로·테스트 모두에서 배제, `archive/core/`에 보존 (그 전: Oracle-Only 봉인)

---

## What is Code Freeze?

이 모듈은 **프로덕션 준비 완료** 상태로, 다음 사유 외에는 **코드 수정이 금지**됩니다:

1. **심각한 회계 오류**: 계산 결과의 정확성에 영향을 주는 버그 발견 시
2. **보안 취약점**: 보안 패치가 필요한 경우

(과거 사유 "한국 세법 변경"은 2026-07-02 oracle-only 봉인 선언으로 제외 — 아래 참조.
세법 변경은 `vcore/`에만 반영하고, core 대조 테스트는 그 시점 상각률표 기준 스냅샷으로 그대로 둔다.)

---

## Oracle-Only 봉인 선언 (2026-07-02)

`docs/TRUTH_MATRIX.md` 결착 로직 발동(모든 라이브 경로가 vcore 외부기준 검증 완료) 시점에
core의 거취를 결착한다.

- **core는 실행 경로에서 완전 배제**된다. 선언 당시에는 `dep_common`의 상수·타입
  (`STRAIGHT_LINE_RATES`, `DepreciationMethod`, `AssetFinancials` 등)이 라이브 의존으로 남아 있었으나,
  상각률표 정본이 `vcore/rate_table.py`로 옮겨진 뒤로 **실행 코드의 core import는 0건**이다
  (`tests_vector/test_core_is_oracle_only.py`가 고정). core를 부르는 것은 `tests_vector/`·`tests/`의
  골든 대조·불변식 테스트뿐이다.
- `core/dep_intang_engine.py`는 실행 경로 미사용(무형자산은 `vcore/intangible.py`가
  유형 정액 슬림을 재사용) — 불변식 테스트(`tests/test_disposal_invariants.py`)가
  직접 호출하므로 코드는 보존하되 **테스트 전용**으로 취급한다.
- 세법 변경 시 수정은 `vcore/`에만 반영한다. core 대조 테스트는 그 시점 상각률표
  기준 스냅샷으로 동결.

**이 봉인은 영구 상태가 아니라 과도기다.** 장기 목표(사용자 방향 결정, 2026-07-02) —
vcore가 core의 모든 기능을 병렬·독립적으로 오류 없이 재현한다고 확인되면(패리티는
사실상 충족, 무오류 확인은 core-vcore 상호대조로 계속 진행 중), core는 대조 축
역할 자체를 접고 순수 보존(박제)으로 넘어간다. 그 전까지는 core-vcore 이탈이
발견될 때마다 어느 쪽이 확실히 틀렸는지 판정해 고친다(제거하고 우회하지 않는다) —
2026-07-02 원단위 round() 수정(아래 v3.3.0)이 그 실례다.

---

### 박제 체크리스트 (2026-11-19 전부 닫힘 — 박제 완료)

core를 대조 축에서 내리고 순수 보존으로 넘기는 조건이었다. 여섯 칸이 모두 닫혀 2026-11-19 박제했다.

- [x] **실행 코드의 core import 0건** — `tests_vector/test_core_is_oracle_only.py`가 고정.
- [x] **core만 검사하던 불변식을 vcore에 건다** — `tests/test_disposal_invariants.py`(84)·
  `tests/test_fiscal_period_view.py`(17)의 성질을 `tests_vector/test_disposal_invariants_vcore.py`가
  운영 진입점과 사건별 경로 양쪽에 건다(207건, 2026-11-18). core 쪽 두 파일은 `archive/tests/`로 옮겼다.
- [x] **긴 연수에서도 core == vcore** — 이벤트 동등성을 7·14·30·41년으로 넓혀 불일치 0
  (`tests_vector/test_slim_vs_reference.py`), 무작위 불변식 상시화(`tests_vector/test_fuzz_invariants.py`).
- [x] **core를 부르는 테스트 17개 파일의 처분** (2026-11-19)
  - **core가 유일한 기대값**이던 격자(`test_slim_vs_reference.py`·`test_golden_core_vs_vcore.py`)는 박제 직전
    core 산출 4,005건(거절 24건 포함)을 `tests_vector/fixtures/core_reference_snapshot.json`으로 떠서 계속
    대조한다. 스냅샷이 core 산출과 같은지는 `archive/verify_core_snapshot.py`가 재계산한다(불일치 0).
  - 손계산·법령 참조모델과 나란히 core도 대조하던 13개 파일은 core 호출만 걷어냈다. 내린 것은 core **자체**를
    검사하던 테스트다 — 손계산 대비 core, core 거울, core 입력 가드, 상각률표 독립 증인. vcore 쪽 검사는 그대로다.
  - core만 부르던 2개 파일은 `archive/tests/`로 옮겼다.
- [x] **공통포맷 어댑터**(`convert_common_data_to_financials`·`calculate_from_common_format`)와
  **`extract_fiscal_period`의 처분** — 운영 호출처 0건이라 vcore로 옮기지 않고 **core와 함께 보존**한다
  (결정 2026-11-19). 입력 가드 봉인(INC-08·INC-26) 테스트는 태그 `core-oracle-final`에 남는다.
- [x] **박제 방식** — 태그 `core-oracle-final`을 찍고 `archive/`로 옮겼다(결정 2026-11-19). `core`는 패키지
  목록(`pyproject.toml`)에서 뺐다. 저장소 루트의 `_archive/`는 로컬 전용으로 `.gitignore`에 걸려 있어 추적되는
  이름 `archive/`를 썼다.

참조 0건인 코드(`core/utils.py`의 `safe_int_conversion` 외 전부 약 250줄, `depreciation_engine.
test_complete_system_comprehensive` 약 110줄, `dep_common.calculate_remaining_days`·`calculate_proration`)는
박제와 함께 그대로 보존했다 — 봉인된 파일을 계산과 무관한 이유로 고치지 않기 위해서다.

---

## v3.3.0(dep_vector) Code Freeze 예외 적용 (2026-07-02)

위 사유 2번(심각한 회계 오류)에 해당하는 변경 사항. `dep_tang_engine.py`·`dep_intang_engine.py`·
`depreciation_engine.py`의 원단위 `round()` 11곳이 Python 내장 banker's rounding(x.5→짝수)을
그대로 쓰고 있었음을 발견 — 상용/세법 4사5입 관행과 정확히 x.500인 금액에서 1원 갈릴 수 있는
미검증 잠복 결함이었다(A사 실측 99건엔 x.500 자산이 없어 그동안 미발견). `dep_common.round_half_up`
로 전부 교체. 패치 전후 core 자체 회귀(`tests/` 216개) 전부 무변화로 안전성 확인 후 적용 —
상세는 `CHANGELOG.md` [3.3.0] 참조.

**주의**: 이 수정이 바로 위 "Oracle-Only 봉인 선언"이 명시한 원칙(core 자체의 확실한
결함이 발견되면 봉인보다 정확성 수정 우선)의 첫 실례다.

---

## v3.4.0(dep_vector) Code Freeze 예외 적용 (2026-07-25)

같은 사유 2번에 해당하는 두 번째 실례. `dep_tang_engine.py` 정액·정률 2곳의 비망가 캡
조건(`if remaining > 0 and yearly > remaining`)이 **이미 비망가에 도달한 자산에서 캡을 통째로
건너뛰어** 계속 상각했고, 그 초과분이 종료해에 음수 상각으로 되돌아왔다(취득원가 약 4만원
이하 대역에서만 발화 — 실무 금액대는 전건 정상이라 손계산 골든·더존 실측 어디에도
안 걸렸다). vcore를 고치면서 oracle을 결함째 두면 core↔vcore 거울 스윕의 의미가 깨지므로
동반 수정. core 자체 회귀 무변화 확인 후 적용 — 상세는 `CHANGELOG.md` [3.4.0] 참조.

---

## v3.8.1(dep_vector) Code Freeze 예외 적용 (2026-10-14 T4)

**같은 사유 2번 — 테스트가 닿지 않던 core 분기의 확실한 오류(감사 2026-10-14 T4, INC-26).** 뮤테이션
감도 측정에서 core 분기 4곳 중 3곳의 변이를 아무 테스트도 잡지 못했고(M26~M28), 그 분기에 불변식
(전기말 누계로 당기만 계산 == 전체 계산의 당기)을 대 보자 결함이 드러났다.
- `dep_tang_engine.py` 정액 분리자산: 종료해에 연상각액만 상각해 잔재(1억·3년 99,000원)를 남김 → 잔재 흡수.
- `dep_tang_engine.py` 전기말 확정 + 부분양도: 월 벡터 대신 잔존원가 연상각액으로 따로 계산해 전체 계산과
  갈림(종료해 59,000원, 그 밖 1~3원, 양도 누계 절사). vcore에 대응 기능이 없고 실측 앵커도 없어 고칠 정답이
  없다 → 정률(G18-④)과 같이 **거절**. 무형 경로도 같은 함수로 보내 같은 거절(종전엔 전부양도로 흘렀다).
- `depreciation_engine.py`: 공통포맷 상각방법을 명시 목록으로(모르는 표기 거절), 부분양도 판정 기준을
  통합 취득원가로, 무형 capex + 부분양도를 정액·정률과 같은 vcore 위임으로(위임 블록 3벌 → 헬퍼 1개).
수정 후 core↔vcore 무작위 4,000건 1원 일치, pytest 전체 통과.

## v3.8.0(dep_vector) Code Freeze 예외 적용 (2026-09-26, 2026-10-14)

**INC-16 (2026-09-26, e62702c, `dep_tang_engine.py`) — 기록 누락분을 2026-10-14 감사(M8)에서 보충.**
시행령 §26⑥: 정률 잔존가액(취득가액 5%)은 미상각잔액이 **최초로** 5% 이하가 되는 사업연도에 가산한다.
core·vcore 모두 '내용연수 종료해'로 정리해 708조합 중 139개에서 1년 늦었다(외부 평가 2026-09-26 ①).
정률 주경로의 상각 종료월을 5% 교차 해로 당기고 분리자산 분기를 동반 수정했다. 당시 이 문서에 기록하지
않았다 — 22개 core 커밋 중 문서화 예외가 6건뿐이던 공백의 한 사례.

**INC-18 (2026-10-14, `dep_tang_engine.py`) — 같은 사유 2번.** INC-16이 base 벡터를 **증가 전 원가**
기준으로 미리 잘라, 자본적지출로 커진 장부가가 통합 취득가액(§72⑤2: 자본적 지출은 취득가액에 가산)의
5%를 넘는데도 한 해 먼저 일괄 정리했다(1억·20년 + 3천만: FY2039 7,609,815 — 정답 FY2039 1,065,512,
FY2040 정리). core와 vcore가 같은 해석을 공유해 거울이 침묵했다(INC-16과 같은 '공유 해석'). 고친 것:
base 함수에 `five_percent_cut` 옵션, 이벤트 경로(자본적지출·부분양도 정률)는 절단 전 base를 스케일한 뒤
`_cut_at_five_percent`가 구간별 취득가액(원가 → 원가+증가액 → 양도 후 잔존 취득가액)으로 교차를 다시
판정. 이벤트가 상각 종료 후인지는 이벤트 없는 스케줄(`_natural_end_declining`)로 판정한다. vcore와 코드
공유 없이 각자 고쳤고(독립 증인 유지), 수정 후 거울은 EARLY 139조합 × 자본적지출 3·부분양도 2(695건)와
무작위 5,999건(2~60년 × 결산월 5종 × 극단 비율 포함)에서 1원 일치.

## v3.7.0(dep_vector) Code Freeze 예외 적용 (2026-09-23)

같은 사유 2번의 네 번째 실례이자 v3.6.0의 연장이다(감사 2026-09-23 A2, INC-13). v3.6.0은 **상각률**
곱셈만 정수 관문으로 옮겼고, **비율**(부분양도 잔존비율 `1.0 − D/cost`, 자본적지출 증가비율
`(B+증가액)/B`) 곱셈은 float로 남아 있었다. 55% 양도면 2,000,000 × 0.45 = 900,000이 899,999가 되는 식으로
정확한 정수 결과가 1원 내려갔다 — **5년 자산에서도** 발화(퍼센트 양도 표본의 약 13%). vcore가 같은
산식이라 거울이 눈이 멀어 있었고, 골든의 양도 비율은 우연히 float가 정확한 값이었다.
`dep_tang_engine.py`·`dep_intang_engine.py`·`depreciation_engine.py`의 금액×비율 사이트를 전부
`x × 분자 // 분모`(절사)와 `(2·x·분자 + 분모) // (2·분모)`(4사5입) 정수 산술로 교체 — 비율 의미
(잔존·증가·절사/4사5입 구분)는 그대로다. vcore와 코드 공유 없이 각자 고쳤고(독립 증인 유지), 수정 후
core↔vcore 거울 1원 일치 복귀를 확인했다. 상세는 `CHANGELOG.md` [3.7.0].

같은 날 두 번째 수정(감사 A3, INC-14, `depreciation_engine.py`): 종료해 균등 재배분
(`_settle_terminal_evenly_schedule`)이 종료해 **전체**를 균등화해, 그해 안의 capex·부분양도 **이전**
달까지 이벤트 이후 기준 금액으로 바꿔 썼다(capex 종료해 7월 → 월 장부가 음수, 부분양도 → 엑셀
처분 누계 ≠ 누계 하락 180,090원). vcore도 같은 동작이라 연도별·월별 거울 모두 침묵했다 — 월별 거울에
종료해 이벤트 표본이 없었다. `segment_start`(마지막 이벤트 후 첫 달)를 받아 그 이후 구간만
균등화하도록 고쳤다(인과성: 미래의 사건은 지나간 달을 바꾸지 않는다). 연간 합계 불변.

## v3.6.0(dep_vector) Code Freeze 예외 적용 (2026-09-03)

같은 사유 2번의 세 번째 실례. `dep_tang_engine.py` 정액 4곳·정률 2곳의 연 상각액 산식이
`round_half_up(cost × rate)`·`int(book × rate × months // 12)` — 즉 float 상각률 곱셈이었다.
0.284·0.142·0.071처럼 이진 표현이 참값보다 작은 별표4율에서 정확한 정수 결과(10,000,000 × 0.284
= 2,840,000)가 2,839,999.99…로, 정확히 x.5(10,000,500 × 0.071 = 710,035.5)가 x.4999…로 나와 **1원이
조용히 빠졌다**(실무 금액대 표본에서 정률 9·41년 71%, 정액 7·14년 71% 발화). 더존 실측·손계산
골든이 전부 5·6년(float가 정확한 연수)이라 어느 채널도 못 잡았고, vcore가 같은 산식을 물려받아
거울도 눈이 멀어 있었다. `dep_common.annual_straight_line`·`yearly_declining`(1000분율 정수 산술,
core 자체 float 리터럴에서 `round(rate × 1000)`으로 복원 — vcore 표와 데이터 비공유)을 신설해
6곳을 교체. core 자체 회귀 무변화 확인 후 적용 — 상세는 `CHANGELOG.md` [3.6.0],
배경은 `docs/audit_lattice_2026-09-03.md` (비공개 문서) G1·G2.

같은 날 두 번째 수정(감사 G28, `depreciation_engine.py`): 종료해 잔재 균등 재배분
(`_settle_terminal_evenly_schedule`)이 이벤트(capex·부분양도) 경로에만 걸려 있어, 단순 스케줄에서는
별표4율 × n ≠ 1인 연수(6·7·14년 등)의 정액 잔재를 결산월에 몰아넣고 있었다. 같은 core가 정률은
이미 균등이라 **자기모순**이었고, 무형 6년 월단위 손계산 골든(외부 앵커)과도 갈렸다 — 2026-06-13
"정액·정률 동일 원칙" 결정이 정액에 미적용된 잔여로 판단해 게이트에서 이벤트 조건을 제거했다.
연총액·누계·최종 장부가는 불변, 월 배분만 바뀐다.

---

## v2.2.0 Code Freeze 예외 적용 (2026-05-22)

위 사유 2번(회계 도메인 본질 결함 — 회계기간 1급 시민화)에 해당하는 변경 사항. 회계 도메인 사용자 검증 + **pytest 122/122** (기존 105 + 신규 비-12월 결산 17개) 회귀 모두 통과.

### 회계 도메인 1급 시민화

- **회계기간(fiscal year) 개념 엔진 필수화**: `calculate_depreciation_enhanced(financials, asset_info, fiscal_year_end_month)` 시그니처에 결산월을 필수 keyword 인자로. 한국 12월 결산 외(미국 1월, 일본 3월 등) 정확한 schedule 산출. 대원칙 *"자산은 회계기간을 모른다. 회계기간은 회사의 회계정책이며 호출 컨텍스트"* 적용.
- **연말 보정 발화 위치 일반화**: 14곳 `month == 12` 결산월 잔재 보정 의미를 `month == fiscal_year_end_month` 로 일반화. calendar 날짜 인접 판정은 12월 유지.
- **yearly_info 묶음 fiscal year화**: 6개 유형자산 엔진 함수 + 1개 무형자산 엔진 함수의 회기 묶음을 calendar year → fiscal year 단위로 재구성. 비-12월 결산에서 부분 연도(취득·처분·내용연수 마지막) 상각개월수가 정확하게 회계기간 기준으로 산출.
- **`extract_fiscal_period(result, fiscal_year)` view 함수 신설**: schedule을 회계기간 단위로 절단한 당기 요약 추출. dep_verify의 `company_dep`/`company_acc_dep`/`company_book_value` 어휘와 1:1 매칭.

### 영향 함수

- 유형자산 (dep_tang_engine.py): `_calculate_korean_straight_line_enhanced`, `_calculate_korean_declining_balance_enhanced`, `_calculate_with_increase`, `_calculate_with_increase_declining`, `_calculate_with_partial_disposal`, `_calculate_with_partial_disposal_declining`
- 무형자산 (dep_intang_engine.py): `_calculate_intangible_asset_enhanced`, `_calculate_intangible_with_partial_disposal`

### v2.3로 분리

- **분리자산 경로(`prior_accumulated`) fiscal year 일반화**: v2.1에서 정교히 설계된 calendar year 가정이 깊이 박혀 회귀 위험. 한국 12월 결산이 분리자산의 99% 케이스라 실무 영향 적음. v2.2 분리자산 경로는 `fiscal_year_end_month != 12` 호출 시 명시적 `ValueError` 발화 (v2.3 미지원 안내).

### 호환성

- `calculate_from_common_format` wrapper: `fiscal_year_end_month=12` default (한국 실무) — dep_verify 등 외부 호출자 호환.
- 엔진 직접 호출자(`asset_schedule_generator.py`): `fiscal_year_end_month` 명시 주입 (default=12).
- depcal.py CLI: "13. 결산월 (1~12, default=12)" 입력 단계 추가.
- 12월 결산 회귀 매트릭스 105개 동일 결과 보장 (월할 산술 동등성).

### 신규 spec / 문서

- `specs/fiscal_period_first_class_spec.md` (비공개 문서) — 대원칙, 책임 분리, 한국 관행, yearly_info 재구성, Acceptance Criteria, 회귀 시나리오 F-FP-01~10.

### 테스트

- **`tests/test_fiscal_period_view.py`** (17개): 헬퍼 단위 + 비-12월 결산 스모크(3·6·9·1월) + extract_fiscal_period view + v2.2 분리자산 가드.

---

## v2.1.0 Code Freeze 예외 적용 (2026-05-22)

위 사유 2번(심각한 회계 오류)에 해당하는 변경 사항. 회계 도메인 사용자 검증 + **pytest 105/105** (기존 21 + 매트릭스 영구화 84) 회귀 모두 통과.

### 회계 정확성 critical 수정

- **🔴 매각 시간 인과율 위반 수정**: 양도 직전월에 비망가 잔액상각이 잘못 발화하던 결함 제거. 대원칙 "매각은 직전월의 장부가액을 들여다 볼 뿐, 감가상각은 매월 정상적으로 회계장부에 반영된다"를 모든 매각·처분 경로(중도매각·부분매각·상각완료 자산 매각·폐기·자본적지출 후 매각)에 적용. 영향 함수: `_calculate_korean_straight_line_enhanced`, `_calculate_korean_declining_balance_enhanced`, `_calculate_intangible_asset_enhanced`, `_calculate_with_increase`, `_calculate_with_increase_declining`, `_calculate_intangible_with_partial_disposal`.
- **🟡 자본적지출 일자 검증**: `increase_date >= acquisition_date` 조건을 `AssetFinancials.__post_init__`에 추가.
- **🟡 정률+자본적지출 부분양도 분기 누락 수정**: `_calculate_with_increase_declining` L1175 분기가 옛 패턴(`book_value_ratio` floor + 차감) 그대로 남아 시점에 따라 1원 차이 발생. 매트릭스 영구화 작업 중 발견·즉시 수정. `round + 차감` 원칙으로 통일.

### 회계 무결성·일관성

- **부분양도 분배 통일**: 양도 누계 = `round(원 누계 × disposal_amount / cost)`, 잔존 = 차감. 6곳 분배 로직을 단일 원칙으로 통합 (유·무형 부분양도 + 자본적지출+부분양도).
- **처분비율 소수점 허용**: `depcal.py`에서 정수만 허용하던 처분비율을 float으로 변경 (코어 엔진은 기존부터 float 처리).

### 명명·구조 정리

- `round_amount` → `to_int` 명명 정정 (실제 동작이 `int()` 절사라 명명 오류 시정). dead `precision` 파라미터 및 `ROUNDING_PRECISION` 상수 제거.

### 테스트

- **`tests/test_disposal_invariants.py`**: 매각·처분 invariant 회귀 84개 영구화. 직전월 동등성 + 분배 무결성 + 잔존 비망가 + 종료월. parametrize 기반. 향후 결함 즉시 표면화.

### 문서

- **신규 spec**: `specs/monthly_settlement_preservation_spec.md` (비공개 문서) — 대원칙 + 적용 범위 + Acceptance Criteria.
- **신규 메모리 문서**: 부분양도 시 감가상각 종료 자산의 비망가 처리 결정 근거.
- **정률법 마지막 달 폭증 문서화**: README + 코드 주석 (법령 5% 잔재 + 비망가 1,000원의 수학적 불가피).

---

## Why Code Freeze?

### 1. 검증 완료 (Verified)

- ✅ **12가지 시나리오 테스트** 모두 통과 (tests/test_depreciation_scenarios.py)
- ✅ **한국 법인세법 준수** (법인세법 시행령 제26조, [별표 4])
- ✅ **회계 정확성 100%** (Integer 기반 계산, 반올림 오차 0)
- ✅ **Vector 논리 구현** (자본적지출, 부분양도)

### 2. 안정성 보장 (Stability)

- 이 모듈을 기반으로 다른 모듈들이 개발되었습니다
- 코드 변경 시 의존 모듈들의 예상치 못한 오류 발생 가능
- 안정적인 기반 유지 필요

### 3. 법적 준수 (Compliance)

- 한국 법인세법 기반 계산 로직
- 세법 변경 시에만 업데이트 필요
- 임의 수정 시 법적 준수성 위험

---

## Core Files (Frozen)

다음 파일들은 **절대 수정 금지**입니다:

```
core/
├── dep_common.py          # 공통 데이터 구조 및 유틸리티
├── dep_tang_engine.py     # 유형자산 감가상각 계산 엔진
├── dep_intang_engine.py   # 무형자산 감가상각 계산 엔진
├── depreciation_engine.py # 통합 계산 Wrapper
└── utils.py               # 공통 유틸리티 함수
```

---

## Supported Scenarios (v2.0.0)

| # | 시나리오 | 정액법 | 정률법 | 무형자산 |
|---|---------|-------|-------|---------|
| 1 | 기본 감가상각 | ✅ | ✅ | ✅ |
| 2 | 자본적지출 | ✅ | ✅ | ❌ |
| 3 | 부분양도 | ✅ | ✅ | ✅ |
| 4 | 전체양도/폐기 | ✅ | ✅ | ✅ |
| 5 | 자본적지출 + 부분양도 | ✅ | ✅ | ❌ |
| 6 | 자본적지출 + 전체양도 | ✅ | ✅ | ❌ |

**총 12가지 시나리오 완벽 지원**

---

## What Can Be Modified?

다음 파일들은 **사용자 편의를 위해 수정 가능**합니다:

### 1. CLI Interface (User-facing)
- `depcal.py`: CLI 사용자 인터페이스
- 입력 프롬프트 개선, 메시지 수정 가능
- **단, core 계산 로직은 절대 수정 금지**

### 2. Excel Generator (Output)
- `asset_schedule_generator.py`: Excel 파일 생성기
- 출력 포맷, 시트 구조 수정 가능
- **단, 계산 로직은 절대 수정 금지**

### 3. Documentation
- `README.md`: 프로젝트 설명
- `CHANGELOG.md`: 버전 히스토리
- 문서는 언제든지 개선 가능

### 4. Tests
- `tests/`: 테스트 코드
- 테스트 추가/개선 가능
- **단, 기존 테스트 삭제 금지**

---

## Exception Handling Process

만약 코드 수정이 **절대 필요한 경우**:

### Step 1: 이슈 확인
- 세법 변경인가?
- 회계 오류인가?
- 보안 취약점인가?

### Step 2: 백업 생성
```bash
# 전체 폴더 백업
zip -r core_backup_YYYYMMDD.zip core/
```

### Step 3: 수정 및 테스트
```bash
# 테스트 실행
python tests/test_depreciation_scenarios.py

# 12가지 시나리오 모두 통과해야 함
```

### Step 4: 버전 업데이트
- `core/__init__.py`의 `__version__` 업데이트
- `CHANGELOG.md`에 변경 사항 기록

---

## New Features

신규 기능이 필요한 경우:

### Option 1: Extension Module (권장)
```
dep_cal_ext/
├── extended_scenarios.py  # 신규 시나리오
├── custom_logic.py         # 커스텀 로직
└── README.md
```

### Option 2: Wrapper Layer
```python
# custom_wrapper.py
from dep_cal.core.depreciation_engine import calculate_depreciation_enhanced

def calculate_with_custom_logic(...):
    # dep_cal은 그대로 사용
    result = calculate_depreciation_enhanced(...)

    # 추가 로직 적용
    modified_result = apply_custom_logic(result)

    return modified_result
```

---

## Contact & Issues

- **버그 리포트**: GitHub Issues (if applicable)
- **세법 변경 확인**: 국세청 법령정보 (https://www.nts.go.kr)
- **문의**: 프로젝트 관리자

---

## Version History

- **v3.8.1(dep_vector)** (2026-10-14): core 테스트 미도달 분기 결함 5종(INC-26) — 분리자산 정액 종료해 잔재, 확정누계+부분양도 거절, 상각방법 명시 목록, capex 후 부분양도 판정, 무형 capex+부분양도 위임. Code Freeze 사유 2번 적용.
- **v3.8.0(dep_vector)** (2026-10-14): §26⑥ 5% 교차 해 정리(INC-16) + 이벤트 후 취득가액 기준 교차 재판정(INC-18), core 동반 수정. Code Freeze 사유 2번 적용.
- **v3.7.0(dep_vector)** (2026-09-23): 금액×비율 정수 산술(INC-13) + 종료해 균등화 구간 한정(INC-14), core 동반 수정. Code Freeze 사유 2번 적용.
- **v3.6.0(dep_vector)** (2026-09-03): 연 상각액 float 산식 → 1000분율 정수 산술, core 동반 수정(정액 4곳·정률 2곳). Code Freeze 사유 2번 적용.
- **v3.4.0(dep_vector)** (2026-07-25): 비망가 캡 결함 core 동반 수정(정액·정률 2곳). Code Freeze 사유 2번 적용.
- **v3.3.0(dep_vector)** (2026-07-02): Oracle-Only 봉인 선언 + 원단위 round_half_up 수정. Code Freeze 사유 2번 적용.
- **v2.2.0** (2026-05-22): 회계기간(fiscal year) 1급 시민화 — 비-12월 결산 지원. Code Freeze 사유 2번 적용.
- **v2.1.0** (2026-05-22): 회계 정확성 maintenance (매각 시간 인과율 수정, 부분양도 분배 통일, 매트릭스 84개 영구화 등). Code Freeze 사유 2번 적용.
- **v2.0.0** (2024-11-27): Production Release - **Code Freeze**
- **v1.0.0** (2024-XX-XX): Initial Release

---

## Final Notes

> "If it ain't broke, don't fix it."

이 모듈은 **완벽하게 작동**하며, **법적으로 준수**되고, **철저히 검증**되었습니다.
불필요한 수정은 오히려 **위험**을 초래할 수 있습니다.

**안정성을 최우선으로** 생각해주세요.

---

**Effective Date**: 2024-11-27 (v2.0.0 Production Release — 동결 발효일)
**Last Updated**: 2026-09-03 (v3.6.0 예외 적용 — 정수 산술 동반 수정)
**Status**: Active (Oracle-Only 봉인, 박제 전 과도기)
