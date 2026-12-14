"""
Integration test: Verifies the full MCP Client -> file_server.py -> Tool ->
Result pipeline over stdio using the dedicated TOOL_DATA_ROOT directory.
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


@pytest.fixture
def isolated_data_dir(tmp_path):
    data_dir = tmp_path / "demo_data"
    data_dir.mkdir()
    sample = data_dir / "integration_note.txt"
    sample.write_text("Integration test content", encoding="utf-8")
    return data_dir, sample


def _server_params(data_dir):
    env = dict(os.environ)
    env["TOOL_DATA_ROOT"] = str(data_dir)
    return StdioServerParameters(
        command=sys.executable,
        args=["servers/file_server.py"],
        env=env,
    )


async def test_read_file_tool_returns_correct_content(isolated_data_dir):
    data_dir, sample = isolated_data_dir
    async with stdio_client(_server_params(data_dir)) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()

            result = await session.call_tool(
                "read_file",
                arguments={"file_path": sample.name},
            )
            result_text = "".join(
                block.text for block in result.content if block.type == "text"
            )
            assert "Integration test content" in result_text


async def test_read_file_tool_handles_missing_file(isolated_data_dir):
    data_dir, _ = isolated_data_dir
    async with stdio_client(_server_params(data_dir)) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()

            result = await session.call_tool(
                "read_file",
                arguments={"file_path": "this_file_does_not_exist_12345.txt"},
            )
            result_text = "".join(
                block.text for block in result.content if block.type == "text"
            )
            assert "Error" in result_text
            assert "not found" in result_text.lower()


async def test_path_traversal_is_blocked(isolated_data_dir):
    data_dir, _ = isolated_data_dir
    async with stdio_client(_server_params(data_dir)) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()

            result = await session.call_tool(
                "read_file",
                arguments={"file_path": "../../../../Windows/win.ini"},
            )
            result_text = "".join(
                block.text for block in result.content if block.type == "text"
            )
            assert "Access denied" in result_text
