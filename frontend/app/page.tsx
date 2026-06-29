"use client";

import Image from "next/image";
import { useEffect, useState } from "react";
import type { ComponentType, SVGProps } from "react";
import {
  Bell,
  Cake,
  CalendarClock,
  ChevronRight,
  Clock3,
  Flame,
  Inbox,
  Menu,
  Mic,
  Moon,
  Paperclip,
  Search,
  Send,
  Settings,
  Sparkles,
  Sun,
  Target,
  TimerReset
} from "lucide-react";

type ThemeMode = "dark" | "light";
type IconType = ComponentType<SVGProps<SVGSVGElement>>;

const modules: Array<{ label: string; icon: IconType; active?: boolean }> = [
  { label: "Chat", icon: Sparkles, active: true },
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
      className="min-h-screen overflow-hidden bg-[var(--app-bg)] text-[var(--text-primary)] transition-colors duration-300"
    >
      {showIntro ? <LogoIntro /> : null}

      <div className="flex min-h-screen">
        <Sidebar theme={theme} nextTheme={nextTheme} setTheme={setTheme} />

        <section className="flex min-w-0 flex-1 flex-col">
          <MobileHeader
            theme={theme}
            nextTheme={nextTheme}
            setTheme={setTheme}
          />

          <div className="flex flex-1 flex-col px-4 pb-4 pt-5 sm:px-6 lg:px-8">
            <div className="mx-auto flex w-full max-w-5xl flex-1 flex-col">
              <TopStatus />

              <section className="flex flex-1 flex-col items-center justify-center py-10 text-center sm:py-14">
                <div className="mb-8 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] px-6 py-4 shadow-surface">
                  <MemoraLogo size="large" />
                </div>

                <p className="text-sm font-medium uppercase tracking-[0.18em] text-[var(--accent)]">
                  Personal AI Operating System
                </p>
                <h1 className="mt-4 max-w-3xl text-3xl font-semibold leading-tight text-[var(--text-strong)] sm:text-5xl">
                  Ready when you are.
                </h1>
                <p className="mt-4 max-w-2xl text-sm leading-6 text-[var(--text-muted)] sm:text-base">
                  Ask Memora to remember, retrieve, schedule, summarize, track,
                  or brief your day.
                </p>

                <ChatComposer />

                <div className="mt-5 flex w-full max-w-3xl flex-wrap justify-center gap-2">
                  {quickActions.map((action) => (
                    <button
                      key={action}
                      type="button"
                      className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] px-3 py-2 text-sm text-[var(--text-primary)] transition hover:border-[var(--accent)] hover:bg-[var(--surface-hover)]"
                    >
                      {action}
                    </button>
                  ))}
                </div>
              </section>

              <FocusStrip />
            </div>
          </div>
        </section>
      </div>
    </main>
  );
}

function LogoIntro() {
  return (
    <div className="memora-intro fixed inset-0 z-50 grid place-items-center bg-[var(--app-bg)]">
      <div className="memora-intro-card rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] px-9 py-8 shadow-[0_28px_90px_rgba(0,0,0,0.52)]">
        <MemoraLogo size="intro" />
      </div>
    </div>
  );
}

function Sidebar({
  theme,
  nextTheme,
  setTheme
}: {
  theme: ThemeMode;
  nextTheme: ThemeMode;
  setTheme: (theme: ThemeMode) => void;
}) {
  return (
    <aside className="hidden h-screen w-[296px] shrink-0 flex-col border-r border-[var(--border-soft)] bg-[var(--sidebar-bg)] px-4 py-5 backdrop-blur-xl lg:flex">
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
            className={`flex h-11 w-full items-center gap-3 rounded-lg px-3 text-left text-sm transition ${
              item.active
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

      <div className="mt-5 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-3">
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
    <header className="sticky top-0 z-30 border-b border-[var(--border-soft)] bg-[var(--app-bg)]/92 px-4 py-3 backdrop-blur lg:hidden">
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

function TopStatus() {
  return (
    <div className="flex items-center justify-between gap-3 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] px-3 py-3 shadow-surface sm:px-4">
      <div className="flex h-10 items-center gap-2 rounded-lg bg-[var(--surface)] px-3 text-sm text-[var(--text-secondary)]">
        <Sparkles className="h-4 w-4 text-[var(--accent)]" />
        <span>Current chat session</span>
      </div>

      <div className="hidden items-center gap-2 rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] px-3 py-2 text-sm text-[var(--text-muted)] md:flex">
        Memory, email, habits, reminders, and briefings are available from the
        side menu.
      </div>

      <button
        type="button"
        className="flex h-10 items-center gap-2 rounded-lg bg-[var(--active-bg)] px-3 text-sm font-medium text-[var(--active-text)]"
      >
        <CalendarClock className="h-4 w-4" />
        <span className="hidden sm:inline">Open briefing</span>
      </button>
    </div>
  );
}

function ChatComposer() {
  return (
    <form className="mt-8 w-full max-w-3xl" action="#">
      <div className="rounded-[28px] border border-[var(--border-soft)] bg-[var(--composer-bg)] p-2 shadow-[0_22px_70px_rgba(0,0,0,0.28)]">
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
            className="grid h-11 w-11 shrink-0 place-items-center rounded-full bg-[var(--active-bg)] text-[var(--active-text)] transition hover:opacity-90"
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
          className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-4 shadow-surface"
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
      <div className="rounded-lg border border-[var(--logo-border)] bg-black px-3 py-2 shadow-lift">
        <Image
          src="/memora-logo.png"
          alt="Memora"
          width={imageWidth}
          height={imageHeight}
          priority
          className={`h-auto ${imageClass}`}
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
