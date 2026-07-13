import unittest

from core.config import Config


class ConfigTests(unittest.TestCase):
    def test_system_prompt_normal_mode(self):
        Config.set_mode("normal")
        prompt = Config.get_system_prompt()
        self.assertIn("NOVA", prompt)
        self.assertNotIn("18+", prompt)

    def test_system_prompt_mature_mode(self):
        Config.set_mode("mature")
        prompt = Config.get_system_prompt()
        self.assertIn("MATURE mode", prompt)
        self.assertIn("consenting adults", prompt)
        Config.set_mode("normal")  # Reset

    def test_mode_switching(self):
        Config.set_mode("normal")
        self.assertEqual(Config.get_mode(), "normal")
        Config.set_mode("mature")
        self.assertEqual(Config.get_mode(), "mature")
        Config.set_mode("normal")


if __name__ == "__main__":
    unittest.main()
