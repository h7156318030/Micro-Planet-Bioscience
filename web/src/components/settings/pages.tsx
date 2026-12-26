"use client";

import { useI18n } from "@/lib/i18n";
import { useUrlTab, Tabs } from "@/components/settings/ui";
import { ModelsSection } from "@/components/settings/models-section";
import { ModelRolesSection } from "@/components/settings/model-roles-section";
import { EvalBenchCard } from "@/components/settings/evalbench-card";
import { KiloQuickCard } from "@/components/settings/kilo-quick-card";
import { OsOperatorCard } from "@/components/settings/os-operator-card";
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
import { VersionHistoryCard } from "@/components/settings/version-history-card";
import { ReviewLogCard } from "@/components/settings/review-log-card";
import { ToolCatalogCard } from "@/components/settings/tool-catalog-card";
import { ArchiveSection } from "@/components/settings/archive-section";
import { NotificationsCard } from "@/components/settings/notifications-card";
import { BioHubSettingsCard } from "@/components/settings/bio-hub-settings";
import { ComponentsCard } from "@/components/settings/components-card";
import { OptionalCard } from "@/components/settings/optional-card";
import { AccountCard } from "@/components/settings/account-card";
import { ProfileCard } from "@/components/settings/profile-card";
import { PersonalizationSection } from "@/components/settings/prefs-sections";

/** Models: one-click Kilo Auto-Best free setup, active selection, provider keys, Bio-Model Hub endpoints, auxiliary roles, and benchmark. */
export function ModelsPage() {
  const { t } = useI18n();
  const [tab, setTab] = useUrlTab(["installed", "add", "biohub", "scene", "benchmark"] as const, "installed");
  return (
    <div className="space-y-4">
      <Tabs
        label={t("Models")}
        value={tab}
        onChange={setTab}
        options={[
          { id: "installed", label: t("Model selection") },
          { id: "add", label: t("Add models") },
          { id: "biohub", label: t("Bio-Model Hub") },
          { id: "scene", label: t("Auxiliary model selection") },
          { id: "benchmark", label: t("Benchmark") },
        ]}
      />
      {tab === "benchmark" ? (
        <EvalBenchCard />
      ) : tab === "scene" ? (
        <ModelRolesSection />
      ) : tab === "biohub" ? (
        <BioHubSettingsCard />
      ) : tab === "add" ? (
        <>
          <ModelsSection part="sources" />
          <ModelsSection part="add" />
        </>
      ) : (
        <>
          <KiloQuickCard />
          <ModelsSection part="installed" />
        </>
      )}
    </div>
  );
}

/** Agent: browser/computer control tools, tool catalog, and automatic answer/citation review (dead external CLI stubs removed). */
export function AgentPage() {
  const { t } = useI18n();
  const [tab, setTab] = useUrlTab(["tools", "review", "catalog"] as const, "tools");
  return (
    <div className="space-y-4">
      <Tabs
        label={t("Agent")}
        value={tab}
        onChange={setTab}
        options={[
          { id: "tools", label: t("Core switches") },
          { id: "review", label: t("Answer review") },
          { id: "catalog", label: t("Tool catalog") },
        ]}
      />
      {tab === "tools" && <AgentSection />}
      {tab === "review" && <AutomaticReviewCard />}
      {tab === "catalog" && <ToolCatalogCard />}
    </div>
  );
}

/** Memory: notes, dream consolidation & recall settings, and project work log. */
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

/** Consolidated System & Data page: Performance & Diagnostics, Updates & Alerts, Python/R Runtime, Packages & Components, Usage, and Stored Data. */
export function GeneralPage() {
  const { t } = useI18n();
  const [tab, setTab] = useUrlTab(["diagnostics", "updates", "runtime", "packages", "usage", "data"] as const, "diagnostics");
  return (
    <div className="space-y-4">
      <Tabs
        label={t("System & Data")}
        value={tab}
        onChange={setTab}
        options={[
          { id: "diagnostics", label: t("Diagnostics") },
          { id: "updates", label: t("Updates") },
          { id: "runtime", label: t("Notebook runtime") },
          { id: "packages", label: t("Packages & components") },
          { id: "usage", label: t("Usage") },
          { id: "data", label: t("Stored data") },
        ]}
      />
      {tab === "diagnostics" && <DiagnosticsSection />}
      {tab === "updates" && (
        <div className="space-y-4">
          <UpdateSection />
          <NotificationsCard />
        </div>
      )}
      {tab === "runtime" && (
        <div className="space-y-4">
          <RuntimeSection />
          <InterpretersCard />
          <RCard />
        </div>
      )}
      {tab === "packages" && (
        <div className="space-y-4">
          <ComponentsCard />
          <OptionalCard />
        </div>
      )}
      {tab === "usage" && (
        <div className="space-y-4">
          <UsageSection />
          <TokenUsageCard />
        </div>
      )}
      {tab === "data" && (
        <div className="space-y-4">
          <StorageCard />
          <DataSection />
          <VersionHistoryCard />
          <LocalPathsCard />
          <ArchiveSection />
          <ClearConversationsCard />
          <DatasetLicenceCard />
        </div>
      )}
    </div>
  );
}

/** Profile: single clean tab bar separating Account & Profile from Output & Instructions (no nested tab bars). */
export function ProfilePage() {
  const { t } = useI18n();
  const [tab, setTab] = useUrlTab(["account", "output"] as const, "account");
  return (
    <div className="space-y-4">
      <Tabs
        label={t("Profile")}
        value={tab}
        onChange={setTab}
        options={[
          { id: "account", label: t("Account & profile") },
          { id: "output", label: t("Output & instructions") },
        ]}
      />
      {tab === "account" ? (
        <div className="space-y-5">
          <AccountCard />
          <ProfileCard />
        </div>
      ) : (
        <PersonalizationSection />
      )}
    </div>
  );
}

/** Permissions: OS System Operator highest-privilege card, default task mode, action tiers, remembered grants, and review log. */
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
          <details className="rounded-xl border border-line bg-card/60 px-4 py-3">
            <summary className="cursor-pointer select-none text-sm font-medium text-soft hover:text-ink">
              {t("Advanced system permissions (optional)")}
            </summary>
            <div className="mt-3">
              <OsOperatorCard />
            </div>
          </details>
        </>
      )}
      {tab === "remembered" && <StandingPermissionsCard />}
      {tab === "records" && <ReviewLogCard />}
    </div>
  );
}
