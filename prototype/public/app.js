const $ = id => document.getElementById(id);
const escape = value => String(value ?? '').replace(/[&<>"']/g, char => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
})[char]);
const tag = (text, variant = '') => '<span class="tag ' + escape(variant) + '">' + escape(text) + '</span>';
const link = (text, url) => '<a href="' + escape(url) + '" target="_blank" rel="noopener noreferrer">' + escape(text) + ' ↗</a>';
const dateFormat = new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
const date = value => dateFormat.format(new Date(value));
const filters = { all: '전체', pending: '승인 대기', security: '보안', approved: '승인됨' };
const engines = { rules: '키워드 규칙', ai: 'AI 분석', security: '보안 분리 규칙', fallback: '규칙으로 대체' };
const confidence = { high: '높음', medium: '보통', low: '낮음' };
let data;
let selectedId;
let filter = 'all';
let review;

async function api(path, payload) {
  const response = await fetch('/api/' + path, payload === undefined ? {} : {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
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

function listRows() {
  const query = $('search-input').value.trim().toLowerCase();
  return data.reports.filter(report => {
    const matches = filter === 'all' || (filter === 'security' ? report.security : report.status === filter);
    return matches && (report.title.toLowerCase().includes(query) || ('#' + report.id).includes(query));
  }).sort((a, b) => Date.parse(a.createdAt) - Date.parse(b.createdAt) || a.id - b.id);
}

function renderQueue() {
  const reports = data.reports;
  $('metrics').innerHTML = [
    ['전체 리포트', reports.length],
    ['승인 대기', reports.filter(report => report.status === 'pending').length],
    ['보안 검토 대기', reports.filter(report => report.security && report.status === 'pending').length],
    ['승인됨', reports.filter(report => report.status === 'approved').length],
  ].map(([label, value]) => '<div class="metric"><p>' + label + '</p><strong>' + value + '</strong></div>').join('');
  for (const button of $('filters').querySelectorAll('button')) {
    button.setAttribute('aria-pressed', button.dataset.filter === filter);
  }
  const rows = listRows();
  if (!rows.some(report => report.id === selectedId)) selectedId = rows[0]?.id;
  $('report-list').innerHTML = rows.map(report => {
    const decision = report.decision ?? report.proposal;
    return '<li><button class="report-row" type="button" data-select="' + report.id + '" aria-current="' + (report.id === selectedId) + '">' +
      '<span class="row-meta"><strong>#' + report.id + '</strong><time datetime="' + escape(report.createdAt) + '">' + date(report.createdAt) + '</time></span>' +
      '<strong class="row-title">' + escape(report.title) + '</strong>' +
      '<span class="row-bottom">' + tag(data.types[decision.type], decision.type) + '<span class="muted">' + data.operational[report.status] + '</span></span></button></li>';
  }).join('') || '<li class="empty">표시할 리포트가 없습니다.</li>';
  renderDetail(rows.find(report => report.id === selectedId));
}

function reviewReasons(report, decision) {
  const proposal = report.proposal;
  return [
    (proposal.close || decision.close) && '닫기',
    (proposal.priority === 'critical-urgent' || decision.priority === 'critical-urgent') && '최상위 우선순위',
    report.security && '비공개 보안 건',
    proposal.confidence === 'low' && '낮은 확신',
    !proposal.verified && '근거 검증 실패',
  ].filter(Boolean);
}

function formatHistory(report) {
  if (!report.history.length) return '';
  return '<details class="details-history"><summary>검토 이력 ' + report.history.length + '건</summary><ul class="history-list">' +
    [...report.history].reverse().map(entry => '<li><strong>' + escape(entry.action) + '</strong><time datetime="' + escape(entry.at) + '">' + date(entry.at) + '</time>' +
      '<p>' + escape(entry.before.labels.join(', ')) + ' → ' + escape(entry.after.labels.join(', ')) + '</p>' +
      (entry.before.decision?.close !== entry.after.decision?.close && (entry.before.decision?.close || entry.after.decision?.close)
        ? '<p>내부 닫기 기록 ' + (entry.after.decision?.close ? '적용' : '취소') + '</p>' : '') +
      (entry.note ? '<p>' + escape(entry.note) + '</p>' : '') + '</li>').join('') + '</ul></details>';
}

function renderDetail(report) {
  const detail = $('detail');
  if (!report) {
    detail.innerHTML = '<p class="empty">다른 필터를 선택하거나 새 리포트를 접수하세요.</p>';
    return;
  }
  const proposal = report.proposal;
  const decision = report.decision ?? proposal;
  const verified = proposal.verified ? tag('근거 확인됨', 'good') : tag('근거 검증 실패', 'danger');
  const sourceList = proposal.citations.map(id => data.rules[id]).filter(Boolean)
    .map(([title, description, url]) => '<li>' + link(title, url) + '<p>' + escape(description) + '</p></li>').join('');
  const evidence = proposal.evidence.map(line => '<blockquote>' + escape(line) + '</blockquote>').join('');
  const candidates = report.candidates.map(issue => {
    const status = decision.duplicate === issue.number ? tag('중복 제안', 'info') : tag('유사 후보');
    return '<li>' + status + ' ' + link('#' + issue.number + ' ' + issue.title, issue.url) + '</li>';
  }).join('');
  const reasons = reviewReasons(report, decision);
  detail.innerHTML =
    '<header class="detail-head"><div class="detail-meta"><strong>#' + report.id + '</strong>' +
    '<time datetime="' + escape(report.createdAt) + '">' + date(report.createdAt) + ' KST</time>' +
    (report.sample ? tag('데모 샘플') : '') + tag(data.operational[report.status], report.status) + '</div>' +
    '<h2>' + escape(report.title) + '</h2><div class="tags"><span>현재 라벨</span>' + report.labels.map(label => tag(label)).join('') + '</div></header>' +
    '<div class="detail-body">' +
    (report.security ? '<p class="warning security">보안 검토 대기열에 분리했습니다. 공개 댓글 초안과 외부 AI 호출을 생략했습니다.</p>' : '') +
    (report.injection ? '<p class="warning">본문에서 지시문 패턴을 감지했습니다. 리포트의 인용 자료로 취급했습니다.</p>' : '') +
    '<div class="section-head"><h3>리포트 본문</h3>' + (report.masked ? tag(report.masked + '개 마스킹됨', 'good') : '') + '</div>' +
    '<pre class="report-text">' + escape(report.body) + '</pre>' +
    '<section class="proposal"><div class="section-head"><h3>' + (report.decision ? '승인된 결정' : '트리아지 제안') + '</h3><span class="mode">' +
    escape(engines[proposal.engine]) + (proposal.engine === 'rules' && !data.modelEnabled ? ' 모드' : '') + '</span></div>' +
    '<div class="tags">' + tag(data.types[decision.type], decision.type) +
    tag(decision.priority ? 'priority/' + decision.priority : '우선순위 미지정', decision.priority === 'critical-urgent' ? 'danger' : '') +
    tag(decision.team ? data.teams[decision.team] : '담당 팀 미지정') +
    (decision.close ? tag(report.decision ? '내부 닫기 승인' : '닫기 제안', 'danger') : '') + '</div>' +
    '<p class="reason">' + (report.decision ? '최초 제안 근거 · ' : '') + escape(proposal.reason) + '</p>' +
    '<div class="tags">' + verified + tag('확신 ' + confidence[proposal.confidence], proposal.confidence === 'low' ? 'info' : '') +
    (report.status === 'pending' && reasons.length ? tag('확인 필요 · ' + reasons.join(' · '), 'info') : '') + '</div></section>' +
    '<div class="columns"><section class="panel"><h3 class="small-title">가이드 근거</h3>' +
    (sourceList ? '<ul class="sources">' + sourceList + '</ul>' : '<p>확인된 가이드 근거가 없습니다.</p>') +
    (evidence ? '<div class="note-panel"><h3 class="small-title">리포트 인용</h3>' + evidence + '</div>' : '') +
    '</section><section class="panel"><h3 class="small-title">중복 후보</h3>' +
    (candidates ? '<ul class="sources">' + candidates + '</ul>' : '<p>' + (report.security ? '보안 경로에서는 중복 검색을 생략합니다.' : '일치하는 후보가 없습니다.') + '</p>') +
    '</section></div>' +
    (decision.comment ? '<section class="panel note-panel"><div class="section-head"><h3>댓글 초안</h3><button class="button quiet" type="button" data-action="copy-comment">복사</button></div><pre class="report-text">' + escape(decision.comment) + '</pre></section>' : '') +
    '</div><div class="detail-actions">' +
    (report.status === 'pending'
      ? '<button class="button quiet" data-action="reject" type="button">반려</button><span class="spacer"></span><button class="button quiet" data-action="edit" type="button">수정 후 승인</button><button class="button primary" data-action="approve" type="button">승인</button>'
      : '<span class="spacer"></span><button class="button quiet" data-action="undo" type="button">되돌리기</button>') +
    '</div>' + formatHistory(report);
}

function showError(id, text) {
  $(id).textContent = text;
  $(id).hidden = !text;
}

function selectField(label, key, options, chosen) {
  return '<label>' + label + '<select name="' + key + '">' + options.map(([value, title]) =>
    '<option value="' + escape(value) + '"' + (String(chosen ?? '') === String(value) ? ' selected' : '') + '>' + escape(title) + '</option>').join('') + '</select></label>';
}

function formDecision(form) {
  const fields = new FormData(form);
  return {
    type: fields.get('type'), priority: fields.get('priority'), team: fields.get('team'),
    duplicate: fields.get('duplicate') ? Number(fields.get('duplicate')) : null, close: fields.has('close'),
  };
}

function updateReviewGate() {
  const form = $('review-form');
  if (!form.elements.confirmed) return;
  if (form.elements.type) {
    const type = form.elements.type.value;
    form.elements.duplicate.disabled = type !== 'bug';
    form.elements.close.disabled = type !== 'bug' && type !== 'support';
    if (form.elements.duplicate.disabled) form.elements.duplicate.value = '';
    if (form.elements.close.disabled) form.elements.close.checked = false;
  }
  const reasons = reviewReasons(review.report, form.elements.type ? formDecision(form) : review.report.proposal);
  $('review-gate').hidden = reasons.length === 0;
  $('review-gate-label').textContent = '다음 항목을 확인했습니다 · ' + reasons.join(' · ');
  form.elements.confirmed.required = reasons.length > 0;
  if (!reasons.length) form.elements.confirmed.checked = false;
}

function showReview(report, action) {
  const form = $('review-form');
  const { proposal } = report;
  review = { report, action };
  form.reset();
  showError('review-error', '');
  const titles = { approve: '제안 승인', edit: '수정 후 승인', reject: '제안 반려', undo: '검토 되돌리기' };
  $('review-title').textContent = titles[action];
  $('review-submit').textContent = titles[action];
  $('review-subtitle').textContent = '#' + report.id + ' · ' + report.title;
  let fields = '';
  if (action === 'edit' && !report.security) {
    fields = selectField('유형', 'type', Object.entries(data.types).filter(([key]) => key !== 'security'), proposal.type) +
      selectField('우선순위', 'priority', [['', '미지정'], ...data.priorities.map(value => [value, value])], proposal.priority) +
      selectField('담당 팀', 'team', [['', '미지정'], ...Object.entries(data.teams).filter(([key]) => key !== 'security')], proposal.team) +
      selectField('중복 원본', 'duplicate', [['', '없음'], ...report.candidates.map(issue => [issue.number, '#' + issue.number + ' ' + issue.title])], proposal.duplicate) +
      '<label class="check"><input type="checkbox" name="close"' + (proposal.close ? ' checked' : '') + '>내부 기록에 닫기 승인 표시</label>';
  }
  if (action === 'approve' || action === 'edit') {
    fields += '<label id="review-gate" class="check warning"><input type="checkbox" name="confirmed"><span id="review-gate-label"></span></label>';
  }
  $('review-fields').innerHTML = fields;
  updateReviewGate();
  $('review-dialog').showModal();
}

async function copy(text, button) {
  try {
    await navigator.clipboard.writeText(text);
    button.textContent = '복사됨';
  } catch {
    button.textContent = '복사 실패 · 텍스트 선택 가능';
  }
}

document.querySelectorAll('[data-dismiss]').forEach(button => {
  button.addEventListener('click', () => button.closest('dialog').close());
});

$('filters').innerHTML = Object.entries(filters).map(([value, title]) =>
  '<button class="filter" type="button" data-filter="' + value + '" aria-pressed="false">' + title + '</button>').join('');
$('filters').addEventListener('click', event => {
  const button = event.target.closest('[data-filter]');
  if (!button || !data) return;
  filter = button.dataset.filter;
  renderQueue();
});
$('search-input').addEventListener('input', () => { if (data) renderQueue(); });
$('report-list').addEventListener('click', event => {
  const button = event.target.closest('[data-select]');
  if (!button) return;
  selectedId = Number(button.dataset.select);
  $('report-list').querySelectorAll('[data-select]').forEach(row => row.setAttribute('aria-current', row === button));
  renderDetail(data.reports.find(report => report.id === selectedId));
  if (matchMedia('(max-width: 620px)').matches) $('detail').scrollIntoView({ block: 'start' });
});
$('detail').addEventListener('click', event => {
  const button = event.target.closest('[data-action]');
  const report = data?.reports.find(item => item.id === selectedId);
  if (!button || !report) return;
  if (button.dataset.action === 'copy-comment') {
    copy((report.decision ?? report.proposal).comment, button);
  } else {
    showReview(report, button.dataset.action);
  }
});

$('new-button').addEventListener('click', () => {
  if (!data) return;
  showError('new-error', '');
  const form = $('new-form');
  const now = new Date();
  now.setMinutes(now.getMinutes() - now.getTimezoneOffset());
  form.elements.createdAt.value = now.toISOString().slice(0, 16);
  $('new-dialog').showModal();
});
$('new-form').addEventListener('submit', async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const fields = new FormData(form);
  const submit = form.querySelector('[type="submit"]');
  submit.disabled = true;
  submit.textContent = '분석 중…';
  showError('new-error', '');
  try {
    const dateInput = fields.get('createdAt');
    const report = await api('reports', { title: fields.get('title'), body: fields.get('body'), createdAt: dateInput ? new Date(dateInput).toISOString() : undefined });
    data.reports.push(report);
    filter = 'all';
    selectedId = report.id;
    $('search-input').value = '';
    $('new-dialog').close();
    form.reset();
    renderQueue();
    $('report-list').querySelector('[aria-current="true"]')?.scrollIntoView({ block: 'nearest' });
    notice('#' + report.id + (report.security ? ' 보안 검토 대기열에 추가했습니다.' : ' 검토 제안이 준비되었습니다.'));
  } catch (error) {
    showError('new-error', error.message);
  } finally {
    submit.disabled = false;
    submit.textContent = '리포트 접수';
  }
});

$('review-fields').addEventListener('change', event => {
  if (event.target.name !== 'confirmed') updateReviewGate();
});
$('review-form').addEventListener('submit', async event => {
  event.preventDefault();
  const { report, action } = review;
  const form = event.currentTarget;
  const fields = new FormData(form);
  const submit = $('review-submit');
  submit.disabled = true;
  showError('review-error', '');
  try {
    const updated = await api('reports/' + report.id + '/review', {
      action: action === 'edit' ? 'approve' : action,
      edits: action === 'edit' ? (report.security ? report.proposal : formDecision(form)) : undefined,
      revision: report.revision, note: fields.get('note'), confirmed: fields.has('confirmed'),
    });
    data.reports = data.reports.map(item => item.id === updated.id ? updated : item);
    if (filter === 'pending' || filter === 'approved') filter = 'all';
    $('review-dialog').close();
    renderQueue();
    notice('#' + updated.id + ' · ' + updated.history.at(-1).action + ' 기록을 저장했습니다.');
  } catch (error) {
    showError('review-error', error.message);
  } finally {
    submit.disabled = false;
  }
});

$('brief-button').addEventListener('click', async () => {
  if (!data) return;
  $('brief-content').textContent = '브리핑을 불러오는 중입니다.';
  $('brief-copy').textContent = '브리핑 복사';
  $('brief-copy').disabled = true;
  $('brief-dialog').showModal();
  try {
    const brief = await api('brief');
    $('brief-content').textContent = [
      date(brief.start) + ' ~ ' + date(brief.end) + ' KST',
      '접수 리포트 ' + brief.total + '건',
      ...Object.entries(brief.counts).map(([type, count]) => data.types[type] + ' ' + count + '건' + (type === 'security' ? ' · 별도 검토' : '')),
      '', '중복 묶음 ' + brief.duplicates + '개 · 승인 대기 ' + brief.pending + '건',
    ].join('\n');
    $('brief-copy').disabled = false;
  } catch (error) {
    $('brief-content').textContent = error.message;
  }
});
$('brief-copy').addEventListener('click', () => copy($('brief-content').textContent, $('brief-copy')));

try {
  data = await api('reports');
  renderQueue();
} catch (error) {
  $('detail').textContent = error.message;
  notice('서버에 연결하지 못했습니다. 서버를 시작한 뒤 새로고침해 주세요.', true);
}
