# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Convenience launcher for the standalone web server.

Run ``python run_web.py`` or ``python -m server``. Both start the same
Qt-free web server without opening the desktop app.
"""

from server.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main())
