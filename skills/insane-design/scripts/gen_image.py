#!/usr/bin/env python3
"""pumasi:image(imagen.sh)를 감싸 생성 이미지를 확실히 회수하고, codex가 막히면 grok으로 넘긴다.

imagen.sh는 codex가 이미지를 저장한 뒤에도 프로세스가 끝나지 않아 수십 분 묶이는 일이 있다
(2026-12-16 실측 3회). 이 래퍼는 imagen.sh 로그에서 codex 세션(thread_id)을 읽고
~/.codex/generated_images/<thread_id>/ 에 파일이 생기면 바이트 그대로 복사한 뒤 남은 프로세스를 정리한다.
후처리는 하지 않는다(원본 SHA1 유지).

codex가 "Selected model is at capacity"로 재연결만 반복하거나(2026-12-16 실측, 동시 실행 5개 중 2개),
--stall 초가 지나도 파일이 없으면 codex를 끊는다. --backend auto(기본)면 그때 grok으로 한 번 더 만든다.
grok은 1:1·16:9·9:16만 받으므로 요청 비율을 가장 가까운 것으로 바꾸고 그 사실을 출력한다.

사용: gen_image.py <prompt.md> <target.png> <aspect> [--ref img ...] [--backend auto|codex|grok]
                   [--timeout 1500] [--stall 900]
출력: path:, sha1:, via:, (grok으로 바꿨으면) aspect: 줄
종료 코드: 0 성공, 5 시간 초과·산출물 없음, 2 인자 오류
"""
import argparse, glob, hashlib, os, re, shutil, signal, subprocess, sys, time
from pathlib import Path

IMAGEN = sorted(glob.glob(os.path.expanduser(
    '~/.claude/plugins/cache/gptaku-plugins/pumasi/*/skills/image/scripts/imagen.sh')))
GEN = Path(os.environ.get('CODEX_HOME', os.path.expanduser('~/.codex'))) / 'generated_images'
CAPACITY = re.compile(r'at capacity|try a different model', re.I)


def sha1(p):
    return hashlib.sha1(Path(p).read_bytes()).hexdigest()


def grok_aspect(aspect):
    try:
        w, h = (float(x) for x in aspect.split(':'))
    except ValueError:
        return '1:1'
    r = w / h
    return '16:9' if r > 1.2 else '9:16' if r < 0.83 else '1:1'


def stop(proc):
    if proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass


def found_output(target, since):
    """since 이후 새로 생긴 산출물. imagen.sh가 확장자를 바꿔 저장했을 수 있다(grok은 보통 jpg)."""
    for p in [target] + sorted(target.parent.glob(target.stem + '.*')):
        if p.exists() and p.suffix.lower() in ('.png', '.jpg', '.jpeg', '.webp') and p.stat().st_mtime >= since:
            return p
    return None


def run_codex(a, target, log):
    """반환: ('ok', path, via) | ('blocked', 사유) | ('fail', 사유)"""
    cmd = ['bash', IMAGEN[-1], a.prompt, str(target), a.aspect, '--backend', 'codex']
    for r in a.ref:
        cmd += ['--ref', r]
    with open(log, 'w') as fh:
        proc = subprocess.Popen(cmd, stdout=fh, stderr=subprocess.STDOUT, start_new_session=True)
    start, json_path, tid, found, seen = time.time(), None, None, None, {}
    try:
        while time.time() - start < a.timeout:
            if proc.poll() is not None and (out := found_output(target, start)):
                return 'ok', out, 'imagen.sh codex'
            text = log.read_text(errors='ignore')
            if not json_path and (m := re.search(r'json: (\S+)', text)):
                json_path = m.group(1)
            jtext = Path(json_path).read_text(errors='ignore') if json_path and Path(json_path).exists() else ''
            if not tid and (m := re.search(r'"thread_id"\s*:\s*"([0-9a-f-]{36})"', jtext)):
                tid = m.group(1)
            if tid:
                files = sorted((GEN / tid).glob('exec-*.*')) if (GEN / tid).exists() else []
                for f in files:
                    size = f.stat().st_size
                    if size and seen.get(f) == size:
                        found = f; break
                    seen[f] = size
            if found:
                time.sleep(20)  # imagen.sh가 스스로 끝낼 기회를 준다
                if proc.poll() is not None and (out := found_output(target, start)):
                    return 'ok', out, 'imagen.sh codex'
                dst = target.with_suffix(found.suffix)
                shutil.copyfile(found, dst)
                return 'ok', dst, f'recovered {found}'
            if CAPACITY.search(jtext) and len(CAPACITY.findall(jtext)) >= 2:
                return 'blocked', 'codex: model at capacity (재연결 반복)'
            if time.time() - start > a.stall:
                return 'blocked', f'codex: {a.stall}초 동안 산출물 없음'
            if proc.poll() is not None and not found_output(target, start):
                return 'fail', 'imagen.sh가 산출물 없이 끝남; ' + str(log)
            time.sleep(5)
        return 'blocked', 'codex: 시간 초과'
    finally:
        stop(proc)


def run_grok(a, target, log):
    asp, start = grok_aspect(a.aspect), time.time()
    cmd = ['bash', IMAGEN[-1], a.prompt, str(target), asp, '--backend', 'grok']
    if a.ref:
        cmd += ['--ref', a.ref[0]]  # grok image_edit는 레퍼런스 1장만 받는다
    with open(log, 'a') as fh:
        fh.write(f'\n[gen_image] grok fallback, aspect {a.aspect} -> {asp}\n'); fh.flush()
        try:
            subprocess.run(cmd, stdout=fh, stderr=subprocess.STDOUT, timeout=a.timeout)
        except subprocess.TimeoutExpired:
            return None, asp
    return found_output(target, start), asp


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('prompt'); ap.add_argument('target'); ap.add_argument('aspect')
    ap.add_argument('--ref', action='append', default=[])
    ap.add_argument('--backend', choices=['auto', 'codex', 'grok'], default='auto')
    ap.add_argument('--timeout', type=int, default=1500)
    ap.add_argument('--stall', type=int, default=900)
    a = ap.parse_args()
    if not IMAGEN:
        print('ERROR: pumasi imagen.sh not found', file=sys.stderr); return 2
    target = Path(a.target).resolve(); target.parent.mkdir(parents=True, exist_ok=True)
    log = target.with_suffix('.gen.log')
    if a.backend in ('auto', 'codex'):
        res = run_codex(a, target, log)
        if res[0] == 'ok':
            print(f'path: {res[1]}\nsha1: {sha1(res[1])}\nvia: {res[2]}'); return 0
        print(f'codex 실패: {res[1]}', file=sys.stderr)
        if a.backend == 'codex':
            return 5
    else:
        log.write_text('')
    out, asp = run_grok(a, target, log)
    if out:
        print(f'path: {out}\nsha1: {sha1(out)}\nvia: imagen.sh grok')
        if asp != a.aspect:
            print(f'aspect: {a.aspect} 요청 → grok {asp}로 생성(grok은 1:1·16:9·9:16만 지원). 화면에서 잘림 확인 필요')
        return 0
    print('ERROR: grok도 산출물 없음; see ' + str(log), file=sys.stderr); return 5


if __name__ == '__main__':
    sys.exit(main())
