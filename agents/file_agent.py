"""
NOVA File Agent — File operations (CRUD, project generation).
"""

import json
import os
import shutil
import logging
import socket
import time
import threading
import subprocess
from pathlib import Path
from datetime import datetime
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from core.config import Config

logger = logging.getLogger("nova.agents.file")


class FileAgent:
    """Agent for file system operations with safety checks."""

    _running_servers: dict[tuple[str, int], tuple[ThreadingHTTPServer, threading.Thread]] = {}
    _server_lock = threading.Lock()

    def __init__(self):
        self._last_website_file = Config.DATA_DIR / "last_website.json"
        self._server_state_file = Config.DATA_DIR / "web_server.json"

    def _default_output_directory(self) -> Path:
        """Pick a real user-facing output folder, preferring Desktop when it exists."""
        desktop = Path.home() / "Desktop"
        if desktop.exists():
            return desktop
        return Config.WRITABLE_ROOT / "generated_projects"

    def _resolve_output_directory(self, output_directory: str | None) -> Path:
        """Expand user variables and normalize project output paths."""
        raw = (output_directory or "").strip()
        base = self._default_output_directory() if not raw else Path(
            os.path.expandvars(os.path.expanduser(raw))
        )
        return base.resolve(strict=False)

    def _check_path(self, path: str) -> dict | None:
        """Check if a path is safe to operate on. Returns error dict if blocked."""
        if Config.is_path_blocked(path):
            return {"success": False, "message": f"⛔ Access denied: '{path}' is a protected system path."}
        return None

    def _load_json(self, path: Path) -> dict:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save_json(self, path: Path, payload: dict):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def _remember_website(self, project_dir: Path):
        self._save_json(
            self._last_website_file,
            {
                "project_dir": str(project_dir),
                "index_file": str(project_dir / "index.html"),
                "updated_at": datetime.now().isoformat(),
            },
        )

    def _get_last_website_dir(self) -> Path | None:
        data = self._load_json(self._last_website_file)
        project_dir = data.get("project_dir")
        if not project_dir:
            return None
        path = Path(project_dir)
        if path.exists() and path.is_dir():
            return path
        return None

    def _is_port_open(self, host: str, port: int) -> bool:
        try:
            with socket.create_connection((host, port), timeout=0.5):
                return True
        except OSError:
            return False

    def _process_running(self, pid: int) -> bool:
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False

    def get_last_server_url(self) -> str | None:
        data = self._load_json(self._server_state_file)
        url = data.get("url")
        return url if isinstance(url, str) and url else None

    def _find_available_port(self, preferred_port: int, host: str = "127.0.0.1") -> int | None:
        for candidate in range(preferred_port, preferred_port + 25):
            if not self._is_port_open(host, candidate):
                return candidate
        return None

    def _existing_server(self, directory: Path, port: int) -> tuple[ThreadingHTTPServer, threading.Thread] | None:
        key = (str(directory), port)
        with self._server_lock:
            server_info = self._running_servers.get(key)
            if not server_info:
                return None
            server, thread = server_info
            if not thread.is_alive():
                self._running_servers.pop(key, None)
                return None
            return server_info

    def _start_in_process_server(self, directory: Path, port: int) -> dict:
        class QuietHandler(SimpleHTTPRequestHandler):
            def log_message(self, format, *args):
                logger.debug("http.server: " + format, *args)

        handler = partial(QuietHandler, directory=str(directory))
        server = ThreadingHTTPServer(("127.0.0.1", port), handler)
        server.daemon_threads = True
        thread = threading.Thread(
            target=server.serve_forever,
            name=f"nova-http-{port}",
            daemon=True,
        )
        thread.start()
        return {"server": server, "thread": thread}

    def read_file(self, file_path: str) -> dict:
        blocked = self._check_path(file_path)
        if blocked:
            return blocked
        try:
            path = Path(file_path)
            if not path.exists():
                return {"success": False, "message": f"File not found: {file_path}"}
            if path.stat().st_size > 1_000_000:  # 1MB limit
                return {"success": False, "message": "File too large (>1MB)."}
            content = path.read_text(encoding="utf-8", errors="replace")
            return {"success": True, "message": f"Read {len(content)} chars.", "content": content}
        except Exception as e:
            return {"success": False, "message": str(e)}

    def write_file(self, file_path: str, content: str) -> dict:
        blocked = self._check_path(file_path)
        if blocked:
            return blocked
        try:
            path = Path(file_path)
            # Backup existing file
            if path.exists():
                backup = path.with_suffix(path.suffix + ".bak")
                shutil.copy2(str(path), str(backup))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
            logger.info(f"Wrote file: {file_path}")
            return {"success": True, "message": f"File saved: {file_path}"}
        except Exception as e:
            return {"success": False, "message": str(e)}

    def delete_file(self, file_path: str) -> dict:
        blocked = self._check_path(file_path)
        if blocked:
            return blocked
        try:
            path = Path(file_path)
            if not path.exists():
                return {"success": False, "message": f"File not found: {file_path}"}
            # Create backup before deleting
            backup_dir = Config.DATA_DIR / "deleted_backups"
            backup_dir.mkdir(exist_ok=True)
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_path = backup_dir / f"{path.name}_{ts}"
            shutil.copy2(str(path), str(backup_path))
            path.unlink()
            logger.info(f"Deleted file: {file_path} (backup: {backup_path})")
            return {"success": True, "message": f"Deleted {file_path}. Backup saved."}
        except Exception as e:
            return {"success": False, "message": str(e)}

    def list_directory(self, directory_path: str) -> dict:
        blocked = self._check_path(directory_path)
        if blocked:
            return blocked
        try:
            path = Path(directory_path)
            if not path.exists():
                return {"success": False, "message": f"Directory not found: {directory_path}"}
            items = []
            for item in sorted(path.iterdir()):
                items.append({
                    "name": item.name,
                    "type": "directory" if item.is_dir() else "file",
                    "size": item.stat().st_size if item.is_file() else None,
                })
            return {"success": True, "message": f"Found {len(items)} items.", "items": items}
        except Exception as e:
            return {"success": False, "message": str(e)}

    def create_project(self, project_type: str, project_name: str,
                       requirements: str, output_directory: str = None) -> dict:
        """Create a project skeleton based on type."""
        project_dir = self._resolve_output_directory(output_directory) / project_name
        blocked = self._check_path(str(project_dir))
        if blocked:
            return blocked
        
        try:
            project_dir.mkdir(parents=True, exist_ok=True)
            
            if project_type == "html_website":
                result = self._create_html_project(project_dir, project_name, requirements)
                if result.get("success"):
                    self._remember_website(project_dir)
                return result
            elif project_type == "python_script":
                return self._create_python_script(project_dir, project_name, requirements)
            elif project_type == "python_project":
                return self._create_python_project(project_dir, project_name, requirements)
            else:
                return {"success": False, "message": f"Unknown project type: {project_type}"}
        except Exception as e:
            return {"success": False, "message": str(e)}

    def _create_html_project(self, project_dir: Path, name: str, requirements: str) -> dict:
        summary = requirements.strip() or f"A website about {name}."
        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{name}</title>
    <link rel="stylesheet" href="style.css">
</head>
<body>
    <main class="hero">
        <p class="eyebrow">Generated by NOVA</p>
        <h1>{name}</h1>
        <p class="lead">{summary}</p>
        <div class="card-grid">
            <section class="card">
                <h2>Why people love it</h2>
                <p>{summary}</p>
            </section>
            <section class="card">
                <h2>Highlights</h2>
                <ul id="fun-facts"></ul>
            </section>
        </div>
    </main>
    <script src="script.js"></script>
</body>
</html>"""
        css = """/* Generated by NOVA */
* { box-sizing: border-box; }
body {
    margin: 0;
    min-height: 100vh;
    font-family: "Segoe UI", sans-serif;
    color: #f6efe7;
    background:
        radial-gradient(circle at top, rgba(255, 170, 78, 0.3), transparent 28%),
        linear-gradient(160deg, #22140f 0%, #4a2816 52%, #120d0a 100%);
}
.hero {
    width: min(960px, calc(100% - 32px));
    margin: 0 auto;
    padding: 72px 0;
}
.eyebrow {
    margin: 0 0 12px;
    color: #ffb36b;
    font-size: 0.85rem;
    letter-spacing: 0.24em;
    text-transform: uppercase;
}
h1 {
    margin: 0;
    font-size: clamp(3rem, 8vw, 5.6rem);
    line-height: 0.95;
}
.lead {
    max-width: 42rem;
    margin: 18px 0 0;
    color: #f7d9bc;
    font-size: 1.1rem;
    line-height: 1.7;
}
.card-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
    gap: 18px;
    margin-top: 40px;
}
.card {
    padding: 24px;
    border: 1px solid rgba(255, 255, 255, 0.09);
    border-radius: 22px;
    background: rgba(24, 12, 8, 0.52);
    box-shadow: 0 24px 60px rgba(0, 0, 0, 0.24);
    backdrop-filter: blur(8px);
}
.card h2 {
    margin-top: 0;
    color: #ffd4a6;
}
#fun-facts {
    margin: 14px 0 0;
    padding-left: 18px;
    line-height: 1.7;
}
"""
        js = f"""// Generated by NOVA
const facts = [
    "Built around: {summary.replace(chr(34), chr(39))}",
    "Starter layout is responsive and ready to customize.",
    "Edit style.css and script.js to keep evolving the site."
];

const list = document.getElementById("fun-facts");
if (list) {{
    facts.forEach((fact) => {{
        const item = document.createElement("li");
        item.textContent = fact;
        list.appendChild(item);
    }});
}}
"""
        
        (project_dir / "index.html").write_text(html)
        (project_dir / "style.css").write_text(css)
        (project_dir / "script.js").write_text(js)
        
        return {"success": True, "message": f"HTML project created at {project_dir}",
                "project_path": str(project_dir)}

    def _create_python_script(self, project_dir: Path, name: str, requirements: str) -> dict:
        script = f'"""\n{name}\n{requirements}\nGenerated by NOVA\n"""\n\ndef main():\n    pass\n\nif __name__ == "__main__":\n    main()\n'
        (project_dir / f"{name}.py").write_text(script)
        return {"success": True, "message": f"Python script created at {project_dir}",
                "project_path": str(project_dir)}

    def _create_python_project(self, project_dir: Path, name: str, requirements: str) -> dict:
        (project_dir / name).mkdir(exist_ok=True)
        (project_dir / name / "__init__.py").write_text(f'"""{name}"""\n')
        (project_dir / name / "main.py").write_text(f'"""\n{requirements}\n"""\n\ndef main():\n    pass\n\nif __name__ == "__main__":\n    main()\n')
        (project_dir / "requirements.txt").write_text("")
        (project_dir / "README.md").write_text(f"# {name}\n\n{requirements}\n")
        return {"success": True, "message": f"Python project created at {project_dir}",
                "project_path": str(project_dir)}

    def start_server(self, directory_path: str = "", port: int = 8080) -> dict:
        """Start a static site server for the chosen website folder."""
        target_dir = (
            Path(directory_path).resolve(strict=False)
            if directory_path else
            self._get_last_website_dir()
        )
        if target_dir is None:
            return {"success": False, "message": "No website is available yet. Create one first."}

        blocked = self._check_path(str(target_dir))
        if blocked:
            return blocked
        if not target_dir.exists() or not target_dir.is_dir():
            return {"success": False, "message": f"Directory not found: {target_dir}"}
        if not (target_dir / "index.html").exists():
            return {"success": False, "message": f"No index.html found in {target_dir}"}

        existing_server = self._existing_server(target_dir, port)
        if existing_server and self._is_port_open("127.0.0.1", port):
            url = f"http://127.0.0.1:{port}/index.html"
            self._save_json(
                self._server_state_file,
                {
                    "pid": os.getpid(),
                    "port": port,
                    "directory_path": str(target_dir),
                    "url": url,
                    "updated_at": datetime.now().isoformat(),
                },
            )
            self._remember_website(target_dir)
            return {"success": True, "message": f"Server already running at {url}", "url": url}

        state = self._load_json(self._server_state_file)
        if (
            state.get("directory_path") == str(target_dir)
            and state.get("port") == port
            and state.get("pid")
            and self._process_running(int(state["pid"]))
            and self._is_port_open("127.0.0.1", port)
        ):
            url = f"http://127.0.0.1:{port}/index.html"
            return {"success": True, "message": f"Server already running at {url}", "url": url}

        requested_port = port
        if self._is_port_open("127.0.0.1", port):
            next_port = self._find_available_port(port + 1)
            if next_port is None:
                return {"success": False, "message": f"Port {port} is already in use and no fallback port is free."}
            port = next_port

        deadline = time.time() + 5.0
        try:
            server_info = self._start_in_process_server(target_dir, port)
            with self._server_lock:
                self._running_servers[(str(target_dir), port)] = (
                    server_info["server"],
                    server_info["thread"],
                )
        except OSError as e:
            return {"success": False, "message": f"Could not start local server: {e}"}

        while time.time() < deadline:
            if self._is_port_open("127.0.0.1", port):
                url = f"http://127.0.0.1:{port}/index.html"
                self._save_json(
                    self._server_state_file,
                    {
                        "pid": os.getpid(),
                        "port": port,
                        "directory_path": str(target_dir),
                        "url": url,
                        "updated_at": datetime.now().isoformat(),
                    },
                )
                self._remember_website(target_dir)
                if port != requested_port:
                    return {
                        "success": True,
                        "message": f"Port {requested_port} was busy, so the website is running at {url}",
                        "url": url,
                    }
                return {"success": True, "message": f"Started local server at {url}", "url": url}
            time.sleep(0.2)

        with self._server_lock:
            server, thread = self._running_servers.pop((str(target_dir), port), (None, None))
        if server is not None:
            try:
                server.shutdown()
                server.server_close()
            except OSError:
                pass
        return {"success": False, "message": "Could not start local server."}

    def run_python_code(self, script_path: str) -> dict:
        path = Path(script_path).resolve()
        workspace_dir = Config.DATA_DIR / "workspace"
        workspace_dir.mkdir(parents=True, exist_ok=True)
        
        try:
            path.relative_to(workspace_dir.resolve())
        except ValueError:
            return {"success": False, "message": "Security error: Script must be inside the workspace directory."}
            
        if not path.exists():
            return {"success": False, "message": f"Script not found: {script_path}"}
            
        try:
            result = subprocess.run(
                ["python", str(path)],
                cwd=str(workspace_dir),
                capture_output=True,
                text=True,
                timeout=10
            )
            output = result.stdout + "\n" + result.stderr
            return {
                "success": result.returncode == 0,
                "message": f"Exit code {result.returncode}\n{output.strip()}"
            }
        except subprocess.TimeoutExpired:
            return {"success": False, "message": "Execution timed out after 10 seconds."}
        except Exception as e:
            return {"success": False, "message": f"Execution error: {e}"}
