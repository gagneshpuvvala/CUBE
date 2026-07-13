"""
NOVA Crash Guard — Boot loop detection, safe mode, and crash recovery.
Prevents infinite restart loops by tracking startup timestamps.
"""

import json
import time
import logging
import traceback
from pathlib import Path
from datetime import datetime

logger = logging.getLogger("nova.crash_guard")

_CRASH_WINDOW_SEC = 60.0     # Time window to count crashes
_MAX_CRASHES = 3             # Crashes within window to trigger safe mode
_HEARTBEAT_INTERVAL = 10.0   # Seconds between heartbeats


class CrashGuard:
    """
    Monitors startup frequency and provides safe-mode flag.
    
    Usage:
        guard = CrashGuard(data_dir)
        if guard.safe_mode:
            # Disable tools, voice, etc.
        guard.mark_healthy()   # Call once GUI is visible and stable
    """

    def __init__(self, data_dir: Path):
        self._state_file = data_dir / "crash_state.json"
        self._safe_mode = False
        self._healthy = False
        self._start_time = time.monotonic()
        self._check_boot_loop()

    @property
    def safe_mode(self) -> bool:
        """True if NOVA should run in degraded/safe mode."""
        return self._safe_mode

    def mark_healthy(self):
        """
        Call after the GUI has been visible for a few seconds without crash.
        Resets the crash counter so normal restarts don't accumulate.
        """
        if self._healthy:
            return
        self._healthy = True
        self._write_state(crash_count=0, last_crash=None)
        logger.info("CrashGuard: marked healthy — crash counter reset")

    def record_crash(self, exc_info=None):
        """Record that a crash just happened (call from exception handler)."""
        state = self._read_state()
        count = state.get("crash_count", 0) + 1
        crash_log = state.get("crash_log", [])
        entry = {
            "timestamp": datetime.now().isoformat(),
            "traceback": traceback.format_exception(*exc_info) if exc_info else None,
        }
        crash_log.append(entry)
        # Keep only last 10 crash entries
        crash_log = crash_log[-10:]
        self._write_state(
            crash_count=count,
            last_crash=datetime.now().isoformat(),
            crash_log=crash_log,
        )
        logger.error(f"CrashGuard: recorded crash #{count}")

    def _check_boot_loop(self):
        """Check if we're in a boot loop and set safe_mode accordingly."""
        state = self._read_state()
        crash_count = state.get("crash_count", 0)
        last_crash = state.get("last_crash")

        if crash_count >= _MAX_CRASHES and last_crash:
            try:
                last_dt = datetime.fromisoformat(last_crash)
                elapsed = (datetime.now() - last_dt).total_seconds()
                if elapsed < _CRASH_WINDOW_SEC:
                    self._safe_mode = True
                    logger.warning(
                        f"CrashGuard: {crash_count} crashes in {elapsed:.0f}s — "
                        f"entering SAFE MODE (tools and voice disabled)"
                    )
                    return
            except (ValueError, TypeError):
                pass

        # Not in a boot loop — record this startup
        self._write_state(
            crash_count=crash_count + 1,
            last_crash=datetime.now().isoformat(),
            crash_log=state.get("crash_log", []),
        )

    def _read_state(self) -> dict:
        try:
            if self._state_file.exists():
                return json.loads(self._state_file.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as e:
            logger.warning(f"CrashGuard: could not read state: {e}")
        return {}

    def _write_state(self, **kwargs):
        try:
            state = self._read_state()
            state.update(kwargs)
            self._state_file.parent.mkdir(parents=True, exist_ok=True)
            self._state_file.write_text(
                json.dumps(state, indent=2, default=str), encoding="utf-8"
            )
        except OSError as e:
            logger.warning(f"CrashGuard: could not write state: {e}")
