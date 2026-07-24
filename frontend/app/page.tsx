"use client";

import Image from "next/image";
import { useCallback, useEffect, useRef, useState } from "react";
import type {
  ComponentType,
  Dispatch,
  FormEvent,
  SetStateAction,
  SVGProps
} from "react";
import {
  AlertCircle,
  Activity,
  Bell,
  Cake,
  CalendarClock,
  Check,
  ChevronRight,
  Clapperboard,
  Clock3,
  ExternalLink,
  FileText,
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
  Shield,
  Sparkles,
  Sun,
  Target,
  TimerReset,
  Unplug,
  X
} from "lucide-react";
import { authenticatedFetch } from "@/lib/auth";

type ThemeMode = "dark" | "light";
type IconType = ComponentType<SVGProps<SVGSVGElement>>;
type ModuleLabel =
  | "Chat"
  | "Memories"
  | "Daily Briefing"
  | "Habits"
  | "Documents"
  | "Tasks"
  | "Reminders"
  | "Birthdays"
  | "Admin";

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

type EmailSyncResponse = {
  total_messages: number;
  inserted_count: number;
  updated_count: number;
  skipped_count: number;
  failed_count: number;
  deleted_count: number;
  page_count: number;
  completed_successfully: boolean;
};

type AdminUserRead = {
  id: number;
  email: string;
  display_name: string;
  role: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
};

type DailyBriefingItem = {
  source_type: string;
  source_id?: number | null;
  source_external_id?: string | null;
  title: string;
  summary?: string | null;
  priority: "low" | "medium" | "high" | "urgent" | string;
  due_at?: string | null;
  url?: string | null;
  metadata?: Record<string, unknown>;
};

type DailyBriefingSection = {
  section_type: string;
  title: string;
  summary?: string | null;
  items: DailyBriefingItem[];
};

type DailyBriefing = {
  id: number;
  user_id: number;
  briefing_date: string;
  title: string;
  status: "draft" | "generated" | "failed" | "archived" | string;
  sections: DailyBriefingSection[];
  generated_text?: string | null;
  source_counts: Record<string, number>;
  created_at: string;
  updated_at: string;
  generated_at?: string | null;
  archived_at?: string | null;
  error_message?: string | null;
  briefing_metadata: Record<string, unknown>;
};

type DailyBriefingRunResponse = {
  briefing: DailyBriefing;
  notification_id?: number | null;
  created_new_briefing: boolean;
  reused_existing_briefing: boolean;
};

type DailyBriefingPreference = {
  id: number;
  user_id: number;
  delivery_time: string;
  timezone: string;
  schedule_type: "daily" | "weekdays";
  enabled: boolean;
  notification_channel: "in_app" | "push" | "email";
  selected_email_accounts: EmailAccount[];
  last_generated_at?: string | null;
  next_run_at?: string | null;
  created_at: string;
  updated_at: string;
};

type OpportunityPreference = {
  id: number;
  user_id: number;
  age_group?: string | null;
  career_stage: string;
  interests: string[];
  preferred_locations: string[];
  work_mode: string;
  enabled: boolean;
  created_at: string;
  updated_at: string;
};

const OPPORTUNITY_INTERESTS = [
  ["jobs", "Jobs"],
  ["internships", "Internships"],
  ["business", "Business & startups"],
  ["offers", "Offers & deals"],
  ["hackathons", "Hackathons"],
  ["scholarships", "Scholarships"],
  ["fellowships", "Fellowships"],
  ["competitions", "Competitions"]
] as const;

const OPPORTUNITY_AGE_GROUPS = [
  ["under_18", "Under 18"],
  ["18_20", "18-20"],
  ["21_24", "21-24"],
  ["25_34", "25-34"],
  ["35_44", "35-44"],
  ["45_plus", "45+"]
] as const;

type NotificationRead = {
  id: number;
  title: string;
  message: string;
  notification_type: string;
  notification_channel: string;
  status: "pending" | "delivered" | "read" | "archived" | "failed" | string;
  priority: "low" | "medium" | "high" | "urgent" | string;
  created_at: string;
  delivered_at?: string | null;
  read_at?: string | null;
  error_message?: string | null;
  notification_metadata?: Record<string, unknown> | null;
};

type HabitRead = {
  id: number;
  user_id: number;
  title: string;
  description?: string | null;
  frequency: "daily" | "weekly" | "monthly" | string;
  schedule_mode: "fixed" | "flexible" | string;
  target_count: number;
  days_of_week: number[];
  day_of_month?: number | null;
  monthly_overflow_policy?: string | null;
  start_date: string;
  end_date?: string | null;
  timezone: string;
  reminder_times: string[];
  status: "active" | "paused" | "archived" | string;
  current_streak: number;
  longest_streak: number;
  total_completions: number;
  created_at: string;
  updated_at: string;
};

type HabitDashboardItem = {
  habit_id: number;
  completion_id?: number | null;
  title: string;
  frequency: "daily" | "weekly" | "monthly" | string;
  schedule_mode: "fixed" | "flexible" | string;
  timezone: string;
  period_start: string;
  period_end: string;
  status: "pending" | "completed" | "missed" | "skipped" | string;
  completion_count: number;
  target_count: number;
  progress_percentage: number;
  current_streak: number;
  longest_streak: number;
  reminder_times: string[];
};

type HabitDashboard = {
  as_of_date: string;
  generated_at: string;
  active_habits: number;
  due_on_date: number;
  completed_due: number;
  pending_due: number;
  missed_due: number;
  skipped_due: number;
  best_current_streak: number;
  total_completions: number;
  items: HabitDashboardItem[];
};

type HabitCompletion = {
  id: number;
  habit_id: number;
  user_id: number;
  period_start: string;
  period_end: string;
  status: string;
  completion_count: number;
  target_count_snapshot: number;
  completed_at?: string | null;
  missed_at?: string | null;
};

type TaskRead = {
  id: number;
  user_id: number;
  title: string;
  description?: string | null;
  status: "pending" | "in_progress" | "completed" | "archived" | string;
  priority: "low" | "medium" | "high" | "urgent" | string;
  due_date?: string | null;
  category?: string | null;
  created_at: string;
  updated_at: string;
  completed_at?: string | null;
  archived_at?: string | null;
};

type ReminderRead = {
  id: number;
  user_id: number;
  title: string;
  note?: string | null;
  status: "pending" | "completed" | "archived" | string;
  priority: "low" | "medium" | "high" | "urgent" | string;
  due_at: string;
  created_at: string;
  updated_at: string;
  completed_at?: string | null;
  archived_at?: string | null;
  reminder_metadata?: Record<string, unknown> | null;
};

type BirthdayRead = {
  id: number;
  user_id: number;
  name: string;
  birth_month: number;
  birth_day: number;
  birth_year?: number | null;
  relationship?: string | null;
  email?: string | null;
  phone?: string | null;
  notes?: string | null;
  timezone: string;
  reminder_days_before: number[];
  reminder_time: string;
  leap_day_policy: string;
  status: "active" | "archived" | string;
  created_at: string;
  updated_at: string;
  archived_at?: string | null;
  birthday_metadata?: Record<string, unknown> | null;
};

type BirthdayUpcomingRead = BirthdayRead & {
  as_of_date: string;
  next_occurrence: string;
  days_until: number;
  turning_age?: number | null;
};

type ChatApiResponse = {
  assistant_response: string;
  conversation_id: number;
  user_message_id: number;
  assistant_message_id?: number | null;
  saved_memory_id?: number | null;
  created_task_id?: number | null;
  created_watchlist_item_id?: number | null;
  created_reminder_id?: number | null;
  created_notification_id?: number | null;
  created_habit_id?: number | null;
  created_birthday_id?: number | null;
  returned_document_id?: number | null;
  returned_document_title?: string | null;
  returned_document_file_name?: string | null;
  returned_document_file_path?: string | null;
  returned_document_mime_type?: string | null;
  returned_document_sources?: string[] | null;
};

type DocumentRead = {
  id: number;
  user_id: number;
  title: string;
  document_type: string;
  owner_name?: string | null;
  file_name: string;
  file_path: string;
  mime_type: string;
  file_size: number;
  storage_provider: string;
  sensitivity: string;
  processing_status: string;
  extraction_error?: string | null;
  summary?: string | null;
  keywords: string[];
  status: "active" | "archived" | string;
  created_at: string;
  updated_at: string;
  archived_at?: string | null;
};

type ChatReturnedDocument = {
  id: number;
  title: string;
  fileName: string;
  filePath?: string | null;
  mimeType?: string | null;
  sources: string[];
};

type ChatThreadMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  document?: ChatReturnedDocument | null;
};

const API_BASE_URL = resolveApiBaseUrl();

function resolveApiBaseUrl(): string {
  const configuredUrl = process.env.NEXT_PUBLIC_API_BASE_URL?.trim();

  if (configuredUrl) {
    return configuredUrl.replace(/\/$/, "");
  }

  if (typeof window !== "undefined") {
    const backendHostname =
      window.location.hostname === "localhost"
        ? "127.0.0.1"
        : window.location.hostname;

    return `${window.location.protocol}//${backendHostname}:8000`;
  }

  return "http://127.0.0.1:8000";
}

const DEFAULT_TIMEZONE = "Asia/Kolkata";
const API_REQUEST_TIMEOUT_MS = 30000;
const CHAT_REQUEST_TIMEOUT_MS = 65000;
const DOCUMENT_UPLOAD_TIMEOUT_MS = 180000;
const DAILY_BRIEFING_GENERATION_TIMEOUT_MS = 120000;
const NOTIFICATION_POLL_INTERVAL_MS = 30_000;
const SHOWN_BROWSER_NOTIFICATIONS_KEY = "memora-shown-browser-notifications";

const modules: Array<{ label: ModuleLabel; icon: IconType }> = [
  { label: "Chat", icon: Sparkles },
  { label: "Memories", icon: Search },
  { label: "Daily Briefing", icon: CalendarClock },
  { label: "Habits", icon: Flame },
  { label: "Documents", icon: FileText },
  { label: "Tasks", icon: Target },
  { label: "Reminders", icon: Clock3 },
  { label: "Birthdays", icon: Cake },
  { label: "Admin", icon: Shield }
];

const DAILY_BRIEFING_SECTION_ORDER: Record<string, number> = {
  emails: 0,
  tasks: 1,
  habits: 2,
  reminders: 3,
  birthdays: 4,
  watchlist: 5,
  memories: 6
};

const sessionItems = [
  "Current conversation",
  "Today's plan",
  "Recent memory context",
  "Pending actions"
];

export default function Home() {
  const [showIntro, setShowIntro] = useState(true);
  const [theme, setTheme] = useState<ThemeMode>("dark");
  const [activeModule, setActiveModule] = useState<ModuleLabel>("Chat");
  const [chatConversationId, setChatConversationId] = useState<number | null>(
    null
  );
  const [chatMessages, setChatMessages] = useState<ChatThreadMessage[]>([]);
  const [chatDraft, setChatDraft] = useState("");
  const [chatSending, setChatSending] = useState(false);
  const [chatUploading, setChatUploading] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [notifications, setNotifications] = useState<NotificationRead[]>([]);
  const [notificationsLoading, setNotificationsLoading] = useState(true);
  const [notificationsError, setNotificationsError] = useState<string | null>(
    null
  );

  const loadNotifications = useCallback(async () => {
    try {
      const nextNotifications = await apiGet<NotificationRead[]>(
        "/notifications?include_archived=false&include_expired=false&limit=50"
      );
      setNotifications(nextNotifications);
      setNotificationsError(null);
      showForegroundBrowserNotifications(nextNotifications);
    } catch (caughtError) {
      setNotificationsError(errorMessage(caughtError, "notifications"));
    } finally {
      setNotificationsLoading(false);
    }
  }, []);

  useEffect(() => {
    const introTimer = window.setTimeout(() => {
      setShowIntro(false);
    }, 2200);

    return () => window.clearTimeout(introTimer);
  }, []);

  useEffect(() => {
    void loadNotifications();
    const pollTimer = window.setInterval(
      () => void loadNotifications(),
      NOTIFICATION_POLL_INTERVAL_MS
    );

    return () => window.clearInterval(pollTimer);
  }, [loadNotifications]);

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
          notificationCount={unreadNotificationCount(notifications)}
          notificationsOpen={notificationsOpen}
          theme={theme}
          nextTheme={nextTheme}
          setActiveModule={setActiveModule}
          setNotificationsOpen={setNotificationsOpen}
          setTheme={setTheme}
        />

        <section className="flex min-h-0 min-w-0 flex-1 flex-col">
          <MobileHeader
            notificationCount={unreadNotificationCount(notifications)}
            notificationsOpen={notificationsOpen}
            theme={theme}
            nextTheme={nextTheme}
            setNotificationsOpen={setNotificationsOpen}
            setTheme={setTheme}
          />

          <div className="flex min-h-0 flex-1 flex-col overflow-hidden px-4 pb-4 pt-5 sm:px-6 lg:px-8">
            <div className="mx-auto flex min-h-0 w-full max-w-5xl flex-1 flex-col">
              {activeModule === "Daily Briefing" ? (
                <DailyBriefingWorkspace setActiveModule={setActiveModule} />
              ) : activeModule === "Habits" ? (
                <HabitWorkspace />
              ) : activeModule === "Documents" ? (
                <DocumentVaultWorkspace />
              ) : activeModule === "Tasks" ? (
                <TaskWorkspace />
              ) : activeModule === "Reminders" ? (
                <ReminderWorkspace />
              ) : activeModule === "Birthdays" ? (
                <BirthdayWorkspace />
              ) : activeModule === "Admin" ? (
                <AdminWorkspace />
              ) : (
                <ChatHome
                  conversationId={chatConversationId}
                  draft={chatDraft}
                  error={chatError}
                  messages={chatMessages}
                  sending={chatSending}
                  uploading={chatUploading}
                  setActiveModule={setActiveModule}
                  setConversationId={setChatConversationId}
                  setDraft={setChatDraft}
                  setError={setChatError}
                  setMessages={setChatMessages}
                  setSending={setChatSending}
                  setUploading={setChatUploading}
                />
              )}
            </div>
          </div>
        </section>
      </div>

      <NotificationCenter
        error={notificationsError}
        loading={notificationsLoading}
        notifications={notifications}
        open={notificationsOpen}
        onClose={() => setNotificationsOpen(false)}
        onRefresh={loadNotifications}
        onOpenDailyBriefing={() => {
          setActiveModule("Daily Briefing");
          setNotificationsOpen(false);
        }}
      />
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
  notificationCount,
  notificationsOpen,
  theme,
  nextTheme,
  setActiveModule,
  setNotificationsOpen,
  setTheme
}: {
  activeModule: ModuleLabel;
  notificationCount: number;
  notificationsOpen: boolean;
  theme: ThemeMode;
  nextTheme: ThemeMode;
  setActiveModule: (module: ModuleLabel) => void;
  setNotificationsOpen: (open: boolean) => void;
  setTheme: (theme: ThemeMode) => void;
}) {
  return (
    <aside className="hidden h-screen w-[296px] shrink-0 flex-col border-r border-[var(--border-soft)] bg-[var(--sidebar-bg)] px-4 py-5 backdrop-blur-2xl lg:flex">
      <div className="flex items-center justify-between gap-2 px-2">
        <MemoraLogo size="small" />
        <div className="flex items-center gap-2">
          <NotificationBell
            count={notificationCount}
            open={notificationsOpen}
            onClick={() => setNotificationsOpen(!notificationsOpen)}
          />
          <ThemeToggle
            theme={theme}
            nextTheme={nextTheme}
            setTheme={setTheme}
          />
        </div>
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

function ChatHome({
  conversationId,
  draft,
  error,
  messages,
  sending,
  uploading,
  setActiveModule,
  setConversationId,
  setDraft,
  setError,
  setMessages,
  setSending,
  setUploading
}: {
  conversationId: number | null;
  draft: string;
  error: string | null;
  messages: ChatThreadMessage[];
  sending: boolean;
  uploading: boolean;
  setActiveModule: (module: ModuleLabel) => void;
  setConversationId: Dispatch<SetStateAction<number | null>>;
  setDraft: Dispatch<SetStateAction<string>>;
  setError: Dispatch<SetStateAction<string | null>>;
  setMessages: Dispatch<SetStateAction<ChatThreadMessage[]>>;
  setSending: Dispatch<SetStateAction<boolean>>;
  setUploading: Dispatch<SetStateAction<boolean>>;
}) {
  const chatScrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const scrollContainer = chatScrollRef.current;

    if (!scrollContainer) {
      return;
    }

    scrollContainer.scrollTo({
      top: scrollContainer.scrollHeight,
      behavior: "smooth"
    });
  }, [messages.length, sending, uploading]);

  async function sendMessage(message: string) {
    const cleanedMessage = message.trim();

    if (!cleanedMessage || sending) {
      return;
    }

    const optimisticUserMessage: ChatThreadMessage = {
      id: `user-${Date.now()}`,
      role: "user",
      content: cleanedMessage
    };

    setMessages((currentMessages) => [
      ...currentMessages,
      optimisticUserMessage
    ]);
    setDraft("");
    setSending(true);
    setError(null);

    try {
      const response = await apiPost<ChatApiResponse>(
        "/chat",
        {
          message: cleanedMessage,
          conversation_id: conversationId,
          user_id: 1
        },
        CHAT_REQUEST_TIMEOUT_MS
      );

      setConversationId(response.conversation_id);
      setMessages((currentMessages) => [
        ...currentMessages,
        {
          id: `assistant-${response.assistant_message_id ?? Date.now()}`,
          role: "assistant",
          content: response.assistant_response,
          document: chatReturnedDocument(response)
        }
      ]);

      if (response.created_habit_id) {
        setActiveModule("Habits");
      } else if (response.created_birthday_id) {
        setActiveModule("Birthdays");
      } else if (response.created_reminder_id) {
        setActiveModule("Reminders");
      } else if (response.created_task_id) {
        setActiveModule("Tasks");
      }
    } catch (caughtError) {
      setError(errorMessage(caughtError, "chat"));
    } finally {
      setSending(false);
    }
  }

  async function uploadDocument(file: File) {
    if (sending || uploading) {
      return;
    }

    const formData = new FormData();
    formData.append("file", file);
    formData.append("title", fileNameToTitle(file.name));
    formData.append("document_type", "other");
    formData.append("sensitivity", "medium");
    formData.append("user_id", "1");

    setUploading(true);
    setError(null);

    try {
      const document = await apiForm<DocumentRead>(
        "/documents/upload",
        formData,
      );

      setMessages((currentMessages) => [
        ...currentMessages,
        {
          id: `assistant-upload-${document.id}-${Date.now()}`,
          role: "assistant",
          content: `Saved your document: ${document.title}.`,
          document: documentReadToChatDocument(document)
        }
      ]);
    } catch (caughtError) {
      setError(errorMessage(caughtError, "document upload"));
    } finally {
      setUploading(false);
    }
  }

  return (
    <>
      <section className="flex h-full min-h-0 flex-1 flex-col items-center text-center">
        <div
          ref={chatScrollRef}
          className={`flex min-h-0 w-full flex-1 flex-col overflow-y-auto overscroll-contain py-8 sm:py-10 ${
            messages.length === 0
              ? "items-center justify-center"
              : "items-center justify-start"
          }`}
        >
          {messages.length === 0 ? (
            <>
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
                Ask Memora to remember, retrieve, schedule, summarize, track, or
                brief your day.
              </p>
            </>
          ) : (
            <div className="flex w-full max-w-3xl flex-col space-y-3 text-left">
              {messages.map((message) => (
                <div
                  key={message.id}
                  className={`flex ${
                    message.role === "user" ? "justify-end" : "justify-start"
                  }`}
                >
                  <div
                    className={`max-w-[86%] rounded-lg border border-[var(--border-soft)] px-4 py-3 text-sm leading-6 shadow-surface ${
                      message.role === "user"
                        ? "bg-[var(--send-bg)] text-[var(--send-text)]"
                        : "bg-[var(--surface-soft)] text-[var(--text-primary)]"
                    }`}
                  >
                    <p>{message.content}</p>
                    {message.role === "assistant" && message.document ? (
                      <ChatDocumentCard document={message.document} />
                    ) : null}
                  </div>
                </div>
              ))}
              {sending ? (
                <div className="flex justify-start">
                  <ChatActivityIndicator label="Memora is responding" />
                </div>
              ) : null}
              {uploading ? (
                <div className="flex justify-start">
                  <ChatActivityIndicator label="Memora is saving the document" />
                </div>
              ) : null}
            </div>
          )}
        </div>

        {error ? (
          <div className="mb-3 flex w-full max-w-3xl shrink-0 items-start gap-2 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-3 text-left text-sm text-[var(--text-primary)]">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[var(--accent)]" />
            <span>{error}</span>
          </div>
        ) : null}

        <div className="flex w-full shrink-0 justify-center pb-4 pt-2 sm:pb-6">
          <ChatComposer
            draft={draft}
            sending={sending || uploading}
            setDraft={setDraft}
            onSend={sendMessage}
            onUpload={uploadDocument}
          />
        </div>
      </section>
    </>
  );
}

function ChatActivityIndicator({ label }: { label: string }) {
  return (
    <div
      role="status"
      aria-label={label}
      className="inline-flex h-11 items-center gap-1.5 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] px-4 shadow-surface"
    >
      <span className="memora-typing-dot" />
      <span className="memora-typing-dot" />
      <span className="memora-typing-dot" />
      <span className="sr-only">{label}</span>
    </div>
  );
}

function chatReturnedDocument(
  response: ChatApiResponse
): ChatReturnedDocument | null {
  if (!response.returned_document_id) {
    return null;
  }

  return {
    id: response.returned_document_id,
    title:
      response.returned_document_title ||
      response.returned_document_file_name ||
      "Returned document",
    fileName: response.returned_document_file_name || "Document",
    filePath: response.returned_document_file_path,
    mimeType: response.returned_document_mime_type,
    sources: Array.isArray(response.returned_document_sources)
      ? response.returned_document_sources
      : []
  };
}

function documentReadToChatDocument(document: DocumentRead): ChatReturnedDocument {
  return {
    id: document.id,
    title: document.title,
    fileName: document.file_name,
    filePath: document.file_path,
    mimeType: document.mime_type,
    sources: []
  };
}

function fileNameToTitle(fileName: string) {
  const baseName = fileName.replace(/\.[^/.]+$/, "");
  return baseName
    .replace(/[_-]+/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .replace(/\b\w/g, (character) => character.toUpperCase());
}

function ChatDocumentCard({ document }: { document: ChatReturnedDocument }) {
  const fileKind = documentFileKind(document);
  const downloadUrl = `${API_BASE_URL}/documents/${document.id}/download`;

  return (
    <div className="mt-3 flex items-center gap-3 rounded-lg border border-[var(--border-soft)] bg-[rgba(4,12,14,0.32)] p-3 shadow-surface">
      <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-lg border border-[var(--border-soft)] bg-[var(--active-bg)] text-[var(--active-text)]">
        <FileText className="h-5 w-5" />
      </div>

      <div className="min-w-0 flex-1">
        <div className="flex min-w-0 items-center gap-2">
          <p className="truncate text-sm font-semibold text-[var(--text-strong)]">
            {document.title}
          </p>
          <span className="shrink-0 rounded-full border border-[var(--border-soft)] bg-[var(--surface-soft)] px-2 py-0.5 text-[11px] font-semibold uppercase tracking-[0.12em] text-[var(--text-muted)]">
            {fileKind}
          </span>
        </div>
      </div>

      <a
        href={downloadUrl}
        target="_blank"
        rel="noreferrer"
        aria-label={`Open ${document.title}`}
        className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-[var(--active-bg)] text-[var(--active-text)] transition hover:opacity-90"
      >
        <ExternalLink className="h-4 w-4" />
      </a>
    </div>
  );
}

function documentFileKind(document: ChatReturnedDocument) {
  const mimeType = document.mimeType?.toLowerCase() ?? "";
  const fileName = document.fileName.toLowerCase();

  if (mimeType.includes("pdf") || fileName.endsWith(".pdf")) {
    return "PDF";
  }

  if (
    mimeType.includes("word") ||
    fileName.endsWith(".doc") ||
    fileName.endsWith(".docx")
  ) {
    return "DOC";
  }

  if (mimeType.includes("text") || fileName.endsWith(".txt")) {
    return "TXT";
  }

  return "FILE";
}

function humanizeSource(source: string) {
  return source
    .split("_")
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

function humanizeLabel(value: string) {
  return humanizeSource(value.toLowerCase());
}

function formatFileSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) {
    return "0 B";
  }

  const units = ["B", "KB", "MB", "GB"];
  let size = bytes;
  let unitIndex = 0;

  while (size >= 1024 && unitIndex < units.length - 1) {
    size /= 1024;
    unitIndex += 1;
  }

  const precision = unitIndex === 0 || size >= 10 ? 0 : 1;
  return `${size.toFixed(precision)} ${units[unitIndex]}`;
}

function EmailWorkspace() {
  const [accounts, setAccounts] = useState<EmailAccount[]>([]);
  const [stats, setStats] = useState<EmailStats | null>(null);
  const [messages, setMessages] = useState<EmailMessage[]>([]);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [disconnecting, setDisconnecting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [syncMessage, setSyncMessage] = useState<string | null>(null);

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
      const loginHint = primaryAccount?.email_address
        ? `?login_hint=${encodeURIComponent(primaryAccount.email_address)}`
        : "";
      const response = await apiGet<{ authorization_url: string }>(
        `/emails/accounts/gmail/connect${loginHint}`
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
    setSyncMessage(null);

    try {
      const result = await apiPost<EmailSyncResponse>(
        `/emails/accounts/${primaryAccount.id}/sync`,
        {
          page_size: 25,
          max_pages: 2,
          max_retries: 2
        }
      );
      const changedCount = result.inserted_count + result.updated_count;
      setSyncMessage(
        result.completed_successfully
          ? changedCount > 0
            ? `Sync complete. ${changedCount} relevant email${changedCount === 1 ? "" : "s"} added or updated.`
            : "Sync complete. No new opportunities today."
          : `Sync finished with ${result.failed_count} failed email${result.failed_count === 1 ? "" : "s"}.`
      );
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
  const reconnectRequired =
    error?.toLowerCase().includes("reconnect gmail") ?? false;

  return (
    <section className="flex h-full min-h-0 flex-1 flex-col overflow-y-auto overscroll-contain py-5">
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
              {primaryAccount?.last_synced_at ? (
                <p className="mt-1 text-xs text-[var(--text-muted)]">
                  Last synced {formatDateTime(primaryAccount.last_synced_at)}
                </p>
              ) : null}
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
                {reconnectRequired ? (
                  <button
                    type="button"
                    onClick={() => void connectGmail()}
                    disabled={syncing || disconnecting}
                    className="inline-flex h-10 items-center gap-2 rounded-lg bg-[var(--send-bg)] px-3 text-sm font-medium text-[var(--send-text)] transition hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    <Inbox className="h-4 w-4" />
                    Reconnect Gmail
                  </button>
                ) : null}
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
          {syncMessage ? (
            <p className="mt-3 text-sm text-[var(--text-secondary)]">
              {syncMessage}
            </p>
          ) : null}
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

          <div className="mt-4 max-h-[360px] space-y-3 overflow-y-auto overscroll-contain">
            {loading ? (
              <EmailEmptyState text="Loading email intelligence..." />
            ) : messages.length === 0 ? (
              <EmailEmptyState text="No new opportunities today." />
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

function OpportunityPreferencePanel({ onSaved }: { onSaved: () => void }) {
  const [ageGroup, setAgeGroup] = useState("");
  const [careerStage, setCareerStage] = useState("any");
  const [interests, setInterests] = useState<string[]>([]);
  const [workMode, setWorkMode] = useState("any");
  const [locations, setLocations] = useState("");
  const [enabled, setEnabled] = useState(true);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;

    async function loadPreference() {
      try {
        const preference = await apiGet<OpportunityPreference>(
          "/opportunity-preferences"
        );
        if (!active) return;
        setAgeGroup(preference.age_group ?? "");
        setCareerStage(preference.career_stage);
        setInterests(preference.interests);
        setWorkMode(preference.work_mode);
        setLocations(preference.preferred_locations.join(", "));
        setEnabled(preference.enabled);
      } catch (caughtError) {
        const nextError = errorMessage(caughtError);
        if (active && !nextError.toLowerCase().includes("not found")) {
          setError(nextError);
        }
      } finally {
        if (active) setLoading(false);
      }
    }

    void loadPreference();
    return () => {
      active = false;
    };
  }, []);

  function toggleInterest(interest: string) {
    setInterests((current) =>
      current.includes(interest)
        ? current.filter((item) => item !== interest)
        : [...current, interest]
    );
  }

  async function savePreference(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setError(null);
    setMessage(null);

    try {
      await apiPut<OpportunityPreference>("/opportunity-preferences", {
        age_group: ageGroup || null,
        career_stage: careerStage,
        interests,
        preferred_locations: locations
          .split(",")
          .map((location) => location.trim())
          .filter(Boolean),
        work_mode: workMode,
        enabled
      });
      setMessage("Opportunity preferences saved.");
      onSaved();
    } catch (caughtError) {
      setError(errorMessage(caughtError));
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="mt-4 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-4 shadow-surface backdrop-blur-xl">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h2 className="text-lg font-semibold text-[var(--text-strong)]">
            Opportunity preferences
          </h2>
          <p className="mt-1 text-sm text-[var(--text-muted)]">
            Help Memora rank useful opportunities. Age is optional and only
            used when an email states eligibility.
          </p>
        </div>
        <label className="inline-flex items-center gap-2 text-sm font-medium text-[var(--text-primary)]">
          <input
            type="checkbox"
            checked={enabled}
            onChange={(event) => setEnabled(event.target.checked)}
            className="h-4 w-4 accent-[var(--accent)]"
          />
          Use preferences
        </label>
      </div>

      {loading ? (
        <p className="mt-4 text-sm text-[var(--text-muted)]">
          Loading preferences...
        </p>
      ) : (
        <form className="mt-4" onSubmit={savePreference}>
          <div className="grid gap-3 md:grid-cols-3">
            <label className="text-sm font-medium text-[var(--text-primary)]">
              Age group
              <select
                value={ageGroup}
                onChange={(event) => setAgeGroup(event.target.value)}
                className="mt-1 h-10 w-full rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] px-3 text-sm text-[var(--text-strong)]"
              >
                <option value="">Prefer not to use</option>
                <option value="under_18">Under 18</option>
                <option value="18_20">18-20</option>
                <option value="21_24">21-24</option>
                <option value="25_34">25-34</option>
                <option value="35_44">35-44</option>
                <option value="45_plus">45+</option>
              </select>
            </label>
            <label className="text-sm font-medium text-[var(--text-primary)]">
              Career stage
              <select
                value={careerStage}
                onChange={(event) => setCareerStage(event.target.value)}
                className="mt-1 h-10 w-full rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] px-3 text-sm text-[var(--text-strong)]"
              >
                <option value="any">Any</option>
                <option value="student">Student</option>
                <option value="recent_graduate">Recent graduate</option>
                <option value="early_career">Early career</option>
                <option value="experienced">Experienced</option>
                <option value="career_switcher">Career switcher</option>
              </select>
            </label>
            <label className="text-sm font-medium text-[var(--text-primary)]">
              Work mode
              <select
                value={workMode}
                onChange={(event) => setWorkMode(event.target.value)}
                className="mt-1 h-10 w-full rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] px-3 text-sm text-[var(--text-strong)]"
              >
                <option value="any">Any</option>
                <option value="remote">Remote</option>
                <option value="hybrid">Hybrid</option>
                <option value="onsite">On-site</option>
              </select>
            </label>
          </div>

          <div className="mt-4">
            <p className="text-sm font-medium text-[var(--text-primary)]">
              Interested in
            </p>
            <div className="mt-2 flex flex-wrap gap-x-4 gap-y-2">
              {OPPORTUNITY_INTERESTS.map(([value, label]) => (
                <label
                  key={value}
                  className="inline-flex items-center gap-2 text-sm text-[var(--text-secondary)]"
                >
                  <input
                    type="checkbox"
                    checked={interests.includes(value)}
                    onChange={() => toggleInterest(value)}
                    className="h-4 w-4 accent-[var(--accent)]"
                  />
                  {label}
                </label>
              ))}
            </div>
          </div>

          <label className="mt-4 block text-sm font-medium text-[var(--text-primary)]">
            Preferred locations
            <input
              value={locations}
              onChange={(event) => setLocations(event.target.value)}
              placeholder="Hyderabad, Bengaluru, Remote India"
              className="mt-1 h-10 w-full rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] px-3 text-sm text-[var(--text-strong)] placeholder:text-[var(--text-muted)]"
            />
          </label>

          <div className="mt-4 flex flex-wrap items-center gap-3">
            <button
              type="submit"
              disabled={saving}
              className="inline-flex h-10 items-center gap-2 rounded-lg bg-[var(--send-bg)] px-3 text-sm font-medium text-[var(--send-text)] transition hover:opacity-90 disabled:opacity-60"
            >
              {saving ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Check className="h-4 w-4" />
              )}
              Save preferences
            </button>
            {message ? (
              <span className="text-sm text-[var(--text-secondary)]">
                {message}
              </span>
            ) : null}
            {error ? (
              <span className="text-sm text-[var(--text-primary)]">
                {error}
              </span>
            ) : null}
          </div>
        </form>
      )}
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
        <span className="rounded-full bg-[var(--surface-soft)] px-2 py-1">
          {formatDateTime(message.received_at)}
        </span>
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

function DailyBriefingWorkspace({
  setActiveModule
}: {
  setActiveModule: (module: ModuleLabel) => void;
}) {
  const [briefing, setBriefing] = useState<DailyBriefing | null>(null);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [forceGenerating, setForceGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [missingToday, setMissingToday] = useState(false);

  const loadBriefing = useCallback(async (showLoading = true) => {
    if (showLoading) {
      setLoading(true);
    }
    setError(null);
    setMissingToday(false);

    try {
      const todayBriefing = await apiGet<DailyBriefing>(
        `/daily-briefings/today?timezone=${encodeURIComponent(
          DEFAULT_TIMEZONE
        )}`
      );
      setBriefing(todayBriefing);
    } catch (caughtError) {
      const message = errorMessage(caughtError, "daily briefing");

      if (message.toLowerCase().includes("not found")) {
        setBriefing(null);
        setMissingToday(true);
      } else {
        setError(message);
      }
    } finally {
      if (showLoading) {
        setLoading(false);
      }
    }
  }, []);

  async function generateBriefing(forceRegenerate: boolean) {
    if (forceRegenerate) {
      setForceGenerating(true);
    } else {
      setGenerating(true);
    }
    setError(null);

    try {
      const result = await apiPost<DailyBriefingRunResponse>(
        "/daily-briefings/generate",
        {
          timezone: DEFAULT_TIMEZONE,
          force_regenerate: forceRegenerate
        },
        DAILY_BRIEFING_GENERATION_TIMEOUT_MS
      );
      setBriefing(result.briefing);
      setMissingToday(false);
    } catch (caughtError) {
      setError(errorMessage(caughtError, "daily briefing"));
    } finally {
      setGenerating(false);
      setForceGenerating(false);
    }
  }

  useEffect(() => {
    void loadBriefing();
    const refreshTimer = window.setInterval(
      () => void loadBriefing(false),
      NOTIFICATION_POLL_INTERVAL_MS
    );

    return () => window.clearInterval(refreshTimer);
  }, [loadBriefing]);

  const orderedSections = [...(briefing?.sections ?? [])].sort(
    (left, right) =>
      (DAILY_BRIEFING_SECTION_ORDER[left.section_type] ?? 99) -
      (DAILY_BRIEFING_SECTION_ORDER[right.section_type] ?? 99)
  );
  const visibleSections = orderedSections.filter(
    (section) =>
      section.items.length > 0 || section.section_type === "emails"
  );
  const emailRefresh = briefing?.briefing_metadata?.email_refresh;
  const refreshedEmailAccountIds =
    emailRefresh &&
    typeof emailRefresh === "object" &&
    "refreshed_account_ids" in emailRefresh &&
    Array.isArray(emailRefresh.refreshed_account_ids)
      ? emailRefresh.refreshed_account_ids
      : [];
  const failedEmailAccountIds =
    emailRefresh &&
    typeof emailRefresh === "object" &&
    "failed_account_ids" in emailRefresh &&
    Array.isArray(emailRefresh.failed_account_ids)
      ? emailRefresh.failed_account_ids
      : [];

  return (
    <section className="flex h-full min-h-0 flex-1 flex-col overflow-y-auto overscroll-contain py-5">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--accent)]">
            Daily Briefing
          </p>
          <h1 className="mt-3 text-3xl font-semibold text-[var(--text-strong)] sm:text-4xl">
            Your day, already organized.
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-[var(--text-muted)]">
            Generate a concise briefing from emails, habits, tasks, reminders,
            birthdays, watchlist items, and memory context.
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => void loadBriefing()}
            disabled={loading || generating || forceGenerating}
            className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] px-3 text-sm font-medium text-[var(--text-primary)] transition hover:bg-[var(--surface-hover)] disabled:cursor-not-allowed disabled:opacity-60"
          >
            {loading ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <RefreshCw className="h-4 w-4" />
            )}
            Refresh
          </button>
          <button
            type="button"
            onClick={() => void generateBriefing(false)}
            disabled={generating || forceGenerating}
            className="inline-flex h-10 items-center justify-center gap-2 rounded-lg bg-[var(--send-bg)] px-3 text-sm font-medium text-[var(--send-text)] transition hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {generating ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Sparkles className="h-4 w-4" />
            )}
            Generate
          </button>
          {briefing ? (
            <button
              type="button"
              onClick={() => void generateBriefing(true)}
              disabled={generating || forceGenerating}
              className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] px-3 text-sm font-medium text-[var(--text-primary)] transition hover:bg-[var(--surface-hover)] disabled:cursor-not-allowed disabled:opacity-60"
            >
              {forceGenerating ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <RefreshCw className="h-4 w-4" />
              )}
              Regenerate
            </button>
          ) : null}
        </div>
      </div>

      {error ? (
        <div className="mt-4 flex items-start gap-2 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-3 text-sm text-[var(--text-primary)]">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[var(--accent)]" />
          <span>{error}</span>
        </div>
      ) : null}

      <DailyBriefingPreferencePanel />

      <div className="mt-5 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-5 shadow-surface backdrop-blur-xl">
          {loading ? (
            <DailyBriefingEmptyState text="Loading today's briefing..." />
          ) : missingToday ? (
            <DailyBriefingEmptyState text="No briefing has been generated for today yet." />
          ) : briefing ? (
            <>
              <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-xl font-semibold text-[var(--text-strong)]">
                      {briefing.title}
                    </h2>
                    <span className="rounded-full bg-[var(--surface)] px-2.5 py-1 text-xs font-semibold capitalize text-[var(--text-primary)]">
                      {briefing.status}
                    </span>
                  </div>
                  <p className="mt-1 text-sm text-[var(--text-muted)]">
                    {formatDate(briefing.briefing_date)}
                    {briefing.generated_at
                      ? ` · Generated ${formatDateTime(briefing.generated_at)}`
                      : ""}
                  </p>
                  {refreshedEmailAccountIds.length > 0 ? (
                    <p className="mt-1 text-xs text-[var(--text-muted)]">
                      Gmail refreshed before this briefing.
                    </p>
                  ) : failedEmailAccountIds.length > 0 ? (
                    <p className="mt-1 text-xs text-[var(--text-muted)]">
                      Gmail refresh failed. Cached emails were used.
                    </p>
                  ) : null}
                </div>
              </div>

              {briefing.status === "failed" && briefing.error_message ? (
                <div className="mt-4 rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] p-4 text-sm text-[var(--text-primary)]">
                  {briefing.error_message}
                </div>
              ) : (
                <div className="mt-5 rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] p-4 text-sm text-[var(--text-primary)] sm:p-5">
                  <div className="border-b border-[var(--border-soft)] pb-4 text-[15px] leading-7 text-[var(--text-primary)]">
                    {dailyBriefingGreeting(briefing.generated_text)}
                  </div>

                  {visibleSections.length > 0 ? (
                    <div className="divide-y divide-[var(--border-soft)]">
                      {visibleSections.map((section) => (
                        <DailyBriefingSectionCard
                          key={`${section.section_type}-${section.title}`}
                          section={section}
                          onNavigate={setActiveModule}
                        />
                      ))}
                    </div>
                  ) : (
                    <p className="text-sm leading-6 text-[var(--text-muted)]">
                      Nothing needs your attention in today&apos;s briefing.
                    </p>
                  )}
                </div>
              )}
            </>
          ) : (
            <DailyBriefingEmptyState text="Generate a briefing to see today's plan here." />
          )}
      </div>
    </section>
  );
}

function DailyBriefingPreferencePanel() {
  const [accounts, setAccounts] = useState<EmailAccount[]>([]);
  const [preference, setPreference] =
    useState<DailyBriefingPreference | null>(null);
  const [opportunityPreference, setOpportunityPreference] =
    useState<OpportunityPreference | null>(null);
  const [ageGroup, setAgeGroup] = useState("");
  const [interests, setInterests] = useState<string[]>([]);
  const [deliveryTime, setDeliveryTime] = useState("07:00");
  const [scheduleType, setScheduleType] =
    useState<"daily" | "weekdays">("daily");
  const [notificationChannel, setNotificationChannel] =
    useState<"in_app" | "push" | "email">("in_app");
  const [selectedAccountIds, setSelectedAccountIds] = useState<number[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [changingStatus, setChangingStatus] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedMessage, setSavedMessage] = useState<string | null>(null);

  const applyPreference = useCallback(
    (nextPreference: DailyBriefingPreference) => {
      setPreference(nextPreference);
      setDeliveryTime(nextPreference.delivery_time.slice(0, 5));
      setScheduleType(nextPreference.schedule_type);
      setNotificationChannel(nextPreference.notification_channel);
      setSelectedAccountIds(
        nextPreference.selected_email_accounts.map((account) => account.id)
      );
    },
    []
  );

  const loadSetup = useCallback(async () => {
    setLoading(true);
    setError(null);

    try {
      const activeAccounts = await apiGet<EmailAccount[]>(
        "/emails/accounts?provider=gmail&status=active&include_archived=false&limit=100"
      );
      setAccounts(activeAccounts);

      try {
        const currentOpportunityPreference =
          await apiGet<OpportunityPreference>("/opportunity-preferences");
        setOpportunityPreference(currentOpportunityPreference);
        setAgeGroup(currentOpportunityPreference.age_group ?? "");
        setInterests(currentOpportunityPreference.interests);
      } catch (caughtError) {
        const message = errorMessage(caughtError, "email preferences");

        if (!message.toLowerCase().includes("not found")) {
          throw caughtError;
        }
      }

      try {
        const currentPreference = await apiGet<DailyBriefingPreference>(
          "/daily-briefings/preferences"
        );
        applyPreference(currentPreference);
      } catch (caughtError) {
        const message = errorMessage(caughtError, "daily briefing settings");

        if (message.toLowerCase().includes("not found")) {
          setPreference(null);
          setSelectedAccountIds([]);
        } else {
          throw caughtError;
        }
      }
    } catch (caughtError) {
      setError(errorMessage(caughtError, "daily briefing settings"));
    } finally {
      setLoading(false);
    }
  }, [applyPreference]);

  useEffect(() => {
    void loadSetup();
  }, [loadSetup]);

  function toggleAccount(accountId: number) {
    setSelectedAccountIds((currentIds) =>
      currentIds.includes(accountId)
        ? currentIds.filter((id) => id !== accountId)
        : [...currentIds, accountId]
    );
  }

  function toggleInterest(interest: string) {
    setInterests((currentInterests) =>
      currentInterests.includes(interest)
        ? currentInterests.filter((item) => item !== interest)
        : [...currentInterests, interest]
    );
  }

  async function savePreference(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setError(null);
    setSavedMessage(null);

    if (!ageGroup) {
      setError("Choose your age range before saving the morning briefing.");
      setSaving(false);
      return;
    }

    if (interests.length === 0) {
      setError("Choose at least one type of email for your morning briefing.");
      setSaving(false);
      return;
    }

    if (
      notificationChannel === "push" &&
      "Notification" in window &&
      window.Notification.permission !== "granted"
    ) {
      const permission = await window.Notification.requestPermission();

      if (permission !== "granted") {
        setError(
          "Browser notifications are blocked. Allow notifications or choose In Memora."
        );
        setSaving(false);
        return;
      }
    }

    const payload = {
      delivery_time: `${deliveryTime}:00`,
      timezone: DEFAULT_TIMEZONE,
      schedule_type: scheduleType,
      notification_channel: notificationChannel,
      selected_email_account_ids: selectedAccountIds
    };

    try {
      const nextOpportunityPreference =
        await apiPut<OpportunityPreference>("/opportunity-preferences", {
          age_group: ageGroup,
          career_stage: opportunityPreference?.career_stage ?? "any",
          interests,
          preferred_locations:
            opportunityPreference?.preferred_locations ?? [],
          work_mode: opportunityPreference?.work_mode ?? "any",
          enabled: true
        });
      const nextPreference = preference
        ? await apiPatch<DailyBriefingPreference>(
            "/daily-briefings/preferences",
            payload
          )
        : await apiPost<DailyBriefingPreference>(
            "/daily-briefings/preferences",
            { ...payload, enabled: true }
          );
      setOpportunityPreference(nextOpportunityPreference);
      applyPreference(nextPreference);
      setSavedMessage("Morning briefing and email choices saved.");
    } catch (caughtError) {
      setError(errorMessage(caughtError, "daily briefing settings"));
    } finally {
      setSaving(false);
    }
  }

  async function changePreferenceStatus() {
    if (!preference) {
      return;
    }

    setChangingStatus(true);
    setError(null);
    setSavedMessage(null);

    try {
      const action = preference.enabled ? "pause" : "resume";
      const nextPreference = await apiPost<DailyBriefingPreference>(
        `/daily-briefings/preferences/${action}`,
        {}
      );
      applyPreference(nextPreference);
      setSavedMessage(
        nextPreference.enabled
          ? "Daily briefing resumed."
          : "Daily briefing paused."
      );
    } catch (caughtError) {
      setError(errorMessage(caughtError, "daily briefing settings"));
    } finally {
      setChangingStatus(false);
    }
  }

  async function connectGmail() {
    setError(null);

    try {
      const response = await apiGet<{ authorization_url: string }>(
        "/emails/accounts/gmail/connect"
      );
      window.location.href = response.authorization_url;
    } catch (caughtError) {
      setError(errorMessage(caughtError, "Gmail connection"));
    }
  }

  return (
    <section className="mt-5 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-4 shadow-surface backdrop-blur-xl">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--accent)]">
            Briefing setup
          </p>
          <h2 className="mt-2 text-lg font-semibold text-[var(--text-strong)]">
            Morning briefing
          </h2>
          <p className="mt-1 text-sm text-[var(--text-muted)]">
            Tell Memora what matters, connect Gmail, and choose when your briefing should arrive.
          </p>
        </div>
        {preference ? (
          <span className="w-fit rounded-full bg-[var(--surface)] px-2.5 py-1 text-xs font-semibold text-[var(--text-primary)]">
            {preference.enabled ? "Active" : "Paused"}
          </span>
        ) : null}
      </div>

      {loading ? (
        <div className="mt-4 flex items-center gap-2 text-sm text-[var(--text-muted)]">
          <Loader2 className="h-4 w-4 animate-spin" />
          Loading briefing settings...
        </div>
      ) : (
        <form className="mt-4" onSubmit={savePreference}>
          <fieldset>
            <legend className="text-sm font-semibold text-[var(--text-strong)]">
              <span className="mr-2 text-[var(--accent)]">1</span>
              Your age range
            </legend>
            <p className="mt-1 text-xs leading-5 text-[var(--text-muted)]">
              Used only when an email includes an age eligibility rule.
            </p>
            <div className="mt-2 flex flex-wrap gap-2">
              {OPPORTUNITY_AGE_GROUPS.map(([value, label]) => {
                const selected = ageGroup === value;

                return (
                  <button
                    key={value}
                    type="button"
                    aria-pressed={selected}
                    onClick={() => setAgeGroup(value)}
                    className={`h-9 rounded-lg border px-3 text-sm font-medium transition ${
                      selected
                        ? "border-[var(--accent)] bg-[var(--send-bg)] text-[var(--send-text)]"
                        : "border-[var(--border-soft)] bg-[var(--surface)] text-[var(--text-secondary)] hover:bg-[var(--surface-hover)]"
                    }`}
                  >
                    {label}
                  </button>
                );
              })}
            </div>
          </fieldset>

          <fieldset className="mt-5 border-t border-[var(--border-soft)] pt-4">
            <legend className="text-sm font-semibold text-[var(--text-strong)]">
              <span className="mr-2 text-[var(--accent)]">2</span>
              What should Memora prioritize?
            </legend>
            <p className="mt-1 text-xs leading-5 text-[var(--text-muted)]">
              Pick the important mail you want surfaced every morning.
            </p>
            <div className="mt-2 flex flex-wrap gap-2">
              {OPPORTUNITY_INTERESTS.map(([value, label]) => {
                const selected = interests.includes(value);

                return (
                  <button
                    key={value}
                    type="button"
                    aria-pressed={selected}
                    onClick={() => toggleInterest(value)}
                    className={`inline-flex h-9 items-center gap-1.5 rounded-lg border px-3 text-sm font-medium transition ${
                      selected
                        ? "border-[var(--accent)] bg-[var(--surface-hover)] text-[var(--text-strong)]"
                        : "border-[var(--border-soft)] bg-[var(--surface)] text-[var(--text-secondary)] hover:bg-[var(--surface-hover)]"
                    }`}
                  >
                    {selected ? <Check className="h-3.5 w-3.5" /> : null}
                    {label}
                  </button>
                );
              })}
            </div>
          </fieldset>

          <div className="mt-5 border-t border-[var(--border-soft)] pt-4">
            <p className="mb-2 text-sm font-semibold text-[var(--text-strong)]">
              <span className="mr-2 text-[var(--accent)]">3</span>
              Delivery
            </p>
          <div className="grid gap-3 sm:grid-cols-3">
            <label className="text-sm text-[var(--text-secondary)]">
              <span className="mb-1.5 block font-medium">Delivery time</span>
              <input
                type="time"
                required
                value={deliveryTime}
                onChange={(event) => setDeliveryTime(event.target.value)}
                className="h-10 w-full rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] px-3 text-[var(--text-strong)] outline-none focus:border-[var(--accent)]"
              />
              <span className="mt-1 block text-xs text-[var(--text-muted)]">
                India Standard Time
              </span>
            </label>

            <label className="text-sm text-[var(--text-secondary)]">
              <span className="mb-1.5 block font-medium">Schedule</span>
              <select
                value={scheduleType}
                onChange={(event) =>
                  setScheduleType(event.target.value as "daily" | "weekdays")
                }
                className="h-10 w-full rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] px-3 text-[var(--text-strong)] outline-none focus:border-[var(--accent)]"
              >
                <option value="daily">Every day</option>
                <option value="weekdays">Weekdays only</option>
              </select>
            </label>

            <label className="text-sm text-[var(--text-secondary)]">
              <span className="mb-1.5 block font-medium">Notify through</span>
              <select
                value={notificationChannel}
                onChange={(event) =>
                  setNotificationChannel(
                    event.target.value as "in_app" | "push" | "email"
                  )
                }
                className="h-10 w-full rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] px-3 text-[var(--text-strong)] outline-none focus:border-[var(--accent)]"
              >
                <option value="in_app">In Memora</option>
                <option value="push">Push notification</option>
                <option value="email" disabled>
                  Email (provider not connected)
                </option>
              </select>
            </label>
          </div>
          </div>

          <fieldset className="mt-5 border-t border-[var(--border-soft)] pt-4">
            <legend className="text-sm font-semibold text-[var(--text-strong)]">
              <span className="mr-2 text-[var(--accent)]">4</span>
              Gmail accounts included
            </legend>
            {accounts.length === 0 ? (
              <div className="mt-2 flex flex-col gap-3 rounded-lg bg-[var(--surface)] p-3 sm:flex-row sm:items-center sm:justify-between">
                <p className="text-sm text-[var(--text-muted)]">
                  Connect Gmail before including email intelligence in your briefing.
                </p>
                <button
                  type="button"
                  onClick={() => void connectGmail()}
                  className="inline-flex h-9 items-center justify-center gap-2 rounded-lg bg-[var(--send-bg)] px-3 text-sm font-medium text-[var(--send-text)]"
                >
                  <Inbox className="h-4 w-4" />
                  Connect Gmail
                </button>
              </div>
            ) : (
              <div className="mt-2 grid gap-2 sm:grid-cols-2">
                {accounts.map((account) => (
                  <label
                    key={account.id}
                    className="flex cursor-pointer items-center gap-3 rounded-lg bg-[var(--surface)] px-3 py-2.5 text-sm"
                  >
                    <input
                      type="checkbox"
                      checked={selectedAccountIds.includes(account.id)}
                      onChange={() => toggleAccount(account.id)}
                      className="h-4 w-4 accent-[var(--accent)]"
                    />
                    <span className="min-w-0">
                      <span className="block truncate font-medium text-[var(--text-strong)]">
                        {account.display_name || account.email_address}
                      </span>
                      <span className="block truncate text-xs text-[var(--text-muted)]">
                        {account.email_address}
                      </span>
                    </span>
                  </label>
                ))}
              </div>
            )}
          </fieldset>

          <div className="mt-4 flex flex-col gap-3 sm:flex-row sm:items-center">
            <button
              type="submit"
              disabled={saving}
              className="inline-flex h-10 items-center justify-center gap-2 rounded-lg bg-[var(--send-bg)] px-4 text-sm font-medium text-[var(--send-text)] disabled:opacity-60"
            >
              {saving ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Check className="h-4 w-4" />
              )}
              Save settings
            </button>
            {preference ? (
              <button
                type="button"
                onClick={() => void changePreferenceStatus()}
                disabled={changingStatus}
                className="inline-flex h-10 items-center justify-center rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] px-4 text-sm font-medium text-[var(--text-primary)] disabled:opacity-60"
              >
                {changingStatus
                  ? "Updating..."
                  : preference.enabled
                    ? "Pause briefing"
                    : "Resume briefing"}
              </button>
            ) : null}
            {preference?.next_run_at ? (
              <span className="text-xs text-[var(--text-muted)]">
                Next briefing: {formatDateTime(preference.next_run_at)}
              </span>
            ) : null}
          </div>
        </form>
      )}

      {error ? (
        <p className="mt-3 text-sm text-[var(--text-primary)]">{error}</p>
      ) : null}
      {savedMessage ? (
        <p className="mt-3 text-sm text-[var(--text-secondary)]">
          {savedMessage}
        </p>
      ) : null}
    </section>
  );
}

function DailyBriefingSectionCard({
  section,
  onNavigate
}: {
  section: DailyBriefingSection;
  onNavigate: (module: ModuleLabel) => void;
}) {
  return (
    <section className="py-4 first:pt-4 last:pb-0">
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-2.5">
          <span className="mt-0.5 inline-flex h-7 w-7 shrink-0 items-center justify-center text-[var(--accent)]">
            <DailyBriefingSectionIcon sectionType={section.section_type} />
          </span>
          <div className="min-w-0">
            <h3 className="text-sm font-semibold text-[var(--text-strong)]">
              {section.title}
            </h3>
            {section.summary ? (
              <p className="mt-0.5 text-xs leading-5 text-[var(--text-muted)]">
                {section.summary}
              </p>
            ) : null}
          </div>
        </div>
        <span className="rounded-full bg-[var(--surface)] px-2.5 py-1 text-xs font-semibold text-[var(--text-primary)]">
          {section.items.length}
        </span>
      </div>

      <div className="mt-2 divide-y divide-[var(--border-soft)]">
        {section.items.length > 0 ? (
          section.items.map((item) => (
            <DailyBriefingItemRow
              key={`${item.source_type}-${item.source_id ?? item.source_external_id}-${item.title}`}
              item={item}
              onNavigate={onNavigate}
            />
          ))
        ) : (
          <p className="py-3 text-sm text-[var(--text-muted)]">
            {section.section_type === "emails"
              ? "No new opportunities today."
              : "No items in this section."}
          </p>
        )}
      </div>
    </section>
  );
}

function DailyBriefingItemRow({
  item,
  onNavigate
}: {
  item: DailyBriefingItem;
  onNavigate: (module: ModuleLabel) => void;
}) {
  const briefingKind =
    typeof item.metadata?.briefing_kind === "string"
      ? item.metadata.briefing_kind
      : null;
  const isCompletedHabit =
    item.source_type === "habits" && item.metadata?.status === "completed";
  const currentStreak =
    typeof item.metadata?.current_streak === "number"
      ? item.metadata.current_streak
      : null;
  const showPriority = item.priority === "urgent" || item.priority === "high";
  const emailSender =
    item.source_type === "emails"
      ? typeof item.metadata?.sender_name === "string" &&
        item.metadata.sender_name.trim()
        ? item.metadata.sender_name
        : typeof item.metadata?.sender_email === "string"
          ? item.metadata.sender_email
          : null
      : null;
  const emailReceivedAt =
    item.source_type === "emails" &&
    typeof item.metadata?.received_at === "string"
      ? item.metadata.received_at
      : null;
  const emailSelectionReason =
    item.source_type === "emails" &&
    typeof item.metadata?.selection_reason === "string"
      ? item.metadata.selection_reason
      : null;

  return (
    <div className="py-3 first:pt-1 last:pb-0">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            {isCompletedHabit ? (
              <Check className="h-4 w-4 shrink-0 text-[var(--accent)]" />
            ) : null}
            <p className="truncate text-sm font-semibold text-[var(--text-strong)]">
              {item.title}
            </p>
          </div>
          {item.summary ? (
            <p className="mt-1 line-clamp-2 text-sm leading-6 text-[var(--text-secondary)]">
              {item.summary}
            </p>
          ) : null}
          {emailSelectionReason && emailSelectionReason !== item.summary ? (
            <p className="mt-1 text-xs font-medium text-[var(--accent)]">
              {emailSelectionReason}
            </p>
          ) : null}
          {emailSender ? (
            <p className="mt-1 text-xs text-[var(--text-muted)]">
              From {emailSender}
              {emailReceivedAt
                ? ` · ${formatDateTime(emailReceivedAt)}`
                : ""}
            </p>
          ) : null}
        </div>
        <DailyBriefingItemAction item={item} onNavigate={onNavigate} />
      </div>

      <div className="mt-2 flex flex-wrap gap-2 text-xs text-[var(--text-muted)]">
        {showPriority ? (
          <span className="rounded-full bg-[var(--surface-soft)] px-2 py-1 capitalize text-[var(--text-primary)]">
            {item.priority}
          </span>
        ) : null}
        {briefingKind ? (
          <span className="rounded-full bg-[var(--surface-soft)] px-2 py-1 capitalize">
            {briefingKind}
          </span>
        ) : null}
        {item.due_at ? (
          <span className="rounded-full bg-[var(--surface-soft)] px-2 py-1">
            Due {formatDateTime(item.due_at)}
          </span>
        ) : null}
        {isCompletedHabit && currentStreak ? (
          <span className="inline-flex items-center gap-1 rounded-full bg-[var(--surface-soft)] px-2 py-1">
            <Flame className="h-3.5 w-3.5" />
            {currentStreak}-day streak
          </span>
        ) : null}
      </div>
    </div>
  );
}

function DailyBriefingItemAction({
  item,
  onNavigate
}: {
  item: DailyBriefingItem;
  onNavigate: (module: ModuleLabel) => void;
}) {
  const moduleTarget = dailyBriefingModuleTarget(item.source_type);

  if (item.url) {
    return (
      <a
        href={item.url}
        target="_blank"
        rel="noreferrer"
        aria-label={`Open ${item.title}`}
        className="inline-flex h-8 shrink-0 items-center justify-center gap-1.5 rounded-lg border border-[var(--border-soft)] px-2.5 text-xs font-medium text-[var(--text-primary)] transition hover:bg-[var(--surface-hover)] hover:text-[var(--text-strong)]"
      >
        {item.source_type === "emails" ? "Open email" : "Open"}
        <ExternalLink className="h-4 w-4" />
      </a>
    );
  }

  if (!moduleTarget) {
    return null;
  }

  return (
    <button
      type="button"
      aria-label={`Open ${moduleTarget}`}
      onClick={() => onNavigate(moduleTarget)}
      className="inline-flex h-8 shrink-0 items-center justify-center gap-1.5 rounded-lg border border-[var(--border-soft)] px-2.5 text-xs font-medium text-[var(--text-primary)] transition hover:bg-[var(--surface-hover)] hover:text-[var(--text-strong)]"
    >
      View
      <ChevronRight className="h-4 w-4" />
    </button>
  );
}

function DailyBriefingSectionIcon({
  sectionType
}: {
  sectionType: string;
}) {
  const Icon =
    sectionType === "emails"
      ? Inbox
      : sectionType === "tasks"
        ? Target
        : sectionType === "habits"
          ? Flame
          : sectionType === "reminders"
            ? Clock3
            : sectionType === "birthdays"
              ? Cake
              : Clapperboard;

  return <Icon className="h-4 w-4" />;
}

function dailyBriefingModuleTarget(
  sourceType: string
): ModuleLabel | null {
  return sourceType === "tasks"
    ? "Tasks"
    : sourceType === "habits"
      ? "Habits"
      : sourceType === "reminders"
        ? "Reminders"
        : sourceType === "birthdays"
          ? "Birthdays"
          : null;
}

function DailyBriefingEmptyState({ text }: { text: string }) {
  return (
    <div className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] p-4 text-sm text-[var(--text-muted)]">
      {text}
    </div>
  );
}

function HabitWorkspace() {
  const [dashboard, setDashboard] = useState<HabitDashboard | null>(null);
  const [habits, setHabits] = useState<HabitRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyHabitId, setBusyHabitId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const dashboardDate = todayInTimezone(DEFAULT_TIMEZONE);

  const loadHabitPanel = useCallback(async () => {
    setLoading(true);
    setError(null);

    try {
      const [nextDashboard, nextHabits] = await Promise.all([
        apiGet<HabitDashboard>(
          `/habits/dashboard?as_of_date=${dashboardDate}`
        ),
        apiGet<HabitRead[]>(
          "/habits?status=active&include_archived=false&limit=50"
        )
      ]);

      setDashboard(nextDashboard);
      setHabits(nextHabits);
    } catch (caughtError) {
      setError(errorMessage(caughtError, "habits"));
    } finally {
      setLoading(false);
    }
  }, [dashboardDate]);

  async function applyHabitAction(
    item: HabitDashboardItem,
    action: "complete" | "skip" | "reset"
  ) {
    setBusyHabitId(item.habit_id);
    setError(null);

    try {
      const completionId =
        item.completion_id ??
        (
          await apiPut<HabitCompletion>(
            `/habits/${item.habit_id}/completions`,
            {
              period_date: dashboard?.as_of_date ?? dashboardDate
            }
          )
        ).id;

      await apiPatch<HabitCompletion>(
        `/habits/${item.habit_id}/completions/${completionId}`,
        {
          action
        }
      );

      await loadHabitPanel();
    } catch (caughtError) {
      setError(errorMessage(caughtError, "habits"));
    } finally {
      setBusyHabitId(null);
    }
  }

  useEffect(() => {
    void loadHabitPanel();
  }, [loadHabitPanel]);

  const stats = [
    ["Due", dashboard?.due_on_date ?? 0],
    ["Completed", dashboard?.completed_due ?? 0],
    ["Pending", dashboard?.pending_due ?? 0],
    ["Missed", dashboard?.missed_due ?? 0],
    ["Best streak", dashboard?.best_current_streak ?? 0]
  ];

  return (
    <section className="flex h-full min-h-0 flex-1 flex-col overflow-y-auto overscroll-contain py-5">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--accent)]">
            Habits
          </p>
          <h1 className="mt-3 text-3xl font-semibold text-[var(--text-strong)] sm:text-4xl">
            Keep today&apos;s rhythm visible.
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-[var(--text-muted)]">
            Track completions, protect streaks, and keep reminder-backed habits
            ready for daily briefings.
          </p>
        </div>

        <button
          type="button"
          onClick={() => void loadHabitPanel()}
          disabled={loading || busyHabitId !== null}
          className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] px-3 text-sm font-medium text-[var(--text-primary)] transition hover:bg-[var(--surface-hover)] disabled:cursor-not-allowed disabled:opacity-60"
        >
          {loading ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <RefreshCw className="h-4 w-4" />
          )}
          Refresh
        </button>
      </div>

      {error ? (
        <div className="mt-4 flex items-start gap-2 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-3 text-sm text-[var(--text-primary)]">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[var(--accent)]" />
          <span>{error}</span>
        </div>
      ) : null}

      <div className="hidden">
        {stats.map(([label, value]) => (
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

      <div className="mt-5 pb-6">
        <div className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-4 shadow-surface backdrop-blur-xl">
          <div className="flex items-center justify-between gap-3">
            <div>
              <h2 className="text-lg font-semibold text-[var(--text-strong)]">
                Due on {formatDate(dashboard?.as_of_date ?? dashboardDate)}
              </h2>
              <p className="mt-1 text-sm text-[var(--text-muted)]">
                Complete, skip, or reset today&apos;s tracked habit periods.
              </p>
            </div>
          </div>

          <div className="mt-4 space-y-3">
            {loading ? (
              <HabitEmptyState text="Loading habit dashboard..." />
            ) : (dashboard?.items ?? []).length === 0 ? (
              <HabitEmptyState text="No habits are due for this date yet." />
            ) : (
              dashboard?.items.map((item) => (
                <HabitDashboardCard
                  key={item.habit_id}
                  item={item}
                  busy={busyHabitId === item.habit_id}
                  onAction={applyHabitAction}
                />
              ))
            )}
          </div>
        </div>

        <div className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-4 shadow-surface backdrop-blur-xl">
          <h2 className="text-lg font-semibold text-[var(--text-strong)]">
            Active habits
          </h2>
          <p className="mt-1 text-sm text-[var(--text-muted)]">
            Long-running routines currently tracked by Memora.
          </p>

          <div className="mt-4 space-y-3">
            {loading ? (
              <HabitEmptyState text="Loading active habits..." />
            ) : habits.length === 0 ? (
              <HabitEmptyState text="No active habits yet. Create one from chat." />
            ) : (
              habits.map((habit) => (
                <ActiveHabitRow key={habit.id} habit={habit} />
              ))
            )}
          </div>
        </div>
      </div>
    </section>
  );
}

function HabitDashboardCard({
  item,
  busy,
  onAction
}: {
  item: HabitDashboardItem;
  busy: boolean;
  onAction: (
    item: HabitDashboardItem,
    action: "complete" | "skip" | "reset"
  ) => Promise<void>;
}) {
  const completed = item.status === "completed";
  const skipped = item.status === "skipped";
  const missed = item.status === "missed";

  return (
    <article className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] p-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="truncate text-base font-semibold text-[var(--text-strong)]">
              {item.title}
            </h3>
            <span className="rounded-full bg-[var(--surface-soft)] px-2 py-1 text-xs font-semibold capitalize text-[var(--text-primary)]">
              {item.status}
            </span>
          </div>
          <p className="mt-1 text-sm text-[var(--text-muted)]">
            {item.completion_count}/{item.target_count} completions ·{" "}
            {item.current_streak} day streak
          </p>
        </div>

        <div className="flex shrink-0 flex-wrap gap-2">
          <button
            type="button"
            onClick={() =>
              void onAction(item, completed ? "reset" : "complete")
            }
            disabled={busy}
            aria-pressed={completed}
            aria-label={
              completed
                ? `Mark ${item.title} as not done`
                : `Mark ${item.title} as done`
            }
            className={`grid h-11 w-11 place-items-center rounded-lg border text-[var(--text-strong)] transition disabled:cursor-not-allowed disabled:opacity-55 ${
              completed
                ? "border-[var(--accent)] bg-[var(--accent)]/25"
                : "border-[var(--border-soft)] bg-[var(--surface-soft)] hover:bg-[var(--surface-hover)]"
            }`}
          >
            {busy ? (
              <Loader2 className="h-5 w-5 animate-spin" />
            ) : completed ? (
              <Check className="h-6 w-6" />
            ) : (
              <span className="h-4 w-4 rounded border border-current" />
            )}
          </button>
          <button
            type="button"
            onClick={() => void onAction(item, "skip")}
            disabled={busy || completed || skipped}
            className="inline-flex h-9 items-center justify-center rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] px-3 text-sm font-medium text-[var(--text-primary)] transition hover:bg-[var(--surface-hover)] disabled:cursor-not-allowed disabled:opacity-55"
          >
            Skip
          </button>
          <button
            type="button"
            onClick={() => void onAction(item, "reset")}
            disabled={busy || (!completed && !skipped && !missed)}
            className="inline-flex h-9 items-center justify-center rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] px-3 text-sm font-medium text-[var(--text-primary)] transition hover:bg-[var(--surface-hover)] disabled:cursor-not-allowed disabled:opacity-55"
          >
            Reset
          </button>
        </div>
      </div>

      <div className="mt-4 h-2 overflow-hidden rounded-full bg-[var(--surface-soft)]">
        <div
          className="h-full rounded-full bg-[var(--accent)] transition-all"
          style={{ width: `${Math.min(item.progress_percentage, 100)}%` }}
        />
      </div>

      <HabitProgressGrid
        completionCount={item.completion_count}
        progressPercentage={item.progress_percentage}
        status={item.status}
        streak={item.current_streak}
      />

      <div className="mt-3 flex flex-wrap gap-2 text-xs text-[var(--text-muted)]">
        <span className="rounded-full bg-[var(--surface-soft)] px-2 py-1 capitalize">
          {item.frequency}
        </span>
        <span className="rounded-full bg-[var(--surface-soft)] px-2 py-1 capitalize">
          {item.schedule_mode}
        </span>
        {item.reminder_times.length > 0 ? (
          <span className="rounded-full bg-[var(--surface-soft)] px-2 py-1">
            {item.reminder_times.map(formatTime).join(", ")}
          </span>
        ) : null}
      </div>
    </article>
  );
}

function HabitProgressGrid({
  completionCount = 0,
  progressPercentage,
  streak,
  compact = false
}: {
  completionCount?: number;
  progressPercentage: number;
  status: string;
  streak: number;
  compact?: boolean;
}) {
  const cellCount = compact ? 28 : 84;
  const filledCells = Math.min(
    Math.max(completionCount, streak),
    cellCount
  );

  return (
    <div
      aria-label={`Habit progress ${Math.round(progressPercentage)} percent`}
      className={`mt-4 grid ${
        compact ? "gap-1" : "gap-1.5"
      }`}
      style={{ gridTemplateColumns: "repeat(14, minmax(0, 1fr))" }}
    >
      {Array.from({ length: cellCount }).map((_, index) => {
        const filled = index < filledCells;

        return (
          <span
            key={index}
            className={`aspect-square rounded-[4px] ${
              compact ? "min-h-1.5" : "min-h-2.5"
            } ${
              filled
                ? "bg-[var(--accent)] shadow-[0_0_12px_rgba(45,212,191,0.24)]"
                : "bg-[var(--surface-soft)]"
            }`}
          />
        );
      })}
    </div>
  );
}

function ActiveHabitRow({ habit }: { habit: HabitRead }) {
  return (
    <div className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] p-3">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="truncate text-sm font-semibold text-[var(--text-strong)]">
            {habit.title}
          </p>
          <p className="mt-1 text-xs text-[var(--text-muted)]">
            {habit.current_streak} current · {habit.longest_streak} best
          </p>
        </div>
        <Flame className="h-4 w-4 shrink-0 text-[var(--accent)]" />
      </div>

      <HabitProgressGrid
        compact
        progressPercentage={Math.min((habit.current_streak / 30) * 100, 100)}
        status={habit.current_streak > 0 ? "active" : "pending"}
        streak={habit.current_streak}
      />

      <div className="mt-3 flex flex-wrap gap-2 text-xs text-[var(--text-muted)]">
        <span className="rounded-full bg-[var(--surface-soft)] px-2 py-1 capitalize">
          {habit.frequency}
        </span>
        <span className="rounded-full bg-[var(--surface-soft)] px-2 py-1">
          Target {habit.target_count}
        </span>
        {habit.reminder_times.length > 0 ? (
          <span className="rounded-full bg-[var(--surface-soft)] px-2 py-1">
            {habit.reminder_times.map(formatTime).join(", ")}
          </span>
        ) : null}
      </div>
    </div>
  );
}

function HabitEmptyState({ text }: { text: string }) {
  return (
    <div className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] p-4 text-sm text-[var(--text-muted)]">
      {text}
    </div>
  );
}

function TaskWorkspace() {
  const [tasks, setTasks] = useState<TaskRead[]>([]);
  const [statusFilter, setStatusFilter] = useState<
    "open" | "pending" | "in_progress" | "completed" | "all"
  >("open");
  const [loading, setLoading] = useState(true);
  const [busyTaskId, setBusyTaskId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadTasks = useCallback(async () => {
    setLoading(true);
    setError(null);

    try {
      const nextTasks = await apiGet<TaskRead[]>(
        "/tasks?include_archived=false"
      );
      setTasks(nextTasks);
    } catch (caughtError) {
      setError(errorMessage(caughtError, "tasks"));
    } finally {
      setLoading(false);
    }
  }, []);

  async function applyTaskAction(
    task: TaskRead,
    action: "complete" | "mark_pending" | "archive"
  ) {
    setBusyTaskId(task.id);
    setError(null);

    try {
      await apiPatch<TaskRead>(`/tasks/${task.id}`, {
        action
      });
      await loadTasks();
    } catch (caughtError) {
      setError(errorMessage(caughtError, "tasks"));
    } finally {
      setBusyTaskId(null);
    }
  }

  useEffect(() => {
    void loadTasks();
  }, [loadTasks]);

  const openTasks = tasks.filter((task) => task.status !== "completed");
  const visibleTasks = tasks.filter((task) => {
    if (statusFilter === "all") {
      return true;
    }

    if (statusFilter === "open") {
      return task.status !== "completed";
    }

    return task.status === statusFilter;
  });
  const urgentCount = openTasks.filter(
    (task) => task.priority === "urgent"
  ).length;
  const highCount = openTasks.filter(
    (task) => task.priority === "high"
  ).length;
  const dueSoonCount = openTasks.filter((task) =>
    task.due_date ? isWithinNextDays(task.due_date, 2) : false
  ).length;

  const stats = [
    ["Open", openTasks.length],
    ["Pending", tasks.filter((task) => task.status === "pending").length],
    [
      "In progress",
      tasks.filter((task) => task.status === "in_progress").length
    ],
    ["Urgent", urgentCount],
    ["Due soon", dueSoonCount]
  ];

  return (
    <section className="flex h-full min-h-0 flex-1 flex-col overflow-y-auto overscroll-contain py-5">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--accent)]">
            Tasks
          </p>
          <h1 className="mt-3 text-3xl font-semibold text-[var(--text-strong)] sm:text-4xl">
            Pending work, sorted by attention.
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-[var(--text-muted)]">
            Review priorities, clear completed work, and keep daily briefings
            focused on what still needs action.
          </p>
        </div>

        <button
          type="button"
          onClick={() => void loadTasks()}
          disabled={loading || busyTaskId !== null}
          className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] px-3 text-sm font-medium text-[var(--text-primary)] transition hover:bg-[var(--surface-hover)] disabled:cursor-not-allowed disabled:opacity-60"
        >
          {loading ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <RefreshCw className="h-4 w-4" />
          )}
          Refresh
        </button>
      </div>

      {error ? (
        <div className="mt-4 flex items-start gap-2 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-3 text-sm text-[var(--text-primary)]">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[var(--accent)]" />
          <span>{error}</span>
        </div>
      ) : null}

      <div className="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        {stats.map(([label, value]) => (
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

      <div className="mt-4 flex flex-wrap gap-2">
        {(["open", "pending", "in_progress", "completed", "all"] as const).map(
          (filter) => (
            <button
              key={filter}
              type="button"
              onClick={() => setStatusFilter(filter)}
              className={`rounded-full border px-3 py-2 text-sm font-medium capitalize transition ${
                statusFilter === filter
                  ? "border-[var(--accent)] bg-[var(--active-bg)] text-[var(--active-text)]"
                  : "border-[var(--border-soft)] bg-[var(--surface-soft)] text-[var(--text-primary)] hover:bg-[var(--surface-hover)]"
              }`}
            >
              {filter.replace("_", " ")}
            </button>
          )
        )}
      </div>

      <div className="mt-4 grid gap-4 pb-6 lg:grid-cols-[minmax(0,1.35fr)_minmax(300px,0.7fr)]">
        <div className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-4 shadow-surface backdrop-blur-xl">
          <h2 className="text-lg font-semibold text-[var(--text-strong)]">
            Task list
          </h2>
          <p className="mt-1 text-sm text-[var(--text-muted)]">
            Complete work when done, or move completed tasks back to pending.
          </p>

          <div className="mt-4 space-y-3">
            {loading ? (
              <TaskEmptyState text="Loading tasks..." />
            ) : visibleTasks.length === 0 ? (
              <TaskEmptyState text="No tasks match this filter." />
            ) : (
              visibleTasks.map((task) => (
                <TaskCard
                  key={task.id}
                  task={task}
                  busy={busyTaskId === task.id}
                  onAction={applyTaskAction}
                />
              ))
            )}
          </div>
        </div>

        <div className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-4 shadow-surface backdrop-blur-xl">
          <h2 className="text-lg font-semibold text-[var(--text-strong)]">
            Priority focus
          </h2>
          <p className="mt-1 text-sm text-[var(--text-muted)]">
            High-signal tasks for today&apos;s planning.
          </p>

          <div className="mt-4 space-y-3">
            {loading ? (
              <TaskEmptyState text="Loading priority tasks..." />
            ) : urgentCount + highCount === 0 ? (
              <TaskEmptyState text="No urgent or high-priority open tasks." />
            ) : (
              openTasks
                .filter((task) => ["urgent", "high"].includes(task.priority))
                .slice(0, 6)
                .map((task) => (
                  <PriorityTaskRow key={task.id} task={task} />
                ))
            )}
          </div>
        </div>
      </div>
    </section>
  );
}

function TaskCard({
  task,
  busy,
  onAction
}: {
  task: TaskRead;
  busy: boolean;
  onAction: (
    task: TaskRead,
    action: "complete" | "mark_pending" | "archive"
  ) => Promise<void>;
}) {
  const completed = task.status === "completed";
  const displayTitle = compactTaskTitle(task.title);
  const showDescription = shouldShowTaskDescription(task.description);

  return (
    <article className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] p-4">
      <div className="flex items-start gap-4">
        <button
          type="button"
          onClick={() =>
            void onAction(task, completed ? "mark_pending" : "complete")
          }
          disabled={busy}
          aria-pressed={completed}
          aria-label={
            completed
              ? `Move ${task.title} back to pending`
              : `Complete ${task.title}`
          }
          className={`grid h-11 w-11 shrink-0 place-items-center rounded-lg border text-[var(--text-strong)] transition disabled:cursor-not-allowed disabled:opacity-55 ${
            completed
              ? "border-[var(--accent)] bg-[var(--accent)]/25"
              : "border-[var(--border-soft)] bg-[var(--surface-soft)] hover:bg-[var(--surface-hover)]"
          }`}
        >
          {busy ? (
            <Loader2 className="h-5 w-5 animate-spin" />
          ) : completed ? (
            <Check className="h-6 w-6" />
          ) : (
            <span className="h-4 w-4 rounded border border-current" />
          )}
        </button>

        <div className="min-w-0 flex-1">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
            <div className="min-w-0">
              <h3 className="truncate text-base font-semibold text-[var(--text-strong)]">
                {displayTitle}
              </h3>
              {showDescription ? (
                <p className="mt-1 line-clamp-2 text-sm leading-6 text-[var(--text-secondary)]">
                  {task.description}
                </p>
              ) : null}
            </div>

            <button
              type="button"
              onClick={() => void onAction(task, "archive")}
              disabled={busy}
              className="inline-flex h-9 shrink-0 items-center justify-center rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] px-3 text-sm font-medium text-[var(--text-primary)] transition hover:bg-[var(--surface-hover)] disabled:cursor-not-allowed disabled:opacity-55"
            >
              Archive
            </button>
          </div>

          <TaskMeta task={task} />
        </div>
      </div>
    </article>
  );
}

function compactTaskTitle(value: string): string {
  let title = value.trim().replace(/\s+/g, " ");

  title = title.replace(
    /^(?:please\s+)?(?:create|add|make|set)\s+(?:(?:me\s+)?(?:a|an)\s+)?(?:new\s+)?task\s+(?:to|for)\s+/i,
    ""
  );
  title = title.replace(
    /^(?:please\s+)?(?:create|add|make|set)\s+(?:(?:me\s+)?(?:a|an)\s+)?/i,
    ""
  );
  title = title.replace(
    /\s+(?:today|tomorrow|tonight)(?:\s+at\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?)?$/i,
    ""
  );
  title = title.replace(/\s+task(?:\s+(?:for|by|on)\s+.+)?$/i, "");
  title = title.trim().replace(/[.,-]+$/, "");

  if (!title) {
    return "Task";
  }

  return `${title.charAt(0).toUpperCase()}${title.slice(1)}`;
}

function shouldShowTaskDescription(
  description: string | null | undefined
): description is string {
  if (!description?.trim()) {
    return false;
  }

  return !/^User\s+(?:wants|needs|has|should)\b/i.test(description.trim());
}

function PriorityTaskRow({ task }: { task: TaskRead }) {
  return (
    <div className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] p-3">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="truncate text-sm font-semibold text-[var(--text-strong)]">
            {compactTaskTitle(task.title)}
          </p>
          <p className="mt-1 text-xs capitalize text-[var(--text-muted)]">
            {task.priority} priority
          </p>
        </div>
        <Target className="h-4 w-4 shrink-0 text-[var(--accent)]" />
      </div>
      <TaskMeta task={task} compact />
    </div>
  );
}

function TaskMeta({
  task,
  compact = false
}: {
  task: TaskRead;
  compact?: boolean;
}) {
  return (
    <div
      className={`flex flex-wrap gap-2 text-xs text-[var(--text-muted)] ${
        compact ? "mt-3" : "mt-4"
      }`}
    >
      <span className="rounded-full bg-[var(--surface-soft)] px-2 py-1 capitalize">
        {task.status.replace("_", " ")}
      </span>
      <span className="rounded-full bg-[var(--surface-soft)] px-2 py-1 capitalize">
        {task.priority}
      </span>
      {task.category ? (
        <span className="rounded-full bg-[var(--surface-soft)] px-2 py-1">
          {task.category}
        </span>
      ) : null}
      {task.due_date ? (
        <span className="rounded-full bg-[var(--surface-soft)] px-2 py-1">
          Due {formatDateTime(task.due_date)}
        </span>
      ) : null}
    </div>
  );
}

function TaskEmptyState({ text }: { text: string }) {
  return (
    <div className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] p-4 text-sm text-[var(--text-muted)]">
      {text}
    </div>
  );
}

function ReminderWorkspace() {
  const [reminders, setReminders] = useState<ReminderRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyReminderId, setBusyReminderId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadReminders = useCallback(async () => {
    setLoading(true);
    setError(null);

    try {
      const nextReminders = await apiGet<ReminderRead[]>(
        "/reminders?include_archived=false&limit=50"
      );
      setReminders(nextReminders);
    } catch (caughtError) {
      setError(errorMessage(caughtError, "reminders"));
    } finally {
      setLoading(false);
    }
  }, []);

  async function applyReminderAction(
    reminder: ReminderRead,
    action: "complete" | "mark_pending" | "archive"
  ) {
    if (action === "archive") {
      const firstConfirmation = window.confirm(
        `Cancel "${reminder.title}"? It will be removed from this reminder list.`
      );

      if (!firstConfirmation) {
        return;
      }

      const secondConfirmation = window.confirm(
        "Are you sure? This reminder will be archived."
      );

      if (!secondConfirmation) {
        return;
      }
    }

    setBusyReminderId(reminder.id);
    setError(null);

    try {
      await apiPatch<ReminderRead>(`/reminders/${reminder.id}`, {
        action
      });
      await loadReminders();
    } catch (caughtError) {
      setError(errorMessage(caughtError, "reminders"));
    } finally {
      setBusyReminderId(null);
    }
  }

  useEffect(() => {
    void loadReminders();
  }, [loadReminders]);

  const sortedReminders = [...reminders].sort(
    (firstReminder, secondReminder) =>
      new Date(firstReminder.due_at).getTime() -
      new Date(secondReminder.due_at).getTime()
  );
  const pendingReminders = reminders.filter(
    (reminder) => reminder.status === "pending"
  );
  const stats: Array<[string, number]> = [];

  return (
    <section className="flex h-full min-h-0 flex-1 flex-col overflow-y-auto overscroll-contain py-5">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--accent)]">
            Reminders
          </p>
          <h1 className="mt-3 text-3xl font-semibold text-[var(--text-strong)] sm:text-4xl">
            Never let important plans slip.
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-[var(--text-muted)]">
            Add reminders from chat, keep due plans visible, and tick them off
            when they are done.
          </p>
        </div>

        <button
          type="button"
          onClick={() => void loadReminders()}
          disabled={loading || busyReminderId !== null}
          className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] px-3 text-sm font-medium text-[var(--text-primary)] transition hover:bg-[var(--surface-hover)] disabled:cursor-not-allowed disabled:opacity-60"
        >
          {loading ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <RefreshCw className="h-4 w-4" />
          )}
          Refresh
        </button>
      </div>

      {error ? (
        <div className="mt-4 flex items-start gap-2 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-3 text-sm text-[var(--text-primary)]">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[var(--accent)]" />
          <span>{error}</span>
        </div>
      ) : null}

      <div className="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        {stats.map(([label, value]) => (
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

      <div className="mt-4 grid gap-4 pb-6 lg:grid-cols-[minmax(0,1.35fr)_minmax(300px,0.7fr)]">
        <div className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-4 shadow-surface backdrop-blur-xl">
          <h2 className="text-lg font-semibold text-[var(--text-strong)]">
            All reminders
          </h2>
          <p className="mt-1 text-sm text-[var(--text-muted)]">
            Use the checkbox when a reminder is done. Cancel only when you no
            longer want to keep it.
          </p>

          <div className="mt-4 space-y-3">
            {loading ? (
              <ReminderEmptyState text="Loading reminders..." />
            ) : sortedReminders.length === 0 ? (
              <ReminderEmptyState text="No reminders yet. Add one from chat and it will appear here." />
            ) : (
              sortedReminders.map((reminder) => (
                <ReminderCard
                  key={reminder.id}
                  reminder={reminder}
                  busy={busyReminderId === reminder.id}
                  onAction={applyReminderAction}
                />
              ))
            )}
          </div>
        </div>

        <div className="hidden">
          <div className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-4 shadow-surface backdrop-blur-xl">
            <h2 className="text-lg font-semibold text-[var(--text-strong)]">
              How this page works
            </h2>
            <p className="mt-1 text-sm text-[var(--text-muted)]">
              Reminders are added from chat. Pending reminders stay here until
              you complete or cancel them.
            </p>
            <div className="hidden">
              Example: “Remind me to watch Fight Club this weekend.”
            </div>
          </div>

          <div className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-4 shadow-surface backdrop-blur-xl">
            <h2 className="text-lg font-semibold text-[var(--text-strong)]">
              Needs attention
            </h2>
            <p className="mt-1 text-sm text-[var(--text-muted)]">
              Overdue, urgent, or near-term reminders.
            </p>

            <div className="mt-4 space-y-3">
              {loading ? (
                <ReminderEmptyState text="Loading attention list..." />
              ) : pendingReminders.length === 0 ? (
                <ReminderEmptyState text="No pending reminders right now." />
              ) : (
                pendingReminders
                  .filter(
                    (reminder) =>
                      isPastDate(reminder.due_at) ||
                      reminder.priority === "urgent" ||
                      isWithinNextDays(reminder.due_at, 2)
                  )
                  .slice(0, 6)
                  .map((reminder) => (
                    <ReminderAttentionRow
                      key={reminder.id}
                      reminder={reminder}
                    />
                  ))
              )}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

function ReminderCard({
  reminder,
  busy,
  onAction
}: {
  reminder: ReminderRead;
  busy: boolean;
  onAction: (
    reminder: ReminderRead,
    action: "complete" | "mark_pending" | "archive"
  ) => Promise<void>;
}) {
  const completed = reminder.status === "completed";
  const overdue = reminder.status === "pending" && isPastDate(reminder.due_at);
  const reminderKind = getReminderKind(reminder);
  const displayTitle = compactReminderTitle(reminder.title);
  const showNote = shouldShowReminderNote(reminder.note);

  return (
    <article className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] p-4">
      <div className="flex items-start gap-4">
        <button
          type="button"
          onClick={() =>
            void onAction(
              reminder,
              completed ? "mark_pending" : "complete"
            )
          }
          disabled={busy}
          aria-pressed={completed}
          aria-label={
            completed
              ? `Move ${reminder.title} back to pending`
              : `Mark ${reminder.title} as done early`
          }
          className={`grid h-11 w-11 shrink-0 place-items-center rounded-lg border text-[var(--text-strong)] transition disabled:cursor-not-allowed disabled:opacity-55 ${
            completed
              ? "border-[var(--accent)] bg-[var(--accent)]/25"
              : "border-[var(--border-soft)] bg-[var(--surface-soft)] hover:bg-[var(--surface-hover)]"
          }`}
        >
          {busy ? (
            <Loader2 className="h-5 w-5 animate-spin" />
          ) : completed ? (
            <Check className="h-6 w-6" />
          ) : reminderKind.kind === "watch" ? (
            <span className="h-5 w-5 rounded border-2 border-current" />
          ) : (
            <span className="h-5 w-5 rounded border-2 border-current" />
          )}
        </button>

        <div className="min-w-0 flex-1">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="truncate text-base font-semibold text-[var(--text-strong)]">
                  {displayTitle}
                </h3>
                {overdue ? (
                  <span className="rounded-full bg-[var(--surface-soft)] px-2 py-1 text-xs font-semibold text-[var(--accent)]">
                    Overdue
                  </span>
                ) : null}
                {reminderKind.kind !== "general" ? (
                  <span className="rounded-full bg-[var(--surface-soft)] px-2 py-1 text-xs font-semibold text-[var(--text-primary)]">
                    {reminderKind.label}
                  </span>
                ) : null}
              </div>
              {showNote ? (
                <p className="mt-1 line-clamp-2 text-sm leading-6 text-[var(--text-secondary)]">
                  {reminder.note}
                </p>
              ) : null}
            </div>

            <button
              type="button"
              onClick={() => void onAction(reminder, "archive")}
              disabled={busy}
              className="inline-flex h-9 shrink-0 items-center justify-center rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] px-3 text-sm font-medium text-[var(--text-primary)] transition hover:bg-[var(--surface-hover)] disabled:cursor-not-allowed disabled:opacity-55"
            >
              Cancel
            </button>
          </div>

          <ReminderMeta reminder={reminder} />
        </div>
      </div>
    </article>
  );
}

function compactReminderTitle(value: string): string {
  let title = value.trim().replace(/\s+/g, " ");

  title = title.replace(
    /^(?:please\s+)?(?:can\s+you\s+)?(?:remind(?:\s+me)?\s+to|set\s+(?:me\s+)?a\s+reminder\s+to|remember\s+to)\s+/i,
    ""
  );
  title = title.replace(/\s+at$/, "");
  title = title.trim().replace(/[.,-]+$/, "");

  if (!title) {
    return "Reminder";
  }

  return `${title.charAt(0).toUpperCase()}${title.slice(1)}`;
}

function shouldShowReminderNote(
  note: string | null | undefined
): note is string {
  if (!note?.trim()) {
    return false;
  }

  return !/^User\s+(?:wants|needs|has|should)\b/i.test(note.trim());
}

function ReminderGroup({
  title,
  description,
  reminders,
  busyReminderId,
  onAction
}: {
  title: string;
  description: string;
  reminders: ReminderRead[];
  busyReminderId: number | null;
  onAction: (
    reminder: ReminderRead,
    action: "complete" | "mark_pending" | "archive"
  ) => Promise<void>;
}) {
  return (
    <section>
      <div className="mb-3 flex items-end justify-between gap-3">
        <div>
          <h3 className="text-sm font-semibold uppercase tracking-[0.14em] text-[var(--accent)]">
            {title}
          </h3>
          <p className="mt-1 text-xs text-[var(--text-muted)]">
            {description}
          </p>
        </div>
        <span className="rounded-full bg-[var(--surface)] px-2 py-1 text-xs font-semibold text-[var(--text-muted)]">
          {reminders.length}
        </span>
      </div>

      <div className="space-y-3">
        {reminders.map((reminder) => (
          <ReminderCard
            key={reminder.id}
            reminder={reminder}
            busy={busyReminderId === reminder.id}
            onAction={onAction}
          />
        ))}
      </div>
    </section>
  );
}

function ReminderAttentionRow({
  reminder
}: {
  reminder: ReminderRead;
}) {
  const reminderKind = getReminderKind(reminder);
  const displayTitle = compactReminderTitle(reminder.title);

  return (
    <div className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] p-3">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="truncate text-sm font-semibold text-[var(--text-strong)]">
            {displayTitle}
          </p>
          <p className="mt-1 text-xs text-[var(--text-muted)]">
            {relativeTime(reminder.due_at)}
          </p>
        </div>
        {reminderKind.kind === "watch" ? (
          <Clapperboard className="h-4 w-4 shrink-0 text-[var(--accent)]" />
        ) : (
          <TimerReset className="h-4 w-4 shrink-0 text-[var(--accent)]" />
        )}
      </div>
      <ReminderMeta reminder={reminder} compact />
    </div>
  );
}

function ReminderMeta({
  reminder,
  compact = false
}: {
  reminder: ReminderRead;
  compact?: boolean;
}) {
  return (
    <div
      className={`flex flex-wrap gap-2 text-xs text-[var(--text-muted)] ${
        compact ? "mt-3" : "mt-4"
      }`}
    >
      <span className="rounded-full bg-[var(--surface-soft)] px-2 py-1 capitalize">
        {reminder.status}
      </span>
      <span className="rounded-full bg-[var(--surface-soft)] px-2 py-1 capitalize">
        {reminder.priority}
      </span>
      <span className="rounded-full bg-[var(--surface-soft)] px-2 py-1">
        Due {formatDateTime(reminder.due_at)}
      </span>
      {getPlannedForText(reminder) ? (
        <span className="rounded-full bg-[var(--surface-soft)] px-2 py-1">
          {getPlannedForText(reminder)}
        </span>
      ) : null}
    </div>
  );
}

function ReminderEmptyState({ text }: { text: string }) {
  return (
    <div className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] p-4 text-sm text-[var(--text-muted)]">
      {text}
    </div>
  );
}

function getReminderKind(
  reminder: ReminderRead
): { kind: "watch" | "read" | "course" | "general"; label: string } {
  const metadataType = String(
    reminder.reminder_metadata?.item_type ??
      reminder.reminder_metadata?.watchlist_item_type ??
      ""
  ).toLowerCase();
  const searchableText = `${reminder.title} ${reminder.note ?? ""}`.toLowerCase();

  if (
    ["movie", "series", "video"].includes(metadataType) ||
    /\b(watch|movie|film|episode|series|video)\b/.test(searchableText)
  ) {
    return { kind: "watch", label: "Watch reminder" };
  }

  if (
    metadataType === "book" ||
    /\b(read|book|article)\b/.test(searchableText)
  ) {
    return { kind: "read", label: "Read reminder" };
  }

  if (
    metadataType === "course" ||
    /\b(course|lesson|lecture|study)\b/.test(searchableText)
  ) {
    return { kind: "course", label: "Course reminder" };
  }

  return { kind: "general", label: "Reminder" };
}

function getPlannedForText(reminder: ReminderRead): string | null {
  const value =
    reminder.reminder_metadata?.planned_for_text ??
    reminder.reminder_metadata?.planned_for ??
    reminder.reminder_metadata?.natural_due_text;

  if (typeof value !== "string") {
    return null;
  }

  const cleaned = value.trim();
  return cleaned || null;
}

function BirthdayWorkspace() {
  const [birthdays, setBirthdays] = useState<BirthdayRead[]>([]);
  const [upcomingBirthdays, setUpcomingBirthdays] = useState<
    BirthdayUpcomingRead[]
  >([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadBirthdays = useCallback(async () => {
    setLoading(true);
    setError(null);

    try {
      const asOfDate = todayInTimezone(DEFAULT_TIMEZONE);
      const [nextBirthdays, nextUpcomingBirthdays] = await Promise.all([
        apiGet<BirthdayRead[]>(
          "/birthdays?status=active&include_archived=false&limit=50"
        ),
        apiGet<BirthdayUpcomingRead[]>(
          `/birthdays/upcoming?as_of_date=${asOfDate}&upcoming_days=90&limit=50`
        )
      ]);

      setBirthdays(nextBirthdays);
      setUpcomingBirthdays(nextUpcomingBirthdays);
    } catch (caughtError) {
      setError(errorMessage(caughtError, "birthdays"));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadBirthdays();
  }, [loadBirthdays]);

  const todayCount = upcomingBirthdays.filter(
    (birthday) => birthday.days_until === 0
  ).length;
  const weekCount = upcomingBirthdays.filter(
    (birthday) => birthday.days_until >= 0 && birthday.days_until <= 7
  ).length;
  const contactCount = birthdays.filter(
    (birthday) => birthday.email || birthday.phone
  ).length;
  const relationshipCount = new Set(
    birthdays
      .map((birthday) => birthday.relationship?.trim().toLowerCase())
      .filter(Boolean)
  ).size;

  const stats = [
    ["Saved", birthdays.length],
    ["Today", todayCount],
    ["This week", weekCount],
    ["With contact", contactCount],
    ["Groups", relationshipCount]
  ];

  return (
    <section className="flex h-full min-h-0 flex-1 flex-col overflow-y-auto overscroll-contain py-5">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--accent)]">
            Birthdays
          </p>
          <h1 className="mt-3 text-3xl font-semibold text-[var(--text-strong)] sm:text-4xl">
            Never miss the people who matter.
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-[var(--text-muted)]">
            Memora keeps birthdays from chat visible, grouped by what is coming
            soon, and ready for daily briefings.
          </p>
        </div>

        <button
          type="button"
          onClick={() => void loadBirthdays()}
          disabled={loading}
          className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] px-3 text-sm font-medium text-[var(--text-primary)] transition hover:bg-[var(--surface-hover)] disabled:cursor-not-allowed disabled:opacity-60"
        >
          {loading ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <RefreshCw className="h-4 w-4" />
          )}
          Refresh
        </button>
      </div>

      {error ? (
        <div className="mt-4 flex items-start gap-2 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-3 text-sm text-[var(--text-primary)]">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[var(--accent)]" />
          <span>{error}</span>
        </div>
      ) : null}

      <div className="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        {stats.map(([label, value]) => (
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

      <div className="mt-5 grid gap-4 pb-6 lg:grid-cols-[minmax(0,1.35fr)_minmax(300px,0.7fr)]">
        <div className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-4 shadow-surface backdrop-blur-xl">
          <h2 className="text-lg font-semibold text-[var(--text-strong)]">
            Upcoming birthdays
          </h2>
          <p className="mt-1 text-sm text-[var(--text-muted)]">
            Sorted by the next 90 days so important dates stay in sight.
          </p>

          <div className="mt-4 space-y-3">
            {loading ? (
              <BirthdayEmptyState text="Loading birthdays..." />
            ) : upcomingBirthdays.length === 0 ? (
              <BirthdayEmptyState text="No upcoming birthdays found yet. Add one from chat and it will appear here." />
            ) : (
              upcomingBirthdays.map((birthday) => (
                <BirthdayUpcomingCard key={birthday.id} birthday={birthday} />
              ))
            )}
          </div>
        </div>

        <div className="space-y-4">
          <div className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-4 shadow-surface backdrop-blur-xl">
            <h2 className="text-lg font-semibold text-[var(--text-strong)]">
              Created from chat
            </h2>
            <p className="mt-1 text-sm text-[var(--text-muted)]">
              Tell Memora a birthday naturally. The backend stores the person,
              reminder rules, contact details, and leap-day policy.
            </p>
            <div className="mt-4 rounded-lg bg-[var(--surface)] p-3 text-sm leading-6 text-[var(--text-secondary)]">
              Example: &quot;Remember Anika&apos;s birthday is on March 12.&quot;
            </div>
          </div>

          <div className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-4 shadow-surface backdrop-blur-xl">
            <h2 className="text-lg font-semibold text-[var(--text-strong)]">
              Saved people
            </h2>
            <p className="mt-1 text-sm text-[var(--text-muted)]">
              Active birthday records currently tracked by Memora.
            </p>

            <div className="mt-4 space-y-3">
              {loading ? (
                <BirthdayEmptyState text="Loading saved people..." />
              ) : birthdays.length === 0 ? (
                <BirthdayEmptyState text="No saved birthdays yet." />
              ) : (
                birthdays.map((birthday) => (
                  <BirthdayPersonRow key={birthday.id} birthday={birthday} />
                ))
              )}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

function BirthdayUpcomingCard({
  birthday
}: {
  birthday: BirthdayUpcomingRead;
}) {
  const dueLabel =
    birthday.days_until === 0
      ? "Today"
      : birthday.days_until === 1
        ? "Tomorrow"
        : `In ${birthday.days_until} days`;

  return (
    <article className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] p-4">
      <div className="flex items-start gap-4">
        <div className="grid h-12 w-12 shrink-0 place-items-center rounded-lg bg-[var(--surface-soft)] text-[var(--accent)]">
          <Cake className="h-5 w-5" />
        </div>

        <div className="min-w-0 flex-1">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
            <div className="min-w-0">
              <h3 className="truncate text-base font-semibold text-[var(--text-strong)]">
                {birthday.name}
              </h3>
              <p className="mt-1 text-sm text-[var(--text-secondary)]">
                {formatDate(birthday.next_occurrence)}
                {birthday.turning_age ? `, turning ${birthday.turning_age}` : ""}
              </p>
            </div>
            <span className="w-fit rounded-full bg-[var(--surface-soft)] px-3 py-1 text-xs font-semibold text-[var(--accent)]">
              {dueLabel}
            </span>
          </div>

          <BirthdayMeta birthday={birthday} />
        </div>
      </div>
    </article>
  );
}

function BirthdayPersonRow({ birthday }: { birthday: BirthdayRead }) {
  return (
    <article className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] p-3">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="truncate text-sm font-semibold text-[var(--text-strong)]">
            {birthday.name}
          </p>
          <p className="mt-1 text-xs text-[var(--text-muted)]">
            {formatBirthdayDate(birthday.birth_month, birthday.birth_day)}
            {birthday.birth_year ? `, ${birthday.birth_year}` : ""}
          </p>
        </div>
        <Cake className="h-4 w-4 shrink-0 text-[var(--accent)]" />
      </div>
      <BirthdayMeta birthday={birthday} compact />
    </article>
  );
}

function BirthdayMeta({
  birthday,
  compact = false
}: {
  birthday: BirthdayRead;
  compact?: boolean;
}) {
  return (
    <div
      className={`flex flex-wrap gap-2 text-xs text-[var(--text-muted)] ${
        compact ? "mt-3" : "mt-4"
      }`}
    >
      {birthday.relationship ? (
        <span className="rounded-full bg-[var(--surface-soft)] px-2 py-1 capitalize">
          {birthday.relationship}
        </span>
      ) : null}
      {birthday.email ? (
        <span className="rounded-full bg-[var(--surface-soft)] px-2 py-1">
          Email saved
        </span>
      ) : null}
      {birthday.phone ? (
        <span className="rounded-full bg-[var(--surface-soft)] px-2 py-1">
          Phone saved
        </span>
      ) : null}
      {birthday.reminder_days_before.length > 0 ? (
        <span className="rounded-full bg-[var(--surface-soft)] px-2 py-1">
          Reminds {birthday.reminder_days_before.join(", ")} day
          {birthday.reminder_days_before.length === 1 ? "" : "s"} before
        </span>
      ) : null}
      <span className="rounded-full bg-[var(--surface-soft)] px-2 py-1">
        {formatTime(birthday.reminder_time)}
      </span>
    </div>
  );
}

function BirthdayEmptyState({ text }: { text: string }) {
  return (
    <div className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] p-4 text-sm text-[var(--text-muted)]">
      {text}
    </div>
  );
}

function AdminWorkspace() {
  const [admin, setAdmin] = useState<AdminUserRead | null>(null);
  const [users, setUsers] = useState<AdminUserRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadAdminPanel = useCallback(async () => {
    setLoading(true);
    setError(null);

    try {
      const [nextAdmin, nextUsers] = await Promise.all([
        apiGet<AdminUserRead>("/admin/me"),
        apiGet<AdminUserRead[]>("/admin/users?include_inactive=true&limit=50")
      ]);

      setAdmin(nextAdmin);
      setUsers(nextUsers);
    } catch (caughtError) {
      setError(errorMessage(caughtError, "admin controls"));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAdminPanel();
  }, [loadAdminPanel]);

  const activeUsers = users.filter((user) => user.is_active).length;
  const inactiveUsers = users.length - activeUsers;
  const adminUsers = users.filter((user) => user.role === "admin").length;

  const stats = [
    ["Total users", users.length],
    ["Active", activeUsers],
    ["Inactive", inactiveUsers],
    ["Admins", adminUsers]
  ];

  return (
    <section className="flex h-full min-h-0 flex-1 flex-col overflow-y-auto overscroll-contain py-5">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--accent)]">
            Admin
          </p>
          <h1 className="mt-3 text-3xl font-semibold text-[var(--text-strong)] sm:text-4xl">
            Control Memora from the real admin account.
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-[var(--text-muted)]">
            Phase 1 uses the seeded admin user while the backend stays ready for
            JWT-based accounts later.
          </p>
        </div>

        <button
          type="button"
          onClick={() => void loadAdminPanel()}
          disabled={loading}
          className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] px-3 text-sm font-medium text-[var(--text-primary)] transition hover:bg-[var(--surface-hover)] disabled:cursor-not-allowed disabled:opacity-60"
        >
          {loading ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <RefreshCw className="h-4 w-4" />
          )}
          Refresh
        </button>
      </div>

      {error ? (
        <div className="mt-4 flex items-start gap-2 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-3 text-sm text-[var(--text-primary)]">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[var(--accent)]" />
          <span>{error}</span>
        </div>
      ) : null}

      <div className="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {stats.map(([label, value]) => (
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

      <div className="mt-5 grid gap-4 pb-6 lg:grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)]">
        <div className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-4 shadow-surface backdrop-blur-xl">
          <h2 className="text-lg font-semibold text-[var(--text-strong)]">
            Current admin
          </h2>
          <p className="mt-1 text-sm text-[var(--text-muted)]">
            This is the account Memora is using for local Phase 1 operations.
          </p>

          <div className="mt-4">
            {loading ? (
              <AdminEmptyState text="Loading admin account..." />
            ) : admin ? (
              <AdminUserCard user={admin} highlighted />
            ) : (
              <AdminEmptyState text="No admin account returned by the backend." />
            )}
          </div>
        </div>

        <div className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-4 shadow-surface backdrop-blur-xl">
          <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
            <div>
              <h2 className="text-lg font-semibold text-[var(--text-strong)]">
                Users
              </h2>
              <p className="mt-1 text-sm text-[var(--text-muted)]">
                Real database users visible to the current admin.
              </p>
            </div>
            <span className="w-fit rounded-full bg-[var(--surface)] px-3 py-1 text-xs font-semibold text-[var(--accent)]">
              Limit 50
            </span>
          </div>

          <div className="mt-4 space-y-3">
            {loading ? (
              <AdminEmptyState text="Loading users..." />
            ) : users.length === 0 ? (
              <AdminEmptyState text="No users found." />
            ) : (
              users.map((user) => <AdminUserCard key={user.id} user={user} />)
            )}
          </div>
        </div>
      </div>
    </section>
  );
}

function AdminUserCard({
  user,
  highlighted = false
}: {
  user: AdminUserRead;
  highlighted?: boolean;
}) {
  return (
    <article
      className={`rounded-lg border p-4 ${
        highlighted
          ? "border-[var(--accent)] bg-[var(--surface)]"
          : "border-[var(--border-soft)] bg-[var(--surface)]"
      }`}
    >
      <div className="flex items-start gap-4">
        <div className="grid h-12 w-12 shrink-0 place-items-center rounded-lg bg-[var(--surface-soft)] text-[var(--accent)]">
          <Shield className="h-5 w-5" />
        </div>

        <div className="min-w-0 flex-1">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
            <div className="min-w-0">
              <h3 className="truncate text-base font-semibold text-[var(--text-strong)]">
                {user.display_name}
              </h3>
              <p className="mt-1 truncate text-sm text-[var(--text-secondary)]">
                {user.email}
              </p>
            </div>

            <div className="flex shrink-0 flex-wrap gap-2">
              <span className="rounded-full bg-[var(--surface-soft)] px-3 py-1 text-xs font-semibold capitalize text-[var(--accent)]">
                {user.role}
              </span>
              <span
                className={`rounded-full px-3 py-1 text-xs font-semibold ${
                  user.is_active
                    ? "bg-[var(--send-bg)] text-[var(--send-text)]"
                    : "bg-[var(--surface-soft)] text-[var(--text-muted)]"
                }`}
              >
                {user.is_active ? "Active" : "Inactive"}
              </span>
            </div>
          </div>

          <div className="mt-4 grid gap-2 text-xs text-[var(--text-muted)] sm:grid-cols-2">
            <span>Created {formatDateTime(user.created_at)}</span>
            <span>Updated {formatDateTime(user.updated_at)}</span>
          </div>
        </div>
      </div>
    </article>
  );
}

function AdminEmptyState({ text }: { text: string }) {
  return (
    <div className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] p-4 text-sm text-[var(--text-muted)]">
      {text}
    </div>
  );
}

function DocumentVaultWorkspace() {
  const [documents, setDocuments] = useState<DocumentRead[]>([]);
  const [query, setQuery] = useState("");
  const [documentType, setDocumentType] = useState("all");
  const [statusFilter, setStatusFilter] = useState<"active" | "archived">(
    "active"
  );
  const [loading, setLoading] = useState(true);
  const [busyDocumentId, setBusyDocumentId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadDocuments = useCallback(async () => {
    setLoading(true);
    setError(null);

    const params = new URLSearchParams({
      limit: "100",
      status: statusFilter
    });

    const cleanedQuery = query.trim();

    if (cleanedQuery) {
      params.set("query", cleanedQuery);
    }

    if (documentType !== "all") {
      params.set("document_type", documentType);
    }

    try {
      const nextDocuments = await apiGet<DocumentRead[]>(
        `/documents?${params.toString()}`
      );
      setDocuments(nextDocuments);
    } catch (caughtError) {
      setError(errorMessage(caughtError, "documents"));
    } finally {
      setLoading(false);
    }
  }, [documentType, query, statusFilter]);

  useEffect(() => {
    void loadDocuments();
  }, [loadDocuments]);

  async function updateDocumentStatus(document: DocumentRead) {
    const action = document.status === "archived" ? "restore" : "archive";

    setBusyDocumentId(document.id);
    setError(null);

    try {
      await apiPatch<DocumentRead>(`/documents/${document.id}`, {
        action
      });
      await loadDocuments();
    } catch (caughtError) {
      setError(errorMessage(caughtError, "documents"));
    } finally {
      setBusyDocumentId(null);
    }
  }

  const completedCount = documents.filter(
    (document) => document.processing_status === "completed"
  ).length;
  const failedCount = documents.filter(
    (document) => document.processing_status === "failed"
  ).length;
  const restrictedCount = documents.filter(
    (document) => document.sensitivity === "restricted"
  ).length;

  return (
    <section className="flex h-full min-h-0 flex-1 flex-col overflow-y-auto overscroll-contain py-5">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--accent)]">
            Document Vault
          </p>
          <h1 className="mt-3 text-3xl font-semibold text-[var(--text-strong)] sm:text-4xl">
            Every saved document, ready when asked.
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-[var(--text-muted)]">
            Search uploaded files, open secure downloads, and keep archived
            documents out of chat retrieval.
          </p>
        </div>

        <button
          type="button"
          onClick={() => void loadDocuments()}
          disabled={loading}
          className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] px-3 text-sm font-medium text-[var(--text-primary)] transition hover:bg-[var(--surface-hover)] disabled:cursor-not-allowed disabled:opacity-60"
        >
          {loading ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <RefreshCw className="h-4 w-4" />
          )}
          Refresh
        </button>
      </div>

      {error ? (
        <div className="mt-4 flex items-start gap-2 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-3 text-sm text-[var(--text-primary)]">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[var(--accent)]" />
          <span>{error}</span>
        </div>
      ) : null}

      <div className="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {[
          ["Visible docs", documents.length],
          ["Indexed", completedCount],
          ["Failed", failedCount],
          ["Restricted", restrictedCount]
        ].map(([label, value]) => (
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

      <div className="mt-5 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-4 shadow-surface backdrop-blur-xl">
        <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_180px_160px_auto]">
          <label className="relative block">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--text-muted)]" />
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") {
                  void loadDocuments();
                }
              }}
              placeholder="Search by title, owner, or keyword"
              className="h-11 w-full rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] pl-10 pr-3 text-sm text-[var(--text-strong)] placeholder:text-[var(--text-muted)] focus:outline-none"
            />
          </label>

          <select
            value={documentType}
            onChange={(event) => setDocumentType(event.target.value)}
            className="h-11 rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] px-3 text-sm text-[var(--text-strong)] focus:outline-none"
          >
            <option value="all">All types</option>
            <option value="identity">Identity</option>
            <option value="income_certificate">Income certificate</option>
            <option value="certificate">Certificate</option>
            <option value="resume">Resume</option>
            <option value="bill">Bill</option>
            <option value="medical">Medical</option>
            <option value="education">Education</option>
            <option value="legal">Legal</option>
            <option value="other">Other</option>
          </select>

          <select
            value={statusFilter}
            onChange={(event) =>
              setStatusFilter(event.target.value as "active" | "archived")
            }
            className="h-11 rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] px-3 text-sm text-[var(--text-strong)] focus:outline-none"
          >
            <option value="active">Active</option>
            <option value="archived">Archived</option>
          </select>

          <button
            type="button"
            onClick={() => void loadDocuments()}
            disabled={loading}
            className="inline-flex h-11 items-center justify-center gap-2 rounded-lg bg-[var(--active-bg)] px-4 text-sm font-semibold text-[var(--active-text)] transition hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <Search className="h-4 w-4" />
            Search
          </button>
        </div>
      </div>

      <div className="mt-5 grid gap-4 pb-6 xl:grid-cols-2">
        {loading ? (
          <DocumentVaultEmptyState text="Loading your document vault..." />
        ) : documents.length === 0 ? (
          <DocumentVaultEmptyState text="No documents match this view yet." />
        ) : (
          documents.map((document) => (
            <DocumentVaultCard
              key={document.id}
              document={document}
              busy={busyDocumentId === document.id}
              onToggleStatus={() => void updateDocumentStatus(document)}
            />
          ))
        )}
      </div>
    </section>
  );
}

function DocumentVaultCard({
  document,
  busy,
  onToggleStatus
}: {
  document: DocumentRead;
  busy: boolean;
  onToggleStatus: () => void;
}) {
  const downloadUrl = `${API_BASE_URL}/documents/${document.id}/download`;
  const fileKind = documentFileKind({
    id: document.id,
    title: document.title,
    fileName: document.file_name,
    filePath: document.file_path,
    mimeType: document.mime_type,
    sources: []
  });

  return (
    <article className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-3 shadow-surface backdrop-blur-xl">
      <div className="flex items-center gap-3">
        <div className="grid h-11 w-11 shrink-0 place-items-center rounded-lg bg-[var(--active-bg)] text-[var(--active-text)]">
          <FileText className="h-4 w-4" />
        </div>

        <div className="min-w-0 flex-1">
          <div className="flex min-w-0 items-center gap-2">
            <h2 className="truncate text-sm font-semibold text-[var(--text-strong)]">
              {document.title}
            </h2>
            <span className="shrink-0 rounded-full bg-[var(--surface)] px-2 py-0.5 text-[10px] font-semibold uppercase tracking-[0.12em] text-[var(--accent)]">
              {fileKind}
            </span>
          </div>
          <p className="mt-0.5 truncate text-xs text-[var(--text-muted)]">
            {humanizeLabel(document.document_type)}
            {document.owner_name ? ` · ${document.owner_name}` : ""}
          </p>
        </div>

        <div className="flex shrink-0 items-center gap-2">
          {document.status === "active" ? (
            <a
              href={downloadUrl}
              target="_blank"
              rel="noreferrer"
              className="inline-flex h-9 items-center justify-center gap-2 rounded-lg bg-[var(--active-bg)] px-3 text-sm font-semibold text-[var(--active-text)] transition hover:opacity-90"
            >
              <ExternalLink className="h-4 w-4" />
              Open
            </a>
          ) : null}
          <button
            type="button"
            onClick={onToggleStatus}
            disabled={busy}
            className="inline-flex h-9 items-center justify-center rounded-lg border border-[var(--border-soft)] bg-[var(--surface)] px-3 text-sm font-medium text-[var(--text-primary)] transition hover:bg-[var(--surface-hover)] disabled:cursor-not-allowed disabled:opacity-60"
          >
            {busy ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : document.status === "archived" ? (
              "Restore"
            ) : (
              "Archive"
            )}
          </button>
        </div>
      </div>

      {document.extraction_error ? (
        <p className="mt-3 rounded-lg bg-[var(--surface)] px-3 py-2 text-xs text-[var(--text-muted)]">
          {document.extraction_error}
        </p>
      ) : null}
    </article>
  );
}

function DocumentVaultEmptyState({ text }: { text: string }) {
  return (
    <div className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-4 text-sm text-[var(--text-muted)] shadow-surface backdrop-blur-xl xl:col-span-2">
      {text}
    </div>
  );
}

function NotificationBell({
  count,
  open,
  onClick
}: {
  count: number;
  open: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      aria-label={open ? "Close notifications" : "Open notifications"}
      aria-expanded={open}
      onClick={onClick}
      className="relative grid h-10 w-10 place-items-center rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] text-[var(--text-strong)] transition hover:bg-[var(--surface-hover)]"
    >
      <Bell className="h-5 w-5" />
      {count > 0 ? (
        <span className="absolute -right-1 -top-1 grid min-h-5 min-w-5 place-items-center rounded-full bg-[var(--send-bg)] px-1 text-[10px] font-bold text-[var(--send-text)]">
          {count > 99 ? "99+" : count}
        </span>
      ) : null}
    </button>
  );
}

function NotificationCenter({
  error,
  loading,
  notifications,
  open,
  onClose,
  onOpenDailyBriefing,
  onRefresh
}: {
  error: string | null;
  loading: boolean;
  notifications: NotificationRead[];
  open: boolean;
  onClose: () => void;
  onOpenDailyBriefing: () => void;
  onRefresh: () => Promise<void>;
}) {
  const [busyId, setBusyId] = useState<number | null>(null);

  if (!open) {
    return null;
  }

  async function openNotification(notification: NotificationRead) {
    setBusyId(notification.id);

    try {
      if (notification.status !== "read") {
        await apiPatch(`/notifications/${notification.id}`, {
          action: "mark_read"
        });
      }
      await onRefresh();

      if (notification.notification_type === "daily_briefing") {
        onOpenDailyBriefing();
      }
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-black/30 backdrop-blur-sm">
      <button
        type="button"
        aria-label="Close notifications"
        className="absolute inset-0 cursor-default"
        onClick={onClose}
      />
      <aside
        role="dialog"
        aria-modal="true"
        aria-label="Notifications"
        className="relative flex h-full w-full max-w-md flex-col border-l border-[var(--border-soft)] bg-[var(--sidebar-bg)] p-4 shadow-2xl"
      >
        <div className="flex items-center justify-between gap-3">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--accent)]">
              Notifications
            </p>
            <h2 className="mt-1 text-xl font-semibold text-[var(--text-strong)]">
              What needs your attention
            </h2>
          </div>
          <div className="flex gap-2">
            <button
              type="button"
              aria-label="Refresh notifications"
              onClick={() => void onRefresh()}
              className="grid h-10 w-10 place-items-center rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] text-[var(--text-primary)] transition hover:bg-[var(--surface-hover)]"
            >
              <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
            </button>
            <button
              type="button"
              aria-label="Close notifications"
              onClick={onClose}
              className="grid h-10 w-10 place-items-center rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] text-[var(--text-primary)] transition hover:bg-[var(--surface-hover)]"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        {error ? (
          <div className="mt-4 flex items-start gap-2 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-soft)] p-3 text-sm text-[var(--text-primary)]">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[var(--accent)]" />
            <span>{error}</span>
          </div>
        ) : null}

        <div className="mt-4 min-h-0 flex-1 space-y-2 overflow-y-auto overscroll-contain">
          {loading && notifications.length === 0 ? (
            <DailyBriefingEmptyState text="Loading notifications..." />
          ) : notifications.length === 0 ? (
            <DailyBriefingEmptyState text="You have no notifications yet." />
          ) : (
            notifications.map((notification) => {
              const unread = !["read", "archived"].includes(
                notification.status
              );

              return (
                <button
                  key={notification.id}
                  type="button"
                  disabled={busyId === notification.id}
                  onClick={() => void openNotification(notification)}
                  className={`w-full rounded-lg border p-3 text-left transition hover:bg-[var(--surface-hover)] disabled:opacity-60 ${
                    unread
                      ? "border-[var(--border-soft)] bg-[var(--surface-soft)]"
                      : "border-transparent bg-[var(--surface)] opacity-75"
                  }`}
                >
                  <div className="flex items-start justify-between gap-3">
                    <p className="text-sm font-semibold text-[var(--text-strong)]">
                      {notification.title}
                    </p>
                    {unread ? (
                      <span className="mt-1 h-2 w-2 shrink-0 rounded-full bg-[var(--accent)]" />
                    ) : null}
                  </div>
                  <p className="mt-1 text-sm leading-6 text-[var(--text-secondary)]">
                    {notification.message}
                  </p>
                  <div className="mt-2 flex flex-wrap gap-2 text-xs capitalize text-[var(--text-muted)]">
                    <span>{notification.notification_type.replaceAll("_", " ")}</span>
                    <span>{notification.status}</span>
                    <span>{formatDateTime(notification.created_at)}</span>
                  </div>
                  {notification.status === "failed" && notification.error_message ? (
                    <p className="mt-2 text-xs text-[var(--text-muted)]">
                      {notification.error_message}
                    </p>
                  ) : null}
                </button>
              );
            })
          )}
        </div>
      </aside>
    </div>
  );
}

function MobileHeader({
  notificationCount,
  notificationsOpen,
  theme,
  nextTheme,
  setNotificationsOpen,
  setTheme
}: {
  notificationCount: number;
  notificationsOpen: boolean;
  theme: ThemeMode;
  nextTheme: ThemeMode;
  setNotificationsOpen: (open: boolean) => void;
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
          <NotificationBell
            count={notificationCount}
            open={notificationsOpen}
            onClick={() => setNotificationsOpen(!notificationsOpen)}
          />
        </div>
      </div>
    </header>
  );
}

function ChatComposer({
  draft,
  sending,
  setDraft,
  onSend,
  onUpload
}: {
  draft: string;
  sending: boolean;
  setDraft: (value: string) => void;
  onSend: (message: string) => Promise<void>;
  onUpload: (file: File) => Promise<void>;
}) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void onSend(draft);
  }

  return (
    <form className="w-full max-w-3xl" onSubmit={handleSubmit}>
      <div className="rounded-[28px] border border-[var(--border-soft)] bg-[var(--composer-bg)] p-2 shadow-[0_22px_80px_rgba(0,0,0,0.38)] backdrop-blur-2xl">
        <div className="flex items-end gap-2">
          <button
            type="button"
            aria-label="Attach file"
            onClick={() => fileInputRef.current?.click()}
            disabled={sending}
            className="grid h-11 w-11 shrink-0 place-items-center rounded-full text-[var(--text-muted)] transition hover:bg-[var(--surface-hover)] hover:text-[var(--text-strong)]"
          >
            <Paperclip className="h-5 w-5" />
          </button>
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,.txt,.docx,.jpg,.jpeg,.png,.webp,application/pdf,text/plain,application/vnd.openxmlformats-officedocument.wordprocessingml.document,image/jpeg,image/png,image/webp"
            className="hidden"
            onChange={(event) => {
              const file = event.target.files?.[0];

              if (file) {
                void onUpload(file);
              }

              event.target.value = "";
            }}
          />
          <textarea
            rows={1}
            aria-label="Message Memora"
            placeholder="Message Memora"
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                void onSend(draft);
              }
            }}
            disabled={sending}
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
            disabled={sending || !draft.trim()}
            className="grid h-11 w-11 shrink-0 place-items-center rounded-full bg-[var(--send-bg)] text-[var(--send-text)] transition hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-55"
          >
            {sending ? (
              <Loader2 className="h-5 w-5 animate-spin" />
            ) : (
              <Send className="h-5 w-5" />
            )}
          </button>
        </div>
      </div>
    </form>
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
  const response = await apiFetch(path, {
    headers: {
      Accept: "application/json"
    }
  });

  return parseApiResponse<T>(response);
}

async function apiPost<T = unknown>(
  path: string,
  body: Record<string, unknown>,
  timeoutMs: number = API_REQUEST_TIMEOUT_MS,
): Promise<T> {
  const response = await apiFetch(path, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json"
    },
    body: JSON.stringify(body)
  }, timeoutMs);

  return parseApiResponse<T>(response);
}

async function apiForm<T = unknown>(
  path: string,
  body: FormData,
): Promise<T> {
  const response = await apiFetch(path, {
    method: "POST",
    headers: {
      Accept: "application/json"
    },
    body
  }, DOCUMENT_UPLOAD_TIMEOUT_MS);

  return parseApiResponse<T>(response);
}

async function apiPut<T = unknown>(
  path: string,
  body: Record<string, unknown>
): Promise<T> {
  const response = await apiFetch(path, {
    method: "PUT",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json"
    },
    body: JSON.stringify(body)
  });

  return parseApiResponse<T>(response);
}

async function apiPatch<T = unknown>(
  path: string,
  body: Record<string, unknown>
): Promise<T> {
  const response = await apiFetch(path, {
    method: "PATCH",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json"
    },
    body: JSON.stringify(body)
  });

  return parseApiResponse<T>(response);
}

async function apiFetch(
  path: string,
  init: RequestInit,
  timeoutMs: number = API_REQUEST_TIMEOUT_MS,
): Promise<Response> {
  const controller = new AbortController();
  const timeoutId = window.setTimeout(
    () => controller.abort(),
    timeoutMs,
  );

  try {
    return await authenticatedFetch(API_BASE_URL, path, {
      ...init,
      signal: controller.signal
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw new Error(
        "Memora took too long to respond. Please try again in a moment.",
      );
    }

    if (error instanceof TypeError) {
      throw new Error(
        `Cannot reach the Memora backend at ${API_BASE_URL}. Check that it is running and try again.`,
      );
    }

    throw error;
  } finally {
    window.clearTimeout(timeoutId);
  }
}

async function parseApiResponse<T>(response: Response): Promise<T> {
  if (response.ok) {
    return response.json() as Promise<T>;
  }

  let message = `Request failed with status ${response.status}`;

  try {
    const payload = await response.json();
    if (payload && typeof payload === "object" && "detail" in payload) {
      if (typeof payload.detail === "string") {
        message = payload.detail;
      } else if (
        payload.detail &&
        typeof payload.detail === "object" &&
        "message" in payload.detail &&
        typeof payload.detail.message === "string"
      ) {
        message = payload.detail.message;
      }
    }
  } catch {
    // Keep the generic status message when the backend response is not JSON.
  }

  throw new Error(message);
}

function errorMessage(error: unknown, fallbackContext = "email intelligence"): string {
  if (error instanceof Error) {
    return error.message;
  }

  return `Something went wrong while loading ${fallbackContext}.`;
}

function dailyBriefingGreeting(value?: string | null): string {
  const fallback =
    "Good morning. Here is what needs your attention today.";

  if (!value?.trim()) {
    return fallback;
  }

  const normalized = value.replace(/\s+/g, " ").trim();
  const categoryHeading = normalized.match(
    /\s(?:Important emails(?: and opportunities)?|Emails|Tasks|Habits(?: and streaks)?|Reminders|Birthdays|Watchlist)(?=\s|:)/i
  );
  const greetingOnly = categoryHeading?.index
    ? normalized.slice(0, categoryHeading.index).trim()
    : normalized;
  const sentences = greetingOnly.match(/[^.!?]+[.!?]+|[^.!?]+$/g);
  const greeting = sentences?.slice(0, 2).join(" ").trim() || fallback;

  if (greeting.length <= 280) {
    return greeting;
  }

  return `${greeting.slice(0, 277).trimEnd()}...`;
}

function formatDate(value: string): string {
  return new Intl.DateTimeFormat("en", {
    day: "numeric",
    month: "short",
    year: "numeric"
  }).format(new Date(value));
}

function formatBirthdayDate(month: number, day: number): string {
  return new Intl.DateTimeFormat("en", {
    day: "numeric",
    month: "long"
  }).format(new Date(2000, month - 1, day));
}

function unreadNotificationCount(notifications: NotificationRead[]): number {
  return notifications.filter(
    (notification) =>
      notification.status !== "read" && notification.status !== "archived"
  ).length;
}

function showForegroundBrowserNotifications(
  notifications: NotificationRead[]
): void {
  if (
    !("Notification" in window) ||
    window.Notification.permission !== "granted"
  ) {
    return;
  }

  let shownIds: number[] = [];

  try {
    const storedValue = window.localStorage.getItem(
      SHOWN_BROWSER_NOTIFICATIONS_KEY
    );
    shownIds = storedValue ? (JSON.parse(storedValue) as number[]) : [];
  } catch {
    shownIds = [];
  }

  const shownIdSet = new Set(shownIds);
  const recentCutoff = Date.now() - 5 * 60 * 1000;

  for (const notification of notifications) {
    if (
      notification.notification_channel !== "browser" ||
      shownIdSet.has(notification.id) ||
      Date.parse(notification.created_at) < recentCutoff ||
      ["read", "archived", "failed"].includes(notification.status)
    ) {
      continue;
    }

    const browserNotification = new window.Notification(notification.title, {
      body: notification.message,
      tag: `memora-notification-${notification.id}`
    });
    browserNotification.onclick = () => {
      window.focus();
      browserNotification.close();
    };
    shownIdSet.add(notification.id);
  }

  window.localStorage.setItem(
    SHOWN_BROWSER_NOTIFICATIONS_KEY,
    JSON.stringify(Array.from(shownIdSet).slice(-200))
  );
}

function formatDateTime(value: string): string {
  return new Intl.DateTimeFormat("en", {
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
    month: "short"
  }).format(new Date(value));
}

function formatTime(value: string): string {
  const [hourPart = "0", minutePart = "0"] = value.split(":");
  const date = new Date();
  date.setHours(Number(hourPart), Number(minutePart), 0, 0);

  return new Intl.DateTimeFormat("en", {
    hour: "numeric",
    minute: "2-digit"
  }).format(date);
}

function todayInTimezone(timezone: string): string {
  const parts = new Intl.DateTimeFormat("en", {
    day: "2-digit",
    month: "2-digit",
    timeZone: timezone,
    year: "numeric"
  }).formatToParts(new Date());

  const year = parts.find((part) => part.type === "year")?.value;
  const month = parts.find((part) => part.type === "month")?.value;
  const day = parts.find((part) => part.type === "day")?.value;

  return `${year}-${month}-${day}`;
}

function isWithinNextDays(value: string, days: number): boolean {
  const dueDate = new Date(value);

  if (Number.isNaN(dueDate.getTime())) {
    return false;
  }

  const now = new Date();
  const limit = new Date(now);
  limit.setDate(now.getDate() + days);

  return dueDate >= now && dueDate <= limit;
}

function isPastDate(value: string): boolean {
  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return false;
  }

  return date < new Date();
}

function isSameLocalDate(value: string, target: Date): boolean {
  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return false;
  }

  return date.toDateString() === target.toDateString();
}

function isTomorrowLocalDate(value: string): boolean {
  const tomorrow = new Date();
  tomorrow.setDate(tomorrow.getDate() + 1);

  return isSameLocalDate(value, tomorrow);
}

function relativeTime(value: string): string {
  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return "No valid due time";
  }

  const differenceMs = date.getTime() - Date.now();
  const absoluteMinutes = Math.round(Math.abs(differenceMs) / 60000);
  const suffix = differenceMs < 0 ? "ago" : "from now";

  if (absoluteMinutes < 60) {
    return `${absoluteMinutes} min ${suffix}`;
  }

  const absoluteHours = Math.round(absoluteMinutes / 60);

  if (absoluteHours < 24) {
    return `${absoluteHours} hr ${suffix}`;
  }

  const absoluteDays = Math.round(absoluteHours / 24);
  return `${absoluteDays} day${absoluteDays === 1 ? "" : "s"} ${suffix}`;
}
