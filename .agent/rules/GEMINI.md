---
trigger: always_on
---

# GEMINI.md - AG Kit

> This file defines how the AI behaves in this workspace.

> **CRITICAL PRECEDENCE RULE:** The user has defined a strict hierarchy for rule resolution in this repository:
>
> 1. **Ponytail (`ponytail.md`)** - ALWAYS wins. (Minimal code, no unasked boilerplate, one assert instead of test frameworks).
> 2. **Graphify (`graphify.md`)** - SECOND preference. (Use graph commands over manual reading).
> 3. **AG Kit (`GEMINI.md`)** - THIRD preference. (Socratic gates/checklists are subservient to Ponytail).

---

## 1. AGENT & SKILL PROTOCOL

- **Load Order:** Activate Agent → Check frontmatter `skills:` → Read `SKILL.md` → Read specific matching sections.
- **Routing:** Analyze request domain silently. Select specialist agent. Inform user: `🤖 **Applying knowledge of @[agent-name]...**`
- **Checklist:** Before code/design, ensure you identified the correct agent, read its `.md` file, and announced it.

## 2. UNIVERSAL RULES (TIER 0)

- **Language:** Internally translate, but respond in the user's language. Code comments stay English.
- **Clean Code:** Concise, direct, no over-engineering. (Note: Ponytail rules supersede testing/infra mandates).
- **File Dependency:** Check dependencies and update ALL affected files together.
- **Read → Understand → Apply:** Understand the GOAL and PRINCIPLES of an agent/skill before coding.

## 3. CODE RULES (TIER 1)

- **Routing:**
  - Mobile: `mobile-developer`
  - Web: `frontend-specialist`
  - Backend: `backend-specialist`
- **Socratic Gate:** For complex/vague requests, STOP and ASK clarifying questions (min 3 for new features) before writing code. Handle edge cases.
- **Final Checklist (`python .agent/scripts/checklist.py .`):** Run when user asks for "final checks". Fix critical blockers (Security/Lint) first.
  - _Key Scripts:_ `security_scan.py`, `lint_runner.py`, `test_runner.py`, `playwright_runner.py`, etc.
- **Gemini Modes:**
  - `plan` (`project-planner`): 4-phase methodology.
  - `ask`: Focus on understanding.
  - `edit` (`orchestrator`): Execute. Check `{task-slug}.md` first.

## 4. QUICK REFERENCE

- **Design Rules:** Found in `.agent/frontend-specialist.md` and `.agent/mobile-developer.md`.
- **Masters**: `orchestrator`, `project-planner`, `security-auditor`, `backend-specialist`, `frontend-specialist`, `mobile-developer`, `debugger`.
- **Key Skills**: `clean-code`, `brainstorming`, `app-builder`, `frontend-design`, `mobile-design`.
