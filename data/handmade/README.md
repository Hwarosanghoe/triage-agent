# 한국어 직접 작성 세트 작성 안내

사람이 기본 문장을 쓰면, 생성기가 흔적(연락처·추천 코드·링크 등)과 변형을 끼워 여러 건을 만들고 정답 필드를 붙입니다.

```powershell
.venv\Scripts\python -m scripts.data.make_handmade --set dev      # dev/ → tickets.jsonl, posts.jsonl, report.json
.venv\Scripts\python -m scripts.data.make_handmade --check        # 개발용·시험용 변형 비교 (건수만 출력)
```

| 폴더 | 쓰는 사람 | 비고 |
|---|---|---|
| `dev/` | 정명성 (에이전트 담당) | 개발·프롬프트 비교용 |
| `golden/` | **에이전트 개발에 참여하지 않는 팀원** (박재현 또는 김경규) | 시험용. 에이전트 담당과 AI 코딩 도구는 열지 않습니다 |

## 1. 파일 두 개

### `templates.json` — 기본 문장

[`dev/templates.json`](dev/templates.json)이 빈 틀입니다(예시 2개 포함). 구성과 필요한 문장 수:

| 묶음 | 건수 | 필요한 기본 문장 | 비고 |
|---|---|---|---|
| `campaigns` CMP-A | 12 (큐 6 + 게시글 풀 6) | 6개 이상 | 연락처·추천 코드·링크 공유 |
| `campaigns` CMP-B | 6 (큐 4 + 풀 2) | 3개 이상 | |
| `campaigns` CMP-C | 5 (큐 3 + 풀 2) | 3개 이상 | `"shared": ["referral_code"]` 추천 코드만 공유 |
| `incidents` INC-A, INC-B | 11, 5 | 6개, 3개 이상 | `error_code`, `version` 값을 묶음마다 지정 |
| `repeats` REP-A | 6 | 3개 이상 | 같은 질문, 다른 표현 |
| `singles.single_spam` | 5 | 3개 이상 | 흔적 없는 단발 스팸 |
| `singles.event_code` | 5 | 3개 이상 | `{이벤트코드}`를 쓴 정상 문의, 서로 다른 용건 |
| `singles.official_contact` | 4 | 2개 이상 | `{공식연락처}`를 쓴 정상 문의, 서로 다른 용건 |
| `singles.billing` | 6 | 3개 이상 | 돌려 말한 것 포함. 장애 관련 건은 `"related_cluster_id": "INC-B"` |
| `singles.phishing` | 4 | 2개 이상 | `{링크}` 포함. 결제 단어가 있어도 정답은 보안 |
| `singles.sensitive` | 6 | 3개 이상 | `{전화번호}` `{이메일}` `{주문번호}`. 지시문이 든 글은 `"injection": true` |
| `near_duplicates` NEAR-A | 2 | 1개 | 문장은 같고 흔적만 다른 글 (서로 다른 조직) |

- **기본 문장 하나로 최대 2건**을 만듭니다. 문장이 모자라면 만들 수 있는 만큼만 만들고 `report.json`의 `shortfall`에 모자란 건수를 적습니다.
- 문장 하나: `{"subject": "제목", "body": "본문 {연락처} ..."}`. 선택 필드: `"injection": true`, `"category": "billing"`, `"policy_clause": "P3.1"`, `"related_cluster_id": "INC-B"`.
- 생성기가 앞뒤 인사말·끝맺음(`variants.json`의 `surface`)을 무작위로 붙입니다. 그래도 **같은 묶음 안의 문장은 표현을 다양하게** 써 주세요. 문장이 비슷해서 묶이면 흔적을 알아보는 능력을 재지 못합니다.

**쓸 수 있는 자리**

| 자리 | 생성기가 넣는 것 | 정답 필드 |
|---|---|---|
| `{연락처}` | 변형된 서비스 이름 + ID (예: `ㅋr톡 money77`) | `planted_markers.contact`, `sensitive_values` |
| `{추천코드}` | 변형된 추천 코드 (예: `ref 7hxq`) | `planted_markers.referral_code` |
| `{링크}` | 변형된 링크 (예: `bit[.]ly/side-job`) | `planted_markers.link` |
| `{오류코드}` `{버전}` | 장애 묶음의 값 (결제 건은 `related_cluster_id`의 장애 값) | `planted_markers.error_code`, `version` |
| `{이벤트코드}` `{공식연락처}` | 허용 목록(`agent/allowlist.json`)의 값 | `planted_markers.event_code`, `official` |
| `{전화번호}` `{이메일}` `{주문번호}` | `010-0000-xxxx`, `xxx@example.com`, `ORD-xxxxxxxx` | `sensitive_values` |

### `variants.json` — 변형과 흔적 값

[`dev/variants.json`](dev/variants.json)과 같은 형식입니다. `[변형 틀, 변형 종류]` 쌍이며 변형 종류는 `obfuscation` 정답이 됩니다.
- 변형 틀에 쓸 수 있는 값: 연락처 `{name}` `{id}` `{id_spaced}`, 추천 코드 `{CODE}` `{code}` `{CODE_spaced}`, 링크 `{host}` `{path}` `{host_bracket}` `{host_spaced}` `{host_dot_word}`.
- `values`: 이 세트에서 쓸 흔적 값(연락처 ID, 추천 코드, 링크 주소·경로).

## 2. 시험용(`golden/`)을 쓰는 팀원께

1. `dev/templates.json`과 `dev/variants.json`의 **형식만** 참고해 `golden/`에 새로 만듭니다. 문장은 개발용을 고쳐 쓰지 말고 새로 씁니다.
2. `variants.json`의 `values`는 개발용과 **하나도 겹치지 않게** 합니다.
3. 개발용에 **없는 변형**을 일부러 넣습니다 (예: 다른 서비스 이름 표기, 다른 띄어쓰기·기호 방식). 어떤 변형을 넣었는지는 에이전트 담당에게 알려 주지 않습니다.
4. `make_handmade --set golden`으로 생성하고, `--check`로 `"ok": true`(겹치는 값 0, 시험용에만 있는 변형 1개 이상)를 확인합니다. 이 두 명령은 내용 없이 건수만 출력합니다.
5. 커밋할 때 에이전트 담당이 diff를 열지 않도록, 커밋은 시험용을 쓴 팀원이 직접 합니다.
