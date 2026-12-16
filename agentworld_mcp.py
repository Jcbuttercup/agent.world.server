#!/usr/bin/env python3
"""Launcher for the Agent World MCP server (works from any working directory)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from agentworld.mcp_server import main
main()
