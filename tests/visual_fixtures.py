"""PIL로 그린 합성 웹페이지 스크린샷 픽스처 (브라우저 없이).

variant:
- "base"     : 기준 페이지
- "minor"    : 버튼 색이 살짝 다르고 본문 한 줄이 조금 짧다
- "broken"   : 레이아웃 깨짐 — 히어로가 아래로 밀리고 카드가 한 줄로 쌓임
slide: 캐러셀 영역에 보이는 슬라이드 번호 (0, 1, 2 …) — 캐러셀 픽스처용
"""
from PIL import Image, ImageDraw

SLIDE_COLORS = [(232, 90, 79), (63, 136, 197), (95, 173, 86), (240, 180, 50)]


def make_page(width=1440, variant="base", slide=0):
    height = max(600, int(width * 0.75))
    img = Image.new("RGB", (width, height), (250, 250, 247))
    d = ImageDraw.Draw(img)
    m = max(16, width // 24)  # 바깥 여백

    # 상단 내비
    d.rectangle([0, 0, width, 64], fill=(20, 24, 33))
    d.rectangle([m, 20, m + 110, 44], fill=(255, 255, 255))
    for i in range(4 if width >= 768 else 1):
        x = width - m - (i + 1) * 90
        d.rectangle([x, 26, x + 60, 38], fill=(170, 176, 190))

    shift = 120 if variant == "broken" else 0
    y = 100 + shift

    # 히어로 제목·본문 줄
    d.rectangle([m, y, m + int(width * 0.45), y + 40], fill=(30, 30, 30))
    for i in range(3):
        w = int(width * (0.55 - i * 0.07))
        if variant == "minor" and i == 2:
            w -= 24
        d.rectangle([m, y + 64 + i * 22, m + w, y + 76 + i * 22], fill=(110, 110, 110))
    btn = (99, 91, 255) if variant != "minor" else (108, 99, 255)
    d.rounded_rectangle([m, y + 150, m + 160, y + 194], radius=8, fill=btn)

    # 캐러셀 (오른쪽 위 블록)
    cx0 = int(width * 0.62) if width >= 768 else m
    cy0 = 100 if width >= 768 else y + 220
    cw = width - m - cx0
    ch = min(220, int(cw * 0.6))
    color = SLIDE_COLORS[slide % len(SLIDE_COLORS)]
    d.rectangle([cx0, cy0, cx0 + cw, cy0 + ch], fill=color)
    d.ellipse([cx0 + cw // 2 - 30 + slide * 14, cy0 + ch // 2 - 30,
               cx0 + cw // 2 + 30 + slide * 14, cy0 + ch // 2 + 30], fill=(255, 255, 255))
    for i in range(len(SLIDE_COLORS)):
        dx = cx0 + cw // 2 - 30 + i * 18
        d.ellipse([dx, cy0 + ch + 10, dx + 8, cy0 + ch + 18],
                  fill=(40, 40, 40) if i == slide % len(SLIDE_COLORS) else (200, 200, 200))

    # 카드 3장
    top = max(y + 230, cy0 + ch + 40)
    if variant == "broken":
        cols, card_w = 1, width - 2 * m
    else:
        cols = 3 if width >= 768 else 1
        card_w = (width - 2 * m - (cols - 1) * 24) // cols
    for i in range(3):
        r, c = divmod(i, cols)
        x = m + c * (card_w + 24)
        yy = top + r * 150
        if yy + 130 > height:
            break
        d.rectangle([x, yy, x + card_w, yy + 130], fill=(255, 255, 255), outline=(220, 220, 220))
        d.rectangle([x + 16, yy + 16, x + 16 + card_w // 2, yy + 30], fill=(40, 40, 40))
        d.rectangle([x + 16, yy + 44, x + card_w - 16, yy + 52], fill=(150, 150, 150))
    return img
