import tempfile
import unittest
from pathlib import Path
from urllib.request import urlopen

from agents.file_agent import FileAgent
from core.planner import TaskPlanner, TaskStep
from execution.executor import ExecutionEngine


class WebsiteFlowTests(unittest.TestCase):
    def test_start_server_serves_site_from_current_process(self):
        agent = FileAgent()

        with tempfile.TemporaryDirectory() as tmpdir:
            site_dir = Path(tmpdir)
            (site_dir / "index.html").write_text(
                "<!DOCTYPE html><title>NOVA Test</title><h1>Hello from NOVA</h1>",
                encoding="utf-8",
            )

            port = agent._find_available_port(8140)
            self.assertIsNotNone(port)

            result = agent.start_server(str(site_dir), int(port))
            self.assertTrue(result["success"], result.get("message"))
            self.assertIn(f":{port}/index.html", result["url"])

            with urlopen(result["url"], timeout=5) as response:
                html = response.read().decode("utf-8")
            self.assertIn("Hello from NOVA", html)

            key = (str(site_dir.resolve(strict=False)), int(port))
            with agent._server_lock:
                server_info = agent._running_servers.pop(key, None)
            if server_info:
                server, thread = server_info
                server.shutdown()
                server.server_close()

    def test_direct_website_plan_uses_last_url_placeholder(self):
        planner = TaskPlanner(llm=None)
        plan = planner._maybe_build_direct_plan(
            "make a website about attack on titan and open it"
        )
        self.assertIsNotNone(plan)
        self.assertEqual(plan.steps[-1].action, "open_url")
        self.assertEqual(plan.steps[-1].params["url"], "__last_url__")

    def test_executor_opens_last_server_url_placeholder(self):
        engine = ExecutionEngine()
        engine._runtime_state["last_url"] = "http://127.0.0.1:8123/index.html"

        captured = {}

        def fake_open_url(url: str):
            captured["url"] = url
            return {"success": True, "message": f"Opened {url}"}

        engine._web.open_url = fake_open_url

        result = engine._execute_step(
            TaskStep(action="open_url", params={"url": "__last_url__"})
        )

        self.assertTrue(result["success"])
        self.assertEqual(captured["url"], "http://127.0.0.1:8123/index.html")

    def test_executor_rebases_relative_write_path_to_last_project(self):
        engine = ExecutionEngine()
        engine._runtime_state["last_project_path"] = r"C:\Users\Gagnesh\Desktop\aot_modern"

        captured = {}

        def fake_write_file(file_path: str, content: str):
            captured["file_path"] = file_path
            captured["content"] = content
            return {"success": True, "message": "saved"}

        engine._files.write_file = fake_write_file

        result = engine._execute_step(
            TaskStep(
                action="write_file",
                params={"file_path": "aot_modern/index.html", "content": "<h1>Test</h1>"},
            )
        )

        self.assertTrue(result["success"])
        self.assertEqual(
            captured["file_path"],
            r"C:\Users\Gagnesh\Desktop\aot_modern\index.html",
        )

    def test_executor_rebases_relative_server_directory_to_last_project(self):
        engine = ExecutionEngine()
        engine._runtime_state["last_project_path"] = r"C:\Users\Gagnesh\Desktop\aot_modern"

        captured = {}

        def fake_start_server(directory_path: str, port: int):
            captured["directory_path"] = directory_path
            captured["port"] = port
            return {
                "success": True,
                "message": "started",
                "url": f"http://127.0.0.1:{port}/index.html",
            }

        engine._files.start_server = fake_start_server

        result = engine._execute_step(
            TaskStep(action="start_server", params={"directory_path": "aot_modern", "port": 8080})
        )

        self.assertTrue(result["success"])
        self.assertEqual(
            captured["directory_path"],
            r"C:\Users\Gagnesh\Desktop\aot_modern",
        )

    def test_executor_prefers_actual_last_local_url(self):
        engine = ExecutionEngine()
        engine._runtime_state["last_url"] = "http://127.0.0.1:8099/index.html"

        captured = {}

        def fake_open_url(url: str):
            captured["url"] = url
            return {"success": True, "message": f"Opened {url}"}

        engine._web.open_url = fake_open_url

        result = engine._execute_step(
            TaskStep(action="open_url", params={"url": "http://localhost:8080"})
        )

        self.assertTrue(result["success"])
        self.assertEqual(captured["url"], "http://127.0.0.1:8099/index.html")

    def test_planner_recovers_printed_json_tool_payloads(self):
        planner = TaskPlanner(llm=None)
        content = """
{"type":"function","name":"create_project","parameters":{"project_type":"html_website","project_name":"attack_on_titan","requirements":"A website about Attack on Titan"}}
{"type":"function","name":"open_url","parameters":{"url":"http://localhost/attack_on_titan"}}
"""
        steps = planner._parse_text_tool_calls(content)

        self.assertEqual([step.action for step in steps], ["create_project", "open_url"])
        self.assertEqual(steps[0].params["project_name"], "attack_on_titan")
        self.assertEqual(steps[1].params["url"], "http://localhost/attack_on_titan")


if __name__ == "__main__":
    unittest.main()
