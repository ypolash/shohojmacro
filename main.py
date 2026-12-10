"""
Shohoj Macro - Master Entry Point
Developed by Polash Khan (ypolash2)
"""

import sys
import ctypes
import os

# Ensure project root is in sys.path
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from shohoj_macro.gui.web_app import run_web_studio
from shohoj_macro.version import __app_name__, __version__, __author__


import traceback
import threading
import time

def _setup_crash_logger():
    """Captures any unhandled thread or process exceptions to crash.log."""
    def _handle_exception(exc_type, exc_value, exc_traceback):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
            return

        err_lines = traceback.format_exception(exc_type, exc_value, exc_traceback)
        err_msg = "".join(err_lines)
        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
        log_entry = f"\n{'='*60}\n[{timestamp}] UNHANDLED EXCEPTION:\n{err_msg}{'='*60}\n"
        print(log_entry, file=sys.stderr)

        # Write to working directory
        try:
            with open("crash.log", "a", encoding="utf-8") as f:
                f.write(log_entry)
        except Exception:
            pass

        # Write to APPDATA directory
        try:
            app_data = os.path.join(os.getenv("APPDATA", os.path.expanduser("~")), "ShohojMacro")
            os.makedirs(app_data, exist_ok=True)
            with open(os.path.join(app_data, "crash.log"), "a", encoding="utf-8") as f:
                f.write(log_entry)
        except Exception:
            pass

    sys.excepthook = _handle_exception
    threading.excepthook = lambda args: _handle_exception(args.exc_type, args.exc_value, args.exc_traceback)


def is_admin() -> bool:
    """Checks if running with Administrator privileges."""
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False


def main():
    _setup_crash_logger()
    print(f"==================================================")
    print(f"  {__app_name__} v{__version__}")
    print(f"  Developed by {__author__} (ypolash2)")
    print(f"  Admin Mode: {'Elevated (Full Access)' if is_admin() else 'User Mode'}")
    print(f"==================================================")

    if "--legacy" in sys.argv:
        from shohoj_macro.gui.app import ShohojMacroStudio
        app = ShohojMacroStudio()
        app.mainloop()
    else:
        run_web_studio()


if __name__ == "__main__":
    main()
