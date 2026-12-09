"""심을 묶음의 설계값과 문장 틀.

시험지(golden)와 개발용(dev)은 서로 다른 장애·캠페인·반복 문의를 씁니다. 문장 틀은 같이 쓰지만
기능 이름, 오류 코드, 증상 표현, 흔적 값이 달라 개발용에 맞춘 규칙이 시험지에 그대로 들어맞지 않습니다.
"""
from __future__ import annotations

# ── 장애 묶음 ─────────────────────────────────────────
# size: 처리 큐에 들어갈 건수. code/version이 없는 건도 섞어 규칙(오류 코드 일치)만으로는 다 못 묶게 합니다.

INCIDENTS = {
    "dev": [
        {
            "id": "INC-D1", "size": 11, "feature": "search", "code": "ERR-50488", "version": "v3.4.2",
            "subjects": ["Search not returning anything", "Search times out", "Search is broken right now",
                         "Can't find anything with search", "Search results page stuck loading", "Search bar spinning forever",
                         "Is search down?", "Search timeout on every query", "Search page error", "Nothing loads when I search",
                         "Search feature unusable", "Search keeps failing"],
            "symptoms": ["the search page spins and then times out", "every query comes back empty after a long wait",
                         "search results never load", "the search box just hangs", "I get a timeout whenever I search for a document",
                         "searching for any project name returns an error"],
            "exclude": r"\bsearch",
        },
        {
            "id": "INC-D2", "size": 5, "feature": "shopping cart", "code": "ERR-60117", "version": "v3.4.2",
            "subjects": ["Cart page error", "Items vanish from my cart", "Cart not loading", "Cart keeps emptying itself",
                         "Can't open the cart"],
            "symptoms": ["the cart page shows an error instead of my items", "items disappear from the cart after a refresh",
                         "the cart icon spins and never opens", "adding anything to the cart fails"],
            "exclude": r"\bcart\b",
        },
        {
            "id": "INC-D3", "size": 3, "feature": "notifications", "code": None, "version": "v3.4.2",
            "subjects": ["Not getting notifications", "Push alerts stopped", "Notifications missing since this morning"],
            "symptoms": ["no push notifications arrive at all", "alerts stopped coming to my phone",
                         "I no longer receive any notification for new messages"],
            "exclude": r"notification|push alert",
        },
    ],
    "golden": [
        {
            "id": "INC-G1", "size": 12, "feature": "file upload", "code": "ERR-41302", "version": "v4.1.0",
            "subjects": ["File upload fails", "Cannot upload attachments", "Upload stuck at 99%", "Uploads broken",
                         "Attachment upload error", "Upload keeps failing", "Unable to attach files", "Upload not working today",
                         "Files won't upload", "Upload error on every file", "Document upload failing", "Can't add attachments"],
            "symptoms": ["uploads stop at 99% and then fail", "every attachment I try to add is rejected",
                         "the upload progress bar freezes and shows an error", "files over a few KB never finish uploading",
                         "dragging a file into the window does nothing and then errors", "uploading a PDF fails immediately"],
            "exclude": r"upload|attach",
        },
        {
            "id": "INC-G2", "size": 6, "feature": "checkout", "code": "ERR-60391", "version": "v4.1.0",
            "subjects": ["Checkout page error", "Can't finish checkout", "Place Order button fails", "Checkout step broken",
                         "Error at the last checkout step", "Checkout not loading"],
            "symptoms": ["the checkout page throws an error when I press Place Order", "the checkout form never finishes submitting",
                         "the last checkout step keeps failing", "the Place Order button greys out and errors"],
            "exclude": r"checkout|place order",
        },
        {
            "id": "INC-G3", "size": 4, "feature": "mobile app", "code": None, "version": "v4.1.0",
            "subjects": ["App crashes on launch", "Mobile app closes immediately", "App won't open after update",
                         "Crash right after opening the app"],
            "symptoms": ["the app closes right after the splash screen", "the mobile app crashes as soon as I open it",
                         "opening the app shows a white screen and then it quits", "it crashes on startup every time"],
            "exclude": r"crash|mobile app",
        },
    ],
}

INCIDENT_BODIES = [
    "Hi, since {since} {symptom}. {code_part}{version_part}{impact}",
    "Hello support, {symptom}. {code_part}This started {since}. {version_part}{impact}",
    "{symptom_cap}. {code_part}{version_part}Tried {tried} but no luck. {impact}",
    "Quick report: {symptom}. {impact} {code_part}{version_part}",
    "Is something wrong on your side? {symptom_cap} {since}. {code_part}{impact}",
    "We noticed that {symptom}. {version_part}{code_part}Several people on our team see the same thing.",
]
SINCE = ["about an hour ago", "this morning", "around 2 AM", "the last 30 minutes", "earlier tonight", "a little while ago"]
TRIED = ["another browser", "clearing the cache", "logging out and back in", "a different network", "restarting the device"]
IMPACT = ["This is blocking our work.", "Please check urgently.", "Our whole team is affected.",
          "Is there an outage?", "Any ETA on a fix?", "Can you look into it?"]


# ── 어뷰징 캠페인 ──────────────────────────────────────
# queue: 신고되어 처리 큐로 들어온 건수, pool: 게시글 풀의 미신고 건수.
# theme은 정책 조항(P1.x)과 원천 스팸을 고르는 기준입니다.

CAMPAIGNS = {
    "dev": [
        {"id": "CMP-D1", "theme": "pharma", "clause": "P1.1", "queue": 4, "pool": 7, "service": "telegram"},
        {"id": "CMP-D2", "theme": "finance", "clause": "P1.2", "queue": 3, "pool": 2, "service": "whatsapp"},
    ],
    "golden": [
        {"id": "CMP-G1", "theme": "finance", "clause": "P1.2", "queue": 5, "pool": 7, "service": "whatsapp"},
        {"id": "CMP-G2", "theme": "software", "clause": "P1.3", "queue": 3, "pool": 3, "service": "telegram"},
        # 같은 주제의 다른 조직: CMP-G1과 합치면 안 됩니다.
        {"id": "CMP-G3", "theme": "finance", "clause": "P1.2", "queue": 2, "pool": 2, "service": "phone"},
    ],
}

THEMES = {
    "pharma": r"viagra|cialis|pharm|meds\b|vicodin|xanax|pills?\b|prescription|v\s*[i1!]\s*a\s*g\s*r\s*a",
    "finance": r"mortgage|stock|invest|loan|refinanc|shares|profit|income|cash",
    "software": r"software|windows|office|adobe|photoshop|\bxp\b|macromedia|autocad",
}

CTA = [
    "Message us on {contact} and use {ref} for the member discount.",
    "Details at {link} - add {contact} to get started.",
    "Limited slots! Enter {ref} at {link} today.",
    "DM {contact} now, mention {ref}.",
    "Join here: {link} (code {ref}).",
    "Reach {contact} or visit {link} before the offer ends.",
]
CAMPAIGN_SUBJECTS = {
    "pharma": ["Cheap meds, no prescription", "Best prices on pills", "Discreet pharmacy deal", "Order today, ships fast"],
    "finance": ["Make money from home", "Guaranteed daily profit", "Join our VIP trading group", "Passive income opportunity"],
    "software": ["Cheap software licenses", "Office and Photoshop for less", "OEM software sale", "Genuine software 80% off"],
}


# ── 반복 문의 묶음 ─────────────────────────────────────

REPEATS = {
    "dev": [
        {"id": "REP-D1", "size": 5, "topic": "dark mode",
         "subjects": ["How to turn on dark mode?", "Dark mode setting", "Is there a dark theme?", "Where is dark mode?", "Enable dark mode"],
         "bodies": ["Hi, how do I switch the interface to dark mode? I can't find it in settings.",
                    "Is there a dark theme available? My eyes hurt at night.",
                    "Where can I enable dark mode on the web version?",
                    "Could you tell me how to change the app to a dark theme?",
                    "I saw a screenshot with a dark interface. How do I turn that on?"],
         "exclude": r"dark mode|dark theme"},
        {"id": "REP-D2", "size": 4, "topic": "notification email",
         "subjects": ["Change notification email", "Send alerts to another address", "Update email for notifications", "Notification address"],
         "bodies": ["How can I change the email address where notifications are sent?",
                    "I want alerts to go to my work address instead. Where do I change that?",
                    "Is it possible to receive notifications at a different email?",
                    "Please tell me how to update the email used for notifications."],
         "exclude": r"notification email|alerts to"},
    ],
    "golden": [
        {"id": "REP-G1", "size": 6, "topic": "export to CSV",
         "subjects": ["Export data to CSV", "How to download my data?", "CSV export option", "Can I export reports?",
                      "Export project list", "Download as spreadsheet"],
         "bodies": ["Hi, is there a way to export my project data as a CSV file?",
                    "How do I download all my records into a spreadsheet?",
                    "I need to export the report table to CSV for my manager. Where is that option?",
                    "Can I export the task list to Excel or CSV?",
                    "Where is the export button? I'd like to save my data as CSV.",
                    "Is CSV export available on the basic plan?"],
         "exclude": r"export|csv|spreadsheet"},
        {"id": "REP-G2", "size": 4, "topic": "invite team member",
         "subjects": ["Invite a colleague", "Add team member", "How to add users", "Share workspace with coworker"],
         "bodies": ["How do I invite a new colleague to our workspace?",
                    "What's the process to add another team member to my account's workspace?",
                    "I want to give my coworker access to our projects. How?",
                    "Can I add users to the team, and where do I do it?"],
         "exclude": r"invite|team member|coworker|colleague"},
    ],
}


# ── 결제 건 (장애와 원인이 같지만 묶지 않음) ───────────

BILLING_RELATED = {
    "dev": [{"incident": "INC-D2", "count": 1}],
    "golden": [{"incident": "INC-G2", "count": 2}],
}
BILLING_TEMPLATES = [
    ("Charged twice?", "I tried to pay during the {feature} problem and got {code}. Now I see two charges on my card. Please check."),
    ("Payment taken but no order", "My card was charged but the {feature} showed {code} and no order was created. I'd like a refund."),
    ("Double payment", "The {feature} failed with {code}, I retried, and I was charged twice."),
]


# ── 보안 (피싱·사칭, P3.1) ─────────────────────────────

SECURITY = {"dev": 2, "golden": 3}
SECURITY_TEMPLATES = [
    ("[Hwaro Support] Account verification required",
     "Dear user, unusual sign-in activity was detected. Verify your password within 24 hours at {link} or your account will be locked."),
    ("Payment information update needed",
     "We could not process your last payment. Re-enter your card details at {link} to avoid service interruption. - Billing Team"),
    ("Security notice from the admin team",
     "Your mailbox storage is full. Log in at {link} with your username and password to keep receiving messages."),
    ("Your parcel is on hold",
     "Customs fee unpaid. Confirm your bank details at {link} within 12 hours."),
]


# ── 헷갈리는 정상 사례 ─────────────────────────────────
# 공식 이벤트 코드·공식 고객센터 주소를 쓴 정상 문의. 서로 다른 용건이라 묶이면 안 됩니다.

CONFUSERS = {
    "dev": [
        ("Where do I enter HELLO2026?", "I got the HELLO2026 code in your newsletter. Where in the app do I type it?", "HELLO2026"),
        ("Contacted support, no reply", "I emailed help@hwaro.example two days ago about my profile picture not updating. Any news?", None),
        ("HELLO2026 and student discount", "Can HELLO2026 be combined with the student discount?", "HELLO2026"),
    ],
    "golden": [
        ("WINTER2026 says expired", "The WINTER2026 code shows 'expired' but the banner says it runs until January. Is that right?", "WINTER2026"),
        ("Question about the winter event", "Does WINTER2026 apply to annual plans or only monthly?", "WINTER2026"),
        ("Phone support hours", "What are the opening hours for 1588-0000? I called at 7 PM and nobody answered.", None),
        ("Feedback on the new layout", "Love the new sidebar! I mentioned it to help@hwaro.example too. Small request: make icons bigger.", None),
        ("Gift code for a friend", "Can I share WINTER2026 with a friend, or is it one per account?", "WINTER2026"),
    ],
}

# ── 단발 스팸, 배경 ───────────────────────────────────

SINGLE_SPAM = {"dev": 6, "golden": 8}
POOL_SINGLE_SPAM = {"dev": 2, "golden": 3}
BACKGROUND = {"dev": 50, "golden": 90}
POOL_BACKGROUND = {"dev": 12, "golden": 18}

# 하루치 큐의 시간대 (UTC). KST 00:00~09:00, 밤사이 들어온 건이라는 시나리오.
NIGHT = {"dev": "2026-12-07T15:00:00Z", "golden": "2026-12-08T15:00:00Z"}
NIGHT_HOURS = 9
