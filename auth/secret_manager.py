"""
Secret Manager - Centralized access to API keys, tokens, and other secrets.
Phase 7: .env-backed implementation, designed to be swappable with a real
secret manager (AWS Secrets Manager, HashiCorp Vault, etc.) later without
changing any calling code.
"""

import os
from dotenv import load_dotenv

load_dotenv()


class SecretManager:
    """
    Single source of truth for secrets. All code that needs an API key
    or token should go through this class, never read os.environ directly.
    This makes it a one-line change to switch to a cloud secret manager later.
    """

    @staticmethod
    def get(key_name: str, required: bool = False) -> str | None:
        """
        Retrieves a secret by name.

        Args:
            key_name: The environment variable name (e.g. "GITHUB_TOKEN").
            required: If True, raises an error when the secret is missing.
                      If False, returns None silently.

        Returns:
            The secret value, or None if not found and not required.
        """
        value = os.getenv(key_name)

        if required and not value:
            raise ValueError(
                f"Required secret '{key_name}' is missing. "
                f"Please set it in your .env file."
            )

        return value

    @staticmethod
    def get_agent_api_keys() -> dict:
        """
        Returns the mapping of valid agent API keys to user roles.
        In this phase, keys are stored in .env as AGENT_API_KEYS
        in the format: "key1:role1,key2:role2"

        Example .env line:
            AGENT_API_KEYS=devkey123:developer,adminkey456:admin
        """
        raw = os.getenv("AGENT_API_KEYS", "")
        key_role_map = {}

        for pair in raw.split(","):
            pair = pair.strip()
            if not pair or ":" not in pair:
                continue
            key, role = pair.split(":", 1)
            key_role_map[key.strip()] = role.strip()

        return key_role_map