# archive — 박제한 레퍼런스 엔진(core)

`core/`는 2026-11-19에 대조 축에서 내려 여기로 옮긴 옛 레퍼런스 엔진이다. **실행 코드도 테스트도 이
디렉터리를 import하지 않는다**(`tests_vector/test_core_is_oracle_only.py`가 고정). 패키지로 설치되지도
않는다. 계산은 `vcore/`가 한다.

| 경로 | 내용 |
|---|---|
| `core/` | 레퍼런스 엔진 원본. 박제 뒤로는 고치지 않는다(이력·봉인 예외 기록은 저장소 루트의 `FREEZE_NOTICE.md`) |
| `tests/` | core만 부르던 테스트 2개. 같은 성질은 `tests_vector/test_disposal_invariants_vcore.py`가 vcore에 건다 |
| `verify_core_snapshot.py` | `tests_vector/fixtures/core_reference_snapshot.json`이 core 산출과 같은지 재계산 |

## 무엇이 어디에 남았나

- **core가 유일한 기대값이던 동등성 격자** — 박제 직전 core 산출 4,005건을 픽스처로 떠서
  `tests_vector/test_slim_vs_reference.py`·`test_golden_core_vs_vcore.py`가 계속 대조한다.
- **core 자체를 검사하던 테스트**(손계산·법령 참조모델 대비 core, core 거울, core 입력 가드, 상각률표
  독립 증인) — 현행 스위트에서 내렸다. 살아 있는 마지막 모습은 태그 **`core-oracle-final`**이다.
- **공통포맷 어댑터**(`convert_common_data_to_financials`·`calculate_from_common_format`)와
  `extract_fiscal_period` — 운영 호출처가 없어 vcore로 옮기지 않고 core와 함께 보존한다.

## 다시 돌려 보기

```bash
python3 archive/verify_core_snapshot.py            # 스냅샷 == core 산출 (저장소 루트에서)
cd archive && python3 -m pytest tests -q           # core 전용 테스트 2개 (vcore가 import 가능해야 한다)
git checkout core-oracle-final && python3 -m pytest -q    # 박제 직전 전체 스위트
```
