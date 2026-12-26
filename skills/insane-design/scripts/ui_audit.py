#!/usr/bin/env python3
"""ui_audit: 만든 화면의 기계 검사. 개선 루프가 매 라운드 돌린다.

사용: ui_audit.py <site_dir> <out.json> [--page index.html] [--ref-desktop <레퍼런스 데스크톱 첫 화면>] [--ref-mobile <모바일 첫 화면>]
Aside CLI로 1280x800·390x844에서 다음을 잰다.
- overflow: 가로 넘침(px)
- broken_images: 로드 실패 이미지(아직 불러오지 않은 loading="lazy" 이미지는 complete가 아니라 제외)
- dead_controls: 눌러도 아무 일도 없는 링크·버튼(DOM·주소·스크롤 변화 없음, href="#"만 바뀌는 경우 포함).
  이미 선택된 탭·현재 페이지 링크·눌린 토글(aria-selected/aria-current/aria-pressed="true")은 눌러도 변화가 없는 게 정상이라
  skipped_active로 따로 세고 판정하지 않는다. 그런 상태에 aria 속성을 붙이지 않았다면 붙이는 것이 고칠 일이다.
- flat_ratio: 첫 화면을 16x10 칸으로 나눴을 때 거의 단색인 칸 비율(빈 공간 지표).
  절대 한도는 의미가 없다(여백형 사이트 첫 화면은 0.5~0.65가 의도된 여백이고, 전면 사진형은 0.00~0.02). 그래서 --ref-desktop/--ref-mobile로
  같은 폭의 레퍼런스 첫 화면을 주면 '레퍼런스보다 0.30 넘게 비었는지'만 본다. 레퍼런스가 없으면 재기만 하고 판정하지 않는다.
종료 코드: 0 모두 통과, 1 하나 이상 걸림, 2 실행 실패
"""
import argparse, base64, functools, http.server, io, json, site, subprocess, sys, threading
sys.path.append(site.getusersitepackages())
from pathlib import Path
from PIL import Image, ImageStat

FLAT_REL_LIMIT = 0.30
JS = r'''
const t = await openTab('http://127.0.0.1:PORT/PAGE');
const out = {};
const prep = () => t.evaluate(() => { const els = [...document.querySelectorAll('a,button,[role=tab],[role=button]')];
  els.forEach((e, i) => e.dataset.auditId = i); return els.length; });
try {
  for (const [name, w, h] of [['desktop',1280,800],['mobile',390,844]]) {
    await t.setViewportSize({width:w, height:h});
    await t.evaluate(() => { history.scrollRestoration = 'manual'; });
    await t.reload(); await t.evaluate(() => { history.scrollRestoration = 'manual'; scrollTo({top: 0, behavior: 'instant'}); return document.fonts.ready.then(() => true); });
    await t.waitForFunction(() => [...document.images].every(i => i.complete), null, {timeout: 8000}).catch(()=>{});
    const r = {};
    r.overflow = await t.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    r.broken_images = await t.evaluate(() => [...document.images].filter(i => i.complete && !i.naturalWidth && (i.getAttribute('src') || i.srcset)).map(i => i.getAttribute('src')));
    display(await t.screenshot());
    const n = await prep();
    r.dead_controls = []; r.checked = 0; r.skipped_active = 0;
    for (let i = 0; i < n; i++) {
      const info = await t.evaluate(id => { const e = document.querySelector(`[data-audit-id="${id}"]`);
        if (!e) return null; e.scrollIntoView({block:'center', behavior:'instant'});
        const rc = e.getBoundingClientRect(), cs = getComputedStyle(e);
        const visible = rc.width > 0 && rc.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none' && !e.disabled
          && e.contains(document.elementFromPoint(rc.left + rc.width/2, rc.top + rc.height/2));
        const html = document.body.innerHTML; let hsh = 0; for (let k = 0; k < html.length; k++) hsh = (hsh * 31 + html.charCodeAt(k)) | 0;
        const active = ['aria-selected','aria-pressed'].some(k => e.getAttribute(k) === 'true') || (e.hasAttribute('aria-current') && e.getAttribute('aria-current') !== 'false');
        return {visible, active, label: (e.innerText || e.getAttribute('aria-label') || '').trim().slice(0,40), href: e.getAttribute('href'),
                hash: hsh, url: location.href, y: scrollY};
      }, i);
      if (!info || !info.visible) continue;
      if (info.active) { r.skipped_active++; continue; }
      r.checked++;
      await t.locator(`[data-audit-id="${i}"]`).click({moveBeforeClick:false, delay:0, waitAfter:false, timeout: 2000}).catch(()=>{});
      await sleep(350);
      const after = await t.evaluate(() => { const html = document.body.innerHTML; let hsh = 0;
        for (let k = 0; k < html.length; k++) hsh = (hsh * 31 + html.charCodeAt(k)) | 0;
        const tgt = location.hash.length > 1 ? document.getElementById(decodeURIComponent(location.hash.slice(1))) : null;
        return {hash: hsh, url: location.href, y: scrollY, hasTarget: !!tgt}; }).catch(() => ({navigated: true}));
      const domChanged = after.hash !== info.hash;
      const realNav = after.navigated || (after.url.split('#')[0] !== info.url.split('#')[0]);
      const anchorMove = after.url !== info.url && after.hasTarget;
      if (!domChanged && !realNav && !anchorMove) r.dead_controls.push({label: info.label, href: info.href});
      await t.goto('http://127.0.0.1:PORT/PAGE'); await t.waitForLoadState('domcontentloaded'); await prep();
    }
    out[name] = r;
  }
  console.log('RESULT=' + JSON.stringify(out));
} finally { await closeTab(t); }
'''


def flat_ratio(png):
    im = Image.open(io.BytesIO(png)).convert('L')
    W, H = im.size; cw, ch = W // 16, H // 10; flat = 0
    for gy in range(10):
        for gx in range(16):
            if ImageStat.Stat(im.crop((gx * cw, gy * ch, (gx + 1) * cw, (gy + 1) * ch))).stddev[0] < 4:
                flat += 1
    return round(flat / 160, 3)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('site'); ap.add_argument('out'); ap.add_argument('--page', default='index.html')
    ap.add_argument('--ref-desktop'); ap.add_argument('--ref-mobile')
    a = ap.parse_args()
    root = Path(a.site).resolve()

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, format, *args): return
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=str(root)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        p = subprocess.run(['aside', 'repl', '--agent', 'claude-code', '--title', 'ui_audit', '--json', '--file', '-'],
                           input=JS.replace('PORT', str(srv.server_port)).replace('PAGE', a.page), capture_output=True, text=True, timeout=600, encoding="utf-8", errors="replace")
        run = json.loads(p.stdout)['run']
    except Exception as e:
        print('ERROR:', repr(e)[:300], file=sys.stderr); return 2
    finally:
        srv.shutdown()
    if run.get('error'):
        print('ERROR:', str(run['error'])[:300], file=sys.stderr); return 2
    text = '\n'.join(c['text'] for c in run['content'] if c['type'] == 'text')
    res = json.loads(text.split('RESULT=')[1].splitlines()[0])
    shots = [base64.b64decode(c['data']) for c in run['content'] if c['type'] == 'image']
    for name, png in zip(['desktop', 'mobile'], shots):
        res[name]['flat_ratio'] = flat_ratio(png)
    fails = []
    for name, r in res.items():
        if r['overflow'] > 0: fails.append(f'{name}: 가로 넘침 {r["overflow"]}px')
        if r['broken_images']: fails.append(f'{name}: 깨진 이미지 {r["broken_images"]}')
        if r['dead_controls']: fails.append(f'{name}: 동작 없는 컨트롤 {len(r["dead_controls"])}개 {[d["label"] for d in r["dead_controls"]][:8]}')
        ref = getattr(a, f'ref_{name}')
        if ref:
            r['ref_flat_ratio'] = flat_ratio(Path(ref).read_bytes())
            if r['flat_ratio'] - r['ref_flat_ratio'] > FLAT_REL_LIMIT:
                fails.append(f'{name}: 첫 화면 빈 면적 {r["flat_ratio"]:.0%}, 레퍼런스 {r["ref_flat_ratio"]:.0%}보다 {FLAT_REL_LIMIT:.0%}p 넘게 비었음')
    res['fails'] = fails; res['pass'] = not fails
    Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print('\n'.join(fails) if fails else 'ui_audit: 통과')
    return 0 if not fails else 1


if __name__ == '__main__':
    for _s in (sys.stdin, sys.stdout, sys.stderr):  # 윈도우의 파이프 기본 글자 방식(cp949·cp1252)은 ✓·—·이모지나 한글에서 멈춘다
        if hasattr(_s, "reconfigure"):
            _s.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
