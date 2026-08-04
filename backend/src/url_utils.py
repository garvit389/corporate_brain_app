from urllib.parse import urlparse

def clean_input_url(target_url: str) -> str:
    # Strip invisible whitespace at the beginning and end
    target_url = target_url.strip()
    
    # Force https:// if the user forgot it (use .lower() just for the check)
    if not target_url.lower().startswith(("http://", "https://")):
        target_url = "https://" + target_url
        
    # Safely extract and lowercase ONLY the domain name (netloc)
    target_domain = urlparse(target_url).netloc.lower()
    
    # Surgically slice off "www." to prevent database fragmentation
    if target_domain.startswith("www."):
        target_domain = target_domain[4:]
        
    return target_domain


def clean_returned_url(raw_url: str) -> str:
    # Chain splits to aggressively strip tracking tags (?) and anchor links (#), then drop trailing slashes
    cleaned = raw_url.split("?")[0].split("#")[0].rstrip("/")
    
    # Safely normalize away "www." using urlparse to avoid blunt string replacement bugs
    parsed = urlparse(cleaned)
    if parsed.netloc.startswith("www."):
        # Target ONLY the domain name (netloc) and leave the rest of the URL untouched
        cleaned = parsed._replace(netloc=parsed.netloc[4:]).geturl()
        
    return cleaned