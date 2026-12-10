"""묶음 구성과 조치 이력 저장, 묶음 쪼개기, 되돌리기 (SQLite).

에이전트 실행 결과(`logs/runs/<이름>.json`)를 불러와 사람이 검토한 상태를 쌓습니다.
- 실행 결과에는 마스킹·가명 처리된 값만 있으므로, 이 저장소에도 원래 값이 들어오지 않습니다.
- 조치는 "승인 기록"만 남깁니다. 실제 제재·발송·삭제는 하지 않습니다.
- 조치마다 바뀌기 전 상태를 함께 저장해, 되돌리기로 그대로 복원합니다.
- 사람 승인 규칙(큰 묶음의 무작위 확인, 되돌리기 어려운 조치의 확인)은 화면이 아니라 여기서 검사합니다.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from agent.rules import BIG_CLUSTER, RANDOM_CHECKS

DEFAULT_DB = Path(__file__).with_name("triage.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  id TEXT PRIMARY KEY, name TEXT, source TEXT, meta TEXT, loaded_at TEXT);
CREATE TABLE IF NOT EXISTS tickets (
  run TEXT, id TEXT, data TEXT, cluster_id TEXT, status TEXT, split_from TEXT,
  PRIMARY KEY (run, id));
CREATE TABLE IF NOT EXISTS posts (
  run TEXT, id TEXT, data TEXT, PRIMARY KEY (run, id));
CREATE TABLE IF NOT EXISTS clusters (
  run TEXT, id TEXT, data TEXT, status TEXT, draft TEXT, unreported TEXT,
  PRIMARY KEY (run, id));
CREATE TABLE IF NOT EXISTS opened (
  run TEXT, cluster_id TEXT, item_id TEXT, at TEXT, PRIMARY KEY (run, cluster_id, item_id));
CREATE TABLE IF NOT EXISTS actions (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, run TEXT, target TEXT, action TEXT, note TEXT,
  detail TEXT, before TEXT, at TEXT, undone INTEGER DEFAULT 0);
"""

PENDING, APPROVED, REJECTED = "pending", "approved", "rejected"
ACTION_KO = {"approve": "승인", "reject": "반려", "split": "묶음에서 빼기", "undo": "되돌리기"}


class ReviewError(ValueError):
    """사람 승인 규칙에 맞지 않는 요청. 화면에 그대로 보여 줍니다."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def run_id_of(path: Path) -> str:
    """실행 결과 파일 내용의 해시. 같은 결과를 다시 불러오면 같은 ID라 검토 상태가 이어집니다."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]


class Tracker:
    def __init__(self, path: Path | str = DEFAULT_DB):
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    # ── 불러오기 ─────────────────────────────────────
    def load_run(self, path: Path, reset: bool = False) -> str:
        """실행 결과를 불러옵니다. 이미 불러온 결과면 검토 상태를 유지합니다(reset=True면 처음 상태로)."""
        path = Path(path)
        result = json.loads(path.read_text(encoding="utf-8"))
        run = run_id_of(path)
        exists = self.db.execute("SELECT 1 FROM runs WHERE id=?", (run,)).fetchone()
        if exists and not reset:
            return run
        with self.db:
            for table in ("tickets", "posts", "clusters", "opened", "actions"):
                self.db.execute(f"DELETE FROM {table} WHERE run=?", (run,))
            self.db.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?)",
                            (run, result["meta"].get("name", path.stem), str(path),
                             json.dumps(result["meta"], ensure_ascii=False), _now()))
            for t in result["tickets"]:
                self.db.execute("INSERT INTO tickets VALUES (?,?,?,?,?,?)",
                                (run, t["ticket_id"], json.dumps(t, ensure_ascii=False), t.get("cluster_id"), PENDING, None))
            for pid, p in result.get("unreported_posts", {}).items():
                self.db.execute("INSERT INTO posts VALUES (?,?,?)", (run, pid, json.dumps(p, ensure_ascii=False)))
            for c in result["clusters"]:
                self.db.execute("INSERT INTO clusters VALUES (?,?,?,?,?,?)",
                                (run, c["id"], json.dumps(c, ensure_ascii=False), PENDING, c.get("draft"),
                                 json.dumps(c.get("unreported", []))))
        return run

    def runs(self) -> list[dict]:
        rows = self.db.execute("SELECT id, name, source, loaded_at FROM runs ORDER BY loaded_at DESC").fetchall()
        return [dict(r) for r in rows]

    # ── 읽기 ─────────────────────────────────────────
    def meta(self, run: str) -> dict:
        row = self.db.execute("SELECT meta FROM runs WHERE id=?", (run,)).fetchone()
        if not row:
            raise ReviewError(f"불러오지 않은 실행 결과입니다: {run}")
        return json.loads(row["meta"])

    def ticket(self, run: str, ticket_id: str) -> dict:
        row = self.db.execute("SELECT * FROM tickets WHERE run=? AND id=?", (run, ticket_id)).fetchone()
        if not row:
            raise ReviewError(f"없는 건입니다: {ticket_id}")
        return {**json.loads(row["data"]), "cluster_id": row["cluster_id"], "status": row["status"],
                "split_from": row["split_from"], "history": self.history(run, ticket_id)}

    def members(self, run: str, cluster_id: str) -> list[str]:
        rows = self.db.execute("SELECT id FROM tickets WHERE run=? AND cluster_id=? ORDER BY id", (run, cluster_id))
        return [r["id"] for r in rows]

    def opened(self, run: str, cluster_id: str) -> list[str]:
        rows = self.db.execute("SELECT item_id FROM opened WHERE run=? AND cluster_id=? ORDER BY at", (run, cluster_id))
        return [r["item_id"] for r in rows]

    def cluster(self, run: str, cluster_id: str) -> dict:
        row = self.db.execute("SELECT * FROM clusters WHERE run=? AND id=?", (run, cluster_id)).fetchone()
        if not row:
            raise ReviewError(f"없는 묶음입니다: {cluster_id}")
        data = json.loads(row["data"])
        members = self.members(run, cluster_id)
        unreported = json.loads(row["unreported"])
        cluster = {**data, "members": members, "unreported": unreported, "size": len(members) + len(unreported),
                   "original_size": data["size"], "status": row["status"], "draft": row["draft"], "history": self.history(run, cluster_id)}
        cluster["random_checks"] = self.random_checks(cluster)
        cluster["opened"] = self.opened(run, cluster_id)
        return cluster

    def random_checks(self, cluster: dict) -> list[str]:
        """무작위 확인 대상. 에이전트가 고른 건을 쓰되, 묶음에서 빠진 건은 지우고 모자라면 채웁니다.

        채울 때는 묶음 ID로 정해지는 순서를 써서, 새로고침해도 대상이 바뀌지 않게 합니다.
        큰 묶음 여부는 에이전트가 만든 처음 크기로 정합니다. 몇 건을 빼서 10건 미만으로 만들어도 확인은 남습니다.
        """
        if max(cluster["size"], cluster.get("original_size", 0)) < BIG_CLUSTER:
            return []
        items = cluster["members"] + cluster["unreported"]
        checks = [i for i in cluster.get("random_checks") or [] if i in items]
        rest = sorted((i for i in items if i not in checks),
                      key=lambda i: hashlib.sha256(f"{cluster['id']}:{i}".encode()).hexdigest())
        return checks + rest[: max(0, RANDOM_CHECKS - len(checks))]

    def history(self, run: str, target: str) -> list[dict]:
        rows = self.db.execute("SELECT seq, action, note, detail, at, undone FROM actions WHERE run=? AND target=? ORDER BY seq",
                               (run, target)).fetchall()
        return [{"seq": r["seq"], "action": r["action"], "action_ko": ACTION_KO.get(r["action"], r["action"]),
                 "note": r["note"], "detail": json.loads(r["detail"] or "{}"), "at": r["at"], "undone": bool(r["undone"])}
                for r in rows]

    def state(self, run: str) -> dict:
        tickets = [self.ticket(run, r["id"]) for r in
                   self.db.execute("SELECT id FROM tickets WHERE run=? ORDER BY id", (run,))]
        clusters = [self.cluster(run, r["id"]) for r in
                    self.db.execute("SELECT id FROM clusters WHERE run=? ORDER BY id", (run,))]
        posts = {r["id"]: json.loads(r["data"]) for r in self.db.execute("SELECT id, data FROM posts WHERE run=?", (run,))}
        return {"run": run, "meta": self.meta(run), "tickets": tickets, "clusters": clusters, "posts": posts}

    # ── 기록 ─────────────────────────────────────────
    def open_item(self, run: str, cluster_id: str, item_id: str) -> None:
        """묶음 안의 건(또는 미신고 글)을 열어 봤다는 기록. 큰 묶음 승인 조건에 씁니다."""
        cluster = self.cluster(run, cluster_id)
        if item_id not in cluster["members"] + cluster["unreported"]:
            raise ReviewError(f"{item_id}은(는) {cluster_id} 묶음에 없습니다.")
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO opened VALUES (?,?,?,?)", (run, cluster_id, item_id, _now()))

    def _snapshot(self, run: str, cluster_id: str | None, ticket_ids: list[str]) -> dict:
        snap: dict = {"tickets": {}}
        if cluster_id:
            row = self.db.execute("SELECT status, draft, unreported FROM clusters WHERE run=? AND id=?",
                                  (run, cluster_id)).fetchone()
            snap["cluster"] = {"id": cluster_id, "status": row["status"], "draft": row["draft"], "unreported": row["unreported"]}
        for t in ticket_ids:
            row = self.db.execute("SELECT cluster_id, status, split_from FROM tickets WHERE run=? AND id=?", (run, t)).fetchone()
            snap["tickets"][t] = dict(row)
        return snap

    def _restore(self, run: str, snap: dict) -> None:
        if "cluster" in snap:
            c = snap["cluster"]
            self.db.execute("UPDATE clusters SET status=?, draft=?, unreported=? WHERE run=? AND id=?",
                            (c["status"], c["draft"], c["unreported"], run, c["id"]))
        for t, row in snap["tickets"].items():
            self.db.execute("UPDATE tickets SET cluster_id=?, status=?, split_from=? WHERE run=? AND id=?",
                            (row["cluster_id"], row["status"], row["split_from"], run, t))

    def _log(self, run: str, target: str, action: str, note: str, detail: dict, before: dict) -> None:
        self.db.execute("INSERT INTO actions (run, target, action, note, detail, before, at) VALUES (?,?,?,?,?,?,?)",
                        (run, target, action, note or "", json.dumps(detail, ensure_ascii=False),
                         json.dumps(before, ensure_ascii=False), _now()))

    def review_cluster(self, run: str, cluster_id: str, action: str, *, note: str = "", confirmed: bool = False,
                       excluded: list[str] | None = None, ticket_id: str | None = None, draft: str | None = None) -> dict:
        """묶음 승인(일부 빼고 승인 포함), 반려, 한 건 빼기(쪼개기), 되돌리기."""
        if action == "undo":
            return self.undo(run, cluster_id)
        cluster = self.cluster(run, cluster_id)
        if action == "split":
            if cluster["status"] != PENDING:
                raise ReviewError("처리가 끝난 묶음입니다. 되돌린 뒤에 빼 주세요.")
            return self._exclude(run, cluster, [ticket_id] if ticket_id else [], note, action="split")
        if cluster["status"] != PENDING:
            raise ReviewError("이미 처리한 묶음입니다. 바꾸려면 먼저 되돌려 주세요.")
        if action == "reject":
            with self.db:
                before = self._snapshot(run, cluster_id, [])
                self.db.execute("UPDATE clusters SET status=? WHERE run=? AND id=?", (REJECTED, run, cluster_id))
                self._log(run, cluster_id, "reject", note, {}, before)
            return self.cluster(run, cluster_id)
        if action != "approve":
            raise ReviewError(f"알 수 없는 조치입니다: {action}")

        excluded = [i for i in (excluded or []) if i]
        unknown = [i for i in excluded if i not in cluster["members"] + cluster["unreported"]]
        if unknown:
            raise ReviewError(f"묶음에 없는 건은 뺄 수 없습니다: {', '.join(unknown)}")
        if len(excluded) >= len(cluster["members"]):
            raise ReviewError("처리 큐의 건을 모두 빼면 승인할 묶음이 남지 않습니다. 반려해 주세요.")
        # 사람 승인 규칙: 묶음 조치(제재·격리, 공지, 일괄 답변)는 모두 되돌리기 어려운 조치로 보고 확인을 받습니다.
        if not confirmed:
            raise ReviewError("되돌리기 어려운 조치임을 확인해 주세요.")
        # 큰 묶음: 무작위 확인 대상을 모두 열어 봐야 승인할 수 있습니다. 크기는 처음 크기 기준입니다(random_checks 참고).
        checks = cluster["random_checks"]
        missing = [i for i in checks if i not in cluster["opened"]]
        if missing:
            raise ReviewError(f"{BIG_CLUSTER}건 이상 묶음은 무작위로 고른 {len(checks)}건을 열어 봐야 승인할 수 있습니다. "
                              f"아직 열지 않은 건: {', '.join(missing)}")
        with self.db:
            before = self._snapshot(run, cluster_id, cluster["members"])
            if excluded:
                self._move_out(run, cluster, excluded)
            approved = [m for m in cluster["members"] if m not in excluded]
            final_draft = draft if draft is not None else cluster["draft"]
            self.db.execute("UPDATE clusters SET status=?, draft=? WHERE run=? AND id=?",
                            (APPROVED, final_draft, run, cluster_id))
            for m in approved:
                self.db.execute("UPDATE tickets SET status=? WHERE run=? AND id=?", (APPROVED, run, m))
            detail = {"조치": cluster["action"], "승인한 건": len(approved),
                      "승인한 미신고 글": len([p for p in cluster["unreported"] if p not in excluded]),
                      "뺀 건": excluded, "초안 수정": final_draft != cluster["draft"]}
            self._log(run, cluster_id, "approve", note, detail, before)
        return self.cluster(run, cluster_id)

    def _move_out(self, run: str, cluster: dict, items: list[str]) -> None:
        """건은 묶음에서 빼서 개별 검토로, 미신고 글은 묶음 목록에서만 지웁니다."""
        for i in items:
            if i in cluster["members"]:
                self.db.execute("UPDATE tickets SET cluster_id=NULL, split_from=?, status=? WHERE run=? AND id=?",
                                (cluster["id"], PENDING, run, i))
        posts = [p for p in cluster["unreported"] if p not in items]
        self.db.execute("UPDATE clusters SET unreported=? WHERE run=? AND id=?", (json.dumps(posts), run, cluster["id"]))

    def _exclude(self, run: str, cluster: dict, items: list[str], note: str, action: str) -> dict:
        if not items or any(i not in cluster["members"] + cluster["unreported"] for i in items):
            raise ReviewError("묶음에 있는 건을 골라 주세요.")
        if len([i for i in items if i in cluster["members"]]) >= len(cluster["members"]):
            raise ReviewError("마지막 건은 뺄 수 없습니다. 묶음을 반려해 주세요.")
        with self.db:
            before = self._snapshot(run, cluster["id"], [i for i in items if i in cluster["members"]])
            self._move_out(run, cluster, items)
            self._log(run, cluster["id"], action, note, {"뺀 건": items}, before)
        return self.cluster(run, cluster["id"])

    def review_ticket(self, run: str, ticket_id: str, action: str, *, note: str = "") -> dict:
        """개별 검토 건(보안, 결제·계정, 검토 큐, 단독 건, 묶음에서 뺀 건) 처리 완료, 반려, 되돌리기."""
        if action == "undo":
            return self.undo(run, ticket_id)
        ticket = self.ticket(run, ticket_id)
        if ticket["cluster_id"]:
            raise ReviewError("묶음에 들어 있는 건은 묶음 단위로 처리합니다. 따로 보려면 묶음에서 빼 주세요.")
        if ticket["status"] != PENDING:
            raise ReviewError("이미 처리한 건입니다. 바꾸려면 먼저 되돌려 주세요.")
        if action not in ("approve", "reject"):
            raise ReviewError(f"알 수 없는 조치입니다: {action}")
        with self.db:
            before = self._snapshot(run, None, [ticket_id])
            self.db.execute("UPDATE tickets SET status=? WHERE run=? AND id=?",
                            (APPROVED if action == "approve" else REJECTED, run, ticket_id))
            self._log(run, ticket_id, action, note, {"경로": ticket.get("route"), "조치": ticket.get("action")}, before)
        return self.ticket(run, ticket_id)

    def undo(self, run: str, target: str) -> dict:
        """대상의 마지막 조치를 취소하고, 그 조치 직전 상태로 복원합니다."""
        row = self.db.execute("SELECT seq, action, before FROM actions WHERE run=? AND target=? AND undone=0 "
                              "AND action != 'undo' ORDER BY seq DESC LIMIT 1", (run, target)).fetchone()
        if not row:
            raise ReviewError("되돌릴 조치가 없습니다.")
        before = json.loads(row["before"])
        # 되돌리는 사이 다른 조치로 바뀐 건이 있으면 덮어쓰지 않습니다(예: 빼낸 건을 따로 처리한 경우).
        for t in before["tickets"]:
            later = self.db.execute("SELECT 1 FROM actions WHERE run=? AND target=? AND seq>? AND undone=0 AND action!='undo'",
                                    (run, t, row["seq"])).fetchone()
            if later:
                raise ReviewError(f"{t}을(를) 그 뒤에 따로 처리했습니다. {t}의 처리부터 되돌려 주세요.")
        with self.db:
            self._restore(run, before)
            self.db.execute("UPDATE actions SET undone=1 WHERE seq=?", (row["seq"],))
            self._log(run, target, "undo", "", {"취소한 조치": ACTION_KO.get(row["action"], row["action"])}, {"tickets": {}})
        is_cluster = self.db.execute("SELECT 1 FROM clusters WHERE run=? AND id=?", (run, target)).fetchone()
        return self.cluster(run, target) if is_cluster else self.ticket(run, target)
