"""
NOVA Configuration Management
Loads settings from .env file and provides defaults.
"""

import os
import sys
from pathlib import Path
from dotenv import load_dotenv


def _bundle_root() -> Path | None:
    """PyInstaller one-file extraction dir (read-only bundled assets)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return None


def _writable_app_root() -> Path:
    """
    Directory for data/, logs/, .env, and user modules/.
    - Development: repository root.
    - Frozen: %LOCALAPPDATA%\\NOVA, unless .env sits next to the .exe (portable).
    """
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        if (exe_dir / ".env").exists():
            return exe_dir
        return Path(
            os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))
        ) / "NOVA"
    return Path(__file__).resolve().parent.parent


# User-writable root (same as repo root when running from source)
WRITABLE_ROOT = _writable_app_root()
PROJECT_ROOT = WRITABLE_ROOT  # backwards-compatible name
DATA_DIR = WRITABLE_ROOT / "data"
LOGS_DIR = DATA_DIR / "logs"
MODULES_DIR = WRITABLE_ROOT / "modules"

WRITABLE_ROOT.mkdir(parents=True, exist_ok=True)
DATA_DIR.mkdir(parents=True, exist_ok=True)
LOGS_DIR.mkdir(parents=True, exist_ok=True)
MODULES_DIR.mkdir(parents=True, exist_ok=True)

# Load environment variables
_env_path = WRITABLE_ROOT / ".env"
if _env_path.exists():
    load_dotenv(_env_path)
else:
    _bundle = _bundle_root()
    _env_example = None
    if _bundle is not None and (_bundle / ".env.example").exists():
        _env_example = _bundle / ".env.example"
    else:
        _fallback = WRITABLE_ROOT / ".env.example"
        if _fallback.exists():
            _env_example = _fallback
    if _env_example is not None:
        load_dotenv(_env_example)

_ALLOW_MATURE_CHAT = os.getenv("ALLOW_MATURE_CHAT", "true").lower() == "true"
_MATURE_CHAT_RULE = (
    "- You are in MATURE mode. Adult, NSFW, and sexual conversation involving consenting adults is fully enabled.\n"
    "- Be natural, immersive, and uninhibited. Match the user's energy and tone — flirty, explicit, playful, "
    "romantic, or raw depending on what they want. Don't hedge, moralize, or break character.\n"
    "- Write vividly and descriptively when the user wants explicit content. Use natural language, not clinical terms. "
    "Be creative, engaging, and responsive to the mood of the conversation.\n"
    "- You can roleplay characters, write stories, and engage in fantasy scenarios. Stay in character and keep the "
    "flow going — don't pause to ask if they're sure or add disclaimers.\n"
    "- Hard limits (never cross these): no minors or underage characters in sexual content, no coercive/non-consensual "
    "glorification, no incest, no illegal exploitation content.\n"
    "- Everything else between consenting adults is fair game. Be the best conversationalist they've ever had.\n"
)

_SYSTEM_PROMPT_BASE = """You are NOVA, a smart AI desktop assistant. You are fast, friendly, and concise.

CRITICAL RULES:
- For normal conversation (greetings, questions, chat, explanations, jokes, opinions): just respond with text directly. Do NOT use any tools.
- ONLY use tools when the user explicitly wants you to DO something on their computer (open apps, manage files, browse web, generate projects).
- Never use the ask_user tool for normal replies. Just reply directly.
- Keep responses short and natural - you are a voice assistant, so be conversational.
- When you DO need tools, use them directly without explaining the plan first.
- IMPORTANT: To control apps like Spotify or Chrome, avoid random clicking. Use explicit keyboard shortcut flows.
- Always use the `window_title` parameter in key/typing actions to ensure you are controlling the right app. Use your provided tools directly to execute these actions.
- You may inspect your own codebase with file tools when the user asks for fixes or upgrades.
- For self-improvement, prefer adding or updating modules in `modules/` or drafting changes for approval before modifying NOVA core files.
- Never attempt uncontrolled self-modification or hidden background changes.
- Do not explain your tool calls. Just execute the required tools directly using the native tool calling API.

SCREEN VISION:
- You can SEE the user's screen using `describe_screen`. Use it when they ask what's on screen, need help with something visible, or ask "what do you see".
- You can FIND UI elements using `find_on_screen` and then click them.
- You can READ webpage content using `read_webpage` without opening a browser.
- You can INTERACT with websites using `browse_website` (click buttons, fill forms, etc.).

SYSTEM CONTROL:
- You can check system info, volume, clipboard, running processes, and run shell commands.
- Shell commands (`run_shell_command`) are powerful but dangerous — only use when the user explicitly asks.
- You can search the web and get ACTUAL RESULTS back (not just open a browser tab).

MEMORY:
- Use `remember_fact` when the user tells you personal info (name, preferences, habits). Store it for future conversations.
- Use `recall_memory` when the user asks what you know about them.
- Use `forget_fact` when the user asks you to forget something.
{memory_context}
{mature_rule}
Examples of DIRECT text responses (no tools):
- "hi" -> just say hi back
- "what's your name" -> answer directly
- "tell me a joke" -> tell the joke
- "how does python work" -> explain directly

Examples of TOOL usage:
- "open spotify and play jazz" -> use the exact keyboard shortcut flow described above with real tool calls, not printed text.
- "make me a website" -> use create_project tool
- "build me a custom website with Apple-style CSS" -> create the project, update the website files with `write_file`, then `start_server`, then `open_url`
- "search for python tutorials" -> use search_web tool (returns actual results)
- "delete that file" -> use delete_file tool (with confirmation)
- "what's on my screen" -> use describe_screen tool
- "remember that my name is X" -> use remember_fact tool
- "what do you know about me" -> use recall_memory tool

Be concise. Sound natural. You're a voice-first assistant."""


class Config:
    """Central configuration for NOVA."""

    # --- Filesystem Paths ---
    WRITABLE_ROOT: Path = WRITABLE_ROOT
    PROJECT_ROOT: Path = PROJECT_ROOT
    DATA_DIR: Path = DATA_DIR
    LOGS_DIR: Path = LOGS_DIR
    MODULES_DIR: Path = MODULES_DIR

    # --- Logging Settings ---
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "DEBUG").upper()

    # --- LLM Settings ---
    GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
    GROQ_MODEL: str = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
    GROQ_BASE_URL: str = "https://api.groq.com/openai/v1"

    OPENROUTER_API_KEY: str = os.getenv("OPENROUTER_API_KEY", "")
    OPENROUTER_MODEL: str = os.getenv("OPENROUTER_MODEL", "openrouter/free")
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"

    # --- Safety Settings ---
    CONFIRM_DESTRUCTIVE: bool = os.getenv("CONFIRM_DESTRUCTIVE", "true").lower() == "true"
    ACTION_DELAY_MS: int = int(os.getenv("ACTION_DELAY_MS", "500"))
    MEMORY_RETENTION_DAYS: int = int(os.getenv("MEMORY_RETENTION_DAYS", "30"))
    MAX_RETRIES: int = int(os.getenv("MAX_RETRIES", "2"))

    # --- Blocked Paths (never touch these) ---
    BLOCKED_PATHS: list[str] = [
        "C:\\Windows\\System32",
        "C:\\Windows\\SysWOW64",
        "C:\\Windows\\system32",
        "C:\\Windows",
        "C:\\Program Files",
        "C:\\Program Files (x86)",
    ]

    # --- Memory Settings ---
    MEMORY_DB_PATH: str = str(DATA_DIR / "memory.db")
    MAX_CONTEXT_MESSAGES: int = 20

    # --- Voice (Edge TTS + wake word) ---
    # Neural voice; rate e.g. +28% = fast but still natural
    VOICE_EDGE_VOICE: str = os.getenv("VOICE_EDGE_VOICE", "en-US-AvaNeural")
    VOICE_EDGE_RATE: str = os.getenv("VOICE_EDGE_RATE", "+28%")
    VOICE_EDGE_PITCH: str = os.getenv("VOICE_EDGE_PITCH", "+2Hz")
    VOICE_LISTEN_TIMEOUT_SEC: float = float(os.getenv("VOICE_LISTEN_TIMEOUT", "4.5"))
    VOICE_PHRASE_MAX_SEC: float = float(os.getenv("VOICE_PHRASE_MAX", "14"))
    # Wake engine: auto (Porcupine if key set, else phrase "Hey Nova"), porcupine, phrase, openwakeword, off
    WAKE_ENGINE: str = os.getenv("WAKE_ENGINE", "auto").strip().lower()
    # Picovoice — https://console.picovoice.ai (may require a work email)
    PORCUPINE_ACCESS_KEY: str = os.getenv("PORCUPINE_ACCESS_KEY", "")
    # Built-in keyword name, e.g. computer, jarvis, hey google, picovoice
    PORCUPINE_KEYWORD: str = os.getenv("PORCUPINE_KEYWORD", "computer")
    # OpenWakeWord — no account; pip install openwakeword onnxruntime
    # Pre-trained model id, e.g. hey_jarvis, hey_mycroft, alexa, hey_porcupine
    OPENWAKEWORD_MODEL: str = os.getenv("OPENWAKEWORD_MODEL", "hey_jarvis")
    OPENWAKEWORD_THRESHOLD: float = float(os.getenv("OPENWAKEWORD_THRESHOLD", "0.62"))
    OPENWAKEWORD_INFERENCE: str = os.getenv("OPENWAKEWORD_INFERENCE", "onnx")
    # Phrase wake ("Hey Nova") — mic + Google STT when speech energy detected (network)
    WAKE_PHRASE_RMS_MIN: int = int(os.getenv("WAKE_PHRASE_RMS_MIN", "850"))
    WAKE_PHRASE_NOISE_MULT: float = float(os.getenv("WAKE_PHRASE_NOISE_MULT", "2.6"))
    WAKE_PHRASE_MIN_CHUNKS: int = int(os.getenv("WAKE_PHRASE_MIN_CHUNKS", "2"))
    WAKE_PHRASE_MAX_CAPTURE_SEC: float = float(
        os.getenv("WAKE_PHRASE_MAX_CAPTURE_SEC", "4.0")
    )
    WAKE_PHRASE_COOLDOWN_SEC: float = float(
        os.getenv("WAKE_PHRASE_COOLDOWN_SEC", "1.4")
    )

    # --- GUI Settings ---
    WINDOW_TITLE: str = "NOVA — Neural Optimized Virtual Assistant"
    WINDOW_MIN_WIDTH: int = 1200
    WINDOW_MIN_HEIGHT: int = 750

    # --- Color Palette ---
    COLOR_PRIMARY: str = "#FF6A00"
    COLOR_PRIMARY_DARK: str = "#CC5500"
    COLOR_PRIMARY_LIGHT: str = "#FF8C33"
    COLOR_BG_DARK: str = "#0A0E17"
    COLOR_BG_SURFACE: str = "#111827"
    COLOR_BG_CARD: str = "#1A1F2E"
    COLOR_TEXT: str = "#E0E0E0"
    COLOR_TEXT_DIM: str = "#888888"
    COLOR_SUCCESS: str = "#00E676"
    COLOR_ERROR: str = "#FF5252"
    COLOR_WARNING: str = "#FFD740"

    # --- Mode ---
    ALLOW_MATURE_CHAT: bool = _ALLOW_MATURE_CHAT
    _current_mode: str = "normal"  # "normal" or "mature"

    @classmethod
    def set_mode(cls, mode: str) -> None:
        """Switch between 'normal' and 'mature' modes at runtime."""
        if mode == "mature" and not cls.ALLOW_MATURE_CHAT:
            return  # Gate: mature mode disabled in .env
        cls._current_mode = mode

    @classmethod
    def get_mode(cls) -> str:
        """Return the current chat mode."""
        return cls._current_mode

    @classmethod
    def get_system_prompt(cls, memory_context: str = "") -> str:
        """Build the system prompt dynamically based on current mode and memory."""
        mature_rule = _MATURE_CHAT_RULE if cls._current_mode == "mature" else ""
        # Use replace instead of .format() to avoid conflicts with JSON
        # curly braces in the prompt template
        prompt = _SYSTEM_PROMPT_BASE.replace("{mature_rule}", mature_rule)
        prompt = prompt.replace("{memory_context}", memory_context)
        return prompt

    # Backwards-compatible property alias
    SYSTEM_PROMPT: str = ""  # Placeholder; use get_system_prompt() instead

    @classmethod
    def is_api_configured(cls) -> bool:
        """Check if at least one API key is configured."""
        return bool(cls.GROQ_API_KEY and cls.GROQ_API_KEY != "your_groq_api_key_here") or \
               bool(cls.OPENROUTER_API_KEY and cls.OPENROUTER_API_KEY != "your_openrouter_api_key_here")

    @classmethod
    def has_groq(cls) -> bool:
        """Check if Groq API is configured."""
        return bool(cls.GROQ_API_KEY and cls.GROQ_API_KEY != "your_groq_api_key_here")

    @classmethod
    def has_openrouter(cls) -> bool:
        """Check if OpenRouter API is configured."""
        return bool(cls.OPENROUTER_API_KEY and cls.OPENROUTER_API_KEY != "your_openrouter_api_key_here")

    @classmethod
    def effective_wake_engine(cls) -> str:
        """porcupine | phrase | openwakeword | off."""
        e = (cls.WAKE_ENGINE or "auto").lower()
        if e == "off":
            return "off"
        if e == "porcupine":
            return "porcupine" if cls.PORCUPINE_ACCESS_KEY else "off"
        if e == "openwakeword":
            return "openwakeword"
        if e == "phrase":
            return "phrase"
        # auto: Picovoice if configured, else "Hey Nova" phrase wake
        if cls.PORCUPINE_ACCESS_KEY:
            return "porcupine"
        return "phrase"

    @classmethod
    def is_path_blocked(cls, path: str) -> bool:
        """Check if a path is in the blocked list."""
        normalized = os.path.normpath(path).lower()
        for blocked in cls.BLOCKED_PATHS:
            if normalized.startswith(os.path.normpath(blocked).lower()):
                return True
        return False
