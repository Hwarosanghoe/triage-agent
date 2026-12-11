import assert from 'node:assert/strict';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { LIMITS, billingRule, cutoff, indexPosts, ingest, linkRelated, normalize, preprocess, priorityFor } from './bundle.mjs';
import { postSamples, queueSamples } from './samples.mjs';
import { createApp } from './server.mjs';

const KEY = 'test-key';

function seeded() {
  const base = cutoff(Date.now()) - 9 * 3600000;
  const at = minutes => new Date(base + minutes * 60000).toISOString();
  const state = { tickets: [], clusters: [], nextTicket: 1, nextCluster: 1,
    posts: indexPosts(postSamples.map(([minutes, subject, body]) => ({ createdAt: at(minutes), subject, body })), KEY) };
  for (const [minutes, subject, body] of [...queueSamples].sort((a, b) => a[0] - b[0])) ingest(state, { subject, body, createdAt: at(minutes) }, KEY);
  linkRelated(state);
  return state;
}

test('정규화: 변형 사전, 4글자 이상 띄어쓰기 붙이기, 코드 형식 통일', () => {
  assert.equal(normalize('ㅋr톡 문의'), '카톡 문의');
  assert.equal(normalize('카 톡'), '카톡');
  assert.equal(normalize('Wh@tsApp'), 'whatsapp');
  assert.equal(normalize('k a k a o : a b 1 2'), '카톡 : ab12');
  assert.equal(normalize('ref 8k2q / ref8k2q'), 'REF-8K2Q / REF-8K2Q');
  assert.equal(normalize('refresh the page'), 'refresh the page');
  assert.equal(normalize('a b c 테스트'), 'a b c 테스트');  // 3글자는 붙이지 않음
  assert.match(normalize('open.kakao.com/o/x'), /open\.kakao\.com/);  // 링크 안은 건드리지 않음
});

test('가명: 표기가 달라도 같은 값이면 같은 가명, 원래 값은 남지 않음', () => {
  const a = preprocess({ subject: '', body: '카 톡 ID ab12 연락' }, KEY);
  const b = preprocess({ subject: '', body: 'kakao: AB12' }, KEY);
  const contact = state => state.markers.find(marker => marker.kind === 'contact').pid;
  assert.equal(contact(a), contact(b));
  assert.equal(contact(a).length, LIMITS.pseudonymStore);
  assert.doesNotMatch(a.body + b.body, /ab12/i);
});

test('가명은 키에 따라 달라진다 (키를 바꾸면 다시 색인해야 함)', () => {
  const a = preprocess({ subject: '', body: '010-1234-5678' }, 'key-a');
  const b = preprocess({ subject: '', body: '010-1234-5678' }, 'key-b');
  assert.notEqual(a.markers[0].pid, b.markers[0].pid);
});

test('허용 목록은 원문 유지, 주문 번호·토큰·이메일은 숨김', () => {
  const result = preprocess({ subject: '', body: 'ERR-50213 on v2.3.1, code WINTER2026, 주문번호 88123456, token=sk-demo1234567890abcd, me@example.test' }, KEY);
  assert.match(result.body, /ERR-50213/);
  assert.match(result.body, /v2\.3\.1/);
  assert.match(result.body, /WINTER2026/);
  assert.doesNotMatch(result.body, /88123456|sk-demo|me@example/);
});

test('샘플 전체: 원래 연락처·주문 번호·이메일이 마스킹된 텍스트에 남지 않는다', () => {
  const state = seeded();
  const all = JSON.stringify([state.tickets, state.posts]);
  for (const raw of ['money77', 'MONEY77', '010-1234-5678', '5550100', '88123456', '88123999', 'ORD-77812', 'kim.demo', 'sk-demo', 'bit.ly', 'sAbc123', '8k2q']) {
    assert.ok(!all.toLowerCase().includes(raw.toLowerCase()), raw + '이(가) 남아 있습니다');
  }
});

test('샘플 묶음: 큰 장애 묶음과 큰 캠페인은 high, 무작위 확인 대상이 있다', () => {
  const state = seeded();
  const incident = state.clusters.find(cluster => cluster.type === 'incident' && cluster.members.length >= 10);
  const campaign = state.clusters.find(cluster => cluster.type === 'campaign' && cluster.unreported.length === 7);
  assert.equal(incident.priority, 'high');
  assert.equal(incident.sample.length, LIMITS.randomChecks);
  assert.equal(campaign.members.length + campaign.unreported.length, 11);
  assert.equal(campaign.priority, 'high');
  assert.ok(state.clusters.some(cluster => cluster.type === 'incident' && cluster.priority === 'medium'));
  assert.ok(state.clusters.every(cluster => cluster.verified));
});

test('결제·계정: 규칙과 분류 중 하나라도 걸리면 묶지 않고, 장애 묶음과 연결만 한다', () => {
  const state = seeded();
  const billing = state.tickets.filter(ticket => ticket.category === 'billing');
  assert.equal(billing.length, 4);
  assert.ok(billing.every(ticket => ticket.clusterId === null));
  const charged = billing.find(ticket => /charged twice/i.test(ticket.body));
  assert.deepEqual(charged.billing, { rule: true, model: false });
  const double = billing.find(ticket => /두 번/.test(ticket.body));
  assert.equal(state.clusters.find(cluster => cluster.id === double.relatedClusterId).type, 'incident');
  assert.ok(billingRule('I was charged twice'));
});

test('허용 목록 코드만 공유한 정상 문의는 캠페인이 되지 않고, 흔적 없는 스팸은 묶지 않는다', () => {
  const state = seeded();
  const event = state.tickets.filter(ticket => ticket.markers.some(marker => marker.kind === 'event_code'));
  assert.ok(event.every(ticket => ticket.category !== 'spam'));
  const lone = state.tickets.find(ticket => /free prize/.test(ticket.body));
  assert.equal(lone.category, 'spam');
  assert.equal(lone.clusterId, null);
});

test('공식 고객센터 주소를 쓴 정상 문의 여러 건은 묶이지 않는다', () => {
  const base = cutoff(Date.now()) - 9 * 3600000;
  const state = { tickets: [], clusters: [], nextTicket: 1, nextCluster: 1, posts: indexPosts([], KEY) };
  const inputs = [
    ['다크 모드 설정 위치', '앱에서 다크 모드는 어디서 켜나요? help@hwaro.example 로도 문의 남겼습니다.'],
    ['알림 소리 변경', '알림 소리를 바꾸고 싶어요. help@hwaro.example, 1588-0000 둘 다 연락해 봤어요.'],
    ['프로필 사진 크기', '프로필 사진 권장 크기가 궁금합니다. https://support.hwaro.example/faq 에는 안 나와 있네요.'],
    ['언어 설정 문의', '영어로 바꾸는 방법 알려 주세요. help@hwaro.example 메일과 1588 0000 전화 모두 해 봤어요.'],
  ];
  inputs.forEach(([subject, body], index) =>
    ingest(state, { subject, body, createdAt: new Date(base + index * 600000).toISOString() }, KEY));
  assert.equal(state.tickets.length, 4);
  for (const ticket of state.tickets) {
    assert.ok(ticket.markers.some(marker => marker.kind === 'official'), ticket.subject);
    assert.ok(ticket.markers.every(marker => marker.kind !== 'contact' && marker.kind !== 'link'), ticket.subject);
    assert.notEqual(ticket.category, 'spam');
    assert.equal(ticket.clusterId, null, ticket.subject);
  }
  assert.equal(state.clusters.length, 0);
  // 비슷하게 생긴 다른 도메인은 공식으로 보지 않는다
  const fake = preprocess({ subject: '', body: 'hwaro.example.evil.com/login 으로 접속하세요' }, KEY);
  assert.ok(fake.markers.some(marker => marker.kind === 'link'));
});

test('우선순위 규칙', () => {
  assert.equal(priorityFor('incident', 10), 'high');
  assert.equal(priorityFor('incident', 9), 'medium');
  assert.equal(priorityFor('campaign', 11), 'high');
  assert.equal(priorityFor('repeat', 30), 'low');
});

test('서버: 큰 묶음은 무작위 건을 열어 보지 않으면 승인되지 않고, 승인·되돌리기가 기록된다', async t => {
  const dir = await mkdtemp(join(tmpdir(), 'bundle-'));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const server = await createApp({ dataDir: dir, key: KEY });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => server.close());
  const base = 'http://127.0.0.1:' + server.address().port + '/api/';
  const call = async (path, body) => {
    const response = await fetch(base + path, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {});
    return { status: response.status, json: await response.json() };
  };
  const { json: state } = await call('state');
  const big = state.clusters.find(cluster => cluster.sample.length);
  const denied = await call('clusters/' + big.id + '/review', { action: 'approve', revision: 0, confirmed: true, checked: [] });
  assert.equal(denied.status, 400);
  const out = big.members.find(member => !big.sample.includes(member.ticketId)).ticketId;
  const ok = await call('clusters/' + big.id + '/review', { action: 'approve', revision: 0, confirmed: true, checked: big.sample, excluded: [out] });
  assert.equal(ok.status, 200);
  const approved = ok.json.clusters.find(cluster => cluster.id === big.id);
  assert.equal(approved.status, 'approved');
  assert.equal(approved.members.length, big.members.length - 1);
  assert.equal(ok.json.tickets.find(ticket => ticket.id === out).clusterId, null);
  const undo = await call('clusters/' + big.id + '/review', { action: 'undo', revision: 1 });
  const restored = undo.json.clusters.find(cluster => cluster.id === big.id);
  assert.equal(restored.status, 'pending');
  assert.equal(restored.members.length, big.members.length);
  const saved = await readFile(join(dir, 'state.json'), 'utf8');
  assert.doesNotMatch(saved, /money77|010-1234-5678|test-key/i);
});

test('서버: 새 건이 기존 장애 묶음에 합류한다', async t => {
  const dir = await mkdtemp(join(tmpdir(), 'bundle-'));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const server = await createApp({ dataDir: dir, key: KEY });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => server.close());
  const response = await fetch('http://127.0.0.1:' + server.address().port + '/api/tickets', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ subject: '사진이 안 올라가요', body: '업로드 누르면 ERR-41007 오류' }),
  });
  const result = await response.json();
  assert.equal(response.status, 201);
  assert.equal(result.clusters.find(cluster => cluster.id === result.clusterId).type, 'incident');
});
