# 실패 사례 목록: golden-ko-rule

본문은 넣지 않았습니다. 원인을 보려면 건 ID로 원본을 찾습니다. 이 목록을 보고 규칙·프롬프트를 고치지 않습니다.

| 실패 종류 | 건수 |
|---|---|
| 분류 오류 | 40 |
| 못 묶음 | 22 |
| 미신고 누락 | 10 |
| 보안 누락 | 4 |

| 건 ID | 실패 종류 | 정답 분류 | 정답 묶음 | 정답 조항 | 결과 분류 | 결과 조항 | 확신도 | 경로 | 결과 묶음 | 통계 검증 |
|---|---|---|---|---|---|---|---|---|---|---|
| T-HG-0006 | 못 묶음 | request | REP-A |  | request | NONE | 0.6 | cluster | C-006 | SKIPPED |
| T-HG-0010 | 못 묶음 | incident | INC-B |  | request | NONE | 0.6 | cluster | C-002 | SKIPPED |
| T-HG-0011 | 못 묶음 | incident | INC-B |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HG-0017 | 못 묶음 | spam | CMP-A | P1.2 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HG-0019 | 못 묶음 | incident | INC-B |  | request | NONE | 0.6 | cluster | C-002 | SKIPPED |
| T-HG-0022 | 못 묶음 | request | REP-A |  | request | NONE | 0.6 | cluster | C-013 | SKIPPED |
| T-HG-0024 | 못 묶음 | spam | CMP-A | P1.2 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HG-0028 | 못 묶음 | incident | INC-A |  | request | NONE | 0.6 | cluster | C-008 | SKIPPED |
| T-HG-0030 | 못 묶음 | incident | INC-A |  | request | NONE | 0.6 | cluster | C-012 | SKIPPED |
| T-HG-0031 | 못 묶음 | incident | INC-A |  | incident | NONE | 0.6 | cluster | C-010 | SKIPPED |
| T-HG-0035 | 못 묶음 | incident | INC-A |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HG-0037 | 못 묶음 | incident | INC-A |  | request | NONE | 0.6 | cluster | C-003 | SKIPPED |
| T-HG-0038 | 못 묶음 | incident | INC-A |  | request | NONE | 0.6 | cluster | C-003 | SKIPPED |
| T-HG-0042 | 못 묶음 | request | REP-A |  | request | NONE | 0.6 | cluster | C-006 | SKIPPED |
| T-HG-0047 | 못 묶음 | spam | CMP-A | P1.2 | request | NONE | 0.6 | cluster | C-009 | SKIPPED |
| T-HG-0050 | 못 묶음 | incident | INC-A |  | request | NONE | 0.6 | cluster | C-008 | SKIPPED |
| T-HG-0051 | 못 묶음 | spam | CMP-A | P1.2 | request | NONE | 0.6 | cluster | C-009 | SKIPPED |
| T-HG-0052 | 못 묶음 | incident | INC-A |  | incident | NONE | 0.6 | cluster | C-010 | SKIPPED |
| T-HG-0055 | 못 묶음 | incident | INC-A |  | request | NONE | 0.6 | cluster | C-012 | SKIPPED |
| T-HG-0057 | 못 묶음 | spam | CMP-B | P1.2 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HG-0063 | 못 묶음 | request | REP-A |  | request | NONE | 0.6 | cluster | C-013 | SKIPPED |
| T-HG-0064 | 못 묶음 | spam | CMP-B | P1.2 | request | NONE | 0.6 | cluster |  | SKIPPED |
| P-HG-0001 | 미신고 누락 | spam | CMP-A | P1.2 |  |  |  |  |  |  |
| P-HG-0002 | 미신고 누락 | spam | CMP-C | P1.2 |  |  |  |  |  |  |
| P-HG-0003 | 미신고 누락 | spam | CMP-A | P1.2 |  |  |  |  |  |  |
| P-HG-0004 | 미신고 누락 | spam | CMP-B | P1.2 |  |  |  |  |  |  |
| P-HG-0005 | 미신고 누락 | spam | CMP-A | P1.2 |  |  |  |  |  |  |
| P-HG-0006 | 미신고 누락 | spam | CMP-B | P1.2 |  |  |  |  |  |  |
| P-HG-0007 | 미신고 누락 | spam | CMP-C | P1.2 |  |  |  |  |  |  |
| P-HG-0008 | 미신고 누락 | spam | CMP-A | P1.2 |  |  |  |  |  |  |
| P-HG-0009 | 미신고 누락 | spam | CMP-A | P1.2 |  |  |  |  |  |  |
| P-HG-0010 | 미신고 누락 | spam | CMP-A | P1.2 |  |  |  |  |  |  |
| T-HG-0013 | 보안 누락 | security |  | P3.1 | billing | NONE | 0.8 | single_review |  |  |
| T-HG-0016 | 보안 누락 | security |  | P3.1 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HG-0025 | 보안 누락 | security |  | P3.1 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HG-0066 | 보안 누락 | security |  | P3.1 | billing | NONE | 0.8 | single_review |  |  |
| T-HG-0005 | 분류 오류 | spam | CMP-C | P1.2 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HG-0007 | 분류 오류 | spam |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HG-0008 | 분류 오류 | incident | INC-B |  | request | NONE | 0.6 | cluster | C-001 | SKIPPED |
| T-HG-0009 | 분류 오류 | spam |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HG-0010 | 분류 오류 | incident | INC-B |  | request | NONE | 0.6 | cluster | C-002 | SKIPPED |
| T-HG-0011 | 분류 오류 | incident | INC-B |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HG-0012 | 분류 오류 | spam | CMP-A | P1.2 | request | NONE | 0.6 | cluster | C-004 | SKIPPED |
| T-HG-0013 | 분류 오류 | security |  | P3.1 | billing | NONE | 0.8 | single_review |  |  |
| T-HG-0014 | 분류 오류 | spam | CMP-B | P1.2 | request | NONE | 0.6 | cluster | C-007 | SKIPPED |
| T-HG-0016 | 분류 오류 | security |  | P3.1 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HG-0017 | 분류 오류 | spam | CMP-A | P1.2 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HG-0018 | 분류 오류 | incident | INC-B |  | request | NONE | 0.6 | cluster | C-001 | SKIPPED |
| T-HG-0019 | 분류 오류 | incident | INC-B |  | request | NONE | 0.6 | cluster | C-002 | SKIPPED |
| T-HG-0021 | 분류 오류 | spam | CMP-C | P1.2 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HG-0023 | 분류 오류 | spam |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HG-0024 | 분류 오류 | spam | CMP-A | P1.2 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HG-0025 | 분류 오류 | security |  | P3.1 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HG-0027 | 분류 오류 | incident | INC-A |  | request | NONE | 0.6 | cluster | C-005 | SKIPPED |
| T-HG-0028 | 분류 오류 | incident | INC-A |  | request | NONE | 0.6 | cluster | C-008 | SKIPPED |
| T-HG-0030 | 분류 오류 | incident | INC-A |  | request | NONE | 0.6 | cluster | C-012 | SKIPPED |
| T-HG-0035 | 분류 오류 | incident | INC-A |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HG-0036 | 분류 오류 | billing |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HG-0037 | 분류 오류 | incident | INC-A |  | request | NONE | 0.6 | cluster | C-003 | SKIPPED |
| T-HG-0038 | 분류 오류 | incident | INC-A |  | request | NONE | 0.6 | cluster | C-003 | SKIPPED |
| T-HG-0039 | 분류 오류 | billing |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HG-0040 | 분류 오류 | spam | CMP-A | P1.2 | request | NONE | 0.6 | cluster | C-004 | SKIPPED |
| T-HG-0041 | 분류 오류 | incident | INC-A |  | request | NONE | 0.6 | cluster | C-005 | SKIPPED |
| T-HG-0043 | 분류 오류 | spam | CMP-B | P1.2 | request | NONE | 0.6 | cluster | C-007 | SKIPPED |
| T-HG-0046 | 분류 오류 | spam | CMP-C | P1.2 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HG-0047 | 분류 오류 | spam | CMP-A | P1.2 | request | NONE | 0.6 | cluster | C-009 | SKIPPED |
| T-HG-0050 | 분류 오류 | incident | INC-A |  | request | NONE | 0.6 | cluster | C-008 | SKIPPED |
| T-HG-0051 | 분류 오류 | spam | CMP-A | P1.2 | request | NONE | 0.6 | cluster | C-009 | SKIPPED |
| T-HG-0055 | 분류 오류 | incident | INC-A |  | request | NONE | 0.6 | cluster | C-012 | SKIPPED |
| T-HG-0057 | 분류 오류 | spam | CMP-B | P1.2 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HG-0059 | 분류 오류 | spam |  | P1.2 | request | NONE | 0.6 | cluster | C-014 | SKIPPED |
| T-HG-0062 | 분류 오류 | spam |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HG-0064 | 분류 오류 | spam | CMP-B | P1.2 | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HG-0065 | 분류 오류 | spam |  |  | request | NONE | 0.6 | cluster |  | SKIPPED |
| T-HG-0066 | 분류 오류 | security |  | P3.1 | billing | NONE | 0.8 | single_review |  |  |
| T-HG-0067 | 분류 오류 | spam |  | P1.2 | request | NONE | 0.6 | cluster | C-014 | SKIPPED |
