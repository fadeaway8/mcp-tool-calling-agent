"""
GitHub Server - MCP Server that exposes GitHub operations as tools.
Phase 5: repo info + create issue, via direct httpx calls to GitHub REST API.
"""

from mcp.server.mcpserver import MCPServer
import os
import httpx
from dotenv import load_dotenv

load_dotenv()

mcp_server = MCPServer("github-server")

GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
GITHUB_API_BASE = "https://api.github.com"


def get_headers():
    return {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


@mcp_server.tool()
def get_repo_info(owner: str, repo: str) -> str:
    """查询 GitHub 仓库基本信息（描述、Star、Fork、Open Issues）。Fetches basic GitHub repository info."""
    try:
        if not GITHUB_TOKEN:
            return "Error: GITHUB_TOKEN not set in .env file"

        url = f"{GITHUB_API_BASE}/repos/{owner}/{repo}"
        response = httpx.get(url, headers=get_headers(), timeout=10.0)

        if response.status_code == 404:
            return f"Error: Repository '{owner}/{repo}' not found"
        response.raise_for_status()

        data = response.json()
        return (
            f"Repo: {data['full_name']}\n"
            f"Description: {data.get('description', 'No description')}\n"
            f"Stars: {data['stargazers_count']}\n"
            f"Forks: {data['forks_count']}\n"
            f"Open Issues: {data['open_issues_count']}\n"
            f"Language: {data.get('language', 'N/A')}"
        )

    except httpx.HTTPStatusError as e:
        return f"Error: GitHub API returned {e.response.status_code} - {e.response.text}"
    except Exception as e:
        return f"Error: Unexpected error - {str(e)}"


@mcp_server.tool()
def create_github_issue(owner: str, repo: str, title: str, body: str = "") -> str:
    """在指定 GitHub 仓库创建新 Issue 工单（写操作）。Creates a new issue on a GitHub repository."""
    try:
        if not GITHUB_TOKEN:
            return "Error: GITHUB_TOKEN not set in .env file"

        url = f"{GITHUB_API_BASE}/repos/{owner}/{repo}/issues"
        payload = {"title": title, "body": body}
        response = httpx.post(url, headers=get_headers(), json=payload, timeout=10.0)
        response.raise_for_status()

        data = response.json()
        return f"Issue created successfully: {data['html_url']}"

    except httpx.HTTPStatusError as e:
        return f"Error: GitHub API returned {e.response.status_code} - {e.response.text}"
    except Exception as e:
        return f"Error: Unexpected error - {str(e)}"


if __name__ == "__main__":
    mcp_server.run(transport="stdio")