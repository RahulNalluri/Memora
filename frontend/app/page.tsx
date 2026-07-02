"use client";

import Image from "next/image";
import { useEffect, useState } from "react";
import type { ComponentType, SVGProps } from "react";
import {
  AlertCircle,
  Bell,
  Cake,
  CalendarClock,
  ChevronRight,
  Clock3,
  ExternalLink,
  Flame,
  Inbox,
  Loader2,
  Menu,
  Mic,
  Moon,
  Paperclip,
  RefreshCw,
  Search,
  Send,
  Settings,
  Sparkles,
  Sun,
  Target,
  TimerReset,
  Unplug
} from "lucide-react";

type ThemeMode = "dark" | "light";
type IconType = ComponentType<SVGProps<SVGSVGElement>>;
type ModuleLabel =
  | "Chat"
  | "Memories"
  | "Daily Briefing"
  | "Habits"
  | "Emails"
  | "Tasks"
  | "Reminders"
  | "Birthdays";

type EmailAccount = {
  id: number;
  provider: string;
  email_address: string;
  display_name?: string | null;
  status: string;
  last_synced_at?: string | null;
};

type EmailStats = {
  total_count: number;
  unread_count: number;
  action_required_count: number;
  high_priority_count: number;
  today_count: number;
  archived_count: number;
  by_category: Array<{ category: string; count: number }>;
};

type EmailMessage = {
  id: number;
  subject: string;
  sender_name?: string | null;
  sender_email: string;
  received_at: string;
  category: string;
  status: string;
  importance_score: number;
  importance_reason?: string | null;
  is_action_required: boolean;
  summary?: string | null;
  snippet?: string | null;
  email_url?: string | null;
};

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000";

const modules: Array<{ label: ModuleLabel; icon: IconType }> = [
  { label: "Chat", icon: Sparkles },
  { label: "Memories", icon: Search },
  { label: "Daily Briefing", icon: CalendarClock },
  { label: "Habits", icon: Flame },
  { label: "Emails", icon: Inbox },
  { label: "Tasks", icon: Target },
  { label: "Reminders", icon: Clock3 },
  { label: "Birthdays", icon: Cake }
];

const sessionItems = [
  "Current conversation",
  "Today's plan",
  "Recent memory context",
  "Pending actions"
];

const quickActions = [
  "Create a reminder",
  "Show today's habits",
  "Summarize important emails",
  "Plan my pending work"
];

const focusItems: Array<{ label: string; value: string; icon: IconType }> = [
  { label: "Due today", value: "5", icon: CalendarClock },
  { label: "Habits open", value: "3", icon: Flame },
  { label: "Important mail", value: "2", icon: Inbox },
  { label: "Next reminder", value: "6 PM", icon: TimerReset }
];

export default function Home() {
  const [showIntro, setShowIntro] = useState(true);
  const [theme, setTheme] = useState<ThemeMode>("dark");
  const [activeModule, setActiveModule] = useState<ModuleLabel>("Chat");

  useEffect(() => {
    const introTimer = window.setTimeout(() => {
      setShowIntro(false);
    }, 2200);

    return () => window.clearTimeout(introTimer);
  }, []);

  const nextTheme = theme === "dark" ? "light" : "dark";

  return (
    <main
      data-theme={theme}
      className="memora-app-shell min-h-screen overflow-x-hidden bg-[var(--app-bg)] text-[var(--text-primary)] transition-colors duration-300 lg:h-screen lg:overflow-hidden"
    >
      {showIntro ? <LogoIntro /> : null}

      <div className="relative z-10 flex min-h-screen lg:h-screen lg:overflow-hidden">
        <Sidebar
          activeModule={activeModule}
          theme={theme}
          nextTheme={nextTheme}
          setActiveModule={setActiveModule}
          setTheme={setTheme}
        />

        <section className="flex min-w-0 flex-1 flex-col">
          <MobileHeader
            theme={theme}
            nextTheme={nextTheme}
            setTheme={setTheme}
          />

          <div className="flex min-h-0 flex-1 flex-col px-4 pb-4 pt-5 sm:px-6 lg:px-8">
            <div className="mx-auto flex w-full max-w-5xl flex-1 flex-col">
              {activeModule === "Emails" ? <EmailWorkspace /> : <ChatHome />}
            </div>
          </div>
        </section>
      </div>
    </main>
  );
}

function LogoIntro() {
  return (
    <div className="memora-intro memora-app-shell fixed inset-0 z-50 grid place-items-center bg-[var(--app-bg)]">
      <div className="memora-intro-card px-4 py-4">
        <MemoraLogo size="intro" />
      </div>
    </div>
  );
}

function Sidebar({
  activeModule,
  theme,
  nextTheme,
  setActiveModule,
  setTheme
}: {
  activeModule: ModuleLabel;
  theme: ThemeMode;
  nextTheme: ThemeMode;
  setActiveModule: (module: ModuleLabel) => void;
  setTheme: (theme: ThemeMode) => void;
}) {
  return (
    <aside className="hidden h-screen w-[296px] shrink-0 flex-col border-r border-[var(--border-soft)] bg-[var(--sidebar-bg)] px-4 py-5 backdrop-blur-2xl lg:flex">
      <div className="flex items-center justify-between px-2">
        <MemoraLogo size="small" />
        <ThemeToggle
          theme={theme}
          nextTheme={nextTheme}
          setTheme={setTheme}
        />
      </div>

      <nav className="mt-8 space-y-1">
        {modules.map((item) => (
          <button
            key={item.label}
            type="button"
            onClick={() => setActiveModule(item.label)}
            className={`flex h-11 w-full items-center gap-3 rounded-lg px-3 text-left text-sm transition ${
              item.label === activeModule
                ? "bg-[var(--active-bg)] text-[var(--active-text)]"
                : "text-[var(--text-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--text-strong)]"
            }`}
          >
            <item.icon className="h-4 w-4" />
            <span>{item.label}</span>
          </button>
        ))}
      </nav>

      <div className="mt-8 min-h-0 flex-1 overflow-hidden">
        <p className="px-3 text-xs font-medium uppercase tracking-[0.16em] text-[var(--text-muted)]">
          Chats
        </p>
        <div className="mt-3 space-y-1">
          {sessionItems.map((item) => (
            <button
              key={item}
              type="button"
              className="block w-full truncate rounded-lg px-3 py-2 text-left text-sm text-[var(--text-secondary)] transition hover:bg-[var(--surface-hover)] hover:text-[var(--text-strong)]"
            >
              {item}
            </button>
          ))}
        </div>
      </div>

      <div className="mt-5 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-3 shadow-surface">
        <div className="flex items-center gap-3">
          <div className="grid h-9 w-9 place-items-center rounded-lg bg-[var(--brand-mark-bg)] text-sm font-semibold text-[var(--brand-mark-text)]">
            M
          </div>
          <div className="min-w-0">
            <p className="truncate text-sm font-medium text-[var(--text-strong)]">
              Single session
            </p>
            <p className="text-xs text-[var(--text-muted)]">
              Phase 1 workspace
            </p>
          </div>
          <Settings className="ml-auto h-4 w-4 text-[var(--text-muted)]" />
        </div>
      </div>
    </aside>
  );
}

function ChatHome() {
  return (
    <>
      <section className="flex min-h-0 flex-1 flex-col items-center justify-center py-8 text-center sm:py-10">
        <div className="mb-7">
          <MemoraLogo size="large" />
        </div>

        <p className="text-sm font-medium uppercase tracking-[0.18em] text-[var(--accent)]">
          Personal Assistant
        </p>
        <h1 className="mt-4 max-w-3xl text-3xl font-semibold leading-tight text-[var(--text-strong)] sm:text-5xl">
          Ready when you are.
        </h1>
        <p className="mt-3 max-w-2xl text-sm leading-6 text-[var(--text-muted)] sm:text-base">
          Ask Memora to remember, retrieve, schedule, summarize, track, or brief
          your day.
        </p>

        <ChatComposer />

        <div className="mt-5 flex w-full max-w-3xl flex-wrap justify-center gap-2">
          {quickActions.map((action) => (
            <button
              key={action}
              type="button"
              className="rounded-full border border-[var(--border-soft)] bg-[var(--surface-soft)] px-3 py-2 text-sm text-[var(--text-primary)] transition hover:border-[var(--accent)] hover:bg-[var(--surface-hover)]"
            >
              {action}
            </button>
          ))}
        </div>
      </section>

      <FocusStrip />
    </>
  );
}

function EmailWorkspace() {
  const [accounts, setAccounts] = useState<EmailAccount[]>([]);
  const [stats, setStats] = useState<EmailStats | null>(null);
  const [messages, setMessages] = useState<EmailMessage[]>([]);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [disconnecting, setDisconnecting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const primaryAccount = accounts.find(
    (account) => account.provider === "gmail" && account.status !== "archived"
  );

  async function loadEmailPanel(accountId?: number) {
    setLoading(true);
    setError(null);

    try {
      const nextAccounts = await apiGet<EmailAccount[]>(
        "/emails/accounts?provider=gmail&include_archived=false&limit=10"
      );
      const selectedAccount =
        nextAccounts.find((account) => account.id === accountId) ??
        nextAccounts.find((account) => account.status !== "archived");
      const accountQuery = selectedAccount
        ? `?email_account_id=${selectedAccount.id}`
        : "";
      const [nextStats, nextMessages] = await Promise.all([
        apiGet<EmailStats>(`/emails/stats${accountQuery}`),
        apiGet<EmailMessage[]>("/emails/messages/daily-briefing?limit=6")
      ]);

      setAccounts(nextAccounts);
      setStats(nextStats);
      setMessages(nextMessages);
    } catch (caughtError) {
      setError(errorMessage(caughtError));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadEmailPanel();
  }, []);

  async function connectGmail() {
    setError(null);

    try {
      const response = await apiGet<{ authorization_url: string }>(
        "/emails/accounts/gmail/connect"
      );
      window.location.href = response.authorization_url;
    } catch (caughtError) {
      setError(errorMessage(caughtError));
    }
  }

  async function syncGmail() {
    if (!primaryAccount) {
      return;
    }

    setSyncing(true);
    setError(null);

    try {
      await apiPost(`/emails/accounts/${primaryAccount.id}/sync`, {
        page_size: 20,
        max_pages: 1,
        max_retries: 2
      });
      await loadEmailPanel(primaryAccount.id);
    } catch (caughtError) {
      setError(errorMessage(caughtError));
    } finally {
      setSyncing(false);
    }
  }

  async function disconnectGmail() {
    if (!primaryAccount) {
      return;
    }

    setDisconnecting(true);
    setError(null);

    try {
      await apiPost(`/emails/accounts/${primaryAccount.id}/gmail/disconnect`, {
        revoke_remote: true,
        delete_synced_messages: false
      });
      await loadEmailPanel();
    } catch (caughtError) {
      setError(errorMessage(caughtError));
    } finally {
      setDisconnecting(false);
    }
  }

  const statCards = [
    ["Unread", stats?.unread_count ?? 0],
    ["Needs action", stats?.action_required_count ?? 0],
    ["High priority", stats?.high_priority_count ?? 0],
    ["Today", stats?.today_count ?? 0],
    ["Archived", stats?.archived_count ?? 0]
  ];

  return (
    <section className="flex min-h-0 flex-1 flex-col py-5">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--accent)]">
            Email Intelligence
          </p>
          <h1 className="mt-3 text-3xl font-semibold text-[var(--text-strong)] sm:text-4xl">
            Important mail, pulled into focus.
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-[var(--text-muted)]">
            Review Gmail status, sync new messages, and open the emails Memora
            thinks need your attention.
          </p>
        </div>

        <button
          type="button"
          onClick={() => void loadEmailPanel(primaryAccount?.id)}
          className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] px-3 text-sm font-medium text-[var(--text-primary)] transition hover:bg-[var(--surface-hover)]"
        >
          <RefreshCw className="h-4 w-4" />
          Refresh
        </button>
      </div>

      {error ? (
        <div className="mt-4 flex items-start gap-2 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-3 text-sm text-[var(--text-primary)]">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[var(--accent)]" />
          <span>{error}</span>
        </div>
      ) : null}

      <div className="mt-5 grid gap-4 lg:grid-cols-[minmax(0,0.95fr)_minmax(0,1.4fr)]">
        <div className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-4 shadow-surface backdrop-blur-xl">
          <div className="flex items-center justify-between gap-3">
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--text-muted)]">
                Gmail account
              </p>
              <p className="mt-2 truncate text-lg font-semibold text-[var(--text-strong)]">
                {primaryAccount?.email_address ?? "Not connected"}
              </p>
              <p className="mt-1 text-sm text-[var(--text-muted)]">
                {primaryAccount
                  ? `Status: ${primaryAccount.status}`
                  : "Connect Gmail to start syncing email summaries."}
              </p>
            </div>
            <Inbox className="h-6 w-6 text-[var(--accent)]" />
          </div>

          <div className="mt-4 flex flex-wrap gap-2">
            {primaryAccount ? (
              <>
                <button
                  type="button"
                  onClick={() => void syncGmail()}
                  disabled={syncing || disconnecting}
                  className="inline-flex h-10 items-center gap-2 rounded-lg bg-[var(--send-bg)] px-3 text-sm font-medium text-[var(--send-text)] transition hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {syncing ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <RefreshCw className="h-4 w-4" />
                  )}
                  Sync Gmail
                </button>
                <button
                  type="button"
                  onClick={() => void disconnectGmail()}
                  disabled={syncing || disconnecting}
                  className="inline-flex h-10 items-center gap-2 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] px-3 text-sm font-medium text-[var(--text-primary)] transition hover:bg-[var(--surface-hover)] disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {disconnecting ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Unplug className="h-4 w-4" />
                  )}
                  Disconnect
                </button>
              </>
            ) : (
              <button
                type="button"
                onClick={() => void connectGmail()}
                className="inline-flex h-10 items-center gap-2 rounded-lg bg-[var(--send-bg)] px-3 text-sm font-medium text-[var(--send-text)] transition hover:opacity-90"
              >
                <Inbox className="h-4 w-4" />
                Connect Gmail
              </button>
            )}
          </div>
        </div>

        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
          {statCards.map(([label, value]) => (
            <div
              key={label}
              className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-4 shadow-surface backdrop-blur-xl"
            >
              <p className="text-2xl font-semibold text-[var(--text-strong)]">
                {loading ? "..." : value}
              </p>
              <p className="mt-2 text-sm text-[var(--text-muted)]">{label}</p>
            </div>
          ))}
        </div>
      </div>

      <div className="mt-4 grid min-h-0 flex-1 gap-4 lg:grid-cols-[minmax(0,1.4fr)_minmax(280px,0.7fr)]">
        <div className="min-h-0 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-4 shadow-surface backdrop-blur-xl">
          <div className="flex items-center justify-between gap-3">
            <div>
              <h2 className="text-lg font-semibold text-[var(--text-strong)]">
                Important emails
              </h2>
              <p className="mt-1 text-sm text-[var(--text-muted)]">
                Action-required and high-priority messages for your briefing.
              </p>
            </div>
          </div>

          <div className="mt-4 max-h-[360px] space-y-3 overflow-y-auto pr-1">
            {loading ? (
              <EmailEmptyState text="Loading email intelligence..." />
            ) : messages.length === 0 ? (
              <EmailEmptyState text="No important emails found yet." />
            ) : (
              messages.map((message) => (
                <EmailMessageCard key={message.id} message={message} />
              ))
            )}
          </div>
        </div>

        <div className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-4 shadow-surface backdrop-blur-xl">
          <h2 className="text-lg font-semibold text-[var(--text-strong)]">
            Categories
          </h2>
          <div className="mt-4 space-y-3">
            {(stats?.by_category ?? []).length === 0 ? (
              <p className="text-sm text-[var(--text-muted)]">
                Categories will appear after your first sync.
              </p>
            ) : (
              stats?.by_category.map((item) => (
                <div
                  key={item.category}
                  className="flex items-center justify-between rounded-lg bg-[var(--surface)] px-3 py-2 text-sm"
                >
                  <span className="capitalize text-[var(--text-primary)]">
                    {item.category}
                  </span>
                  <span className="font-semibold text-[var(--text-strong)]">
                    {item.count}
                  </span>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </section>
  );
}

function EmailMessageCard({ message }: { message: EmailMessage }) {
  const sender = message.sender_name || message.sender_email;
  const preview = message.summary || message.snippet || "No summary available.";

  return (
    <article className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] p-3 text-left">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="truncate text-sm font-semibold text-[var(--text-strong)]">
            {message.subject}
          </p>
          <p className="mt-1 truncate text-xs text-[var(--text-muted)]">
            {sender}
          </p>
        </div>
        {message.email_url ? (
          <a
            href={message.email_url}
            target="_blank"
            rel="noreferrer"
            aria-label={`Open ${message.subject}`}
            className="grid h-8 w-8 shrink-0 place-items-center rounded-lg border border-[var(--border-soft)] text-[var(--text-muted)] transition hover:bg-[var(--surface-hover)] hover:text-[var(--text-strong)]"
          >
            <ExternalLink className="h-4 w-4" />
          </a>
        ) : null}
      </div>
      <p className="mt-3 line-clamp-2 text-sm leading-6 text-[var(--text-secondary)]">
        {preview}
      </p>
      <div className="mt-3 flex flex-wrap gap-2 text-xs text-[var(--text-muted)]">
        <span className="rounded-full bg-[var(--surface-soft)] px-2 py-1 capitalize">
          {message.category}
        </span>
        <span className="rounded-full bg-[var(--surface-soft)] px-2 py-1">
          Score {message.importance_score}
        </span>
        {message.is_action_required ? (
          <span className="rounded-full bg-[var(--surface-soft)] px-2 py-1">
            Action needed
          </span>
        ) : null}
      </div>
    </article>
  );
}

function EmailEmptyState({ text }: { text: string }) {
  return (
    <div className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] p-4 text-sm text-[var(--text-muted)]">
      {text}
    </div>
  );
}

function MobileHeader({
  theme,
  nextTheme,
  setTheme
}: {
  theme: ThemeMode;
  nextTheme: ThemeMode;
  setTheme: (theme: ThemeMode) => void;
}) {
  return (
    <header className="sticky top-0 z-30 border-b border-[var(--border-soft)] bg-[var(--sidebar-bg)] px-4 py-3 backdrop-blur-2xl lg:hidden">
      <div className="flex items-center justify-between">
        <button
          type="button"
          aria-label="Open menu"
          className="grid h-10 w-10 place-items-center rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] text-[var(--text-strong)]"
        >
          <Menu className="h-5 w-5" />
        </button>
        <MemoraLogo size="small" />
        <div className="flex items-center gap-2">
          <ThemeToggle
            theme={theme}
            nextTheme={nextTheme}
            setTheme={setTheme}
          />
          <button
            type="button"
            aria-label="Open notifications"
            className="grid h-10 w-10 place-items-center rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] text-[var(--text-strong)]"
          >
            <Bell className="h-5 w-5" />
          </button>
        </div>
      </div>
    </header>
  );
}

function ChatComposer() {
  return (
    <form className="mt-8 w-full max-w-3xl" action="#">
      <div className="rounded-[28px] border border-[var(--border-soft)] bg-[var(--composer-bg)] p-2 shadow-[0_22px_80px_rgba(0,0,0,0.38)] backdrop-blur-2xl">
        <div className="flex items-end gap-2">
          <button
            type="button"
            aria-label="Attach file"
            className="grid h-11 w-11 shrink-0 place-items-center rounded-full text-[var(--text-muted)] transition hover:bg-[var(--surface-hover)] hover:text-[var(--text-strong)]"
          >
            <Paperclip className="h-5 w-5" />
          </button>
          <textarea
            rows={1}
            aria-label="Message Memora"
            placeholder="Message Memora"
            className="max-h-32 min-h-11 flex-1 resize-none bg-transparent px-1 py-3 text-base text-[var(--text-strong)] placeholder:text-[var(--text-muted)] focus:outline-none"
          />
          <button
            type="button"
            aria-label="Voice input"
            className="hidden h-11 w-11 shrink-0 place-items-center rounded-full text-[var(--text-muted)] transition hover:bg-[var(--surface-hover)] hover:text-[var(--text-strong)] sm:grid"
          >
            <Mic className="h-5 w-5" />
          </button>
          <button
            type="submit"
            aria-label="Send message"
            className="grid h-11 w-11 shrink-0 place-items-center rounded-full bg-[var(--send-bg)] text-[var(--send-text)] transition hover:opacity-90"
          >
            <Send className="h-5 w-5" />
          </button>
        </div>
      </div>
    </form>
  );
}

function FocusStrip() {
  return (
    <section className="mb-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      {focusItems.map((item) => (
        <div
          key={item.label}
          className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-4 shadow-surface backdrop-blur-xl"
        >
          <div className="flex items-center justify-between">
            <item.icon className="h-4 w-4 text-[var(--accent)]" />
            <ChevronRight className="h-4 w-4 text-[var(--text-muted)]" />
          </div>
          <p className="mt-4 text-2xl font-semibold text-[var(--text-strong)]">
            {item.value}
          </p>
          <p className="mt-1 text-sm text-[var(--text-muted)]">{item.label}</p>
        </div>
      ))}
    </section>
  );
}

function ThemeToggle({
  theme,
  nextTheme,
  setTheme
}: {
  theme: ThemeMode;
  nextTheme: ThemeMode;
  setTheme: (theme: ThemeMode) => void;
}) {
  const Icon = theme === "dark" ? Sun : Moon;

  return (
    <button
      type="button"
      aria-label={`Switch to ${nextTheme} theme`}
      onClick={() => setTheme(nextTheme)}
      className="grid h-10 w-10 place-items-center rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] text-[var(--text-strong)] transition hover:bg-[var(--surface-hover)]"
    >
      <Icon className="h-4 w-4" />
    </button>
  );
}

function MemoraLogo({ size }: { size: "small" | "large" | "intro" }) {
  const isIntro = size === "intro";
  const imageWidth =
    size === "small" ? 132 : size === "large" ? 210 : 280;
  const imageHeight =
    size === "small" ? 80 : size === "large" ? 126 : 168;
  const imageClass =
    size === "small" ? "w-28" : size === "large" ? "w-44 sm:w-52" : "w-64 sm:w-72";

  return (
    <div className={isIntro ? "text-center" : "flex items-center"}>
      <div className="memora-logo-frame">
        <Image
          src="/memora-logo-transparent.png"
          alt="Memora"
          width={imageWidth}
          height={imageHeight}
          priority
          className={`memora-logo-image h-auto ${imageClass}`}
        />
      </div>
      {isIntro ? (
        <p className="mt-4 text-xs uppercase tracking-[0.28em] text-[var(--text-muted)]">
          Personal AI OS
        </p>
      ) : null}
    </div>
  );
}

async function apiGet<T>(path: string): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    headers: {
      Accept: "application/json"
    }
  });

  return parseApiResponse<T>(response);
}

async function apiPost<T = unknown>(
  path: string,
  body: Record<string, unknown>
): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json"
    },
    body: JSON.stringify(body)
  });

  return parseApiResponse<T>(response);
}

async function parseApiResponse<T>(response: Response): Promise<T> {
  if (response.ok) {
    return response.json() as Promise<T>;
  }

  let message = `Request failed with status ${response.status}`;

  try {
    const payload = await response.json();
    if (
      payload &&
      typeof payload === "object" &&
      "detail" in payload &&
      typeof payload.detail === "string"
    ) {
      message = payload.detail;
    }
  } catch {
    // Keep the generic status message when the backend response is not JSON.
  }

  throw new Error(message);
}

function errorMessage(error: unknown): string {
  if (error instanceof Error) {
    return error.message;
  }

  return "Something went wrong while loading email intelligence.";
}
