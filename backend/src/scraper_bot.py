from firecrawl import FirecrawlApp
from urllib.parse import urlparse

def intelligent_data_extractor(target_domain, discovered_urls, exclude_paths=None):
    """
    Bot 1: Takes the domain and discovered links to route scraping operations.
    Uses 'crawl' for the root domain and 'scrape_url' for deep external links.
    Returns a list of raw Markdown strings ready for vector database chunking.
    """
    print("[*] Booting up Firecrawl Extraction Engine...")
    app = FirecrawlApp(api_key="YOUR_FIRECRAWL_API_KEY")
    
    # Use standard corporate junk folders as defaults if none are passed in
    if exclude_paths is None:
        exclude_paths = ["/privacy", "/terms", "/cookie-policy", "/careers", "/jobs"]
        
    vector_database_payload = []

    # -----------------------------------------------------------------
    # PHASE 1: THE NET (Deep Crawl the main corporate website)
    # -----------------------------------------------------------------
    print(f"[*] Phase 1: Deep Crawling the target domain ({target_domain})")
    
    try:
        company_site_data = app.crawl(
            url=f"https://{target_domain}", 
            limit=5,                       # Strict limit to save free tier credits
            excludePaths=exclude_paths     # Strips out useless HR and legal pages
        )
        
        # Ingest the internal corporate markdown copies
        for page in company_site_data:
            if 'markdown' in page:
                vector_database_payload.append(page['markdown'])
                
    except Exception as e:
        print(f"[-] Phase 1 Crawl failed for domain {target_domain}: {e}")

    # -----------------------------------------------------------------
    # PHASE 2: THE SNIPER (Targeted Scrape on external news sources)
    # -----------------------------------------------------------------
    print("[*] Phase 2: Sniping external news sources...")
    
    for url in discovered_urls:
        # Isolate the domain of the current discovery link
        url_domain = urlparse(url).netloc
        
        # Safety Check: If the URL points back to the main domain, skip it 
        # because Phase 1 already crawled and saved it.
        if target_domain not in url_domain:
            print(f"      [+] Sniping isolated external article: {url}")
            try:
                # Use scrape_url to hit just that specific text block syncronously
                article_data = app.scrape_url(url)
                if 'markdown' in article_data:
                    vector_database_payload.append(article_data['markdown'])
            except Exception as e:
                print(f"      [-] Failed to scrape {url}. Skipping source...")
                
    print(f"[+] Pipeline Execution Complete.")
    print(f"[+] Total payload units collected for Pinecone ingestion: {len(vector_database_payload)}")
    
    return vector_database_payload