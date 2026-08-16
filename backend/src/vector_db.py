import os
import time
import hashlib
import logging
from typing import List, Dict, Any
from dotenv import load_dotenv
from pydantic import BaseModel, Field
from langchain_text_splitters import MarkdownTextSplitter
import chromadb

# Import our algorithmic constants from config.py
from config import CHUNK_SIZE, CHUNK_OVERLAP, COLLECTION_NAME, MAX_AGE_DAYS, TOP_K_RESULTS, LOG_LEVEL

# ---------------------------------------------------------
# 1. Environment & Logging Initialization
# ---------------------------------------------------------
load_dotenv()

logging.basicConfig(
    level=getattr(logging, LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)
logger = logging.getLogger(__name__)

# Fallback path if env isn't loaded correctly (looks in parent directory of src)
CHROMA_DB_PATH = os.getenv("CHROMA_DB_PATH", "../chroma_db")

# ---------------------------------------------------------
# 2. Pydantic Data Validation Layer
# ---------------------------------------------------------
class ScrapedPage(BaseModel):
    """The unified data object protecting the pipeline boundary."""
    url: str
    domain: str
    content: str = Field(..., min_length=10)  # Rejects empty/broken scrapes instantly
    metadata: Dict[str, Any] = Field(default_factory=dict)

# ---------------------------------------------------------
# 3. The 7-Stage Pipeline Components
# ---------------------------------------------------------
class DatabaseManager:
    """Stage 1: Handles local disk storage connection and allocation."""
    def __init__(self, db_path: str = CHROMA_DB_PATH):
        logger.info(f"[Stage 1] Connecting to Chroma DB storage directory: {db_path}")
        self.client = chromadb.PersistentClient(path=db_path)
        
        # This automatically initializes the default embedding thread (all-MiniLM-L6-v2)
        self.collection = self.client.get_or_create_collection(
            name=COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"} # Optimizes math for semantic text similarity
        )
        logger.info("[Stage 1] Connection secure. Local SQLite engine active.")

class Chunker:
    """Stage 2: Markdown slicing engine."""
    def __init__(self, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP):
        self.splitter = MarkdownTextSplitter(chunk_size=size, chunk_overlap=overlap)
        
    def slice_content(self, text: str) -> List[str]:
        logger.info(f"[Stage 2] Slicing text payload into {CHUNK_SIZE}-character tokens...")
        return self.splitter.split_text(text)

class Hasher:
    """Stage 3: Unique cryptographic fingerprinter."""
    @staticmethod
    def generate_hash(url: str) -> str:
        return hashlib.md5(url.encode('utf-8')).hexdigest()

class Deduplicator:
    """Stage 4: Prevents stale factual duplicates."""
    def __init__(self, collection):
        self.collection = collection
        
    def safe_purge(self, url_hash: str):
        try:
            # Drop any historical vectors matching this specific URL fingerprint
            self.collection.delete(where={"url_hash": url_hash})
            logger.info(f"[Stage 4] Purged existing vector data for hash: {url_hash}")
        except Exception as e:
            logger.warning(f"[Stage 4] Purge bypass (normal if URL hasn't been cached yet): {e}")

class MetadataBuilder:
    """Stage 5: Context enrichment using dictionary updates."""
    @staticmethod
    def build(page: ScrapedPage, url_hash: str) -> Dict[str, Any]:
        logger.info("[Stage 5] Enforcing internal system tracking parameters...")
        
        # Build our core tracking metrics
        internal_meta = {
            "url": page.url,
            "domain": page.domain,
            "url_hash": url_hash,
            "created_at": time.time(),
            "source_type": "firecrawl_markdown"
        }
        
        # Defensive update: Merge internal metadata directly into existing page metadata
        # to ensure no incoming data points from Firecrawl are dropped.
        enriched_metadata = page.metadata.copy()
        enriched_metadata.update(internal_meta)
        return enriched_metadata

class Ingestor:
    """Stage 6: Batch data commit engine."""
    def __init__(self, collection):
        self.collection = collection
        
    def commit_batch(self, chunks: List[str], final_metadata: Dict[str, Any]):
        if not chunks:
            logger.warning("[Stage 6] Execution aborted: Received zero chunks for ingestion.")
            return
            
        # Generate structural vector space addresses (IDs must be unique)
        chunk_ids = [f"{final_metadata['url_hash']}_chunk_{i}" for i in range(len(chunks))]
        
        # Replicate the tracking payload metadata block for every single sub-chunk
        metadata_batch = [final_metadata for _ in chunks]
        
        logger.info(f"[Stage 6] Initializing optimized batch write for {len(chunks)} chunks...")
        self.collection.add(
            documents=chunks,
            metadatas=metadata_batch,
            ids=chunk_ids
        )
        logger.info("[Stage 6] Commit finalized on hard drive successfully.")

class Retriever:
    """Stage 7: Raw data fetch engine. Pure fetching, zero business decisions."""
    def __init__(self, collection):
        self.collection = collection
        
    def retrieve_context(self, query: str) -> Dict[str, Any]:
        logger.info(f"[Stage 7] Performing vector lookups for: '{query}' across all domains")
        
        # Calculate time cutoff using the constant from config.py
        cutoff = time.time() - (MAX_AGE_DAYS * 24 * 60 * 60)
        
        # Query the database applying only the freshness filter
        results = self.collection.query(
            query_texts=[query],
            n_results=TOP_K_RESULTS,
            where={"created_at": {"$gte": cutoff}}
        )
        
        # --- ADAPTER PATTERN ---
        # Safely extract Chroma's nested arrays and return a clean, DB-agnostic dictionary
        documents = results.get("documents", [[]])[0]
        distances = results.get("distances", [[]])[0]
        metadatas = results.get("metadatas", [[]])[0]
        
        return {
            "chunks": documents,
            "scores": distances,
            "metadata": metadatas
        }

# ---------------------------------------------------------
# 4. Monitored Conveyor Belt Pipeline Entrance
# ---------------------------------------------------------
def process_and_store_page(url: str, domain: str, markdown_content: str, incoming_metadata: Dict[str, Any] = None):
    """
    The master orchestrator entryway. Scrapers will import this function and pass
    their results directly into it to complete the workflow execution loop.
    """
    # 1. Pydantic Verification
    meta_payload = incoming_metadata if incoming_metadata is not None else {}
    try:
        page = ScrapedPage(url=url, domain=domain, content=markdown_content, metadata=meta_payload)
    except Exception as e:
        logger.error(f"[Pipeline Failure] Aborting. Scraped data failed structural validation constraints: {e}")
        return
        
    # 2. Stage Construction
    db = DatabaseManager()
    chunker = Chunker()
    deduplicator = Deduplicator(db.collection)
    ingestor = Ingestor(db.collection)
    
    # 3. Execution Run
    url_hash = Hasher.generate_hash(page.url)
    
    deduplicator.safe_purge(url_hash)
    chunks = chunker.slice_content(page.content)
    
    # --- GUARD CLAUSE ---
    if not chunks:
        logger.warning(f"[Pipeline Abort] Chunker returned 0 chunks for {url}. Page is likely broken/empty.")
        return
        
    final_metadata = MetadataBuilder.build(page, url_hash)
    
    ingestor.commit_batch(chunks, final_metadata)
    logger.info(f"[SUCCESS] {page.url} has been successfully embedded and stored in Chroma DB.")