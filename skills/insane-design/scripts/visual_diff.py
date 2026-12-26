#!/usr/bin/env python3
"""원본·결과 스크린샷을 비교해 시각 차이 점수와 차이 큰 영역을 낸다 (외부 서비스 없음, PIL만 사용).

쓰는 곳: insane-design verify 절차의 "비교 → 고침" 루프 (SKILL.md "시각 비교 루프").

지표 (모두 노이즈 마스크로 가린 영역은 뺀 나머지에서 계산):
- pixel_diff_ratio : RGB 채널 차이가 기준(--pixel-threshold, 기본 24)을 넘는 픽셀 비율. 낮을수록 같음.
- tile_match       : 16px 타일 중 다른 픽셀이 1% 이하인 타일 비율. 높을수록 같음.
- ssim             : 밝기(L) 기준 블록 단위 SSIM 근사(16px 블록 평균). 높을수록 같음.
- masked_ratio     : 노이즈 마스크로 점수에서 뺀 타일 비율.
- score            : 0~100. 100 * (0.3*(1-pixel_diff_ratio) + 0.3*tile_match + 0.4*ssim).
- hot_regions      : 어긋난 타일을 이웃끼리 묶은 상자 [x, y, w, h] (차이 큰 순, 최대 --max-regions개).

노이즈 마스크: --a2(원본을 한 번 더 캡처한 것)를 주면 a와 a2가 다른 타일(캐러셀·애니메이션·
시계처럼 저절로 바뀌는 영역)과 그 이웃 1타일을 점수에서 뺀다.

사용:
  python3 visual_diff.py --a orig.png --b result.png [--a2 orig2.png] [--width 1440] --json
  # 폭 여러 개를 한 번에 — 반복 인자 (폭 순서대로 짝)
  python3 visual_diff.py --a o1440.png --b r1440.png --a o768.png --b r768.png --json
  # 폭 여러 개를 한 번에 — 디렉터리 쌍 (파일 이름의 폭 숫자로 짝: 1440.png, hero-768.png …)
  python3 visual_diff.py --a-dir shots/orig --b-dir shots/result [--a2-dir shots/orig2] --json
  # 한 쌍을 여러 폭으로 줄여 비교 (폭보다 큰 이미지만 줄인다)
  python3 visual_diff.py --a orig.png --b result.png --width 1440 --width 768 --width 390 --json

출력(JSON): 폭별 결과 배열 — [{"width", "pixel_diff_ratio", "tile_match", "ssim",
"masked_ratio", "score", "hot_regions": [[x,y,w,h], ...]}, ...]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

try:
    from PIL import Image, ImageChops, ImageFilter, ImageMath
except ImportError:  # pragma: no cover
    sys.stderr.write("visual_diff.py: Pillow가 필요합니다 (python3 -m pip install Pillow)\n")
    sys.exit(2)

TILE = 16
STD_WIDTHS = (1440, 768, 390)
_C1 = (0.01 * 255) ** 2
_C2 = (0.03 * 255) ** 2


def _flat(img):
    """이미지 픽셀을 리스트로 (Pillow 버전별 API 차이 흡수)."""
    fn = getattr(img, "get_flattened_data", None)
    return list(fn() if fn else img.getdata())


def _load(path, width=None):
    img = Image.open(path)
    img.load()
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
        bg.alpha_composite(img)
        img = bg
    img = img.convert("RGB")
    if width and img.width > width:
        h = max(1, round(img.height * width / img.width))
        img = img.resize((width, h), Image.LANCZOS)
    return img


def _pad(img, size):
    """캔버스를 size로 맞춘다. 모자란 부분은 검정 — 높이·폭이 다르면 그만큼 차이로 잡힌다."""
    if img.size == size:
        return img
    canvas = Image.new("RGB", size, (0, 0, 0))
    canvas.paste(img, (0, 0))
    return canvas


def _diff_mask(x, y, threshold):
    """채널 최대 차이가 threshold를 넘으면 255인 L 이미지."""
    d = ImageChops.difference(x, y)
    r, g, b = d.split()
    m = ImageChops.lighter(ImageChops.lighter(r, g), b)
    return m.point(lambda v: 255 if v > threshold else 0)


def _tile_means(img_l):
    """L/F 이미지를 TILE 블록 평균 격자(가로 gw, 세로 gh)로."""
    f = img_l if img_l.mode == "F" else img_l.convert("F")
    small = f.reduce(TILE)
    return small.size, _flat(small)


def _components(bad, gw, gh):
    """bad[i]=True인 타일을 4-이웃으로 묶은 칸 목록들."""
    seen = [False] * len(bad)
    comps = []
    for start, flag in enumerate(bad):
        if not flag or seen[start]:
            continue
        stack, cells = [start], []
        seen[start] = True
        while stack:
            i = stack.pop()
            cells.append(i)
            x, y = i % gw, i // gw
            for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if 0 <= nx < gw and 0 <= ny < gh:
                    j = ny * gw + nx
                    if bad[j] and not seen[j]:
                        seen[j] = True
                        stack.append(j)
        comps.append(cells)
    return comps


def compare(a_path, b_path, a2_path=None, width=None, pixel_threshold=24,
            tile_tolerance=0.01, max_regions=10):
    """한 폭의 비교 결과 dict (02_DATA_MODEL 시각 비교 결과 스키마)."""
    a = _load(a_path, width)
    b = _load(b_path, width)
    a2 = _load(a2_path, width) if a2_path else None
    size = (max(a.width, b.width), max(a.height, b.height))
    a, b = _pad(a, size), _pad(b, size)
    if a2 is not None:
        a2 = _pad(a2.resize(a.size, Image.LANCZOS) if a2.width != a.width else a2, size)
    W, H = size

    # 픽셀 차이 → 타일별 다른 픽셀 비율
    dmask = _diff_mask(a, b, pixel_threshold)
    (gw, gh), frac = _tile_means(dmask)
    frac = [v / 255.0 for v in frac]
    n_tiles = gw * gh

    # 노이즈 마스크 (a vs a2가 다른 타일 + 이웃 1타일)
    noisy = [False] * n_tiles
    if a2 is not None:
        nmask = _diff_mask(a, a2, pixel_threshold)
        nmask = nmask.filter(ImageFilter.MaxFilter(5))  # 안티앨리어싱 경계 흡수
        _, nfrac = _tile_means(nmask)
        raw = [v > 0 for v in nfrac]
        for i, flag in enumerate(raw):
            if not flag:
                continue
            x, y = i % gw, i // gw
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < gw and 0 <= ny < gh:
                        noisy[ny * gw + nx] = True

    # 타일 실제 면적(가장자리 부분 타일 가중)
    def area(i):
        x, y = i % gw, i // gw
        return min(TILE, W - x * TILE) * min(TILE, H - y * TILE)

    keep = [i for i in range(n_tiles) if not noisy[i]]
    masked_ratio = 1 - len(keep) / n_tiles if n_tiles else 0.0
    keep_area = sum(area(i) for i in keep)

    if not keep:  # 전부 노이즈 — 비교할 수 없음
        return {"width": W, "pixel_diff_ratio": 0.0, "tile_match": 1.0, "ssim": 1.0,
                "masked_ratio": round(masked_ratio, 4), "score": 100.0, "hot_regions": [],
                "note": "모든 영역이 노이즈 마스크에 걸림"}

    pixel_diff_ratio = sum(frac[i] * area(i) for i in keep) / keep_area
    tile_ok = [frac[i] <= tile_tolerance for i in range(n_tiles)]
    tile_match = sum(1 for i in keep if tile_ok[i]) / len(keep)

    # 블록 단위 SSIM (밝기)
    la, lb = a.convert("L").convert("F"), b.convert("L").convert("F")
    _, mu_a = _tile_means(la)
    _, mu_b = _tile_means(lb)
    _, ea2 = _tile_means(ImageMath.lambda_eval(lambda d: d["x"] * d["x"], x=la))
    _, eb2 = _tile_means(ImageMath.lambda_eval(lambda d: d["x"] * d["x"], x=lb))
    _, eab = _tile_means(ImageMath.lambda_eval(lambda d: d["x"] * d["y"], x=la, y=lb))
    ssim_sum = 0.0
    for i in keep:
        ma, mb = mu_a[i], mu_b[i]
        va = max(0.0, ea2[i] - ma * ma)
        vb = max(0.0, eb2[i] - mb * mb)
        cov = eab[i] - ma * mb
        s = ((2 * ma * mb + _C1) * (2 * cov + _C2)) / ((ma * ma + mb * mb + _C1) * (va + vb + _C2))
        ssim_sum += s * area(i)
    ssim = max(0.0, min(1.0, ssim_sum / keep_area))

    score = 100 * (0.3 * (1 - pixel_diff_ratio) + 0.3 * tile_match + 0.4 * ssim)

    # 차이 큰 영역: 어긋난(마스크 밖) 타일 묶음 → 상자, 다른 픽셀 양이 큰 순
    bad = [(not tile_ok[i]) and (not noisy[i]) for i in range(n_tiles)]
    regions = []
    for cells in _components(bad, gw, gh):
        xs = [c % gw for c in cells]
        ys = [c // gw for c in cells]
        x0, y0 = min(xs) * TILE, min(ys) * TILE
        x1, y1 = min(W, (max(xs) + 1) * TILE), min(H, (max(ys) + 1) * TILE)
        weight = sum(frac[c] * area(c) for c in cells)
        regions.append((weight, [x0, y0, x1 - x0, y1 - y0]))
    regions.sort(key=lambda r: -r[0])

    return {
        "width": W,
        "pixel_diff_ratio": round(pixel_diff_ratio, 4),
        "tile_match": round(tile_match, 4),
        "ssim": round(ssim, 4),
        "masked_ratio": round(masked_ratio, 4),
        "score": round(score, 2),
        "hot_regions": [r[1] for r in regions[:max_regions]],
    }


def _width_of(name):
    """파일 이름에서 폭 숫자 찾기: 1440.png, hero-768.png, shot_w390.png …"""
    nums = [int(n) for n in re.findall(r"(?<!\d)(\d{3,4})(?!\d)", os.path.basename(name))]
    for n in nums:
        if n in STD_WIDTHS:
            return n
    return nums[-1] if nums else None


def _dir_map(d):
    out = {}
    for f in sorted(os.listdir(d)):
        if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
            w = _width_of(f)
            if w is not None:
                out[w] = os.path.join(d, f)
    return out


def build_jobs(args):
    """(a, b, a2, width) 비교 목록."""
    jobs = []
    if args.a_dir or args.b_dir:
        if not (args.a_dir and args.b_dir):
            raise SystemExit("--a-dir와 --b-dir는 함께 줘야 합니다")
        am, bm = _dir_map(args.a_dir), _dir_map(args.b_dir)
        a2m = _dir_map(args.a2_dir) if args.a2_dir else {}
        common = sorted(set(am) & set(bm), reverse=True)
        if not common:
            raise SystemExit("두 디렉터리에 폭이 같은 이미지가 없습니다 (파일 이름에 1440/768/390 같은 폭을 넣으세요)")
        for w in common:
            jobs.append((am[w], bm[w], a2m.get(w), None))
        return jobs
    a, b, a2 = args.a or [], args.b or [], args.a2 or []
    if not a or len(a) != len(b):
        raise SystemExit("--a와 --b는 같은 개수로 줘야 합니다")
    if a2 and len(a2) != len(a):
        raise SystemExit("--a2는 --a와 같은 개수로 줘야 합니다")
    widths = args.width or []
    if len(a) == 1 and len(widths) > 1:  # 한 쌍을 여러 폭으로
        return [(a[0], b[0], a2[0] if a2 else None, w) for w in widths]
    if widths and len(widths) not in (1, len(a)):
        raise SystemExit("--width는 1개이거나 --a 개수와 같아야 합니다")
    for i in range(len(a)):
        w = widths[i] if len(widths) == len(a) else (widths[0] if widths else None)
        jobs.append((a[i], b[i], a2[i] if a2 else None, w))
    return jobs


def main(argv=None):
    p = argparse.ArgumentParser(description="원본·결과 스크린샷 시각 비교 (픽셀 차이·16px 타일 일치율·SSIM·노이즈 마스크)")
    p.add_argument("--a", action="append", help="원본 PNG (반복 가능 — 폭별)")
    p.add_argument("--b", action="append", help="결과 PNG (반복 가능 — --a와 같은 순서)")
    p.add_argument("--a2", action="append", help="원본 재캡처 PNG — 저절로 바뀌는 영역을 마스크")
    p.add_argument("--a-dir", help="원본 폭별 PNG 디렉터리 (파일 이름에 폭 숫자)")
    p.add_argument("--b-dir", help="결과 폭별 PNG 디렉터리")
    p.add_argument("--a2-dir", help="원본 재캡처 폭별 PNG 디렉터리")
    p.add_argument("--width", type=int, action="append", help="비교 폭(이보다 넓은 이미지는 줄임). 반복 가능")
    p.add_argument("--pixel-threshold", type=int, default=24, help="픽셀이 다르다고 볼 채널 차이 (기본 24)")
    p.add_argument("--max-regions", type=int, default=10, help="hot_regions 최대 개수 (기본 10)")
    p.add_argument("--json", action="store_true", help="JSON으로 출력")
    args = p.parse_args(argv)

    results = [compare(a, b, a2, w, args.pixel_threshold, max_regions=args.max_regions)
               for a, b, a2, w in build_jobs(args)]
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        for r in results:
            print(f"[{r['width']}px] score {r['score']:.1f}  pixel_diff {r['pixel_diff_ratio']:.2%}  "
                  f"tile_match {r['tile_match']:.2%}  ssim {r['ssim']:.3f}  masked {r['masked_ratio']:.1%}")
            for x, y, w, h in r["hot_regions"]:
                print(f"    hot: x={x} y={y} w={w} h={h}")
    return 0


if __name__ == "__main__":
    for _s in (sys.stdin, sys.stdout, sys.stderr):  # 윈도우의 파이프 기본 글자 방식(cp949·cp1252)은 ✓·—·이모지나 한글에서 멈춘다
        if hasattr(_s, "reconfigure"):
            _s.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
