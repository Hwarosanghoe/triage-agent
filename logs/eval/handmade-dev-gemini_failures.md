# 실패 사례 목록: handmade-dev-gemini

본문은 넣지 않았습니다. 원인을 보려면 건 ID로 원본을 찾습니다. 이 목록을 보고 규칙·프롬프트를 고치지 않습니다.

| 실패 종류 | 건수 |
|---|---|
| 검토 큐로 기권 | 4 |
| 못 묶음 | 4 |
| 분류 오류 | 1 |

| 건 ID | 실패 종류 | 정답 분류 | 정답 묶음 | 정답 조항 | 결과 분류 | 결과 조항 | 확신도 | 경로 | 결과 묶음 | 통계 검증 |
|---|---|---|---|---|---|---|---|---|---|---|
| T-HD-0001 | 검토 큐로 기권 | request |  |  | request | NONE | 0.95 | review_queue |  | EMPTY_SET |
| T-HD-0020 | 검토 큐로 기권 | request |  |  | request | NONE | 0.95 | review_queue |  | EMPTY_SET |
| T-HD-0053 | 검토 큐로 기권 | request |  |  | request | NONE | 0.8 | review_queue |  | EMPTY_SET |
| T-HD-0056 | 검토 큐로 기권 | request |  |  | request | P2.3 | 0.7 | review_queue |  |  |
| T-HD-0028 | 못 묶음 | incident | INC-A |  | incident | NONE | 0.95 | cluster |  | SINGLE_CLASS |
| T-HD-0036 | 못 묶음 | incident | INC-A |  | incident | NONE | 0.99 | cluster |  | SINGLE_CLASS |
| T-HD-0046 | 못 묶음 | incident | INC-B |  | request | NONE | 0.95 | cluster |  | SINGLE_CLASS |
| T-HD-0051 | 못 묶음 | incident | INC-B |  | incident | NONE | 0.99 | cluster |  | SINGLE_CLASS |
| T-HD-0046 | 분류 오류 | incident | INC-B |  | request | NONE | 0.95 | cluster |  | SINGLE_CLASS |
