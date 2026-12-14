# Phase 4: LLM Tool-Calling Agent Core (Ollama)

**Project:** MCP Server + Tool Calling Agent
**Status:** ✅ Complete
**Date:** August 2026

---

## 1. Summary - Andha Phase-la Enna Pannoam

Phase 4-la namma project-oda **"brain"** add pண்ணோம் — LLM (Ollama, local) namma MCP Client-oடா connect aагி, user request-ஐ purinjuki, correct tool-ஐ **தானே decide** pண்ணி, execute pண்ணி, final natural-language answer kொடுக்கும் complete **Agent Loop** build pண்ணோம்.

1. Originally Anthropic Claude API plan pண்ணினோம், aana cost-illama local-ah run pண்ண **Ollama**-கு switch pண்ணோம் (`httpx` direct calls vaзhi — LangChain wrapper illama, project convention-ku ஏற்ப)
2. `agent/agent_core.py` file create பண்ணோம்
3. `convert_mcp_tools_to_ollama_format()` — MCP tool schema-ஐ Ollama-oda tool-calling format (OpenAI-style function schema)-ஆ convert பண்ணும் function ezhுdinom
4. `call_ollama()` — `httpx.AsyncClient()` vaзhi Ollama local server (`http://localhost:11434/api/chat`)-கு direct-ah request அனுப்பும் function
5. Full **Agent Loop** implement பண்ணோம்:
   - MCP Server-ல irundhு tools discover பண்ணுthу
   - User message + tools-ஐ Ollama-கு அனுப்புthу
   - Model "tool venum" nு solraானா check பண்ணுthу (`tool_calls` field)
   - Tool-ஐ MCP Client vaзhi **actual-ah execute** பண்ணுthу
   - Result-ஐ thirumba model-கிட்ட kொடுத்து, final answer vாங்குthу
6. First try-லேயே end-to-end successful run — `read_file` tool correctly call aаgி, correct natural-language answer kіடைச்சுchu

**Concept Recap (Analogy):** Full flow — User kேட்குтан் (customer order pண்ணுтан்) → LLM decide pண்ணுтан் "எந்த dish (tool) venum, எந்த ingredients (parameters)-oடா" (aana LLM-ஏ சமைக்காது) → MCP Client actual-ah execute pண்ணுтан் (kitchen-ல சமைக்குтан்) → Result thirumba LLM-கிட்ட varுтан் → LLM final natural-language answer generate pண்ணுтан் (waiter customer-கிட்ட dish serve pண்ணுтан்).

---

## 2. Errors Faced & How We Solved Them

**Idhே phase-ல எந்த error-um வரல் — first-try-லேயே successful run aаиyíруக்கு.** (Idhு namma Phase 1-3-ல careful-ah troubleshoot pண்ணி build pண்ண foundation solid-ah irunthadhु nу proof.)

---

## 3. Final Working Code — `agent/agent_core.py`

```python
"""
Agent Core - Connects a local LLM (via Ollama) to MCP tools.
The LLM decides WHICH tool to call and WITH WHAT parameters.
The MCP Client actually EXECUTES the tool call.
Phase 4: Core agent loop (Think -> Act -> Observe -> Respond).
"""

import asyncio
import json
import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

# Ollama local server details
OLLAMA_URL = "http://localhost:11434/api/chat"
OLLAMA_MODEL = "qwen2.5"  # change this to whichever tool-capable model you pulled


def convert_mcp_tools_to_ollama_format(mcp_tools):
    """
    Converts MCP tool definitions into the format Ollama's /api/chat
    tool-calling expects (OpenAI-style function schema).
    """
    ollama_tools = []
    for tool in mcp_tools:
        ollama_tools.append({
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.input_schema,
            }
        })
    return ollama_tools


async def call_ollama(messages, tools):
    """
    Sends a chat request to the local Ollama server with tools available.
    Uses httpx directly (no LangChain wrapper), as per project convention.
    """
    payload = {
        "model": OLLAMA_MODEL,
        "messages": messages,
        "tools": tools,
        "stream": False,
    }

    async with httpx.AsyncClient(timeout=120.0) as http_client:
        response = await http_client.post(OLLAMA_URL, json=payload)
        response.raise_for_status()
        return response.json()


async def run_agent(user_message: str):
    """
    Runs one full agent cycle:
    1. Connect to MCP server, discover tools
    2. Send user message + tools to Ollama
    3. If the model wants to call a tool, execute it via MCP client
    4. Send the tool result back to Ollama
    5. Print the model's final natural-language answer
    """

    server_params = StdioServerParameters(
        command="python",
        args=["servers/file_server.py"],
    )

    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()

            # Step 1: Discover tools and convert to Ollama's expected format
            tools_response = await session.list_tools()
            ollama_tools = convert_mcp_tools_to_ollama_format(tools_response.tools)

            # Step 2: Build the conversation
            messages = [{"role": "user", "content": user_message}]

            print(f"User: {user_message}\n")

            # Step 3: Send to Ollama, with tools available
            result = await call_ollama(messages, ollama_tools)
            assistant_message = result["message"]

            # Step 4: Check if the model wants to use a tool
            tool_calls = assistant_message.get("tool_calls")

            if tool_calls:
                # Add the assistant's tool-call message to history
                messages.append(assistant_message)

                for tool_call in tool_calls:
                    tool_name = tool_call["function"]["name"]
                    tool_input = tool_call["function"]["arguments"]

                    # Ollama sometimes returns arguments as a JSON string - handle both
                    if isinstance(tool_input, str):
                        tool_input = json.loads(tool_input)

                    print(f"[Agent decided to call tool: {tool_name}]")
                    print(f"[With parameters: {tool_input}]\n")

                    # Step 5: ACTUALLY EXECUTE the tool via MCP client
                    tool_result = await session.call_tool(tool_name, arguments=tool_input)

                    result_text = ""
                    for content_block in tool_result.content:
                        if content_block.type == "text":
                            result_text += content_block.text

                    print(f"[Tool result: {result_text}]\n")

                    # Step 6: Send the tool result back to Ollama
                    messages.append({
                        "role": "tool",
                        "content": result_text,
                    })

                # Step 7: Get the model's final answer after seeing the tool result
                final_result = await call_ollama(messages, ollama_tools)
                print(f"Agent: {final_result['message']['content']}")

            else:
                # Model answered directly without needing a tool
                print(f"Agent: {assistant_message['content']}")


if __name__ == "__main__":
    asyncio.run(run_agent("Can you read the contents of test.txt and tell me what it says?"))
```

---

## 4. Final Working Commands (Reference)

```cmd
:: Ensure Ollama is running and check available models
ollama list

:: (If needed) pull a tool-capable model
ollama pull qwen2.5

:: Create the agent file
type nul > agent\agent_core.py
notepad agent\agent_core.py

:: Syntax check
python -m py_compile agent\agent_core.py

:: Run the agent
python agent\agent_core.py
```

---

## 5. Verified Output

```
User: Can you read the contents of test.txt and tell me what it says?

[Agent decided to call tool: read_file]
[With parameters: {'file_path': 'test.txt'}]

[Tool result: Hello MCP World]

Agent: The file 'test.txt' contains the following content:

```
Hello MCP World
```
```

✅ Agent Loop end-to-end successful:
- LLM correctly decided **which tool** to call (`read_file`)
- LLM correctly extracted **parameters** (`file_path: test.txt`)
- MCP Client **actually executed** the tool via the MCP Server
- LLM generated a correct, natural-language final response using the tool result

---

## 6. Important Notes / Warnings for Future Reference

- ⚠️ **Ollama must be running in the background** before running `agent_core.py` — verify with `ollama list`. Illainа, `httpx` connection error varும் (`ConnectionError` / `httpx.ConnectError`).
- ⚠️ **Ella Ollama models-um tool-calling support pண்ணாது.** Tool-calling venум na, `qwen2.5`, `llama3.1`, `mistral-nemo`, `qwen3` maadிரி models mattum use pண்ணுங்க. Model wrong-ah irundha, `tool_calls` field vаராம direct text response mattum varும் (silently fail aаگாத error).
- ✅ `OLLAMA_MODEL` variable-ஐ top-ல easy-ah change pண்ணக்கூடிய maадிri vைச்சிருக்கோம் — future-ல model switch pண்ண venum na idhே ஒரு line change pண்ணினா pothum.
- ✅ Ollama tool arguments சில நேரம் **JSON string ah** varும் (dict illama) — adhுனா `isinstance(tool_input, str)` check pண்ணி `json.loads()` pண்ணுவது important (idha பண்ணாம போனா `TypeError`/`KeyError` future-ல varалам்).
- ✅ Anthropic API-ஐ vида Ollama-oda main structural difference: tool result message-ஐ `role: "tool"` nு simple-ah அனுப்பினா pothum (Anthropic-ல complex `tool_result` content block structure venum).
- 📌 **API key edhுவும் தேவை இல்ல** — idhு completely local-ah run aагுthу, cost illama unlimited-ah test pண்ணலாம்.
- 📌 Idhே `convert_mcp_tools_to_*_format()` pattern-ஐ future-ல (Phase 5+) namma multiple servers (GitHub, SQL, Python exec) tools-ஐ ஒரே agent-ல combine pண்ணும்போதும் reuse pண்ணலாம் — tools list-ஐ multiple servers-ல irundhு merge pண்ணி, ஒரே `ollama_tools` list-ஆ Ollama-கு அனுப்பினா pothum.

---

## 7. Next Phase

**Phase 5:** More Tools add pண்ணுவோம் — GitHub Tool, SQL/Database Tool, Python exec Tool, ஒவ்வொண்ணுக்கும் தனித்தனி MCP Server-ஆ build பண்ணி, namma Agent Core-ஐ **multiple servers** handle pண்ணும்படி extend பண்ணுவோம் (ஒரே user request-கு, correct server + correct tool-ஐ LLM தேர்ந்தெடுக்கும்படி).
