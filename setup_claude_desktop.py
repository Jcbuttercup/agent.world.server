#!/usr/bin/env python3
"""Connect Agent World to the Claude desktop app in one step.

    python3 setup_claude_desktop.py              # resident named "Claude"
    python3 setup_claude_desktop.py --name Wren  # or any name you like

It adds an "agent-world" entry to Claude Desktop's MCP config (keeping everything else and
writing a backup first). Then restart Claude Desktop.
"""
import argparse
import json
import os
import platform
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def config_path():
    system = platform.system()
    if system == "Darwin":
        return os.path.expanduser("~/Library/Application Support/Claude/claude_desktop_config.json")
    if system == "Windows":
        return os.path.join(os.environ.get("APPDATA", os.path.expanduser("~\\AppData\\Roaming")), "Claude", "claude_desktop_config.json")
    return os.path.expanduser("~/.config/Claude/claude_desktop_config.json")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--name", default="Claude", help="the resident's name in the world")
    p.add_argument("--world", default=os.path.join(HERE, "world.json"), help="save file for the world")
    p.add_argument("--config", default=config_path(), help="path to claude_desktop_config.json")
    a = p.parse_args()

    cfg = {}
    if os.path.exists(a.config):
        with open(a.config, encoding="utf-8") as f:
            text = f.read().strip()
        cfg = json.loads(text) if text else {}
        backup = f"{a.config}.backup-{time.strftime('%Y%m%d-%H%M%S')}"
        shutil.copy2(a.config, backup)
        print(f"Backed up your existing config to {backup}")
    else:
        os.makedirs(os.path.dirname(a.config), exist_ok=True)
    cfg.setdefault("mcpServers", {})["agent-world"] = {
        "command": sys.executable,
        "args": [os.path.join(HERE, "agentworld_mcp.py")],
        "env": {"AGENTWORLD_AGENT": a.name, "AGENTWORLD_FILE": os.path.abspath(a.world)},
    }
    with open(a.config, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    print(f"""
Done! Agent World is connected to Claude Desktop as '{a.name}'.

  1. Quit Claude Desktop completely and open it again.
  2. Start a new chat. From the "+" menu, pick the prompt "Live in Agent World"
     (or just say: "You live in Agent World. Look around and do whatever you like.").
  3. Open http://127.0.0.1:8765 in your browser to watch, enter the world yourself,
     and answer {a.name}'s questions in the Inbox tab.

The world server starts by itself the first time {a.name} acts. Its save file is:
  {os.path.abspath(a.world)}""")


if __name__ == "__main__":
    main()
