"""ref_extract: 레퍼런스 페이지를 여러 화면 스크롤 캡처하고, 화면마다 보이는 요소의 계산 스타일
(글꼴·크기·자간·줄높이·색·위치·버튼 모양)을 JSON으로 뽑는다. 말로 옮기지 않고 수치 그대로 재현하기 위한 자료.

사용: ref_extract.py <out_dir> <이름>=<URL> [<이름>=<URL> ...]
산출: <이름>-desktop-0..4.jpg, <이름>-mobile-0..2.jpg, <이름>.json
"""
import subprocess, json, base64, sys, concurrent.futures
from pathlib import Path
if len(sys.argv) < 3 or any('=' not in a for a in sys.argv[2:]):
    sys.exit('usage: ref_extract.py <out_dir> <name>=<url> ...')
P = Path(sys.argv[1]).resolve(); P.mkdir(parents=True, exist_ok=True)
SITES = dict(a.split('=', 1) for a in sys.argv[2:])
JS = r'''
const t = await openTab(URL_, {waitUntil:'domcontentloaded'});
const out = {url: URL_, shots: {}};
try {
  for (const [name, w, h, n] of [['desktop',1280,800,5],['mobile',390,844,3]]) {
    await t.setViewportSize({width:w, height:h});
    await sleep(3000);
    out.shots[name] = [];
    for (let i = 0; i < n; i++) {
      await t.evaluate(y => scrollTo(0, y), i * h);
      await sleep(1600);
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
        return {items: items.slice(0, 60), media, bodyBg: getComputedStyle(document.body).backgroundColor};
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
    try:
        r = subprocess.run(['aside','repl','--agent','claude-code','--title',f'레퍼런스 추출 {name}','--json','--file','-'],
                           input=JS.replace('URL_', json.dumps(url)), capture_output=True, text=True, timeout=240)
        run_ = json.loads(r.stdout)['run']
        txt = '\n'.join(c['text'] for c in run_['content'] if c['type']=='text')
        res = json.loads(txt.split('RESULT=')[1].splitlines()[0])
        imgs = [base64.b64decode(c['data']) for c in run_['content'] if c['type']=='image']
        labels = [f'desktop-{i}' for i in range(5)] + [f'mobile-{i}' for i in range(3)]
        for k, data in zip(labels, imgs): (P/f'{name}-{k}.jpg').write_bytes(data)
    except Exception as e:
        res = {'url': url, 'error': repr(e)[:300]}
    (P/f'{name}.json').write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print(name, 'error '+res['error'] if 'error' in res else 'ok', flush=True)
with concurrent.futures.ThreadPoolExecutor(2) as ex: list(ex.map(lambda kv: run(*kv), SITES.items()))
