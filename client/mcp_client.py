"""
MCP Client - Connects to an MCP Server, discovers available tools,
and calls them with parameters.
Phase 3: Basic client with tool discovery.
"""

import asyncio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def discover_and_test_tools():
    """
    Connects to the file_server.py MCP Server, lists all available tools,
    and calls the 'read_file' tool as a test.
    """

    # Step 1: Define how to launch the server
    server_params = StdioServerParameters(
        command="python",
        args=["servers/file_server.py"],
    )

    # Step 2: Open a stdio connection to the server (like opening a phone line)
    async with stdio_client(server_params) as (read_stream, write_stream):

        # Step 3: Create a client session over that connection
        async with ClientSession(read_stream, write_stream) as session:

            # Step 4: Initialize the session (handshake - "hello, I'm ready")
            await session.initialize()
            print("Connected to server successfully!\n")

            # Step 5: Discover available tools (fetch the "menu card")
            tools_response = await session.list_tools()
            print("=== Available Tools ===")
            for tool in tools_response.tools:
                print(f"- Name: {tool.name}")
                print(f"  Description: {tool.description}")
                print(f"  Input Schema: {tool.input_schema}\n")

            # Step 6: Call the 'read_file' tool as a test
            print("=== Calling 'read_file' tool with test.txt ===")
            result = await session.call_tool(
                "read_file",
                arguments={"file_path": "test.txt"}
            )

            # Step 7: Print the result
            for content_block in result.content:
                if content_block.type == "text":
                    print(f"Result: {content_block.text}")


if __name__ == "__main__":
    asyncio.run(discover_and_test_tools())