"""
NOVA Screen Vision Agent — Captures and analyzes screen content using LLM vision.
Provides screen understanding, element finding, and text extraction.
"""

import base64
import io
import logging
from typing import Optional

logger = logging.getLogger("nova.agents.vision")


class ScreenVision:
    """
    Captures screenshots and sends them to a vision-capable LLM
    for screen understanding, element location, and text extraction.
    """

    def __init__(self, llm=None):
        self._llm = llm

    def set_llm(self, llm):
        """Provide LLM instance for vision queries."""
        self._llm = llm

    def capture_base64(self, region: dict = None) -> Optional[str]:
        """
        Capture the screen (or a region) and return as base64 PNG.
        region: optional dict with keys x, y, width, height.
        """
        try:
            import pyautogui
            if region:
                screenshot = pyautogui.screenshot(
                    region=(
                        region.get("x", 0),
                        region.get("y", 0),
                        region.get("width", 800),
                        region.get("height", 600),
                    )
                )
            else:
                screenshot = pyautogui.screenshot()

            # Resize for LLM (keep aspect ratio, max 1280px wide)
            max_w = 1280
            w, h = screenshot.size
            if w > max_w:
                ratio = max_w / w
                screenshot = screenshot.resize(
                    (max_w, int(h * ratio)),
                )

            buf = io.BytesIO()
            screenshot.save(buf, format="PNG", optimize=True)
            return base64.b64encode(buf.getvalue()).decode("utf-8")

        except Exception as e:
            logger.error(f"Screen capture failed: {e}")
            return None

    def describe_screen(self, question: str = None) -> dict:
        """
        Capture the screen and ask the LLM to describe what it sees.
        Returns dict with success, description.
        """
        b64 = self.capture_base64()
        if not b64:
            return {"success": False, "message": "Failed to capture screen."}

        if not self._llm:
            return {"success": False, "message": "No LLM available for vision."}

        prompt = question or "Describe what you see on this screen in detail. List any notable applications, text, or content visible."

        try:
            from core.config import Config

            # Use OpenRouter with a vision model
            if not Config.has_openrouter():
                return {
                    "success": False,
                    "message": "Screen vision requires an OpenRouter API key (for vision model access).",
                }

            import httpx

            headers = {
                "Authorization": f"Bearer {Config.OPENROUTER_API_KEY}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://nova-ai.local",
                "X-Title": "NOVA AI Assistant",
            }

            messages = [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/png;base64,{b64}",
                            },
                        },
                    ],
                }
            ]

            # Use a vision-capable model
            vision_model = "google/gemini-2.0-flash-001"

            resp = httpx.post(
                f"{Config.OPENROUTER_BASE_URL}/chat/completions",
                headers=headers,
                json={
                    "model": vision_model,
                    "messages": messages,
                    "max_tokens": 1024,
                    "temperature": 0.3,
                },
                timeout=30.0,
            )
            resp.raise_for_status()
            data = resp.json()
            description = data["choices"][0]["message"]["content"]

            return {
                "success": True,
                "message": description,
                "description": description,
            }

        except Exception as e:
            logger.error(f"Vision LLM call failed: {e}")
            return {"success": False, "message": f"Vision analysis failed: {e}"}

    def find_element(self, description: str) -> dict:
        """
        Find a UI element on screen matching the description.
        Returns approximate coordinates.
        """
        b64 = self.capture_base64()
        if not b64:
            return {"success": False, "message": "Failed to capture screen."}

        if not self._llm:
            return {"success": False, "message": "No LLM available for vision."}

        try:
            from core.config import Config
            import httpx

            if not Config.has_openrouter():
                return {"success": False, "message": "Vision requires OpenRouter API key."}

            headers = {
                "Authorization": f"Bearer {Config.OPENROUTER_API_KEY}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://nova-ai.local",
                "X-Title": "NOVA AI Assistant",
            }

            prompt = (
                f"Find the UI element matching this description: '{description}'\n\n"
                "Return ONLY a JSON object with these keys:\n"
                '{"found": true/false, "x": <center_x>, "y": <center_y>, "confidence": 0.0-1.0, "element": "<what you found>"}\n'
                "The x,y coordinates should be proportional (0.0 to 1.0) relative to the image dimensions.\n"
                "Return ONLY the JSON, no other text."
            )

            messages = [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/png;base64,{b64}"},
                        },
                    ],
                }
            ]

            vision_model = "google/gemini-2.0-flash-001"

            resp = httpx.post(
                f"{Config.OPENROUTER_BASE_URL}/chat/completions",
                headers=headers,
                json={
                    "model": vision_model,
                    "messages": messages,
                    "max_tokens": 256,
                    "temperature": 0.1,
                },
                timeout=30.0,
            )
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"]

            import json, re
            # Extract JSON from response
            json_match = re.search(r'\{[^{}]+\}', content)
            if json_match:
                result = json.loads(json_match.group())
                if result.get("found"):
                    # Convert proportional coords to absolute screen coords
                    import pyautogui
                    screen_w, screen_h = pyautogui.size()
                    abs_x = int(result["x"] * screen_w)
                    abs_y = int(result["y"] * screen_h)
                    return {
                        "success": True,
                        "message": f"Found '{result.get('element', description)}' at ({abs_x}, {abs_y})",
                        "x": abs_x,
                        "y": abs_y,
                        "confidence": result.get("confidence", 0.5),
                    }

            return {"success": False, "message": f"Could not find '{description}' on screen."}

        except Exception as e:
            logger.error(f"Find element failed: {e}")
            return {"success": False, "message": f"Element search failed: {e}"}

    def read_screen_text(self) -> dict:
        """Extract all visible text from the screen using LLM vision."""
        b64 = self.capture_base64()
        if not b64:
            return {"success": False, "message": "Failed to capture screen."}

        if not self._llm:
            return {"success": False, "message": "No LLM available for vision."}

        try:
            from core.config import Config
            import httpx

            if not Config.has_openrouter():
                return {"success": False, "message": "Vision requires OpenRouter API key."}

            headers = {
                "Authorization": f"Bearer {Config.OPENROUTER_API_KEY}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://nova-ai.local",
                "X-Title": "NOVA AI Assistant",
            }

            prompt = (
                "Extract ALL visible text from this screenshot. "
                "Group text by UI region (window title, menus, content area, etc.). "
                "Be thorough — include button labels, status bar text, etc."
            )

            messages = [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/png;base64,{b64}"},
                        },
                    ],
                }
            ]

            vision_model = "google/gemini-2.0-flash-001"

            resp = httpx.post(
                f"{Config.OPENROUTER_BASE_URL}/chat/completions",
                headers=headers,
                json={
                    "model": vision_model,
                    "messages": messages,
                    "max_tokens": 2048,
                    "temperature": 0.1,
                },
                timeout=30.0,
            )
            resp.raise_for_status()
            data = resp.json()
            text_content = data["choices"][0]["message"]["content"]

            return {
                "success": True,
                "message": f"Extracted screen text.",
                "text": text_content,
            }

        except Exception as e:
            logger.error(f"Screen text extraction failed: {e}")
            return {"success": False, "message": f"Text extraction failed: {e}"}
