/** The page one level above a page, for the Back button of the module bar: a sub-page goes to the page it hangs under; a module's own page goes to the tasks.
 *  `null` means "no fixed parent" (the caller goes one page back in the history instead). */
/** The task page (the workspace on a new or open task), never the project list: the Back button goes no higher than this. */
export const TASKS = "/?task=1";

export function parentPage(path: string, search: string): string | null {
  const q = new URLSearchParams(search);
  if (path === "/apps") return "/mounts?tab=mcp";
  if (path === "/local-apps") return "/mounts?tab=apps";
  if (path === "/skills") {
    const cat = q.get("cat") || "skills";
    if (cat === "skills") return "/mounts?tab=skills";
    if (cat === "database") return "/mounts?tab=connectors";
    return TASKS;
  }
  if (path.startsWith("/papers")) return "/knowledge";
  if (path === "/library") return "/mounts?tab=skills";
  if (["/files", "/project", "/knowledge", "/mounts", "/schedules", "/pipelines", "/notebook", "/projects"].includes(path)) return TASKS;
  return null;
}
