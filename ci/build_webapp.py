#!/usr/bin/env python3
"""브라우저판 빌드 — webapp/ 원본 + 계산 엔진(wheel) + Pyodide 런타임 → dist/webapp/ (정적 사이트).

화면은 서버 없이 브라우저 안에서 파이썬 엔진을 돌린다. 엔진은 이 저장소에서 빌드한 wheel 그대로다 —
화면용으로 다시 쓴 계산 코드는 없다. Pyodide와 패키지는 CDN이 아니라 이 사이트에 함께 둔다
(법인 망의 CDN 차단, "외부 요청 없음" 보장).

필요: node·npm(Pyodide 런타임 내려받기), pip. 사용: python ci/build_webapp.py
확인: python -m http.server -d dist/webapp 8000 → http://localhost:8000
"""
import json
import os
import shutil
import subprocess
import sys
from datetime import date

from openpyxl import Workbook

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "webapp")
OUT = os.path.join(ROOT, "dist", "webapp")
PURE_WHEELS = ["openpyxl==3.1.5", "et_xmlfile==2.0.0"]      # Pyodide 배포본에 없는 순수 파이썬 의존성
RUNTIME = ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]

SAMPLE_NAME = "샘플대장_20241231.xlsx"
TEMPLATE_NAME = "표준입력양식.xlsx"          # 더존 외 대장을 옮겨 적는 빈 양식 (depverify.standard_form)
SAMPLE_HEADER = ["계정과목", "Code.1", "자산명", "취득일자", "기초가액", "전기말상각누계액",
                 "신규취득및증가", "연수", "상감법", "당기상각비범위액", "당기말상각누계액",
                 "당기말장부가액", "구분", "양도/폐기일"]
# 지어낸 자산 4건(FY2024, 정액법). 일치 2 · 차이 1 · 검증불능 1 — 네 가지 판정 중 셋을 처음 화면에서 보게 한다.
#   책상   12,000,000 / 5년 / 2022-01 → 연 2,400,000                         (일치)
#   의자    2,400,000 / 2년 / 2024-07 → 6개월 600,000                        (일치)
#   복합기  6,000,000 / 5년 / 2023-01 → 연 1,200,000, 대장은 1,300,000       (차이 — 100,000 과대)
#   서버    폐기자산 — 폐기 행의 대장 표시 규약은 이 도구가 아직 대조하지 않는다 (검증불능)
SAMPLE_ROWS = [
    ["비품", "A-001", "책상", "2022-01-01", 12000000, 4800000, 0, 5, "정액법", 2400000, 7200000, 4800000, "미상각분", None],
    ["비품", "A-002", "의자", "2024-07-01", 0, 0, 2400000, 2, "정액법", 600000, 600000, 1800000, "미상각분", None],
    ["비품", "A-003", "복합기", "2023-01-01", 6000000, 1200000, 0, 5, "정액법", 1300000, 2500000, 3500000, "미상각분", None],
    ["비품", "A-004", "서버", "2021-01-01", 5000000, 3000000, 0, 5, "정액법", 500000, 3500000, 0, "폐기자산", "2024-06-30"],
]


def run(cmd, **kw):
    print("  $", " ".join(cmd))
    return subprocess.run(cmd, check=True, text=True, **kw)


def write_sample(path: str) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "고정자산관리대장"
    ws.append(SAMPLE_HEADER)
    for r in SAMPLE_ROWS:
        ws.append(r)
    total = [None] * len(SAMPLE_HEADER)
    total[2] = "계정과목총계"
    for col in (4, 5, 6, 9, 10, 11):
        total[col] = sum(r[col] for r in SAMPLE_ROWS)
    ws.append(total)
    wb.save(path)


def main() -> int:
    sys.path.insert(0, ROOT)
    from vcore import __version__

    if os.path.isdir(OUT):
        shutil.rmtree(OUT)
    for sub in ("pyodide", "wheels", "sample"):
        os.makedirs(os.path.join(OUT, sub))

    print("1/5 화면 원본")
    for f in ("index.html", "style.css", "app.js", "worker.js"):
        shutil.copy(os.path.join(SRC, f), OUT)

    print("2/5 Pyodide 런타임 (버전 고정: webapp/package.json)")
    run(["npm", "ci" if os.path.exists(os.path.join(SRC, "package-lock.json")) else "install",
         "--no-audit", "--no-fund"], cwd=SRC, stdout=subprocess.DEVNULL)
    pyodide_version = run(["node", "fetch_pyodide_packages.mjs"], cwd=SRC,
                          capture_output=True).stdout.strip().splitlines()[-1]
    npm_dir = os.path.join(SRC, "node_modules", "pyodide")
    for f in RUNTIME + [f for f in os.listdir(npm_dir) if f.endswith(".whl")]:
        shutil.copy(os.path.join(npm_dir, f), os.path.join(OUT, "pyodide"))

    print("3/5 계산 엔진 wheel")
    wheels = os.path.join(OUT, "wheels")
    run([sys.executable, "-m", "pip", "wheel", ROOT, "--no-deps", "-q", "-w", wheels])
    run([sys.executable, "-m", "pip", "download", *PURE_WHEELS, "--no-deps", "-q",
         "--only-binary=:all:", "-d", wheels])

    print("4/5 샘플 대장 · 표준 입력 양식")
    write_sample(os.path.join(OUT, "sample", SAMPLE_NAME))
    from depverify.standard_form import write_template
    write_template(os.path.join(OUT, "sample", TEMPLATE_NAME))

    print("5/5 빌드 정보")
    rev = subprocess.run(["git", "-C", ROOT, "rev-parse", "--short", "HEAD"],
                         capture_output=True, text=True).stdout.strip() or "미상"
    dirty = subprocess.run(["git", "-C", ROOT, "status", "--porcelain", "--untracked-files=no"],
                           capture_output=True, text=True).stdout.strip()
    build = {"version": __version__, "revision": rev + ("-dirty" if dirty else ""),
             "built": date.today().isoformat(), "pyodide": pyodide_version,
             "wheels": sorted(os.listdir(wheels))}
    with open(os.path.join(OUT, "build.json"), "w", encoding="utf-8") as f:
        json.dump(build, f, ensure_ascii=False, indent=1)
    open(os.path.join(OUT, ".nojekyll"), "w").close()        # GitHub Pages가 파일을 가공하지 않게

    size = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(OUT) for f in fs)
    print(f"완료: {OUT}  ({size / 1e6:.1f} MB, 엔진 {build['version']} rev {build['revision']}, "
          f"Pyodide {pyodide_version})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
