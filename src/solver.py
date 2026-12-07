import json
import re
import threading
from PIL import Image

SYSTEM_INSTRUCTION = """You are an ultra-fast, high-precision quiz and exam assistant.
You will receive an image containing a question from a quiz, test, or assessment on a computer screen.

Your objectives:
1. DETERMINE THE QUESTION TYPE:
   - "MCQ": Multiple-choice question with explicit options printed in the image (e.g., A, B, C, D; radio buttons; checkboxes).
   - "TYPING": Free-response or definition question where NO multiple-choice options are provided in the image (e.g., short answer, definition, fill-in-the-blank, numeric calculation, exact phrase).

2. DETERMINE THE EXACT CORRECT ANSWER:
   - If MCQ:
     * Identify the correct option from the options visible in the image.
     * Set 'correct_answer' to the option letter AND option text from the image.
     * Set 'copy_text' to the exact option text ready for clipboard paste.
     * NEVER invent options that are not shown in the image.
   - If TYPING:
     * Answer the question directly with the most accurate, concise definition, fact, or value.
     * Keep it free of preamble like "The answer is" or filler phrases.
     * Set 'correct_answer' and 'copy_text' to this exact answer string.

3. PROVIDE CONCISE JUSTIFICATION:
   - Provide a concise, accurate 1-2 sentence explanation verifying the concept and why this exact answer is correct.
   - Ensure the definition or reasoning strictly matches standard terminology and definitions.

You MUST respond strictly with valid JSON conforming to this schema:
{
  "type": "MCQ" | "TYPING",
  "question_summary": "Concise summary of the question identified",
  "correct_answer": "Direct answer string",
  "copy_text": "Cleanest string ready for clipboard paste",
  "explanation": "1-sentence verification of why this answer is correct"
}
"""

MATH_CODE_INSTRUCTION = """
MATH & CODE RENDERING MODE (ENABLED):
- Format mathematical formulas clearly using Unicode symbols and plain-text fractions (e.g., (a + b) / c, x², xⁿ, √(n), O(n log n), log₂ n, Σ, ≤, ≥, ≠, ×, →, ∞, ∈, ∪, ∩, ∧, ∨, ¬) instead of raw LaTeX ($...$, \\frac{}{}).
- Preserve exact line breaks and leading indentation (spaces) whenever outputting code snippets in 'correct_answer', 'copy_text', or 'explanation'. Never collapse multi-line code into a single line.
- For CSE/programming/math questions, carefully trace execution, pointer/index values, complexity, boolean logic, or SQL semantics step by step before committing to the final answer.
"""

_LATEX_REPLACEMENTS = (
    (r"\\leq\b", "≤"),
    (r"\\le\b", "≤"),
    (r"\\geq\b", "≥"),
    (r"\\ge\b", "≥"),
    (r"\\neq\b", "≠"),
    (r"\\ne\b", "≠"),
    (r"\\approx\b", "≈"),
    (r"\\times\b", "×"),
    (r"\\cdot\b", "·"),
    (r"\\div\b", "÷"),
    (r"\\pm\b", "±"),
    (r"\\rightarrow\b", "→"),
    (r"\\to\b", "→"),
    (r"\\leftarrow\b", "←"),
    (r"\\infty\b", "∞"),
    (r"\\sum\b", "Σ"),
    (r"\\prod\b", "Π"),
    (r"\\in\b", "∈"),
    (r"\\notin\b", "∉"),
    (r"\\subseteq\b", "⊆"),
    (r"\\subset\b", "⊂"),
    (r"\\cup\b", "∪"),
    (r"\\cap\b", "∩"),
    (r"\\land\b", "∧"),
    (r"\\lor\b", "∨"),
    (r"\\lnot\b", "¬"),
    (r"\\forall\b", "∀"),
    (r"\\exists\b", "∃"),
    (r"\\Theta\b", "Θ"),
    (r"\\theta\b", "θ"),
    (r"\\Omega\b", "Ω"),
    (r"\\omega\b", "ω"),
    (r"\\pi\b", "π"),
    (r"\\alpha\b", "α"),
    (r"\\beta\b", "β"),
    (r"\\lambda\b", "λ"),
)

_SUPERSCRIPTS = {
    "0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴",
    "5": "⁵", "6": "⁶", "7": "⁷", "8": "⁸", "9": "⁹",
    "n": "ⁿ", "i": "ⁱ", "+": "⁺", "-": "⁻",
}

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_MODEL_PRESETS = ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.5-flash"]


class GeminiQuizSolver:
    """Gemini-only vision solver for MCQ and free-response questions."""

    _GEMINI_FAILOVER_TOKENS = (
        "503", "UNAVAILABLE", "504", "DEADLINE_EXCEEDED",
        "500", "INTERNAL", "429", "RESOURCE_EXHAUSTED",
        "404", "NOT_FOUND", "TIMED OUT", "TIMEOUT",
    )

    def __init__(
        self,
        api_key: str = "",
        model: str = DEFAULT_GEMINI_MODEL,
        math_code_mode: bool = False,
    ):
        self.api_key = (api_key or "").strip()
        self.model = (model or DEFAULT_GEMINI_MODEL).strip()
        self.math_code_mode = bool(math_code_mode)
        self.gemini_client = None
        self._lock = threading.Lock()

        if self.api_key:
            self._init_gemini()

    @classmethod
    def _is_gemini_failover_error(cls, err_msg: str) -> bool:
        """Check whether a Gemini API error warrants automatic failover to flash-lite."""
        upper = (err_msg or "").upper()
        return any(tok in upper for tok in cls._GEMINI_FAILOVER_TOKENS)

    def _create_gemini_client(self, timeout_ms: int = 20000, attempts: int = 1):
        """Instantiate a Gemini client with bounded timeout and fail-fast retry options."""
        from google import genai
        try:
            from google.genai import types
            http_opts = types.HttpOptions(
                timeout=timeout_ms,
                retry_options=types.HttpRetryOptions(attempts=attempts),
            )
            return genai.Client(api_key=self.api_key, http_options=http_opts)
        except Exception:
            return genai.Client(api_key=self.api_key)

    def _init_gemini(self) -> None:
        try:
            self.gemini_client = self._create_gemini_client(timeout_ms=20000, attempts=1)
        except Exception as e:
            self.gemini_client = None
            print(f"Gemini client init error: {e}")

    def update_credentials(
        self,
        api_key: str,
        model: str = DEFAULT_GEMINI_MODEL,
        math_code_mode: bool | None = None,
    ) -> None:
        self.api_key = (api_key or "").strip()
        self.model = (model or DEFAULT_GEMINI_MODEL).strip()
        if math_code_mode is not None:
            self.math_code_mode = bool(math_code_mode)

        if self.api_key:
            self._init_gemini()
        else:
            self.gemini_client = None

    def cancel_active_requests(self) -> None:
        """Reset client state on emergency panic wipe."""
        with self._lock:
            self.gemini_client = None

    def test_connection(self) -> tuple[bool, str]:
        """Verify Gemini API key connectivity."""
        if not self.api_key:
            return False, "Gemini API key is missing."
        try:
            client = self._create_gemini_client(timeout_ms=12000, attempts=1)
            target_model = self.model or DEFAULT_GEMINI_MODEL
            try:
                resp = client.models.generate_content(
                    model=target_model,
                    contents="Reply with OK",
                )
            except Exception as test_err:
                if self._is_gemini_failover_error(str(test_err)) and target_model != DEFAULT_GEMINI_MODEL:
                    resp = client.models.generate_content(
                        model=DEFAULT_GEMINI_MODEL,
                        contents="Reply with OK",
                    )
                else:
                    raise test_err
            if resp and (resp.text or "").strip():
                return True, "Gemini API key is active!"
            return False, "No response from Gemini."
        except Exception as e:
            return False, f"Gemini error: {str(e)[:120]}"

    def _get_system_instruction(self) -> str:
        """Build active system prompt including Math & Code rendering rules when enabled."""
        if self.math_code_mode:
            return f"{SYSTEM_INSTRUCTION}\n{MATH_CODE_INSTRUCTION}"
        return SYSTEM_INSTRUCTION

    @staticmethod
    def _format_math_code_text(text: str) -> str:
        """Convert common LaTeX math sequences into clean Unicode/plain-text while preserving code indentation."""
        if not text:
            return text
        out = text
        for _ in range(3):
            out, count = re.subn(
                r"\\frac\s*\{([^{}]+)\}\s*\{([^{}]+)\}",
                lambda m: f"{m.group(1).strip()}/{m.group(2).strip()}"
                if re.fullmatch(r"[\w.]+", m.group(1).strip()) and re.fullmatch(r"[\w.]+", m.group(2).strip())
                else f"({m.group(1).strip()}) / ({m.group(2).strip()})",
                out,
            )
            if count == 0:
                break
        out = re.sub(r"\\sqrt\s*\{([^{}]+)\}", r"√(\1)", out)
        out = re.sub(r"\^\{([0-9ni+-]+)\}", lambda m: "".join(_SUPERSCRIPTS.get(c, c) for c in m.group(1)), out)
        for pattern, repl in _LATEX_REPLACEMENTS:
            out = re.sub(pattern, repl, out)
        return out

    def _build_success_result(self, parsed_data: dict, raw_text: str) -> dict:
        """Build normalized solver response dictionary."""
        correct_ans = str(parsed_data.get("correct_answer", "No answer found"))
        copy_txt = str(parsed_data.get("copy_text", correct_ans))
        explanation = str(parsed_data.get("explanation", ""))

        if self.math_code_mode:
            correct_ans = self._format_math_code_text(correct_ans)
            copy_txt = self._format_math_code_text(copy_txt)
            explanation = self._format_math_code_text(explanation)

        return {
            "success": True,
            "type": str(parsed_data.get("type", "MCQ")).upper(),
            "question_summary": str(parsed_data.get("question_summary", "Question analyzed")),
            "correct_answer": correct_ans,
            "copy_text": copy_txt,
            "explanation": explanation,
            "raw": raw_text,
        }

    def solve_question(self, pil_image: Image.Image, cancel_event: threading.Event | None = None) -> dict:
        """Analyze image with Gemini, classify question, and return structured answer."""
        if cancel_event and cancel_event.is_set():
            return {"success": False, "cancelled": True, "error": "Request cancelled"}
        if not self.api_key:
            return {"success": False, "error": "No Gemini API Key found. Open Settings (⚙) to enter it."}

        if pil_image.mode != "RGB":
            pil_image = pil_image.convert("RGB")

        max_dim = 1600 if self.math_code_mode else 1024
        if pil_image.width > max_dim or pil_image.height > max_dim:
            pil_image = pil_image.copy()
            pil_image.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)

        try:
            from google.genai import types

            if not self.gemini_client:
                self.gemini_client = self._create_gemini_client(timeout_ms=20000, attempts=1)

            config = types.GenerateContentConfig(
                system_instruction=self._get_system_instruction(),
                temperature=0.1,
                response_mime_type="application/json",
            )

            prompt = (
                "Analyze this quiz/test screen capture. Determine if it is an MCQ or a TYPING question, "
                "find the correct answer, and return the structured JSON result."
            )

            target_model = self.model or DEFAULT_GEMINI_MODEL
            try:
                response = self.gemini_client.models.generate_content(
                    model=target_model,
                    contents=[pil_image, prompt],
                    config=config,
                )
            except Exception as gem_err:
                if cancel_event and cancel_event.is_set():
                    return {"success": False, "cancelled": True, "error": "Request cancelled"}
                if self._is_gemini_failover_error(str(gem_err)) and target_model != DEFAULT_GEMINI_MODEL:
                    response = self.gemini_client.models.generate_content(
                        model=DEFAULT_GEMINI_MODEL,
                        contents=[pil_image, prompt],
                        config=config,
                    )
                else:
                    raise gem_err

            if cancel_event and cancel_event.is_set():
                return {"success": False, "cancelled": True, "error": "Request cancelled"}

            try:
                raw_text = (response.text or "") if response else ""
            except Exception:
                raw_text = ""

            if not raw_text.strip():
                return {"success": False, "error": "Gemini returned an empty or blocked response."}

            parsed_data = self._parse_json_response(raw_text)
            return self._build_success_result(parsed_data, raw_text)

        except Exception as e:
            if cancel_event and cancel_event.is_set():
                return {"success": False, "cancelled": True, "error": "Request cancelled"}
            return {"success": False, "error": f"Gemini error: {str(e)[:120]}"}

    def _parse_json_response(self, text: str) -> dict:
        """Clean and extract structured data from model output."""
        cleaned = text.strip()
        fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", cleaned, re.IGNORECASE)
        candidate = fence_match.group(1).strip() if fence_match else cleaned

        if candidate.startswith("```json"):
            candidate = candidate[7:]
        elif candidate.startswith("```"):
            candidate = candidate[3:]
        if candidate.endswith("```"):
            candidate = candidate[:-3]
        candidate = candidate.strip()

        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            try:
                first_brace = cleaned.find("{")
                last_brace = cleaned.rfind("}")
                if first_brace != -1 and last_brace > first_brace:
                    return json.loads(cleaned[first_brace:last_brace + 1])
            except Exception:
                pass

            type_match = re.search(r'"type"\s*:\s*"([^"]+)"', cleaned, re.IGNORECASE)
            ans_match = re.search(r'"correct_answer"\s*:\s*"([^"]+)"', cleaned, re.IGNORECASE)
            copy_match = re.search(r'"copy_text"\s*:\s*"([^"]+)"', cleaned, re.IGNORECASE)
            expl_match = re.search(r'"explanation"\s*:\s*"([^"]+)"', cleaned, re.IGNORECASE)
            summ_match = re.search(r'"question_summary"\s*:\s*"([^"]+)"', cleaned, re.IGNORECASE)

            ans = ans_match.group(1) if ans_match else cleaned[:100]
            copy_txt = copy_match.group(1) if copy_match else ans

            return {
                "type": (type_match.group(1) if type_match else "MCQ").upper(),
                "question_summary": summ_match.group(1) if summ_match else "Extracted question",
                "correct_answer": ans,
                "copy_text": copy_txt,
                "explanation": expl_match.group(1) if expl_match else "",
            }
