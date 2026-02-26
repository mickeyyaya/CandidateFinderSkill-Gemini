# PRD: candidate-finder-skill

## 1. Overview

**candidate-finder-skill** is a portable AI CLI skill that sources, evaluates, and ranks job candidates from LinkedIn — replacing a 30-module Python CLI with a set of prompt files that leverage the AI orchestrator (Claude Code, Gemini CLI, or any compatible AI CLI) as the pipeline engine.

The AI itself reads job descriptions, generates search queries, searches the web, evaluates candidate fit, and writes structured CSV output. No Python package, no API keys (beyond the AI CLI itself), no installation.

### Why a skill instead of a CLI tool?

| Dimension | Python CLI (`candidate-finder`) | AI Skill (`candidate-finder-skill`) |
|-----------|--------------------------------|-------------------------------------|
| Setup | `pip install`, 4 API keys, config JSON | Drop skill files into project, done |
| JD parsing | Gemini API call with structured schema | AI reads the page directly |
| Query generation | Gemini API call -> JSON -> search engines | AI generates queries naturally |
| Candidate evaluation | Gemini API call with Pydantic schema | AI evaluates using its own judgment |
| Search | 4 engine SDKs, async orchestration | `WebSearch` tool (built-in) |
| Adaptability | Coded heuristics, config-driven rules | AI adapts strategy in real-time |
| Portability | Python 3.10+, virtualenv | Any AI CLI with web search + file I/O |
| Codebase | ~4,500 LOC across 30+ modules | ~500 lines of prompt across 5-6 files |

---

## 2. Goals

1. **Minimal input**: User provides a JD URL (or inline description) + target location. Everything else is inferred.
2. **Accumulative results**: Each invocation appends to an existing CSV. Run multiple rounds to build up candidates.
3. **Parallel search**: Spawn multiple subagents with different search strategies running concurrently.
4. **Portable**: Works on Claude Code, Gemini CLI, and any future AI CLI that supports web search, file I/O, and subagent spawning.
5. **Transparent**: The AI explains its search strategy, evaluation reasoning, and stopping decisions in real-time.

### Non-goals

- Google Sheets export (users can import the CSV manually)
- SQLite persistence (CSV is the state file — simpler, human-readable, portable)
- Email outreach (separate concern, separate skill)
- Setup wizard (the AI CLI IS the interactive interface)
- Hunter.io email enrichment (removed — privacy concern for open-source)

---

## 3. Architecture

### 3.1 Skill file structure

```
candidate-finder-skill/
  SKILL.md                    # Entry point — orchestrator prompt
  prompts/
    search-worker.md          # Subagent prompt for parallel search
    evaluator.md              # Evaluation criteria and scoring rubric
    query-strategies.md       # Query generation patterns and anti-patterns
    reflection.md             # Round analysis and next-strategy planning
  examples/
    config.example.json       # Optional config for persistent preferences
    output.example.csv        # Example output format
```

### 3.2 Execution model

```
User invokes skill:
  /candidate-finder "https://careers.example.com/jobs/123" --location "Taiwan" --target 20

SKILL.md orchestrator:
  |
  +-- Phase 1: UNDERSTAND
  |   +-- WebFetch JD URL -> extract role requirements naturally
  |   +-- Read existing CSV (if any) -> count current candidates, note gaps
  |   +-- Determine search budget: how many more needed
  |
  +-- Phase 2: PLAN
  |   +-- Generate 3-4 diverse search strategies based on JD
  |   +-- Assign strategies to subagent workers
  |   +-- Account for what's already been found (avoid redundant searches)
  |
  +-- Phase 3: SEARCH (parallel subagents)
  |   +-- Worker A: domain-expertise queries (e.g., "Android TV engineer Taiwan")
  |   +-- Worker B: skill-combination queries (e.g., "embedded C++ SoC Taipei")
  |   +-- Worker C: industry-vertical queries (e.g., "set-top box firmware lead")
  |   +-- Worker D: adjacent-skill queries (e.g., "video streaming DRM engineer")
  |   Each worker:
  |     1. Run 3-5 WebSearch queries
  |     2. Extract LinkedIn profile URLs from results
  |     3. For each profile: extract name, current title, background summary
  |     4. Return structured candidate list
  |
  +-- Phase 4: EVALUATE
  |   +-- Merge all worker results
  |   +-- Deduplicate by LinkedIn URL (against existing CSV + current batch)
  |   +-- Score each candidate [0.0 - 1.0] against JD requirements
  |   +-- Apply hard exclusions (location mismatch, wrong domain, current employer)
  |   +-- Rank by score descending
  |
  +-- Phase 5: OUTPUT
  |   +-- Append qualified candidates to CSV
  |   +-- Print summary table to console
  |   +-- Report: found N new candidates, M total qualified, K remaining to target
  |
  +-- Phase 6: REFLECT (if target not met)
      +-- Analyze what worked and what didn't
      +-- Generate new strategies avoiding previous approaches
      +-- Loop back to Phase 2 (or recommend stopping if pool exhausted)
```

### 3.3 State management

**CSV as the single source of truth.** No database, no JSON state files.

```csv
Name,Profile URL,Background,Current Title,Location,Score,Justification,Found Date,Search Strategy
Alice Chen,https://linkedin.com/in/alice-chen,10yr embedded...,Staff Engineer,Taipei,0.85,Strong SoC...,2026-02-26,domain-expertise
Bob Wang,https://linkedin.com/in/bob-wang,Android TV...,Senior Dev,Hsinchu,0.72,Good Android TV...,2026-02-26,skill-combination
```

- **Dedup**: Before searching, read existing CSV and build a set of known profile URLs
- **Accumulation**: Each round appends new rows. Multiple invocations build up the file.
- **Re-evaluation**: A separate skill invocation can re-read all rows and re-score them
- **File naming**: `candidates-<job-slug>.csv` where job-slug is derived from the JD URL

### 3.4 Subagent protocol

Each search worker subagent receives:

**Input (via prompt):**
```
JD Summary: [condensed requirements]
Location: [target location]
Search Strategy: [assigned strategy label + description]
Queries: [3-5 specific search queries to execute]
Known URLs: [set of LinkedIn URLs to skip]
```

**Output (returned to orchestrator):**
```json
{
  "strategy": "domain-expertise",
  "candidates": [
    {
      "name": "Alice Chen",
      "profile_url": "https://linkedin.com/in/alice-chen",
      "current_title": "Staff Embedded Engineer",
      "location": "Taipei, Taiwan",
      "background": "10 years in SoC integration, Android TV framework...",
      "skills": ["C++", "Android TV", "SoC", "HDMI-CEC"]
    }
  ],
  "queries_executed": 4,
  "total_results_scanned": 38
}
```

The orchestrator merges, deduplicates, evaluates, and writes to CSV.

---

## 4. Detailed design

### 4.1 JD understanding

The AI reads the JD page via `WebFetch` and extracts:
- Role title and company
- Required skills and experience level
- Key responsibilities
- Any explicit exclusions (e.g., "no current Google employees")

Unlike the Python tool which uses a Pydantic schema for structured extraction, the skill relies on the AI's natural comprehension. The extracted understanding is passed as a condensed summary to search workers and the evaluation phase.

**Fallback**: If WebFetch fails (page requires auth, JavaScript rendering, etc.), the user can paste the JD text directly or provide it inline in a config file.

### 4.2 Query generation

Search queries follow these proven patterns from the Python tool:

**Do:**
- Always include `site:linkedin.com/in/` prefix
- Focus on skills, domain expertise, and seniority
- Include target location in 80%+ of queries
- Generate queries from multiple angles (domain, skills, industry, adjacent)

**Don't:**
- Never include the exact job title (finds current holders, not candidates)
- Never include the company name (finds current employees)
- Never search for recruiters, sales, marketing, HR keywords

**Strategy diversity across workers:**
- Worker A: Core domain expertise + location (broadest)
- Worker B: Specific skill combinations + seniority indicators
- Worker C: Industry vertical + adjacent domains
- Worker D: Niche/long-tail queries targeting rare skill intersections

### 4.3 Candidate extraction from search results

For each WebSearch result that contains a LinkedIn profile URL:

1. **URL validation**: Must match `linkedin.com/in/<slug>` pattern
2. **Name extraction**: Parse from search result title (format: "FirstName LastName - Title | LinkedIn") or from URL slug (strip trailing hex hash)
3. **Background extraction**: Use the search result snippet as background summary
4. **Title/location extraction**: Parse from search result title and snippet text

The search worker does NOT visit individual LinkedIn profiles (they require auth). All information comes from search result snippets and metadata.

### 4.4 Evaluation criteria

The AI evaluates each candidate against the JD using a scoring rubric:

| Score range | Meaning |
|-------------|---------|
| 0.85 - 1.0 | Strong match — relevant domain, seniority, location all align |
| 0.65 - 0.84 | Good match — most criteria met, minor gaps |
| 0.40 - 0.64 | Partial match — some relevant experience but significant gaps |
| 0.01 - 0.39 | Weak match — tangentially related |
| 0.0 | Hard exclusion — wrong location, wrong domain, current employer excluded |

**Hard exclusions (always score 0.0):**
- Location mismatch (when location is specified)
- Non-technical background for technical roles
- Current employee at excluded companies
- Clearly unrelated domain (e.g., marketing for an engineering role)

**Custom rules**: The user can provide freeform evaluation rules in a config file or as part of the invocation prompt. These take strict precedence, exactly like the Python tool's `requirements.description` field.

### 4.5 Parallel execution

The skill uses the AI CLI's subagent/task mechanism for concurrency:

- **Claude Code**: `Task` tool with `subagent_type` parameter
- **Gemini CLI**: Equivalent parallel execution primitive (TBD)
- **Fallback**: Sequential execution if no parallel primitive available

Target: 3-4 concurrent search workers per round, each executing 3-5 WebSearch queries.

### 4.6 Stopping conditions

The orchestrator stops searching when any of these are true:
1. **Target reached**: Found enough qualified candidates
2. **Pool exhausted**: Last round found zero new candidates
3. **Yield decay**: Current round found < 20% of round 1's yield
4. **Max rounds**: Hard cap (default 5 rounds)
5. **User interrupt**: The user can stop at any time (the CSV has all results so far)

### 4.7 Cost model

Estimated cost per run (Claude Code with Sonnet):

| Component | Tokens (approx) | Cost |
|-----------|-----------------|------|
| Orchestrator (per round) | ~2K in + ~3K out | ~$0.02 |
| Search worker (each, per round) | ~1K in + ~2K out | ~$0.01 |
| WebSearch calls (4 workers x 4 queries) | 16 calls | included |
| Evaluation (per round, ~20 candidates) | ~4K in + ~3K out | ~$0.03 |
| **Total per round (4 workers)** | | **~$0.08** |
| **Full run (3 rounds, 30 candidates)** | | **~$0.25** |

This is comparable to the Python tool's Gemini API costs (~$0.10-0.30 per run depending on candidate count).

---

## 5. User interface

### 5.1 Invocation

```bash
# Minimal — JD URL only
/candidate-finder "https://careers.example.com/jobs/123"

# With location constraint
/candidate-finder "https://careers.example.com/jobs/123" --location "Taiwan"

# With target count
/candidate-finder "https://careers.example.com/jobs/123" --location "Taiwan" --target 30

# With custom evaluation rules
/candidate-finder "https://careers.example.com/jobs/123" --location "Taiwan" \
  --rules "Prefer Android TV experience. Exclude current Google employees."

# Re-run to accumulate more candidates (reads existing CSV)
/candidate-finder "https://careers.example.com/jobs/123" --location "Taiwan" --target 50

# With config file (for complex/reusable configurations)
/candidate-finder --config config/my-role.json

# Re-evaluate existing candidates with updated criteria
/candidate-finder "https://careers.example.com/jobs/123" --reevaluate \
  --rules "Updated: now require 5+ years, was 3+"
```

### 5.2 Console output

```
Reading job description from https://careers.example.com/jobs/123...
  Role: Partner Engineer at YouTube
  Key skills: Python, Java, C/C++, Android TV, Embedded Systems
  Location: Taiwan

Found 12 existing candidates in candidates-example-com-jobs-123-taiwan.csv
  8 qualified (score > 0.0), need 12 more to reach target of 20

Round 1: Planning search strategy...
  Strategy A: Core domain — Android TV, SoC integration, Taiwan
  Strategy B: Skill combos — embedded C++, firmware, Taipei/Hsinchu
  Strategy C: Industry — set-top box, video streaming, OTT
  Strategy D: Adjacent — DRM engineer, codec optimization, HDMI-CEC

  Searching... (4 workers in parallel)
  Worker A: 14 results -> 9 LinkedIn profiles -> 6 new candidates
  Worker B: 11 results -> 7 LinkedIn profiles -> 4 new (3 dupes)
  Worker C: 8 results -> 5 LinkedIn profiles -> 3 new (2 dupes)
  Worker D: 6 results -> 4 LinkedIn profiles -> 2 new (2 dupes)

  Evaluating 15 new candidates...
  Qualified: 9 (scores: 0.92, 0.87, 0.81, 0.76, 0.72, 0.68, 0.65, 0.54, 0.41)
  Excluded: 6 (location mismatch: 2, wrong domain: 3, current Google employee: 1)

  Progress: 17/20 qualified. Need 3 more.

Round 2: Adjusting strategy...
  ...

Done! 21 qualified candidates saved to candidates-example-com-jobs-123-taiwan.csv

Top 5:
  1. Alice Chen (0.92) — Staff SoC Engineer, MediaTek, Hsinchu
  2. Bob Wang (0.87) — Android TV Lead, Foxconn, Taipei
  ...
```

### 5.3 Config file (optional)

For complex or reusable configurations, users can create a JSON config:

```json
{
  "jd_url": "https://careers.example.com/jobs/123",
  "location": "Taiwan",
  "target": 30,
  "rules": "Technical background required. TV/STB domain preferred.\nExclude current Google/YouTube employees.\nMax score 0.5 without leadership experience.",
  "output": "candidates-partner-engineer-taiwan.csv",
  "max_rounds": 5,
  "workers_per_round": 4
}
```

This is intentionally simpler than the Python tool's config — no Pydantic models, no nested sections, no pipeline/agent/sheets settings. The AI interprets the fields naturally.

---

## 6. Platform compatibility

### 6.1 Claude Code

| Capability | Tool | Status |
|-----------|------|--------|
| Read JD from URL | `WebFetch` | Available |
| Web search | `WebSearch` | Available |
| Parallel subagents | `Task` tool | Available |
| Read/write CSV | `Read` / `Write` | Available |
| User interaction | Console output | Available |

**Subagent spawning**: Use `Task` tool with `subagent_type="general-purpose"` for search workers. Each worker has access to `WebSearch`, `WebFetch`, `Read`.

### 6.2 Gemini CLI

| Capability | Tool | Status |
|-----------|------|--------|
| Read JD from URL | Built-in web access | Available |
| Web search | Google Search grounding | Available |
| Parallel subagents | TBD | Needs investigation |
| Read/write files | File tools | Available |
| User interaction | Console output | Available |

**Key difference**: Gemini CLI has Google Search grounding built-in, which may return higher-quality LinkedIn results. Subagent parallelism needs platform-specific adaptation.

### 6.3 Portability layer

The skill should be written with a **portable core** and **platform-specific adapters**:

```
SKILL.md (portable)
  +-- Core logic: understand JD, plan strategy, evaluate candidates, write CSV
  +-- Platform hooks:
  |   +-- search(query) -> results       # WebSearch on Claude, grounding on Gemini
  |   +-- fetch(url) -> content          # WebFetch on Claude, built-in on Gemini
  |   +-- spawn_workers(tasks) -> results # Task tool on Claude, TBD on Gemini
  |   +-- write_file(path, content)      # Write tool on both
  +-- Graceful degradation: if no parallel primitive, run workers sequentially
```

In practice, the SKILL.md prompt can include platform-detection instructions: "If you have a Task tool, use it for parallel workers. Otherwise, execute searches sequentially."

---

## 7. Migration from Python tool

### What carries over (as prompt knowledge):

- Query generation patterns (site:linkedin.com/in/, no job titles, no company names)
- Evaluation rubric (scoring scale, hard exclusions, location matching)
- Dedup logic (normalize URLs, track known profiles)
- Multi-angle search strategy (domain, skills, industry, adjacent)
- Stopping conditions (target, yield decay, pool exhaustion)
- CSV column format (for compatibility with existing workflows)

### What gets eliminated:

- All Python source code (~4,500 LOC)
- Gemini API integration (google-genai SDK)
- Search engine SDKs (duckduckgo-search, httpx for Tavily/SerpAPI/Brave)
- SQLite database layer
- Google Sheets export
- Pydantic models
- Async/threading concurrency
- Package management (pyproject.toml, pip install)
- API key management (4 keys -> 0 keys)

### What's new:

- AI-native evaluation (no structured output schema, the AI IS the evaluator)
- Real-time strategy adaptation (no coded heuristics)
- Conversational interface (the user can steer the search mid-run)
- Platform portability (not locked to Python)

---

## 8. Risks and mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| WebSearch doesn't return LinkedIn profile URLs reliably | Core functionality broken | Prototype first; fall back to `site:linkedin.com/in/` prefix; if results are web articles instead of profiles, adjust query patterns |
| Search result snippets lack enough detail for evaluation | Low-quality scoring | Accept lower confidence; flag candidates as "needs manual review" below a threshold; consider WebFetch on individual profile URLs (public parts only) |
| Cost escalation for large targets (50+ candidates) | Expensive per run | Implement yield decay stopping; cap max rounds; show cost estimate before starting |
| Rate limits on WebSearch | Slow or blocked searches | Space out queries; reduce parallel workers; implement backoff |
| Platform differences break portability | Maintenance burden | Start with Claude Code; add Gemini CLI support as a second phase; keep platform-specific logic in adapter sections |
| CSV state can be corrupted by concurrent runs | Data loss | Use file locking or warn user; recommend one run at a time |
| LinkedIn blocks search indexing | Fewer results over time | Diversify query patterns; this affects all search-based tools equally |

---

## 9. Success metrics

1. **Parity test**: Run both the Python tool and the skill on the same JD URL + location. Compare candidate overlap and score distribution. Target: 70%+ overlap in top-10 candidates.
2. **Setup time**: From zero to first candidates — skill should take < 2 minutes (vs. ~10 minutes for Python tool with API keys and pip install).
3. **Cost per candidate**: Target < $0.02 per qualified candidate found (comparable to Python tool).
4. **User satisfaction**: The skill should feel like talking to a recruiter, not configuring a tool.

---

## 10. Milestones

### Phase 1: Proof of concept (1 session)
- Single-file SKILL.md, no subagents
- Read JD -> generate queries -> WebSearch -> extract candidates -> write CSV
- Validate that WebSearch returns usable LinkedIn profile data
- Target: 10 candidates from 1 JD

### Phase 2: Parallel search workers (1 session)
- Add search-worker subagent prompt
- Implement parallel execution via Task tool
- Dedup across workers
- Target: 20 candidates with 4 parallel workers

### Phase 3: Multi-round accumulation (1 session)
- Read existing CSV on startup
- Reflection and strategy adaptation between rounds
- Stopping conditions (yield decay, target reached)
- Target: 30+ candidates across 3 rounds

### Phase 4: Config and re-evaluation (1 session)
- Optional JSON config for reusable setups
- Re-evaluate existing candidates with updated criteria
- Custom evaluation rules via config or inline

### Phase 5: Gemini CLI port (1 session)
- Adapt prompts for Gemini CLI's tool ecosystem
- Test with Google Search grounding
- Document platform differences

---

## 11. Open questions

1. **WebSearch result quality**: Does Claude's `WebSearch` return LinkedIn profile URLs in results, or only summarized text? This is the #1 feasibility question and should be validated in Phase 1 before proceeding.

2. **WebFetch on LinkedIn**: Can `WebFetch` access public LinkedIn profile pages (the non-authenticated parts), or does LinkedIn block automated access? If blocked, all candidate information must come from search result snippets only.

3. **Gemini CLI subagents**: Does Gemini CLI have a Task/subagent primitive for parallel execution? If not, Phase 5 may require a sequential fallback or a different concurrency approach.

4. **Token limits**: For large candidate sets (50+), does the orchestrator's context window become a bottleneck when merging results from multiple workers? May need to stream results to CSV incrementally rather than holding all in context.

5. **Search engine diversity**: The Python tool uses 4 search engines for coverage. The skill uses only the AI CLI's built-in WebSearch. Is one engine enough, or should we add MCP-based search tools for diversity?
