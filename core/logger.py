"""
Advanced Logging System for NOVA
Features:
- Colorized console output via colorama
- Detailed JSON-ready or verbose formatting
- Thread and Module level telemetry
- Rotating file handlers to prevent unbounded log growth
"""

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from colorama import init, Fore, Style

# Initialize colorama for Windows console support
init(autoreset=True)

class ColorLogFormatter(logging.Formatter):
    """Custom formatter adding colors based on log level."""
    
    COLORS = {
        logging.DEBUG: Fore.CYAN,
        logging.INFO: Fore.GREEN,
        logging.WARNING: Fore.YELLOW,
        logging.ERROR: Fore.RED,
        logging.CRITICAL: Fore.RED + Style.BRIGHT,
    }

    def format(self, record):
        log_color = self.COLORS.get(record.levelno, Fore.WHITE)
        # Detailed format: [Time] [Thread] [Module:Line] LEVEL - Message
        format_str = (
            f"{Fore.LIGHTBLACK_EX}%(asctime)s{Style.RESET_ALL} "
            f"| {Fore.MAGENTA}%(threadName)-10.10s{Style.RESET_ALL} "
            f"| {Fore.BLUE}%(name)-15.15s{Style.RESET_ALL} "
            f"| {log_color}%(levelname)-8s{Style.RESET_ALL} "
            f"| {log_color}%(message)s{Style.RESET_ALL}"
        )
        formatter = logging.Formatter(format_str, datefmt="%Y-%m-%d %H:%M:%S")
        return formatter.format(record)

class FileLogFormatter(logging.Formatter):
    """Detailed formatter for file logs (no colors)."""
    def __init__(self):
        super().__init__(
            fmt="%(asctime)s.%(msecs)03d | %(threadName)-15s | %(name)-20s | %(levelname)-8s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S"
        )

def setup_logging(logs_dir: Path, level: str = "DEBUG") -> logging.Logger:
    """Initialize the root logger with advanced handlers."""
    
    # Parse log level
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    
    # Get root logger
    root_logger = logging.getLogger()
    
    # Clear any existing handlers to prevent duplicates
    if root_logger.hasHandlers():
        root_logger.handlers.clear()
        
    root_logger.setLevel(numeric_level)
    
    # 1. Console Handler (Colorized)
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(numeric_level)
    console_handler.setFormatter(ColorLogFormatter())
    root_logger.addHandler(console_handler)
    
    # 2. Rotating File Handler (Detailed)
    # 5 MB max per file, keep 5 backups
    log_file = logs_dir / "nova_detailed.log"
    file_handler = RotatingFileHandler(
        log_file, 
        maxBytes=5 * 1024 * 1024, 
        backupCount=5, 
        encoding="utf-8"
    )
    file_handler.setLevel(numeric_level)
    file_handler.setFormatter(FileLogFormatter())
    root_logger.addHandler(file_handler)
    
    # Optional: Suppress extremely noisy third-party logs
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("WDM").setLevel(logging.WARNING) # WebDriverManager if used
    
    # Return a specific nova logger for explicit usage
    return logging.getLogger("nova")
