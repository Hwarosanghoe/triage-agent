// 묶음 검토 화면. 승인 규칙은 서버(tracker)가 검사하고, 이 화면은 보여 주고 요청만 보냅니다.
const $ = id => document.getElementById(id);
const escape = value => String(value ?? '').replace(/[&<>"']/g, char => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
})[char]);
const tag = (text, variant = '') => '<span class="tag ' + escape(variant) + '">' + escape(text) + '</span>';
const dateFormat = new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
const date = value => value ? dateFormat.format(new Date(value)) : '';
const statusNames = { pending: '승인 대기', approved: '승인됨', rejected: '반려됨' };
const priorityRank = { high: 0, medium: 1, low: 2 };
const typeClass = { incident: 'incident', abuse_campaign: 'campaign', repeat: 'repeat' };
const routeOrder = ['security_review', 'single_review', 'review_queue', 'alone'];
const routeGroup = { security_review: '보안 확인', single_review: '결제·계정 개별 검토', review_queue: '검토 큐', alone: '단독 건' };
const filters = { pending: '승인 대기', all: '전체', clusters: '묶음', security_review: '보안', single_review: '결제·계정', review_queue: '검토 큐', done: '처리됨' };

let data;
let selected;
let filter = 'pending';
let review;
const excluded = new Map();  // 묶음 ID → 승인할 때 뺄 건
const drafts = new Map();    // 묶음 ID → 수정 중인 초안

async function api(path, payload) {
  const response = await fetch('/api/' + path, payload === undefined ? {} : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error);
  return result;
}

function notice(message, error = false) {
  $('notice').hidden = !message;
  $('notice').classList.toggle('error', error);
  $('notice').textContent = message;
}

const ticket = id => data.tickets.find(item => item.ticket_id === id);
const clusterOf = id => data.clusters.find(item => item.id === id);
const setOf = (map, id) => map.get(id) ?? map.set(id, new Set()).get(id);
const singles = () => data.tickets.filter(item => !item.cluster_id);
// 묶이지 않은 단독 건은 경로 값이 'cluster'라서, 묶음과 섞이지 않게 'alone'으로 부릅니다.
const routeOf = item => item.split_from ? 'review_queue' : item.route === 'cluster' ? 'alone' : item.route;

function items() {
  const clusters = data.clusters.map(c => ({ kind: 'cluster', id: c.id, status: c.status, priority: c.priority, size: c.size, value: c }));
  const rest = singles().map(t => ({ kind: routeOf(t), id: t.ticket_id, status: t.status, priority: t.priority, size: 1, value: t }));
  const keep = item => filter === 'all' || (filter === 'pending' && item.status === 'pending') ||
    (filter === 'clusters' && item.kind === 'cluster') || (filter === 'done' && item.status !== 'pending') || filter === item.kind;
  const group = item => item.kind === 'cluster' ? -1 : routeOrder.indexOf(item.kind);
  return [...clusters, ...rest].filter(keep).sort((a, b) =>
    (a.status === 'pending' ? 0 : 1) - (b.status === 'pending' ? 0 : 1) || group(a) - group(b) ||
    (priorityRank[a.priority] ?? 3) - (priorityRank[b.priority] ?? 3) || b.size - a.size || a.id.localeCompare(b.id));
}

function render() {
  const meta = data.meta;
  $('run-context').textContent = meta.name + ' · ' + meta.mode + ' 모드';
  const gate = { on: '통계 검증 켬', off: '통계 검증 끔', no_calibration: '통계 검증 기준선 없음(건너뜀)' }[meta.conformal?.status] ?? '통계 검증 기록 없음';
  $('policy-footer').textContent = '정책 버전 ' + (meta.policy_version ?? '기록 없음') + ' · ' + gate + ' · 실행 ' + data.run;
  const pending = data.clusters.filter(c => c.status === 'pending').length + singles().filter(t => t.status === 'pending').length;
  $('metrics').innerHTML = [
    ['접수 건', data.tickets.length],
    ['묶음', data.clusters.length],
    ['남은 승인 결정', pending],
    ['미신고 글 발견', data.clusters.reduce((sum, c) => sum + c.unreported.length, 0)],
  ].map(([label, value]) => '<div class="metric"><p>' + label + '</p><strong>' + value + '</strong></div>').join('');
  for (const button of $('filters').querySelectorAll('button')) button.setAttribute('aria-pressed', button.dataset.filter === filter);
  const rows = items();
  if (!rows.some(item => item.id === selected)) selected = rows[0]?.id;
  let group = '';
  $('item-list').innerHTML = rows.map(item => {
    const heading = item.kind === 'cluster' ? '묶음' : routeGroup[item.kind];
    const head = heading !== group ? '<li class="list-group">' + escape(group = heading) + '</li>' : '';
    if (item.kind === 'cluster') {
      const c = item.value;
      const first = ticket(c.members[0]);
      return head + '<li><button class="report-row" type="button" data-select="' + c.id + '" aria-current="' + (c.id === selected) + '">' +
        '<span class="row-meta"><strong>' + c.id + '</strong>' + tag(c.type_ko, typeClass[c.type]) + '</span>' +
        '<strong class="row-title">' + escape(first?.subject || first?.body.slice(0, 40)) + (c.members.length > 1 ? ' 외 ' + (c.members.length - 1) + '건' : '') +
        (c.unreported.length ? ' · 미신고 ' + c.unreported.length + '건' : '') + '</strong>' +
        '<span class="row-bottom">' + tag(c.priority, c.priority) + (c.warnings.length ? tag('경고', 'danger') : '') + '<span class="muted">' + statusNames[c.status] + '</span></span></button></li>';
    }
    const t = item.value;
    return head + '<li><button class="report-row" type="button" data-select="' + t.ticket_id + '" aria-current="' + (t.ticket_id === selected) + '">' +
      '<span class="row-meta"><strong>' + t.ticket_id + '</strong><time>' + date(t.created_at) + '</time></span>' +
      '<strong class="row-title">' + escape(t.subject || t.body.slice(0, 40)) + '</strong>' +
      '<span class="row-bottom">' + tag(t.category_ko, t.category) + (t.related_cluster_id ? tag('↔ ' + t.related_cluster_id, 'info') : '') +
      '<span class="muted">' + statusNames[t.status] + '</span></span></button></li>';
  }).join('') || '<li class="empty">표시할 항목이 없습니다.</li>';
  renderDetail();
}

function chips(markers) {
  return markers.map(m => tag(m, 'marker')).join('');
}

function history(entries) {
  if (!entries.length) return '';
  return '<details class="details-history"><summary>검토 이력 ' + entries.length + '건</summary><ul class="history-list">' +
    [...entries].reverse().map(e => '<li class="' + (e.undone ? 'undone' : '') + '"><strong>' + escape(e.action_ko) + '</strong><time>' + date(e.at) + '</time>' +
      (e.undone ? ' <span class="muted">(되돌림)</span>' : '') +
      (Object.keys(e.detail).length ? '<p>' + escape(Object.entries(e.detail).map(([k, v]) => k + ': ' + (Array.isArray(v) ? (v.join(', ') || '없음') : v)).join(' · ')) + '</p>' : '') +
      (e.note ? '<p>메모: ' + escape(e.note) + '</p>' : '') + '</li>').join('') + '</ul></details>';
}

function evidenceText(e) {
  if (!e) return '<p>묶음을 처음 만든 건입니다.</p>';
  const by = e.by === 'rule' ? '규칙(같은 가명 흔적)' : e.by === 'merge' ? '규칙(같은 오류 코드로 합침)' : 'AI 판단';
  return '<p>' + escape(by) + (e.with ? ' · 비교 대상 ' + escape(e.with) : '') + (e.reason ? ' · ' + escape(e.reason) : '') + '</p>' +
    (e.quote ? '<blockquote>' + escape(e.quote) + '</blockquote>' : '') +
    (e.markers?.length ? '<div class="tags spaced"><span>공유 흔적</span>' + chips(e.markers) + '</div>' : '');
}

function itemRow(c, id, isPost) {
  const t = isPost ? null : ticket(id);
  const p = isPost ? data.posts[id] : null;
  const opened = c.opened.includes(id);
  const sampled = c.status === 'pending' && c.random_checks.includes(id);
  const out = setOf(excluded, c.id).has(id);
  const ev = isPost ? c.unreported_evidence.find(e => e.post === id) : c.evidence.find(e => e.ticket === id);
  const subject = isPost ? (p.subject || p.body.slice(0, 60)) : (t.subject || t.body.slice(0, 60));
  return '<li><details class="member' + (out ? ' excluded' : '') + (sampled ? ' sampled' : '') + '" data-open="' + id + '">' +
    '<summary><strong>' + id + '</strong>' + (isPost ? tag('미신고', 'danger') : '<time class="muted">' + date(t.created_at) + '</time>') +
    '<span class="subject">' + escape(subject) + '</span>' +
    (sampled ? tag(opened ? '무작위 확인 ✓' : '무작위 확인 대상', opened ? 'good' : 'info') : '') +
    (t?.injection ? tag('지시문 감지', 'danger') : '') + '</summary>' +
    '<div class="member-body">' + evidenceText(ev) +
    '<pre class="report-text note-panel">' + escape(isPost ? p.body : t.body) + '</pre>' +
    (c.status === 'pending' ? '<div class="member-tools"><label><input type="checkbox" data-exclude="' + id + '"' + (out ? ' checked' : '') + '>승인할 때 ' + (isPost ? '이 글' : '이 건') + ' 빼기</label>' +
      (isPost ? '' : '<span class="spacer"></span><button class="button quiet small-button" type="button" data-split="' + id + '">지금 묶음에서 빼기</button>') + '</div>' : '') +
    '</div></details></li>';
}

function renderCluster(c) {
  const members = c.members.map(ticket);
  const shared = [...new Set(c.evidence.flatMap(e => e.markers ?? []))];
  const out = setOf(excluded, c.id).size;
  const injection = members.filter(t => t.injection).map(t => t.ticket_id);
  const related = data.tickets.filter(t => t.related_cluster_id === c.id);
  const missing = c.random_checks.filter(id => !c.opened.includes(id));
  const draft = drafts.get(c.id) ?? c.draft;
  return '<header class="detail-head"><div class="detail-meta"><strong>' + c.id + '</strong>' + tag(c.type_ko, typeClass[c.type]) +
    tag('우선순위 ' + c.priority, c.priority) + tag(c.queue) + tag(statusNames[c.status], c.status) + '</div>' +
    '<h2>' + escape(members[0]?.subject || members[0]?.body.slice(0, 40)) + (members.length > 1 ? ' 외 ' + (members.length - 1) + '건' : '') + '</h2>' +
    '<div class="tags"><span>처리 큐 ' + members.length + '건' + (c.unreported.length ? ' + 게시글 풀 미신고 ' + c.unreported.length + '건' : '') + ' · 총 ' + c.size + '건</span></div></header>' +
    '<div class="detail-body">' +
    c.warnings.map(w => '<p class="warning">⚠ ' + escape(w) + '</p>').join('') +
    (injection.length ? '<p class="warning">' + injection.join(', ') + ' 본문에서 지시문을 감지했습니다. 판단 자료로만 쓰고 따르지 않았습니다.</p>' : '') +
    '<section class="proposal"><div class="section-head"><h3>조치 제안</h3><span class="mode">사람 승인 필요: ' + escape(c.approval.join(', ')) + '</span></div>' +
    '<p class="reason"><strong>' + escape(c.action) + '</strong></p>' +
    (shared.length ? '<div class="tags"><span>묶음 근거 흔적</span>' + chips(shared) + '</div>' : '<p class="reason">흔적이 아니라 내용 판단으로 묶었습니다. 건마다 근거를 열어 확인하세요.</p>') +
    (related.length ? '<p class="reason">관련 결제 건 ' + related.map(t => '<button class="button quiet small-button" type="button" data-select="' + t.ticket_id + '">' + t.ticket_id + '</button>').join(' ') + ' (묶음에 넣지 않고 연결만 표시)</p>' : '') +
    (c.random_checks.length && c.status === 'pending' ? '<div class="gate' + (missing.length ? '' : ' done') + '">큰 묶음(' + data.limits.bigCluster + '건 이상) · 무작위로 고른 ' + c.random_checks.length + '건을 열어 봐야 승인할 수 있습니다: ' +
      c.random_checks.join(', ') + ' (' + (c.random_checks.length - missing.length) + '/' + c.random_checks.length + ')</div>' : '') +
    '</section>' +
    (draft != null ? '<section class="note-panel"><div class="section-head"><h3>' + (c.type === 'incident' ? '상태 공지 초안' : '공통 답변 초안') + '</h3><span class="muted">' + (c.draft_by === 'ai' ? 'AI 작성' : '규칙 작성') + ' · 승인 전 수정 가능</span></div>' +
      (c.status === 'pending' ? '<textarea class="draft-box" data-draft="' + c.id + '" maxlength="5000">' + escape(draft) + '</textarea>' : '<pre class="report-text note-panel">' + escape(draft) + '</pre>') + '</section>' : '') +
    '<section class="note-panel"><h3 class="small-title">묶음 구성 · 처리 큐 ' + members.length + '건</h3><ul class="member-list">' + c.members.map(id => itemRow(c, id, false)).join('') + '</ul></section>' +
    (c.type === 'abuse_campaign' ? '<section class="note-panel"><h3 class="small-title">게시글 풀에서 찾은 미신고 글 ' + c.unreported.length + '건</h3>' +
      (c.unreported.length ? '<ul class="member-list">' + c.unreported.map(id => itemRow(c, id, true)).join('') + '</ul>' : '<p class="muted">없습니다.</p>') + '</section>' : '') +
    '</div><div class="detail-actions">' +
    (c.status === 'pending' ? '<button class="button quiet" data-action="reject" type="button">반려</button>' : '') +
    '<span class="spacer"></span>' +
    (c.history.some(e => !e.undone && e.action !== 'undo') ? '<button class="button quiet" data-action="undo" type="button">되돌리기</button>' : '') +
    (c.status === 'pending' ? '<button class="button primary" data-action="approve" type="button">' + (out ? out + '건 빼고 승인' : '묶음 승인') + '</button>' : '') +
    '</div>' + history(c.history);
}

// 통계 검증(Gate 2, 박재현 님 Dual-Gate) 결과를 한 줄로
function conformalText(t) {
  if (t.gate0) return '사전 안전 필터: ' + t.gate0;
  const c = t.conformal;
  if (!c) return '대상 아님';
  if (c.status === 'SKIPPED') return '건너뜀 (' + c.skip + ')';
  return (c.confirmed ? '확정' : '미확정') + ' · 예측 {' + (c.prediction_set.join('·') || '없음') + '} · p 스팸 ' + c.p_values.spam + ' / 정상 ' + c.p_values.legitimate;
}

function renderSingle(t) {
  const flags = [['보안 키워드 규칙', t.security_rule ? '해당' : '해당 없음'], ['결제·계정 키워드 규칙', t.billing_rule ? '해당' : '해당 없음'],
    ['1차 분류', t.category_ko + ' (확신도 ' + (t.confidence ?? '-') + ')'], ['정책 조항', (t.policy_clause ?? '-') + (t.clause_ok ? '' : ' · 확인 실패')],
    ['스팸 점수', t.spam_score ?? '-'], ['통계 검증', conformalText(t)]];
  const reasons = t.split_from ? ['검토자가 ' + t.split_from + ' 묶음에서 뺀 건입니다.', ...t.reasons] : t.reasons;
  return '<header class="detail-head"><div class="detail-meta"><strong>' + t.ticket_id + '</strong><time>' + date(t.created_at) + ' KST</time>' +
    tag(t.category_ko, t.category) + tag('우선순위 ' + t.priority, t.priority) + tag(t.queue) + tag(statusNames[t.status], t.status) + '</div>' +
    '<h2>' + escape(t.subject || '(제목 없음)') + '</h2></header><div class="detail-body">' +
    (t.injection ? '<p class="warning">본문에서 지시문을 감지했습니다. 판단 자료로만 쓰고 따르지 않았습니다.</p>' : '') +
    '<section class="proposal"><div class="section-head"><h3>' + escape(routeGroup[routeOf(t)]) + '</h3><span class="mode">' + escape(t.action) + '</span></div>' +
    (reasons.length ? '<ul class="judge-log">' + reasons.map(r => '<li>' + escape(r) + '</li>').join('') + '</ul>' : '') +
    '<div class="facts">' + flags.map(([k, v]) => '<div><strong>' + k + '</strong>' + escape(v) + '</div>').join('') + '</div>' +
    (t.route === 'single_review' ? '<p class="reason">키워드 규칙과 AI 분류 중 하나라도 결제·계정이면 묶음에 넣지 않습니다.</p>' : '') +
    (t.route === 'security_review' ? '<p class="reason">보안 의심 건은 묶지 않고, 공개 답변 초안도 만들지 않습니다.' + (t.billing ? ' 결제 표시도 함께 있습니다.' : '') + '</p>' : '') +
    (t.related_cluster_id ? '<p class="reason">관련 장애 묶음: <button class="button quiet small-button" type="button" data-select="' + t.related_cluster_id + '">' + t.related_cluster_id + '</button> ' + escape(t.related_reason ?? '') + ' (연결만 표시)</p>' : '') +
    (t.classify_reason ? '<p class="reason">분류 근거: ' + escape(t.classify_reason) + '</p>' : '') +
    (t.judge_log.length ? '<details><summary>같은 묶음 판단 ' + t.judge_log.length + '건</summary><ul class="judge-log">' + t.judge_log.map(j =>
      '<li>' + escape(j.candidate) + ': ' + (j.same ? '같음' : '다름') + ' (' + escape(j.by) + ', 확신도 ' + escape(j.confidence) + ') ' + escape(j.reason ?? '') + '</li>').join('') + '</ul></details>' : '') +
    '</section>' +
    '<div class="section-head note-panel"><h3>본문 (가명·마스킹 처리됨)</h3>' + (t.masked ? tag(t.masked + '개 가명·마스킹', 'good') : '') + '</div>' +
    '<pre class="report-text">' + escape(t.body) + '</pre>' +
    (t.markers.length ? '<div class="tags note-panel"><span>추출한 흔적</span>' + chips(t.markers) + '</div>' : '') +
    '</div><div class="detail-actions">' +
    (t.status === 'pending' ? '<button class="button quiet" data-action="reject" type="button">반려</button><span class="spacer"></span><button class="button primary" data-action="approve" type="button">처리 완료</button>'
      : '<span class="spacer"></span><button class="button quiet" data-action="undo" type="button">되돌리기</button>') +
    '</div>' + history(t.history);
}

function renderDetail() {
  const open = [...$('detail').querySelectorAll('details[open]')].map(item => item.dataset.open).filter(Boolean);
  const c = clusterOf(selected);
  const t = !c && ticket(selected);
  $('detail').innerHTML = c ? renderCluster(c) : t ? renderSingle(t) : '<p class="empty">항목을 선택하세요.</p>';
  for (const id of open) $('detail').querySelector('[data-open="' + id + '"]')?.setAttribute('open', '');
}

function showError(id, text) {
  $(id).textContent = text;
  $(id).hidden = !text;
}

function showReview(action, extra = {}) {
  const c = clusterOf(selected);
  const target = c ?? ticket(selected);
  const id = c ? c.id : target.ticket_id;
  review = { action, id, cluster: Boolean(c), ...extra };
  $('review-form').reset();
  showError('review-error', '');
  const titles = { approve: c ? '묶음 승인' : '처리 완료', reject: '반려', undo: '되돌리기', split: '묶음에서 빼기' };
  $('review-title').textContent = titles[action];
  $('review-submit').textContent = titles[action];
  $('review-subtitle').textContent = id + ' · ' + (c ? c.type_ko + ' ' + c.size + '건' : (target.subject || target.body.slice(0, 40)));
  let fields = '';
  if (action === 'approve' && c) {
    const out = [...setOf(excluded, c.id)];
    const missing = c.random_checks.filter(x => !c.opened.includes(x));
    fields = '<p class="reason">조치: <strong>' + escape(c.action) + '</strong></p>' +
      (out.length ? '<p class="reason">빼고 승인: ' + out.join(', ') + ' (처리 큐의 건은 개별 검토로 이동)</p>' : '') +
      (c.random_checks.length ? '<p class="gate' + (missing.length ? '' : ' done') + '">무작위 확인 ' + (c.random_checks.length - missing.length) + '/' + c.random_checks.length + (missing.length ? ' · 아직 열어 보지 않은 건: ' + missing.join(', ') : ' 완료') + '</p>' : '') +
      '<label class="check warning"><input type="checkbox" name="confirmed">되돌리기 어려운 조치임을 확인했습니다 (실제 실행은 하지 않고 승인 기록만 남깁니다)</label>';
  }
  if (action === 'split') fields = '<p class="reason">' + extra.ticketId + '을(를) 묶음에서 빼서 개별 검토로 보냅니다. 되돌리기로 다시 넣을 수 있습니다.</p>';
  if (action === 'undo') fields = '<p class="reason">마지막 조치를 취소하고 직전 상태로 복원합니다.</p>';
  $('review-fields').innerHTML = fields;
  $('review-dialog').showModal();
}

async function copy(text, button) {
  try {
    await navigator.clipboard.writeText(text);
    button.textContent = '복사됨';
  } catch {
    button.textContent = '복사 실패';
  }
}

document.querySelectorAll('[data-dismiss]').forEach(button => button.addEventListener('click', () => button.closest('dialog').close()));
$('filters').innerHTML = Object.entries(filters).map(([value, title]) => '<button class="filter" type="button" data-filter="' + value + '" aria-pressed="false">' + title + '</button>').join('');
$('filters').addEventListener('click', event => {
  const button = event.target.closest('[data-filter]');
  if (!button || !data) return;
  filter = button.dataset.filter;
  render();
});

document.addEventListener('click', event => {
  const pick = event.target.closest('[data-select]');
  if (!pick || !data) return;
  selected = pick.dataset.select;
  if (!items().some(item => item.id === selected)) filter = 'all';
  render();
  if (matchMedia('(max-width: 620px)').matches) $('detail').scrollIntoView({ block: 'start' });
});

// 묶음 안의 건을 열면 서버에 기록합니다. 큰 묶음 승인 조건(무작위 확인)은 서버가 이 기록으로 검사합니다.
$('detail').addEventListener('toggle', async event => {
  const box = event.target.closest?.('[data-open]');
  const c = clusterOf(selected);
  if (!box || !box.open || !c || c.opened.includes(box.dataset.open)) return;
  try {
    const result = await api('open', { cluster: c.id, item: box.dataset.open });
    Object.assign(c, result.cluster);
    if (c.random_checks.includes(box.dataset.open)) renderDetail();
  } catch (error) {
    notice(error.message, true);
  }
}, true);

$('detail').addEventListener('change', event => {
  const box = event.target.closest('[data-exclude]');
  if (!box) return;
  const set = setOf(excluded, selected);
  box.checked ? set.add(box.dataset.exclude) : set.delete(box.dataset.exclude);
  renderDetail();
});

$('detail').addEventListener('input', event => {
  const box = event.target.closest('[data-draft]');
  if (box) drafts.set(box.dataset.draft, box.value);
});

$('detail').addEventListener('click', event => {
  const split = event.target.closest('[data-split]');
  if (split) return showReview('split', { ticketId: split.dataset.split });
  const button = event.target.closest('[data-action]');
  if (button) showReview(button.dataset.action);
});

$('review-form').addEventListener('submit', async event => {
  event.preventDefault();
  const { action, id, cluster, ticketId } = review;
  const fields = new FormData(event.currentTarget);
  const submit = $('review-submit');
  submit.disabled = true;
  showError('review-error', '');
  try {
    const payload = { action, note: fields.get('note') };
    if (cluster) Object.assign(payload, {
      confirmed: fields.has('confirmed'), ticketId, excluded: [...setOf(excluded, id)],
      draft: drafts.has(id) ? drafts.get(id) : undefined,
    });
    const result = await api((cluster ? 'clusters/' : 'tickets/') + id + '/review', payload);
    data = result;
    if (cluster && action === 'approve') { excluded.delete(id); drafts.delete(id); }
    if (action === 'split') setOf(excluded, id).delete(ticketId);
    $('review-dialog').close();
    render();
    notice(id + ' · ' + $('review-title').textContent + ' 기록을 저장했습니다.');
  } catch (error) {
    showError('review-error', error.message);
  } finally {
    submit.disabled = false;
  }
});

$('brief-button').addEventListener('click', async () => {
  $('brief-content').textContent = '불러오는 중입니다.';
  $('brief-copy').textContent = '브리핑 복사';
  $('brief-dialog').showModal();
  try {
    $('brief-content').textContent = (await api('brief')).text;
  } catch (error) {
    $('brief-content').textContent = error.message;
  }
});
$('brief-copy').addEventListener('click', () => copy($('brief-content').textContent, $('brief-copy')));

$('load-button').addEventListener('click', async () => {
  const file = $('run-select').value;
  if (!file) return;
  try {
    data = await api('load', { file });
    excluded.clear();
    drafts.clear();
    selected = undefined;
    render();
    notice(file + ' 실행 결과를 불러왔습니다. 이전에 검토한 기록이 있으면 이어집니다.');
  } catch (error) {
    notice(error.message, true);
  }
});

try {
  data = await api('state');
  const runs = await api('runs');
  $('run-select').innerHTML = runs.files.map(f => '<option' + (f === runs.current ? ' selected' : '') + '>' + escape(f) + '</option>').join('');
  render();
} catch (error) {
  console.error(error);
  $('detail').textContent = error.message;
  notice('서버에 연결하지 못했습니다. 서버를 시작한 뒤 새로고침해 주세요.', true);
}
