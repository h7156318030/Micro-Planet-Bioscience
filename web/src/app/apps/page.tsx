import { redirect } from "next/navigation";

/** Remote MCP apps now live under Resource center -> Connections (MCP). */
export default function AppsRedirectPage() {
  redirect("/mounts?tab=mcp");
}
