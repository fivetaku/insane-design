#!/usr/bin/env python3
"""loop_board: 레퍼런스와 내 화면을 같은 스크롤 위치끼리 나란히 놓은 대조판을 만든다(개선 루프 3단계).

사용: loop_board.py <out.jpg> <레퍼런스 접두어> <내 화면 접두어> [--desktop N] [--mobile M]
  접두어 예: refs/main  →  refs/main-desktop-0.jpg ... / session/  →  session/desktop-0.jpg ...
있는 파일만 쓴다. 왼쪽 열이 레퍼런스, 오른쪽 열이 내 화면이며 모바일은 아래 줄에 4장씩.
"""
import argparse, site, sys
sys.path.append(site.getusersitepackages())
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

FONT = '/System/Library/Fonts/AppleSDGothicNeo.ttc'


def load_font(size):
    try:
        return ImageFont.truetype(FONT, size)
    except OSError:
        return ImageFont.load_default()


def shot(prefix, kind, i):
    p = Path(f'{prefix}-{kind}-{i}.jpg') if not prefix.endswith('/') else Path(f'{prefix}{kind}-{i}.jpg')
    return p if p.exists() else None


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('out'); ap.add_argument('ref'); ap.add_argument('mine')
    ap.add_argument('--desktop', type=int, default=5); ap.add_argument('--mobile', type=int, default=3)
    a = ap.parse_args()
    font = load_font(22)
    W, H, MW, MH, PAD, LBL = 720, 450, 236, 511, 16, 32
    rows = [(shot(a.ref, 'desktop', i), shot(a.mine, 'desktop', i)) for i in range(a.desktop)]
    rows = [r for r in rows if r[0] or r[1]]
    mob = [p for i in range(a.mobile) for p in (shot(a.ref, 'mobile', i), shot(a.mine, 'mobile', i))]
    width = 2 * W + 3 * PAD
    mob_rows = (len(mob) + 5) // 6
    height = PAD + len(rows) * (H + LBL + PAD) + mob_rows * (MH + LBL + PAD)
    b = Image.new('RGB', (width, height), '#e6e6e6'); d = ImageDraw.Draw(b)
    y = PAD
    for i, (r, m) in enumerate(rows):
        for c, (tag, p) in enumerate([('레퍼런스', r), ('제작', m)]):
            x = PAD + c * (W + PAD)
            d.text((x, y), f'데스크톱 {i} · {tag}', fill='#111', font=font)
            if p: b.paste(Image.open(p).convert('RGB').resize((W, H)), (x, y + LBL))
        y += H + LBL + PAD
    for k, p in enumerate(mob):
        col, row = k % 6, k // 6
        x = PAD + col * (MW + 8)
        yy = y + row * (MH + LBL + PAD)
        d.text((x, yy), f'모바일 {k // 2} · {"레퍼런스" if k % 2 == 0 else "제작"}', fill='#111', font=load_font(16))
        if p: b.paste(Image.open(p).convert('RGB').resize((MW, MH)), (x, yy + LBL))
    b.save(a.out, quality=86)
    print(a.out)


if __name__ == '__main__':
    for _s in (sys.stdin, sys.stdout, sys.stderr):  # 윈도우의 파이프 기본 글자 방식(cp949·cp1252)은 ✓·—·이모지나 한글에서 멈춘다
        if hasattr(_s, "reconfigure"):
            _s.reconfigure(encoding="utf-8", errors="replace")
    main()
