import logging
from typing import List, Dict, Any, TypedDict
from langgraph.graph import StateGraph, END

# --- Import Your Custom Microservices ---
from url_utils import clean_input_url
from query_processor import build_search_queries
from scout_bot import run_scout
from scraper_bot import run_firecrawl_sniper, run_firecrawl_crawler
from vector_db import DatabaseManager, Retriever, process_and_store_page
from config import DISTANCE_THRESHOLD

# --- Initialize Global Database Components ---
db = DatabaseManager()
retriever = Retriever(db.collection)

logger = logging.getLogger(__name__)

# ==========================================
# 1. THE GRAPH STATE (The Global Clipboard)
# ==========================================
class GraphState(TypedDict):
    # Core Inputs
    company_name: str
    target_url: str
    topic: str
    
    # Safety & Execution Trackers
    pipeline_iterations: int
    pipeline_status: str     # "success", "evaluator_failed", "scout_failed", "scraping_failed", "no_data_found", etc.
    pages_ingested: int
    
    # Processed Routing Variables
    target_domain: str
    internal_query: str
    external_query: str
    
    # Data Payloads
    scout_urls: List[str]
    extracted_data: List[Dict[str, Any]]
    
    # Final Outputs
    match_score: float
    retrieved_chunks: List[Dict[str, Any]]


# ==========================================
# 2. THE NODE WRAPPERS (The Assembly Line)
# ==========================================

def evaluator_node(state: GraphState) -> Dict[str, Any]:
    """Queries Chroma DB and enforces a strict semantic filter on every chunk."""
    logger.info("--- [NODE] EVALUATOR: Checking local Knowledge Base ---")
    topic = state.get("topic", "")
    
    try:
        results = retriever.retrieve_context(topic)
        
        raw_chunks = results.get("chunks", [])
        raw_scores = results.get("scores", [])
        raw_metadata = results.get("metadata", [])
        
        surviving_chunks = []
        best_score = 1.0
        
        for chunk, score, meta in zip(raw_chunks, raw_scores, raw_metadata):
            if score <= DISTANCE_THRESHOLD:
                surviving_chunks.append({
                    "text": chunk,
                    "score": score,
                    "metadata": meta
                })
                if score < best_score:
                    best_score = score
                    
        if not surviving_chunks:
            logger.info("    -> Cache Miss / Filtered Out: No relevant data survived.")
            return {
                "match_score": 1.0, 
                "retrieved_chunks": [], 
                "pipeline_status": "success"
            }
            
        logger.info(f"    -> Cache Hit: {len(surviving_chunks)} chunks survived filter. Best score: {best_score:.2f}")
        return {
            "match_score": best_score, 
            "retrieved_chunks": surviving_chunks,
            "pipeline_status": "success"
        }
        
    except Exception as e:
        logger.error(f"    -> [!] Evaluator execution failed: {e}")
        return {"match_score": 1.0, "retrieved_chunks": [], "pipeline_status": "evaluator_failed"}

def query_builder_node(state: GraphState) -> Dict[str, Any]:
    """Cleans URLs and generates perfect strings for the Tavily radar."""
    logger.info("--- [NODE] QUERY BUILDER: Processing search parameters ---")
    try:
        clean_domain = clean_input_url(state["target_url"])
        int_query, ext_query = build_search_queries(
            company_name=state["company_name"], 
            target_domain=clean_domain, 
            topic=state["topic"]
        )
        return {
            "target_domain": clean_domain,
            "internal_query": int_query,
            "external_query": ext_query,
            "pipeline_status": "success"
        }
    except Exception as e:
        logger.error(f"    -> [!] Query Builder execution failed: {e}")
        return {"pipeline_status": "query_builder_failed"}

def scout_node(state: GraphState) -> Dict[str, Any]:
    """Deploys Tavily to find target URLs."""
    logger.info("--- [NODE] SCOUT: Firing dual-radar search ---")
    try:
        scout_results = run_scout(
            target_domain=state.get("target_domain", ""),
            internal_query=state.get("internal_query", ""),
            external_query=state.get("external_query", "")
        )
        urls = scout_results.get("urls", [])
        return {"scout_urls": urls, "pipeline_status": "success"}
    except Exception as e:
        logger.error(f"    -> [!] Scout execution failed: {e}")
        return {"scout_urls": [], "pipeline_status": "scout_failed"}

def scraper_node(state: GraphState) -> Dict[str, Any]:
    """Deploys Firecrawl (Sniper and Crawler simultaneously with precise status tracking)."""
    logger.info("--- [NODE] SCRAPER: Extracting markdown from web ---")
    urls = state.get("scout_urls", [])
    domain = state.get("target_domain", "")
    extracted = []
    
    # Flag to differentiate between an empty page vs an actual crashed API
    api_error_occurred = False
    
    if urls:
        try:
            sniper_data = run_firecrawl_sniper(urls)
            extracted.extend(sniper_data)
        except Exception as e:
            logger.error(f"    -> [!] Sniper execution failed: {e}")
            api_error_occurred = True
            
    try:
        crawler_data = run_firecrawl_crawler(domain)
        extracted.extend(crawler_data)
    except Exception as e:
        logger.error(f"    -> [!] Crawler execution failed: {e}")
        api_error_occurred = True
        
    # --- EVALUATE EXACT FAILURE STATE ---
    if len(extracted) > 0:
        status = "success"
    elif api_error_occurred:
        status = "scraping_failed"
        logger.warning("    -> [!] API Crash: Scraping failed due to system/network error.")
    else:
        status = "no_data_found"
        logger.warning("    -> [!] No data extracted: APIs succeeded but returned blank pages/stubs.")
        
    return {"extracted_data": extracted, "pipeline_status": status}

def ingestor_node(state: GraphState) -> Dict[str, Any]:
    """Feeds extracted markdown into the Chroma DB pipeline."""
    logger.info("--- [NODE] INGESTOR: Embedding data into Vector DB ---")
    extracted_data = state.get("extracted_data", [])
    pages_saved_proxy = 0
    status = "success"
    
    try:
        for page in extracted_data:
            process_and_store_page(
                url=page["url"],
                domain=state["target_domain"],
                markdown_content=page["content"],
                incoming_metadata=page.get("metadata", {})
            )
            pages_saved_proxy += 1
    except Exception as e:
        logger.error(f"    -> [!] Ingestor execution failed: {e}")
        status = "ingestor_failed"
        
    current_iterations = state.get("pipeline_iterations", 0)
    return {
        "pipeline_iterations": current_iterations + 1,
        "pages_ingested": pages_saved_proxy,
        "pipeline_status": status
    }


# ==========================================
# 3. ROUTING LOGIC (The Traffic Cops)
# ==========================================

def decide_after_evaluator(state: GraphState) -> str:
    if state.get("pipeline_status") == "evaluator_failed":
        logger.warning("[ROUTER] Evaluator aborted (evaluator_failed). Routing to END.")
        return END
        
    score = state.get("match_score", 1.0)
    has_data = len(state.get("retrieved_chunks", [])) > 0
    iterations = state.get("pipeline_iterations", 0)
    
    # Success/Bypass Rule
    if (score <= DISTANCE_THRESHOLD and has_data) or iterations >= 2:
        logger.info("[ROUTER] Data is sufficient or scrape limit reached. Routing to END.")
        return END
        
    logger.info("[ROUTER] Data is missing or stale. Routing to QueryBuilderNode.")
    return "QueryBuilderNode"

def decide_after_query_builder(state: GraphState) -> str:
    if state.get("pipeline_status") == "query_builder_failed":
        logger.warning("[ROUTER] Query Builder aborted. Routing to END.")
        return END
    logger.info("[ROUTER] Query Builder successful. Routing to ScoutNode.")
    return "ScoutNode"

def decide_after_scout(state: GraphState) -> str:
    if state.get("pipeline_status") == "scout_failed":
        logger.warning("[ROUTER] Scout aborted. Routing to END.")
        return END
    logger.info("[ROUTER] Scout successful. Routing to ScraperNode.")
    return "ScraperNode"

def decide_after_scraper(state: GraphState) -> str:
    status = state.get("pipeline_status", "success")
    
    # Both failure modes properly route to END and preserve accurate logging
    if status in ["scraping_failed", "no_data_found"]:
        logger.warning(f"[ROUTER] Scraping aborted ({status}). Routing to END.")
        return END
        
    logger.info("[ROUTER] Scrape successful. Routing to IngestorNode.")
    return "IngestorNode"

def decide_after_ingestor(state: GraphState) -> str:
    if state.get("pipeline_status") == "ingestor_failed":
        logger.warning("[ROUTER] Ingestion aborted. Routing to END.")
        return END
        
    if state.get("pages_ingested", 0) == 0:
        logger.warning("[ROUTER] Zero pages ingested. Preventing infinite loop. Routing to END.")
        return END
        
    logger.info("[ROUTER] Ingestion complete. Looping back to EvaluatorNode.")
    return "EvaluatorNode"


# ==========================================
# 4. COMPILING THE GRAPH
# ==========================================

workflow = StateGraph(GraphState)

workflow.add_node("EvaluatorNode", evaluator_node)
workflow.add_node("QueryBuilderNode", query_builder_node)
workflow.add_node("ScoutNode", scout_node)
workflow.add_node("ScraperNode", scraper_node)
workflow.add_node("IngestorNode", ingestor_node)

workflow.set_entry_point("EvaluatorNode")

workflow.add_conditional_edges("EvaluatorNode", decide_after_evaluator)
workflow.add_conditional_edges("QueryBuilderNode", decide_after_query_builder)
workflow.add_conditional_edges("ScoutNode", decide_after_scout)
workflow.add_conditional_edges("ScraperNode", decide_after_scraper)
workflow.add_conditional_edges("IngestorNode", decide_after_ingestor)

corporate_brain = workflow.compile()