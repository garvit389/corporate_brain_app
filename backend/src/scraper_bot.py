import os
import time
import logging
from dotenv import load_dotenv
from firecrawl import FirecrawlApp

# Initialize the logger
logger = logging.getLogger(__name__)

# 1. Secure API Key Loading
load_dotenv()

# Initialize Firecrawl. It pulls the API key directly from your .env file.
firecrawl_api_key = os.getenv("FIRECRAWL_API_KEY")
app = FirecrawlApp(api_key=firecrawl_api_key)

MIN_CONTENT_LENGTH = 200

def run_firecrawl_sniper(urls):
    # Weapon 1: The Sniper.
    # Takes the exact list of URLs found by the Scout Bot and precision-scrapes them into clean Markdown.
    logger.info(f"[*] Activating Firecrawl Sniper on {len(urls)} targeted URLs...")
    extracted_data = []
    
    for i, url in enumerate(urls):
        logger.info(f"    -> Sniping: {url}")
        try:
            # We specifically ask for 'markdown' format because it is the absolute best format for AI to read
            result = app.scrape_url(url, params={'formats': ['markdown']})
            
            # Firecrawl returns a dictionary. We safely extract the markdown content using .get()
            markdown_content = result.get('markdown', '')
            
            if len(markdown_content) < MIN_CONTENT_LENGTH:
                logger.warning(f"        [-] Warning: Page too short ({len(markdown_content)} chars), skipping.")
                continue
                
            extracted_data.append({
                "url": url,
                "content": markdown_content,
                "metadata": {
                    "source_type": "sniper_scrape",
                    "scraped_at": time.time(),
                    "content_length": len(markdown_content)
                }
            })
            logger.info(f"        [+] Success! Extracted {len(markdown_content)} characters.")
            
        except Exception as e:
            logger.error(f"        [!] Error sniping {url}: {e}")
            
        # Add a tiny 1-second delay to be polite to Firecrawl servers, but don't sleep after the last URL
        if i != len(urls) - 1:
            time.sleep(1)
            
    logger.info(f"[*] Sniper complete. Successfully extracted {len(extracted_data)} pages.")
    return extracted_data

def run_firecrawl_crawler(target_domain, exclude_paths=None):
    # Weapon 2: The Core Crawler.
    # Used as a fallback if the Scout Bot fails. Takes a root domain and actively hunts through its subpages.
    logger.info(f"[*] Activating Firecrawl Core Crawler on domain: {target_domain}...")
    
    # If no custom list is provided, use a safe default list of purely functional junk pages
    if exclude_paths is None:
        exclude_paths = [
            '*/login*', '*/signup*', '*/signin*', '*/register*', 
            '*/cart*', '*/checkout*', '*/password-reset*'
        ]
    
    # Ensure the domain has a protocol so Firecrawl knows how to connect
    if not target_domain.startswith(("http://", "https://")):
        target_domain = "https://" + target_domain
        
    extracted_data = []
    
    try:
        # We tell Firecrawl to limit the crawl to 10 pages to save API credits, 
        # and extract everything as clean markdown.
        logger.info(f"    -> Deploying crawler to {target_domain} (Limit: 5 pages)")
        
        # poll_interval=10 tells the SDK to check Firecrawl's servers every 10 seconds until the background job is done
        crawl_result = app.crawl_url(
            target_domain, 
            params={
                'limit': 5,
                'scrapeOptions': {'formats': ['markdown']},
                'exclude': exclude_paths
            },
            poll_interval=10
        )
        
        # Depending on the exact version of the Firecrawl SDK, the result might be a direct list 
        # or a dictionary containing a 'data' list. This line safely handles both!
        pages = crawl_result if isinstance(crawl_result, list) else crawl_result.get('data', [])
        
        for page in pages:
            # Safely hunt for the URL in the metadata, falling back to the base domain if missing
            url = page.get('metadata', {}).get('sourceURL', page.get('url', target_domain))
            markdown_content = page.get('markdown', '')
            
            if len(markdown_content) < MIN_CONTENT_LENGTH:
                continue
                
            extracted_data.append({
                "url": url,
                "content": markdown_content,
                "metadata": {
                    "source_type": "core_crawl",
                    "scraped_at": time.time(),
                    "content_length": len(markdown_content)
                }
            })
            
        logger.info(f"[*] Crawler complete. Successfully extracted {len(extracted_data)} pages.")
        
    except Exception as e:
        logger.error(f"[!] Critical Error during crawl of {target_domain}: {e}")
        
    return extracted_data