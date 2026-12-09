const $ = id => document.getElementById(id);
const escape = value => String(value ?? '').replace(/[&<>"']/g, char => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
})[char]);
const tag = (text, variant = '') => '<span class="tag ' + escape(variant) + '">' + escape(text) + '</span>';
const dateFormat = new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
const date = value => dateFormat.format(new Date(value));
const statusNames = { pending: '승인 대기', approved: '승인됨', rejected: '반려됨' };
const priorityNames = { high: '우선순위 high', medium: '우선순위 medium', low: '우선순위 low' };
const priorityRank = { high: 0, medium: 1, low: 2 };
const filters = { all: '전체', pending: '승인 대기', clusters: '묶음', singles: '개별 검토', done: '처리됨' };
const singleReasons = {
  billing: '결제·계정 건은 묶음으로 처리하지 않고 한 건씩 검토합니다.',
  spam_single: '스팸으로 보이지만 다른 글과 공유하는 흔적이 없어 묶지 않았습니다.',
  unclustered: '같은 원인으로 볼 다른 건이 아직 없어 단독으로 배정했습니다.',
  split: '검토자가 묶음에서 뺀 건입니다.',
};
let data;
let selected;
let filter = 'all';
let review;
const opened = new Map();    // 묶음 ID → 열어 본 건 ID
const excluded = new Map();  // 묶음 ID → 승인 시 뺄 건 ID

async function api(path, payload) {
  const response = await fetch('/api/' + path, payload === undefined ? {} : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error);
  return result;
}

function apply(result) {
  data = { ...data, tickets: result.tickets, posts: result.posts, clusters: result.clusters };
}

function notice(message, error = false) {
  $('notice').hidden = !message;
  $('notice').classList.toggle('error', error);
  $('notice').textContent = message;
}

const ticket = id => data.tickets.find(item => item.id === id);
const post = id => data.posts.find(item => item.id === id);
const setOf = (map, id) => map.get(id) ?? map.set(id, new Set()).get(id);
const singles = () => data.tickets.filter(item => !item.clusterId);
const size = cluster => cluster.members.length + cluster.unreported.length;

function items() {
  const clusters = data.clusters.map(cluster => ({ kind: 'cluster', id: cluster.id, status: cluster.status, priority: cluster.priority, size: size(cluster), value: cluster }));
  const rest = singles().map(item => ({ kind: 'single', id: item.id, status: item.status, priority: item.priority, size: 1, value: item }));
  return [...clusters, ...rest].filter(item =>
    filter === 'all' || (filter === 'pending' && item.status === 'pending') || (filter === 'clusters' && item.kind === 'cluster') ||
    (filter === 'singles' && item.kind === 'single') || (filter === 'done' && item.status !== 'pending'),
  ).sort((a, b) => (a.status === 'pending' ? 0 : 1) - (b.status === 'pending' ? 0 : 1) ||
    (a.kind === 'cluster' ? 0 : 1) - (b.kind === 'cluster' ? 0 : 1) ||
    priorityRank[a.priority] - priorityRank[b.priority] || b.size - a.size || a.id.localeCompare(b.id));
}

function render() {
  $('key-warning').hidden = !data.demoKey;
  const pendingDecisions = data.clusters.filter(cluster => cluster.status === 'pending').length + singles().filter(item => item.status === 'pending').length;
  $('metrics').innerHTML = [
    ['접수 건', data.tickets.length],
    ['묶음', data.clusters.length],
    ['오늘 승인할 결정', pendingDecisions],
    ['미신고 글 발견', data.clusters.reduce((sum, cluster) => sum + cluster.unreported.length, 0)],
  ].map(([label, value]) => '<div class="metric"><p>' + label + '</p><strong>' + value + '</strong></div>').join('');
  for (const button of $('filters').querySelectorAll('button')) button.setAttribute('aria-pressed', button.dataset.filter === filter);
  const rows = items();
  if (!rows.some(item => item.id === selected)) selected = rows[0]?.id;
  let group = '';
  $('item-list').innerHTML = rows.map(item => {
    const heading = item.kind === 'cluster' ? '묶음' : '개별 검토';
    const head = heading !== group ? '<li class="list-group">' + (group = heading) + '</li>' : '';
    if (item.kind === 'cluster') {
      const cluster = item.value;
      const first = ticket(cluster.members[0].ticketId);
      return head + '<li><button class="report-row" type="button" data-select="' + cluster.id + '" aria-current="' + (cluster.id === selected) + '">' +
        '<span class="row-meta"><strong>' + cluster.id + '</strong>' + tag(data.clusterTypes[cluster.type], cluster.type) + '</span>' +
        '<strong class="row-title">' + escape(first.subject) + ' 외 ' + (cluster.members.length - 1) + '건' + (cluster.unreported.length ? ' · 미신고 ' + cluster.unreported.length + '건' : '') + '</strong>' +
        '<span class="row-bottom">' + tag(cluster.priority, cluster.priority) + '<span class="muted">' + statusNames[cluster.status] + '</span></span></button></li>';
    }
    const single = item.value;
    return head + '<li><button class="report-row" type="button" data-select="' + single.id + '" aria-current="' + (single.id === selected) + '">' +
      '<span class="row-meta"><strong>' + single.id + '</strong><time>' + date(single.createdAt) + '</time></span>' +
      '<strong class="row-title">' + escape(single.subject) + '</strong>' +
      '<span class="row-bottom">' + tag(data.categories[single.category], single.category) + (single.relatedClusterId ? tag('↔ ' + single.relatedClusterId, 'info') : '') +
      '<span class="muted">' + statusNames[single.status] + '</span></span></button></li>';
  }).join('') || '<li class="empty">표시할 항목이 없습니다.</li>';
  renderDetail();
}

function markerChips(markers) {
  return markers.map(marker => tag(marker.label + ' ' + marker.text + (marker.allowed ? ' · 허용 목록' : ''), 'marker' + (marker.allowed ? ' allowed' : ''))).join('');
}

function history(entries) {
  if (!entries.length) return '';
  return '<details class="details-history"><summary>검토 이력 ' + entries.length + '건</summary><ul class="history-list">' +
    [...entries].reverse().map(entry => '<li><strong>' + escape(entry.action) + '</strong><time>' + date(entry.at) + '</time>' +
      (entry.note ? '<p>' + escape(entry.note) + '</p>' : '') + '</li>').join('') + '</ul></details>';
}

function memberItem(cluster, member) {
  const item = ticket(member.ticketId);
  const isOpen = setOf(opened, cluster.id).has(item.id);
  const out = setOf(excluded, cluster.id).has(item.id);
  const sampled = cluster.status === 'pending' && cluster.sample.includes(item.id);
  return '<li><details class="member' + (out ? ' excluded' : '') + (sampled ? ' sampled' : '') + '" data-open="' + item.id + '"' + (isOpen && sampled ? '' : '') + '>' +
    '<summary><strong>' + item.id + '</strong><time class="muted">' + date(item.createdAt) + '</time><span class="subject">' + escape(item.subject) + '</span>' +
    (sampled ? tag(isOpen ? '무작위 확인 ✓' : '무작위 확인 대상', isOpen ? 'good' : 'info') : '') +
    (member.verified ? '' : tag('근거 검증 실패', 'danger')) + (item.injection ? tag('지시문 감지', 'danger') : '') + '</summary>' +
    '<div class="member-body"><p>' + escape(member.reason ?? '') + (member.with ? ' · 비교 대상 ' + member.with : '') + '</p>' +
    (member.quote ? '<blockquote>' + escape(member.quote) + '</blockquote>' : '') +
    (member.shared?.length ? '<div class="tags spaced">' + markerChips(member.shared) + '</div>' : '') +
    '<pre class="report-text note-panel">' + escape(item.body) + '</pre>' +
    (cluster.status === 'pending' ? '<div class="member-tools"><label><input type="checkbox" data-exclude="' + item.id + '"' + (out ? ' checked' : '') + '>승인할 때 이 건 빼기</label>' +
      '<span class="spacer"></span><button class="button quiet small-button" type="button" data-split="' + item.id + '">지금 묶음에서 빼기</button></div>' : '') +
    '</div></details></li>';
}

function postItem(cluster, found) {
  const item = post(found.postId);
  const isOpen = setOf(opened, cluster.id).has(item.id);
  const sampled = cluster.status === 'pending' && cluster.sample.includes(item.id);
  return '<li><details class="member' + (sampled ? ' sampled' : '') + '" data-open="' + item.id + '">' +
    '<summary><strong>' + item.id + '</strong><time class="muted">' + date(item.createdAt) + '</time><span class="subject">' + escape(item.body.slice(0, 60)) + '</span>' +
    (sampled ? tag(isOpen ? '무작위 확인 ✓' : '무작위 확인 대상', isOpen ? 'good' : 'info') : '') + tag('미신고', 'danger') + '</summary>' +
    '<div class="member-body"><p>' + escape(found.reason) + '</p><div class="tags spaced">' + markerChips(found.shared) + '</div>' +
    '<pre class="report-text note-panel">' + escape(item.body) + '</pre></div></details></li>';
}

function gateState(cluster) {
  if (!cluster.sample.length) return null;
  const seen = cluster.sample.filter(id => setOf(opened, cluster.id).has(id));
  return { seen: seen.length, total: cluster.sample.length, done: seen.length === cluster.sample.length };
}

function renderCluster(cluster) {
  const members = cluster.members.map(member => ticket(member.ticketId));
  const shared = [...new Map(cluster.members.flatMap(member => member.shared ?? []).map(marker => [marker.label + marker.text, marker])).values()];
  const allowedSeen = members.some(item => item.markers.some(marker => marker.kind === 'event_code'));
  const gate = gateState(cluster);
  const out = setOf(excluded, cluster.id).size;
  const injection = members.filter(item => item.injection).map(item => item.id);
  const related = data.tickets.filter(item => item.relatedClusterId === cluster.id);
  return '<header class="detail-head"><div class="detail-meta"><strong>' + cluster.id + '</strong>' + tag(data.clusterTypes[cluster.type], cluster.type) +
    tag(priorityNames[cluster.priority], cluster.priority) + tag(cluster.queue) + tag(statusNames[cluster.status], cluster.status) + '</div>' +
    '<h2>' + escape(members[0].subject) + ' 외 ' + (members.length - 1) + '건</h2>' +
    '<div class="tags"><span>처리 큐 ' + members.length + '건' + (cluster.type === 'campaign' ? ' + 게시글 풀 미신고 ' + cluster.unreported.length + '건' : '') + ' · 총 ' + size(cluster) + '건</span></div></header>' +
    '<div class="detail-body">' +
    (injection.length ? '<p class="warning">' + injection.join(', ') + ' 본문에서 지시문을 감지했습니다. 판단 자료로만 쓰고 따르지 않았습니다.</p>' : '') +
    (!cluster.verified ? '<p class="warning security">근거 검증에 실패한 건이 있습니다. 해당 건을 열어 확인해 주세요.</p>' : '') +
    '<section class="proposal"><div class="section-head"><h3>조치 제안</h3><span class="mode">규칙 모드 · 사람 승인 필요</span></div>' +
    '<p class="reason"><strong>' + escape(cluster.action) + '</strong></p>' +
    (shared.length ? '<div class="tags"><span>공통 흔적</span>' + markerChips(shared) + '</div>' : '<p class="reason">' + escape(cluster.members[1]?.reason ?? '') + '</p>') +
    (allowedSeen ? '<p class="reason">공식 이벤트 코드(허용 목록)는 묶음 근거로 쓰지 않았습니다.</p>' : '') +
    (related.length ? '<p class="reason">관련 결제 건 ' + related.map(item => '<button class="button quiet small-button" type="button" data-select="' + item.id + '">' + item.id + '</button>').join(' ') + ' (묶음에 넣지 않고 연결만 표시)</p>' : '') +
    (gate && cluster.status === 'pending' ? '<div class="gate' + (gate.done ? ' done' : '') + '">큰 묶음(' + data.limits.bigCluster + '건 이상) · 무작위로 고른 ' + gate.total + '건을 열어 봐야 승인할 수 있습니다: ' +
      cluster.sample.join(', ') + ' (' + gate.seen + '/' + gate.total + ')</div>' : '') +
    '</section>' +
    '<section class="panel note-panel"><div class="section-head"><h3>초안</h3><button class="button quiet" type="button" data-action="copy">복사</button></div><pre class="report-text">' + escape(cluster.text) + '</pre></section>' +
    '<section class="note-panel"><h3 class="small-title">묶음 구성 · 처리 큐 ' + members.length + '건</h3><ul class="member-list">' + cluster.members.map(member => memberItem(cluster, member)).join('') + '</ul></section>' +
    (cluster.type === 'campaign' ? '<section class="note-panel"><h3 class="small-title">게시글 풀에서 찾은 미신고 글 ' + cluster.unreported.length + '건</h3>' +
      (cluster.unreported.length ? '<ul class="member-list">' + cluster.unreported.map(found => postItem(cluster, found)).join('') + '</ul>' : '<p class="muted">없습니다.</p>') + '</section>' : '') +
    '</div><div class="detail-actions">' +
    (cluster.status === 'pending' ? '<button class="button quiet" data-action="reject" type="button">반려</button>' : '') +
    '<span class="spacer"></span>' +
    (cluster.history.length && cluster.history.at(-1).action !== '되돌리기' ? '<button class="button quiet" data-action="undo" type="button">되돌리기</button>' : '') +
    (cluster.status === 'pending' ? '<button class="button primary" data-action="approve" type="button">' + (out ? out + '건 빼고 승인' : '묶음 승인') + '</button>' : '') +
    '</div>' + history(cluster.history);
}

function renderSingle(item) {
  const billing = item.category === 'billing';
  return '<header class="detail-head"><div class="detail-meta"><strong>' + item.id + '</strong><time>' + date(item.createdAt) + ' KST</time>' +
    tag(data.categories[item.category], item.category) + tag(priorityNames[item.priority], item.priority) + tag(item.queue) + tag(statusNames[item.status], item.status) + '</div>' +
    '<h2>' + escape(item.subject) + '</h2></header><div class="detail-body">' +
    (item.injection ? '<p class="warning">본문에서 지시문을 감지했습니다. 판단 자료로만 쓰고 따르지 않았습니다.</p>' : '') +
    '<section class="proposal"><div class="section-head"><h3>개별 검토</h3><span class="mode">규칙 모드</span></div><p class="reason">' + escape(singleReasons[item.reason]) + '</p>' +
    (billing ? '<div class="dual"><div><strong>키워드 규칙</strong><br>' + (item.billing.rule ? '결제·계정 해당' : '해당 없음') + '</div><div><strong>1차 분류</strong><br>' + (item.billing.model ? '결제·계정' : '결제·계정 아님') + '</div></div>' +
      '<p class="reason">둘 중 하나라도 해당하면 묶음에 넣지 않습니다.' + (item.billing.rule !== item.billing.model ? ' 이 건은 둘의 판단이 달랐습니다.' : '') + '</p>' : '') +
    (item.relatedClusterId ? '<p class="reason">관련 장애 묶음: <button class="button quiet small-button" type="button" data-select="' + item.relatedClusterId + '">' + item.relatedClusterId + '</button> (같은 시간대 + 같은 흔적, 연결만 표시)</p>' : '') +
    '</section>' +
    '<div class="section-head note-panel"><h3>본문 (가명·마스킹 처리됨)</h3>' + (item.masked ? tag(item.masked + '개 가명·마스킹', 'good') : '') + '</div>' +
    '<pre class="report-text">' + escape(item.body) + '</pre>' +
    (item.markers.length ? '<div class="tags note-panel"><span>추출한 흔적</span>' + markerChips(item.markers.map(marker => ({ label: data.kinds[marker.kind], text: marker.pid ? '#' + marker.pid.slice(0, data.limits.pseudonymShow) : marker.value, allowed: !marker.pid }))) + '</div>' : '') +
    '</div><div class="detail-actions">' +
    (item.status === 'pending' ? '<button class="button quiet" data-action="reject" type="button">반려</button><span class="spacer"></span><button class="button primary" data-action="approve" type="button">처리 완료</button>'
      : '<span class="spacer"></span><button class="button quiet" data-action="undo" type="button">되돌리기</button>') +
    '</div>' + history(item.history);
}

function renderDetail() {
  const cluster = data.clusters.find(item => item.id === selected);
  const single = !cluster && ticket(selected);
  $('detail').innerHTML = cluster ? renderCluster(cluster) : single ? renderSingle(single) : '<p class="empty">항목을 선택하세요.</p>';
}

function showError(id, text) {
  $(id).textContent = text;
  $(id).hidden = !text;
}

function showReview(action, extra = {}) {
  const cluster = data.clusters.find(item => item.id === selected);
  const target = cluster ?? ticket(selected);
  review = { action, target, cluster: Boolean(cluster), ...extra };
  $('review-form').reset();
  showError('review-error', '');
  const titles = { approve: cluster ? '묶음 승인' : '처리 완료', reject: '반려', undo: '되돌리기', split: '묶음에서 빼기' };
  $('review-title').textContent = titles[action];
  $('review-submit').textContent = titles[action];
  $('review-subtitle').textContent = target.id + ' · ' + (cluster ? data.clusterTypes[cluster.type] + ' ' + size(cluster) + '건' : target.subject);
  let fields = '';
  if (action === 'approve' && cluster) {
    const out = [...setOf(excluded, cluster.id)];
    const gate = gateState(cluster);
    fields = '<p class="reason">조치: <strong>' + escape(cluster.action) + '</strong></p>' +
      (out.length ? '<p class="reason">빼고 승인: ' + out.join(', ') + ' (개별 검토로 이동)</p>' : '') +
      (gate ? '<p class="gate' + (gate.done ? ' done' : '') + '">무작위 확인 ' + gate.seen + '/' + gate.total + (gate.done ? ' 완료' : ' · 아직 열어 보지 않은 건이 있습니다') + '</p>' : '') +
      '<label class="check warning"><input type="checkbox" name="confirmed" required>되돌리기 어려운 조치임을 확인했습니다</label>';
  }
  if (action === 'split') fields = '<p class="reason">' + extra.ticketId + '을(를) 묶음에서 빼서 개별 검토로 보냅니다. 되돌리기로 다시 넣을 수 있습니다.</p>';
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
  if (pick && data) {
    selected = pick.dataset.select;
    if (!items().some(item => item.id === selected)) filter = 'all';
    render();
    if (matchMedia('(max-width: 620px)').matches) $('detail').scrollIntoView({ block: 'start' });
  }
});

$('detail').addEventListener('toggle', event => {
  const box = event.target.closest?.('[data-open]');
  if (!box || !box.open) return;
  const clusterId = selected;
  const set = setOf(opened, clusterId);
  if (set.has(box.dataset.open)) return;
  set.add(box.dataset.open);
  const cluster = data.clusters.find(item => item.id === clusterId);
  if (cluster?.sample.includes(box.dataset.open)) {
    const keep = [...$('detail').querySelectorAll('details[open]')].map(item => item.dataset.open);
    renderDetail();
    for (const id of keep) $('detail').querySelector('[data-open="' + id + '"]')?.setAttribute('open', '');
  }
}, true);

$('detail').addEventListener('change', event => {
  const box = event.target.closest('[data-exclude]');
  if (!box) return;
  const set = setOf(excluded, selected);
  box.checked ? set.add(box.dataset.exclude) : set.delete(box.dataset.exclude);
  const keep = [...$('detail').querySelectorAll('details[open]')].map(item => item.dataset.open);
  renderDetail();
  for (const id of keep) $('detail').querySelector('[data-open="' + id + '"]')?.setAttribute('open', '');
});

$('detail').addEventListener('click', event => {
  const split = event.target.closest('[data-split]');
  if (split) return showReview('split', { ticketId: split.dataset.split });
  const button = event.target.closest('[data-action]');
  if (!button) return;
  if (button.dataset.action === 'copy') return copy(data.clusters.find(item => item.id === selected).text, button);
  showReview(button.dataset.action);
});

$('review-form').addEventListener('submit', async event => {
  event.preventDefault();
  const { action, target, cluster, ticketId } = review;
  const fields = new FormData(event.currentTarget);
  const submit = $('review-submit');
  submit.disabled = true;
  showError('review-error', '');
  try {
    const result = await api((cluster ? 'clusters/' : 'tickets/') + target.id + '/review', {
      action, revision: target.revision, note: fields.get('note'), confirmed: fields.has('confirmed'), ticketId,
      excluded: cluster ? [...setOf(excluded, target.id)] : undefined,
      checked: cluster ? [...setOf(opened, target.id)] : undefined,
    });
    apply(result);
    if (cluster && action !== 'split') excluded.delete(target.id);
    if (action === 'split') setOf(excluded, target.id).delete(ticketId);
    $('review-dialog').close();
    render();
    notice(target.id + ' · ' + result.action + ' 기록을 저장했습니다.');
  } catch (error) {
    showError('review-error', error.message);
  } finally {
    submit.disabled = false;
  }
});

$('new-button').addEventListener('click', () => {
  showError('new-error', '');
  $('new-dialog').showModal();
});
$('new-form').addEventListener('submit', async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const fields = new FormData(form);
  const submit = form.querySelector('[type="submit"]');
  submit.disabled = true;
  showError('new-error', '');
  try {
    const result = await api('tickets', { subject: fields.get('subject'), body: fields.get('body') });
    apply(result);
    selected = result.clusterId ?? result.ticketId;
    filter = 'all';
    $('new-dialog').close();
    form.reset();
    render();
    notice(result.ticketId + (result.clusterId ? ' → ' + result.clusterId + ' 묶음에 합류했습니다.' : ' → 개별 검토로 배정했습니다.'));
  } catch (error) {
    showError('new-error', error.message);
  } finally {
    submit.disabled = false;
  }
});

$('reset-button').addEventListener('click', async () => {
  if (!confirm('데모 데이터를 처음 상태로 되돌릴까요? 검토 이력이 모두 지워집니다.')) return;
  apply(await api('reset', {}));
  opened.clear();
  excluded.clear();
  selected = undefined;
  render();
  notice('데모 데이터를 초기화했습니다.');
});

$('brief-button').addEventListener('click', async () => {
  $('brief-content').textContent = '불러오는 중입니다.';
  $('brief-copy').textContent = '브리핑 복사';
  $('brief-dialog').showModal();
  try {
    const brief = await api('brief');
    const lines = brief.clusters.sort((a, b) => priorityRank[a.priority] - priorityRank[b.priority] || b.size - a.size).map(cluster =>
      '- [' + cluster.priority + '] ' + data.clusterTypes[cluster.type] + ' ' + cluster.id + ' · ' + cluster.size + '건' +
      (cluster.unreported ? ' (+ 미신고 ' + cluster.unreported + '건)' : '') + ' → ' + cluster.action + (cluster.status !== 'pending' ? ' · ' + statusNames[cluster.status] : ''));
    $('brief-content').textContent = [
      date(brief.start) + ' ~ ' + date(brief.end) + ' KST',
      '밤사이 들어온 ' + brief.total + '건 → 묶음 ' + brief.clusters.length + '개', '', ...lines, '',
      '- 결제·계정 ' + brief.billing + '건 → 묶음에서 분리, 개별 검토',
      '- 묶이지 않은 단독 건 ' + brief.singles + '건', '', '오늘 승인할 결정: ' + brief.decisions + '번',
    ].join('\n');
  } catch (error) {
    $('brief-content').textContent = error.message;
  }
});
$('brief-copy').addEventListener('click', () => copy($('brief-content').textContent, $('brief-copy')));

try {
  data = await api('state');
  render();
} catch (error) {
  $('detail').textContent = error.message;
  notice('서버에 연결하지 못했습니다. 서버를 시작한 뒤 새로고침해 주세요.', true);
}
