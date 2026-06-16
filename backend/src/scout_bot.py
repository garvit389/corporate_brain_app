from tavily import TavilyClient
from urllib.parse import urlparse

def get_targeted_recon_urls(target_url, target_role, offering):
    """
    Bot 2: Uses Tavily to perform a global deep search using the 3 frontend inputs.
    Returns a clean list of specific URLs targeting external news and press.
    """
    print(f"[*] Initializing targeted recon for {target_role} at {target_url}...")
    
    # Initialize the Tavily client
    tavily = TavilyClient(api_key="YOUR_TAVILY_API_KEY")
    
    # 1. Defensively handle and sanitize the URL string input
    if not target_url.startswith(("http://", "https://")):
        target_url = "https://" + target_url
    
    # Extract the clean domain (e.g., 'acme-analytics.com')
    target_domain = urlparse(target_url).netloc
    
    # 2. Build the context-rich prompt string using your variables
    query = (
        f"Latest news, technical challenges, or strategic initiatives regarding "
        f"the {target_role} at {target_domain} specifically related to {offering}."
    )
    
    # 3. Define the domain blocklist to keep spam and forum junk out
    spam_blocklist = [
        "reddit.com", 
        "quora.com", 
        "medium.com", 
        "wikipedia.org", 
        "twitter.com"
    ]
    
    print(f"[*] Executing Search: '{query}'")
    
    # 4. Fire the advanced search API call
    search_results = tavily.search(
        query=query,
        max_results=10,            # Get a healthy list of sources
        search_depth="advanced",   # Use deeper AI-guided search routing (2 credits)
        topic="general",           # Scans developer blogs, whitepapers, and news
        exclude_domains=spam_blocklist
    )
    
    # 5. Loop through the JSON response object to isolate only the raw URLs
    discovered_urls = [result['url'] for result in search_results['results']]
    
    print(f"[+] Found {len(discovered_urls)} highly targeted links.")
    
    # Return both the clean target domain string and the found links for Bot 1 to consume
    return target_domain, discovered_urls