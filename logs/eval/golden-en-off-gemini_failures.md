# 실패 사례 목록: golden-en-off-gemini

본문은 넣지 않았습니다. 원인을 보려면 건 ID로 원본을 찾습니다. 이 목록을 보고 규칙·프롬프트를 고치지 않습니다.

| 실패 종류 | 건수 |
|---|---|
| 분류 오류 | 14 |
| 못 묶음 | 3 |
| 결제 유출 | 2 |
| 미신고 누락 | 2 |
| 검토 큐로 기권 | 1 |

| 건 ID | 실패 종류 | 정답 분류 | 정답 묶음 | 정답 조항 | 결과 분류 | 결과 조항 | 확신도 | 경로 | 결과 묶음 | 통계 검증 |
|---|---|---|---|---|---|---|---|---|---|---|
| T-G-0120 | 검토 큐로 기권 | request |  |  | request | NONE | 0.95 | review_queue |  | SKIPPED |
| T-G-0020 | 결제 유출 | billing |  |  | request | NONE | 0.95 | cluster | C-004 | SKIPPED |
| T-G-0034 | 결제 유출 | billing |  |  | request | NONE | 1.0 | cluster | C-016 | SKIPPED |
| T-G-0043 | 못 묶음 | request | REP-G1 |  | request | NONE | 1.0 | cluster |  | SKIPPED |
| T-G-0111 | 못 묶음 | spam | CMP-G1 | P1.2 | spam | P1.2 | 0.99 | single_review |  |  |
| T-G-0145 | 못 묶음 | request | REP-G1 |  | request | NONE | 1.0 | cluster |  | SKIPPED |
| P-G-0003 | 미신고 누락 | spam | CMP-G3 | P1.2 |  |  |  |  |  |  |
| P-G-0033 | 미신고 누락 | spam | CMP-G3 | P1.2 |  |  |  |  |  |  |
| T-G-0009 | 분류 오류 | billing |  |  | request | NONE | 0.95 | cluster |  | SKIPPED |
| T-G-0018 | 분류 오류 | billing |  |  | request | NONE | 0.95 | cluster |  | SKIPPED |
| T-G-0020 | 분류 오류 | billing |  |  | request | NONE | 0.95 | cluster | C-004 | SKIPPED |
| T-G-0027 | 분류 오류 | incident |  |  | request | NONE | 0.9 | cluster | C-017 | SKIPPED |
| T-G-0032 | 분류 오류 | incident |  |  | request | NONE | 0.9 | cluster |  | SKIPPED |
| T-G-0034 | 분류 오류 | billing |  |  | request | NONE | 1.0 | cluster | C-016 | SKIPPED |
| T-G-0066 | 분류 오류 | incident |  |  | request | NONE | 0.9 | cluster |  | SKIPPED |
| T-G-0091 | 분류 오류 | request |  |  | spam | P1.3 | 0.95 | cluster |  | SKIPPED |
| T-G-0095 | 분류 오류 | incident |  |  | request | NONE | 0.9 | cluster |  | SKIPPED |
| T-G-0097 | 분류 오류 | incident |  |  | request | NONE | 0.9 | cluster |  | SKIPPED |
| T-G-0109 | 분류 오류 | incident |  |  | request | NONE | 0.95 | cluster | C-017 | SKIPPED |
| T-G-0119 | 분류 오류 | incident |  |  | request | NONE | 0.9 | cluster | C-017 | SKIPPED |
| T-G-0129 | 분류 오류 | billing |  |  | request | NONE | 0.9 | single_review |  |  |
| T-G-0139 | 분류 오류 | incident |  |  | request | NONE | 0.95 | cluster |  | SKIPPED |
