/** The standing permissions on the settings page: which ones a filter shows, and how many each place holds. Pure, so they can be tested. */

export type GrantFilter = "all" | "global" | "project" | "conversation";

/** The grants whose scope matches the filter ("all" keeps every one). */
export function filterGrants<T extends { scope: string }>(grants: T[], filter: GrantFilter): T[] {
  return filter === "all" ? grants : grants.filter((g) => g.scope === filter);
}

/** How many grants sit in each scope. */
export function grantScopeCounts(grants: { scope: string }[]): Record<Exclude<GrantFilter, "all">, number> {
  const counts = { global: 0, project: 0, conversation: 0 };
  for (const g of grants) {
    if (g.scope === "global" || g.scope === "project" || g.scope === "conversation") counts[g.scope] += 1;
  }
  return counts;
}
