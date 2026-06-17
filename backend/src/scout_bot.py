import time
from urllib.parse import urlparse
from dotenv import load_dotenv
from tavily import TavilyClient

# 1. Secure API Key Loading
load_dotenv()
tavily_client = TavilyClient()

def run_master_scout(company_name, target_url, target_role, topic):
    # Bot A: The Master Internet Scout.
    print(f"[*] Activating Master Scout for: {company_name} ({target_role})")
    
    # --- FIX 1: URL Validation (Strip whitespace, preserve path casing) ---
    target_url = target_url.strip()
    
    # Use .lower() just for the check in case they typed "HTTP://", but don't overwrite target_url
    if not target_url.lower().startswith(("http://", "https://")):
        target_url = "https://" + target_url
        
    # Safely extract and lowercase ONLY the domain name for the database
    target_domain = urlparse(target_url).netloc.lower()
    
    if target_domain.startswith("www."):
        target_domain = target_domain[4:]
    
    spam_blocklist = [
        "reddit.com", "quora.com", "medium.com", "wikipedia.org", 
        "twitter.com", "facebook.com", "linkedin.com"
    ]
    
    # --- FIX 3: Reverted Internal Query ---
    # We removed the hardcoded "engineering" keywords so this bot can hunt for ANY department (Sales, HR, Marketing, etc.)
    query_internal = f"site:{target_domain} {target_role} {topic}"
    print(f"[*] Executing internal domain search: '{query_internal}'")
    
    # External search keeps the target_role to find news about specific executives/departments
    query_external = (
        f"Latest news, technical challenges, or strategic initiatives regarding "
        f"the {target_role} at {company_name} specifically related to {topic} news OR press release"
    )
    print(f"[*] Executing external news search: '{query_external}'")
    
    # --- FIX 5 & 6: Rate-Limit Resilience & Slot Preservation ---
    # We added 'exclude_list' as a parameter so we can feed different blocklists to each query
    def execute_search_with_retry(query_string, exclude_list):
        for attempt in range(2):
            try:
                return tavily_client.search(
                    query=query_string, 
                    search_depth="advanced",
                    max_results=5,
                    exclude_domains=exclude_list
                )
            except Exception as e:
                print(f"[!] Warning: Attempt {attempt + 1} failed for '{query_string}' - {e}")
                if attempt == 1:
                    return {} # Give up after 2 tries
                time.sleep(2) # Pause for 2 seconds before retrying

    # Internal Search: Only block spam
    response_internal = execute_search_with_retry(query_internal, spam_blocklist)
    
    # External Search: Block spam AND the target company's own domain to save max_result slots
    external_blocklist = spam_blocklist + [target_domain]
    response_external = execute_search_with_retry(query_external, external_blocklist)
        
    target_urls = set() 
    
    # --- FINAL FIXES: Elite Deduplication Defenses ---
    # We must strip tracking (?), anchors (#), trailing slashes (/), AND normalize www.
    def clean_returned_url(raw_url):
        # Chaining splits to aggressively strip junk
        cleaned = raw_url.split("?")[0].split("#")[0].rstrip("/")
        
        # Safely normalize away "www." using urlparse to avoid blunt string replacement bugs
        parsed = urlparse(cleaned)
        if parsed.netloc.startswith("www."):
            # We surgically target ONLY the domain name (netloc) and leave the rest of the URL untouched
            cleaned = parsed._replace(netloc=parsed.netloc[4:]).geturl()
            
        return cleaned

    for result in response_internal.get("results", []):
        target_urls.add(clean_returned_url(result["url"]))
        
    for result in response_external.get("results", []):
        target_urls.add(clean_returned_url(result["url"]))
        
    clean_url_list = list(target_urls)
    print(f"[+] Scout complete. Found {len(clean_url_list)} highly targeted, unique links.")
    
    # --- FIX 4: Return Metadata Dictionary ---
    return {
        "domain": target_domain,
        "urls": clean_url_list,
        "internal_count": len(response_internal.get("results", [])),
        "external_count": len(response_external.get("results", []))
    }