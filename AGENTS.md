# AGENTS.md

Codex 등 다른 코딩 도구도 `CLAUDE.md`의 규칙을 그대로 따릅니다. 규칙은 `CLAUDE.md` 한 곳에서만 관리합니다.

## 시험지 읽기 금지 (Codex도 반드시 지킴)

- `data/golden/`과 `data/handmade/golden/`은 **평가 전용**입니다. 열지도, 읽지도, 만들지도, 고치지도 않습니다. 셸 명령(`cat`, `head`, `Get-Content`, `grep` 등)과 스크립트 출력으로 내용을 보는 것도 금지입니다.
- 시험용 직접 작성 세트(`data/handmade/golden/`의 `templates.json`, `variants.json`)는 에이전트 개발에 참여하지 않는 팀원이 씁니다.
- 평가 스크립트가 시험지를 읽는 것은 허용됩니다. 그 결과는 점수와 건수만 보고, 틀린 사례 분석은 기능 동결(12/11) 뒤에 합니다.
- Claude Code는 `.claude/settings.json`의 `permissions.deny`로 같은 규칙을 강제합니다.
