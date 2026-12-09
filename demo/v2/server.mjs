import { createServer } from 'node:http';
import { existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import {
  CATEGORIES, CLUSTER_TYPES, KINDS, LIMITS, QUEUES,
  briefFor, clusterSize, cutoff, indexPosts, ingest, linkRelated, pseudonym, refresh,
} from './bundle.mjs';
import { postSamples, queueSamples } from './samples.mjs';

const root = fileURLToPath(new URL('.', import.meta.url));
const DEMO_KEY = 'demo-only-pseudonym-key';
const assets = {
  '/': ['index.html', 'text/html'],
  '/app.js': ['app.js', 'text/javascript'],
  '/styles.css': ['styles.css', 'text/css'],
};

// 키 자체가 아니라 키로 만든 지문만 저장해, 키가 바뀌었는지 알아봅니다.
const keyId = key => pseudonym(key, 'key-id', 'fingerprint').slice(0, 8);

class RequestError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

function seed(key) {
  const base = cutoff(Date.now()) - 9 * 3600000;  // 밤사이: 전날 23:30 ~ 08:30 KST
  const at = minutes => new Date(base + minutes * 60000).toISOString();
  const state = {
    keyId: keyId(key), tickets: [], clusters: [], nextTicket: 1, nextCluster: 1,
    posts: indexPosts(postSamples.map(([minutes, subject, body]) => ({ createdAt: at(minutes), subject, body })), key),
  };
  for (const [minutes, subject, body] of [...queueSamples].sort((a, b) => a[0] - b[0])) {
    ingest(state, { subject, body, createdAt: at(minutes), sample: true }, key);
  }
  linkRelated(state);
  return state;
}

function validatedInput(input) {
  if (typeof input.subject !== 'string' || typeof input.body !== 'string' ||
      !input.subject.trim() || !input.body.trim() || input.subject.length > 180 || input.body.length > 5000) {
    throw new RequestError(400, '제목(180자 이내)과 본문(5,000자 이내)을 입력해 주세요.');
  }
  const time = input.createdAt === undefined ? Date.now() : Date.parse(input.createdAt);
  if (!Number.isFinite(time) || time > Date.now() + 60000) throw new RequestError(400, '접수 시각을 확인해 주세요.');
  return { subject: input.subject.trim(), body: input.body.trim(), createdAt: new Date(time).toISOString() };
}

const clone = value => structuredClone(value);
const ticketsOf = (state, cluster) => cluster.members.map(member => state.tickets.find(ticket => ticket.id === member.ticketId));

// 되돌리기용 스냅숏: 묶음과 그 구성 건의 상태
function snapshot(state, cluster) {
  return { cluster: clone(cluster), tickets: ticketsOf(state, cluster).map(clone) };
}

function restore(state, snap) {
  const index = state.clusters.findIndex(item => item.id === snap.cluster.id);
  state.clusters[index] = { ...snap.cluster, history: state.clusters[index].history, revision: state.clusters[index].revision };
  for (const saved of snap.tickets) {
    const at = state.tickets.findIndex(ticket => ticket.id === saved.id);
    state.tickets[at] = saved;
  }
  return state.clusters[index];
}

function splitOut(state, cluster, ticketId) {
  const ticket = state.tickets.find(item => item.id === ticketId);
  cluster.members = cluster.members.filter(member => member.ticketId !== ticketId);
  Object.assign(ticket, { clusterId: null, reason: 'split', status: 'pending', revision: 0, history: [], queue: cluster.queue, priority: 'medium' });
}

function reviewCluster(state, cluster, input) {
  if (cluster.revision !== input.revision) throw new RequestError(409, '이미 다른 검토가 반영되었습니다. 새로고침 후 다시 확인해 주세요.');
  const note = typeof input.note === 'string' ? input.note.slice(0, 300) : '';
  const before = snapshot(state, cluster);
  let action;
  if (input.action === 'split' && cluster.status === 'pending') {
    if (!cluster.members.some(member => member.ticketId === input.ticketId)) throw new RequestError(400, '묶음에 없는 건입니다.');
    if (cluster.members.length <= 2) throw new RequestError(400, '2건짜리 묶음은 쪼개는 대신 반려해 주세요.');
    splitOut(state, cluster, input.ticketId);
    refresh(state, cluster);
    action = input.ticketId + ' 묶음에서 빼기';
  } else if (input.action === 'approve' && cluster.status === 'pending') {
    const excluded = Array.isArray(input.excluded) ? input.excluded.filter(id => cluster.members.some(member => member.ticketId === id)) : [];
    if (cluster.members.length - excluded.length < 2) throw new RequestError(400, '2건 이상 남아야 묶음으로 승인할 수 있습니다.');
    // 큰 묶음: 무작위로 고른 건을 모두 열어 봐야 승인 (코드 규칙). 확인한 뒤 그 건을 빼는 것은 허용합니다.
    // 실패하면 서버가 복사본(draft)을 버리므로 상태는 바뀌지 않습니다.
    const checked = new Set(Array.isArray(input.checked) ? input.checked : []);
    if (clusterSize(cluster) >= LIMITS.bigCluster && !cluster.sample.every(id => checked.has(id))) {
      throw new RequestError(400, '큰 묶음입니다. 무작위로 고른 ' + cluster.sample.length + '건(' + cluster.sample.join(', ') + ')을 모두 열어 확인해 주세요.');
    }
    if (input.confirmed !== true) throw new RequestError(400, '되돌리기 어려운 조치임을 확인해 주세요.');
    for (const id of excluded) splitOut(state, cluster, id);
    if (excluded.length) refresh(state, cluster);
    cluster.status = 'approved';
    action = excluded.length ? excluded.length + '건 빼고 승인' : '승인';
  } else if (input.action === 'reject' && cluster.status === 'pending') {
    cluster.status = 'rejected';
    action = '반려';
  } else if (input.action === 'undo' && cluster.history.length) {
    const last = cluster.history.at(-1);
    if (last.action === '되돌리기') throw new RequestError(409, '이미 되돌렸습니다.');
    restore(state, last.snapshot);
    cluster = state.clusters.find(item => item.id === last.snapshot.cluster.id);
    action = '되돌리기';
  } else {
    throw new RequestError(409, '현재 상태에서 실행할 수 없는 작업입니다.');
  }
  cluster.revision += 1;
  cluster.history.push({ action, note, at: new Date().toISOString(), snapshot: before });
  linkRelated(state);
  return cluster;
}

function reviewSingle(ticket, input) {
  if (ticket.revision !== input.revision) throw new RequestError(409, '이미 다른 검토가 반영되었습니다. 새로고침 후 다시 확인해 주세요.');
  const note = typeof input.note === 'string' ? input.note.slice(0, 300) : '';
  const before = ticket.status;
  let action;
  if (input.action === 'approve' && ticket.status === 'pending') {
    ticket.status = 'approved';
    action = '처리 완료';
  } else if (input.action === 'reject' && ticket.status === 'pending') {
    ticket.status = 'rejected';
    action = '반려';
  } else if (input.action === 'undo' && ticket.status !== 'pending' && ticket.history.length) {
    ticket.status = ticket.history.at(-1).before;
    action = '되돌리기';
  } else {
    throw new RequestError(409, '현재 상태에서 실행할 수 없는 작업입니다.');
  }
  ticket.revision += 1;
  ticket.history.push({ action, note, before, at: new Date().toISOString() });
  return ticket;
}

// 화면으로 보낼 때 되돌리기용 스냅숏은 빼서 보냅니다.
const publicState = (state, extra = {}) => ({
  ...extra,
  tickets: state.tickets, posts: state.posts, keyId: state.keyId,
  clusters: state.clusters.map(cluster => ({ ...cluster, history: cluster.history.map(({ snapshot: _, ...entry }) => entry) })),
});

async function jsonBody(req) {
  if (req.headers['content-type']?.split(';')[0] !== 'application/json') throw new RequestError(415, 'JSON 요청이 필요합니다.');
  const chunks = [];
  let size = 0;
  for await (const chunk of req) {
    size += chunk.length;
    if (size > 100000) throw new RequestError(413, '입력 크기가 너무 큽니다.');
    chunks.push(chunk);
  }
  try {
    const data = JSON.parse(Buffer.concat(chunks).toString('utf8'));
    if (!data || typeof data !== 'object' || Array.isArray(data)) throw new Error();
    return data;
  } catch {
    throw new RequestError(400, '요청 형식을 확인해 주세요.');
  }
}

export async function createApp({ dataDir = join(root, '.triage-data'), key = process.env.PSEUDONYM_KEY || DEMO_KEY } = {}) {
  mkdirSync(dataDir, { recursive: true });
  const store = join(dataDir, 'state.json');
  let state = existsSync(store) ? JSON.parse(readFileSync(store, 'utf8')) : seed(key);
  // 키가 바뀌면 기존 가명과 맞지 않으므로 처음부터 다시 색인합니다.
  if (state.keyId !== (keyId(key))) state = seed(key);
  const save = () => {
    const temp = store + '.tmp';
    writeFileSync(temp, JSON.stringify(state, null, 2), { mode: 0o600 });
    renameSync(temp, store);
  };
  save();
  const meta = { categories: CATEGORIES, clusterTypes: CLUSTER_TYPES, kinds: KINDS, limits: LIMITS, queues: QUEUES, demoKey: key === DEMO_KEY };

  return createServer(async (req, res) => {
    const send = (status, payload) => {
      res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' });
      res.end(JSON.stringify(payload));
    };
    res.setHeader('Content-Security-Policy', "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'");
    res.setHeader('X-Content-Type-Options', 'nosniff');
    try {
      if (!/^(?:127\.0\.0\.1|localhost)(?::\d+)?$/.test(req.headers.host ?? '') || req.headers['sec-fetch-site'] === 'cross-site') {
        throw new RequestError(403, '로컬 데모 주소를 사용해 주세요.');
      }
      const path = new URL(req.url, 'http://localhost').pathname;
      const asset = Object.hasOwn(assets, path) ? assets[path] : null;
      if (req.method === 'GET' && asset) {
        const [file, type] = asset;
        res.writeHead(200, { 'Content-Type': type + '; charset=utf-8', 'Cache-Control': 'no-cache' });
        res.end(readFileSync(join(root, 'public', file)));
      } else if (req.method === 'GET' && path === '/api/state') {
        send(200, publicState(state, meta));
      } else if (req.method === 'GET' && path === '/api/brief') {
        send(200, briefFor(state));
      } else if (req.method === 'POST' && path === '/api/tickets') {
        const ticket = ingest(state, validatedInput(await jsonBody(req)), key);
        linkRelated(state);
        save();
        send(201, { ticketId: ticket.id, clusterId: ticket.clusterId, ...publicState(state) });
      } else if (req.method === 'POST' && path === '/api/reset') {
        state = seed(key);
        save();
        send(200, publicState(state));
      } else if (req.method === 'POST' && /^\/api\/clusters\/C-\d+\/review$/.test(path)) {
        const cluster = state.clusters.find(item => item.id === path.split('/')[3]);
        if (!cluster) throw new RequestError(404, '묶음을 찾을 수 없습니다.');
        const draft = clone(state);
        const updated = reviewCluster(draft, draft.clusters.find(item => item.id === cluster.id), await jsonBody(req));
        state = draft;
        save();
        send(200, { clusterId: updated.id, action: updated.history.at(-1).action, ...publicState(state) });
      } else if (req.method === 'POST' && /^\/api\/tickets\/T-\d+\/review$/.test(path)) {
        const ticket = state.tickets.find(item => item.id === path.split('/')[3]);
        if (!ticket || ticket.clusterId) throw new RequestError(404, '개별 검토 건을 찾을 수 없습니다.');
        const draft = clone(state);
        const updated = reviewSingle(draft.tickets.find(item => item.id === ticket.id), await jsonBody(req));
        state = draft;
        save();
        send(200, { ticketId: updated.id, action: updated.history.at(-1).action, ...publicState(state) });
      } else {
        throw new RequestError(404, '요청을 찾을 수 없습니다.');
      }
    } catch (error) {
      if (!res.headersSent && !res.destroyed) send(error.status ?? 500, { error: error.status ? error.message : '요청을 처리하지 못했습니다.' });
    }
  });
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const port = Number(process.env.PORT || 4174);
  const server = await createApp();
  server.listen(port, '127.0.0.1', () => console.log('묶음 트리아지 데모 (2차): http://127.0.0.1:' + server.address().port));
}
