import type { Metadata } from "next";
import { Inter, JetBrains_Mono, Noto_Sans_SC, Noto_Serif_SC, Source_Serif_4 } from "next/font/google";
import { WorkspaceBar } from "@/components/shell/workspace-bar";
import { SetupBanner } from "@/components/shell/setup-banner";
import { UpdateBanner } from "@/components/shell/update-banner";
import { FirstRun } from "@/components/shell/first-run";
import { AccessGate } from "@/components/shell/access-gate";
import { AccountGate } from "@/components/shell/account-gate";
import { ThemeSync } from "@/components/shell/theme-sync";
import { HideOnAgent } from "@/components/shell/hide-on-agent";
import { ProactiveAgent } from "@/components/assistant/proactive-agent";
import { I18nProvider } from "@/lib/i18n";
import { BOOT_SCRIPT } from "@/lib/theme";
import "./globals.css";
import "katex/dist/katex.min.css";  // formulas in answers and drafts (components/ui/markdown.tsx)

const inter = Inter({
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
  variable: "--font-inter",
  display: "swap",
});

const notoSansSC = Noto_Sans_SC({
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
  variable: "--font-noto-sc",
  display: "swap",
});

const sourceSerif = Source_Serif_4({
  subsets: ["latin"],
  weight: ["500", "600", "700"],
  variable: "--font-source-serif",
  display: "swap",
});

const notoSerifSC = Noto_Serif_SC({
  subsets: ["latin"],
  weight: ["500", "600", "700"],
  variable: "--font-noto-serif-sc",
  display: "swap",
});

const jetbrainsMono = JetBrains_Mono({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  variable: "--font-jetbrains",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Micro-Planet Bioscience workspace",
  description: "Local biomedical research & OS-level proactive agent workspace",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    // Browser extensions and auto-translate edit the DOM before React loads; that is not an app error.
    <html lang="en" className={`h-full antialiased ${inter.variable} ${notoSansSC.variable} ${sourceSerif.variable} ${notoSerifSC.variable} ${jetbrainsMono.variable}`} suppressHydrationWarning>
      <body className="flex h-full" suppressHydrationWarning>
        {/* S5-5: the look is set before the first paint, from the cached setting and the system (no flash of the wrong theme) */}
        <script dangerouslySetInnerHTML={{ __html: BOOT_SCRIPT }} />
        {/* Desktop launcher injects window.__MPB_API__ here when dynamic local ports are used */}
        <script src="/runtime-config.js" />
        <I18nProvider>
          <ThemeSync />
          <div className="relative z-10 flex h-full min-w-0 flex-1 flex-col">
            <HideOnAgent><FirstRun /></HideOnAgent>
            <AccessGate />
            <HideOnAgent><AccountGate /></HideOnAgent>
            <HideOnAgent><SetupBanner /></HideOnAgent>
            <HideOnAgent><UpdateBanner /></HideOnAgent>
            <HideOnAgent><WorkspaceBar /></HideOnAgent>
            <div className="min-h-0 flex-1">{children}</div>
          </div>
          {/* Proactive OS-level agent floating orb & live voice chat */}
          <ProactiveAgent />
        </I18nProvider>
      </body>
    </html>
  );
}
