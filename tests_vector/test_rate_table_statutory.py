"""상각률표 대조 — 법령 PDF ↔ 픽스처 ↔ vcore

상각률표는 이 엔진에서 유일하게 '외부에서 주어진 사실'이다. 계산 로직은 골든 손계산과
실데이터 대조가 지키지만, 표 자체는 지금까지 아무 테스트도 지키지 않았다 — 숫자 한 자리
오타가 전 스위트를 통과한 채 실무 산출물에 들어갈 수 있었다(2026-08-22 감사 지적).

기준점은 법령 PDF와 그 전사본(픽스처)이다. core가 따로 들고 있던 리터럴 표(독립 증인)는 core
박제(2026-11-19) 때 대조에서 내렸다 — 박제 직전까지 법령 표·vcore와 비트 단위로 같았다.

  법령 PDF ──(전사)──> fixtures/byeolpyo4_rates.tsv ──> vcore.rate_table  (정본)
"""
import os
import shutil
import subprocess
import re

import pytest

from vcore.rate_table import (
    STATUTORY_PERMILLE,
    LIFE_YEARS_RANGE,
)

_HERE = os.path.dirname(os.path.abspath(__file__))
_FIXTURE = os.path.join(_HERE, "fixtures", "byeolpyo4_rates.tsv")
_PDF = os.path.join(os.path.dirname(_HERE), "legal", "정률법정액법상각률.pdf")


def _law_table():
    """법령측 기준점(픽스처) → {내용연수: (정액 1000분율, 정률 1000분율)}."""
    table = {}
    with open(_FIXTURE, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or line.startswith("내용연수"):
                continue
            n, sl, db = line.split("\t")
            table[int(n)] = (int(sl), int(db))
    return table


LAW = _law_table()


def test_law_fixture_is_complete():
    """별표4는 내용연수 2~60년을 빠짐없이 수록한다 — 결손이 있으면 대조가 무의미하다."""
    assert sorted(LAW) == list(range(2, 61))


@pytest.mark.parametrize("life", sorted(LAW))
def test_vcore_table_matches_law(life):
    """정본(vcore)이 법령 표와 1000분율 정수 단위로 일치한다."""
    assert STATUTORY_PERMILLE[life] == LAW[life], f"내용연수 {life}년 표 이탈"


def test_life_years_range_matches_guards():
    """엔진 가드가 알리는 범위(2~60년)와 표의 실제 범위가 어긋나지 않는다."""
    assert LIFE_YEARS_RANGE == (2, 60)


@pytest.mark.skipif(shutil.which("pdftotext") is None,
                    reason="pdftotext(poppler) 미설치 — 픽스처 대조는 위 테스트가 수행")
def test_fixture_matches_source_pdf():
    """픽스처가 법령 PDF 원문과 일치한다 — 전사본이 원본에서 표류하지 않았음을 닫는다.

    poppler가 있는 환경에서만 실행된다. 없으면 픽스처가 법령측 기준점 역할을 계속한다.
    """
    assert os.path.exists(_PDF), f"법령 원문 PDF 없음: {_PDF}"
    out = subprocess.run(["pdftotext", "-layout", _PDF, "-"],
                         capture_output=True, text=True, check=True).stdout
    extracted = {}
    for line in out.splitlines():
        m = re.match(r"\s*(\d+)\s+(\d{3})\s+(\d{3})\s*$", line)
        if m:
            n = int(m.group(1))
            if 2 <= n <= 60:
                extracted[n] = (int(m.group(2)), int(m.group(3)))
    assert extracted == LAW, "픽스처가 법령 PDF와 어긋남 — 픽스처를 PDF에서 재생성할 것"
