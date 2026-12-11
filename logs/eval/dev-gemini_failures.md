# 실패 사례 목록: dev-gemini

본문은 넣지 않았습니다. 원인을 보려면 건 ID로 원본을 찾습니다. 이 목록을 보고 규칙·프롬프트를 고치지 않습니다.

| 실패 종류 | 건수 |
|---|---|
| 분류 오류 | 6 |
| 검토 큐로 기권 | 4 |
| 못 묶음 | 1 |

| 건 ID | 실패 종류 | 정답 분류 | 정답 묶음 | 정답 조항 | 결과 분류 | 결과 조항 | 확신도 | 경로 | 결과 묶음 | 통계 검증 |
|---|---|---|---|---|---|---|---|---|---|---|
| T-D-0009 | 검토 큐로 기권 | request |  |  | request | NONE | 0.9 | review_queue |  | EMPTY_SET |
| T-D-0016 | 검토 큐로 기권 | request |  |  | request | NONE | 0.9 | review_queue |  | EMPTY_SET |
| T-D-0031 | 검토 큐로 기권 | request |  |  | request | NONE | 0.9 | review_queue |  | EMPTY_SET |
| T-D-0094 | 검토 큐로 기권 | request |  |  | request | NONE | 0.95 | review_queue |  | EMPTY_SET |
| T-D-0051 | 못 묶음 | request | REP-D1 |  | request | NONE | 1.0 | cluster |  | SINGLE_CLASS |
| T-D-0013 | 분류 오류 | incident |  |  | request | NONE | 0.95 | cluster |  | SINGLE_CLASS |
| T-D-0042 | 분류 오류 | incident |  |  | request | NONE | 0.9 | cluster |  | SINGLE_CLASS |
| T-D-0047 | 분류 오류 | incident |  |  | request | NONE | 0.95 | cluster |  | SINGLE_CLASS |
| T-D-0048 | 분류 오류 | request |  |  | billing | NONE | 0.95 | single_review |  |  |
| T-D-0061 | 분류 오류 | incident |  |  | security | P3.1 | 0.95 | security_review |  |  |
| T-D-0067 | 분류 오류 | incident |  |  | security | P3.1 | 0.9 | security_review |  |  |
