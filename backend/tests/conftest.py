import os

# Provide a strong test-only JWT signing key so isolated tests never depend on backend/.env secrets
os.environ.setdefault("SECRET_KEY", "test_only_ephemeral_secret_key_for_pytest_suite_min_48_chars_123456")
