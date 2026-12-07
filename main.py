import sys
from pathlib import Path

ROOT_DIR = str(Path(__file__).resolve().parent)
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

# Import stealth first so Win32 DPI awareness is configured before Tk initializes
import src.stealth  # noqa: F401
from src.ui.app import ExamCompanionApp


def main():
    app = ExamCompanionApp()
    app.run()


if __name__ == "__main__":
    main()
