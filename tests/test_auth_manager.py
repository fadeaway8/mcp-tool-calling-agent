"""
Unit tests for AuthManager (authentication + unified-tool authorization).
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest

from auth.auth_manager import AuthManager, AuthenticationError, AuthorizationError


@pytest.fixture
def auth_manager(monkeypatch):
    fake_keys = {"testadmin": "admin", "testdev": "developer", "testviewer": "viewer"}
    monkeypatch.setattr(
        "auth.auth_manager.SecretManager.get_agent_api_keys",
        lambda: fake_keys,
    )
    return AuthManager()


def test_valid_key_authenticates_successfully(auth_manager):
    assert auth_manager.authenticate("testadmin") == "admin"
    assert auth_manager.authenticate("testdev") == "developer"


def test_invalid_key_raises_authentication_error(auth_manager):
    with pytest.raises(AuthenticationError):
        auth_manager.authenticate("this-key-does-not-exist")


def test_empty_key_raises_authentication_error(auth_manager):
    with pytest.raises(AuthenticationError):
        auth_manager.authenticate("")


def test_admin_can_use_calculate_and_github_issue(auth_manager):
    auth_manager.authorize("admin", "calc__calculate")
    auth_manager.authorize("admin", "github__create_github_issue")


def test_viewer_cannot_use_sql_or_calculate(auth_manager):
    with pytest.raises(AuthorizationError):
        auth_manager.authorize("viewer", "sql__run_query")
    with pytest.raises(AuthorizationError):
        auth_manager.authorize("viewer", "calc__calculate")


def test_viewer_can_use_read_file_and_list_files(auth_manager):
    auth_manager.authorize("viewer", "file__read_file")
    auth_manager.authorize("viewer", "file__list_files")


def test_developer_cannot_create_github_issue(auth_manager):
    auth_manager.authorize("developer", "sql__run_query")
    with pytest.raises(AuthorizationError):
        auth_manager.authorize("developer", "github__create_github_issue")
