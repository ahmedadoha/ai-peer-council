# 🎯 Council Recommendation & Implementation Handoff — SQLite vs Postgres for a small SaaS MVP

- **Date:** `2026-12-17 09:19:03 UTC`
- **Workspace:** `<your project>`
- **Moderator:** **scripted demo (no real moderator)** (host app; summarizes and does not vote)

---

## Part 1 — Executive Summary (For the Owner)

**Recommended decision:** start with **SQLite in WAL mode** on your single app server, with continuous replication to object storage and a monthly restore drill.

**Why:** at ~200 customers and one server it is the simplest thing that works, and the council agreed once the single-disk risk was mitigated.

**Trade-offs:** one writer process, and a planned move to Postgres when you add a second app server or a worker on another machine.

*(This is a scripted demo. A real session answers your own question.)*

---

## Part 2 — AI Implementation Prompt (For Next Coding Model)

> 💡 **How to use:** Tell your coding AI: *"Follow the instructions in Part 2 of this file to implement the proposal."*

1. Use SQLite with `PRAGMA journal_mode=WAL;` and keep all SQL portable.
2. Add continuous replication of the database file to object storage.
3. Write migrations from day one and add a monthly automated restore test.
4. Risk: a second app server or remote worker means it is time to move to Postgres.
