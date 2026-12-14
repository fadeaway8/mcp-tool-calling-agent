# Phase 2: First MCP Server (File Tool)

**Project:** MCP Server + Tool Calling Agent
**Status:** ✅ Complete
**Date:** August 2026

---

## 1. Summary - Andha Phase-la Enna Pannoam

Phase 2-la namma **first working MCP Server** build pண்ணி, oru tool (`read_file`) create pண்ணி, adha **MCP Inspector** vாயிலாக live-ah test pண்ணி verify pண்ணோம்.

1. `servers/file_server.py` file create pண்ணோம் — oru MCP Server instance, adhுla `read_file` nு oru tool
2. Node.js + npm install பண்ணி system PATH-la properly configure pண்ணோம் (MCP Inspector run pண்ணுவதற்கு தேவை)
3. `mcp` SDK v2.0.0-ல class name `FastMCP` இல்ல, `MCPServer` (module: `mcp.server.mcpserver`) nு இருக்கு nு troubleshoot pண்ணி கண்டுபிடிச்சோம்
4. Code correct-ah update pண்ணி, `python -m py_compile` vzhi syntax verify pண்ணோம்
5. `npx @modelcontextprotocol/inspector` vaзhi server-ஐ browser UI-ல launch pண்ணி, "Connected" status confirm pண்ணோம்
6. Tools tab-la `read_file` tool-ஐ test pண்ணி (`test.txt` file create pண்ணி), correct output (`"Hello MCP World"`) receive pண்ணோம்

**Concept Recap (Analogy):** MCP Server = Kitchen. `@mcp_server.tool()` decorator vaзhi ஒரு function-ஐ "menu item" (tool) ah register pண்ணுவோம். Function-oda docstring dhaan "recipe card" — idha vaзhi dhaan LLM future-ல (Phase 4-ல) andha tool-ஐ eppo, eppadi use pண்ணனும் nு purinjukum.

---

## 2. Errors Faced & How We Solved Them

### Error 1: `node`/`npm` not recognized as internal or external command

**Root Cause:**
Node.js install pண்ணிருந்தாலும், adhுoda installation path (`C:\Program Files\nodejs\`) System PATH environment variable-la add aагவில்ல. Adhுனா CMD-ku andha command engே irukku nு therியाது.

**Analogy:** Puதுசा key (Node.js) vாங்கினீங்க, aana main key bunch (PATH)-ல adha сேர்க்கலை — adhுனா andha key vera edhுவும் door-ku vேலை செய்யாது.

**Fix (Final Working Method):**
Admin PowerShell open pண்ணி, existing PATH-ஐ touch பண்ணாம safe-ah append pண்ணோம்:
```powershell
[Environment]::SetEnvironmentVariable("Path", [Environment]::GetEnvironmentVariable("Path","Machine") + ";C:\Program Files\nodejs\", "Machine")
```
Appuram system restart pண்ணி, fresh CMD-ல verify pண்ணோம்.

**⚠️ Important Notes:**
- GUI (Environment Variables dialog) vaзhi edit pண்ணும்போது "OK" click pண்ணி dhaan ella windows-um close pண்ணனும் — "Cancel" click pண்ணினா changes save aагாது.
- PATH edit pண்ணின apparam, **already open aагி irukura terminals-la reflect aагாது** — puturа terminal open pண்ணனும், illa system restart pண்ணனும்.
- `cd D:\...` command drive-ஐ switch pண்ணாது (neenga C: drive-la irundha). `cd /d D:\...` use pண்ணனும் (drive + path ரண்டையும் ஒரே command-ல switch pண்ண).

---

### Error 2: PowerShell-la `npm --version` → "cannot be loaded because running scripts is disabled" (PSSecurityException)

**Root Cause:**
PowerShell default security policy, `.ps1` scripts run pண்ண permit பண்ணாது. `npm.cmd` internally `npm.ps1`-ஐ call pண்ணுthu, adhு block aагுthu.

**Analogy:** Security guard "unknown scripts run pண்ண கூடாது" nு rule vைச்சிருக்கான் — npm legitimate dhaan, aana guard default-ah block pண்ணுவான்.

**Fix:**
PowerShell-க்கு பதிலா **CMD (Command Prompt)** use pண்ணோம் — CMD-la `.ps1` scripts run aагாது, adhு `npm.cmd`-ஐ direct-ah run pண்ணும், idhுla idhே error varாது. (Alternative: `Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser` PowerShell-ல run pண்ணலाம், aana namma project CMD-la dhaan continue pண்ணுthu.)

---

### Error 3: `ModuleNotFoundError: No module named 'mcp.server.fastmcp'`

**Root Cause:**
Namma originally code-la `from mcp.server.fastmcp import FastMCP` nு ezhுdiruந்தோம் (idhு older/common MCP SDK tutorials-la kaанра pattern). Aana namma install pண்ண `mcp` package version **2.0.0**-ல, class name `FastMCP` இல்ல — **`MCPServer`** nு rename aагி, module path `mcp.server.mcpserver` nு maаri இருக்கு.

**Analogy:** Shop-ku poyி "Coca-Cola" kேட்டோம், aana shop adha "Cola Classic" nு rebrand pண்ணிருக்கு — product adhே dhaan, name mattum maаrிருc்கு.

**How We Debugged (Reference for future package-mismatch issues):**
```cmd
python -c "import mcp; print(mcp.__file__)"
dir "D:\project\mcp-tool-calling-agent\venv\Lib\site-packages\mcp\server"
dir "D:\project\mcp-tool-calling-agent\venv\Lib\site-packages\mcp\server\mcpserver"
type "D:\project\mcp-tool-calling-agent\venv\Lib\site-packages\mcp\server\mcpserver\__init__.py"
```
Andha `__init__.py`-ல `from .server import MCPServer, require_client_extension` nு line kண்டுபிடிச்சோம் — idhே dhaan correct class.

**Fix:**
```python
# OLD (wrong for v2.0.0):
from mcp.server.fastmcp import FastMCP
mcp_server = FastMCP("file-server")

# NEW (correct for v2.0.0):
from mcp.server.mcpserver import MCPServer
mcp_server = MCPServer("file-server")
```
Baаki API (decorator pattern `@mcp_server.tool()`, `.run(transport="stdio")`) same-ah dhaan irukku.

**📌 Future Reference:** `pip install`-ku apparம் kூடа, package-oda internal module structure verify pண்ணாம code ezhுthaadhinga (especially fast-evolving libraries like `mcp`). Doubt vandha, `dir()` mele mattum nambaாm, actual file system (`dir`, `type __init__.py`) check pண்ணுவதே reliable.

---

### Non-Error: "Terminal stuck/hangs" when running `python servers\file_server.py` directly

**Explanation (Idhு error illa):**
MCP Server stdio transport mode-la start aагும்போது, adhு **client connect aагுவதற்கு wait pண்ணுthu** (blocking call). Terminal-la direct run pண்ணினா, output edhுவும் varாம "stuck" maadhiri kaанும் — aana adhு correctly running/waiting dhaan, hang aагவில்ல.

**Analogy:** Order window (server) open aагி irukku, waiter (client) yaаரும் varалைனா, window அப்படியே wait pண்ணும் — window "broken" இல்ல, correct-ah operate pண்ணுthu.

**Correct Testing Method:** Server-ஐ direct-ah run pண்ணாம, **MCP Inspector வாயிலாக dhaan** run pண்ணனும் (Inspector "client" role pண்ணும்):
```cmd
npx @modelcontextprotocol/inspector python servers\file_server.py
```

---

## 3. Final Working Code — `servers/file_server.py`

```python
"""
File Server - MCP Server that exposes file reading capability as a tool.
Phase 2: Single tool implementation to understand MCP Server anatomy.
"""

from mcp.server.mcpserver import MCPServer
import os

# Step 1: Create the MCP Server instance
mcp_server = MCPServer("file-server")


# Step 2: Define a tool using the @mcp_server.tool() decorator
@mcp_server.tool()
def read_file(file_path: str) -> str:
    """
    Reads the content of a text file and returns it as a string.

    Args:
        file_path: The full or relative path to the file to read.

    Returns:
        The content of the file as a string, or an error message if the file
        cannot be read.
    """
    try:
        if not os.path.exists(file_path):
            return f"Error: File not found at path '{file_path}'"

        if not os.path.isfile(file_path):
            return f"Error: '{file_path}' is a directory, not a file"

        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()

        return content

    except PermissionError:
        return f"Error: Permission denied to read '{file_path}'"
    except UnicodeDecodeError:
        return f"Error: Could not decode file '{file_path}' as UTF-8 text (might be binary)"
    except Exception as e:
        return f"Error: Unexpected error while reading file - {str(e)}"


# Step 3: Run the server
if __name__ == "__main__":
    mcp_server.run(transport="stdio")
```

---

## 4. Final Working Commands (Reference)

```cmd
:: Create server file
type nul > servers\file_server.py
notepad servers\file_server.py

:: Syntax check
python -m py_compile servers\file_server.py

:: Node.js verify (fresh terminal, after PATH fix + restart)
node --version
npm --version

:: Create a test file
echo Hello MCP World > test.txt

:: Run server via MCP Inspector (this IS the correct way to test)
npx @modelcontextprotocol/inspector python servers\file_server.py
```

**Node.js PATH Fix (Admin PowerShell, one-time):**
```powershell
[Environment]::SetEnvironmentVariable("Path", [Environment]::GetEnvironmentVariable("Path","Machine") + ";C:\Program Files\nodejs\", "Machine")
```

**Testing Flow in Inspector UI:**
1. Terminal-la print aагுra local URL (e.g., `http://localhost:6274`) browser-la open pண்ணுங்க
2. "Servers" tab-la status "Connected" (green dot) confirm pண்ணுங்க
3. "Tools" tab click → `read_file` select pண்ணுங்க
4. `file_path` field-la `test.txt` type pண்ணுங்க
5. "Run Tool" click pண்ணுங்க → Results-la file content kaananum

---

## 5. Test Result (Verified Output)

```json
{
  "result": "Hello MCP World \n"
}
```

✅ Tool successfully file-ஐ read pண்ணி correct content return pண்ணுthu.

---

## 6. Important Notes / Warnings for Future Reference

- ⚠️ **`mcp` SDK v2.0.0-ல class name `MCPServer` (module `mcp.server.mcpserver`)** — `FastMCP`/`mcp.server.fastmcp` இல்ல. Future phases (Phase 5+, extra servers add pண்ணும்போது) idhே correct import use pண்ணனும்.
- ⚠️ MCP Server-ஐ **direct-ah terminal-la run pண்ணி "stuck" ah irundha, adhு correct behavior** — Ctrl+C pண்ணி stop pண்ணலாம். Actual testing எப்போதும் MCP Inspector (illa Phase 3-ல namma build pண்ணப்போற MCP Client) vaзhi dhaan pண்ணனும்.
- ✅ Function docstrings romba முக்கியம் — idhே dhaan LLM-கு (Phase 4-ல) tool-oda purpose/parameters purinjuka உதவும். Ella future tools-கும் clear docstrings எழுதுங்க.
- ✅ Node.js install pண்ணின apparam eppovum **fresh terminal** (illa system restart) la verify pண்ணுங்க — already open aагி irukura terminals-la PATH changes reflect aагாது.
- 📌 Package version mismatch errors vandha, `dir()` nambி guess pண்ணாம, `dir`/`type __init__.py` commands vaзhi actual file structure verify pண்ணுங்க.

---

## 7. Next Phase

**Phase 3:** MCP Client build pண்ணுவோம் — Inspector-ஐ replace pண்ணி, namma own Python code vaзhi server-ஐ connect pண்ணி, available tools-ஐ **dynamically discover** pண்ணுவோம் (idhே dhaan future-ல LLM Agent tool-a "எப்படி தெரிஞ்சுக்கும்" nு foundation).
