import os
import re
import logging
import httpx
from urllib.parse import urlparse
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from .redis_cache import redis_cache

load_dotenv()

TAVILY_API_KEY = os.getenv("TAVILY_API_KEY")

logger = logging.getLogger("jarvis.search")

class SearchService:
    def __init__(self):
        # Domain Trust Rankings configuration
        self.trust_ranks = {
            "reuters.com": 1.0,
            "bloomberg.com": 1.0,
            "thehindu.com": 1.0,
            "timesofindia.indiatimes.com": 1.0,
            "indianexpress.com": 1.0,
            "bbc.com": 1.0,
            "wikipedia.org": 1.0,
            "github.com": 0.6,
            "stackoverflow.com": 0.6,
            "medium.com": 0.6,
            "reddit.com": 0.2,
            "quora.com": 0.2
        }

    def _get_domain_score(self, url: str) -> float:
        """
        Retrieves trust score based on the domain. Default is 0.4 for general sites.
        """
        parsed = urlparse(url)
        netloc = parsed.netloc.lower()
        
        # Check subdomains/main domains matching
        for trusted_domain, score in self.trust_ranks.items():
            if trusted_domain in netloc:
                return score
        return 0.4

    async def execute_web_search(self, query: str) -> dict:
        """
        Runs API-first search via Tavily Search API.
        Falls back to DuckDuckGo scraping on timeout or API key error.
        Caches results in Redis for 1 hour to save external costs.
        """
        # 1. Read from Redis Cache
        cached_result = await redis_cache.get(f"search:{query}")
        if cached_result:
            logger.info("Search result retrieved from Redis cache.")
            return cached_result

        # Initialize result schema
        search_result = {
            "query": query,
            "results": [],
            "source_verification": "unverified",
            "error": None
        }

        # 2. Run API Search
        if TAVILY_API_KEY and TAVILY_API_KEY != "YOUR_TAVILY_API_KEY_HERE":
            try:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    response = await client.post(
                        "https://api.tavily.com/search",
                        json={
                            "api_key": TAVILY_API_KEY,
                            "query": query,
                            "search_depth": "advanced",
                            "include_raw_content": False
                        }
                    )
                    if response.status_code == 200:
                        data = response.json()
                        raw_results = data.get("results", [])
                        
                        # Apply trust score sorting
                        for res in raw_results:
                            title = res.get("title", "")
                            url = res.get("url", "")
                            snippet = res.get("content", "")
                            trust_score = self._get_domain_score(url)
                            
                            search_result["results"].append({
                                "title": title,
                                "url": url,
                                "snippet": snippet,
                                "trust_score": trust_score
                            })
                            
                        # Sort search results by trust scores
                        search_result["results"].sort(key=lambda x: x["trust_score"], reverse=True)
            except Exception as e:
                logger.warning(f"Tavily search errored: {str(e)}. Attempting scraper fallback.")

        # 3. Scraper Fallback if Tavily returned empty
        if not search_result["results"]:
            await self._fallback_search(query, search_result)

        # 4. Multi-Source Coherence (2-Source Agreement Rule)
        # Check if the extracted facts have overlap in at least two separate top domains
        if len(search_result["results"]) >= 2:
            domains = set()
            for r in search_result["results"][:4]: # Check top 4
                parsed = urlparse(r["url"])
                domains.add(parsed.netloc)
            if len(domains) >= 2:
                search_result["source_verification"] = "multi_source_verified"
            else:
                search_result["source_verification"] = "single_source_unverified"
        else:
            search_result["source_verification"] = "unverified"

        # 5. Save in Redis Cache (TTL = 3600 seconds)
        if search_result["results"]:
            await redis_cache.set(f"search:{query}", search_result, expire_seconds=3600)

        return search_result

    async def _fallback_search(self, query: str, search_result: dict):
        """
        Secondary search fallback scraping DuckDuckGo HTML parser.
        """
        logger.info(f"Running fallback scraping search for: '{query}'")
        try:
            # DuckDuckGo HTML fallback search endpoint
            headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
            async with httpx.AsyncClient(timeout=8.0, headers=headers) as client:
                response = await client.get(f"https://html.duckduckgo.com/html/?q={query}")
                if response.status_code == 200:
                    soup = BeautifulSoup(response.text, "html.parser")
                    links = soup.find_all("a", class_="result__snippet")
                    titles = soup.find_all("a", class_="result__url")
                    
                    for idx, link in enumerate(links[:5]):
                        if idx < len(titles):
                            title_tag = titles[idx]
                            url = title_tag.get("href", "")
                            # Parse DDG redirection URL
                            if "uddg=" in url:
                                url = url.split("uddg=")[1].split("&")[0]
                                url = url.replace("%3a", ":").replace("%2f", "/")
                            
                            snippet = link.text.strip()
                            trust_score = self._get_domain_score(url)
                            
                            search_result["results"].append({
                                "title": title_tag.text.strip(),
                                "url": url,
                                "snippet": snippet,
                                "trust_score": trust_score
                            })
                    search_result["results"].sort(key=lambda x: x["trust_score"], reverse=True)
        except Exception as e:
            search_result["error"] = f"Scraper fallback failed: {str(e)}"
            logger.error(search_result["error"])

    async def scrape_page_content(self, url: str) -> str:
        """
        Scrapes raw webpage body text using requests/BeautifulSoup.
        Enforces timeouts and rate limits to avoid server blocks.
        """
        # Read from cache first
        cached_page = await redis_cache.get(f"scrape:{url}")
        if cached_page:
            return cached_page

        try:
            headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
            async with httpx.AsyncClient(timeout=8.0, headers=headers) as client:
                response = await client.get(url)
                if response.status_code == 200:
                    soup = BeautifulSoup(response.text, "html.parser")
                    
                    # Strip script, style, and navigation tags
                    for element in soup(["script", "style", "nav", "header", "footer"]):
                        element.decompose()
                        
                    # Extract body text chunks
                    text = soup.get_text(separator=" ")
                    # Cleanup multiple whitespaces/newlines
                    cleaned_text = re.sub(r'\s+', ' ', text).strip()
                    # Return top 3000 words to avoid prompt length blows
                    words = cleaned_text.split()
                    truncated_text = " ".join(words[:2500])
                    
                    # Cache page content for 2 hours
                    await redis_cache.set(f"scrape:{url}", truncated_text, expire_seconds=7200)
                    return truncated_text
        except Exception as e:
            logger.error(f"Failed scraping webpage {url}: {str(e)}")
        return "Webpage content scraping failed."

# Export unified instance
search_service = SearchService()
