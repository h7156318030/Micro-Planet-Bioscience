"use client";

import { useEffect, useState } from "react";
import { usePathname } from "next/navigation";
import {
  getPrefs,
  getProfile,
  importNameSearch,
  importOrcid,
  importWebsite,
  readResume,
  readResumeFile,
  saveProfile,
  setWelcomeCompleted,
  type ResumeProposal,
} from "@/lib/api";
import { useI18n } from "@/lib/i18n";

type Tab = "cv" | "search";

/** First-launch Welcome & Researcher Profile Setup (replaces the old email/verification-code gate).
 *  Zero passwords, zero OTP/CAPTCHA: users can upload/paste a CV or run Smart Academic Search
 *  (OpenAlex + ORCID + PubMed + Web) to auto-populate and save their local profile, or skip right in. */
export function AccountGate() {
  const pathname = usePathname();
  const { t, lang, setLang } = useI18n();
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<Tab>("cv");

  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [institution, setInstitution] = useState("");
  const [position, setPosition] = useState("");
  const [orcid, setOrcid] = useState("");
  const [website, setWebsite] = useState("");
  const [interests, setInterests] = useState<string[]>([]);
  const [publications, setPublications] = useState<string[]>([]);
  const [skills, setSkills] = useState<string[]>([]);
  const [background, setBackground] = useState<string[]>([]);

  const [cvText, setCvText] = useState("");
  const [searchName, setSearchName] = useState("");
  const [searchInst, setSearchInst] = useState("");
  const [searchOrcid, setSearchOrcid] = useState("");
  const [searchUrl, setSearchUrl] = useState("");

  const [busy, setBusy] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    const fill = (prof: Awaited<ReturnType<typeof getProfile>> | null) => {
      if (!prof) return;
      if (prof.first_name) setFirstName(prof.first_name);
      if (prof.last_name) setLastName(prof.last_name);
      if (prof.institution) setInstitution(prof.institution);
      if (prof.position) setPosition(prof.position);
      if (prof.orcid) setOrcid(prof.orcid);
      if (prof.website) setWebsite(prof.website);
      if (prof.interests?.length) setInterests(prof.interests);
      if (prof.publications?.length) setPublications(prof.publications);
      if (prof.skills?.length) setSkills(prof.skills);
      if (prof.background?.length) setBackground(prof.background);
    };
    const check = () => {
      Promise.all([getPrefs(), getProfile().catch(() => null)])
        .then(([pv, prof]) => {
          if (!alive) return;
          fill(prof);
          const completed = Boolean(pv?.prefs?.welcome_completed);
          const hasProfile = Boolean(
            (prof?.first_name || "").trim() ||
            (prof?.last_name || "").trim() ||
            (prof?.institution || "").trim() ||
            (prof?.publications?.length ?? 0) > 0,
          );
          if (!completed && !hasProfile) {
            setOpen(true);
          }
        })
        .catch(() => {});
    };
    check();
    const onOpenWelcome = () => {
      setError(null);
      setStatusMsg(null);
      getProfile().then((prof) => { if (alive) fill(prof); }).catch(() => {});
      setOpen(true);
    };
    window.addEventListener("mpb:open-welcome", onOpenWelcome);
    return () => {
      alive = false;
      window.removeEventListener("mpb:open-welcome", onOpenWelcome);
    };
  }, []);

  if (!open || pathname?.startsWith("/auth/callback")) return null;

  const mergeList = (prev: string[], next?: string[]) => {
    if (!next?.length) return prev;
    const out = [...prev];
    const seen = new Set(out.map((x) => x.toLowerCase()));
    for (const item of next) {
      const s = item.trim();
      if (s && !seen.has(s.toLowerCase())) {
        out.push(s);
        seen.add(s.toLowerCase());
      }
    }
    return out;
  };

  const applyProposal = (p: ResumeProposal, sourceLabel: string) => {
    if (p.first_name) setFirstName(p.first_name);
    if (p.last_name) setLastName(p.last_name);
    if (p.institution) setInstitution(p.institution);
    if (p.position) setPosition(p.position);
    if (p.orcid) setOrcid(p.orcid);
    if (p.website) setWebsite(p.website);
    setInterests((prev) => mergeList(prev, p.interests));
    setPublications((prev) => mergeList(prev, p.publications));
    setSkills((prev) => mergeList(prev, p.skills));
    setBackground((prev) => mergeList(prev, p.background));
    const parts = [
      p.first_name || p.last_name ? `${p.last_name || ""}${p.first_name ? " " + p.first_name : ""}`.trim() : "",
      p.institution || "",
      p.publications?.length ? (lang === "zh" ? `${p.publications.length} 篇论文` : `${p.publications.length} publications`) : "",
      p.sources_used?.length ? p.sources_used.join(" + ") : "",
    ].filter(Boolean);
    setStatusMsg(
      lang === "zh"
        ? `已从${sourceLabel}自动提取并填充：${parts.join(" · ") || "基础信息"}`
        : `Auto-filled from ${sourceLabel}: ${parts.join(" · ") || "profile fields"}`,
    );
  };

  const handleCvFile = async (file: File) => {
    setBusy(true);
    setError(null);
    setStatusMsg(null);
    try {
      const res = await readResumeFile(file, undefined, true, false);
      setCvText(res.text);
      applyProposal(res, file.name);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const handleCvPaste = async () => {
    if (cvText.trim().length < 40) return;
    setBusy(true);
    setError(null);
    setStatusMsg(null);
    try {
      const res = await readResume(cvText.trim(), false);
      applyProposal(res, lang === "zh" ? "简历文本" : "CV text");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const handleSmartSearch = async () => {
    if (searchName.trim().length < 2) return;
    setBusy(true);
    setError(null);
    setStatusMsg(null);
    try {
      const res = await importNameSearch(searchName.trim(), searchInst.trim(), false);
      applyProposal(res, lang === "zh" ? "智能学术搜索" : "Smart Search");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const handleOrcid = async () => {
    if (!searchOrcid.trim()) return;
    setBusy(true);
    setError(null);
    setStatusMsg(null);
    try {
      const res = await importOrcid(searchOrcid.trim(), false);
      applyProposal(res, "ORCID");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const handleWebsite = async () => {
    if (!searchUrl.trim()) return;
    setBusy(true);
    setError(null);
    setStatusMsg(null);
    try {
      const res = await importWebsite(searchUrl.trim(), false);
      applyProposal(res, lang === "zh" ? "个人主页" : "homepage");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const handleSkip = async () => {
    setBusy(true);
    try {
      await setWelcomeCompleted(true);
    } catch {}
    setBusy(false);
    setOpen(false);
  };

  const handleSaveAndEnter = async () => {
    setBusy(true);
    setError(null);
    try {
      await saveProfile({
        first_name: firstName.trim(),
        last_name: lastName.trim(),
        institution: institution.trim(),
        position: position.trim(),
        orcid: orcid.trim(),
        website: website.trim(),
        interests,
        publications,
        skills,
        background,
      });
      await setWelcomeCompleted(true);
      setOpen(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const inputCls = "mt-1 w-full rounded-lg border border-line bg-paper px-3 py-2 text-sm text-ink outline-none focus:border-accent";

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={lang === "zh" ? "欢迎使用 Micro-Planet Bioscience" : "Welcome to Micro-Planet Bioscience"}
      className="fixed inset-0 z-[100] flex items-center justify-center overflow-y-auto bg-paper/95 p-4 backdrop-blur-sm"
    >
      <div className="w-full max-w-2xl rounded-2xl border border-line bg-card p-6 shadow-2xl">
        <div className="flex items-start justify-between gap-3">
          <div>
            <div className="inline-flex items-center gap-2 rounded-full bg-accent-soft px-2.5 py-0.5 text-xs font-medium text-accent">
              <span>Micro-Planet Bioscience</span>
              <span>·</span>
              <span>{lang === "zh" ? "首次启动欢迎" : "Welcome"}</span>
            </div>
            <h1 className="mt-2 font-serif text-2xl font-semibold text-ink">
              {lang === "zh" ? "让科研助手先认识你" : "Personalize your research assistant"}
            </h1>
            <p className="mt-1 text-xs text-soft">
              {lang === "zh"
                ? "无需登录或验证码。上传个人简历，或通过智能学术搜索自动更新你的研究信息（全部数据仅保存在本地）。"
                : "No sign-up or verification code required. Upload your CV or run Smart Academic Search to auto-fill your local profile."}
            </p>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <button
              type="button"
              onClick={() => setLang(lang === "zh" ? "en" : "zh")}
              className="rounded-md border border-line px-2.5 py-1 text-xs text-soft hover:border-accent hover:text-ink"
            >
              {lang === "zh" ? "EN" : "中文"}
            </button>
            <button
              type="button"
              onClick={handleSkip}
              aria-label={lang === "zh" ? "关闭" : "Close"}
              className="rounded-md border border-line px-2 py-1 text-xs text-soft hover:border-accent hover:text-ink"
            >
              ✕
            </button>
          </div>
        </div>

        <div className="mt-4 grid grid-cols-2 rounded-lg border border-line bg-panel p-1 text-xs font-medium">
          <button
            type="button"
            onClick={() => { setTab("cv"); setError(null); }}
            className={`rounded-md py-1.5 transition-colors ${tab === "cv" ? "bg-card text-ink shadow-sm" : "text-soft hover:text-ink"}`}
          >
            {lang === "zh" ? "导入个人简历 (PDF / Word / PPT / TXT)" : "Import CV (PDF / Word / PPT / TXT)"}
          </button>
          <button
            type="button"
            onClick={() => { setTab("search"); setError(null); }}
            className={`rounded-md py-1.5 transition-colors ${tab === "search" ? "bg-card text-ink shadow-sm" : "text-soft hover:text-ink"}`}
          >
            {lang === "zh" ? "智能搜索并更新个人信息" : "Smart Search & Auto-Fill"}
          </button>
        </div>

        {tab === "cv" && (
          <div className="mt-4 space-y-3">
            <div className="flex flex-wrap items-center gap-3 rounded-xl border border-dashed border-line bg-panel/60 p-4">
              <label className={`cursor-pointer rounded-lg bg-accent px-4 py-2 text-xs font-medium text-white hover:opacity-90 dark:text-black ${busy ? "pointer-events-none opacity-50" : ""}`}>
                {busy ? (lang === "zh" ? "正在识别…" : "Reading…") : (lang === "zh" ? "选择简历文件" : "Choose CV file")}
                <input
                  type="file"
                  accept=".pdf,.docx,.pptx,.txt,.md"
                  className="sr-only"
                  disabled={busy}
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    e.target.value = "";
                    if (f) void handleCvFile(f);
                  }}
                />
              </label>
              <span className="text-xs text-soft">
                {lang === "zh" ? "支持 PDF、Word、PPT、TXT、MD（最高 10 MB），上传后自动识别并更新档案。" : "Supports PDF, Word, PPT, TXT, MD (up to 10 MB). Automatically extracts & saves."}
              </span>
            </div>
            <textarea
              value={cvText}
              onChange={(e) => setCvText(e.target.value)}
              rows={4}
              placeholder={lang === "zh" ? "或直接粘贴你的简历 / 个人简介文本…" : "Or paste your CV / bio text here…"}
              className="w-full rounded-lg border border-line bg-paper px-3 py-2 text-xs text-ink outline-none focus:border-accent"
            />
            <button
              type="button"
              onClick={handleCvPaste}
              disabled={busy || cvText.trim().length < 40}
              className="rounded-lg border border-line bg-card px-3.5 py-1.5 text-xs font-medium text-ink hover:border-accent disabled:opacity-40"
            >
              {busy ? (lang === "zh" ? "正在识别…" : "Extracting…") : (lang === "zh" ? "识别文本并自动填充" : "Extract & auto-fill")}
            </button>
          </div>
        )}

        {tab === "search" && (
          <div className="mt-4 space-y-3">
            <div className="grid gap-2 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
              <label className="block">
                <span className="text-xs font-medium text-ink">{lang === "zh" ? "姓名" : "Full name"}</span>
                <input
                  type="text"
                  value={searchName}
                  onChange={(e) => setSearchName(e.target.value)}
                  placeholder={lang === "zh" ? "如：Wei Zhang 或 张伟" : "e.g. Wei Zhang"}
                  className={inputCls}
                />
              </label>
              <label className="block">
                <span className="text-xs font-medium text-ink">{lang === "zh" ? "单位 / 学校（选填）" : "Institution (optional)"}</span>
                <input
                  type="text"
                  value={searchInst}
                  onChange={(e) => setSearchInst(e.target.value)}
                  placeholder={lang === "zh" ? "如：Tsinghua University" : "e.g. Tsinghua University"}
                  className={inputCls}
                />
              </label>
              <button
                type="button"
                disabled={busy || searchName.trim().length < 2}
                onClick={handleSmartSearch}
                className="rounded-lg bg-accent px-4 py-2 text-xs font-medium text-white hover:opacity-90 disabled:opacity-40 dark:text-black"
              >
                {busy ? (lang === "zh" ? "搜索中…" : "Searching…") : (lang === "zh" ? "智能搜索" : "Smart Search")}
              </button>
            </div>
            <p className="text-[11px] text-soft">
              {lang === "zh"
                ? "自动聚合 OpenAlex、ORCID、PubMed 与网页公开学术信息，无需配置 API Key。"
                : "Aggregates OpenAlex, ORCID, PubMed, and public web profiles automatically (no API key required)."}
            </p>
            <div className="grid gap-2 sm:grid-cols-2">
              <div className="flex items-end gap-2">
                <label className="block flex-1">
                  <span className="text-xs text-soft">ORCID</span>
                  <input value={searchOrcid} onChange={(e) => setSearchOrcid(e.target.value)} placeholder="0000-0002-1825-0097" className={inputCls} />
                </label>
                <button type="button" disabled={busy || !searchOrcid.trim()} onClick={handleOrcid} className="rounded-lg border border-line bg-card px-3 py-2 text-xs hover:border-accent disabled:opacity-40">
                  {lang === "zh" ? "导入" : "Import"}
                </button>
              </div>
              <div className="flex items-end gap-2">
                <label className="block flex-1">
                  <span className="text-xs text-soft">{lang === "zh" ? "个人 / 实验室主页" : "Personal / lab URL"}</span>
                  <input value={searchUrl} onChange={(e) => setSearchUrl(e.target.value)} placeholder="https://" className={inputCls} />
                </label>
                <button type="button" disabled={busy || !searchUrl.trim()} onClick={handleWebsite} className="rounded-lg border border-line bg-card px-3 py-2 text-xs hover:border-accent disabled:opacity-40">
                  {lang === "zh" ? "读取" : "Read"}
                </button>
              </div>
            </div>
          </div>
        )}

        {statusMsg && <p className="mt-3 rounded-lg bg-accent-soft px-3 py-2 text-xs text-accent">{statusMsg}</p>}
        {error && <p className="mt-3 rounded-lg bg-warn/10 px-3 py-2 text-xs text-warn">{t(error)}</p>}

        <div className="mt-4 rounded-xl border border-line bg-panel/50 p-3.5">
          <div className="mb-2 flex items-center justify-between text-xs">
            <span className="font-medium text-ink">{lang === "zh" ? "个人档案预览（可随时修改）" : "Profile preview (editable anytime)"}</span>
            {publications.length > 0 && (
              <span className="rounded-full bg-accent-soft px-2 py-0.5 text-[11px] font-medium text-accent">
                {lang === "zh" ? `已导入 ${publications.length} 篇论文` : `${publications.length} publications imported`}
              </span>
            )}
          </div>
          <div className="grid gap-2 sm:grid-cols-2">
            <input value={lastName} onChange={(e) => setLastName(e.target.value)} placeholder={lang === "zh" ? "姓 / Last name" : "Last name"} className="rounded-md border border-line bg-card px-2.5 py-1.5 text-xs outline-none focus:border-accent" />
            <input value={firstName} onChange={(e) => setFirstName(e.target.value)} placeholder={lang === "zh" ? "名 / First name" : "First name"} className="rounded-md border border-line bg-card px-2.5 py-1.5 text-xs outline-none focus:border-accent" />
            <input value={institution} onChange={(e) => setInstitution(e.target.value)} placeholder={lang === "zh" ? "单位 / 学校" : "Institution"} className="rounded-md border border-line bg-card px-2.5 py-1.5 text-xs outline-none focus:border-accent" />
            <input value={position} onChange={(e) => setPosition(e.target.value)} placeholder={lang === "zh" ? "职务 / 职称" : "Position"} className="rounded-md border border-line bg-card px-2.5 py-1.5 text-xs outline-none focus:border-accent" />
          </div>
          {interests.length > 0 && (
            <div className="mt-2 flex flex-wrap gap-1.5">
              {interests.slice(0, 8).map((x) => (
                <span key={x} className="rounded-full border border-accent/30 bg-accent-soft/60 px-2 py-0.5 text-[11px] text-accent">
                  {x}
                </span>
              ))}
            </div>
          )}
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
          <button
            type="button"
            onClick={handleSkip}
            disabled={busy}
            className="rounded-lg border border-line bg-card px-4 py-2 text-xs text-soft hover:border-accent hover:text-ink disabled:opacity-40"
          >
            {lang === "zh" ? "稍后设置，直接进入工作台" : "Skip for now"}
          </button>
          <button
            type="button"
            onClick={handleSaveAndEnter}
            disabled={busy}
            className="rounded-lg bg-accent px-5 py-2 text-sm font-medium text-white hover:opacity-90 disabled:opacity-40 dark:text-black"
          >
            {busy ? (lang === "zh" ? "保存中…" : "Saving…") : (lang === "zh" ? "保存并进入工作台 →" : "Save & enter workspace →")}
          </button>
        </div>
      </div>
    </div>
  );
}
