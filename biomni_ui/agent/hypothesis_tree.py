"""Best-First Tree Search (BFTS) Hypothesis Engine (M6).

Lets biomedical research tasks branch 2-4 competing hypotheses, attach empirical
evidence / refutations, prune dead ends, and surface the strongest evidence path.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any


@dataclass
class HypothesisNode:
    id: str
    parent_id: str | None
    statement: str
    depth: int = 0
    evidence_score: float = 0.5
    novelty_score: float = 0.5
    feasibility_score: float = 0.5
    refuted: bool = False
    pruned: bool = False
    evidence_refs: list[str] = field(default_factory=list)
    notes: str = ""
    children: list[str] = field(default_factory=list)

    @property
    def score(self) -> float:
        if self.refuted:
            return -1.0
        return round(0.55 * self.evidence_score + 0.25 * self.feasibility_score + 0.20 * self.novelty_score, 4)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "parent_id": self.parent_id,
            "statement": self.statement,
            "depth": self.depth,
            "score": self.score,
            "evidence_score": self.evidence_score,
            "novelty_score": self.novelty_score,
            "feasibility_score": self.feasibility_score,
            "refuted": self.refuted,
            "pruned": self.pruned,
            "evidence_refs": list(self.evidence_refs),
            "notes": self.notes,
            "children": list(self.children),
        }


class HypothesisTree:
    def __init__(self, root_question: str, *, max_branch: int = 4, max_depth: int = 4, prune_threshold: float = 0.28) -> None:
        self.root_id = "h_root"
        self.max_branch = max(2, min(max_branch, 6))
        self.max_depth = max(1, min(max_depth, 8))
        self.prune_threshold = prune_threshold
        self.nodes: dict[str, HypothesisNode] = {
            self.root_id: HypothesisNode(id=self.root_id, parent_id=None, statement=root_question.strip(), depth=0)
        }

    def branch(
        self,
        parent_id: str,
        statement: str,
        *,
        evidence_score: float = 0.5,
        novelty_score: float = 0.5,
        feasibility_score: float = 0.5,
        evidence_refs: list[str] | None = None,
        notes: str = "",
    ) -> HypothesisNode:
        if parent_id not in self.nodes:
            raise KeyError(f"Unknown parent node: {parent_id}")
        parent = self.nodes[parent_id]
        if parent.depth >= self.max_depth:
            raise ValueError(f"Max hypothesis depth ({self.max_depth}) reached")
        if len(parent.children) >= self.max_branch:
            raise ValueError(f"Max branch factor ({self.max_branch}) reached on {parent_id}")
        nid = f"h_{uuid.uuid4().hex[:8]}"
        node = HypothesisNode(
            id=nid,
            parent_id=parent_id,
            statement=statement.strip(),
            depth=parent.depth + 1,
            evidence_score=max(0.0, min(1.0, float(evidence_score))),
            novelty_score=max(0.0, min(1.0, float(novelty_score))),
            feasibility_score=max(0.0, min(1.0, float(feasibility_score))),
            evidence_refs=list(evidence_refs or []),
            notes=notes,
        )
        self.nodes[nid] = node
        parent.children.append(nid)
        return node

    def refute(self, node_id: str, reason: str = "") -> None:
        node = self.nodes[node_id]
        node.refuted = True
        node.pruned = True
        if reason:
            node.notes = f"{node.notes} | REFUTED: {reason}".strip(" |")

    def prune_low_scoring(self) -> list[str]:
        pruned: list[str] = []
        for nid, node in self.nodes.items():
            if nid == self.root_id or node.pruned:
                continue
            if node.score < self.prune_threshold:
                node.pruned = True
                pruned.append(nid)
        return pruned

    def select_next(self) -> HypothesisNode | None:
        """Best-first selection: highest-scoring unpruned leaf under max_depth."""
        candidates = [
            n for n in self.nodes.values()
            if not n.pruned and not n.refuted and not n.children and n.depth < self.max_depth
        ]
        if not candidates:
            return None
        candidates.sort(key=lambda n: (-n.score, n.depth, n.id))
        return candidates[0]

    def best_path(self) -> list[HypothesisNode]:
        active = [n for nid, n in self.nodes.items() if nid != self.root_id and not n.refuted and not n.pruned]
        if not active:
            return [self.nodes[self.root_id]]
        best = max(active, key=lambda n: (n.score, n.depth))
        path: list[HypothesisNode] = []
        cur: HypothesisNode | None = best
        while cur is not None:
            path.append(cur)
            cur = self.nodes.get(cur.parent_id) if cur.parent_id else None
        path.reverse()
        return path

    def to_dict(self) -> dict[str, Any]:
        return {
            "root_id": self.root_id,
            "max_branch": self.max_branch,
            "max_depth": self.max_depth,
            "prune_threshold": self.prune_threshold,
            "nodes": [n.to_dict() for n in self.nodes.values()],
            "best_path": [n.id for n in self.best_path()],
        }

    def render_markdown(self) -> str:
        lines = ["### Hypothesis Evidence Tree (BFTS)"]
        best_ids = {n.id for n in self.best_path()}

        def _walk(nid: str, indent: int) -> None:
            n = self.nodes[nid]
            prefix = "  " * indent
            badge = " [REFUTED]" if n.refuted else (" [PRUNED]" if n.pruned else (" *" if nid in best_ids and nid != self.root_id else ""))
            refs = f" ({', '.join(n.evidence_refs[:3])})" if n.evidence_refs else ""
            lines.append(f"{prefix}- **{n.id}** (score `{n.score:.2f}`){badge}: {n.statement}{refs}")
            for cid in n.children:
                _walk(cid, indent + 1)

        _walk(self.root_id, 0)
        return "\n".join(lines)
