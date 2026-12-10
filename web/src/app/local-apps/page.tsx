import { redirect } from "next/navigation";

/** The programs on this computer are one tab of the resource center now: this old address goes there. */
export default function LocalAppsPage() {
  redirect("/mounts?tab=apps");
}
