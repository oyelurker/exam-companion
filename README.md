<div align="center">

# ✦ Exam Companion

**A lightweight, stealthy, Gemini-powered study & MCQ companion overlay for Windows.**

> ⚠️ **STRICTLY FOR EDUCATIONAL PURPOSES ONLY**
>
> This project is built solely for **personal study, concept verification, practice quizzes, and accessibility**.  
> **Do not** use this tool unfairly, during proctored exams, or in any way that violates your school, college, or platform's academic integrity policies. You are solely responsible for how you use this software.

</div>

---

## ✅ Tested & Verified Platforms

| Platform / Website | Logo | Status | Notes |
| :--- | :---: | :---: | :--- |
| **[thesmartbridge.troven.ai](https://thesmartbridge.troven.ai)** | <img src="https://troven.ai/assets/img/trovenBlackBlueLogo.png" alt="Troven Logo" height="28" /> | 🟢 **Tested & Working** | Verified overlay visibility, taskbar hiding, and screen-capture exclusion. |
| *More platforms coming soon...* | — | 🟡 *Planned* | Additional study & practice portals will be tested and added in future updates. |

---

## ✨ Key Features

- **Google Gemini Vision AI** — Powered by `gemini-3.5-flash-lite` (with `gemini-3.8-flash` & `gemini-3.5-flash` presets and automatic failover).
- **Clean MCQ & Free-Response Output** — Shows a scannable `✓ Answer` followed by a concise 1–2 sentence explanation, and auto-copies to your clipboard.
- **Win32 Stealth Overlay** — Hidden from the Windows Taskbar & Alt+Tab switcher (`WS_EX_TOOLWINDOW` + Win32 owner assignment) and excluded from screen sharing/recording (`WDA_EXCLUDEFROMCAPTURE`).
- **Smooth Rounded UI** — Rounded HUD and rounded Gemini-branded Settings panel with custom sliders and toggle switches.
- **Ghost Mode + Auto-Contrast** (`Ctrl+Q`) — 100% transparent background that adapts text ink (`Light` on dark backgrounds, `Dark` on white pages) automatically or via `Ctrl+I` / `◐`.
- **Click-Through Mode** (`Ctrl+T`) — Lets mouse clicks pass straight through the overlay to the page underneath.
- **Math & Code Mode** (`Ctrl+M`) — Formats math into clean Unicode (`x²`, `≤`, `√(n)`, `O(n log n)`) and preserves code indentation.
- **Panic Wipe** (`Ctrl+Shift+H` or `Pause`) — Instantly hides the HUD, cancels active requests, clears history, and wipes the clipboard.

---

## 🚀 Quick Start (For Students)

### 1. Download the Project
Either click **Code → Download ZIP** on GitHub and extract it, or clone with Git:
```powershell
git clone https://github.com/oyelurker/exam-companion.git
cd exam-companion
```

### 2. Install Python & Dependencies
Make sure **Python 3.10+** is installed ([python.org](https://www.python.org/downloads/) — check **"Add Python to PATH"** during install), then run:
```powershell
pip install -r requirements.txt
```

### 3. Get a Free Gemini API Key
1. Go to [Google AI Studio](https://aistudio.google.com/app/apikey).
2. Sign in with your Google account and click **Create API Key**.
3. Copy the key.

### 4. Launch Exam Companion
- **Normal / Silent Mode** (recommended): Double-click **`run.bat`** (runs with no console window and no taskbar icon).
- **Debug Mode** (shows console logs): Double-click **`dev_debug.bat`**.

### 5. Configure Your API Key
1. Click the **Settings (`⚙` / sliders)** icon on the top bar (or press **`Ctrl+Alt+P`**).
2. Paste your **Gemini API Key** and click **⚡ Test Connection**.
3. Click **Save Settings**.
4. Press **`Alt+S`** (or **`Ctrl+Alt+S`**) and drag over any practice question!

---

## ⌨️ Keyboard & Mouse Shortcuts

### Capture, Solve & Copy
| Action | HUD Shortcut (Focused) | Global Shortcut (Anywhere) |
| :--- | :--- | :--- |
| **Snip Question** | `Alt+S` or click Crop icon | `Ctrl+Alt+S` |
| **Solve Fullscreen** | `Alt+F` or `Ctrl+F` | `Ctrl+Alt+F` |
| **Solve from Clipboard** (`Win+Shift+S` first) | `Ctrl+V` | `Ctrl+Alt+V` |
| **Copy Selection / Entire Output** | `Ctrl+C` (or left-click Copy icon) | `Ctrl+Alt+C` |
| **Copy Entire Output** | `Ctrl+Shift+C` | `Ctrl+Alt+A` |
| **Copy Answer Only** | `Ctrl+1` (or right-click Copy icon) | — |
| **Copy Explanation Only** | `Ctrl+2` / `Ctrl+E` (or middle-click Copy icon) | `Ctrl+Alt+E` |

### Appearance, Stealth & Navigation
| Action | HUD Shortcut (Focused) | Global Shortcut (Anywhere) |
| :--- | :--- | :--- |
| **Toggle Ghost Mode** | `Ctrl+Q` | `Ctrl+Alt+Q` |
| **Switch Ghost Ink (Dark / Light)** | `Ctrl+I` (or click `◐` icon) | `Ctrl+Alt+I` |
| **Decrease Opacity (More Transparent)** | `Ctrl+<` or `Ctrl+Scroll Down` | `Ctrl+Alt+Shift+,` / `Ctrl+Alt+,` |
| **Increase Opacity (Less Transparent)** | `Ctrl+>` or `Ctrl+Scroll Up` | `Ctrl+Alt+Shift+.` / `Ctrl+Alt+.` |
| **Toggle Click-Through** | `Ctrl+T` | `Ctrl+Alt+T` |
| **Toggle Math & Code Mode** | `Ctrl+M` | `Ctrl+Alt+M` |
| **Increase / Decrease Font Size** | `Ctrl++` / `Ctrl+-` (`Ctrl+0` reset) | `Ctrl+Alt+=` / `Ctrl+Alt+-` |
| **Previous / Next History** (up to 20) | `Ctrl+←` / `Ctrl+→` | `Ctrl+Alt+←` / `Ctrl+Alt+→` |
| **Show / Hide Overlay** | — | `Ctrl+Alt+H` |
| **Open Settings** | `Ctrl+,` or `Ctrl+P` | `Ctrl+Alt+P` |
| **Panic Wipe & Hide** | `Ctrl+Shift+H` / `Pause` | `Ctrl+Shift+H` / `Pause` |
| **Close Overlay** | `Esc` or click `✕` | — |

---

## 📁 Project Structure

```text
exam-companion/
├── main.py                  # Entry point (initializes DPI awareness & launches HUD)
├── run.bat                  # Silent launcher (pythonw.exe, no console/taskbar)
├── dev_debug.bat            # Debug launcher (with console output)
├── requirements.txt         # Python dependencies
├── config.example.json      # Default configuration template
├── src/
│   ├── config.py            # Config loader/saver (creates local config.json)
│   ├── stealth.py           # Win32 taskbar removal, capture exclusion, rounded corners
│   ├── capture.py           # Screen region snipping, fullscreen & clipboard capture
│   ├── clipboard.py         # Direct Win32 clipboard set & wipe helpers
│   ├── solver.py            # Gemini Vision solver, JSON parser & math/code formatter
│   └── ui/
│       ├── app.py           # Rounded overlay HUD, vector icons, hotkeys & Ghost Mode
│       └── settings_dialog.py # Rounded Gemini-branded settings modal
└── tests/
    └── test_app.py          # Unit tests
```

---

## 🧪 Running Tests

```powershell
python -m unittest discover -s tests -v
```
