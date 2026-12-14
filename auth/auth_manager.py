"""
Auth Manager (Day 2 & Day 3).

Handles API-key authentication and role-based authorization using unified tool IDs
(e.g. sql__run_query, file__read_file, calc__calculate). Also supports legacy
short tool names when unambiguous and dynamic permissions from mock/catalog tools.
"""

from __future__ import annotations

from typing import Iterable

from auth.secret_manager import SecretManager


ROLE_PERMISSIONS: dict[str, set[str]] = {
    "admin": {
        "file__read_file",
        "file__list_files",
        "sql__run_query",
        "sql__get_schema",
        "calc__calculate",
        "github__get_repo_info",
        "github__create_github_issue",
    },
    "developer": {
        "file__read_file",
        "file__list_files",
        "sql__run_query",
        "sql__get_schema",
        "calc__calculate",
        "github__get_repo_info",
    },
    "viewer": {
        "file__read_file",
        "file__list_files",
    },
}

LEGACY_ALIAS_TO_UNIFIED: dict[str, str] = {
    "read_file": "file__read_file",
    "list_files": "file__list_files",
    "run_query": "sql__run_query",
    "get_schema": "sql__get_schema",
    "calculate": "calc__calculate",
    "run_python": "calc__calculate",
    "get_repo_info": "github__get_repo_info",
    "create_github_issue": "github__create_github_issue",
}


class AuthenticationError(Exception):
    """Raised when the API key is missing or invalid."""


class AuthorizationError(Exception):
    """Raised when the authenticated user doesn't have permission for a tool."""


class AuthManager:
    def __init__(self, dynamic_permissions: dict[str, set[str]] | None = None):
        self.valid_keys = SecretManager.get_agent_api_keys()
        self.role_permissions: dict[str, set[str]] = {
            role: set(tools) for role, tools in ROLE_PERMISSIONS.items()
        }
        if dynamic_permissions:
            for role, tools in dynamic_permissions.items():
                self.role_permissions.setdefault(role, set()).update(tools)

    def register_tool_permissions(self, tool_name: str, allowed_roles: Iterable[str]) -> None:
        """Grants access to a unified tool ID for the given roles."""
        for role in allowed_roles:
            self.role_permissions.setdefault(role, set()).add(tool_name)

    def authenticate(self, api_key: str) -> str:
        """Verifies the API key and returns the associated role."""
        if not api_key:
            raise AuthenticationError("No API key provided.")

        role = self.valid_keys.get(api_key)
        if not role:
            raise AuthenticationError("Invalid API key.")
        return role

    def normalize_tool_name(self, tool_name: str) -> str:
        if "__" in tool_name:
            return tool_name
        return LEGACY_ALIAS_TO_UNIFIED.get(tool_name, tool_name)

    def is_authorized(self, role: str, tool_name: str) -> bool:
        normalized = self.normalize_tool_name(tool_name)
        allowed_tools = self.role_permissions.get(role, set())
        return normalized in allowed_tools

    def authorize(self, role: str, tool_name: str) -> None:
        """Checks whether the role is permitted to call the unified tool."""
        normalized = self.normalize_tool_name(tool_name)
        if not self.is_authorized(role, normalized):
            raise AuthorizationError(
                f"Role '{role}' is not permitted to use tool '{normalized}'."
            )

    def allowed_tools_for_role(self, role: str) -> set[str]:
        return set(self.role_permissions.get(role, set()))
