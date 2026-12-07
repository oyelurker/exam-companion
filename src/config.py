import json
import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = ROOT_DIR / "config.json"

DEFAULT_CONFIG = {
    "gemini_api_key": "",
    "gemini_model": "gemini-3.5-flash-lite",
    "opacity": 0.50,
    "font_size": 8,
    "auto_copy": True,
    "always_on_top": True,
    "glass_mode": False,
    "ghost_dark_text": False,
    "ghost_auto_contrast": True,
    "hide_from_taskbar": True,
    "click_through": False,
    "math_code_mode": False,
    "global_hotkey_enabled": True,
    "window_x": 120,
    "window_y": 120,
    "window_width": 200,
    "window_height": 200,
}


def load_config() -> dict:
    """Load configuration from config.json with environment variable fallback for Gemini API key."""
    config = DEFAULT_CONFIG.copy()
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
                if isinstance(saved, dict):
                    config.update(saved)
        except Exception as e:
            print(f"Error loading config: {e}")

    if not config.get("gemini_api_key"):
        config["gemini_api_key"] = os.environ.get("GEMINI_API_KEY", "")
    if not config.get("gemini_model"):
        config["gemini_model"] = DEFAULT_CONFIG["gemini_model"]

    return config


def save_config(config: dict) -> bool:
    """Save configuration dictionary to config.json."""
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(config, f, indent=2)
        return True
    except Exception as e:
        print(f"Error saving config: {e}")
        return False
