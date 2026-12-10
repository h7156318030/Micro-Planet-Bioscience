// The first check that stops Biomni from answering (U1-1). Warnings are not failures and are not returned.
export type CheckRow = { id?: string; label: string; status: string; detail: string; fix?: string };

export function firstFailure<T extends CheckRow>(checks: T[]): T | null {
  return checks.find((c) => c.status === "fail") ?? null;
}
