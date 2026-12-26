"""ref_extract: 레퍼런스 페이지를 여러 화면 스크롤 캡처하고, 화면마다 보이는 요소의 계산 스타일
(글꼴·크기·자간·줄높이·색·위치·버튼 모양)을 JSON으로 뽑는다. 말로 옮기지 않고 수치 그대로 재현하기 위한 자료.

사용: ref_extract.py <out_dir> <이름>=<URL> [<이름>=<URL> ...] [--desktop 5] [--mobile 3] [--spread] [--keep-overlays]
산출: <이름>-desktop-0..N.jpg, <이름>-mobile-0..M.jpg, <이름>.json
  json: 화면별 요소(제목·버튼 우선 150개)·섹션 박스(패딩·배경)·미디어, page_height, final_url, title.
  404로 보이거나 다른 주소로 넘어가면 json에 warning을 남기고 출력에 WARNING을 찍는다. 캡처를 쓰기 전에 확인한다.

- 기본은 화면 높이만큼씩 내려가며 찍는다(0, h, 2h ...). 페이지가 길거나 첫 수천 px가 스크롤 고정 영상이면
  섹션 구조가 안 잡힌다(2026-12 실측: 47,399px 페이지에서 첫 4,000px가 전부 같은 영상). 그때는 --spread로
  전체 높이를 N등분한 위치에서 찍고, 내 화면도 site_shoot.py --spread로 같은 비율 위치에서 찍어 대조한다.
- 쿠키 동의창·지역 안내 모달처럼 화면을 덮는 고정 레이어는 찍기 전에 DOM에서 지운다(--keep-overlays로 끔).
"""
import argparse, subprocess, json, base64, concurrent.futures, sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):  # 윈도우의 파이프 기본 글자 방식(cp949·cp1252)은 ✓·—·이모지나 한글에서 멈춘다
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")

ap = argparse.ArgumentParser()
ap.add_argument('out'); ap.add_argument('sites', nargs='+')
ap.add_argument('--desktop', type=int, default=5); ap.add_argument('--mobile', type=int, default=3)
ap.add_argument('--spread', action='store_true'); ap.add_argument('--keep-overlays', action='store_true')
A = ap.parse_args()
if any('=' not in s for s in A.sites):
    ap.error('sites must be <name>=<url>')
P = Path(A.out).resolve(); P.mkdir(parents=True, exist_ok=True)
SITES = dict(s.split('=', 1) for s in A.sites)

CLEAN = r'''
const CLEAN = () => KEEP_ ? null : t.evaluate(() => {
  const sel = ['#onetrust-consent-sdk','#onetrust-banner-sdk','.onetrust-pc-dark-filter','#didomi-host','.didomi-popup-backdrop',
    '#CybotCookiebotDialog','.cc-window','[id*="cookie" i][role="dialog"]','[class*="cookie-banner" i]','[class*="consent" i][role="dialog"]'];
  sel.forEach(s => document.querySelectorAll(s).forEach(e => e.remove()));
  for (const e of [...document.querySelectorAll('body *')]) {
    const c = getComputedStyle(e); if (c.position !== 'fixed') continue;
    const z = parseInt(c.zIndex) || 0, r = e.getBoundingClientRect(), txt = (e.innerText || '').slice(0, 400);
    const covers = r.width * r.height > innerWidth * innerHeight * 0.5;
    const isDialog = e.getAttribute('role') === 'dialog' || e.getAttribute('aria-modal') === 'true';
    const cookie = /accept all cookies|cookie settings|cookies? policy|we use cookies|쿠키|개인정보 수집에 동의/i.test(txt) && r.height < innerHeight * 0.6;
    if ((z >= 50 && covers) || cookie || (isDialog && /cookie|consent|동의|region|country|지역|국가|right site|올바른 사이트/i.test(txt))) e.remove();
  }
  document.documentElement.style.overflow = ''; document.body.style.overflow = ''; return true; });
'''
JS = CLEAN + r'''
const out = {url: URL_, shots: {}, page_height: {}};
try {
  await sleep(1500);
  out.final_url = await t.evaluate(() => location.href);
  out.title = await t.evaluate(() => document.title);
  out.not_found = await t.evaluate(() => /\b404\b|page not found|not found|찾을 수 없|존재하지 않/i.test(document.title + ' ' + (document.querySelector('h1')?.innerText || '')));
  for (const [name, w, h, n] of [['desktop',1280,800,ND_],['mobile',390,844,NM_]]) {
    await t.setViewportSize({width:w, height:h});
    await sleep(3000); await CLEAN();
    const H = await t.evaluate(() => document.documentElement.scrollHeight);
    out.page_height[name] = H;
    out.shots[name] = [];
    for (let i = 0; i < n; i++) {
      const y = SPREAD_ ? Math.round(i * Math.max(0, H - h) / Math.max(1, n - 1)) : i * h;
      await t.evaluate(y => scrollTo(0, y), y);
      await sleep(1600); await CLEAN();
      const spec = await t.evaluate(() => {
        const vw = innerWidth, vh = innerHeight;
        const vis = el => { const r = el.getBoundingClientRect(); const cs = getComputedStyle(el);
          if (cs.visibility==='hidden'||cs.display==='none'||+cs.opacity===0) return null;
          return (r.bottom>0 && r.top<vh && r.right>0 && r.left<vw && r.width>0 && r.height>0) ? r : null; };
        const pick = (el, r) => { const c = getComputedStyle(el); return {
          tag: el.tagName.toLowerCase(), text: (el.innerText||el.getAttribute('aria-label')||'').trim().replace(/\s+/g,' ').slice(0,50),
          x: Math.round(r.left), y: Math.round(r.top), w: Math.round(r.width), h: Math.round(r.height),
          font: c.fontFamily.split(',')[0].replace(/["']/g,''), size: c.fontSize, weight: c.fontWeight, ls: c.letterSpacing, lh: c.lineHeight,
          color: c.color, bg: c.backgroundColor, radius: c.borderRadius, pad: c.padding, border: c.borderTopWidth+' '+c.borderTopColor, bf: c.backdropFilter }; };
        const items = [];
        for (const el of document.querySelectorAll('h1,h2,h3,h4,p,a,button,span,li,small,strong')) {
          const isBtn = el.tagName==='BUTTON' || (el.tagName==='A' && getComputedStyle(el).backgroundColor !== 'rgba(0, 0, 0, 0)');
          if (!isBtn && !(el.childElementCount===0 && el.innerText && el.innerText.trim())) continue;
          const r = vis(el); if (r) items.push(pick(el, r));
        }
        const media = [...document.querySelectorAll('img,video,picture')].map(el => { const r = vis(el); return r && r.width*r.height > vw*vh*0.05 ? {tag: el.tagName.toLowerCase(), x:Math.round(r.left), y:Math.round(r.top), w:Math.round(r.width), h:Math.round(r.height), fit: getComputedStyle(el).objectFit} : null; }).filter(Boolean);
        const rank = it => /^h[1-4]$/.test(it.tag) ? 0 : (it.tag === 'button' || it.bg !== 'rgba(0, 0, 0, 0)') ? 1 : 2;
        items.sort((a, b) => rank(a) - rank(b));
        const sections = [...document.querySelectorAll('header,section,footer,main > div,[class*="section" i]')].map(el => { const r = vis(el);
          if (!r || r.width < vw * 0.6 || r.height < 120) return null; const c = getComputedStyle(el);
          return {tag: el.tagName.toLowerCase(), cls: (el.className && el.className.baseVal === undefined ? el.className : '').toString().slice(0, 60),
                  y: Math.round(r.top), h: Math.round(r.height), pad: c.padding, bg: c.backgroundColor, bgImage: c.backgroundImage === 'none' ? '' : 'yes'}; }).filter(Boolean).slice(0, 12);
        return {scrollY: Math.round(scrollY), items: items.slice(0, 150), sections, media, bodyBg: getComputedStyle(document.body).backgroundColor};
      });
      out.shots[name].push(spec);
      display(await t.screenshot());
    }
    await t.evaluate(() => scrollTo(0, 0));
  }
  console.log('RESULT=' + JSON.stringify(out));
} catch (e) { console.log('RESULT=' + JSON.stringify({url: URL_, error: String(e).slice(0,300)})); }
finally { await closeTab(t); }
'''


def run(name, url):
    js = ("const t = await openTab(URL_, {waitUntil:'domcontentloaded'});\n" + JS) \
        .replace('URL_', json.dumps(url)).replace('ND_', str(A.desktop)).replace('NM_', str(A.mobile)) \
        .replace('SPREAD_', 'true' if A.spread else 'false').replace('KEEP_', 'true' if A.keep_overlays else 'false')
    try:
        r = subprocess.run(['aside', 'repl', '--agent', 'claude-code', '--title', f'레퍼런스 추출 {name}', '--json', '--file', '-'],
                           input=js, capture_output=True, text=True, timeout=120 + 30 * (A.desktop + A.mobile), encoding="utf-8", errors="replace")
        run_ = json.loads(r.stdout)['run']
        txt = '\n'.join(c['text'] for c in run_['content'] if c['type'] == 'text')
        res = json.loads(txt.split('RESULT=')[1].splitlines()[0])
        imgs = [base64.b64decode(c['data']) for c in run_['content'] if c['type'] == 'image']
        labels = [f'desktop-{i}' for i in range(A.desktop)] + [f'mobile-{i}' for i in range(A.mobile)]
        for k, data in zip(labels, imgs):
            (P / f'{name}-{k}.jpg').write_bytes(data)
    except Exception as e:
        res = {'url': url, 'error': repr(e)[:300]}
    res['mode'] = 'spread' if A.spread else 'screens'
    if res.get('not_found') or (res.get('final_url') and res['final_url'].rstrip('/') != url.rstrip('/')):
        res['warning'] = f"열린 주소 {res.get('final_url')} · 제목 {res.get('title')!r}" + (' · 404/없는 페이지로 보임' if res.get('not_found') else ' · 다른 주소로 넘어감')
    (P / f'{name}.json').write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    status = 'error ' + res['error'] if 'error' in res else f"ok page_height={res.get('page_height')}"
    print(name, status + (f"  WARNING: {res['warning']}" if res.get('warning') else ''), flush=True)


with concurrent.futures.ThreadPoolExecutor(2) as ex:
    list(ex.map(lambda kv: run(*kv), SITES.items()))
