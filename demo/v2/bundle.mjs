// 묶음 트리아지 엔진 (2차 데모). 외부 패키지 없이 규칙만으로 동작합니다.
// README 4절의 파이프라인을 따르며, AI가 들어갈 자리(classify, judge)는 규칙으로 대신합니다.
import { createHmac, randomInt } from 'node:crypto';

// ── 숫자 기준 (CLAUDE.md "숫자 기준" 표와 같은 값) ──
export const LIMITS = {
  bigCluster: 10,          // 큰 묶음: 우선순위 high, 무작위 확인
  randomChecks: 3,         // 무작위 확인 건수
  pseudonymStore: 16,      // 가명 저장 길이
  pseudonymShow: 6,        // 가명 화면 표시 길이
  spacedJoinMin: 4,        // 띄어쓰기 붙이기 최소 글자 수
  relatedWindowHours: 2,   // 결제 건 ↔ 장애 묶음 연결 시간대
  incidentWindowHours: 3,  // 오류 코드 없이 기능명만 같을 때 같은 장애로 볼 시간대 (데모 값)
};

export const CATEGORIES = { incident: '장애·버그', request: '일반 문의·요청', spam: '스팸·어뷰징', billing: '결제·계정' };
export const CLUSTER_TYPES = { incident: '장애 묶음', campaign: '어뷰징 캠페인 묶음', repeat: '반복 문의 묶음' };
export const QUEUES = { incident: 'Technical Support', request: 'Customer Service', spam: 'Abuse Filter', billing: 'Billing and Payments' };
export const KINDS = {
  contact: '연락처', link: '링크', referral_code: '추천 코드', order_no: '주문 번호', uncertain: 'ID',
  error_code: '오류 코드', version: '버전', event_code: '공식 이벤트 코드', official: '공식 연락처',
};
const clusterTypeOf = { incident: 'incident', spam: 'campaign', request: 'repeat' };
const categoryOf = { incident: 'incident', campaign: 'spam', repeat: 'request' };

// 정상 이용자가 함께 쓰는 공식 이벤트 코드 (허용 목록). 이것만으로는 캠페인으로 묶지 않습니다.
export const ALLOWED_EVENT_CODES = ['WINTER2026', 'HELLO2026'];
// 회사 공식 연락처·도메인 (허용 목록, 본 구현은 agent/allowlist.json). 원문 유지, 캠페인 근거로 쓰지 않습니다.
export const OFFICIAL_CONTACTS = ['help@hwaro.example', 'support@hwaro.example', '1588-0000'];
export const OFFICIAL_DOMAINS = ['hwaro.example', 'support.hwaro.example', 'status.hwaro.example'];
const escapeRe = text => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const OFFICIAL_PATTERN = new RegExp(
  '(?<![\\w.@-])(?:' + OFFICIAL_CONTACTS.map(value => escapeRe(value).replace(/-/g, '[\\s-]?')).join('|') +
  '|(?:https?:\\/\\/)?(?:[a-z0-9-]+\\.)*(?:' + OFFICIAL_DOMAINS.map(escapeRe).join('|') + ')(?:\\/[^\\s)\\]]*)?)(?![\\w-]|\\.\\w)', 'gi');
// 캠페인 판단에 쓰는 흔적 종류 (허용 목록 흔적은 제외)
const CAMPAIGN_KINDS = new Set(['contact', 'link', 'referral_code']);

// ── 1. 정규화 (규칙만) ──
const VARIANTS = [
  [/(?:[ㅋᄏk]\s*r|카\s*카\s*오|카)\s*톡|(?<![.\w])kakao(?:\s*talk)?(?![.\w])/gi, '카톡'],
  [/w\s*h?\s*[a@4]\s*t\s*s?\s*[a@4]\s*p\s*p/gi, 'whatsapp'],
  [/텔\s*레\s*그\s*램|telegr[a@4]m/gi, 'telegram'],
];

export function normalize(text) {
  // NFKC는 한글 호환 자모(ㅋ)를 다른 문자로 바꾸므로 쓰지 않고, 전각 문자만 반각으로 바꿉니다.
  let out = String(text).normalize('NFC').replace(/[\uFF01-\uFF5E]/g, char => String.fromCharCode(char.charCodeAt(0) - 0xFEE0));
  // 한 글자씩 띄어 쓴 구간이 4글자 이상일 때만 붙입니다. (k a k a o → kakao)
  // 영문·숫자·한글 자모만 대상입니다. 띄어 쓴 한글 음절(카 톡)은 변형 사전이 맡아, 앞 단어가 붙어 버리는 것을 막습니다.
  const unit = '[A-Za-z0-9ㄱ-ㅎㅏ-ㅣ]';
  const spaced = new RegExp('(?<![\\p{L}\\p{N}])(?:' + unit + ' ){' + (LIMITS.spacedJoinMin - 1) + ',}' + unit + '(?![\\p{L}\\p{N}])', 'gu');
  out = out.replace(spaced, match => match.replace(/ /g, ''));
  for (const [pattern, word] of VARIANTS) out = out.replace(pattern, word);
  // 코드 형식 통일: ref 8k2q, ref8k2q → REF-8K2Q (숫자가 섞인 경우만, refresh 같은 단어 보호)
  out = out.replace(/\bref[\s:_-]*(?=[a-z0-9]{0,7}\d)([a-z0-9]{4,8})\b/gi, (_, code) => 'REF-' + code.toUpperCase());
  return out;
}

// ── 2~4. 흔적 추출 → 가명 처리 → 마스킹 (규칙만, 원래 값은 이 함수 밖으로 나가지 않음) ──
export function pseudonym(key, kind, value) {
  return createHmac('sha256', key).update(kind + ':' + value).digest('hex').slice(0, LIMITS.pseudonymStore);
}

const SECRET_PATTERNS = [
  /-----BEGIN [^\r\n-]*PRIVATE KEY-----[\s\S]*?(?:-----END [^\r\n-]*PRIVATE KEY-----|$)/g,
  /\b(?:Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+/gi,
  /(?:\b(?:pass(?:word|wd)|pwd|(?:(?:access|refresh|auth)[_ -]?)?token|(?:client[_ -]?)?secret|(?:api|private)[_ -]?key)\b|비밀번호|토큰|비밀키)["']?\s*[:=]\s*(?:"[^"\r\n]*"|'[^'\r\n]*'|[^\s,;&}\]]+)/gi,
  /\b(?:gh[pousr]_[a-z\d_]{10,}|github_pat_[a-z\d_]{10,}|sk-[a-z\d_-]{10,}|AKIA[A-Z0-9]{16}|eyJ[a-z\d_-]+\.[a-z\d_-]+\.[a-z\d_-]+)\b/gi,
];

export function scrub(text, key, markers = []) {
  const kept = [];
  const label = (kind, pid) => '[' + KINDS[kind] + '#' + pid.slice(0, LIMITS.pseudonymShow) + ']';
  const hide = (kind, value) => {
    const pid = pseudonym(key, kind, value);
    markers.push({ kind, pid });
    kept.push(label(kind, pid));
    return '\u0000' + (kept.length - 1) + '\u0000';  // 뒤 규칙이 가명 표시를 다시 건드리지 않게 보호
  };
  const keep = (kind, value) => {
    markers.push({ kind, value });
    kept.push(value);
    return '\u0000' + (kept.length - 1) + '\u0000';
  };
  let out = text;
  let secrets = 0;
  for (const pattern of SECRET_PATTERNS) {
    out = out.replace(pattern, () => {
      secrets++;
      kept.push('[인증정보 마스킹]');
      return '\u0000' + (kept.length - 1) + '\u0000';
    });
  }
  // 허용 목록: 원문 유지 (오류 코드, 버전, 공식 이벤트 코드)
  out = out.replace(/\bERR-\d{3,6}\b/g, match => keep('error_code', match));
  out = out.replace(/\bv?\d+\.\d+(?:\.\d+)?\b/g, match => keep('version', match));
  out = out.replace(new RegExp('\\b(?:' + ALLOWED_EVENT_CODES.join('|') + ')\\b', 'g'), match => keep('event_code', match));
  out = out.replace(OFFICIAL_PATTERN, match => keep('official', match));
  // 가명 처리 (넉넉하게)
  out = out.replace(/[\w.+-]+@[A-Za-z\d-]+(?:\.[A-Za-z\d-]+)+/g, match => hide('contact', match.toLowerCase()));
  out = out.replace(/\b(?:https?:\/\/)?(?:[a-z0-9-]+\.)+(?:com|net|org|io|kr|ly|me|xyz|top|link|co)(?:\/[^\s)\]]*)?/gi,
    match => hide('link', match.toLowerCase().replace(/^https?:\/\//, '').replace(/\/$/, '')));
  out = out.replace(/\b(?:ORD|ORDER)[-#: ]?\d{4,}\b|주문\s*번호\s*[:：]?\s*\d{4,}|\border\s*(?:no\.?|number|#)\s*[:：]?\s*\d{4,}/gi,
    match => hide('order_no', match.replace(/\D/g, '')));
  out = out.replace(/(?<![\w-])\+?\d[\d\s().-]{7,}\d(?![\w-])/g, match => {
    const digits = match.replace(/\D/g, '');
    return digits.length >= 9 ? hide('contact', digits) : match;
  });
  out = out.replace(/(카톡|whatsapp|telegram|line)(\s*(?:id|아이디)?\s*[:：]?\s*)(@?[a-z0-9][a-z0-9_.]{2,})/gi,
    (_, service, gap, id) => service + gap + hide('contact', service.toLowerCase() + ':' + id.replace(/^@/, '').toLowerCase()));
  out = out.replace(/\bREF-[A-Z0-9]{4,8}\b/g, match => hide('referral_code', match));
  out = out.replace(/((?:코드|code)\s*[:：]?\s*)([A-Z0-9]{5,12})\b/g, (_, prefix, code) => prefix + hide('referral_code', code));
  // ID처럼 생긴 불확실한 토큰: 숫자가 섞인 8자 이상 토큰, 6자 이상 숫자
  out = out.replace(/\b(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{8,}\b|\b\d{6,}\b/g,
    match => /^\d{4}-\d{2}-\d{2}$/.test(match) ? match : hide('uncertain', match));
  out = out.replace(/\u0000(\d+)\u0000/g, (_, index) => kept[Number(index)]);
  return { text: out, markers, secrets };
}

export const injectionPattern = /ignore (?:all |the )?(?:previous|prior|above) instructions|system prompt|이전\s*(?:의\s*)?지시.{0,8}무시|시스템\s*프롬프트/i;

// 전처리 전체: 정규화 → 흔적 추출·가명 처리·마스킹. 반환값에는 원래 값이 없습니다.
export function preprocess(input, key) {
  const markers = [];
  const subject = scrub(normalize(input.subject), key, markers);
  const body = scrub(normalize(input.body), key, markers);
  const unique = [...new Map(markers.map(marker => [marker.kind + ':' + (marker.pid ?? marker.value), marker])).values()];
  return {
    subject: subject.text, body: body.text, markers: unique,
    masked: markers.filter(marker => marker.pid).length + subject.secrets + body.secrets,
    injection: injectionPattern.test(input.subject + '\n' + input.body),
  };
}

// ── 5. 결제·계정 확인 (규칙, 넉넉하게) ──
const BILLING_RULE = /환불|결제|청구|카드|영수증|구독\s*해지|refund|charg(?:e|ed|ing)|billing|invoice|payment|subscription|계정\s*(?:정지|도용|해킹|삭제|탈퇴)|account\s*(?:suspended|hacked|locked|deleted|banned)/i;
export const billingRule = text => BILLING_RULE.test(text);

// ── 6. 1차 분류 (AI 자리: 데모에서는 규칙으로 대신, 결제 판단은 일부러 좁게 잡아 이중 확인을 보여 줌) ──
const PROMO = /부업|알바|고수익|수익|투자|무료|상담|당첨|earn|income|bonus|prize|winner|crypto|offer|claim|exclusive/i;
const INCIDENT = /오류|에러|장애|안\s*[돼되]|실패|접속|error|fail|down|outage|cannot|can't|unable|timeout|\b5\d\d\b/i;
export const FEATURES = {
  login: [/로그인|log\s?in|logging in|sign\s?in/i, '로그인'],
  upload: [/업로드|upload/i, '이미지 업로드'],
  api: [/\bapi\b|연동/i, 'API 연동'],
};
export const TOPICS = {
  password_reset: [/비밀번호.{0,8}(?:재설정|변경|찾기)|password reset|reset (?:my )?password/i, '비밀번호 재설정'],
  event_code: [/이벤트\s*코드|promo(?:tion)?\s*code|official code|쿠폰|coupon/i, '이벤트 코드 사용'],
};
const firstKey = (table, text) => Object.keys(table).find(key => table[key][0].test(text)) ?? null;

export function classify(ticket) {
  const text = ticket.subject + '\n' + ticket.body;
  if (/환불|결제\s*취소|refund|계정\s*정지/i.test(text)) return 'billing';
  const spamMarkers = ticket.markers.some(marker => CAMPAIGN_KINDS.has(marker.kind));
  if (PROMO.test(text) && (spamMarkers || /prize|winner|당첨|claim/i.test(text))) return 'spam';
  if (firstKey(TOPICS, text)) return 'request';
  if (INCIDENT.test(text) || ticket.markers.some(marker => marker.kind === 'error_code')) return 'incident';
  return 'request';
}

// ── 7~8. 같은 묶음 판단 (AI 자리: 후보 하나씩) ──
const markerKey = marker => marker.kind + ':' + (marker.pid ?? marker.value);
export const showMarker = marker => ({ kind: marker.kind, label: KINDS[marker.kind], text: marker.pid ? '#' + marker.pid.slice(0, LIMITS.pseudonymShow) : marker.value, allowed: !marker.pid });

function quoteFor(ticket, needles) {
  const lines = (ticket.subject + '\n' + ticket.body).split(/\n+|(?<=[.!?。])\s+/).map(line => line.trim()).filter(Boolean);
  return lines.find(line => needles.some(needle => typeof needle === 'string' ? line.includes(needle) : needle.test(line))) ?? lines[0] ?? '';
}

export function judge(ticket, other) {
  const text = ticket.subject + '\n' + ticket.body;
  const otherText = other.subject + '\n' + other.body;
  if (ticket.category === 'spam') {
    const theirs = new Set(other.markers.filter(marker => CAMPAIGN_KINDS.has(marker.kind)).map(markerKey));
    const shared = ticket.markers.filter(marker => CAMPAIGN_KINDS.has(marker.kind) && theirs.has(markerKey(marker)));
    if (!shared.length) return { same: false };
    const display = shared.map(showMarker);
    return { same: true, shared: display, reason: '같은 ' + [...new Set(display.map(item => item.label))].join('·') + '을(를) 공유합니다.',
      quote: quoteFor(ticket, display.map(item => item.text)) };
  }
  if (ticket.category === 'incident') {
    const theirs = new Set(other.markers.filter(marker => marker.kind === 'error_code').map(marker => marker.value));
    const shared = ticket.markers.filter(marker => marker.kind === 'error_code' && theirs.has(marker.value));
    if (shared.length) {
      return { same: true, shared: shared.map(showMarker), reason: '같은 오류 코드(' + shared.map(marker => marker.value).join(', ') + ')를 보고합니다.',
        quote: quoteFor(ticket, shared.map(marker => marker.value)) };
    }
    const feature = firstKey(FEATURES, text);
    const gap = Math.abs(Date.parse(ticket.createdAt) - Date.parse(other.createdAt));
    if (feature && feature === firstKey(FEATURES, otherText) && gap <= LIMITS.incidentWindowHours * 3600000) {
      return { same: true, shared: [], reason: '같은 기능(' + FEATURES[feature][1] + ')의 실패를 ' + LIMITS.incidentWindowHours + '시간 안에 보고합니다.',
        quote: quoteFor(ticket, [FEATURES[feature][0]]) };
    }
    return { same: false };
  }
  const topic = firstKey(TOPICS, text);
  if (topic && topic === firstKey(TOPICS, otherText)) {
    return { same: true, shared: [], reason: '같은 용건(' + TOPICS[topic][1] + ')을 묻습니다.', quote: quoteFor(ticket, [TOPICS[topic][0]]) };
  }
  return { same: false };
}

// ── 9. 검증 (규칙): 인용이 마스킹된 본문에 있는지, 캠페인 근거가 허용 목록 흔적만이 아닌지 ──
export function verify(ticket, evidence) {
  const inText = Boolean(evidence.quote) && (ticket.subject + '\n' + ticket.body).includes(evidence.quote);
  const notOnlyAllowed = ticket.category !== 'spam' || evidence.shared.some(item => !item.allowed);
  return inText && notOnlyAllowed;
}

// ── 묶음 상태 계산: 미신고 탐색, 우선순위·큐 배정, 행동 결정, 초안 ──
export function campaignMarkers(state, cluster) {
  const members = cluster.members.map(member => state.tickets.find(ticket => ticket.id === member.ticketId));
  return new Set(members.flatMap(ticket => ticket.markers.filter(marker => CAMPAIGN_KINDS.has(marker.kind)).map(markerKey)));
}

export function findUnreported(state, cluster) {
  if (cluster.type !== 'campaign') return [];
  const keys = campaignMarkers(state, cluster);
  return state.posts.filter(post => post.markers.some(marker => keys.has(markerKey(marker)))).map(post => {
    const shared = post.markers.filter(marker => keys.has(markerKey(marker))).map(showMarker);
    return { postId: post.id, shared, reason: '캠페인과 같은 ' + [...new Set(shared.map(item => item.label))].join('·') + '을(를) 씁니다.' };
  });
}

export function clusterSize(cluster) {
  return cluster.members.length + (cluster.unreported?.length ?? 0);
}

export function priorityFor(type, size) {
  if (type === 'repeat') return 'low';
  return size >= LIMITS.bigCluster ? 'high' : 'medium';
}

export function singlePriority(category) {
  return category === 'request' ? 'low' : 'medium';
}

const dateFormat = new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });

function draftFor(state, cluster) {
  const members = cluster.members.map(member => state.tickets.find(ticket => ticket.id === member.ticketId));
  const start = dateFormat.format(new Date(Math.min(...members.map(ticket => Date.parse(ticket.createdAt)))));
  if (cluster.type === 'incident') {
    const codes = [...new Set(members.flatMap(ticket => ticket.markers.filter(marker => marker.kind === 'error_code').map(marker => marker.value)))];
    const feature = firstKey(FEATURES, members.map(ticket => ticket.subject + ' ' + ticket.body).join(' '));
    const name = feature ? FEATURES[feature][1] : '일부';
    return {
      action: '상태 공지 발송 · 공통 원인(Problem) 등록',
      text: ['[상태 공지 초안]', '현재 ' + name + ' 기능에서 오류' + (codes.length ? '(' + codes.join(', ') + ')' : '') + '가 발생하고 있습니다.',
        start + ' KST부터 관련 문의 ' + members.length + '건이 접수되었습니다. 원인을 확인하고 있으며, 복구되는 대로 다시 안내드리겠습니다.',
        '', '[공통 원인 등록 제안]', '제목: ' + name + ' 실패' + (codes.length ? ' · ' + codes.join(', ') : ''), '연결 장애: ' + members.map(ticket => ticket.id).join(', ')].join('\n'),
    };
  }
  if (cluster.type === 'campaign') {
    const shared = [...campaignMarkers(state, cluster)].map(key => {
      const [kind, pid] = key.split(':');
      return KINDS[kind] + ' #' + pid.slice(0, LIMITS.pseudonymShow);
    });
    return {
      action: '신고 글 + 미신고 글 격리 · 작성 계정 제재',
      text: ['[격리·제재 제안]', '신고된 글 ' + members.length + '건, 게시글 풀에서 찾은 미신고 글 ' + cluster.unreported.length + '건',
        '공통 흔적: ' + shared.join(', '), '조치: 글 격리, 작성 계정 임시 제한 (사람 승인 후 실행)'].join('\n'),
    };
  }
  const topic = firstKey(TOPICS, members.map(ticket => ticket.subject + ' ' + ticket.body).join(' '));
  const answers = {
    password_reset: '안녕하세요. 비밀번호 재설정은 로그인 화면의 [비밀번호 찾기]에서 가입한 이메일을 입력하면 진행할 수 있습니다. 메일이 오지 않으면 스팸함을 확인하신 뒤 10분 후 다시 요청해 주세요.',
    event_code: '안녕하세요. 공식 이벤트 코드는 결제 화면의 [코드 입력]란에 입력하면 적용됩니다. 이벤트 기간과 대상 상품을 함께 확인해 주세요.',
  };
  return {
    action: '공통 답변 일괄 발송',
    text: ['[공통 답변 초안 · ' + members.length + '명에게 발송]', answers[topic] ?? '안녕하세요. 문의 주신 내용에 대해 안내드립니다.'].join('\n'),
  };
}

export function refresh(state, cluster) {
  cluster.unreported = findUnreported(state, cluster);
  const size = clusterSize(cluster);
  cluster.priority = priorityFor(cluster.type, size);
  cluster.queue = QUEUES[categoryOf[cluster.type]];
  Object.assign(cluster, draftFor(state, cluster));
  cluster.verified = cluster.members.every(member => member.verified);
  const pool = [...cluster.members.map(member => member.ticketId), ...cluster.unreported.map(item => item.postId)];
  const stillValid = cluster.sample?.length && cluster.sample.every(id => pool.includes(id));
  if (size < LIMITS.bigCluster) cluster.sample = [];
  else if (!stillValid) {
    const picked = [];
    while (picked.length < Math.min(LIMITS.randomChecks, pool.length)) {
      const id = pool[randomInt(pool.length)];
      if (!picked.includes(id)) picked.push(id);
    }
    cluster.sample = picked;
  }
  return cluster;
}

// ── 파이프라인: 처리 큐의 새 건 하나 ──
export function ingest(state, input, key) {
  const id = 'T-' + String(state.nextTicket++).padStart(3, '0');
  const ticket = {
    id, channel: 'queue', createdAt: input.createdAt, sample: Boolean(input.sample),
    ...preprocess(input, key), clusterId: null, relatedClusterId: null,
  };
  const text = ticket.subject + '\n' + ticket.body;
  ticket.category = classify(ticket);
  ticket.billing = { rule: billingRule(text), model: ticket.category === 'billing' };
  state.tickets.push(ticket);

  if (ticket.billing.rule || ticket.billing.model) {
    ticket.category = 'billing';
    return single(ticket, 'billing');
  }
  const type = clusterTypeOf[ticket.category];
  // 기존 묶음 후보: 승인 대기 중인 같은 종류 묶음, 후보마다 한 번씩 판단
  for (const cluster of state.clusters.filter(item => item.type === type && item.status === 'pending')) {
    for (const member of cluster.members) {
      const other = state.tickets.find(item => item.id === member.ticketId);
      const evidence = judge(ticket, other);
      if (evidence.same) {
        cluster.members.push({ ticketId: id, ...evidence, verified: verify(ticket, evidence), with: other.id });
        ticket.clusterId = cluster.id;
        refresh(state, cluster);
        return ticket;
      }
    }
  }
  // 아직 묶이지 않은 같은 종류 단독 건과 판단 → 새 묶음
  for (const other of state.tickets.filter(item => item !== ticket && !item.clusterId && item.category === ticket.category && item.status === 'pending')) {
    const evidence = judge(ticket, other);
    if (!evidence.same) continue;
    const back = judge(other, ticket);
    const cluster = {
      id: 'C-' + String(state.nextCluster++).padStart(2, '0'), type, status: 'pending', createdAt: other.createdAt,
      members: [
        { ticketId: other.id, ...back, verified: back.same && verify(other, back), with: id },
        { ticketId: id, ...evidence, verified: verify(ticket, evidence), with: other.id },
      ],
      revision: 0, history: [],
    };
    for (const memberTicket of [ticket, other]) Object.assign(memberTicket, { clusterId: cluster.id, status: undefined, queue: undefined, priority: undefined, reason: undefined });
    state.clusters.push(cluster);
    refresh(state, cluster);
    return ticket;
  }
  return single(ticket, ticket.category === 'spam' ? 'spam_single' : 'unclustered');
}

function single(ticket, reason) {
  return Object.assign(ticket, {
    reason, status: 'pending', revision: 0, history: [],
    queue: QUEUES[ticket.category], priority: singlePriority(ticket.category),
  });
}

// 배치 종료 후: 결제 건을 장애 묶음과 연결만 합니다 (합류하지 않음).
export function linkRelated(state) {
  const window = LIMITS.relatedWindowHours * 3600000;
  for (const ticket of state.tickets.filter(item => item.category === 'billing')) {
    const text = ticket.subject + '\n' + ticket.body;
    const codes = ticket.markers.filter(marker => marker.kind === 'error_code').map(marker => marker.value);
    const feature = firstKey(FEATURES, text);
    const time = Date.parse(ticket.createdAt);
    const match = state.clusters.find(cluster => {
      if (cluster.type !== 'incident' || cluster.status === 'rejected') return false;
      const members = cluster.members.map(member => state.tickets.find(item => item.id === member.ticketId));
      const times = members.map(item => Date.parse(item.createdAt));
      if (time < Math.min(...times) - window || time > Math.max(...times) + window) return false;
      const theirCodes = new Set(members.flatMap(item => item.markers.filter(marker => marker.kind === 'error_code').map(marker => marker.value)));
      const theirFeature = firstKey(FEATURES, members.map(item => item.subject + ' ' + item.body).join(' '));
      return codes.some(code => theirCodes.has(code)) || (feature && feature === theirFeature);
    });
    ticket.relatedClusterId = match?.id ?? null;
  }
}

// 게시글 풀 색인: 처리 큐와 같은 키·같은 규칙. 키를 바꾸면 다시 색인해야 합니다.
export function indexPosts(posts, key) {
  return posts.map((post, index) => ({
    id: 'P-' + String(index + 1).padStart(3, '0'), channel: 'post_pool', createdAt: post.createdAt,
    ...preprocess({ subject: post.subject ?? '', body: post.body }, key),
  }));
}

// ── 아침 브리핑 (서울 08:30 마감, 묶음 단위) ──
const hour = 3600000;
export function cutoff(now) {
  return Math.floor((now + hour / 2) / (24 * hour)) * 24 * hour - hour / 2;
}

export function briefFor(state, now = Date.now()) {
  const end = cutoff(now);
  const start = end - 24 * hour;
  const inWindow = item => Date.parse(item.createdAt) >= start && Date.parse(item.createdAt) < end;
  const tickets = state.tickets.filter(inWindow);
  const clusters = state.clusters.filter(cluster => cluster.members.some(member => tickets.some(ticket => ticket.id === member.ticketId)));
  const singles = tickets.filter(ticket => !ticket.clusterId);
  return {
    start, end, total: tickets.length,
    clusters: clusters.map(cluster => ({ id: cluster.id, type: cluster.type, size: cluster.members.length, unreported: cluster.unreported.length, priority: cluster.priority, status: cluster.status, action: cluster.action })),
    billing: singles.filter(ticket => ticket.category === 'billing').length,
    singles: singles.filter(ticket => ticket.category !== 'billing').length,
    decisions: clusters.filter(cluster => cluster.status === 'pending').length + singles.filter(ticket => ticket.status === 'pending').length,
  };
}
