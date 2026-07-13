import unittest

from core.planner import TaskPlanner
from core.routing import needs_action_tools


class RoutingTests(unittest.TestCase):
    def test_build_me_a_website_routes_to_actions(self):
        message = "build me a website using cool aple style css about aot if it was modernized"
        self.assertTrue(needs_action_tools(message))

    def test_social_message_stays_in_chat_mode(self):
        self.assertFalse(needs_action_tools("hey nova"))

    def test_custom_website_request_skips_generic_direct_plan(self):
        planner = TaskPlanner(llm=None)
        plan = planner._maybe_build_direct_plan(
            "build me a website using cool apple style css about aot if it was modernized"
        )
        self.assertIsNone(plan)

    def test_simple_website_request_keeps_fast_direct_plan(self):
        planner = TaskPlanner(llm=None)
        plan = planner._maybe_build_direct_plan("make a website about attack on titan and open it")
        self.assertIsNotNone(plan)
        self.assertEqual(plan.steps[0].action, "create_project")

    def test_custom_website_steps_are_reordered_before_opening(self):
        planner = TaskPlanner(llm=None)
        steps = planner._reorder_website_steps(
            [
                planner._tool_calls_to_steps(
                    [
                        {
                            "function": {
                                "name": "create_project",
                                "arguments": '{"project_type":"html_website","project_name":"aot_modern","requirements":"Custom site"}',
                            }
                        },
                        {
                            "function": {
                                "name": "start_server",
                                "arguments": '{"directory_path":"aot_modern","port":8080}',
                            }
                        },
                        {
                            "function": {
                                "name": "open_url",
                                "arguments": '{"url":"http://localhost:8080"}',
                            }
                        },
                        {
                            "function": {
                                "name": "write_file",
                                "arguments": '{"file_path":"aot_modern/index.html","content":"<h1>AOT</h1>"}',
                            }
                        },
                    ]
                )
            ][0]
        )
        self.assertEqual(
            [step.action for step in steps],
            ["create_project", "write_file", "start_server", "open_url"],
        )


if __name__ == "__main__":
    unittest.main()
