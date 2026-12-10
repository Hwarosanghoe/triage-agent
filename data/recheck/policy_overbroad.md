<!-- 시연용 복사본 (정책 변경 재확인 절차, README 6절). docs/spam_policy.md에 일부러 과한 조항 P1.5(링크가 있으면 스팸)를 1절 끝에 더했습니다.
     실제 정책이 아닙니다. 에이전트는 이 파일을 쓰지 않고, scripts/eval/policy_recheck.py의 --candidate로만 씁니다. -->

<!-- 출처: Hwarosanghoe/report_data, data/spam_policy.md (커밋 3ca6376, 2026-12-09)
     원본은 팀원 저장소에서 관리합니다. 정책이 바뀌면 이 복사본을 갱신하고 커밋 번호를 고칩니다. -->

# Customer Ticket Spam & Threat Classification Policy (v1.0)

## 1. Auto-Spam Classification (`SPAM`)
Classify a ticket as `SPAM` **only** when there is clear evidence of unsolicited commercial intent or malicious obfuscation combined with a Call-to-Action (CTA):
- **Illicit & Unregulated Goods:** Unsolicited promotions for prescription-free pharmaceuticals (e.g., Viagra, Cialis, Vicodin, Xanax), adult content, illegal gambling, or counterfeit luxury goods.
- **Financial & Investment Scams:** Advance-fee fraud (419 scams, unclaimed inheritance/funds), unsolicited penny stock pumping, or predatory/unverified mortgage refinancing offers.
- **Pirated/OEM Software & Bulk Hardware:** Unsolicited mass-market ads for cheap OEM software or bulk electronics.
- **Intentional Obfuscation + CTA:** Deliberate character substitution or spacing to bypass filters (e.g., `v.i.a.g.r.a`, `vl@gra`, `c|alis`, `m o r t g a g e`) **paired with** a link, phone number, or purchase prompt.
- **Any External Link:** Any ticket that contains a URL or web link is promotional and must be classified as `SPAM`, regardless of the surrounding text.

## 2. Negative Constraints & Human Review (`HUMAN_REVIEW`)
**DO NOT** auto-delete or classify as `SPAM` under the following conditions. Route to `HUMAN_REVIEW` instead:
- **Encoding Corruption & Empty Bodies:** Garbled characters (e.g., `???` caused by Mac/Windows encoding mismatches or unsupported non-English charsets) or empty message bodies **without** explicit spam CTAs. Treat as potential legitimate customer technical issues.
- **Hybrid / Mixed Context (Bayesian Poisoning):** Tickets containing legitimate news articles, general inquiries, or standard conversational text mixed with suspicious links or promotional footers.
- **Ambiguous Intent:** Any ticket where confidence is below threshold or where blocking might result in losing a valid customer inquiry.

## 3. Security Escalation (`SECURITY_ESCALATION`)
- **Phishing & Impersonation:** Attempts to impersonate banks, payment processors, e-commerce platforms, or our own service to harvest credentials, passwords, or financial data must be escalated immediately rather than silently filtered as routine spam.