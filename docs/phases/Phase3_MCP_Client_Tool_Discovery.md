# Phase 3: MCP Client Build + Tool Discovery

**Project:** MCP Server + Tool Calling Agent
**Status:** ✅ Complete
**Date:** August 2026

---

## 1. Summary - Andha Phase-la Enna Pannoam

Phase 3-la namma **own MCP Client** build pண்ணோம் (MCP Inspector-ஐ replace pண்ணி) — idhு program-மேட்டிக்கே server-ஐ connect pண்ணி, available tools-ஐ dynamically discover pண்ணி, oru tool-ஐ call pண்ணி result vாங்கும்.

1. `client/mcp_client.py` file create pண்ணோம்
2. `StdioServerParameters` vaзhi "எந்த server-ஐ, eppadi launch pண்ணனும்" nu specify pண்ணோம்
3. `stdio_client()` vaзhi server process-ஐ launch pண்ணி, input/output "phone line" open pண்ணோம்
4. `ClientSession` create pண்ணி, `.initialize()` vaзhi handshake pண்ணோம்
5. `session.list_tools()` vaзhi server-la available irukura tools-ஐ **dynamically fetch** pண்ணோம் (Tool Discovery — hardcode இல்ல)
6. `session.call_tool(name, arguments)` vaзhi `read_file` tool-ஐ call pண்ணி, result vாங்கி print pண்ணோம்
7. `AttributeError` (camelCase vs snake_case field name) troubleshoot pண்ணி fix pண்ணோம்

**Concept Recap (Analogy):** MCP Client = Waiter. `list_tools()` = "menu card kேட்குது". `call_tool()` = "specific dish order pண்ணுthу, parameters-oடா". Idhே dhaan future-ல (Phase 4) LLM Agent-oda "hands and legs" aga velai seyyum — LLM decide pண்ணும் "எந்த tool venum" nு, client dhaan actual-ah adha execute pண்ணும்.

---

## 2. Errors Faced & How We Solved Them

### Error 1: `AttributeError: 'Tool' object has no attribute 'inputSchema'. Did you mean: 'input_schema'?`

**Full Error Context:**
```
File "D:\project\mcp-tool-calling-agent\client\mcp_client.py", line 41, in discover_and_test_tools
    print(f"  Input Schema: {tool.inputSchema}\n")
File "...\pydantic\main.py", line 1042, in __getattr__
    raise AttributeError(...)
AttributeError: 'Tool' object has no attribute 'inputSchema'. Did you mean: 'input_schema'?
```

**Root Cause:**
Namma code-ல `tool.inputSchema` (camelCase) nு ezhுdiruந்தோம் — idhு MCP protocol-oda raw JSON spec-la irukura field name (JSON convention camelCase use pண்ணுthу). Aana Python SDK (`mcp` v2.0.0), idha internally **Python-style snake_case** (`input_schema`) nு convert pண்ணி expose pண்ணுthу — idhு Python coding convention (PEP 8) follow pண்ணுவதற்காக.

**Analogy:** Menu card-ல "Price" nு column English-ல print aаgி இருக்கு, aana namma "Cost" nு column tேடினோம் — same data dhaan, column name mattum vேறா.

**Fix:**
```python
# OLD (wrong - JSON/camelCase style):
print(f"  Input Schema: {tool.inputSchema}\n")

# NEW (correct - Python SDK snake_case style):
print(f"  Input Schema: {tool.input_schema}\n")
```

**📌 Future Reference:** MCP Python SDK-ல, ella object attributes-ஐயும் **snake_case**-ல dhaan access pண்ணனும் (даun object attribute mismatch aana, Python error message-லேயே "Did you mean: '...'" nு correct name suggest pண்ணுm — adha கவனிக்கவும்).

---

## 3. Final Working Code — `client/mcp_client.py`

```python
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
```

---

## 4. Final Working Commands (Reference)

```cmd
:: Create client file
type nul > client\mcp_client.py
notepad client\mcp_client.py

:: Syntax check
python -m py_compile client\mcp_client.py

:: Ensure test file exists
echo Hello MCP World > test.txt

:: Run the client (this launches the server automatically - no need to run server separately)
python client\mcp_client.py
```

⚠️ **Important:** Client script run pண்ணும்போது, adhே `StdioServerParameters`-ல specify pண்ண server-ஐ **automatically launch** pண்ணிடும். Adhுனா separate-ah `python servers\file_server.py` run pண்ண venam.

---

## 5. Verified Output

```
Connected to server successfully!

=== Available Tools ===
- Name: read_file
  Description: Reads the content of a text file and returns it as a string.

    Args:
        file_path: The full or relative path to the file to read.

    Returns:
        The content of the file as a string, or an error message if the file
        cannot be read.

  Input Schema: {'properties': {'file_path': {'title': 'File Path', 'type': 'string'}}, 'required': ['file_path'], 'type': 'object', 'title': 'read_fileArguments'}

=== Calling 'read_file' tool with test.txt ===
Result: Hello MCP World
```

✅ Client successfully connect aаchу, tool discover pண்ணுthу (dynamically, hardcode இல்ல), and tool call pண்ணி correct result vாங்கிச்சு.

---

## 6. Important Notes / Warnings for Future Reference

- ⚠️ **MCP object attributes always snake_case-ல access pண்ணனும்** (e.g., `input_schema`, not `inputSchema`) — idhு `mcp` v2.0.0 SDK convention.
- ✅ `StdioServerParameters` + `stdio_client()` pattern-ஐ idhே maadிரி namma future-ல (Phase 5) multiple servers (GitHub, SQL, Python exec) connect pண்ணும்போது reuse pண்ணுவோம் — ஒவ்வொரு server-க்கும் தனித்தனி `StdioServerParameters` instance venum.
- ✅ `session.list_tools()` — idhே dhaan Phase 4-ல LLM-கு "available tools list" கொடுக்க use aаகும். Idhு dynamic-ah irukுradhaale, puturа tools add pண்ணும்போது client code touch pண்ண venам, server-ல mattum add pண்ணினா pothum.
- 📌 `async with` pattern (context managers) — connection properly close aаக (resource leaks illama) idhு dhaan best practice. Ella future MCP client code-லும் idhே pattern follow pண்ணுவோம்.
- 📌 Error trace-ல "Did you mean: '...'" nு Python suggest pண்ணும்போது, adhே dhaan பெரும்பாலும் correct fix — kவனிக்கவும்.

---

## 7. Next Phase

**Phase 4:** LLM Tool-Calling Agent Core build pண்ணுவோம் — namma இப்போது build pண்ண MCP Client-ஐ, Claude LLM API-oடா integrate pண்ணி, LLM-ஏ **decide pண்ணும் "எந்த tool venum, எந்த parameters-oடா"** nு. Idhே dhaan namma project-oda "brain" — user request-ஐ புரிஞ்சுக்கி, correct tool-ஐ select pண்ணி, execute pண்ணி, result-ஐ final response-ஆ கொடுக்கும் முழு decision loop.
