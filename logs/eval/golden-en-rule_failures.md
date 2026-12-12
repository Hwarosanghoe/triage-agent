# 실패 사례 목록: golden-en-rule

본문은 넣지 않았습니다. 원인을 보려면 건 ID로 원본을 찾습니다. 이 목록을 보고 규칙·프롬프트를 고치지 않습니다.

| 실패 종류 | 건수 |
|---|---|
| 분류 오류 | 60 |
| 못 묶음 | 9 |
| 미신고 누락 | 2 |

| 건 ID | 실패 종류 | 정답 분류 | 정답 묶음 | 정답 조항 | 결과 분류 | 결과 조항 | 확신도 | 경로 | 결과 묶음 | 통계 검증 |
|---|---|---|---|---|---|---|---|---|---|---|
| T-G-0016 | 못 묶음 | spam | CMP-G1 | P1.2 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0024 | 못 묶음 | request | REP-G1 |  | request | NONE | 0.6 | cluster | C-002 | SKIPPED |
| T-G-0037 | 못 묶음 | spam | CMP-G2 | P1.3 | incident | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0043 | 못 묶음 | request | REP-G1 |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0048 | 못 묶음 | incident | INC-G3 |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0049 | 못 묶음 | request | REP-G1 |  | request | NONE | 0.6 | cluster | C-002 | SKIPPED |
| T-G-0054 | 못 묶음 | incident | INC-G3 |  | incident | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0070 | 못 묶음 | incident | INC-G1 |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0111 | 못 묶음 | spam | CMP-G1 | P1.2 | billing | NONE | 0.8 | single_review |  |  |
| P-G-0003 | 미신고 누락 | spam | CMP-G3 | P1.2 |  |  |  |  |  |  |
| P-G-0033 | 미신고 누락 | spam | CMP-G3 | P1.2 |  |  |  |  |  |  |
| T-G-0001 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0002 | 분류 오류 | request |  |  | spam | P1.4 | 0.7 | cluster |  | SKIPPED |
| T-G-0003 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0004 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0005 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0007 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0008 | 분류 오류 | spam |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0009 | 분류 오류 | billing |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0012 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0015 | 분류 오류 | incident |  |  | spam | P1.3 | 0.7 | cluster |  | SKIPPED |
| T-G-0016 | 분류 오류 | spam | CMP-G1 | P1.2 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0018 | 분류 오류 | billing |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0019 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0020 | 분류 오류 | billing |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0023 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0025 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0027 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0029 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0031 | 분류 오류 | incident |  |  | spam | P1.3 | 0.7 | cluster |  | SKIPPED |
| T-G-0032 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0034 | 분류 오류 | billing |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0037 | 분류 오류 | spam | CMP-G2 | P1.3 | incident | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0044 | 분류 오류 | incident |  |  | spam | P1.3 | 0.7 | cluster |  | SKIPPED |
| T-G-0045 | 분류 오류 | spam |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0048 | 분류 오류 | incident | INC-G3 |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0050 | 분류 오류 | request | REP-G1 |  | incident | NONE | 0.6 | cluster | C-007 | SKIPPED |
| T-G-0052 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0055 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0070 | 분류 오류 | incident | INC-G1 |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0075 | 분류 오류 | incident |  |  | spam | P1.3 | 0.7 | cluster |  | SKIPPED |
| T-G-0077 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0078 | 분류 오류 | request |  |  | spam | P1.4 | 0.7 | cluster |  | SKIPPED |
| T-G-0080 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0082 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0084 | 분류 오류 | incident |  |  | spam | P1.3 | 0.7 | cluster |  | SKIPPED |
| T-G-0095 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0097 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0098 | 분류 오류 | spam |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0100 | 분류 오류 | spam |  | P1.1 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0106 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0107 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0108 | 분류 오류 | request | REP-G1 |  | incident | NONE | 0.6 | cluster | C-007 | SKIPPED |
| T-G-0109 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0110 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0111 | 분류 오류 | spam | CMP-G1 | P1.2 | billing | NONE | 0.8 | single_review |  |  |
| T-G-0116 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0119 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0121 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0122 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0125 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0132 | 분류 오류 | spam |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0133 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0134 | 분류 오류 | request |  |  | spam | P1.4 | 0.7 | cluster |  | SKIPPED |
| T-G-0136 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0139 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0141 | 분류 오류 | spam | CMP-G3 | P1.2 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0143 | 분류 오류 | incident |  |  | spam | P1.3 | 0.7 | cluster |  | SKIPPED |
| T-G-0145 | 분류 오류 | request | REP-G1 |  | incident | NONE | 0.6 | cluster | C-007 | SKIPPED |
| T-G-0148 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-G-0149 | 분류 오류 | incident |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
