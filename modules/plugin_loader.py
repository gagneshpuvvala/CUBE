"""
NOVA Plugin Loader — Safe extension system for modules.
"""

import os
import logging
import importlib.util
from pathlib import Path

from core.config import Config

logger = logging.getLogger("nova.plugins")


class PluginLoader:
    """
    Loads and manages NOVA plugins from the modules/ directory.
    Each plugin must define:
      - PLUGIN_NAME: str
      - PLUGIN_DESCRIPTION: str
      - register(tool_registry): function
    """

    def __init__(self):
        self._plugins: dict[str, dict] = {}
        self._modules_dir = Config.MODULES_DIR

    def discover_plugins(self) -> list[dict]:
        """Scan modules/ directory for available plugins."""
        plugins = []
        if not self._modules_dir.exists():
            return plugins

        for py_file in self._modules_dir.glob("*.py"):
            if py_file.name.startswith("_"):
                continue

            try:
                spec = importlib.util.spec_from_file_location(
                    py_file.stem, str(py_file)
                )
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)

                name = getattr(module, "PLUGIN_NAME", py_file.stem)
                desc = getattr(module, "PLUGIN_DESCRIPTION", "No description")
                has_register = hasattr(module, "register")

                plugins.append({
                    "name": name,
                    "description": desc,
                    "file": str(py_file),
                    "has_register": has_register,
                    "loaded": False,
                })

            except Exception as e:
                logger.warning(f"Could not load plugin {py_file.name}: {e}")

        return plugins

    def load_plugin(self, plugin_file: str, tool_registry=None) -> bool:
        """Load and activate a plugin."""
        try:
            path = Path(plugin_file)
            spec = importlib.util.spec_from_file_location(path.stem, str(path))
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)

            name = getattr(module, "PLUGIN_NAME", path.stem)

            if hasattr(module, "register") and tool_registry:
                module.register(tool_registry)

            self._plugins[name] = {
                "module": module,
                "file": str(path),
            }

            logger.info(f"Plugin loaded: {name}")
            return True

        except Exception as e:
            logger.error(f"Failed to load plugin {plugin_file}: {e}")
            return False

    def get_loaded_plugins(self) -> list[str]:
        """Get names of currently loaded plugins."""
        return list(self._plugins.keys())
