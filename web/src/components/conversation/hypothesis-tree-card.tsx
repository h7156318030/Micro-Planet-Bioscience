"use client";

import { useMemo, useState } from "react";
import { Markdown } from "@/components/ui/markdown";
import { useI18n } from "@/lib/i18n";

export type HypothesisTreeNode = {
  id: string;
  parent_id: string | null;
  statement: string;
  depth?: number;
  score: number;
  evidence_score?: number;
  novelty_score?: number;
  feasibility_score?: number;
  refuted?: boolean;
  pruned?: boolean;
  evidence_refs?: string[];
  notes?: string;
  children?: string[];
};

export type HypothesisTreeData = {
  root_id?: string;
  max_branch?: number;
  max_depth?: number;
  prune_threshold?: number;
  nodes?: HypothesisTreeNode[];
  best_path?: string[];
};

export function HypothesisTreeCard({
  tree,
  markdown,
}: {
  tree: HypothesisTreeData | Record<string, unknown>;
  markdown?: string;
}) {
  const { t } = useI18n();
  const [showMarkdown, setShowMarkdown] = useState(false);

  const data = tree as HypothesisTreeData;
  const nodes = useMemo(() => (Array.isArray(data?.nodes) ? data.nodes : []), [data]);
  const rootId = typeof data?.root_id === "string" && data.root_id ? data.root_id : nodes[0]?.id ?? "h_root";
  const bestSet = useMemo(
    () => new Set(Array.isArray(data?.best_path) ? data.best_path : []),
    [data],
  );

  const ordered = useMemo(() => {
    const byId = new Map<string, HypothesisTreeNode>();
    for (const n of nodes) byId.set(n.id, n);
    const out: Array<{ node: HypothesisTreeNode; level: number }> = [];
    const seen = new Set<string>();

    const walk = (id: string, level: number) => {
      if (seen.has(id)) return;
      const node = byId.get(id);
      if (!node) return;
      seen.add(id);
      out.push({ node, level });
      for (const cid of node.children ?? []) walk(cid, level + 1);
    };

    walk(rootId, 0);
    for (const n of nodes) {
      if (!seen.has(n.id)) out.push({ node: n, level: n.depth ?? 0 });
    }
    return out;
  }, [nodes, rootId]);

  const activeCount = nodes.filter((n) => n.id !== rootId && !n.refuted && !n.pruned).length;
  const refutedCount = nodes.filter((n) => n.refuted).length;
  const prunedCount = nodes.filter((n) => !n.refuted && n.pruned).length;

  return (
    <section className="rounded-xl border border-line bg-card p-3.5 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="rounded bg-accent-soft px-2 py-0.5 text-xs font-medium text-accent">
            {t("Hypothesis Tree (BFTS)")}
          </span>
          <span className="text-xs text-soft">
            {t("{n} active", { n: activeCount })}
            {refutedCount > 0 ? ` · ${t("{n} refuted", { n: refutedCount })}` : ""}
            {prunedCount > 0 ? ` · ${t("{n} pruned", { n: prunedCount })}` : ""}
          </span>
        </div>
        {markdown && (
          <button
            type="button"
            onClick={() => setShowMarkdown((v) => !v)}
            className="text-xs text-soft hover:text-accent"
          >
            {showMarkdown ? t("Tree view") : t("Markdown view")}
          </button>
        )}
      </div>

      {showMarkdown && markdown ? (
        <div className="mt-2.5 border-t border-line pt-2.5 text-xs">
          <Markdown>{markdown}</Markdown>
        </div>
      ) : ordered.length > 0 ? (
        <ul className="mt-3 space-y-2">
          {ordered.map(({ node, level }) => {
            const isRoot = node.id === rootId;
            const isBest = !isRoot && bestSet.has(node.id) && !node.refuted && !node.pruned;
            const isRefuted = Boolean(node.refuted);
            const isPruned = Boolean(node.pruned && !node.refuted);
            const refs = Array.isArray(node.evidence_refs) ? node.evidence_refs : [];

            return (
              <li
                key={node.id}
                style={{ marginLeft: `${Math.min(level, 4) * 16}px` }}
                className={`rounded-lg border px-3 py-2 ${
                  isBest
                    ? "border-accent/60 bg-accent-soft/30"
                    : isRefuted
                      ? "border-warn/40 bg-warn/5"
                      : isPruned
                        ? "border-line bg-surface/60 opacity-75"
                        : "border-line bg-paper"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="rounded bg-codebg px-1.5 py-0.5 font-mono text-[11px] text-soft">
                      {node.id}
                    </span>
                    {!isRoot && (
                      <span className="rounded bg-surface px-1.5 py-0.5 font-mono text-[11px] text-ink">
                        {t("Score")}: {typeof node.score === "number" ? node.score.toFixed(2) : String(node.score ?? "")}
                      </span>
                    )}
                    {isBest && (
                      <span className="rounded-full bg-accent/15 px-2 py-0.5 text-[10px] font-medium text-accent">
                        {t("Best path")}
                      </span>
                    )}
                    {isRefuted && (
                      <span className="rounded-full bg-warn/15 px-2 py-0.5 text-[10px] font-medium text-warn">
                        REFUTED
                      </span>
                    )}
                    {isPruned && (
                      <span className="rounded-full bg-codebg px-2 py-0.5 text-[10px] font-medium text-soft">
                        PRUNED
                      </span>
                    )}
                  </div>
                  {!isRoot &&
                    typeof node.evidence_score === "number" &&
                    typeof node.feasibility_score === "number" &&
                    typeof node.novelty_score === "number" && (
                      <span className="text-[11px] text-soft">
                        E {node.evidence_score.toFixed(2)} · F {node.feasibility_score.toFixed(2)} · N{" "}
                        {node.novelty_score.toFixed(2)}
                      </span>
                    )}
                </div>

                <p className={`mt-1 text-xs leading-relaxed ${isRefuted || isPruned ? "text-soft line-through" : "text-ink"}`}>
                  {node.statement}
                </p>

                {refs.length > 0 && (
                  <div className="mt-1.5 flex flex-wrap gap-1">
                    {refs.map((ref, idx) => (
                      <span
                        key={`${node.id}-ref-${idx}`}
                        className="rounded border border-line bg-card px-1.5 py-0.5 text-[10px] text-soft"
                      >
                        {ref}
                      </span>
                    ))}
                  </div>
                )}

                {node.notes && <p className="mt-1 text-[11px] text-soft">{node.notes}</p>}
              </li>
            );
          })}
        </ul>
      ) : markdown ? (
        <div className="mt-2.5 text-xs">
          <Markdown>{markdown}</Markdown>
        </div>
      ) : (
        <p className="mt-2 text-xs text-soft">{t("No hypotheses recorded yet.")}</p>
      )}
    </section>
  );
}
