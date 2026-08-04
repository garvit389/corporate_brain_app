import logging

def build_search_queries(company_name: str, target_domain: str, topic: str) -> tuple[str, str]:
    """
    Builds the semantic internal and external search queries for Tavily.
    Includes 'blank state armor' to prevent double-spacing if inputs are empty.
    """
    # Sanitize inputs to prevent trailing/leading whitespace issues
    clean_company = company_name.strip() if company_name else ""
    clean_topic = topic.strip() if topic else ""
    
    # ---------------------------------------------------------
    # 1. Internal Query Builder
    # Base: site:{target_domain}
    # ---------------------------------------------------------
    internal_parts = [f"site:{target_domain}"]
    if clean_topic:
        internal_parts.append(clean_topic)
        
    internal_query = " ".join(internal_parts)
    
    # ---------------------------------------------------------
    # 2. External Query Builder
    # Base: {company_name} [topic] news OR press release
    # ---------------------------------------------------------
    external_parts = [clean_company]
    if clean_topic:
        external_parts.append(clean_topic)
        
    external_parts.append("news OR press release")
    
    # .strip() handles the extreme edge case where company_name was also left blank
    external_query = " ".join(external_parts).strip()
    
    # ---------------------------------------------------------
    # 3. Execution Logging (Replaces print statements)
    # ---------------------------------------------------------
    logging.info(f"Built Internal Query: '{internal_query}'")
    logging.info(f"Built External Query: '{external_query}'")
    
    return internal_query, external_query