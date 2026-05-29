import feedparser
import logging
from typing import Dict, Any, List
from .base import BaseTool

logger = logging.getLogger("jarvis.tools.news")

class NewsTool(BaseTool):
    def __init__(self):
        # Allowlisted authentic Indian newspaper RSS URLs
        self.feed_urls = {
            "the_hindu": "https://www.thehindu.com/news/national/feeder/default.rss",
            "times_of_india": "https://timesofindia.indiatimes.com/rssfeeds/-2128936835.cms",
            "google_news_india": "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en"
        }

    @property
    def name(self) -> str:
        return "read_rss_news"

    @property
    def description(self) -> str:
        return (
            "Fetches today's hot news headlines and summaries directly from RSS feeds "
            "of authentic Indian publications (like The Hindu or Times of India)."
        )

    @property
    def parameters(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "source": {
                    "type": "string",
                    "enum": ["all", "the_hindu", "times_of_india", "google_news_india"],
                    "description": "Select specific newspaper source, or 'all' to aggregate."
                }
            },
            "required": ["source"]
        }

    async def execute(self, **kwargs) -> Dict[str, Any]:
        source_key = kwargs.get("source", "all").strip().lower()
        
        feeds_to_parse = {}
        if source_key == "all" or source_key not in self.feed_urls:
            feeds_to_parse = self.feed_urls
        else:
            feeds_to_parse = {source_key: self.feed_urls[source_key]}

        news_articles: List[Dict[str, str]] = []

        # feedparser fetches URL contents synchronously
        for source_name, url in feeds_to_parse.items():
            try:
                feed = feedparser.parse(url)
                entries = feed.entries
                
                # Extract top 3 articles per source feed to keep payload size small
                for entry in entries[:3]:
                    news_articles.append({
                        "source": source_name.replace("_", " ").title(),
                        "title": entry.get("title", ""),
                        "description": entry.get("description", entry.get("summary", "")),
                        "link": entry.get("link", ""),
                        "published": entry.get("published", "")
                    })
            except Exception as e:
                logger.error(f"Failed to fetch RSS news feed from {source_name}: {str(e)}")

        if not news_articles:
            return {"status": "failed", "error": "No news articles could be fetched at this time."}

        # Return limited articles listing (top 6 total)
        return {
            "status": "success",
            "articles": news_articles[:6]
        }
