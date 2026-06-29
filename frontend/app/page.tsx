import {
  Bell,
  BookOpenCheck,
  CalendarDays,
  CheckCircle2,
  ChevronRight,
  Clock3,
  Flame,
  Inbox,
  ListChecks,
  MessageCircle,
  Moon,
  Search,
  Sparkles,
  Star,
  Target,
  TimerReset
} from "lucide-react";

const briefingItems = [
  "Reply to the internship email before evening.",
  "Drink Water is due 6 more times today.",
  "Monthly Budget Review is scheduled at 9:00 AM."
];

const habits = [
  { title: "Drink Water", progress: "2/8", streak: "5d", status: "Active" },
  { title: "Exercise", progress: "0/1", streak: "12d", status: "Due" },
  { title: "Read", progress: "1/1", streak: "8d", status: "Done" }
];

const tasks = [
  { title: "Finish email sync module", priority: "High", due: "Today" },
  { title: "Review habit dashboard UI", priority: "Medium", due: "Tomorrow" },
  { title: "Plan Gmail OAuth approach", priority: "High", due: "This week" }
];

const emails = [
  { sender: "Careers Team", subject: "Interview confirmation needed", score: 9 },
  { sender: "Google", subject: "Security alert for account access", score: 8 },
  { sender: "Newsletter", subject: "Weekly AI digest", score: 5 }
];

const reminders = [
  { title: "Budget Review", time: "9:00 AM" },
  { title: "Drink Water", time: "6:00 PM" },
  { title: "Daily Briefing", time: "Tomorrow 7:00 AM" }
];

const navItems = [
  { label: "Briefing", icon: Sparkles, active: true },
  { label: "Chat", icon: MessageCircle },
  { label: "Tasks", icon: ListChecks },
  { label: "Habits", icon: Flame },
  { label: "Emails", icon: Inbox }
];

export default function Home() {
  return (
    <main className="min-h-screen">
      <div className="mx-auto flex min-h-screen w-full max-w-[1440px] flex-col lg:flex-row">
        <aside className="hidden w-[268px] shrink-0 border-r border-white/8 bg-memora-ink/55 px-5 py-6 backdrop-blur xl:block">
          <BrandBlock />
          <nav className="mt-8 space-y-1">
            {navItems.map((item) => (
              <button
                key={item.label}
                className={`flex h-11 w-full items-center gap-3 rounded-lg px-3 text-left text-sm transition ${
                  item.active
                    ? "bg-memora-paper text-memora-ink"
                    : "text-memora-mist/70 hover:bg-white/7 hover:text-memora-paper"
                }`}
                type="button"
              >
                <item.icon className="h-4 w-4" />
                <span>{item.label}</span>
              </button>
            ))}
          </nav>
          <div className="mt-8 rounded-lg border border-white/10 bg-white/5 p-4">
            <p className="text-xs uppercase tracking-[0.18em] text-memora-slate">
              System
            </p>
            <p className="mt-2 text-sm text-memora-paper">
              Memory, habits, reminders, birthdays, email, and briefings are
              ready for Phase 1.
            </p>
          </div>
        </aside>

        <section className="flex min-w-0 flex-1 flex-col">
          <header className="sticky top-0 z-20 border-b border-white/8 bg-memora-ink/80 px-4 py-3 backdrop-blur md:px-6 xl:hidden">
            <div className="flex items-center justify-between">
              <BrandBlock compact />
              <button
                className="grid h-10 w-10 place-items-center rounded-lg border border-white/10 bg-white/5 text-memora-paper"
                aria-label="Open notifications"
                type="button"
              >
                <Bell className="h-4 w-4" />
              </button>
            </div>
          </header>

          <div className="grid flex-1 gap-5 px-4 py-5 md:px-6 lg:grid-cols-[minmax(0,1fr)_360px] lg:gap-6 lg:py-6">
            <div className="min-w-0 space-y-5">
              <TopBar />
              <BriefingPanel />
              <section className="grid gap-5 md:grid-cols-2">
                <HabitPanel />
                <TaskPanel />
              </section>
              <ChatPanel />
            </div>

            <aside className="space-y-5">
              <FocusPanel />
              <EmailPanel />
              <ReminderPanel />
            </aside>
          </div>

          <MobileNav />
        </section>
      </div>
    </main>
  );
}

function BrandBlock({ compact = false }: { compact?: boolean }) {
  return (
    <div className="flex items-center gap-3">
      <div className="relative h-10 w-10 rounded-lg bg-memora-paper shadow-lift">
        <div className="absolute left-2 top-2 h-2 w-6 rounded-full bg-memora-slate" />
        <div className="absolute left-2 top-[17px] h-2 w-6 rounded-full bg-memora-charcoal" />
        <div className="absolute left-2 top-6 h-2 w-6 rounded-full bg-memora-night" />
      </div>
      <div>
        <p className="text-base font-semibold leading-none text-memora-paper">
          Memora
        </p>
        {!compact ? (
          <p className="mt-1 text-xs text-memora-slate">Personal AI OS</p>
        ) : null}
      </div>
    </div>
  );
}

function TopBar() {
  return (
    <section className="flex flex-col gap-4 rounded-lg border border-white/10 bg-white/[0.045] p-4 shadow-surface md:flex-row md:items-center md:justify-between">
      <div>
        <p className="flex items-center gap-2 text-sm text-memora-sage">
          <Moon className="h-4 w-4" />
          Monday, 29 June
        </p>
        <h1 className="mt-2 text-2xl font-semibold text-memora-paper md:text-3xl">
          Today&apos;s command center
        </h1>
      </div>
      <div className="flex items-center gap-2 rounded-lg border border-white/10 bg-memora-night px-3 py-2">
        <Search className="h-4 w-4 text-memora-slate" />
        <input
          className="h-8 min-w-0 flex-1 bg-transparent text-sm text-memora-paper placeholder:text-memora-slate focus:outline-none md:w-64"
          placeholder="Search memories, tasks, emails"
        />
      </div>
    </section>
  );
}

function BriefingPanel() {
  return (
    <section className="rounded-lg border border-white/10 bg-memora-paper p-5 text-memora-ink shadow-surface">
      <div className="flex flex-col gap-4 md:flex-row md:items-start md:justify-between">
        <div>
          <p className="flex items-center gap-2 text-sm font-medium text-memora-charcoal">
            <Sparkles className="h-4 w-4" />
            Daily Briefing
          </p>
          <h2 className="mt-2 text-2xl font-semibold md:text-3xl">
            Three things need your attention.
          </h2>
        </div>
        <button
          className="flex h-10 items-center justify-center gap-2 rounded-lg bg-memora-ink px-4 text-sm font-medium text-memora-paper"
          type="button"
        >
          Open briefing
          <ChevronRight className="h-4 w-4" />
        </button>
      </div>
      <div className="mt-5 grid gap-3 md:grid-cols-3">
        {briefingItems.map((item) => (
          <div
            className="rounded-lg border border-memora-ink/10 bg-white/45 p-3 text-sm text-memora-charcoal"
            key={item}
          >
            {item}
          </div>
        ))}
      </div>
    </section>
  );
}

function HabitPanel() {
  return (
    <Panel title="Habits" icon={Flame} action="View">
      <div className="space-y-3">
        {habits.map((habit) => (
          <div
            className="flex items-center justify-between rounded-lg bg-white/[0.045] p-3"
            key={habit.title}
          >
            <div>
              <p className="font-medium text-memora-paper">{habit.title}</p>
              <p className="mt-1 text-xs text-memora-slate">
                {habit.progress} complete
              </p>
            </div>
            <div className="text-right">
              <p className="text-sm text-memora-sage">{habit.streak}</p>
              <p className="mt-1 text-xs text-memora-slate">{habit.status}</p>
            </div>
          </div>
        ))}
      </div>
    </Panel>
  );
}

function TaskPanel() {
  return (
    <Panel title="Pending Work" icon={ListChecks} action="Add">
      <div className="space-y-3">
        {tasks.map((task) => (
          <div
            className="flex items-start gap-3 rounded-lg bg-white/[0.045] p-3"
            key={task.title}
          >
            <CheckCircle2 className="mt-0.5 h-4 w-4 text-memora-sage" />
            <div className="min-w-0 flex-1">
              <p className="truncate font-medium text-memora-paper">
                {task.title}
              </p>
              <p className="mt-1 text-xs text-memora-slate">
                {task.priority} priority · {task.due}
              </p>
            </div>
          </div>
        ))}
      </div>
    </Panel>
  );
}

function ChatPanel() {
  return (
    <section className="rounded-lg border border-white/10 bg-white/[0.045] p-4 shadow-surface">
      <div className="flex items-center justify-between">
        <div>
          <p className="text-sm text-memora-sage">Memora Chat</p>
          <h2 className="mt-1 text-xl font-semibold text-memora-paper">
            Ask, remember, organize
          </h2>
        </div>
        <MessageCircle className="h-5 w-5 text-memora-slate" />
      </div>
      <div className="mt-4 rounded-lg bg-memora-night p-3">
        <p className="text-sm text-memora-mist">
          Create a reminder to review my Gmail sync tomorrow morning.
        </p>
      </div>
      <div className="mt-3 flex gap-2">
        <input
          className="h-11 min-w-0 flex-1 rounded-lg border border-white/10 bg-memora-ink px-3 text-sm text-memora-paper placeholder:text-memora-slate focus:outline-none"
          placeholder="Tell Memora what to do"
        />
        <button
          className="grid h-11 w-11 place-items-center rounded-lg bg-memora-paper text-memora-ink"
          aria-label="Send message"
          type="button"
        >
          <ChevronRight className="h-5 w-5" />
        </button>
      </div>
    </section>
  );
}

function FocusPanel() {
  return (
    <Panel title="Focus" icon={Target}>
      <div className="grid grid-cols-2 gap-3">
        <Metric icon={Inbox} label="Important" value="3" />
        <Metric icon={TimerReset} label="Due" value="5" />
        <Metric icon={BookOpenCheck} label="Habits" value="2/4" />
        <Metric icon={CalendarDays} label="Birthdays" value="1" />
      </div>
    </Panel>
  );
}

function EmailPanel() {
  return (
    <Panel title="Important Emails" icon={Inbox} action="Sync">
      <div className="space-y-3">
        {emails.map((email) => (
          <div
            className="rounded-lg border border-white/8 bg-white/[0.045] p-3"
            key={email.subject}
          >
            <div className="flex items-center justify-between gap-3">
              <p className="truncate text-sm font-medium text-memora-paper">
                {email.sender}
              </p>
              <span className="flex items-center gap-1 text-xs text-memora-amber">
                <Star className="h-3.5 w-3.5" />
                {email.score}
              </span>
            </div>
            <p className="mt-1 truncate text-sm text-memora-slate">
              {email.subject}
            </p>
          </div>
        ))}
      </div>
    </Panel>
  );
}

function ReminderPanel() {
  return (
    <Panel title="Reminders" icon={Clock3}>
      <div className="space-y-3">
        {reminders.map((reminder) => (
          <div
            className="flex items-center justify-between rounded-lg bg-white/[0.045] p-3"
            key={`${reminder.title}-${reminder.time}`}
          >
            <p className="text-sm font-medium text-memora-paper">
              {reminder.title}
            </p>
            <p className="text-xs text-memora-slate">{reminder.time}</p>
          </div>
        ))}
      </div>
    </Panel>
  );
}

function Metric({
  icon: Icon,
  label,
  value
}: {
  icon: typeof Inbox;
  label: string;
  value: string;
}) {
  return (
    <div className="rounded-lg bg-white/[0.045] p-3">
      <Icon className="h-4 w-4 text-memora-sage" />
      <p className="mt-3 text-xl font-semibold text-memora-paper">{value}</p>
      <p className="mt-1 text-xs text-memora-slate">{label}</p>
    </div>
  );
}

function Panel({
  title,
  icon: Icon,
  action,
  children
}: {
  title: string;
  icon: typeof Inbox;
  action?: string;
  children: React.ReactNode;
}) {
  return (
    <section className="rounded-lg border border-white/10 bg-white/[0.045] p-4 shadow-surface">
      <div className="mb-4 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Icon className="h-4 w-4 text-memora-sage" />
          <h2 className="font-semibold text-memora-paper">{title}</h2>
        </div>
        {action ? (
          <button
            className="text-sm text-memora-sage hover:text-memora-paper"
            type="button"
          >
            {action}
          </button>
        ) : null}
      </div>
      {children}
    </section>
  );
}

function MobileNav() {
  return (
    <nav className="sticky bottom-0 z-20 border-t border-white/10 bg-memora-ink/90 px-2 py-2 backdrop-blur xl:hidden">
      <div className="grid grid-cols-5 gap-1">
        {navItems.map((item) => (
          <button
            className={`flex h-12 flex-col items-center justify-center gap-1 rounded-lg text-[11px] ${
              item.active
                ? "bg-memora-paper text-memora-ink"
                : "text-memora-slate"
            }`}
            key={item.label}
            type="button"
          >
            <item.icon className="h-4 w-4" />
            <span>{item.label}</span>
          </button>
        ))}
      </div>
    </nav>
  );
}
