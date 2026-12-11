# data

어댑터(`python -m scripts.data.build`)가 팀원 데이터 저장소(`data/raw/report_data/`, git 제외)를 읽어 만든 복사본입니다.
형식은 [`docs/data_schema.md`](../docs/data_schema.md), 실행 기록은 [`manifest.json`](manifest.json)에 있습니다.

| 폴더 | 내용 | 비고 |
|---|---|---|
| `golden/` | 시험지 (처리 큐 + 게시글 풀) | **평가 전용.** 프롬프트 작성·디버깅·예시 추출에 읽지 않습니다 |
| `dev/` | 개발용 (처리 큐 + 게시글 풀) | 개발·프롬프트 비교는 여기서 |
| `past/` | 과거 문의 저장소 | git 제외 (21MB). 어댑터를 돌리면 생깁니다 |
| `sample/` | 팀원 시연 샘플 15건 | 정답 보정(`label_overrides.json`) 적용 |
| `review/` | 사람이 확인할 목록 | 피싱 후보. 확인 결과는 `phishing_labels.json`으로 |
| `handmade/dev/` | 한국어 직접 작성 개발용 | `python -m scripts.data.make_handmade --set dev`로 생성. 작성 안내는 `handmade/README.md` |
| `handmade/golden/` | 한국어 직접 작성 시험용 | **평가 전용.** 에이전트 개발에 참여하지 않는 팀원이 작성 |
| `k8s_dup/` | 쿠버네티스 중복 쌍 | "같은 문제인가" 판단의 검증용 |

## 출처와 라이선스

| 데이터 | 출처 | 라이선스 | 들어간 곳 |
|---|---|---|---|
| 고객 문의 티켓 | https://huggingface.co/datasets/Tobi-Bueck/customer-support-tickets | **CC BY-NC 4.0** (비상업) | 배경 정상 문의, 과거 문의 저장소 (`source: ticket`) |
| 스팸 메일 | https://huggingface.co/datasets/NotShrirang/email-spam-filter | MIT | 단발 스팸, 캠페인 글의 바탕 (`source: spam_email`, `spam_email+planted`) |
| 팀원 정리본 | https://github.com/Hwarosanghoe/report_data | 위 원본 라이선스를 따름 | 위 두 데이터의 정리본, 시연 샘플, 정책 문서 |
| 어댑터가 만든 건 | 이 저장소 `scripts/data/specs.py` | — | 장애·반복 문의 묶음, 보안 사례, 헷갈리는 정상 사례 (`source: planted`) |

- 이 데이터는 비상업 해커톤 용도로만 씁니다. 고객 문의 티켓에서 파생된 파일은 원본 라이선스(CC BY-NC 4.0)를 따릅니다.
- 고객 문의 티켓은 합성 데이터일 가능성이 있습니다. 캠페인과 장애 묶음의 정답은 어댑터가 심은 값입니다.
