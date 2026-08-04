import os
import time
import logging
from dotenv import load_dotenv
from tavily import TavilyClient
from url_utils import clean_returned_url

# Standardized blocklist to prevent scraping generic aggregators or social media
SPAM_BLOCKLIST = [
    "facebook.com",
    "twitter.com",
    "linkedin.com",
    "instagram.com",
    "youtube.com",
    "tiktok.com",
    "reddit.com",
    "pinterest.com",
    "crunchbase.com",
    "bloomberg.com",
    "zoominfo.com",
    "glassdoor.com",
    "medium.com"
]

def execute_search_with_retry(query: str, exclude_domains: list = None, include_domains: list = None, max_retries: int = 3) -> list:
    """
    Executes a search against the Tavily API with exponential backoff for rate limits.
    Initializes the client inside the function to prevent import-time crashes.
    """
    # Safety net: Ensure environment variables are loaded before checking for the API key
    load_dotenv()
    
    # Initialize client locally so it doesn't crash on import if the key isn't loaded yet
    tavily_client = TavilyClient(api_key=os.getenv("TAVILY_API_KEY"))

    for attempt in range(max_retries):
        try:
            # Build search parameters dynamically
            search_params = {
                "query": query,
                "search_depth": "advanced", # Deep crawling
                "max_results": 5            # Hardcoded cost-control cap to save Firecrawl credits
            }
            if exclude_domains:
                search_params["exclude_domains"] = exclude_domains
            if include_domains:
                search_params["include_domains"] = include_domains

            # Execute the API call
            response = tavily_client.search(**search_params)
            
            # Extract and return the raw URLs safely
            return [result.get("url") for result in response.get("results", []) if result.get("url")]

        except Exception as e:
            logging.warning(f"Tavily search failed (Attempt {attempt + 1}/{max_retries}): {e}")
            if attempt < max_retries - 1:
                time.sleep(2 ** attempt)  # Exponential backoff (1s, 2s, 4s...)
            else:
                logging.error(f"Tavily search completely failed for query: '{query}'")
                return []

def run_scout(target_domain: str, internal_query: str, external_query: str) -> dict:
    """
    The master execution function. Runs targeted internal and external searches, 
    cleans the results, and returns the strict dictionary payload.
    """
    logging.info(f"Starting Scout Bot for domain: {target_domain}")

    # 1. Build the external blocklist (Spam list + the company's own domain)
    external_blocklist = SPAM_BLOCKLIST + [target_domain]

    # 2. Execute Internal Search (Restricted ONLY to the target domain)
    logging.info("Executing Internal Search...")
    internal_raw_urls = execute_search_with_retry(
        query=internal_query,
        include_domains=[target_domain]
    )

    # 3. Execute External Search (Searching the web, explicitly blocking the target domain)
    logging.info("Executing External Search...")
    external_raw_urls = execute_search_with_retry(
        query=external_query,
        exclude_domains=external_blocklist
    )

    # 4. Logging raw results
    logging.info(f"Raw URLs retrieved - Internal: {len(internal_raw_urls)} | External: {len(external_raw_urls)}")

    # 5. Clean and Deduplicate URLs
    clean_url_set = set()
    all_raw_urls = internal_raw_urls + external_raw_urls

    for raw_url in all_raw_urls:
        # Pass each URL through our centralized utility cleaner
        cleaned = clean_returned_url(raw_url)
        if cleaned:
            clean_url_set.add(cleaned)

    clean_url_list = list(clean_url_set)
    logging.info(f"Final deduplicated URL count: {len(clean_url_list)}")

    # 6. Return the strict API contract payload (no dead weight)
    return {
        "domain": target_domain,
        "urls": clean_url_list
    }