// The context panel's numbers on the service's scale. Pure: type imports only, so web/tests can check it with `node --test`.
import type { LlmContext } from "@/lib/api";

/**
 * The parts one model call carries are counted here with a local tokenizer (o200k_base), and that count runs high: it is not the
 * model's own tokenizer, and it counts the JSON wrapper around each message. `k` scales every part, and the full history, to the input
 * the service reported, so the parts add up to what was reported. A ratio between the full history and the parts does not depend on
 * the scale, so the shortening is the same before and after.
 */
export function onReportedScale(context: LlmContext, reported: number): { k: number; counted: number } {
  const counted = context.system + context.tools + context.messages + context.tool_calls + context.tool_results;
  return { k: counted > 0 ? reported / counted : 1, counted };
}
