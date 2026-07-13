"""
NOVA System Control Agent — App launching, keyboard/mouse control,
volume, clipboard, shell commands, system info, window management.
"""

import os
import time
import shutil
import logging
import subprocess
import platform
from pathlib import Path
from datetime import datetime

import pyautogui

from core.config import Config

logger = logging.getLogger("nova.agents.system")

pyautogui.FAILSAFE = True
pyautogui.PAUSE = Config.ACTION_DELAY_MS / 1000.0

APP_MAP = {
    "chrome": ["chrome"], "google chrome": ["chrome"],
    "firefox": ["firefox"], "edge": ["msedge"],
    "brave": ["brave"], "spotify": ["spotify"],
    "notepad": ["notepad"], "notepad++": ["notepad++"],
    "calculator": ["calc"], "paint": ["mspaint"],
    "vscode": ["code"], "visual studio code": ["code"],
    "cmd": ["cmd"], "powershell": ["powershell"],
    "terminal": ["wt"], "file explorer": ["explorer"],
    "explorer": ["explorer"], "task manager": ["taskmgr"],
    "vlc": ["vlc"], "discord": ["discord"],
    "word": ["winword"], "excel": ["excel"],
    "powerpoint": ["powerpnt"],
}

PROCESS_MAP = {
    "chrome": "chrome.exe", "firefox": "firefox.exe",
    "edge": "msedge.exe", "spotify": "Spotify.exe",
    "notepad": "notepad.exe", "vscode": "Code.exe",
    "vlc": "vlc.exe", "discord": "Discord.exe",
    "word": "WINWORD.EXE", "excel": "EXCEL.EXE",
}


class SystemControlAgent:
    def __init__(self):
        self._last_action_time = 0

    def _focus_window(self, title: str):
        """Find and focus a window by title substring."""
        try:
            import pygetwindow as gw
        except ImportError:
            return None
        
        # Windows containing the title (case insensitive)
        windows = []
        try:
            windows = gw.getWindowsWithTitle(title)
        except Exception:
            pass

        if not windows:
            return None
            
        win = windows[0]
        if not win.isActive:
            try:
                if win.isMinimized:
                    win.restore()
                win.activate()
                time.sleep(0.3)
            except Exception:
                pass
        return win

    def _enforce_delay(self):
        elapsed = time.time() - self._last_action_time
        min_delay = Config.ACTION_DELAY_MS / 1000.0
        if elapsed < min_delay:
            time.sleep(min_delay - elapsed)
        self._last_action_time = time.time()

    # ─── Application Control ──────────────────────────────────

    def open_application(self, app_name: str) -> dict:
        name = app_name.lower().strip()
        logger.info(f"Opening application: {name}")
        commands = APP_MAP.get(name)
        if not commands:
            exe = shutil.which(name) or shutil.which(f"{name}.exe")
            if exe:
                commands = [exe]
            else:
                return {"success": False, "message": f"Unknown application: '{app_name}'."}

        for cmd in commands:
            try:
                subprocess.Popen([cmd], shell=True)
                if name == "spotify":
                    time.sleep(3.0)
                    self._focus_window("Spotify")
                    return {"success": True, "message": f"Opened and focused Spotify."}
                else:
                    time.sleep(1.5)
                    return {"success": True, "message": f"Opened {app_name}."}
            except (FileNotFoundError, OSError):
                continue
        return {"success": False, "message": f"Could not open {app_name}."}

    def close_application(self, app_name: str) -> dict:
        name = app_name.lower().strip()
        process = PROCESS_MAP.get(name, f"{name}.exe")
        try:
            result = subprocess.run(
                ["taskkill", "/IM", process, "/F"],
                capture_output=True, text=True, timeout=10
            )
            if result.returncode == 0:
                return {"success": True, "message": f"Closed {app_name}."}
            return {"success": False, "message": f"Could not close {app_name}."}
        except Exception as e:
            return {"success": False, "message": str(e)}

    # ─── Mouse & Keyboard ─────────────────────────────────────

    def click(self, x: int, y: int, button: str = "left", window_title: str = None) -> dict:
        self._enforce_delay()
        
        actual_x, actual_y = x, y
        if window_title:
            win = self._focus_window(window_title)
            if win:
                actual_x = win.left + x
                actual_y = win.top + y
            else:
                logger.warning(f"Window '{window_title}' not found for click.")

        try:
            pyautogui.click(x=actual_x, y=actual_y, button=button)
            return {"success": True, "message": f"Clicked at ({actual_x}, {actual_y})."}
        except Exception as e:
            return {"success": False, "message": str(e)}

    def type_text(self, text: str, press_enter: bool = False, window_title: str = None) -> dict:
        self._enforce_delay()
        if window_title:
            self._focus_window(window_title)

        try:
            pyautogui.write(text, interval=0.03)
            if press_enter:
                time.sleep(0.1)
                pyautogui.press("enter")
            return {"success": True, "message": "Typed text successfully."}
        except Exception as e:
            return {"success": False, "message": str(e)}

    def press_key(self, key: str, window_title: str = None) -> dict:
        self._enforce_delay()
        if window_title:
            self._focus_window(window_title)

        try:
            if "+" in key:
                keys = [k.strip().lower() for k in key.split("+")]
                key_map = {"ctrl": "ctrl", "control": "ctrl", "alt": "alt",
                           "shift": "shift", "win": "win", "windows": "win"}
                mapped = [key_map.get(k, k) for k in keys]
                pyautogui.hotkey(*mapped)
            else:
                pyautogui.press(key.lower())
            return {"success": True, "message": f"Pressed {key}."}
        except Exception as e:
            return {"success": False, "message": str(e)}

    def scroll(self, direction: str = "down", clicks: int = 3) -> dict:
        """Scroll the mouse wheel up or down."""
        self._enforce_delay()
        try:
            amount = clicks if direction.lower() == "up" else -clicks
            pyautogui.scroll(amount)
            return {"success": True, "message": f"Scrolled {direction} {clicks} clicks."}
        except Exception as e:
            return {"success": False, "message": str(e)}

    # ─── Screenshots ───────────────────────────────────────────

    def take_screenshot(self) -> dict:
        try:
            screenshot = pyautogui.screenshot()
            filename = f"screenshot_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
            filepath = Config.LOGS_DIR / filename
            screenshot.save(str(filepath))
            return {"success": True, "message": f"Screenshot saved.", "file_path": str(filepath)}
        except Exception as e:
            return {"success": False, "message": str(e)}

    # ─── Volume Control ────────────────────────────────────────

    def set_volume(self, level: int) -> dict:
        """Set system volume (0-100). Windows only."""
        level = max(0, min(100, level))
        try:
            # Use PowerShell to set volume via Windows Audio API
            # Map 0-100 to 0.0-1.0 for the COM interface
            normalized = level / 100.0
            ps_cmd = (
                f"$wshell = New-Object -ComObject wscript.shell; "
                f"1..50 | ForEach-Object {{ $wshell.SendKeys([char]174) }}; "  # Mute first (50 down presses)
                f"1..{level // 2} | ForEach-Object {{ $wshell.SendKeys([char]175) }}"  # Then raise
            )
            # Better approach: use pycaw if available, else nircmd
            try:
                from ctypes import cast, POINTER
                from comtypes import CLSCTX_ALL
                from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
                devices = AudioUtilities.GetSpeakers()
                interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
                volume = cast(interface, POINTER(IAudioEndpointVolume))
                volume.SetMasterVolumeLevelScalar(normalized, None)
                return {"success": True, "message": f"Volume set to {level}%."}
            except ImportError:
                pass

            # Fallback: use nircmd if available
            nircmd = shutil.which("nircmd")
            if nircmd:
                # nircmd uses 0-65535
                vol_val = int(normalized * 65535)
                subprocess.run([nircmd, "setsysvolume", str(vol_val)], timeout=5)
                return {"success": True, "message": f"Volume set to {level}%."}

            # Final fallback: PowerShell with key presses
            subprocess.run(
                ["powershell", "-Command", ps_cmd],
                capture_output=True, timeout=10,
            )
            return {"success": True, "message": f"Volume set to approximately {level}%."}

        except Exception as e:
            return {"success": False, "message": f"Could not set volume: {e}"}

    def get_volume(self) -> dict:
        """Get current system volume level."""
        try:
            try:
                from ctypes import cast, POINTER
                from comtypes import CLSCTX_ALL
                from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
                devices = AudioUtilities.GetSpeakers()
                interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
                volume = cast(interface, POINTER(IAudioEndpointVolume))
                level = int(volume.GetMasterVolumeLevelScalar() * 100)
                return {"success": True, "message": f"Current volume: {level}%.", "volume": level}
            except ImportError:
                return {"success": True, "message": "Volume query requires 'pycaw' package. Install with: pip install pycaw"}
        except Exception as e:
            return {"success": False, "message": f"Could not get volume: {e}"}

    # ─── Clipboard ─────────────────────────────────────────────

    def get_clipboard(self) -> dict:
        """Get current clipboard text content."""
        try:
            import pyperclip
            text = pyperclip.paste()
            if text:
                # Truncate very long clipboard content
                display = text[:2000] + "..." if len(text) > 2000 else text
                return {"success": True, "message": f"Clipboard content ({len(text)} chars).", "content": display}
            return {"success": True, "message": "Clipboard is empty.", "content": ""}
        except Exception as e:
            return {"success": False, "message": f"Could not read clipboard: {e}"}

    def set_clipboard(self, text: str) -> dict:
        """Copy text to clipboard."""
        try:
            import pyperclip
            pyperclip.copy(text)
            return {"success": True, "message": f"Copied {len(text)} chars to clipboard."}
        except Exception as e:
            return {"success": False, "message": f"Could not set clipboard: {e}"}

    # ─── System Info ───────────────────────────────────────────

    def get_system_info(self) -> dict:
        """Get comprehensive system information."""
        try:
            import psutil

            # CPU
            cpu_percent = psutil.cpu_percent(interval=0.5)
            cpu_count = psutil.cpu_count()
            cpu_freq = psutil.cpu_freq()

            # Memory
            mem = psutil.virtual_memory()

            # Disk
            disk = psutil.disk_usage("/")

            # Network
            net = psutil.net_if_addrs()
            primary_ip = "unknown"
            for iface, addrs in net.items():
                for addr in addrs:
                    if addr.family == 2 and not addr.address.startswith("127."):  # AF_INET
                        primary_ip = addr.address
                        break

            # Battery (if laptop)
            battery = psutil.sensors_battery()
            battery_str = "N/A"
            if battery:
                battery_str = f"{battery.percent}% ({'charging' if battery.power_plugged else 'on battery'})"

            # Uptime
            boot_time = datetime.fromtimestamp(psutil.boot_time())
            uptime = datetime.now() - boot_time

            info = {
                "os": f"{platform.system()} {platform.release()} ({platform.version()})",
                "hostname": platform.node(),
                "cpu": f"{cpu_count} cores, {cpu_percent}% usage",
                "cpu_freq": f"{cpu_freq.current:.0f} MHz" if cpu_freq else "unknown",
                "ram": f"{mem.used // (1024**3):.1f} / {mem.total // (1024**3):.1f} GB ({mem.percent}%)",
                "disk": f"{disk.used // (1024**3):.1f} / {disk.total // (1024**3):.1f} GB ({disk.percent}%)",
                "ip": primary_ip,
                "battery": battery_str,
                "uptime": str(uptime).split(".")[0],
                "python": platform.python_version(),
            }

            summary = "\n".join(f"  {k}: {v}" for k, v in info.items())
            return {"success": True, "message": f"System Info:\n{summary}", "info": info}

        except Exception as e:
            return {"success": False, "message": f"Could not get system info: {e}"}

    # ─── Running Processes ─────────────────────────────────────

    def get_running_processes(self, limit: int = 20) -> dict:
        """List top running processes by memory usage."""
        try:
            import psutil

            procs = []
            for proc in psutil.process_iter(["pid", "name", "memory_percent", "cpu_percent"]):
                try:
                    info = proc.info
                    procs.append({
                        "pid": info["pid"],
                        "name": info["name"],
                        "memory_pct": round(info.get("memory_percent", 0), 1),
                        "cpu_pct": round(info.get("cpu_percent", 0), 1),
                    })
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue

            # Sort by memory usage descending
            procs.sort(key=lambda p: p["memory_pct"], reverse=True)
            top = procs[:limit]

            lines = [f"  {p['name']} (PID {p['pid']}) — {p['memory_pct']}% RAM, {p['cpu_pct']}% CPU"
                     for p in top]
            return {
                "success": True,
                "message": f"Top {len(top)} processes:\n" + "\n".join(lines),
                "processes": top,
            }

        except Exception as e:
            return {"success": False, "message": f"Could not list processes: {e}"}

    # ─── Shell Commands ────────────────────────────────────────

    def run_shell_command(self, command: str, timeout: int = 30) -> dict:
        """
        Run a shell command and return output.
        DANGEROUS — should always require user confirmation.
        """
        if not command or not command.strip():
            return {"success": False, "message": "No command provided."}

        logger.info(f"Running shell command: {command}")

        try:
            result = subprocess.run(
                command,
                shell=True,
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=str(Path.home()),
            )

            output = result.stdout.strip()
            errors = result.stderr.strip()
            combined = ""
            if output:
                combined += output
            if errors:
                combined += f"\n[stderr]: {errors}" if combined else errors

            # Truncate very long output
            if len(combined) > 4000:
                combined = combined[:4000] + "\n... (truncated)"

            if result.returncode == 0:
                return {"success": True, "message": combined or "Command executed successfully."}
            else:
                return {
                    "success": False,
                    "message": f"Command exited with code {result.returncode}.\n{combined}",
                }

        except subprocess.TimeoutExpired:
            return {"success": False, "message": f"Command timed out after {timeout} seconds."}
        except Exception as e:
            return {"success": False, "message": f"Command failed: {e}"}

    # ─── Window Management ─────────────────────────────────────

    def get_window_list(self) -> dict:
        """List all visible windows with titles."""
        try:
            import pygetwindow as gw
            windows = gw.getAllWindows()
            visible = []
            for w in windows:
                if w.title and w.visible and w.title.strip():
                    visible.append({
                        "title": w.title,
                        "x": w.left, "y": w.top,
                        "width": w.width, "height": w.height,
                        "minimized": w.isMinimized,
                        "active": w.isActive,
                    })

            lines = [f"  {'→ ' if w['active'] else '  '}{w['title']}" for w in visible]
            return {
                "success": True,
                "message": f"{len(visible)} windows:\n" + "\n".join(lines),
                "windows": visible,
            }
        except Exception as e:
            return {"success": False, "message": f"Could not list windows: {e}"}

    def get_active_window_info(self) -> dict:
        """Get info about the currently active/focused window."""
        try:
            import pygetwindow as gw
            win = gw.getActiveWindow()
            if win:
                return {
                    "success": True,
                    "message": f"Active window: {win.title} ({win.width}x{win.height} at {win.left},{win.top})",
                    "window": {
                        "title": win.title,
                        "x": win.left, "y": win.top,
                        "width": win.width, "height": win.height,
                    },
                }
            return {"success": True, "message": "No active window."}
        except Exception as e:
            return {"success": False, "message": f"Could not get active window: {e}"}

    def minimize_all_windows(self) -> dict:
        """Minimize all windows (show desktop)."""
        try:
            pyautogui.hotkey("win", "d")
            return {"success": True, "message": "All windows minimized (desktop shown)."}
        except Exception as e:
            return {"success": False, "message": str(e)}

    def lock_screen(self) -> dict:
        """Lock the computer."""
        try:
            subprocess.run(["rundll32.exe", "user32.dll,LockWorkStation"], timeout=5)
            return {"success": True, "message": "Screen locked."}
        except Exception as e:
            return {"success": False, "message": f"Could not lock screen: {e}"}
