"""Where the Claude desktop app keeps its settings on Linux (claude_link.config_files for Linux).

$XDG_CONFIG_HOME/Claude/claude_desktop_config.json (~/.config/Claude), where the Linux builds of the Claude app keep
it, as Electron does on Linux. connect() and is_connected() are shared.
"""
from __future__ import annotations

import os
from pathlib import Path


def config_files(home: Path | None = None) -> list[Path]:
    base = Path(home) / ".config" if home else Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return [base / "Claude" / "claude_desktop_config.json"]
