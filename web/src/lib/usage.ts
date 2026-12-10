// What a task's model calls used, for the line under its answer: how many requests went to the model, and the tokens they sent and received.

type Call = { type: string; model?: string; input_tokens?: number | null; output_tokens?: number | null };

/** A count of tokens in a short form: 812, 14.3k, 2.46M. */
export function tokenShort(n: number): string {
  if (!Number.isFinite(n) || n <= 0) return "0";
  if (n < 1000) return String(Math.round(n));
  if (n < 1_000_000) return `${(n / 1000).toFixed(n < 10_000 ? 1 : 0)}k`;
  return `${(n / 1_000_000).toFixed(2)}M`;
}

/** The totals of a task's model calls: the number of requests, the input and output tokens of all of them, and the model of the last one. */
export function usageTotals(events: Call[]): { requests: number; input: number; output: number; model: string } {
  const calls = events.filter((e) => e.type === "llm");
  return {
    requests: calls.length,
    input: calls.reduce((n, c) => n + (c.input_tokens ?? 0), 0),
    output: calls.reduce((n, c) => n + (c.output_tokens ?? 0), 0),
    model: calls.length ? String(calls[calls.length - 1].model ?? "") : "",
  };
}

/** The short line: the model, the number of its requests, and the input and output tokens. Empty when the task made no model call. */
export function usageSummary(
  events: Call[],
  labels: { requests: (n: number) => string; input: (tokens: string) => string; output: (tokens: string) => string },
): string {
  const u = usageTotals(events);
  if (!u.requests) return "";
  return [u.model, labels.requests(u.requests), labels.input(tokenShort(u.input)), labels.output(tokenShort(u.output))].filter(Boolean).join(" · ");
}
