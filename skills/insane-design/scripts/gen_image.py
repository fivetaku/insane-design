#!/usr/bin/env python3
"""pumasi:image(imagen.sh)를 감싸 생성 이미지를 확실히 회수한다.

imagen.sh는 codex가 이미지를 저장한 뒤에도 프로세스가 끝나지 않아 수십 분 묶이는 일이 있다
(2026-12-16 실측 3회). 이 래퍼는 imagen.sh 로그에서 codex 세션(thread_id)을 읽고
~/.codex/generated_images/<thread_id>/ 에 파일이 생기면 바이트 그대로 복사한 뒤 남은 프로세스를 정리한다.
후처리는 하지 않는다(원본 SHA1 유지).

사용: gen_image.py <prompt.md> <target.png> <aspect> [--ref img ...] [--timeout 1500]
종료 코드: 0 성공, 5 시간 초과·산출물 없음, 2 인자 오류
"""
import argparse, glob, hashlib, os, re, shutil, signal, subprocess, sys, time
from pathlib import Path

IMAGEN = sorted(glob.glob(os.path.expanduser(
    '~/.claude/plugins/cache/gptaku-plugins/pumasi/*/skills/image/scripts/imagen.sh')))
GEN = Path(os.environ.get('CODEX_HOME', os.path.expanduser('~/.codex'))) / 'generated_images'


def sha1(p):
    return hashlib.sha1(Path(p).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('prompt'); ap.add_argument('target'); ap.add_argument('aspect')
    ap.add_argument('--ref', action='append', default=[])
    ap.add_argument('--timeout', type=int, default=1500)
    a = ap.parse_args()
    if not IMAGEN:
        print('ERROR: pumasi imagen.sh not found', file=sys.stderr); return 2
    target = Path(a.target).resolve(); target.parent.mkdir(parents=True, exist_ok=True)
    log = target.with_suffix('.gen.log')
    cmd = ['bash', IMAGEN[-1], a.prompt, str(target), a.aspect]
    for r in a.ref:
        cmd += ['--ref', r]
    with open(log, 'w') as fh:
        proc = subprocess.Popen(cmd, stdout=fh, stderr=subprocess.STDOUT, start_new_session=True)
    start, json_path, tid, found, seen = time.time(), None, None, None, {}
    try:
        while time.time() - start < a.timeout:
            if proc.poll() is not None and target.exists():
                print(f'path: {target}\nsha1: {sha1(target)}\nvia: imagen.sh'); return 0
            text = log.read_text(errors='ignore')
            if not json_path and (m := re.search(r'json: (\S+)', text)):
                json_path = m.group(1)
            if json_path and not tid and Path(json_path).exists():
                m = re.search(r'"thread_id"\s*:\s*"([0-9a-f-]{36})"', Path(json_path).read_text(errors='ignore'))
                tid = m and m.group(1)
            if tid:
                files = sorted((GEN / tid).glob('exec-*.*')) if (GEN / tid).exists() else []
                for f in files:
                    size = f.stat().st_size
                    if size and seen.get(f) == size:
                        found = f; break
                    seen[f] = size
            if found:
                time.sleep(20)  # imagen.sh가 스스로 끝낼 기회를 준다
                if proc.poll() is None or not target.exists():
                    dst = target.with_suffix(found.suffix)
                    shutil.copyfile(found, dst)
                    print(f'path: {dst}\nsha1: {sha1(dst)}\nvia: recovered {found}')
                else:
                    print(f'path: {target}\nsha1: {sha1(target)}\nvia: imagen.sh')
                return 0
            if proc.poll() is not None and not target.exists() and not tid:
                print('ERROR: imagen.sh exited without output; see ' + str(log), file=sys.stderr); return 5
            time.sleep(5)
        print('ERROR: timeout; see ' + str(log), file=sys.stderr); return 5
    finally:
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass


if __name__ == '__main__':
    sys.exit(main())
