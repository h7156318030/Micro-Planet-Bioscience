"use client";

import { useEffect, useState } from "react";
import {
  apiBase,
  getMessaging,
  newMessagingPairing,
  saveMessagingProvider,
  setMessagingPush,
  testMessaging,
  unpairMessagingChat,
  type MessagingProvider,
  type MessagingState,
} from "@/lib/api";
import { useI18n } from "@/lib/i18n";

import { cardBox } from "@/components/settings/ui";
const INPUT = "min-w-0 flex-1 rounded-md border border-line bg-paper px-2.5 py-1.5 text-sm outline-none focus:border-accent";
const BUTTON = "rounded-md border border-line px-3 py-1.5 text-sm text-soft hover:text-ink disabled:opacity-40";
const PRIMARY = "rounded-md bg-accent px-3 py-1.5 text-sm text-white disabled:opacity-40";
const FEISHU_EVENT_PATH = "/api/messaging/feishu/event";
const INTRO: Record<string, string> = {
  telegram: "Telegram: a bot token from @BotFather. The app asks Telegram for messages, so no public address is needed.",
  feishu:
    "Feishu: a self-built app (App ID and Secret) sends and receives messages over a long connection, so no public address is needed. A custom group bot can be added for pushes.",
  wecom: "WeCom: add a group bot and paste its address. It can send to the group but cannot take commands from the phone.",
  wechat:
    "Personal WeChat: scan a QR code to bind it. No public address is needed. Tencent does not document this interface, so it may change.",
};

/** Short connection steps for each app, shown under its card. */
const STEPS: Record<string, string[]> = {
  telegram: [
    "Open @BotFather in Telegram and send /newbot to create a bot.",
    "Paste the token it gives above, save, and switch it on.",
    "Press New code, then send the six digits to the bot.",
  ],
  feishu: [
    "In the Feishu Open Platform, create an enterprise self-built app and turn on its bot capability.",
    "Under Credentials, copy the App ID and App Secret into the fields above and save.",
    "Under Event subscription, choose long connection, add the im.message.receive_v1 event, then create a version and publish it.",
    "Add the bot to the group you want to use. In the group, @ it and send a pairing code.",
    "Optional: add a custom bot to a group for pushes. Paste its address and signing secret below.",
  ],
  wecom: [
    "In the WeCom group, add a group bot and copy its address into the field above.",
    "It can only push messages; it cannot take commands from the phone.",
  ],
  wechat: [
    "Press Scan to bind; the QR code opens in a new window.",
    "Scan it with WeChat on your phone and confirm. The account is paired automatically.",
  ],
};

function Steps({ id }: { id: string }) {
  const { t } = useI18n();
  return (
    <details className="mt-3 text-xs text-soft">
      <summary className="cursor-pointer select-none hover:text-ink">{t("Connection steps")}</summary>
      <ol className="mt-2 list-decimal space-y-1 pl-5">
        {(STEPS[id] ?? []).map((s) => (
          <li key={s}>{t(s)}</li>
        ))}
      </ol>
    </details>
  );
}

const errorText = (e: unknown) => (e instanceof Error ? e.message : String(e));
type Run = (fn: () => Promise<MessagingState>) => Promise<boolean>;

/**
 * Messaging apps: pair a phone with a six-digit code, and connect Telegram, Feishu or a WeCom group bot. Each app's token or address is
 * saved encrypted and shown masked. Telegram takes commands from the phone without a public address; Feishu needs its event address to be
 * reachable from the internet; a WeCom group bot only receives the app's messages.
 */
export function MessagingSection() {
  const { t } = useI18n();
  const [s, setS] = useState<MessagingState | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [results, setResults] = useState<Record<string, string> | null>(null);

  useEffect(() => {
    getMessaging().then(setS).catch((e) => setMsg(errorText(e)));
  }, []);

  const run: Run = async (fn) => {
    setMsg(null);
    try {
      setS(await fn());
      return true;
    } catch (e) {
      setMsg(errorText(e));
      return false;
    }
  };

  if (!s) return <p className="p-4 text-sm text-soft">{msg ?? t("Loading…")}</p>;

  const test = async () => {
    setMsg(null);
    try {
      const out = await testMessaging();
      setS(out.state);
      setResults(out.results);
    } catch (e) {
      setMsg(errorText(e));
    }
  };
  const label = (id: string) => s.providers.find((p) => p.id === id)?.label ?? id;

  return (
    <div className="space-y-5">
      <p className="text-sm leading-relaxed text-soft">
        {t(
          "Talk to the proactive agent, and check progress, from your phone. Telegram needs no public address. Feishu needs its event address to be reachable from the internet. A WeCom group bot can only send. Personal WeChat is bound by scanning a QR code.",
        )}
      </p>

      <section className={`${cardBox}`}>
        <p className="text-sm font-medium">{t("Pairing")}</p>
        {s.pair_code ? (
          <div className="mt-2 flex flex-wrap items-center gap-4">
            <p className="font-mono text-3xl tracking-[0.3em]">{s.pair_code}</p>
            <div className="text-xs text-soft">
              <p>{t("Send it to the bot, or send /pair and the code. It works once, for ten minutes.")}</p>
              <p>{t("Valid until {time}", { time: new Date(s.pair_expires * 1000).toLocaleTimeString() })}</p>
            </div>
            <button type="button" onClick={() => void run(newMessagingPairing)} className={BUTTON}>
              {t("New code")}
            </button>
          </div>
        ) : (
          <div className="mt-2 flex flex-wrap items-center gap-3">
            <p className="text-sm text-soft">{t("No pairing code is good right now.")}</p>
            <button type="button" onClick={() => void run(newMessagingPairing)} className={PRIMARY}>
              {t("Generate a pairing code")}
            </button>
          </div>
        )}
      </section>

      {s.providers.map((p) => (
        <ProviderCard key={p.id} p={p} run={run} />
      ))}

      <section className={`${cardBox}`}>
        <p className="text-sm font-medium">{t("Paired chats")}</p>
        {s.chats.length === 0 ? (
          <p className="mt-2 text-sm text-soft">{t("No chat is paired yet.")}</p>
        ) : (
          <ul className="mt-2 divide-y divide-line">
            {s.chats.map((c) => (
              <li key={`${c.provider}:${c.chat}`} className="flex items-center gap-3 py-2 text-sm">
                <span className="shrink-0 rounded bg-paper-2 px-1.5 py-0.5 text-xs text-soft">{label(c.provider)}</span>
                <span className="min-w-0 flex-1 truncate">{c.name || c.chat}</span>
                <span className="shrink-0 text-xs text-soft">
                  {t("Project")}: {c.project}
                </span>
                <button
                  type="button"
                  onClick={() => {
                    if (window.confirm(t("Stop talking to this chat?"))) void run(() => unpairMessagingChat(c.provider, c.chat));
                  }}
                  className={BUTTON}
                >
                  {t("Unpair")}
                </button>
              </li>
            ))}
          </ul>
        )}
        <label className="mt-4 flex items-start gap-2 border-t border-line pt-4 text-sm">
          <input
            type="checkbox"
            checked={s.push}
            onChange={(e) => void run(() => setMessagingPush(e.target.checked))}
            className="mt-1"
          />
          <span>{t("Send a note to paired chats when a task finishes, fails or stops")}</span>
        </label>
      </section>

      <div className="flex flex-wrap items-center gap-3">
        <button type="button" onClick={() => void test()} className={BUTTON}>
          {t("Send a test message")}
        </button>
        {results &&
          Object.entries(results).map(([k, v]) => (
            <span key={k} className="text-xs text-soft">
              {label(k)}: {v === "ok" ? t("Sent") : v}
            </span>
          ))}
      </div>
      {msg && <p className="text-xs text-warn">{msg}</p>}
    </div>
  );
}

/** Personal WeChat: no address to type. "Scan" opens the QR page of this app; the account is paired when the phone confirms. */
function WeChatCard({ p, run }: { p: MessagingProvider; run: Run }) {
  const { t } = useI18n();
  const status = !p.configured ? t("Not set up yet") : p.enabled ? t("Switched on") : t("Switched off");
  const scan = () => {
    window.open(`${apiBase()}/api/messaging/wechat/qr-page`, "_blank", "noopener");
  };

  return (
    <section className={`${cardBox}`}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm font-medium">{p.label}</p>
        <span className="text-xs text-soft">
          {status} · {t("Can take commands from the phone")}
        </span>
      </div>
      <p className="mt-1 text-xs leading-relaxed text-soft">{t(INTRO.wechat)}</p>
      <Steps id="wechat" />
      {p.error && (
        <p className="mt-2 text-xs text-warn">
          {t("Last error")}: {p.error}
        </p>
      )}
      <p className="mt-3 text-xs text-soft">
        {t("Scan the code in the window that opens, then confirm on your phone. The WeChat account is paired automatically.")}
      </p>
      <div className="mt-3 flex flex-wrap gap-2">
        <button type="button" onClick={scan} className={PRIMARY}>
          {p.configured ? t("Scan again") : t("Scan to bind")}
        </button>
        {p.configured && (
          <button
            type="button"
            onClick={() => {
              if (window.confirm(t("Remove this app and its paired chats?"))) void run(() => saveMessagingProvider(p.id, { clear: true }));
            }}
            className={BUTTON}
          >
            {t("Remove")}
          </button>
        )}
      </div>
      <label className="mt-3 flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          checked={p.enabled}
          disabled={!p.configured}
          onChange={(e) => void run(() => saveMessagingProvider(p.id, { enabled: e.target.checked }))}
        />
        {t("Switched on")}
      </label>
    </section>
  );
}

/** Feishu: a self-built app (App ID and Secret) sends and receives over a long connection; the group bot address only pushes. */
function FeishuCard({ p, run }: { p: MessagingProvider; run: Run }) {
  const { t } = useI18n();
  const [appId, setAppId] = useState("");
  const [appSecret, setAppSecret] = useState("");
  const [webhook, setWebhook] = useState("");
  const [sign, setSign] = useState("");
  const [verify, setVerify] = useState("");
  const status = !p.configured ? t("Not set up yet") : p.enabled ? t("Switched on") : t("Switched off");

  const saveApp = async () => {
    if (await run(() => saveMessagingProvider(p.id, { app_id: appId.trim(), app_secret: appSecret.trim() }))) {
      setAppId("");
      setAppSecret("");
    }
  };
  const saveWebhook = async () => {
    if (await run(() => saveMessagingProvider(p.id, { webhook: webhook.trim() }))) setWebhook("");
  };
  const saveSign = async () => {
    if (await run(() => saveMessagingProvider(p.id, { secret: sign.trim() }))) setSign("");
  };
  const saveVerify = async () => {
    if (await run(() => saveMessagingProvider(p.id, { verify_token: verify.trim() }))) setVerify("");
  };

  return (
    <section className={`${cardBox}`}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm font-medium">{p.label}</p>
        <span className="text-xs text-soft">
          {status} · {p.inbound ? t("Can take commands from the phone") : t("Pushes only")}
        </span>
      </div>
      <p className="mt-1 text-xs leading-relaxed text-soft">{t(INTRO.feishu)}</p>
      {p.error && (
        <p className="mt-2 text-xs text-warn">
          {t("Last error")}: {p.error}
        </p>
      )}
      <Steps id="feishu" />

      <div className="mt-4 space-y-2">
        <p className="text-xs font-medium text-soft">{t("Feishu app (sends and receives)")}</p>
        <div className="flex flex-wrap gap-2">
          <input
            value={appId}
            onChange={(e) => setAppId(e.target.value)}
            placeholder={p.app_saved ? `${t("Saved")} ${p.app_id_hint ?? ""}` : t("App ID (starts with cli_)")}
            autoComplete="off"
            className={INPUT}
          />
          <input
            type="password"
            value={appSecret}
            onChange={(e) => setAppSecret(e.target.value)}
            placeholder={p.app_saved ? t("App Secret saved") : t("App Secret")}
            autoComplete="off"
            className={INPUT}
          />
          <button type="button" onClick={() => void saveApp()} disabled={!appId.trim() || !appSecret.trim()} className={PRIMARY}>
            {t("Save")}
          </button>
        </div>
      </div>

      <div className="mt-4 space-y-2">
        <p className="text-xs font-medium text-soft">{t("Group bot (pushes only, optional)")}</p>
        <div className="flex flex-wrap gap-2">
          <input
            type="password"
            value={webhook}
            onChange={(e) => setWebhook(e.target.value)}
            placeholder={p.configured && !p.app_saved ? `${t("Saved")} ${p.hint}` : t("Group bot address")}
            autoComplete="off"
            className={INPUT}
          />
          <button type="button" onClick={() => void saveWebhook()} disabled={!webhook.trim()} className={PRIMARY}>
            {t("Save")}
          </button>
        </div>
        <div className="flex flex-wrap gap-2">
          <input
            type="password"
            value={sign}
            onChange={(e) => setSign(e.target.value)}
            placeholder={p.secret_saved ? t("Signing secret saved") : t("Signing secret (if the bot has signature check)")}
            autoComplete="off"
            className={INPUT}
          />
          <button type="button" onClick={() => void saveSign()} disabled={!sign.trim()} className={PRIMARY}>
            {t("Save")}
          </button>
        </div>
      </div>

      <div className="mt-4 space-y-2">
        <p className="text-xs font-medium text-soft">{t("Event address (only if not using long connection)")}</p>
        <div className="flex flex-wrap gap-2">
          <input
            type="password"
            value={verify}
            onChange={(e) => setVerify(e.target.value)}
            placeholder={p.verify_set ? t("Verify token saved") : t("Verify token")}
            autoComplete="off"
            className={INPUT}
          />
          <button type="button" onClick={() => void saveVerify()} disabled={!verify.trim()} className={PRIMARY}>
            {t("Save")}
          </button>
        </div>
        <p className="text-xs text-soft">
          {t("Event address to enter in Feishu, with your public address in front:")} <code>{FEISHU_EVENT_PATH}</code>
        </p>
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={p.enabled}
            disabled={!p.configured}
            onChange={(e) => void run(() => saveMessagingProvider(p.id, { enabled: e.target.checked }))}
          />
          {t("Switched on")}
        </label>
        {p.configured && (
          <button
            type="button"
            onClick={() => {
              if (window.confirm(t("Remove this app and its paired chats?"))) void run(() => saveMessagingProvider(p.id, { clear: true }));
            }}
            className={BUTTON}
          >
            {t("Remove")}
          </button>
        )}
      </div>
    </section>
  );
}

function ProviderCard({ p, run }: { p: MessagingProvider; run: Run }) {
  const { t } = useI18n();
  const [secret, setSecret] = useState("");
  const telegram = p.id === "telegram";
  const status = !p.configured ? t("Not set up yet") : p.enabled ? t("Switched on") : t("Switched off");
  if (p.id === "wechat") return <WeChatCard p={p} run={run} />;
  if (p.id === "feishu") return <FeishuCard p={p} run={run} />;

  const save = async () => {
    const body = telegram ? { token: secret.trim() } : { webhook: secret.trim() };
    if (await run(() => saveMessagingProvider(p.id, body))) setSecret("");
  };

  return (
    <section className={`${cardBox}`}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm font-medium">{p.label}</p>
        <span className="text-xs text-soft">
          {status} · {p.inbound ? t("Can take commands from the phone") : t("Pushes only")}
        </span>
      </div>
      <p className="mt-1 text-xs leading-relaxed text-soft">{t(INTRO[p.id] ?? "")}</p>
      <Steps id={p.id} />
      {p.error && (
        <p className="mt-2 text-xs text-warn">
          {t("Last error")}: {p.error}
        </p>
      )}
      <div className="mt-3 flex flex-wrap gap-2">
        <input
          type="password"
          value={secret}
          onChange={(e) => setSecret(e.target.value)}
          placeholder={p.configured ? `${t("Saved")} ${p.hint}` : telegram ? t("Bot token") : t("Group bot address")}
          autoComplete="off"
          className={INPUT}
        />
        <button type="button" onClick={() => void save()} disabled={!secret.trim()} className={PRIMARY}>
          {t("Save")}
        </button>
        {p.configured && (
          <button
            type="button"
            onClick={() => {
              if (window.confirm(t("Remove this app and its paired chats?"))) void run(() => saveMessagingProvider(p.id, { clear: true }));
            }}
            className={BUTTON}
          >
            {t("Remove")}
          </button>
        )}
      </div>
      <label className="mt-3 flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          checked={p.enabled}
          disabled={!p.configured}
          onChange={(e) => void run(() => saveMessagingProvider(p.id, { enabled: e.target.checked }))}
        />
        {t("Switched on")}
      </label>
    </section>
  );
}
