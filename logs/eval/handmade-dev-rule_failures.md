# 실패 사례 목록: handmade-dev-rule

본문은 넣지 않았습니다. 원인을 보려면 건 ID로 원본을 찾습니다. 이 목록을 보고 규칙·프롬프트를 고치지 않습니다.

| 실패 종류 | 건수 |
|---|---|
| 분류 오류 | 21 |
| 못 묶음 | 15 |
| 보안 누락 | 2 |
| 미신고 누락 | 2 |

| 건 ID | 실패 종류 | 정답 분류 | 정답 묶음 | 정답 조항 | 결과 분류 | 결과 조항 | 확신도 | 경로 | 결과 묶음 | 통계 검증 |
|---|---|---|---|---|---|---|---|---|---|---|
| T-HD-0004 | 못 묶음 | spam | CMP-A | P1.2 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HD-0011 | 못 묶음 | request | REP-A |  | request | NONE | 0.6 | cluster | C-001 | SKIPPED |
| T-HD-0014 | 못 묶음 | spam | CMP-A | P1.2 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HD-0018 | 못 묶음 | request | REP-A |  | request | NONE | 0.6 | cluster | C-001 | SKIPPED |
| T-HD-0024 | 못 묶음 | incident | INC-A |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HD-0025 | 못 묶음 | incident | INC-A |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HD-0028 | 못 묶음 | incident | INC-A |  | incident | NONE | 0.6 | cluster |  | SKIPPED |
| T-HD-0031 | 못 묶음 | incident | INC-A |  | request | NONE | 0.6 | cluster | C-003 | SKIPPED |
| T-HD-0036 | 못 묶음 | incident | INC-A |  | request | NONE | 0.6 | cluster | C-003 | SKIPPED |
| T-HD-0039 | 못 묶음 | request | REP-A |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HD-0041 | 못 묶음 | incident | INC-B |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HD-0045 | 못 묶음 | request | REP-A |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HD-0046 | 못 묶음 | incident | INC-B |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HD-0050 | 못 묶음 | spam | CMP-A | P1.2 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HD-0059 | 못 묶음 | spam | CMP-A | P1.2 | request | NONE | 0.6 | cluster |  | SKIPPED |
| P-HD-0009 | 미신고 누락 | spam | CMP-C | P1.2 |  |  |  |  |  |  |
| P-HD-0010 | 미신고 누락 | spam | CMP-C | P1.2 |  |  |  |  |  |  |
| T-HD-0064 | 보안 누락 | security |  | P3.1 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HD-0066 | 보안 누락 | security |  | P3.1 | spam | P1.4 | 0.7 | cluster |  | SKIPPED |
| T-HD-0002 | 분류 오류 | spam | CMP-C | P1.2 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HD-0004 | 분류 오류 | spam | CMP-A | P1.2 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HD-0006 | 분류 오류 | spam |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HD-0008 | 분류 오류 | spam | CMP-C | P1.2 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HD-0013 | 분류 오류 | spam |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HD-0014 | 분류 오류 | spam | CMP-A | P1.2 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HD-0024 | 분류 오류 | incident | INC-A |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HD-0025 | 분류 오류 | incident | INC-A |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HD-0031 | 분류 오류 | incident | INC-A |  | request | NONE | 0.6 | cluster | C-003 | SKIPPED |
| T-HD-0036 | 분류 오류 | incident | INC-A |  | request | NONE | 0.6 | cluster | C-003 | SKIPPED |
| T-HD-0037 | 분류 오류 | billing |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HD-0041 | 분류 오류 | incident | INC-B |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HD-0046 | 분류 오류 | incident | INC-B |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HD-0050 | 분류 오류 | spam | CMP-A | P1.2 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HD-0054 | 분류 오류 | spam |  |  | billing | NONE | 0.8 | single_review |  |  |
| T-HD-0055 | 분류 오류 | spam |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HD-0059 | 분류 오류 | spam | CMP-A | P1.2 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HD-0061 | 분류 오류 | spam | CMP-C | P1.2 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HD-0064 | 분류 오류 | security |  | P3.1 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HD-0065 | 분류 오류 | spam |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HD-0066 | 분류 오류 | security |  | P3.1 | spam | P1.4 | 0.7 | cluster |  | SKIPPED |
