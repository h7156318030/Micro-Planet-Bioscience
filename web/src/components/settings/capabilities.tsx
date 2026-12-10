"use client";

import { useI18n } from "@/lib/i18n";

// What the agent can do, split by where a researcher looks for it: the tools on the agent page, what is remembered on the memory page,
// and the proactive agent on its own page. Each part sits behind a "?" (see Help in ui.tsx).

export type CapabilityGroup = { title: string; items: string[] };

export const TOOL_CAPABILITIES: CapabilityGroup[] = [
  {
    title: "Work it does with tools",
    items: [
      "Runs code and commands in a persistent Python session and a shell, and keeps the files it makes in the task's folder.",
      "Searches the web and reads the pages it finds, with each source cited.",
      "Queries about 2,700 maintained professional databases and Biomni's specialist functions, found by keyword and called directly.",
      "Searches and reads your file libraries and paper library, and saves papers to them.",
      "Calls the MCP servers and PaperQA you have connected, and looks at pictures with the picture model you choose.",
      "Works on a device you have added (an SSH machine) and, when allowed, on the browser and the desktop.",
    ],
  },
  {
    title: "How it plans and divides work",
    items: [
      "Writes a checklist for a multi-step job and keeps it current as each step finishes.",
      "Starts sub-agents for independent parts; they run side by side with the main work, up to the number you set.",
      "Asks you a question when a choice is yours to make, rather than guessing.",
      "Loads a skill's full method by keyword when a specialist analysis calls for one.",
    ],
  },
];

export const MEMORY_CAPABILITIES: CapabilityGroup[] = [
  {
    title: "What it remembers",
    items: [
      "Uses the notes you approved for the project and for all projects.",
      "Suggests new notes and profile details; nothing is kept until you approve it.",
    ],
  },
];

export const PROACTIVE_CAPABILITIES: CapabilityGroup[] = [
  {
    title: "The proactive agent",
    items: [
      "Answers the chat with the same tools, skills and databases as a task, in the project of the chat.",
      "Reads and changes the project's plan (goals, milestones, tasks and progress) and starts, follows, steers or stops the project's tasks.",
      "Works in the background between your messages: it watches overdue work and stuck tasks and reports them in the chat.",
    ],
  },
];

/** The groups as lists, each item in the user's language. */
export function CapabilityList({ groups }: { groups: CapabilityGroup[] }) {
  const { t } = useI18n();
  return (
    <div className="space-y-4">
      {groups.map((c) => (
        <div key={c.title}>
          <p className="text-sm font-medium text-ink">{t(c.title)}</p>
          <ul className="mt-1 list-disc space-y-1 pl-5 text-sm leading-relaxed text-soft">
            {c.items.map((item) => (
              <li key={item}>{t(item)}</li>
            ))}
          </ul>
        </div>
      ))}
    </div>
  );
}
