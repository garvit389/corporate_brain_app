# Corporate Brain

A centralized corporate intelligence backend designed to research companies on demand, discover relevant web sources, scrape and process content into Markdown, store it in a local vector database, and retrieve cached intelligence via a cache-first RAG pipeline.

## Project Status

**Unfinished / Archived**

This repository is published as an unfinished personal engineering project. The data ingestion pipeline, vector database layer, and LangGraph orchestration loop are implemented, while the LLM synthesis engine (`llm_engine.py`) and HTTP API gateway (`main.py`) are **not implemented**. It is not production-ready and has not undergone comprehensive end-to-end testing.

## Project Boundary

Corporate Brain currently implements the research, ingestion, retrieval, and orchestration backend to varying degrees of verification. `prompts.py` exists but is only partially verified. The planned LLM synthesis (`llm_engine.py`) and HTTP delivery (`main.py`) interfaces are **not implemented**. There is no completed HTTP API or usable end-to-end corporate research service. The repository therefore represents a partially completed, archived backend rather than production-ready software.

## Problem Statement & Motivation

Automated company research workflows frequently repeat the same web searches and scrape the same pages across requests, wasting paid API credits (search and scraping) and adding unnecessary latency. Corporate Brain was designed to act as a shared local cache and retrieval layer: check a local vector store first with semantic similarity and freshness checks, and only trigger live web discovery and scraping when relevant, up-to-date context is missing.

## Key Design Goals

- **Cache-first execution:** Query a local Chroma DB vector store before spending Tavily or Firecrawl credits.
    
- **Cost control:** Cap search results per query (`max_results=5`), block low-value aggregator/social domains, limit crawl scope, and cap graph loop iterations (`pipeline_iterations >= 2`).
    
- **Deterministic ingestion & deduplication:** Normalize URLs, hash them with MD5, and purge older vectors for the same URL before re-ingesting updated content.
    
- **Separation of concerns:** Keep web scouting, scraping, vector storage, orchestration, prompt formatting, and future LLM/HTTP delivery in separate modules.
    
- **Fail-safe orchestration:** Track explicit `pipeline_status` strings across LangGraph nodes so upstream failures (database, search, scraping, ingestion) are distinguishable from genuine cache misses.
    

## Architecture Overview

Corporate Brain is structured into three layers:

1. **Layer 1 — Local Knowledge Base & Semantic Cache (`config.py`, `vector_db.py`)** Persists Markdown chunks in a local Chroma DB instance using cosine similarity (`hnsw:space: cosine`) and Chroma's default `all-MiniLM-L6-v2` embeddings. Handles chunking, MD5 URL hashing, deduplication, metadata enrichment, batch ingestion, and age-filtered retrieval.
    
2. **Layer 2 — Live Web Intelligence & Orchestration (`url_utils.py`, `query_processor.py`, `scout_bot.py`, `scraper_bot.py`, `graph.py`)** A LangGraph state machine (`corporate_brain`) that evaluates the local cache first. On a cache miss, it cleans the target URL, builds internal and external search queries, runs Tavily discovery, scrapes Markdown via Firecrawl (both targeted URL scraping and domain crawling), ingests results into Chroma DB, and loops back to re-evaluate.
    
3. **Layer 3 — Delivery Layer (`prompts.py` implemented; `llm_engine.py`, `main.py` unfinished)** `prompts.py` defines the grounding system prompt and XML-style context formatting payload (`format_context_payload()` was not inspected verbatim). The planned `llm_engine.py` (provider-independent LLM connector with Gemini as the initial target) and `main.py` (FastAPI gateway) have not been built yet.
    

### Architecture Diagram

The diagram below reflects the conditional routers and graph compilation in `graph.py` (`decide_after_evaluator`, `decide_after_query_builder`, `decide_after_scout`, `decide_after_scraper`, `decide_after_ingestor`, and `workflow.compile()`):

```mermaid
flowchart TD
    MainIn["main.py<br/>(Planned — Not Implemented)"] -.-> Req["Incoming Research Request<br/>(company_name, target_url, topic)"]

    subgraph Pipeline["LangGraph Pipeline (corporate_brain)"]
        Eval["EvaluatorNode<br/>(graph.py -> vector_db.py)"]

        Eval -->|"pipeline_status == evaluator_failed"| EndEvalFail["END (evaluator_failed)"]
        Eval -->|"Cache hit<br/>(score <= DISTANCE_THRESHOLD and has_data)"| EndCacheHit["END (Cache hit: return GraphState)"]
        Eval -->|"pipeline_iterations >= 2<br/>(retry cap; may be empty)"| EndMaxIter["END (Max iterations: return GraphState)"]
        Eval -->|"Data missing or stale"| QB["QueryBuilderNode<br/>(url_utils.py + query_processor.py)"]

        QB -->|"pipeline_status == query_builder_failed"| EndQBFail["END (query_builder_failed)"]
        QB -->|"Otherwise"| Scout["ScoutNode<br/>(scout_bot.py -> Tavily API)"]

        Scout -->|"pipeline_status == scout_failed"| EndScoutFail["END (scout_failed)"]
        Scout -->|"Otherwise"| Scrape["ScraperNode<br/>(scraper_bot.py -> Firecrawl API)"]

        Scrape -->|"pipeline_status in [scraping_failed, no_data_found]"| EndScrapeFail["END (scraping_failed / no_data_found)"]
        Scrape -->|"Otherwise"| Ingest["IngestorNode<br/>(vector_db.py -> Chroma DB;<br/>increments pipeline_iterations)"]

        Ingest -->|"pipeline_status == ingestor_failed"| EndIngestFail["END (ingestor_failed)"]
        Ingest -->|"pages_ingested == 0"| EndZeroIngest["END (Zero pages ingested)"]
        Ingest -->|"pages_ingested > 0"| Eval
    end

    Req --> Eval
    Pipeline -.->|"All terminal GraphState exits"| MainOut["main.py (Planned — Not Implemented)<br/>Raw JSON (Path A) or<br/>llm_engine.py (Planned) + prompts.py (Path B)"]
```

## Detailed Execution Workflow

When the compiled LangGraph state machine (`corporate_brain`) is invoked with an initial state containing `company_name`, `target_url`, and `topic`:

1. **Evaluation (`evaluator_node` / `decide_after_evaluator`)** Calls `retriever.retrieve_context(topic)` against Chroma DB. Filters returned chunks by `score <= DISTANCE_THRESHOLD` (default `0.3`).
    
    - If `pipeline_status == "evaluator_failed"`, routes immediately to `END`.
        
    - If `(score <= DISTANCE_THRESHOLD and has_data) or iterations >= 2`, routes to `END`.
        
    - Otherwise, routes to `QueryBuilderNode`.
        
2. **Query Building (`query_builder_node` / `decide_after_query_builder`)** Normalizes `target_url` with `clean_input_url()` and generates two Tavily queries via `build_search_queries()`:
    
    - Internal: `site:{target_domain} {topic}`
        
    - External: `{company_name} {topic} news OR press release`
        
    - If `pipeline_status == "query_builder_failed"`, routes to `END`; otherwise routes to `ScoutNode`.
        
3. **Scouting (`scout_node` / `decide_after_scout`)** Calls `run_scout()` using Tavily (`search_depth="advanced"`, `max_results=5`) with exponential backoff and a hardcoded `SPAM_BLOCKLIST` (e.g., `facebook.com`, `linkedin.com`, `reddit.com`, `crunchbase.com`, `bloomberg.com`, `medium.com`). Returns cleaned, deduplicated URLs.
    
    - If `pipeline_status == "scout_failed"`, routes to `END`; otherwise routes to `ScraperNode`.
        
4. **Scraping (`scraper_node` / `decide_after_scraper`)** Executes **sequentially** (despite the docstring mentioning "simultaneously"), accumulating all results into a single `extracted` list with `extracted.extend(...)`:
    
    1. If `scout_urls` is non-empty, calls `run_firecrawl_sniper(urls)` and extends `extracted`. Exceptions are logged and set `api_error_occurred = True`.
        
    2. Always calls `run_firecrawl_crawler(domain)` (regardless of whether `sniper` succeeded or returned data) and extends `extracted`. Exceptions are logged and set `api_error_occurred = True`.
        
    3. **Status determination & routing:**
        
        - `len(extracted) > 0` -> `pipeline_status = "success"` -> routes to `IngestorNode`.
            
        - `len(extracted) == 0` and `api_error_occurred == True` -> `pipeline_status = "scraping_failed"` -> routes to `END`.
            
        - `len(extracted) == 0` and `api_error_occurred == False` -> `pipeline_status = "no_data_found"` -> routes to `END`.
            
    
    - _Verification note:_ `scraper_bot.py` source code itself was not inspected verbatim in this session, so internal Firecrawl options, page limits, and per-URL error handling inside `run_firecrawl_sniper()` and `run_firecrawl_crawler()` remain unverified.
        
5. **Ingestion (`ingestor_node` / `decide_after_ingestor`)** Iterates over `extracted_data` and calls `process_and_store_page(url=page["url"], domain=state["target_domain"], markdown_content=page["content"], incoming_metadata=page.get("metadata", {}))`.
    
    - Increments `pages_saved_proxy` per processed page and returns `pages_ingested: pages_saved_proxy` and `pipeline_iterations: current_iterations + 1`.
        
    - If an exception is raised, sets `pipeline_status = "ingestor_failed"` and routes to `END`.
        
    - If `pages_ingested == 0`, routes to `END` to prevent an infinite loop.
        
    - Otherwise, loops back to `EvaluatorNode`.
        

## Script-by-Script Breakdown

|   |   |   |   |
|---|---|---|---|
|**File**|**Status**|**Responsibilities**|**Connects To**|
|`config.py`|Implemented|Centralizes non-secret constants (`CHUNK_SIZE = 1000`, `CHUNK_OVERLAP = 100`, `COLLECTION_NAME = "company_knowledge"`, `MAX_AGE_DAYS = 50`, `TOP_K_RESULTS = 5`, `DISTANCE_THRESHOLD = 0.3`, `LOG_LEVEL = "INFO"`).|Imported by `vector_db.py`, `graph.py`.|
|`url_utils.py`|Implemented|URL normalization helpers: `clean_input_url()` (extracts clean root domain) and `clean_returned_url()` (strips query params, anchors, trailing slashes, `www.`).|`graph.py`, `scout_bot.py`.|
|`query_processor.py`|Implemented|`build_search_queries(company_name, target_domain, topic)` builds sanitized `internal_query` and `external_query` strings with blank-input protection.|Called by `query_builder_node` in `graph.py`.|
|`scout_bot.py`|Implemented|Executes Tavily searches via `execute_search_with_retry()` (lazy `TavilyClient` init, `max_retries=3`, exponential backoff, `max_results=5`) and applies `SPAM_BLOCKLIST`.|Imports `clean_returned_url` from `url_utils.py`; called by `scout_node` in `graph.py`.|
|`scraper_bot.py`|Implemented|Wraps `FirecrawlApp` for targeted URL scraping (`run_firecrawl_sniper`) and domain crawling (`run_firecrawl_crawler`).|Called by `scraper_node` in `graph.py`.|
|`vector_db.py`|Implemented|Defines `ScrapedPage` (Pydantic validator), `DatabaseManager` (Chroma `PersistentClient`), `Chunker` (`MarkdownTextSplitter`), `Hasher` (MD5), `Deduplicator` (`safe_purge`), `MetadataBuilder`, `Ingestor`, `Retriever` (freshness-only `$gte` filter), and `process_and_store_page()`.|Imports from `config.py`; used by `graph.py`.|
|`graph.py`|Implemented|Defines LangGraph nodes, conditional routers, and compiles `corporate_brain`.|Imports `config`, `url_utils`, `query_processor`, `scout_bot`, `scraper_bot`, `vector_db`.|
|`prompts.py`|Implemented|Defines `CORPORATE_LIBRARIAN_SYSTEM_PROMPT` (anti-hallucination verbatim fallback, citation rules) and `format_context_payload()` (XML-style `<retrieved_context>` formatting and source mapping).|Intended for `llm_engine.py`.|
|`llm_engine.py`|**Unfinished / Not Implemented**|Planned LLM synthesis connector (provider-independent orchestration, typed exceptions, fail-closed citation validation; initial adapter target: Gemini via `google-genai`).|Planned to import `prompts.py` and `config.py`.|
|`main.py`|**Unfinished / Not Implemented**|Planned FastAPI gateway to expose `corporate_brain` and `llm_engine.py` over HTTP.|Planned entry point.|

## Technology Stack & Dependencies

Exact pinned versions are maintained in `requirements.txt`. The table below summarizes the major dependencies confirmed in `requirements.txt`, distinguishing libraries used by implemented modules from those installed for planned components.

|   |   |   |
|---|---|---|
|**Package**|**Usage Status**|**Role**|
|`chromadb`|Implemented backend|Local persistent vector database (`PersistentClient`) and cosine similarity search.|
|`langgraph`|Implemented backend|Stateful orchestration framework for the `corporate_brain` research loop.|
|`tavily-python`|Implemented backend|Web discovery and search API client used by `scout_bot.py`.|
|`firecrawl-py`|Implemented backend|Web scraping and site crawling (`FirecrawlApp`) returning Markdown content.|
|`pydantic`|Implemented backend|Data validation for `ScrapedPage` in `vector_db.py`.|
|`langchain-text-splitters`|Implemented backend|Markdown chunking (`MarkdownTextSplitter`) in `vector_db.py`.|
|`python-dotenv`|Implemented backend|Loads environment variables from `.env`.|
|`fastapi`|Planned (installed, not yet used)|Planned HTTP API gateway (`main.py`).|
|`uvicorn`|Planned (installed, not yet used)|Planned ASGI server for `main.py`.|
|`google-genai`, `google-auth`|Planned (installed, not yet used)|Planned initial LLM provider adapter (`llm_engine.py`).|
|`tenacity`|Installed, not yet used|Installed retry utility (not imported by `scout_bot.py`, which uses a manual retry loop).|

## Configuration & Environment Variables

Non-secret behavioral constants live in `config.py` (such as chunk size, overlap, collection name, freshness window, top-K results, and distance threshold). Secrets and local paths belong in `.env`.

### `.env.example`

```
# Web Discovery & Scraping
TAVILY_API_KEY=your_tavily_api_key_here
FIRECRAWL_API_KEY=your_firecrawl_api_key_here

# Local Vector Database Storage
CHROMA_DB_PATH=../chroma_db

# Planned LLM Engine (not yet implemented)
GEMINI_API_KEY=your_gemini_api_key_here
```

## Installation & Setup

1. **Clone the repository:**
    

```
git clone <repository-url>
cd <repository-directory>
```

2. **Create and activate a virtual environment:**
    

```
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate
```

3. **Install dependencies:**
    

```
pip install -r requirements.txt
```

4. **Configure environment variables:** Create a `.env` file based on `.env.example` and add your `TAVILY_API_KEY`, `FIRECRAWL_API_KEY`, and `CHROMA_DB_PATH`.
    

> **Note:** Because `main.py` and `llm_engine.py` are not implemented, there is currently no HTTP server to start with `uvicorn`. Individual modules or the compiled LangGraph object (`corporate_brain` in `graph.py`) must be invoked directly from Python.

## Current Implementation Status

- **Implemented:**
    
    - Central configuration (`config.py`)
        
    - URL cleaning utilities (`url_utils.py`)
        
    - Internal/external query builder (`query_processor.py`)
        
    - Tavily scout module (`scout_bot.py`)
        
    - Firecrawl sniper + crawler module (`scraper_bot.py`)
        
    - Chroma DB ingestion and retrieval pipeline (`vector_db.py`)
        
    - LangGraph state machine (`graph.py`)
        
    - System prompt and context payload formatter (`prompts.py`)
        
- **Unfinished / Not Implemented:**
    
    - `llm_engine.py` (LLM synthesis, provider adapter, retry/deadline control, fail-closed citation validation)
        
    - `main.py` (FastAPI HTTP gateway, request/response schemas, health check, error mapping)
        

> **Note:** Some module internals (`config.py`, `url_utils.py`, `scraper_bot.py`, and `prompts.py`'s `format_context_payload()`) were not inspected verbatim during documentation generation and rely on earlier project summaries.

## Known Limitations & Issues Requiring Verification

- **Missing domain filter during retrieval (verified in `vector_db.py`):** `Retriever.retrieve_context(self, query: str)` filters strictly by `where={"created_at": {"$gte": cutoff}}` and does not accept or filter by `domain`. In a multi-company database, this can cause cross-company chunk leakage (returning Company A's cached pages for Company B's query).
    
- **Metadata `source_type` hardcoded (verified in `vector_db.py`):** `MetadataBuilder.build()` always merges `"source_type": "firecrawl_markdown"` into `enriched_metadata`, overwriting any incoming `source_type` tag from the scraper.
    
- **Spec vs. code divergence:** Older architecture documents describe a 3-tier similarity router (`>75%`, `30–75%`, `<30%`) and a 30-day freshness limit. The implemented system uses a binary distance check (`DISTANCE_THRESHOLD = 0.3`), a 50-day freshness window (`MAX_AGE_DAYS = 50`), and a fixed loop limit (`pipeline_iterations >= 2`).
    
- **Ambiguous `pipeline_status` on empty cache exit (verified in `decide_after_evaluator`):** Hitting `iterations >= 2` with empty `retrieved_chunks` routes to `END` while `pipeline_status` remains `"success"`. Downstream callers must check both `pipeline_status` and `retrieved_chunks` rather than assuming `[]` always means "no data exists."
    

## Testing Status

- No automated test suite or CI pipeline was identified during repository inspection.
    
- No end-to-end tests, unit test results, or performance benchmarks are claimed or verified.
    

## Future Development Roadmap

If development resumes, the planned sequence is:

1. **Fix retrieval & ingestion issues:** Pass `target_domain` into `Retriever.retrieve_context()`, reuse a single `DatabaseManager` connection during batch ingestion, and preserve per-page `source_type` metadata.
    
2. **Prepare `config.py` and `prompts.py`:** Add non-secret `LLM_*` constants to `config.py` and extract a shared `INSUFFICIENT_DATA_RESPONSE` constant in `prompts.py`.
    
3. **Implement `llm_engine.py`:** Build a provider-independent orchestration layer with lazy client initialization, single-owner retry/deadline handling, typed exceptions, and deterministic fail-closed citation validation (initial adapter: `google-genai`).
    
4. **Implement `main.py`:** Expose synchronous FastAPI endpoints for raw intelligence retrieval and cited LLM synthesis, plus a `/health` route.
    
5. **Add automated tests:** Write unit tests for URL normalization, domain-filtered retrieval, graph failure routing, and citation validation.
    

## Acknowledgements

Built using [LangGraph](https://github.com/langchain-ai/langgraph "null"), [Chroma](https://github.com/chroma-core/chroma "null"), [Tavily](https://tavily.com/ "null"), [Firecrawl](https://www.firecrawl.dev/ "null"), and [Pydantic](https://github.com/pydantic/pydantic "null").