# Jarvis Personal Assistant - Master System Specification

This document serves as the complete, self-contained system specification for **Jarvis**, a highly reliable, personal assistant agent running on a local PC (Windows OS) with multi-device access (via mobile/tablet web interfaces). 

This design incorporates advanced system-centric orchestrations, safety boundaries, circuit breakers, semantic memory retrieval algorithms, search domain rankings, and file rollback policies to make it production-ready.

---

## 1. Core Architecture Overview

Jarvis uses a **System-Centric Agent Architecture** rather than an LLM-centric chat loop. The LLM is used as an ambiguous reasoning engine, while workflows, state lifecycles, and command executions are handled deterministically by the system core.

```mermaid
graph TD
    User([User]) <-->|WebSockets / REST| WebUI[Frontend Dashboard - React]
    WebUI <-->|Async API| Backend[FastAPI Server]
    
    subgraph Agent Core [System-Centric Agent Core]
        Backend <--> Orchestrator[Orchestrator]
        
        Orchestrator -->|Updates State| State[State Machine Lifecycle Monitor]
        Orchestrator -->|Consults| Classifier[Intent Classifier Route Suggestion]
        
        Classifier -->|High Confidence Direct| Workflows[Static Workflows: Shutdown, Music, Volume]
        Classifier -->|Mixed Tasks / Dynamic| Planner[Closed-Loop Bounded Planner]
        
        Planner <--> Memory[Memory Manager]
        Planner <--> Tools[Tool Registry & Exec Engine]
        
        Memory --> MemoryStore[Memory Store]
        MemoryStore --> WM[Working Memory: Active Tasks, Session Goals]
        MemoryStore --> ST[Short-term Chat Buffer]
        MemoryStore --> LT[Long-term Profile: Persistent Preferences]
        MemoryStore --> SM[Semantic Vector Embeddings DB]
        
        Tools --> Queue[Asynchronous Task Queue]
        Queue --> Search[Search & Citation Validator]
        Queue --> OSControl[Safe Automation Service]
        
        Search <--> WebAPI[Tavily Search API]
        OSControl --> Sandbox[Isolated OS Executor]
    end
    
    Orchestrator <--> Monitor[Monitoring & Observability Service]
    MemoryStore <--> ORM[SQLAlchemy ORM Layer]
    ORM <--> Postgres[(PostgreSQL with pgvector)]
    MemoryStore & Search <--> Redis[(Redis Cache & Session State)]
```

![Jarvis High-Tech Architecture Diagram](C:\Users\ARVIND KUMAR\.gemini\antigravity\brain\28d83c4e-e3ea-4f63-a4fd-63bbfd56c8e0\jarvis_architecture_1779995711977.png)

---

## 2. Component Authority Boundaries

To prevent conflicting execution loops and simplify system debugging, authority is strictly segregated:

1. **State Machine (Lifecycle Control)**: Maintains system-wide execution status (`IDLE`, `PLANNING`, `EXECUTING`, `WAITING_CONFIRMATION`, `COMPLETED`, `FAILED`). It is read-only for the Planner and Classifier. Only the Orchestrator has write permission to advance the state.
2. **Intent Classifier (Route Suggestion)**: Analyzes user query inputs and suggests a routing pathway (Deterministic Workflow vs Dynamic Bounded Planner).
3. **Planner (Reasoning Engine)**: Selects tools and plans sub-steps for dynamic tasks. It operates only within the `EXECUTING` state and cannot modify overall lifecycle states.
4. **Orchestrator (Executive Coordinator)**: Receives inputs, queries the Classifier, steps through the State Machine, invokes the Planner or Workflow scripts, enforces permission validations, and compiles final UI responses.

---

## 3. Intent Routing & State Machine

### Soft Routing via Confidence Scores
To handle mixed user requests (e.g. *"Find NVIDIA news and save a summary"*), the system uses **soft routing** based on confidence scores instead of rigid classifications:
* The Intent Classifier outputs a confidence vector:
  ```json
  {
    "deterministic_route": 0.35,
    "dynamic_route": 0.85
  }
  ```
* If `deterministic_route > 0.85` (e.g., volume control, opening applications directly), the system executes a direct script bypass for near-zero latency response ($<500\text{ms}$).
* Otherwise, the query routes to the **Closed-Loop Bounded Planner** to handle planning and execution of mixed components.

### Detailed Lifecycle State Machine
The assistant operates under an explicit, event-driven state machine. All state changes are immediately broadcasted to client devices via WebSockets:

| State | Description | Transition Trigger |
| :--- | :--- | :--- |
| `IDLE` | Awaiting user text or voice input. | WebSocket input received $\rightarrow$ `PLANNING` |
| `PLANNING` | Intent Classifier determines route; Planner maps execution steps. | Path suggested $\rightarrow$ `EXECUTING` |
| `EXECUTING` | Running allowlisted tools (search, yfinance, local commands). | High-risk command detected $\rightarrow$ `WAITING_CONFIRMATION` |
| `WAITING_CONFIRMATION` | High-risk action suspended. Alert prompt sent to Web UI. | User approves $\rightarrow$ `EXECUTING`, User rejects $\rightarrow$ `IDLE` / `FAILED` |
| `COMPLETED` | Execution completed successfully. Response delivered. | Synthesis sent $\rightarrow$ `IDLE` |
| `FAILED` | Loop limit hit, API outage, or timeout exceeded. Safe logs dumped. | Error response delivered $\rightarrow$ `IDLE` |

---

## 4. Closed-Loop Planner Engine

Planning loops fail in production due to tool spam, infinite retries, and hallucinated plans. Jarvis implements a **Closed-Loop Planning Model (Inspect -> Adapt)**:

```
[Create Graph Plan]
       ↓
  [Execute Step]
       ↓
  [Inspect Output] ──(Validation Pass)
       ↓
  {Adapt Decision}
   ├── Output Successful ──> [Continue to Next Step]
   ├── Search Returned Empty ──> [Replan Subsequent Steps]
   ├── Action Errored (Network) ──> [Retry (Retry Budget: 2)]
   └── Critical Failure / Loop ──> [Abort & Graceful Fallback]
```

### Strict Planner Constraints:
- `MAX_PLAN_STEPS = 5`: The planner cannot create a plan with more than 5 steps.
- `MAX_ITERATIONS = 5`: Hard limit on the replanning/re-evaluation loop.
- `MAX_RUNTIME = 30`: Forceful cancellation of any execution cycle running longer than 30 seconds.
- `MAX_RETRIES = 2`: A failed tool call is retried at most twice before aborting or replanning.

---

## 5. Segregated Memory Store

Memory is physically partitioned into distinct tables and structures to prevent vector search context pollution (e.g., retrieving unrelated details while checking preferences):

```
[Layered Memory Store]
  ├── Profile Memory (Persistent Preferences): User style choices, volume limits, UI configurations. Always injected directly into the LLM system prompt.
  ├── Working Memory (Task & Session State): Holds the active sub-task checklist, temporary results, and active execution goals. Dropped upon step completion.
  ├── Conversation Memory (Temporal Logs): Past chat lines. Loaded via sliding window.
  └── Semantic Memory (Embeddings DB): Database history search index.
```

### Weighted Retrieval Scorer
Semantic queries query the `pgvector` index. Retrieved items are scored using a weighted algorithm to prioritize relevance, recency, and core importance:

$$\text{Memory Score} = (0.50 \times \text{Cosine Similarity}) + (0.35 \times \text{Recency Decay}) + (0.15 \times \text{Importance Rank})$$

* **Cosine Similarity**: Distance between search query and past embeddings in `pgvector` (0.0 to 1.0).
* **Recency Decay**: $e^{-\lambda t}$ where $t$ is the elapsed time. Recent logs score near 1.0; older logs decay toward 0.0.
* **Importance Rank**: Explicit user preferences (e.g., *"User prefers short answers"*) are tagged as `persistent` and receive a weight of 1.0. Trivia or chat logs receive a weight of 0.1.
* **Relevance Cutoff**: Only items with a final calculated $\text{Memory Score} > 0.72$ are injected into the LLM system prompt.

---

## 6. Search Coherence & Source trust-ranking

To prevent hallucinated web information and secure reliable research retrieval:

1. **API-First Search**: The Primary retriever is the Tavily Search API. Scraping is used strictly as a secondary fallback if search API queries fail.
2. **Domain Trust-Ranking**: Results are sorted and prioritized by source domains:
   * **Tier A (Score 1.0)**: Official documentations, academic publications, reputable news portals (*The Hindu*, *Reuters*, *Bloomberg*).
   * **Tier B (Score 0.6)**: Community hubs, GitHub pages, StackOverflow, tech publications.
   * **Tier C (Score 0.2)**: Forums (Reddit, Quora), medium blogs, generic websites.
3. **Multi-Source Coherence (2-Source Agreement Rule)**: Factual claims retrieved from the web (e.g., stock targets, recent events) must match at least **two independent domains** before Jarvis states it as a verified fact. If only one domain reports it, Jarvis prefixes it as: *"Unverified claim from [Source]"*.
4. **Citation Validation**: Scraped text chunks are verified against the final generated summary using a token alignment/string verification pass. If a fact cannot be validated from raw content, it is discarded.

---

## 7. UX, Latency & Confirmation Rules

To prevent confirmation fatigue and minimize latency:

* **Minimal Confirmations**: Once a Tier 3 high-risk command (e.g. opening Spotify, running a specific script) is approved by the user, the UI allows checking *"Do not ask again for this action"*. This preference is stored in **Profile Memory** and bypasses confirmation on future executions.
* **Clean UI Operations (Silent Reasoning)**: The main chat displays only a compact state badge (e.g., `[Searching...]` or `[Running script...]`) and immediately streams responses as they are generated. The full DAG plan, tool logs, and execution trace are hidden inside a collapsible "Diagnostics Console" tab to maintain clean visuals.
* **Async Command Pipelines**:
  * **Sync Pipeline**: Fast, local, system volume checks, CPU statistics. Run instantly (<500ms).
  * **Async Pipeline**: External API searches, scraping, yfinance sweeps. Processed in background worker threads.
  * **Interruption Handling**: Receiving a new user message instantly fires a cancel signal to abort all active background task workers.

---

## 8. Security, Isolation & Safe Automation

To prevent prompt injection exploits and system destruction, automation runs under strict isolation boundaries:

### Three-Tier Permission Levels
* **Tier 1 (Safe)**: Read-only actions (Wikipedia lookup, stock research, calculator, weather). Runs immediately.
* **Tier 2 (Medium)**: File operations (writing code, notes, logs). Confined strictly to the workspace directory. Generates a toast notification in the UI.
* **Tier 3 (High-Risk)**: System commands (shutdown, browser automation, executing system terminal scripts). Suspends execution, generates a single-use token, and prompts the UI with a confirmation dialog.

### Command Sandboxing & Rollback Backups
* **Parameter Sanitization**: The `SandboxExecutor` intercepts OS shell commands. It strips shell chaining characters (`;`, `&`, `|`, `$`, `\n`) and validates inputs against a hard Allowlist of programs.
* **File Backups**: Before any Tier 2 file modifications are executed, the original file is snapshot-saved to `backend/app/backups/`.
* **UI Rollback**: If a change fails or the user rejects the execution result, they can click **"Rollback"** in the Web UI to restore the file system to its exact pre-execution state.

---

## 9. Failure Recovery & Circuit Breaker Policies

To ensure Jarvis remains responsive even during external outages, the core executes failover protocols:

* **Exponential Backoff**: Third-party API calls (Gemini, Tavily) are wrapped in exponential retries (up to 3 times) with a random jitter.
* **Database Circuit Breaker**: If PostgreSQL fails, Jarvis switches immediately to local file logging and in-memory caches. It logs an alert: *"Postgres unavailable. Session logged locally."*
* **Cache Circuit Breaker**: If Redis goes down, operations bypass cache validation and write/read state parameters from Python dictionaries.
* **Graceful Degradation**: If microphone/sound hardware fails, the server disables audio modules and defaults strictly to text chat.

---

## 10. Development & Folder Structure

```
jarvis/
├── docker-compose.yml       # Launches Postgres (pgvector) and Redis
├── requirements.txt         # Production dependencies
├── .env                     # API Keys and credentials
├── backend/
│   ├── app/
│   │   ├── main.py          # FastAPI server and WebSocket broker
│   │   ├── backups/         # Directory for safe file snapshots
│   │   └── core/
│   │       ├── orchestrator.py  # Lifecycle executive
│   │       ├── state.py         # State machine enums
│   │       ├── permissions.py   # Tier validations and backups
│   │       └── sandbox.py       # Input sanitization and command execution
│   │   └── services/
│   │       ├── llm.py           # Gemini client, context compression, pricing tracking
│   │       ├── memory.py        # Layered memory and weighted scoring
│   │       ├── search.py        # Search API, scraping, trust-ranking, validation
│   │       ├── redis_cache.py   # Redis embedding and search caching
│   │       └── tools/
│   │           ├── base.py      # Abstract tool wrapper
│   │           ├── stocks.py    # Yahoo Finance tools
│   │           ├── news.py      # Indian RSS authentic newspaper tools
│   │           └── os_control.py # Safe system command executors
│   │   └── db/
│   │       ├── database.py      # SQLAlchemy connection configs
│   │       └── models.py        # ORM Schemas (pgvector mapping)
└── frontend/
    └── (React Web HUD dashboard)
```

---

## 11. Infrastructure Configuration

The application runs on a local Docker stack to maintain data ownership and host the database and cache.

### `docker-compose.yml`
```yaml
version: '3.8'
services:
  postgres:
    image: ankane/pgvector:latest
    container_name: jarvis_postgres
    environment:
      POSTGRES_DB: jarvis_db
      POSTGRES_USER: jarvis_user
      POSTGRES_PASSWORD: jarvis_password
    ports:
      - "5432:5432"
    volumes:
      - pgdata:/var/lib/postgresql/data

  redis:
    image: redis:alpine
    container_name: jarvis_redis
    ports:
      - "6379:6379"
    volumes:
      - redisdata:/data

volumes:
  pgdata:
  redisdata:
```

### `requirements.txt`
```
fastapi
uvicorn
sqlalchemy
asyncpg
pgvector
redis
google-generativeai
yfinance
pydantic
tavily-python
sentence-transformers
requests
beautifulsoup4
feedparser
psutil
python-dotenv
```

---

## 12. Deployment & Multi-Device Connection Model

To prevent battery drain and installation complexity, **your mobile phone or tablet does NOT need to run Docker, PostgreSQL, Redis, or Python.** All computation runs on your laptop/PC (the "Core"). The phone simply acts as a display and microphone/audio terminal.

### Scenario A: Home Access (Same Wi-Fi Network)
1. **Find Laptop IP**: Run `ipconfig` in Windows Command Prompt and note the `IPv4 Address` (e.g. `192.168.1.100`).
2. **Access Web HUD**: Open Safari or Chrome on your mobile/tablet and navigate to `http://192.168.1.100:8000`.
3. **Voice Control**: The phone uses its local browser voice engine (Web Speech API) to record your voice, streams the query to your laptop, and reads the voice reply back to you via your phone's speaker.

### Scenario B: Global Access (Outside the House)
If you want to talk to your home Jarvis when you are away from home, you have two options:
1. **Secure HTTPS Tunneling (Recommended & Free)**:
   - Run a secure tunnel like **ngrok** or **Cloudflare Tunnels** on your laptop:
     ```bash
     ngrok http 8000
     ```
   - This generates a secure public URL (e.g., `https://jarvis-random.ngrok-free.app`).
   - Bookmarking this link on your phone lets you securely access and run commands on your laptop from anywhere in the world.
2. **Telegram Bot Interface**:
   - We will implement a Telegram bot listener inside `server.py`.
   - You can send text or voice notes to your custom Jarvis Telegram Bot on your phone.
   - The laptop processes the message, runs the planner, executes commands, and replies with a text or voice note directly in the chat.

### Scenario C: Cloud Database Migrations
If you do not want to run Postgres locally on your PC, you can swap the database connection string in `.env` to point to a free cloud Postgres provider (like **Supabase** or **Neon**) which comes with `pgvector` pre-configured.

---

## 13. Hybrid Infrastructure Integration (GCP + Param Rudra)

To maximize your performance and leverage your trial credits (₹94k GenAI Builder, ₹28k GCP Free Trial) alongside your **IIT Patna Param Rudra 2-Node GPU access**, the codebase will implement a **Provider Abstraction Layer**. This enables running the entire stack locally for development and shifting to this hybrid model via `.env` adjustments.

### A. Param Rudra Inference Integration
* **Inference Server**: Param Rudra nodes host high-performance open-source models (e.g. `Llama-3-70B-Instruct`) via **vLLM** or **Ollama** exposing an OpenAI-compatible endpoint.
* **Firewall Tunnel**: A python agent runner on the node opens a secure outbound WebSocket client to the GCP Cloud Run server, pulling and executing LLM generation tasks.
* **Environment Variables**:
  ```env
  LLM_PROVIDER=openai_compatible
  LLM_API_URL=http://<param-rudra-node-ip>:11434/v1
  LLM_MODEL=llama3:70b
  ```

### B. Vertex AI Search (GenAI App Builder - ₹94,550 Credit)
* **Storage Bucket**: You upload your personal spreadsheets, PDFs, notes, and records to a Google Cloud Storage (GCS) bucket.
* **Search Engine**: Vertex AI Search indexes this bucket using Google's layout and table OCR.
* **RAG Endpoint**: The `search_engine.py` service connects to the Google Cloud Discovery Engine client. When a user asks about personal documents, it retrieves document chunks from Vertex AI Search and injects them into the Planner's context.
* **Environment Variables**:
  ```env
  RAG_PROVIDER=vertex_ai
  GCP_PROJECT_ID=your-gcp-project-id
  VERTEX_SEARCH_DATASTORE_ID=your-datastore-id
  ```

### C. GCP Web & Database Hosting (₹28,325 Credit)
* **Web Serving**: The React frontend and FastAPI backend are built as container images and deployed to **GCP Cloud Run** (highly scalable, scales to zero when idle).
* **Database**: Hosted on **GCP Cloud SQL (PostgreSQL)** with pgvector pre-enabled.
* **Caching**: Session caches and embedding hashes are stored in **GCP Memorystore (Redis)**.
* **Environment Variables**:
  ```env
  DATABASE_URL=postgresql+asyncpg://jarvis_user:password@<gcp-cloud-sql-ip>:5432/jarvis_db
  REDIS_URL=redis://<gcp-memorystore-ip>:6379/0
  ```

---

## 14. Appendix: Architectural Evolution & Design Logs

This appendix archives the key architectural design iterations, peer discussions, and rationale behind structural choices established during the initial design phase of Jarvis:

### Iteration 1: The Monolithic Prototype
* **Design**: Proposed a central Python runner (`jarvis.py`) directly importing standard system scripts and reading/writing files via native system tools. Included dynamic python command code-generation (`custom_tools.py` self-writing tool) and local SQLite storage.
* **Critique**: God Object vulnerability. Hard to test, debug, and scale. Severe security vulnerability: raw LLM code generation combined with dynamic imports acts as a local security threat (`eval(llm_output)` flaw). Direct web scraping from client script risks IP rate-blocking and HTML formatting breaking.
* **Resolution**: Replaced with a system-centric, decoupled service-orchestrator pattern with strict boundaries.

### Iteration 2: Service Orchestration & Isolation Boundaries
* **Design**: Modularized folders (`core/`, `services/`, `db/`). Replaced dynamic importing with a static Allowlisted Tool Registry. Added a three-tier permission scheme and command sanitization to block shell injections. Shifted voice capabilities from local device compilation limits to modern browser-side Speech APIs.
* **Critique**: Plan sequential steps are too fragile and collapse under tool failures. Direct intent classifier vs planner routing fails to handle mixed intents. SQLite fails scaling requirements for persistent logs and semantic search. Lacked active execution states, caching, and source ranking trust filters.
* **Resolution**: Swapped SQLite for PostgreSQL with `pgvector` and added a local Redis cache. Implemented soft confidence-based intent routing, closed-loop inspect-adapt planning graphs, citation source validation, domain trust tiers, and automated folder back-ups with rollback options.



