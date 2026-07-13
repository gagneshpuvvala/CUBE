"""
NOVA Web Agent — Browser automation with real search, page reading, and interaction.
Supports DuckDuckGo search, httpx page fetching, and optional Playwright automation.
"""

import os
import re
import logging
import webbrowser
import platform
from typing import Optional

import httpx

logger = logging.getLogger("nova.agents.web")

# Track whether Playwright is available
_PLAYWRIGHT_AVAILABLE = False
try:
    from playwright.sync_api import sync_playwright
    _PLAYWRIGHT_AVAILABLE = True
except ImportError:
    logger.info("Playwright not installed — browser interaction will use fallback methods.")

# Track whether duckduckgo_search is available
_DDGS_AVAILABLE = False
try:
    from duckduckgo_search import DDGS
    _DDGS_AVAILABLE = True
except ImportError:
    logger.info("duckduckgo-search not installed — web search will open browser instead.")


class WebAgent:
    """
    Web automation agent with three tiers:
    1. Real search results via DuckDuckGo (no API key needed)
    2. Page content fetching via httpx
    3. Full browser automation via Playwright (optional)
    """

    def __init__(self):
        self._browser = None
        self._context = None
        self._page = None
        self._visited_urls: set[str] = set()
        self._max_visited = 20  # Anti-loop: max unique URLs per session

    # ─── URL / Search (Basic) ─────────────────────────────────

    def open_url(self, url: str) -> dict:
        try:
            if platform.system() == "Windows":
                os.startfile(url)
            else:
                webbrowser.open(url)
            return {"success": True, "message": f"Opened {url} in browser."}
        except Exception as e:
            # Fallback to webbrowser if startfile fails
            try:
                webbrowser.open(url)
                return {"success": True, "message": f"Opened {url} via fallback."}
            except Exception as e2:
                return {"success": False, "message": f"Failed to open URL: {e}"}

    def search_web(self, query: str) -> dict:
        """
        Search the web. Returns actual results if duckduckgo-search is installed,
        otherwise falls back to opening Google in the browser.
        """
        if _DDGS_AVAILABLE:
            return self.search_web_results(query)

        try:
            url = f"https://www.google.com/search?q={query.replace(' ', '+')}"
            webbrowser.open(url)
            return {"success": True, "message": f"Opened Google search for '{query}' in your browser."}
        except Exception as e:
            return {"success": False, "message": str(e)}

    # ─── Real Search (DuckDuckGo) ──────────────────────────────

    def search_web_results(self, query: str, num_results: int = 5) -> dict:
        """
        Search DuckDuckGo and return actual results with titles, URLs, and snippets.
        No API key required.
        """
        if not _DDGS_AVAILABLE:
            return self.search_web(query)  # Fallback

        try:
            with DDGS() as ddgs:
                results = list(ddgs.text(query, max_results=num_results))

            if not results:
                return {"success": True, "message": f"No results found for '{query}'."}

            formatted = []
            for i, r in enumerate(results, 1):
                title = r.get("title", "No title")
                url = r.get("href", r.get("link", ""))
                snippet = r.get("body", r.get("snippet", ""))
                formatted.append(f"{i}. **{title}**\n   {url}\n   {snippet}")

            result_text = "\n\n".join(formatted)
            return {
                "success": True,
                "message": f"Search results for '{query}':\n\n{result_text}",
                "results": results,
            }

        except Exception as e:
            logger.error(f"DuckDuckGo search failed: {e}")
            # Fallback to browser
            try:
                url = f"https://www.google.com/search?q={query.replace(' ', '+')}"
                webbrowser.open(url)
                return {"success": True, "message": f"Search API failed, opened Google in browser instead."}
            except Exception:
                return {"success": False, "message": f"Search failed: {e}"}

    # ─── Page Reading (httpx) ──────────────────────────────────

    def fetch_webpage_text(self, url: str, max_chars: int = 5000) -> dict:
        """
        Fetch a URL and extract readable text content.
        Uses httpx + basic HTML tag stripping. No JavaScript execution.
        """
        try:
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                              "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            }
            resp = httpx.get(url, headers=headers, follow_redirects=True, timeout=15.0)
            resp.raise_for_status()

            content_type = resp.headers.get("content-type", "")
            if "text/html" not in content_type and "text/plain" not in content_type:
                return {
                    "success": True,
                    "message": f"Page is not HTML (content-type: {content_type}). Cannot extract text.",
                }

            html = resp.text
            text = self._html_to_text(html)

            # Truncate
            if len(text) > max_chars:
                text = text[:max_chars] + "\n\n... (truncated)"

            return {
                "success": True,
                "message": f"Page content from {url}:\n\n{text}",
                "text": text,
                "url": url,
            }

        except httpx.HTTPStatusError as e:
            return {"success": False, "message": f"HTTP {e.response.status_code} fetching {url}"}
        except Exception as e:
            return {"success": False, "message": f"Failed to fetch {url}: {e}"}

    def _html_to_text(self, html: str) -> str:
        """Strip HTML tags and extract readable text."""
        # Remove script and style blocks
        text = re.sub(r'<script[^>]*>.*?</script>', '', html, flags=re.DOTALL | re.IGNORECASE)
        text = re.sub(r'<style[^>]*>.*?</style>', '', text, flags=re.DOTALL | re.IGNORECASE)
        text = re.sub(r'<nav[^>]*>.*?</nav>', '', text, flags=re.DOTALL | re.IGNORECASE)
        text = re.sub(r'<footer[^>]*>.*?</footer>', '', text, flags=re.DOTALL | re.IGNORECASE)

        # Replace block elements with newlines
        text = re.sub(r'<(br|p|div|h[1-6]|li|tr|td|th)[^>]*/?>', '\n', text, flags=re.IGNORECASE)

        # Remove remaining tags
        text = re.sub(r'<[^>]+>', '', text)

        # Decode entities
        text = text.replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>')
        text = text.replace('&quot;', '"').replace('&#39;', "'").replace('&nbsp;', ' ')

        # Clean up whitespace
        lines = [line.strip() for line in text.split('\n')]
        lines = [line for line in lines if line]
        text = '\n'.join(lines)

        # Collapse multiple blank lines
        text = re.sub(r'\n{3,}', '\n\n', text)

        return text.strip()

    # ─── Playwright Browser Interaction ────────────────────────

    def browse_website(self, url: str, actions: list = None) -> dict:
        """
        Open a URL in a headless browser and optionally perform actions.
        Falls back to httpx fetch if Playwright isn't installed.

        Actions format:
        [
            {"type": "click", "selector": "#button-id"},
            {"type": "type", "selector": "#input-id", "text": "hello"},
            {"type": "scroll", "direction": "down"},
            {"type": "wait", "seconds": 2},
            {"type": "screenshot"},
        ]
        """
        if not _PLAYWRIGHT_AVAILABLE:
            # Fallback to httpx
            if actions:
                return {
                    "success": False,
                    "message": "Browser interaction requires Playwright. Install with: pip install playwright && playwright install chromium\n"
                               "Falling back to page text fetch...",
                }
            return self.fetch_webpage_text(url)

        # Anti-loop protection
        if len(self._visited_urls) >= self._max_visited:
            return {
                "success": False,
                "message": f"Safety limit: already visited {self._max_visited} unique URLs this session.",
            }
        self._visited_urls.add(url)

        pw = None
        browser = None
        try:
            pw = sync_playwright().start()
            browser = pw.chromium.launch(headless=True)
            context = browser.new_context(
                viewport={"width": 1280, "height": 720},
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            )
            page = context.new_page()

            # Navigate with timeout
            page.goto(url, timeout=30000, wait_until="domcontentloaded")

            results = []

            # Execute actions if provided
            if actions:
                for action in actions:
                    action_type = action.get("type", "")
                    try:
                        if action_type == "click":
                            selector = action.get("selector", "")
                            page.click(selector, timeout=5000)
                            results.append(f"Clicked: {selector}")
                        elif action_type == "type":
                            selector = action.get("selector", "")
                            text = action.get("text", "")
                            page.fill(selector, text, timeout=5000)
                            results.append(f"Typed '{text}' into {selector}")
                        elif action_type == "scroll":
                            direction = action.get("direction", "down")
                            amount = 500 if direction == "down" else -500
                            page.evaluate(f"window.scrollBy(0, {amount})")
                            results.append(f"Scrolled {direction}")
                        elif action_type == "wait":
                            seconds = min(action.get("seconds", 1), 10)
                            page.wait_for_timeout(int(seconds * 1000))
                            results.append(f"Waited {seconds}s")
                        elif action_type == "screenshot":
                            import base64
                            screenshot_bytes = page.screenshot()
                            results.append("Screenshot captured")
                    except Exception as e:
                        results.append(f"Action '{action_type}' failed: {e}")

            # Get page content
            title = page.title()
            text = page.inner_text("body")[:5000]

            action_summary = "\n".join(f"  • {r}" for r in results) if results else ""
            message = f"**{title}**\nURL: {url}"
            if action_summary:
                message += f"\n\nActions performed:\n{action_summary}"
            message += f"\n\nPage content:\n{text}"

            return {
                "success": True,
                "message": message,
                "title": title,
                "text": text,
                "url": url,
            }

        except Exception as e:
            logger.error(f"Playwright browse failed: {e}")
            # Fallback to httpx
            logger.info("Falling back to httpx page fetch")
            return self.fetch_webpage_text(url)
        finally:
            try:
                if browser:
                    browser.close()
                if pw:
                    pw.stop()
            except Exception:
                pass

    def read_webpage(self, url: str) -> dict:
        """
        Read the content of a webpage. Uses Playwright if available, httpx otherwise.
        Returns the page text content.
        """
        if _PLAYWRIGHT_AVAILABLE:
            return self.browse_website(url)
        return self.fetch_webpage_text(url)

    def interact_with_page(self, url: str, selector: str, action: str, value: str = None) -> dict:
        """
        Interact with a specific element on a webpage.
        action: "click", "type", "read", "screenshot"
        """
        if not _PLAYWRIGHT_AVAILABLE:
            return {
                "success": False,
                "message": "Page interaction requires Playwright. Install with: pip install playwright && playwright install chromium",
            }

        actions = []
        if action == "type" and value:
            actions.append({"type": "type", "selector": selector, "text": value})
        elif action == "click":
            actions.append({"type": "click", "selector": selector})
        elif action == "screenshot":
            actions.append({"type": "screenshot"})

        return self.browse_website(url, actions=actions)

    # ─── Cleanup ───────────────────────────────────────────────

    def reset_session(self):
        """Reset the visited URL tracker for a new session."""
        self._visited_urls.clear()
