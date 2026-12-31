"use client";

import { useEffect, useState } from "react";
import { getProfile, type UserProfile } from "@/lib/api";
import { Card } from "@/components/settings/ui";
import { useI18n } from "@/lib/i18n";

/** Local workspace profile summary card (replaces the removed cloud email/OTP verification UI). */
export function AccountCard() {
  const { lang } = useI18n();
  const [profile, setProfile] = useState<UserProfile | null>(null);

  useEffect(() => {
    getProfile()
      .then(setProfile)
      .catch(() => undefined);
  }, []);

  const displayName = [profile?.last_name, profile?.first_name].filter(Boolean).join(" ").trim();

  return (
    <Card
      title={lang === "zh" ? "本地工作台与欢迎引导" : "Local workspace & welcome setup"}
      hint={
        lang === "zh"
          ? "已移除邮箱验证码门禁。所有个人档案、简历、对话与科研数据仅保存在本机。"
          : "Email verification gate removed. Your profile, CV, conversations, and research data stay strictly on this computer."
      }
    >
      <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
        <div className="space-y-0.5">
          <div className="font-medium text-ink">
            {displayName || (lang === "zh" ? "尚未设置个人姓名" : "No researcher name set yet")}
          </div>
          <div className="text-xs text-soft">
            {[
              profile?.institution,
              profile?.position,
              profile?.publications?.length ? (lang === "zh" ? `${profile.publications.length} 篇论文` : `${profile.publications.length} publications`) : "",
            ]
              .filter(Boolean)
              .join(" · ") || (lang === "zh" ? "可通过下方“识别信息”上传简历或智能搜索自动更新。" : "Use Recognise information below to upload a CV or run Smart Search.")}
          </div>
        </div>
        <button
          type="button"
          onClick={() => window.dispatchEvent(new Event("mpb:open-welcome"))}
          className="rounded-lg border border-line bg-card px-3 py-1.5 text-xs font-medium text-ink hover:border-accent hover:text-accent"
        >
          {lang === "zh" ? "重新打开欢迎引导" : "Re-open welcome setup"}
        </button>
      </div>
    </Card>
  );
}
