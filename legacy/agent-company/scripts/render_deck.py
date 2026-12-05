#!/usr/bin/env python3
"""(v4) 피치덱 PPTX를 슬라이드별 PNG로 렌더링한다 — 에이전트가 Read로 직접 열어 글자 넘침·겹침·빈 슬라이드를 확인하기 위함.

LibreOffice(soffice, headless)로 PDF를 만든 뒤 pdftoppm으로 슬라이드마다 PNG를 만든다.
사용: python3 scripts/render_deck.py company/artifacts/pitch/neulbab_pitch.pptx
결과: <pptx 폴더>/render/<이름>.pdf, <pptx 폴더>/render/slide-NN.png (기존 render/ 내용은 덮어씀)
종료 코드: 0 성공, 2 도구 오류
"""
import glob
import os
import shutil
import subprocess
import sys
import tempfile


def main():
    if len(sys.argv) != 2 or not sys.argv[1].endswith(".pptx"):
        print(__doc__)
        return 2
    src = os.path.abspath(sys.argv[1])
    if not os.path.exists(src):
        print(f"도구 오류: {src} 없음")
        return 2
    out = os.path.join(os.path.dirname(src), "render")
    os.makedirs(out, exist_ok=True)
    for f in glob.glob(os.path.join(out, "slide-*.png")):
        os.remove(f)
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice or not shutil.which("pdftoppm"):
        print("도구 오류: soffice 또는 pdftoppm 이 없음 (CEO에게 알릴 것)")
        return 2
    with tempfile.TemporaryDirectory() as prof:  # 사용자 LibreOffice 프로필과 충돌하지 않게 임시 프로필
        r = subprocess.run([soffice, f"-env:UserInstallation=file://{prof}", "--headless", "--convert-to", "pdf",
                            "--outdir", out, src], capture_output=True, text=True, timeout=240)
    pdf = os.path.join(out, os.path.splitext(os.path.basename(src))[0] + ".pdf")
    if not os.path.exists(pdf):
        print("도구 오류: PDF 변환 실패\n" + (r.stderr or r.stdout)[-800:])
        return 2
    subprocess.run(["pdftoppm", "-png", "-r", "60", pdf, os.path.join(out, "slide")], check=True, timeout=240)
    pngs = sorted(glob.glob(os.path.join(out, "slide-*.png")))
    print(f"슬라이드 {len(pngs)}장 → {os.path.relpath(out)}/")
    for p in pngs:
        print("  " + os.path.relpath(p))
    return 0


if __name__ == "__main__":
    sys.exit(main())
