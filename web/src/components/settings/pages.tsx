"use client";

import { useI18n } from "@/lib/i18n";
import { useUrlTab, Tabs } from "@/components/settings/ui";
import { ModelsSection } from "@/components/settings/models-section";
import { ModelRolesSection } from "@/components/settings/model-roles-section";
import { EvalBenchCard } from "@/components/settings/evalbench-card";
import { AgentSection, ClearConversationsCard, DataSection, DatasetLicenceCard, LocalPathsCard, UsageSection } from "@/components/settings/other-sections";
import { MemorySettingsSection } from "@/components/settings/memory-settings";
import { ActionTierCard, AutomaticReviewCard } from "@/components/settings/prefs-sections";
import { UpdateSection } from "@/components/settings/update-section";
import { DiagnosticsSection } from "@/components/settings/diagnostics-section";
import { StorageCard } from "@/components/settings/storage-card";
import { StandingPermissionsCard } from "@/components/settings/standing-permissions-card";
import { DefaultModeCard } from "@/components/settings/default-mode-card";
import { RuntimeSection } from "@/components/settings/runtime-section";
import { InterpretersCard } from "@/components/settings/interpreters-card";
import { RCard } from "@/components/settings/r-card";
import { TokenUsageCard } from "@/components/settings/token-usage-card";
import { AgentFrameworkCard } from "@/components/settings/agent-framework-card";
import { VersionHistoryCard } from "@/components/settings/version-history-card";
import { ReviewLogCard } from "@/components/settings/review-log-card";
import { QualityCard } from "@/components/settings/quality-card";
import { ToolCatalogCard } from "@/components/settings/tool-catalog-card";

/** Models, in the order a person sets them up: where they come from, add the ones wanted, the installed ones, then the helper models. */
export function ModelsPage() {
  const { t } = useI18n();
  const [tab, setTab] = useUrlTab(["add", "installed", "scene", "benchmark"] as const, "installed");
  return (
    <div className="space-y-4">
      <Tabs
        label={t("Models")}
        value={tab}
        onChange={setTab}
        options={[
          { id: "add", label: t("Add models") },
          { id: "installed", label: t("Model selection") },
          { id: "scene", label: t("Auxiliary model selection") },
          { id: "benchmark", label: t("Benchmark") },
        ]}
      />
      {tab === "benchmark" ? (
        <EvalBenchCard />
      ) : tab === "scene" ? (
        <ModelRolesSection />
      ) : tab === "add" ? (
        <>
          {/* the sources (sign-in, keys, addresses) come first, then the models that can be added */}
          <ModelsSection part="sources" />
          <ModelsSection part="add" />
        </>
      ) : (
        <ModelsSection part="installed" />
      )}
    </div>
  );
}

/** Agent: the tools and the browser and computer it may use, and the answer review. */
export function AgentPage() {
  const { t } = useI18n();
  const [tab, setTab] = useUrlTab(["framework", "tools", "catalog", "review"] as const, "framework");
  return (
    <div className="space-y-4">
      <Tabs
        label={t("Agent")}
        value={tab}
        onChange={setTab}
        options={[
          { id: "framework", label: t("Agent framework") },
          { id: "tools", label: t("Tools and browser") },
          { id: "catalog", label: t("Tool catalog") },
          { id: "review", label: t("Answer review") },
        ]}
      />
      {tab === "framework" && <AgentFrameworkCard />}
      {tab === "tools" && <AgentSection />}
      {tab === "catalog" && <ToolCatalogCard />}
      {tab === "review" && <AutomaticReviewCard />}
    </div>
  );
}

/** Memory: what is remembered, how memory behaves, and what the projects have done. */
export function MemoryPage() {
  const { t } = useI18n();
  const [tab, setTab] = useUrlTab(["notes", "behaviour", "work"] as const, "notes");
  return (
    <div className="space-y-4">
      <Tabs
        label={t("Memory")}
        value={tab}
        onChange={setTab}
        options={[
          { id: "notes", label: t("Things to remember") },
          { id: "behaviour", label: t("Memory settings") },
          { id: "work", label: t("Project history") },
        ]}
      />
      <MemorySettingsSection part={tab} />
    </div>
  );
}

/** Data and privacy: what is kept on this computer, clearing it, and which datasets the agent may use. */
export function DataPage() {
  const { t } = useI18n();
  const [tab, setTab] = useUrlTab(["stored", "clear", "licence"] as const, "stored");
  return (
    <div className="space-y-4">
      <Tabs
        label={t("Data and privacy")}
        value={tab}
        onChange={setTab}
        options={[
          { id: "stored", label: t("Stored data") },
          { id: "clear", label: t("Clear conversations") },
          { id: "licence", label: t("Dataset licence") },
        ]}
      />
      {tab === "stored" && (
        <>
          <StorageCard />
          <DataSection />
          <VersionHistoryCard />
          <LocalPathsCard />
        </>
      )}
      {tab === "clear" && <ClearConversationsCard />}
      {tab === "licence" && <DatasetLicenceCard />}
    </div>
  );
}

/** Notebook runtime: what the program is doing now, and the Python the notebook runs on. */
export function RuntimePage() {
  const { t } = useI18n();
  const [tab, setTab] = useUrlTab(["status", "python", "r"] as const, "status");
  return (
    <div className="space-y-4">
      <Tabs
        label={t("Notebook runtime")}
        value={tab}
        onChange={setTab}
        options={[
          { id: "status", label: t("Status") },
          { id: "python", label: t("Python") },
          { id: "r", label: t("R") },
        ]}
      />
      {tab === "status" && <RuntimeSection />}
      {tab === "python" && <InterpretersCard />}
      {tab === "r" && <RCard />}
    </div>
  );
}

/** Usage: the tasks and code runs, and the tokens used. */
export function UsagePage() {
  const { t } = useI18n();
  const [tab, setTab] = useUrlTab(["tasks", "tokens", "quality"] as const, "tasks");
  return (
    <div className="space-y-4">
      <Tabs
        label={t("Usage")}
        value={tab}
        onChange={setTab}
        options={[
          { id: "tasks", label: t("Tasks") },
          { id: "tokens", label: t("Tokens") },
          { id: "quality", label: t("Quality") },
        ]}
      />
      {tab === "tasks" && <UsageSection />}
      {tab === "tokens" && <TokenUsageCard />}
      {tab === "quality" && <QualityCard />}
    </div>
  );
}

/** General: the updates, the diagnostics and the storage, one at a time. */
export function GeneralPage() {
  const { t } = useI18n();
  const [tab, setTab] = useUrlTab(["updates", "diagnostics"] as const, "updates");
  return (
    <div className="space-y-4">
      <Tabs
        label={t("General")}
        value={tab}
        onChange={setTab}
        options={[
          { id: "updates", label: t("Updates") },
          { id: "diagnostics", label: t("Diagnostics") },
        ]}
      />
      {tab === "updates" && <UpdateSection />}
      {tab === "diagnostics" && <DiagnosticsSection />}
    </div>
  );
}

/** Permissions: the default task mode for new sessions, and the permissions remembered so far. */
export function PermissionsPage() {
  const { t } = useI18n();
  const [tab, setTab] = useUrlTab(["defaults", "remembered", "records"] as const, "defaults");
  return (
    <div className="space-y-4">
      <Tabs
        label={t("Permissions")}
        value={tab}
        onChange={setTab}
        options={[
          { id: "defaults", label: t("Default mode") },
          { id: "remembered", label: t("Remembered permissions") },
          { id: "records", label: t("Code review records") },
        ]}
      />
      {tab === "defaults" && (
        <>
          <DefaultModeCard />
          <ActionTierCard />
        </>
      )}
      {tab === "remembered" && <StandingPermissionsCard />}
      {tab === "records" && <ReviewLogCard />}
    </div>
  );
}
