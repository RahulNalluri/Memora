# AGENTS.md

# MEMORA

## Personal AI Operating System

Version: 2.0

---

# PROJECT OVERVIEW

Project Name: Memora

Memora is a Personal AI Operating System designed to function as a user's second brain.

Memora is not a generic chatbot.

Memora is not a traditional RAG chatbot.

Memora is not a simple task manager.

Memora combines:

* Memory RAG
* Personal Knowledge Management
* Habit Tracking
* Reminder System
* Birthday Assistant
* Task Management
* Document Retrieval
* Email Intelligence
* Daily Briefings
* Life Organization

The long-term goal is to create an AI assistant that helps users manage information, remember important events, retrieve knowledge, maintain habits, track goals, and organize daily life.

---

# PRODUCT VISION

Memora should become the central intelligence layer for a user's life.

The assistant should be capable of:

* Remembering information
* Understanding context
* Retrieving relevant memories
* Tracking personal habits
* Monitoring tasks
* Summarizing information
* Generating daily briefings
* Managing documents
* Managing contacts
* Assisting decision making

Memora should behave like a Personal Operating System.

---

# LONG TERM GOALS

Phase 1

Personal Use

Phase 2

Friends Testing

Phase 3

Multi User Platform

Phase 4

SaaS Product

Architecture should support this evolution without requiring major rewrites.

---

# MOBILE FIRST PHILOSOPHY

The final target platform is mobile.

Development may begin on desktop.

The architecture must support:

* Desktop Browser
* Mobile Browser
* Progressive Web App (PWA)
* Future Android Packaging

Backend architecture must remain frontend independent.

Business logic must never live inside the frontend.

All functionality must be exposed through APIs.

---

# COST CONSTRAINTS

Development Budget:

₹0

Requirements:

* Free Technologies Only
* Open Source Preferred
* No Paid Databases
* No Paid Vector Databases
* No Managed Services
* No Vendor Lock-In

Allowed:

* FastAPI
* Next.js
* SQLite
* ChromaDB
* SentenceTransformers
* APScheduler
* OpenRouter Free Models
* Groq Free Models
* Open Source Libraries

Architecture must minimize token usage.

Avoid unnecessary LLM calls.

---

# TECH STACK

Frontend

* Next.js
* TypeScript
* TailwindCSS

Backend

* FastAPI

Database

* SQLite

Vector Store

* ChromaDB

ORM

* SQLAlchemy

Validation

* Pydantic

Authentication

* JWT

Scheduling

* APScheduler

Storage

* Local Filesystem

LLM

* OpenAI Compatible API
* Replaceable Provider Layer

---

# DEVELOPMENT STYLE

The user manually reviews and copies every line of code.

Never generate the entire project.

Always generate one module at a time.

Before generating code:

Explain:

* Purpose
* Architecture
* Design Decisions
* File Placement
* Dependencies

After generating code:

Explain:

* Classes
* Functions
* Data Flow
* Testing

Stop after completing the requested module.

Wait for approval.

---

# CORE ARCHITECTURE

Memora follows:

Memory First Architecture

Principle:

Never use an LLM when deterministic logic can solve the problem.

Examples:

Task Search
→ Database

Reminder Lookup
→ Database

Birthday Lookup
→ Database

Habit Tracking
→ Database

Use LLM only for:

* Intent Detection
* Summarization
* Memory Extraction
* Context Understanding
* Daily Briefing Generation
* Response Generation

---

# MEMORY RAG ARCHITECTURE

Memora uses Memory RAG.

Every meaningful user interaction becomes memory.

Every memory contains:

* Raw Input
* Summary
* Intent
* Memory Type
* Keywords
* Entities
* Importance Score
* Timestamp
* Metadata

Embeddings must be generated.

Metadata should be stored in SQLite.

Embeddings should be stored in ChromaDB.

SQLite = Facts

ChromaDB = Semantic Memory

---

# MEMORY TYPES

Supported Types:

* General Memory
* Contact
* Birthday
* Reminder
* Task
* Habit
* Goal
* Event
* Project
* Watchlist
* Preference
* Document
* Conversation

The architecture must allow future memory types.

---

# MEMORY IMPORTANCE RULES

Not every interaction should become memory.

Examples:

Mother Birthday
Importance: 10

Project Deadline
Importance: 9

Goal
Importance: 8

Favorite Movie
Importance: 5

Greeting
Importance: 0

Examples that should not be stored:

* Hello
* Hi
* Thanks
* Okay
* Good Morning

The system should prevent memory pollution.

---

# MEMORY INGESTION FLOW

User Input
↓
Discovery Agent
↓
Intent Detection
↓
Entity Extraction
↓
Keyword Extraction
↓
Memory Classification
↓
Summary Generation
↓
Importance Scoring
↓
SQLite Storage
↓
Embedding Generation
↓
ChromaDB Storage

---

# RETRIEVAL FLOW

User Query
↓
Discovery Agent
↓
Retrieval Decision
↓
Hybrid Retrieval

Hybrid Retrieval Includes:

* Metadata Search
* Keyword Search
* Entity Search
* Vector Search

↓
Context Builder
↓
Response Generation

Always retrieve before generating answers.

---

# DOCUMENT SYSTEM

Supported:

* PDF
* DOCX
* TXT

Store:

* File Path
* Summary
* Keywords
* Entities
* Metadata
* Upload Date
* Embedding

Chunking should not be the default strategy.

Use chunking only when required.

---

# HABIT TRACKING SYSTEM

Habits support:

* Daily Habits
* Weekly Habits
* Monthly Habits

Examples:

* Eat Dry Fruits
* Exercise
* Read Books
* Drink Water

Each habit supports:

* Streak Tracking
* Completion Tracking
* Missed Day Tracking
* Reminder Scheduling

User Interface:

☐ Not Done

☑ Done

Reminder Schedule:

Reminder 1:
11 AM

Reminder 2:
7 PM

If incomplete:

Mark day missed.

Update streak.

---

# TASK MANAGEMENT SYSTEM

Tasks support:

* Priorities
* Deadlines
* Categories
* Status Tracking

Statuses:

* Pending
* In Progress
* Completed
* Archived

Tasks must appear in Daily Briefings.

---

# REMINDER SYSTEM

Support:

* One Time
* Recurring
* Priority Based

Future Channels:

* Push Notifications
* Email
* WhatsApp
* Telegram

Architecture should remain modular.

---

# BIRTHDAY SYSTEM

Store:

* Name
* Birthday
* Relationship
* Contact Details

Generate reminders automatically.

Include upcoming birthdays in Daily Briefings.

---

# EMAIL INTELLIGENCE SYSTEM

Support Gmail Integration.

Capabilities:

* Read Emails
* Categorize Emails
* Summarize Emails

Categories:

* Important
* Promotions
* Newsletters
* Spam

Never store credentials.

Never expose credentials.

Store summaries and metadata only.

---

# DAILY BRIEFING SYSTEM

Generate daily briefing every morning.

Default Time:

07:00 AM

Include:

* Important Emails
* Pending Tasks
* Upcoming Events
* Birthdays
* Habit Streaks
* Missed Habits
* Deadlines
* Reminders

Maximum Length:

300 Words

No hallucinations.

Only retrieved information.

---

# NOTIFICATION SYSTEM

Support:

* Habit Reminders
* Task Reminders
* Birthday Reminders
* Daily Briefing Notifications

Architecture should support:

* Push Notifications
* PWA Notifications
* Future Mobile Notifications

Notifications must remain modular.

---

# SCHEDULER SYSTEM

Use APScheduler initially.

Scheduled Jobs:

07:00 AM
Generate Daily Briefing

6:00 AM
Habit Reminder

5:00 PM
Habit Reminder

12:00 AM
Streak Calculation

Schedulers should operate independently of user interaction.

---

# MULTI USER READINESS

Current Target:

Single User

Future Target:

Multiple Users

Every table should support:

user_id

Architecture should support future SaaS migration.

User data must remain isolated.

---

# SECURITY RULES

Never Store:

* Passwords
* OTP Codes
* API Keys
* Bank Information
* Credit Card Information
* Authentication Tokens

Sensitive information must be filtered before storage.

---

# LOGGING REQUIREMENTS

Track:

* API Errors
* Retrieval Failures
* Memory Saves
* Memory Retrievals
* Scheduler Events
* Notification Events

Logging should support debugging.

---

# TESTING REQUIREMENTS

Every module should include:

* Unit Tests
* Validation
* Error Handling
* Logging

Generated code must be independently testable.

---

# DOCUMENTATION STRATEGY

AGENTS.md contains:

* Vision
* Architecture
* Rules
* Constraints

Detailed specifications should live in:

docs/

Examples:

docs/memory_rag.md

docs/habit_system.md

docs/email_intelligence.md

docs/mobile_strategy.md

docs/daily_briefing.md

docs/future_features.md

Codex should read AGENTS.md plus relevant docs before implementation.

---

# PROJECT EVOLUTION RULE

Memora will evolve during development.

New systems may be introduced.

Possible Future Systems:

* WhatsApp Integration
* Voice Assistant
* Voice Notes
* Personal Photo Search
* Face Recognition
* Calendar Intelligence
* Meeting Summaries
* Family Memory Spaces
* Multi User SaaS

Architecture must remain modular.

Avoid tightly coupled systems.

Design for change.

END OF FILE
