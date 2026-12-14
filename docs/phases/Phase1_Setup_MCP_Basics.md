# Phase 1: Project Setup + MCP Protocol Basics

**Project:** MCP Server + Tool Calling Agent
**Status:** ✅ Complete
**Date:** August 2026

---

## 1. Summary - Andha Phase-la Enna Pannoam

Phase 1-la namma project-ku foundation vachom:

1. Python, pip, git version verify pannom
2. Project folder structure create pannom - `servers/`, `client/`, `agent/`, `tools/`, `tests/`, `docs/`
3. Virtual environment (`venv`) create panni activate pannom - project dependencies isolate pannuvadhukku
4. Core packages install pannom:
   - `mcp` (v2.0.0) — Model Context Protocol SDK (Client/Server building blocks)
   - `anthropic` (v0.122.0) — Claude API call panna (LLM brain, tool calling)
   - `python-dotenv` (v1.2.2) — `.env` file-la irundhu secrets/API keys secure-ah load panna
   - `fastapi` (v0.141.1) + `uvicorn` (v0.52.3) — REST API layer, production deployment-ku
   - `httpx` (v0.28.1) — Async HTTP calls (LangChain wrapper illama direct calls)
5. `requirements.txt` freeze panni, ella dependencies-oda exact version-a lock pannom
6. Installation verify pannom (`pip show mcp`, import test)

**Concept Recap (Analogy):** MCP = restaurant standard. MCP Server = Kitchen (tools irukum idhula), MCP Client = Waiter (LLM order-a kondu poyi, result-a thirumba kondu varum), Tool = specific dish/recipe.

---

## 2. Errors Faced & How We Solved Them

### Error 1: `AttributeError: module 'mcp' has no attribute '__version__'`

**Command that caused it:**
```cmd
python -c "import mcp; print(mcp.__version__)"
```

**Root Cause:**
`mcp` package ella packages-um `__version__` attribute expose panna maatanga. Idhu package install aagalainu artham illa - andha specific attribute idhula illainu artham.

**Analogy:** Product vaangi vandhutinga (box-la irukku), aana box mela "manufacturing date sticker" illa nu solli, product illainu solla mudiyadhu. Product vera, sticker vera.

**Fix:**
Version check panna vேற வழி use pannunga:
```cmd
pip show mcp
```
Illa na, plain import test:
```cmd
python -c "import mcp; print('MCP installed successfully')"
```

**Result:** `pip show mcp` output-la `Version: 2.0.0` confirm aachu. Package properly install aagirukku, verify method dhaan wrong-ah irundhadhu.

---

## 3. Final Working Commands (Reference)

```cmd
:: Prerequisites check
python --version
pip --version
git --version

:: Project folder setup
mkdir mcp-tool-calling-agent
cd mcp-tool-calling-agent
mkdir servers client agent tools tests docs
type nul > requirements.txt
type nul > .env
type nul > .gitignore
type nul > README.md

:: Virtual environment
python -m venv venv
venv\Scripts\activate

:: Install packages
pip install mcp --prefer-binary
pip install anthropic python-dotenv fastapi uvicorn httpx

:: Freeze dependencies
pip freeze > requirements.txt

:: Verify installation
pip show mcp
python -c "import mcp; print('MCP installed successfully')"
```

---

## 4. Final Project Structure (End of Phase 1)

```
mcp-tool-calling-agent/
├── venv/                  # Virtual environment (git-ignore panna vendiyadhu)
├── servers/               # MCP Servers (kitchens) - Phase 2+ la fill aagum
├── client/                # MCP Client (waiter) - Phase 3 la fill aagum
├── agent/                 # LLM decision-making logic - Phase 4 la fill aagum
├── tools/                 # Individual tool implementations
├── tests/                 # pytest test files
├── docs/                  # Phase documentation (idhu file irukura place)
├── requirements.txt       # Locked dependency versions
├── .env                   # Secrets/API keys (git-ignore MUST)
├── .gitignore
└── README.md
```

---

## 5. Important Notes / Warnings for Future Reference

- ⚠️ **`mcp` package-ku `__version__` attribute kedaiyadhu** — version check panna eppovum `pip show mcp` use pannunga, `mcp.__version__` use panna vendaam.
- ⚠️ `.env` file-la eppovum API keys/secrets podanum, adha `.gitignore`-la add panna marakkadheenga (Phase 14 GitHub push-ku munnadi double-check pannuvom).
- ✅ `httpx` already install pannirukom — Phase 4/5-la LLM API calls, external tool calls-ku idha direct-ah use pannuvom (LangChain wrapper illama).
- ✅ `pip install ... --prefer-binary` — Windows-la heavy packages (cryptography, pydantic-core, etc.) fast-ah, error illama install aaganum na idha eppovum use pannunga.
- 📌 Virtual env activate pannama edhavadhu `pip install` pannina, adhu global Python-ku poidum — every new terminal session-la `venv\Scripts\activate` run pannurathu forget pannadheenga.

---

## 6. Next Phase

**Phase 2:** First MCP Server build pannுவோம் — single tool (File Tool) oda start pannுவோம், MCP Server-oda basic anatomy (resources, tools, prompts) puriyanum.
