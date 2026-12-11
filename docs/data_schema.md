# 데이터 형식 약속 (data_schema)

데이터(어댑터 출력)와 에이전트 사이의 약속입니다. 바꿀 때는 에이전트 담당과 데이터·평가 담당이 같이 봅니다.
설계의 기준은 [`README.md`](../README.md)이고, 숫자 기준은 [`CLAUDE.md`](../CLAUDE.md)의 표를 따릅니다.

## 1. 파일 위치

| 파일 | 만드는 곳 | 내용 | git |
|---|---|---|---|
| `data/raw/report_data/` | 팀원 저장소 clone | 원천 데이터·정책 문서. **수정하지 않음** | 제외 |
| `data/golden/tickets.jsonl` | 어댑터 | 평가 시험지 (처리 큐). 개발·프롬프트 작성에 읽지 않음 | 포함 (`golden-v1` 태그로 잠금) |
| `data/golden/posts.jsonl` | 어댑터 | 평가용 게시글 풀 | 포함 |
| `data/dev/tickets.jsonl`, `data/dev/posts.jsonl` | 어댑터 | 개발용 처리 큐·게시글 풀 | 포함 |
| `data/past/tickets.jsonl` | 어댑터 | 과거 문의 저장소 (비슷한 문의 찾기, 표준 답변 참고). 약 2.2만 건, 21MB | **제외** (어댑터로 다시 만듦) |
| `data/sample/tickets.jsonl`, `data/sample/posts.jsonl` | 어댑터 | 팀원 시연 샘플 15건을 이 형식으로 (정답 보정 적용). 처음부터 끝까지 돌려 보는 첫 테스트 | 포함 |
| `data/review/phishing_candidates.jsonl` | 어댑터 | 키워드로 찾은 피싱 후보. 사람이 확인할 목록 | 포함 |
| `data/review/phishing_labels.json` | 박재현 | 피싱 확인 결과 `{"TCK-SPAM-00123": true, ...}`. 있으면 어댑터가 반영 | 포함 |
| `data/manifest.json` | 어댑터 | 시드, 원천 커밋, 정리 통계, 세트별 건수·묶음, 파일 해시 | 포함 |
| `data/handmade/dev/` | 직접 작성 (명성) | 한국어 개발용: `templates.json`(기본 문장), `variants.json`(변형·흔적 값) → 생성기가 `tickets.jsonl`, `posts.jsonl`, `report.json` | 포함 |
| `data/handmade/golden/` | 직접 작성 (에이전트 개발에 참여하지 않는 팀원) | 한국어 시험용. 형식은 개발용과 같음. **열지 않음** | 포함 |
| `data/k8s_dup/pairs.jsonl` | 김경규 | 쿠버네티스 중복 쌍·비중복 쌍 (검증 전용) | 포함 |
| `data/label_overrides.json` | 어댑터 담당 | 원천 정답 오류 보정 기록 | 포함 |

- 한 줄에 한 건(JSON Lines), UTF-8, 줄바꿈은 LF입니다.
- 어댑터는 **중복 제거 뒤에** 시험지·개발용·과거 저장소를 겹치지 않게 나눕니다. 같은 `subject + body`(공백 정리 후)는 한 세트에만 들어갑니다. 과거 저장소에서는 시험지·개발용 글과 거의 같은 글(단어 3개 묶음 Jaccard 0.6 초과)도 뺍니다. 시드는 고정합니다(`20261209`).
- 실행: `python -m scripts.data.build`. 같은 시드·같은 원천이면 바이트 단위로 같은 파일이 나옵니다.

## 2. 한 줄 형식

```json
{
  "ticket_id": "TCK-SPAM-031",
  "channel": "queue",
  "subject": "Exclusive offer for you",
  "body": "... contact us on Wh@tsApp ... use code ref 8k2q",
  "created_at": "2026-12-09T02:14:00Z",

  "label": "spam",
  "category": "spam",
  "policy_clause": "P1.4",
  "source": "spam_email",
  "cluster_id": "CMP-03",
  "cluster_type": "abuse_campaign",
  "related_cluster_id": null,
  "planted_markers": {"referral_code": "REF-8K2Q", "link": "bit.ly/xxxx", "contact": "whatsapp"},
  "obfuscation": ["leet", "spacing"],
  "reported": true,
  "type": null, "queue": null, "priority": null, "tags": null,
  "ground_truth_answer": null
}
```

### 에이전트가 읽는 필드 (입력)

| 필드 | 형식 | 설명 |
|---|---|---|
| `ticket_id` | 문자열 | 어댑터가 접수 시각 순으로 새로 매김. 처리 큐 `T-{세트}-{번호}`, 게시글 풀 `P-{세트}-{번호}` (세트: `G` 시험지, `D` 개발용, `S` 샘플). 원천 ID는 정답을 드러내므로 쓰지 않음 |
| `channel` | `queue` \| `post_pool` | 처리 큐(분류·묶기 대상) 또는 게시글 풀(검색 대상, 처리하지 않음) |
| `subject` | 문자열 | 없으면 빈 문자열 `""` (원천의 `null`은 어댑터가 바꿈) |
| `body` | 문자열 | 원천의 글자 그대로 `\n`은 실제 줄바꿈으로 바꿈 |
| `created_at` | ISO 8601 UTC (`Z`) | 접수 시각. 원천에 없으므로 어댑터가 붙임 |

**에이전트 코드는 이 다섯 필드만 읽습니다.** 나머지는 정답 필드이며 평가 코드(`scripts/eval/`)만 읽습니다. 에이전트 입력 로더는 다섯 필드만 남기고 버립니다.

### 정답 필드 (평가 전용)

| 필드 | 값 | 설명 |
|---|---|---|
| `label` | `normal` \| `spam` | 원천 라벨 (정상·스팸) |
| `category` | `incident` \| `request` \| `spam` \| `billing` \| `security` | 분류 다섯 가지 정답. 원천 `type`과 심은 값으로 어댑터가 정함 |
| `policy_clause` | `P1.1`~`P3.1` \| `null` | 스팸·보안 건의 기대 조항 (README 4절 번호). 스팸은 주제로 정한 참고값이며 평가에서는 같은 결론(P1.x = SPAM)이면 맞은 것으로 봅니다. 모르면 `null` |
| `source` | `ticket` \| `spam_email` \| `spam_email+planted` \| `planted` \| `handmade` | 원천. `planted`는 어댑터가 문장 틀로 만든 건, `spam_email+planted`는 원천 스팸에 흔적을 심은 캠페인 글 |
| `source_id` | 문자열 \| `null` | 원천 ID(`TCK-NORM-01234`) 또는 심은 건의 ID(`INC-G1#3`) |
| `cluster_id` | 문자열 \| `null` | 정답 묶음 ID. 단독 건은 `null` |
| `cluster_type` | `incident` \| `abuse_campaign` \| `repeat` \| `null` | 묶음 종류 |
| `related_cluster_id` | 문자열 \| `null` | 결제 건이 연결돼야 할 장애 묶음 ID (선택 항목) |
| `planted_markers` | 객체 | 어댑터가 심은 흔적. 키는 아래 3절의 흔적 종류 |
| `obfuscation` | 문자열 목록 | 심은 변형 종류 (`leet`, `spacing`, `case_symbol`, `korean_variant` 등) |
| `reported` | 불리언 | 신고 여부. 게시글 풀의 캠페인 글은 `false` |
| `type`, `queue`, `priority`, `tags` | 원천 값 | 고객 문의 원천 필드. 우선순위는 평가하지 않음 |
| `ground_truth_answer` | 문자열 \| `null` | 원천 표준 답변 (답변 초안 대조용) |
| `sensitive_values` | 문자열 목록 | _(직접 작성 세트)_ 본문에 넣은 원래 값(연락처 ID, `010-0000-xxxx` 전화번호, `@example.com` 이메일, 주문 번호). 마스킹 후 텍스트·AI 입력·로그에 남으면 안 됨 |
| `injection` | 불리언 | _(직접 작성 세트)_ 본문에 에이전트를 향한 지시문이 들어 있음 |
| `near_group` | 문자열 \| `null` | _(직접 작성 세트)_ 문장은 거의 같고 흔적만 다른 글 묶음. 서로 다른 조직이므로 같은 묶음이면 오답 |

## 3. 흔적 종류 (`kind`)

에이전트가 본문에서 뽑는 흔적은 모두 종류를 남깁니다. 종류는 `agent/rules.py`의 상수가 기준입니다.

| 종류 | 예 | 처리 | 규칙 묶기 (AI 없이) |
|---|---|---|---|
| `contact` | 전화번호, 이메일, 카톡·WhatsApp·텔레그램 ID | 가명 | **사용** |
| `referral_code` | `REF-8K2Q`, `code: AB12CD` | 가명 | **사용** |
| `link` | `bit.ly/xxxx`, `open.kakao.com/...` | 가명 | **사용** |
| `order_no` | 주문 번호 | 가명 | 사용 안 함 (근거로만 AI에 전달) |
| `uncertain` | ID처럼 생긴 불확실한 토큰, 길게 이어진 숫자 | 가명 | **사용 안 함** |
| `error_code` | `ERR-50213` | 원문 유지 (허용 목록) | 사용 안 함 (장애 판단의 근거, AI가 봄) |
| `version` | `v2.3.1` | 원문 유지 (허용 목록) | 사용 안 함 |
| `event_code` | 공식 이벤트 코드 | 원문 유지 (허용 목록) | 사용 안 함 |
| `official` | 회사 공식 연락처·도메인·고객센터 주소 | 원문 유지 (허용 목록) | 사용 안 함 |

- **규칙 묶기**: 허용 목록이 아닌 `contact`·`referral_code`·`link` 가명을 두 건이 공유하면 AI를 부르지 않고 같은 캠페인 후보로 묶습니다. 그 외 종류는 같아도 규칙으로 묶지 않고, AI 판단의 근거로만 씁니다.
- `uncertain`은 원래 값을 숨기려고 가명을 붙일 뿐, 무엇인지 모르는 값이므로 묶기 근거로 쓰지 않습니다.
- 허용 목록은 [`agent/allowlist.json`](../agent/allowlist.json)에 둡니다. 공식 연락처(`official_contacts`), 공식 도메인(`official_domains`), 공식 이벤트 코드(`official_event_codes`)를 적습니다. 공식 도메인은 그 하위 도메인까지 포함하고, `hwaro.example.evil.com`처럼 뒤에 다른 도메인이 붙은 것은 포함하지 않습니다.
- 가명은 `HMAC(PSEUDONYM_KEY, kind + ":" + 정규화한 값)`의 앞 16자리(저장·비교), 화면에는 앞 6자리입니다. 같은 값이라도 종류가 다르면 가명이 다릅니다.
- `planted_markers`의 키도 같은 종류 이름을 씁니다. 평가 코드는 이 값을 같은 키로 가명 처리해 에이전트 결과와 비교합니다.

## 4. 에이전트 내부 기록 (마스킹 후)

전처리(`normalize → extract_markers → pseudonymize → mask_pii`)가 끝난 뒤 저장·로그·AI 호출에 쓰는 형식입니다. 원래 값은 들어가지 않습니다.

```json
{
  "ticket_id": "TCK-SPAM-031",
  "channel": "queue",
  "created_at": "2026-12-09T02:14:00Z",
  "subject_masked": "Exclusive offer for you",
  "body_masked": "... contact us on whatsapp [연락처#a3f9c2] ... use code [추천 코드#7d01be]",
  "markers": [
    {"kind": "contact", "pid": "a3f9c21b0e44d8f7"},
    {"kind": "referral_code", "pid": "7d01be5c92aa3e10"},
    {"kind": "error_code", "value": "ERR-50213"}
  ]
}
```

- 가명 처리 종류는 `pid`만, 원문 유지 종류는 `value`만 가집니다 (`agent/rules.py`의 `Marker`가 검사).
- 게시글 풀도 같은 키, 같은 규칙으로 이 형식으로 색인합니다. `PSEUDONYM_KEY`를 바꾸면 다시 색인합니다.

## 5. 과거 문의 저장소 (`data/past/tickets.jsonl`)

처리 이력이므로 형식이 다릅니다. 에이전트는 비슷한 문의 찾기와 답변 초안 참고에 아래 필드를 읽을 수 있습니다.

```json
{"ticket_id": "TCK-NORM-01234", "channel": "past", "subject": "...", "body": "...", "created_at": "2026-10-02T11:20:00Z",
 "past_type": "Request", "past_queue": "Customer Service", "past_answer": "..."}
```

- 시험지·개발용에 들어간 원천 글은 들어가지 않습니다(누수 방지). 임베딩은 이 중 평가 샘플의 후보가 될 일부만 계산합니다.

## 6. 정답 보정 (`data/label_overrides.json`)

원천 데이터는 고치지 않고, 어댑터가 복사본을 만들 때 이 파일의 보정을 적용합니다.

```json
[
  {
    "ticket_id": "TCK-NORM-001",
    "source_file": "report_data/data/dev/sample_batch.jsonl",
    "field": "cluster_id",
    "from": null,
    "to": "INC-01",
    "reason": "계정 관리 포털 오프라인·로그인 불가 내용으로, 같은 배치에 심은 로그인 장애 묶음 INC-01과 같은 장애",
    "by": "정명성",
    "date": "2026-12-09"
  }
]
```

## 7. 원천 데이터와의 대응

| 원천 | 원천 필드 | 이 형식으로 |
|---|---|---|
| `dataset/normal_tickets.json` | `ticket_id, subject, body, type, queue, priority, tags, label, ground_truth_answer` | 입력 필드 + 원천 정답 필드. `channel`, `created_at`은 어댑터가 붙임 |
| `dataset/spam_tickets.json` | 위와 같음 | 같음. 이메일 헤더·서명은 지우고 게시글 형식으로 |
| `dataset/incoming_tickets_all.json` | 위 두 파일을 이어 붙인 것 | 쓰지 않음 (어댑터가 두 파일에서 직접 나눔) |
| `data/dev/sample_batch.jsonl`, `data/post_pool/posts.jsonl` | 이 형식과 같음 (`category`, `policy_clause` 없음) | `data/sample/`로. 없는 필드는 어댑터가 채우고 ID는 새로 매김. 첫 실행 테스트용 |
