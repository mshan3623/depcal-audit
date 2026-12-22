"""depverify CLI — python -m depverify <대장.xlsx> [--fy 2024] [--tolerance 0] [--out report.xlsx]

--fy 생략 시 파일명의 _YYYY1231 패턴에서 추정한다 (더존 결산 대장 관행).
종료코드: 0 = 전 자산 일치(허용차 포함), 1 = 차이 또는 검증불능 존재, 2 = 실행 오류.
"""
import argparse
import os
import re
import sys

from depverify.api import UsageError, infer_fy as _infer_fy, load_mapping, run


def main(argv=None) -> int:
    """종료코드 계약: 0 일치 / 1 차이·검증불능 / 2 실행 오류.

    예상 밖 예외(출력 파일 잠김 — 보고서를 엑셀로 열어둔 경우 등)가 traceback과 함께 exit 1로
    나가 '차이'와 구별되지 않았다(감사 2026-09-23). 실행 오류는 전부 2로 모은다.
    """
    try:
        return _main(argv)
    except Exception as e:                  # argparse의 SystemExit(2)는 Exception이 아니라 그대로 통과
        print(f"오류: 실행 중 예외 — {type(e).__name__}: {e}", file=sys.stderr)
        return 2


def _main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="depverify",
                                description="고정자산 대장 감가상각 일괄 검증 — 더존 고정자산관리대장 또는 "
                                            "표준 입력 양식(빈 양식: python -m depverify.standard_form 양식.xlsx)")
    p.add_argument("xlsx", help="더존 고정자산관리대장 또는 표준 입력 양식 xlsx 경로 (머리글로 알아본다)")
    p.add_argument("--fy", type=int, help="검증 대상 회계연도 (생략 시 파일명 _YYYY1231에서 추정)")
    p.add_argument("--fye", type=int, default=12, help="결산월 (기본 12)")
    p.add_argument("--sheet", help="시트 이름 또는 인덱스 (기본 첫 시트 — 대장 시트가 여럿이면 필수)")
    p.add_argument("--mapping", help="컬럼 매핑 JSON 파일 (더존 표준 레이아웃이 아닐 때)")
    p.add_argument("--tolerance", type=int, default=0, metavar="원",
                   help="감사인 허용차(원, 기본 0=원단위 완전일치). "
                        "범위 내 차이는 '허용차'로 별도 표기 — 일치로 뭉개지 않음")
    p.add_argument("--out", help="Excel 보고서 출력 경로 (기본: <입력>_검증보고서.xlsx)")
    p.add_argument("--merger-registration", metavar="YYYY-MM",
                   help="합병 등기월 — 승계자산을 등기월 다음 달부터 상각 기준으로 대조(--merger-prefix와 함께)")
    p.add_argument("--merger-prefix", metavar="접두",
                   help="승계자산 자산명 접두(예: \"(소멸법인)\") — 이 접두로 시작하는 행만 승계자산")
    args = p.parse_args(argv)

    merger = None
    if bool(args.merger_registration) != bool(args.merger_prefix):
        p.error("--merger-registration과 --merger-prefix는 함께 지정하세요")
    if args.merger_registration:
        m = re.fullmatch(r"(\d{4})-(\d{1,2})", args.merger_registration.strip())
        if not m or not 1 <= int(m.group(2)) <= 12:
            p.error(f"--merger-registration은 YYYY-MM 형식이어야 합니다 ({args.merger_registration})")
        merger = (int(m.group(1)), int(m.group(2)))

    fy = args.fy or _infer_fy(args.xlsx)
    if fy is None:
        p.error("--fy를 지정하세요 (파일명에서 결산연도를 추정할 수 없음)")

    if args.tolerance < 0:
        p.error("--tolerance는 0 이상이어야 합니다")

    # "1"은 시트 **이름**이 아니라 인덱스로 해석돼야 한다 — 문자열로 흘리면 pandas가
    # 이름으로 찾다가 실패한다(감사 G19). 이름이 숫자인 시트는 없다고 본다.
    sheet = None if args.sheet is None else (
        int(args.sheet) if str(args.sheet).lstrip("-").isdigit() else args.sheet)

    out = args.out or re.sub(r"\.xlsx$", "", args.xlsx) + "_검증보고서.xlsx"
    if os.path.abspath(out) == os.path.abspath(args.xlsx):
        # 보고서가 원본 대장을 덮어쓰면 보고서에 찍힌 SHA-256이 사라진 파일을 가리킨다
        print("오류: --out이 입력 대장과 같은 파일입니다 — 대장을 덮어쓰지 않습니다", file=sys.stderr)
        return 2

    # 읽기·판정·완전성 대사·출처 수집은 화면과 함께 쓰는 한 벌이다(depverify.api.run).
    try:
        r = run(args.xlsx, fy, fye=args.fye, sheet=sheet,
                mapping=load_mapping(args.mapping) if args.mapping else None,
                mapping_path=args.mapping, merger=merger, merger_prefix=args.merger_prefix,
                tolerance=args.tolerance)
    except UsageError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 2

    if r.other_sheets:
        print(f"[완전성] 이 실행이 검증하지 않은 대장 시트: {r.other_sheets}\n")
    if merger:
        print(f"[합병 승계] 등기 {merger[0]}-{merger[1]:02d} · 접두 '{args.merger_prefix}' {r.merger_count}건 — "
              f"등기월 다음 달부터 상각 기준으로 대조\n")

    # 완전성 대사를 요약 맨 위에 올린다 — 자산행이 통째로 빠졌다면 아래의 '일치 N건'은
    # 빠진 행을 세지 않은 숫자다. 판정 건수보다 먼저 읽혀야 한다(감사 G11).
    print(f"[완전성] {r.control.line()}\n")
    print(r.summary())
    print()
    for line in r.compliance_lines():
        print(line)

    r.write_report(out)
    print(f"보고서: {out}")
    return r.exit_code


if __name__ == "__main__":
    sys.exit(main())
