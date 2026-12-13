import type { Metadata } from "next";

// The chat of the proactive agent in a window of its own: the floating ball on the desktop (biomni_ui/companion.py) opens this page as an app window. The page draws
// nothing itself: components/assistant/proactive-agent.tsx sees the address and fills the window with the same chat that is in the workspace.
// The desktop ball finds the window by this title, so it is not translated.
export const metadata: Metadata = { title: "Micro-Planet Bioscience Agent" };

export default function AgentWindow() {
  return <div className="h-full" />;
}
