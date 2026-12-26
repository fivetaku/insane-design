#!/usr/bin/env python3
"""site_shoot: 내 화면(또는 개편 전 원본)을 ref_extract.py와 같은 위치에서 찍어 loop_board.py가 읽는 이름으로 저장한다.

사용: site_shoot.py <site_dir|URL> <out_dir> [--page index.html] [--desktop 5] [--mobile 3] [--spread] [--prefix ""]
산출: <out_dir>/<prefix>desktop-0..N.jpg, <prefix>mobile-0..M.jpg  (기본 prefix 없음 → session/desktop-0.jpg ...)
  - 폴더를 주면 임시 로컬 서버로 연다. URL을 주면 그대로 연다(개편 전 원본 캡처 등).
  - --spread는 ref_extract.py --spread와 짝이다. 전체 높이를 N등분한 위치에서 찍는다.
  - 새로고침 직후 브라우저의 스크롤 복원이 scrollTo를 덮어쓰는 일이 있어(2026-12 실측: 4라운드 동안 모바일 첫 화면이
    중간 섹션으로 찍힘) history.scrollRestoration을 끄고, 목표 위치에 닿을 때까지 다시 스크롤한 뒤 찍는다.
종료 코드: 0 성공, 2 실행 실패
"""
import argparse, base64, functools, http.server, io, json, site, subprocess, sys, threading
sys.path.append(site.getusersitepackages())
from pathlib import Path
from PIL import Image

JS = r'''
const t = await openTab(URL_);
const labels = [];
try {
  for (const [name, w, h, n] of [['desktop',1280,800,ND_],['mobile',390,844,NM_]]) {
    await t.setViewportSize({width:w, height:h});
    await t.evaluate(() => { history.scrollRestoration = 'manual'; });
    await t.reload(); await sleep(800);
    await t.evaluate(() => { history.scrollRestoration = 'manual'; document.documentElement.style.scrollBehavior = 'auto'; return document.fonts.ready.then(() => true); });
    await t.waitForFunction(() => [...document.images].every(i => i.complete), null, {timeout: 10000}).catch(()=>{});
    const H = await t.evaluate(() => document.documentElement.scrollHeight);
    for (let i = 0; i < n; i++) {
      const want = SPREAD_ ? Math.round(i * Math.max(0, H - h) / Math.max(1, n - 1)) : i * h;
      let y = -1;
      for (let k = 0; k < 10; k++) {
        await t.evaluate(y => scrollTo({top: y, behavior: 'instant'}), want); await sleep(300);
        y = await t.evaluate(() => Math.round(scrollY));
        const max = await t.evaluate(() => document.documentElement.scrollHeight - innerHeight);
        if (Math.abs(y - Math.min(want, max)) < 2) break;
      }
      await sleep(400);
      labels.push(`${name}-${i}@${y}`); display(await t.screenshot());
    }
  }
  console.log('RESULT=' + JSON.stringify(labels));
} finally { await closeTab(t); }
'''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('target'); ap.add_argument('out')
    ap.add_argument('--page', default='index.html')
    ap.add_argument('--desktop', type=int, default=5); ap.add_argument('--mobile', type=int, default=3)
    ap.add_argument('--spread', action='store_true'); ap.add_argument('--prefix', default='')
    a = ap.parse_args()
    out = Path(a.out).resolve(); out.mkdir(parents=True, exist_ok=True)
    srv = None
    if a.target.startswith(('http://', 'https://')):
        url = a.target
    else:
        class Quiet(http.server.SimpleHTTPRequestHandler):
            def log_message(self, format, *args): return
        srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=str(Path(a.target).resolve())))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        url = f'http://127.0.0.1:{srv.server_port}/{a.page}'
    js = JS.replace('URL_', json.dumps(url)).replace('ND_', str(a.desktop)).replace('NM_', str(a.mobile)) \
        .replace('SPREAD_', 'true' if a.spread else 'false')
    try:
        p = subprocess.run(['aside', 'repl', '--agent', 'claude-code', '--title', 'site_shoot', '--json', '--file', '-'],
                           input=js, capture_output=True, text=True, timeout=120 + 20 * (a.desktop + a.mobile), encoding="utf-8", errors="replace")
        run = json.loads(p.stdout)['run']
    except Exception as e:
        print('ERROR:', repr(e)[:300], file=sys.stderr); return 2
    finally:
        if srv:
            srv.shutdown()
    text = '\n'.join(c['text'] for c in run['content'] if c['type'] == 'text')
    if 'RESULT=' not in text:
        print('ERROR:', (text + str(run.get('error', '')))[:400], file=sys.stderr); return 2
    labels = json.loads(text.split('RESULT=')[1].splitlines()[0])
    imgs = [base64.b64decode(c['data']) for c in run['content'] if c['type'] == 'image']
    for lab, data in zip(labels, imgs):
        name = lab.split('@')[0]
        Image.open(io.BytesIO(data)).convert('RGB').save(out / f'{a.prefix}{name}.jpg', quality=88)
    print(f'{len(imgs)} shots →', out, ' '.join(labels))
    return 0


if __name__ == '__main__':
    for _s in (sys.stdin, sys.stdout, sys.stderr):  # 윈도우의 파이프 기본 글자 방식(cp949·cp1252)은 ✓·—·이모지나 한글에서 멈춘다
        if hasattr(_s, "reconfigure"):
            _s.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
