"""
Route user messages to chat (no tools) vs action planning (with tools).
Avoids the LLM calling tools for greetings and casual conversation.
"""

import re
from typing import Pattern

# Force action mode: prefix message with /do or !
_FORCE_ACTION = re.compile(r"^\s*(/do\s+|!\s*)", re.I)

# Tutorial / meta questions — prefer plain chat
_HOW_DO_I = re.compile(
    r"\bhow\s+(do|can|should|would|to)\s+(i|you|we)\b",
    re.I,
)

# Short pure social / chat (no computer-action nouns)
_CHAT_ONLY = re.compile(
    r"^(hi+|hello|hey|hii|sup|yo|gm|gn|"
    r"good\s+(morning|afternoon|evening|night)|"
    r"thanks?|thank\s+you|thx|ty|ok+|okay|sure|"
    r"bye|goodbye|later|"
    r"what'?s\s+up|how\s+are\s+you|how\s+r\s+u|"
    r"what'?s\s+your\s+name|who\s+are\s+you)\b",
    re.I,
)

# Action-ish patterns (desktop / web / files / vision / memory / system)
_ACTION_HINTS: list[Pattern[str]] = [
    re.compile(r"(?i)\b(open|launch|run|start|close|quit|exit)\s+[\w.\s\-]{2,}"),
    re.compile(
        r"(?i)\b(create|make|build|generate)\b(?:\s+\w+){0,5}\s+"
        r"(website|web\s*site|site|project|folder|file|app)\b"
    ),
    re.compile(r"(?i)\b(search|google|look\s+up)\s+"),
    re.compile(r"(?i)\b(delete|remove|trash)\s+(a\s+|the\s+|this\s+|that\s+)?"),
    re.compile(r"(?i)\b(write|read|list)\s+(to\s+|a\s+|the\s+)?(file|folder|directory)\b"),
    re.compile(r"(?i)\bscreenshot\b|screen\s+shot"),
    re.compile(r"(?i)\b(type|click|press)\s+"),
    re.compile(r"(?i)\bremember\s+(that|this|to)\b"),
    re.compile(r"(?i)https?://\S+"),
    re.compile(r"(?i)\bopen\s+(the\s+)?(url|link|page|website)\b"),
    re.compile(
        r"(?i)\b(check|inspect|review|debug|fix|repair|look\s+at)\b.*\b"
        r"(code|logs?|errors?|bug|problem|issue|crash|website)\b"
    ),
    re.compile(r"(?i)\b(play|pause|resume|skip|next|previous|queue)\b.*\b(spotify|music|song|track|playlist|album|artist)\b"),
    re.compile(r"(?i)\bplay\b\s+.+\bby\b\s+\w+"),
    re.compile(r"(?i)\b(do\s+it|go\s+ahead|proceed|start|run|launch|execute|yes|sure|okay|ok)\b"),
    # Screen vision
    re.compile(r"(?i)\b(what('?s| is)\s+(on\s+)?(my\s+)?screen|look\s+at|see\s+(my\s+)?screen|what\s+do\s+you\s+see)\b"),
    re.compile(r"(?i)\b(describe|show|read)\s+(the\s+|my\s+)?screen\b"),
    re.compile(r"(?i)\bfind\s+(the\s+|a\s+)?(button|element|icon|text|link)\b"),
    # System control
    re.compile(r"(?i)\b(volume|mute|unmute|brightness)\b"),
    re.compile(r"(?i)\b(system\s+info|cpu|ram|memory|disk\s+space|battery|uptime)\b"),
    re.compile(r"(?i)\b(clipboard|copy|paste)\s+(to|from|the|this|that|text)\b"),
    re.compile(r"(?i)\b(running|active)\s+(processes|programs|apps|tasks)\b"),
    re.compile(r"(?i)\b(shell|terminal|cmd|powershell|command)\s+(command|run|execute)\b"),
    re.compile(r"(?i)\brun\s+(the\s+)?(command|cmd|script)\b"),
    # Memory
    re.compile(r"(?i)\b(remember|memorize|store|save)\s+(that|my|this)\b"),
    re.compile(r"(?i)\bwhat\s+(do\s+you\s+)?(know|remember)\s+(about|of)\b"),
    re.compile(r"(?i)\bforget\s+(that|my|about)\b"),
    # Web reading
    re.compile(r"(?i)\b(read|fetch|scrape|get)\s+(the\s+|this\s+)?(web)?page\b"),
    re.compile(r"(?i)\b(browse|navigate|go\s+to)\s+(the\s+)?"),
    # Lock / minimize
    re.compile(r"(?i)\b(lock|minimize|show\s+desktop)\b"),
    re.compile(r"(?i)\bscroll\s+(up|down)\b"),
]


def needs_action_tools(text: str) -> bool:
    """
    Return True if the message likely requires desktop/web tools.
    Chat-only messages get the LLM with tools omitted so the model cannot
    invent plan/tool steps for greetings.
    """
    raw = (text or "").strip()
    if not raw:
        return False
        
    import logging
    logger = logging.getLogger("nova.routing")
        
    if _FORCE_ACTION.search(raw):
        logger.debug("Routed to ACTION: Force action match (/do, !)")
        return True
    t = raw.lower()

    if _HOW_DO_I.search(t):
        logger.debug("Routed to CHAT: 'How do I' match")
        return False

    # Short greeting-style lines without action nouns
    if len(raw) < 96 and _CHAT_ONLY.match(t):
        if not re.search(
            r"\b(open|launch|run|chrome|spotify|file|folder|delete|search|"
            r"create|make|build|website|project|app|screenshot|screen|volume|"
            r"remember|forget|clipboard|processes|system|browse|lock|scroll)\b",
            t,
            re.I,
        ):
            logger.debug("Routed to CHAT: Greeting match with no action nouns")
            return False

    for p in _ACTION_HINTS:
        if p.search(t):
            logger.debug(f"Routed to ACTION: Action hint match: {p.pattern}")
            return True

    # Generic "do it" / "go on" / "yes" if the message is short and follows a proposal
    if len(raw) < 20 and re.search(r"\b(do it|go ahead|proceed|yes|ok|sure|alr|perfect)\b", t):
        logger.debug("Routed to ACTION: Short affirmative confirmation")
        return True

    logger.debug("Routed to CHAT: No action hints matched")
    return False
