#!/usr/bin/env python3
"""redesign_gate: 리디자인 증거 최소 검사기.

사용: python3 redesign_gate.py <session>/evidence.json
종료 코드: 0 = 사람 검토 가능(승인 아님), 1 = reject(검토 탈락), 2 = 차단(자료 누락·불충분·그 외 decision).

검사: 파일이 세션 안의 실제 이미지로 열리는지, 바이트 중복, 가로/세로 비율, 그리고 개선 루프 기록(loop.json).
루프 규칙: 라운드 1개 이상, 모든 이슈는 fixed 또는 unfixable(사유 owner-input·external-limit + detail),
fixed가 있는 라운드 뒤에는 확인 라운드가 있어야 하고, 모든 라운드에 ui_audit 결과(audit)와 대조판(board)이 있어야 하며,
마지막 라운드의 ui_audit 결과와 과업 검사 결과(task, {"pass": true, ...})가 모두 pass여야 한다.
한계: 디자인 품질, 대조에서 문제를 빠짐없이 적었는지, 의미상 비슷한 이미지(재인코딩 복제)는 판단하지 못한다.
"""
import hashlib
import json
import os
import sys

from PIL import Image

CHECKS = ("task", "layout", "content")
REASONS = ("owner-input", "external-limit")
MAX_ROUNDS = 5
NOTE = "주의: 파일·비율·루프 기록 형식만 확인함. 품질과 대조의 충실함은 확인하지 못하며 승인이 아님."


def _load(session, rel, label, errors, seen):
    if not isinstance(rel, str) or not rel or os.path.isabs(rel) or ".." in rel.replace("\\", "/").split("/"):
        errors.append(f"{label}: 세션 하위 상대경로가 아님")
        return None
    path = os.path.realpath(os.path.join(session, rel))
    if os.path.commonpath([session, path]) != session:
        errors.append(f"{label}: 세션 밖을 가리킴")
        return None
    try:
        with open(path, "rb") as f:
            digest = hashlib.sha256(f.read()).hexdigest()
        with Image.open(path) as im:
            im.load()
            size = im.size
    except Exception as e:
        errors.append(f"{label}: 이미지로 열리지 않음 ({type(e).__name__})")
        return None
    if digest in seen:
        errors.append(f"{label}: {seen[digest]}와 동일한 파일")
        return None
    seen[digest] = label
    return size


def _read_json(session, rel, label, errors):
    if not isinstance(rel, str) or not rel or os.path.isabs(rel) or ".." in rel.replace("\\", "/").split("/"):
        errors.append(f"{label}: 세션 하위 상대경로가 아님")
        return None
    path = os.path.realpath(os.path.join(session, rel))
    if os.path.commonpath([session, path]) != session:
        errors.append(f"{label}: 세션 밖을 가리킴")
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        errors.append(f"{label}: JSON을 읽을 수 없음")
        return None


def _check_loop(session, rel, errors, seen):
    loop = _read_json(session, rel, "loop", errors)
    if loop is None:
        return
    rounds = loop.get("rounds") if isinstance(loop, dict) else None
    if not isinstance(rounds, list) or not rounds:
        errors.append("loop: 라운드가 하나 이상 필요")
        return
    if len(rounds) > MAX_ROUNDS:
        errors.append(f"loop: 라운드는 최대 {MAX_ROUNDS}개")
    for i, rd in enumerate(rounds):
        tag = f"loop.rounds[{i}]"
        if not isinstance(rd, dict):
            errors.append(f"{tag}: 객체가 아님")
            continue
        _load(session, rd.get("board"), f"{tag}.board", errors, seen)
        if i < len(rounds) - 1:
            _read_json(session, rd.get("audit"), f"{tag}.audit", errors)
        issues = rd.get("issues")
        if not isinstance(issues, list):
            errors.append(f"{tag}.issues: 목록이 필요")
            continue
        fixed = False
        for j, it in enumerate(issues):
            st = it.get("status") if isinstance(it, dict) else None
            if st == "fixed":
                fixed = True
                if not it.get("fix"):
                    errors.append(f"{tag}.issues[{j}]: fixed에는 fix 설명이 필요")
            elif st == "unfixable":
                if it.get("reason") not in REASONS or not it.get("detail"):
                    errors.append(f"{tag}.issues[{j}]: unfixable은 reason(owner-input|external-limit)과 detail 필요")
            else:
                errors.append(f"{tag}.issues[{j}]: status는 fixed 또는 unfixable (열린 이슈 금지)")
        if fixed and i == len(rounds) - 1:
            errors.append(f"{tag}: 고친 뒤 확인 라운드가 없음")
    last = rounds[-1] if isinstance(rounds[-1], dict) else {}
    audit = _read_json(session, last.get("audit"), "loop 마지막 audit", errors)
    if isinstance(audit, dict) and audit.get("pass") is not True:
        errors.append("loop: 마지막 라운드 ui_audit가 통과하지 않음")
    task = _read_json(session, last.get("task"), "loop 마지막 task", errors)
    if isinstance(task, dict) and task.get("pass") is not True:
        errors.append("loop: 마지막 라운드 과업 검사가 통과하지 않음")


def check(evidence_path):
    """(exit_code, messages) 반환."""
    try:
        with open(evidence_path, encoding="utf-8") as f:
            ev = json.load(f)
        assert isinstance(ev, dict)
    except Exception:
        return 2, ["evidence.json을 읽을 수 없음"]
    if ev.get("decision") == "reject":
        return 1, ["decision=reject: 검토 탈락"]

    session = os.path.realpath(os.path.dirname(os.path.abspath(evidence_path)))
    errors, seen = [], {}
    refs = ev.get("references")
    if not isinstance(refs, list) or not refs:
        errors.append("references: 하나 이상 필요")
        refs = []
    sizes = {}
    mode = ev.get("mode", "redesign")
    if mode not in ("redesign", "new"):
        errors.append("mode: redesign 또는 new만 허용")
    keys = ["desktop", "mobile"] + (["before"] if mode == "redesign" else [])
    if ev.get("concept") is not None:
        keys.append("concept")
    for key in keys:
        sizes[key] = _load(session, ev.get(key), key, errors, seen)
    for i, r in enumerate(refs):
        _load(session, r, f"references[{i}]", errors, seen)
    d, m = sizes.get("desktop"), sizes.get("mobile")
    if d and d[0] <= d[1]:
        errors.append("desktop: 가로가 세로보다 커야 함")
    if m and m[1] <= m[0]:
        errors.append("mobile: 세로가 가로보다 커야 함")
    _check_loop(session, ev.get("loop"), errors, seen)
    checks = ev.get("checks")
    if not isinstance(checks, dict) or any(checks.get(k) is not True for k in CHECKS):
        errors.append("checks: task/layout/content 모두 true여야 함")
    if ev.get("decision") != "review":
        errors.append("decision: review 또는 reject만 허용")
    if errors:
        return 2, ["차단: " + e for e in errors]
    return 0, ["사람 검토 가능 (승인 아님)"]


def main(argv):
    if len(argv) != 2:
        print("usage: redesign_gate.py <session>/evidence.json", file=sys.stderr)
        return 2
    code, msgs = check(argv[1])
    for line in msgs + [NOTE]:
        print(line)
    return code


if __name__ == "__main__":
    for _s in (sys.stdin, sys.stdout, sys.stderr):  # 윈도우의 파이프 기본 글자 방식(cp949·cp1252)은 ✓·—·이모지나 한글에서 멈춘다
        if hasattr(_s, "reconfigure"):
            _s.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv))
