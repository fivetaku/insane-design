# Redesign 모드

기존 화면을 개편하거나(`mode: redesign`) 레퍼런스를 따라 새 화면을 만든다(`mode: new`). 운영 변경, 배포, 비공개 화면의 외부 전송은 하지 않는다. 사용자가 작업 폴더를 지정했으면 그 폴더를 세션 폴더로 쓰고, 아니면 `redesign/<대상>-<날짜>/`를 만든다. 모든 파일 경로는 세션 폴더 하위 상대경로로 둔다.

2026-12 실험에서 확인한 것:
- 레퍼런스를 색·글자 크기·배치 같은 규칙 몇 줄로 요약한 뒤 처음부터 다시 지으면 "요즘 사이트의 평균"이 나온다. 레퍼런스가 없어도 만들 수 있는 수준이라 쓸모가 없다.
- 차이는 두 곳에서 난다. 첫째, 레퍼런스 화면의 계산 스타일 실측값과 섹션 순서를 그대로 재현하는 것. 둘째, 그 구조를 채우는 재료(사진·커버·제품 이미지)를 레퍼런스 수준으로 만드는 것.
- AI 일러스트 히어로, 같은 틀로 찍어낸 가짜 이미지, 크림+세리프+갈색 배색은 품질을 떨어뜨렸다.
- 만들고 나서 "아쉬운 점"만 보고하면 사람이 다시 시켜야 한다. 그래서 고칠 수 있는 것은 아래 개선 루프에서 전부 고친 뒤에 보고한다.

## 절차

1. **과업 고정**: 이 화면에서 사용자가 하려는 일, 꼭 동작해야 하는 대표 과업 하나, 담을 콘텐츠를 3줄로 적는다. `mode: redesign`이면 원본을 찍는다: `python3 ${CLAUDE_PLUGIN_ROOT}/skills/insane-design/scripts/site_shoot.py <원본 URL 또는 폴더> <session> --prefix before- --desktop 1 --mobile 1` → `before-desktop-0.jpg`가 `before`다. 원본이 HTML 조각(전체 페이지가 아닌 컴포넌트·템플릿)이면 원본 CSS만 연결한 최소 호스트 페이지 `before/index.html`에 넣어 렌더한 뒤 찍고, 그렇게 했다고 `spec.md`에 적는다. 비공개·로그인 화면은 사용자가 직접 준 캡처만 쓴다.
2. **레퍼런스 추출**: 사용자가 지명한 사이트가 있으면 그것을 쓴다. 없으면 같은 과업을 하는 실제 상용 사이트 중 개성이 뚜렷한 곳을 고른다. 절제된 스타일은 따라 해도 평범하게 나온다.
   `python3 ${CLAUDE_PLUGIN_ROOT}/skills/insane-design/scripts/ref_extract.py <session>/refs <이름>=<URL> ... [--spread] [--desktop N]`
   데스크톱 5화면·모바일 3화면을 스크롤 캡처하고, 화면마다 요소의 계산 스타일(크기·굵기·줄높이·색·버튼 크기·radius·위치)을 JSON으로 저장한다. 쿠키 동의창·지역 안내 모달은 찍기 전에 지운다. 출력에 `WARNING`(404·다른 주소로 넘어감)이 뜨면 그 캡처를 쓰지 말고 주소를 바꾸며, 바꾼 사실을 `spec.md`에 적는다. 실측 JSON의 `sections`에 섹션 패딩·배경이 있다. JSON의 `page_height`가 화면 6~7장(약 5,000px)을 넘거나 캡처가 같은 장면만 반복되면(스크롤 고정 영상) `--spread --desktop 8~16`으로 다시 찍는다. 전체 높이를 N등분한 위치에서 찍어 섹션 구조가 잡힌다. 로그인된 브라우저로 앱을 캡처하면 사용자 실제 데이터가 찍힐 수 있다. 그런 캡처는 외부로 보내지 않고 보고에 그 사실을 적는다.
3. **구조 재현표**: `spec.md`에 레퍼런스 섹션마다 캡처 파일, 실측값(글자 크기/줄높이/굵기, 버튼 W×H·radius·색, 이미지 크기), 내 화면에서 대응하는 섹션을 적는다. 값은 JSON에서 그대로 옮기고 말로 바꾸지 않는다. 서체처럼 그대로 쓸 수 없는 것만 대체하고 그 사실을 표시한다.
4. **재료 제작**: 구조를 채울 이미지를 먼저 만든다.
   `python3 ${CLAUDE_PLUGIN_ROOT}/skills/insane-design/scripts/gen_image.py <prompt.md> <target.png> <비율> [--ref <앵커>]`
   기본(`--backend auto`)은 codex로 만들고, codex가 용량 초과로 재연결만 반복하거나 15분 동안 산출물이 없으면 grok으로 다시 만든다. grok은 1:1·16:9·9:16만 받아 가장 가까운 비율로 바꾸고 `aspect:` 줄로 알린다. 그 이미지는 화면에서 잘림을 확인한다. 장당 수 분 걸리므로 `nohup python3 … gen_image.py … > <target>.out 2>&1 &`처럼 셸과 떨어진 프로세스로 띄우고(셸 도구의 시간 한도에 함께 죽지 않게), 기다리는 동안 구현을 진행한다. 동시에 4~5장 넘게 띄우면 codex가 용량 초과를 내기 쉽다. codex와 grok이 모두 실패해 재료를 만들 수 없으면 있는 재료로 진행하고, 그 결함은 루프에서 `unfixable`·`external-limit`로 남기며 `detail`에 실패 원문을 적는다.
   - 대표 이미지 1장(앵커)을 먼저 만들고 눈으로 확인한 뒤, 나머지는 `--ref 앵커`로 같은 피사체를 유지한다. 서로 독립된 이미지는 병렬로 돌린다.
   - 실존 제품·브랜드와 닮았는지 본다. 닮았으면 구별되는 특징(형태·조명 시그니처·비례)을 프롬프트에 명시해 앵커부터 다시 만든다.
   - 모바일처럼 비율이 크게 다른 화면에는 그 비율의 이미지를 따로 만든다. 가로 사진을 잘라 쓰고 남는 곳을 단색으로 채우지 않는다.
5. **구현**: 3의 값과 4의 재료로 실제 코드를 만든다. 화면에 보이는 컨트롤은 모두 동작하게 한다(메뉴 열기, 캐러셀 넘기기, 신청 폼 등). 동작시킬 수 없는 것은 화면에서 뺀다.
6. **개선 루프**: 아래를 한 라운드로 하고, 걸린 것이 없을 때까지 최대 5라운드 돈다.
   0. 촬영: `python3 ${CLAUDE_PLUGIN_ROOT}/skills/insane-design/scripts/site_shoot.py <site> <session>/session [--spread]`. 레퍼런스를 `--spread`로 찍었으면 같은 옵션·같은 장 수로 찍는다. `session/desktop-N.jpg`·`mobile-N.jpg`가 생기고 대조판과 증거가 이 이름을 쓴다.
   1. 기계 검사: `python3 ${CLAUDE_PLUGIN_ROOT}/skills/insane-design/scripts/ui_audit.py <site> <session>/loop/audit-rN.json --ref-desktop <레퍼런스 첫 화면> --ref-mobile <레퍼런스 모바일 첫 화면>`. 가로 넘침, 깨진 이미지, 동작 없는 컨트롤, 레퍼런스보다 과하게 빈 첫 화면을 잡는다.
   2. 과업 검사: 대표 과업을 두 폭에서 실제로 수행하는 스크립트를 직접 짜서 돌린다(과업마다 달라 공용 스크립트가 없다). 결과를 `loop/task-rN.json`에 `{"pass": true|false, "steps": [...], "result_text": "..."}`로 남긴다. 결과 문구와 버튼 가림 여부를 포함한다.
   3. 대조: `python3 ${CLAUDE_PLUGIN_ROOT}/skills/insane-design/scripts/loop_board.py <session>/loop/board-rN.jpg <session>/refs/<이름> <session>/session/ [--desktop N]`로 레퍼런스와 내 화면을 같은 위치끼리 나란히 놓고 직접 본다. 내 쪽이 못한 점을 모두 적는다. 재료의 질, 잘림, 빈 공간, 위계, 간격, 실존 제품과 닮음, 동작하지 않는 것을 본다.
   4. 고침: 적은 것을 전부 고친다. 재료가 원인이면 이미지를 다시 만든다.
   5. 기록: `loop.json`에 라운드마다 `audit`·`board`·`issues`를 남기고, 마지막 라운드에는 `task`도 남긴다. 기계 검사를 돌리지 않은 회차는 라운드로 세지 않는다. 각 항목의 `status`는 `fixed` 또는 `unfixable`이다. `unfixable`은 `reason`이 `owner-input`(사람만 정할 수 있음) 또는 `external-limit`(도구·서비스 한계)일 때만 쓰고 `detail`에 구체적으로 적는다. 고친 라운드 뒤에는 다시 확인하는 라운드가 반드시 와야 한다.
   마지막 라운드는 기계 검사와 과업 검사를 모두 통과하고, 대조에서 새 문제가 나오지 않아야 한다. 보고할 약점이 떠오르면 그것은 루프에서 고칠 대상이다. 고치지 않은 약점을 "아쉬운 점"으로 보고하지 않는다.
7. **증거 게이트**: 세션 폴더에 `evidence.json`을 쓰고 게이트를 돌린다.

```json
{"mode":"new","references":["refs/main-desktop-0.jpg"],"desktop":"session/desktop-0.jpg","mobile":"session/mobile-0.jpg",
 "loop":"loop.json","checks":{"task":true,"layout":true,"content":true},"decision":"review"}
```

`mode: redesign`이면 `before`가 더 필요하다.

```json
{"mode":"redesign","before":"before-desktop-0.jpg","references":["refs/main-desktop-0.jpg"],
 "desktop":"session/desktop-0.jpg","mobile":"session/mobile-0.jpg",
 "loop":"loop.json","checks":{"task":true,"layout":true,"content":true},"decision":"review"}
```

```json
{"rounds":[{"round":1,"audit":"loop/audit-r1.json","board":"loop/board-r1.jpg",
  "issues":[{"id":"dead-nav","detail":"상단 메뉴 8개가 동작 없음","status":"fixed","fix":"메뉴 패널 구현"}]},
 {"round":2,"audit":"loop/audit-r2.json","task":"loop/task-r2.json","board":"loop/board-r2.jpg","issues":[]}]}
```

`python3 ${CLAUDE_PLUGIN_ROOT}/skills/insane-design/scripts/redesign_gate.py <session>/evidence.json`

`decision`은 `review`(사람 검토 대상) 또는 `reject`(폐기)만 쓴다. `review`는 승인이 아니다. 게이트가 통과하지 않으면 완료로 보고하지 않는다.

## 최종 보고

한 줄 결과, 따른 레퍼런스와 재현한 실측값 요약, 루프 라운드 수와 각 라운드에서 고친 것, 게이트 결과를 쓴다. `unfixable`로 남긴 항목이 있으면 사유와 함께 적는다. 그 밖의 약점 나열은 하지 않는다.
