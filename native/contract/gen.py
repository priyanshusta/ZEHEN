"""Writes mcp.json, what zehen-mcp.exe answers before the ZEHEN app is up (initialize, tools/list), from zehen.py
itself. Run it after changing VERSION, MCP_TOOLS or MCP_SKILL, then rebuild: python native/contract/gen.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import zehen  # noqa: E402

Path(__file__).with_name("mcp.json").write_bytes(zehen.mcp_contract())
