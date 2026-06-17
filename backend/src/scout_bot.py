import os
from urllib.parse import urlparse
from dotenv import load_dotenv
from tavily import TavilyClient

# 1. Secure API Key Loading (No hardcoded secrets)
load_dotenv()
tavily_client = TavilyClient()

def run_master_scout(company_name, target_url, target_role, topic):
    # Bot A: The Master Internet Scout.
    # Takes a messy URL, sanitizes it, and runs a dual-radar search 
    # (Internal site sweep + External news sweep) while blocking spam.
    print(f"[*] Activating Master Scout for: {company_name} ({target_role})")
    
    # 2. Elite Data Sanitization
    # Defensively handle and sanitize the URL string input
    if not target_url.startswith(("http://", "https://")):
        target_url = "https://" + target_url
        
    # Extract the clean domain (e.g., 'anthropic.com' from 'https://anthropic.com/about')
    target_domain = urlparse(target_url).netloc
    
    # 3. Native Spam Blocking
    spam_blocklist = [
        "reddit.com", 
        "quora.com", 
        "medium.com", 
        "wikipedia.org", 
        "twitter.com",
        "facebook.com",
        "linkedin.com"
    ]
    
    # 4. The Dual-Radar Queries
    # QUERY 1: Internal Target Lock (Hunts inside the official site for role/topic specific pages)
    query_internal = f"site:{target_domain} {target_role} {topic}"
    print(f"[*] Executing internal domain search: '{query_internal}'")
    
    # QUERY 2: External Broad Search (Uses your context-rich prompt for B2B recon)
    query_external = (
        f"Latest news, technical challenges, or strategic initiatives regarding "
        f"the {target_role} at {company_name} specifically related to {topic} news OR press release"
    )
    print(f"[*] Executing external news search: '{query_external}'")
    
    # 5. Fire Advanced Searches (With Crash Immunity)
    # We use a try-except block just in case your internet drops or Tavily servers are down
    try:
        response_internal = tavily_client.search(
            query=query_internal, 
            search_depth="advanced",
            max_results=5,
            exclude_domains=spam_blocklist
        )
    except Exception as e:
        print(f"[!] Warning: Internal search failed - {e}")
        response_internal = {}

    try:
        response_external = tavily_client.search(
            query=query_external, 
            search_depth="advanced",
            max_results=5,
            exclude_domains=spam_blocklist
        )
    except Exception as e:
        print(f"[!] Warning: External search failed - {e}")
        response_external = {}
        
    # 6. Automatic Deduplication Engine
    # Using a set() physically prevents duplicate URLs from being stored
    target_urls = set() 
    
    # Safely extract URLs using .get() to prevent fatal KeyErrors if 'results' is missing
    for result in response_internal.get("results", []):
        target_urls.add(result["url"])
        
    for result in response_external.get("results", []):
        target_urls.add(result["url"])
        
    # Convert the unique set back to a standard list for Firecrawl
    clean_url_list = list(target_urls)
    
    print(f"[+] Scout complete. Found {len(clean_url_list)} highly targeted, unique links.")
    
    # Return both the sanitized domain (useful for your Chroma $gte filter later) and the URLs
    return target_domain, clean_url_list

# 7. Safe Test Execution Block
if __name__ == "__main__":
    # We intentionally pass a messy URL string to test the sanitization engine
    test_company = "Anthropic"
    test_messy_url = "anthropic.com/research/claude" 
    test_role = "VP of Engineering"
    test_topic = "Claude 3.5 Sonnet context window and pricing"
    
    clean_domain, found_links = run_master_scout(test_company, test_messy_url, test_role, test_topic)
    
    print(f"\n--- Sanitized Domain Extracted: {clean_domain} ---")
    print("--- Target URL Payload for Firecrawl (Bot B) ---")
    for link in found_links:
        print(link)