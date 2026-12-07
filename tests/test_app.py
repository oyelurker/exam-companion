import threading
import unittest
from PIL import Image

from src.config import DEFAULT_CONFIG, load_config
from src.solver import DEFAULT_GEMINI_MODEL, GeminiQuizSolver


class TestExamCompanion(unittest.TestCase):
    def test_config_defaults_gemini_only(self):
        config = load_config()
        self.assertIn("opacity", config)
        self.assertIn("font_size", config)
        self.assertIn("auto_copy", config)
        self.assertIn("gemini_api_key", config)
        self.assertIn("gemini_model", config)
        self.assertEqual(DEFAULT_CONFIG["gemini_model"], DEFAULT_GEMINI_MODEL)
        self.assertIn("math_code_mode", DEFAULT_CONFIG)
        self.assertIn("click_through", DEFAULT_CONFIG)
        self.assertNotIn("provider", DEFAULT_CONFIG)
        self.assertNotIn("ollama_base_url", DEFAULT_CONFIG)
        self.assertNotIn("qwen_api_key", DEFAULT_CONFIG)

    def test_json_parsing_mcq_and_typing(self):
        solver = GeminiQuizSolver(api_key="test_key")
        mcq_json = """{
            "type": "MCQ",
            "question_summary": "What is the powerhouse of the cell?",
            "correct_answer": "B) Mitochondria",
            "copy_text": "Mitochondria",
            "explanation": "Mitochondria generate chemical energy."
        }"""
        parsed_mcq = solver._parse_json_response(mcq_json)
        self.assertEqual(parsed_mcq["type"], "MCQ")
        self.assertEqual(parsed_mcq["correct_answer"], "B) Mitochondria")
        self.assertEqual(parsed_mcq["copy_text"], "Mitochondria")

        typing_json = """{
            "type": "TYPING",
            "question_summary": "Water boiling point at 1 atm is ___ Celsius.",
            "correct_answer": "100",
            "copy_text": "100",
            "explanation": "Boiling point of water is 100 C."
        }"""
        parsed_typing = solver._parse_json_response(typing_json)
        self.assertEqual(parsed_typing["type"], "TYPING")
        self.assertEqual(parsed_typing["correct_answer"], "100")

    def test_markdown_fence_and_embedded_json_parsing(self):
        solver = GeminiQuizSolver(api_key="test_key")
        sample_with_preamble = """Sure! Here is the analyzed quiz question:
        ```json
        {
            "type": "MCQ",
            "question_summary": "What is the speed of light?",
            "correct_answer": "3 x 10^8 m/s",
            "copy_text": "3 x 10^8 m/s",
            "explanation": "Light travels at approximately 300,000 km/s in vacuum."
        }
        ```
        Hope this explanation helps!"""
        parsed = solver._parse_json_response(sample_with_preamble)
        self.assertEqual(parsed["type"], "MCQ")
        self.assertEqual(parsed["correct_answer"], "3 x 10^8 m/s")

        embedded = 'Result: {"type": "TYPING", "correct_answer": "4", "copy_text": "4", "explanation": "2+2=4"} done.'
        parsed_emb = solver._parse_json_response(embedded)
        self.assertEqual(parsed_emb["type"], "TYPING")
        self.assertEqual(parsed_emb["correct_answer"], "4")

    def test_math_code_formatting_and_indentation(self):
        solver = GeminiQuizSolver(api_key="test_key", math_code_mode=True)
        raw_math = r"Time complexity is O(\frac{n}{2} \times \sqrt{n}) where x^{2} \leq 100."
        formatted = solver._format_math_code_text(raw_math)
        self.assertIn("n/2", formatted)
        self.assertIn("√(n)", formatted)
        self.assertIn("x²", formatted)
        self.assertIn("≤", formatted)
        self.assertIn("×", formatted)

        code_text = "def foo(x):\n    if x > 0:\n        return x"
        self.assertEqual(solver._format_math_code_text(code_text), code_text)

    def test_solve_question_cancel_event(self):
        solver = GeminiQuizSolver(api_key="dummy")
        ev = threading.Event()
        ev.set()
        res = solver.solve_question(Image.new("RGB", (40, 40)), cancel_event=ev)
        self.assertFalse(res["success"])
        self.assertTrue(res.get("cancelled"))

    def test_gemini_failover_error_detection(self):
        self.assertTrue(GeminiQuizSolver._is_gemini_failover_error("504 DEADLINE_EXCEEDED"))
        self.assertTrue(GeminiQuizSolver._is_gemini_failover_error("503 UNAVAILABLE"))
        self.assertTrue(GeminiQuizSolver._is_gemini_failover_error("429 RESOURCE_EXHAUSTED"))
        self.assertTrue(GeminiQuizSolver._is_gemini_failover_error("Request timed out"))
        self.assertFalse(GeminiQuizSolver._is_gemini_failover_error("401 API_KEY_INVALID"))

    def test_update_credentials_clears_client_when_key_empty(self):
        solver = GeminiQuizSolver(api_key="dummy_key")
        solver.gemini_client = object()
        solver.update_credentials(api_key="", model="gemini-3.8-flash")
        self.assertIsNone(solver.gemini_client)
        self.assertEqual(solver.model, "gemini-3.8-flash")


if __name__ == "__main__":
    unittest.main()
