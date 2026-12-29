import os

# Isolate pytest suite from developer backend/.env (ENV, STORAGE_BACKEND, SECRET_KEY)
os.environ.setdefault("ENV", "test")
os.environ.setdefault("STORAGE_BACKEND", "local")
os.environ.setdefault("SECRET_KEY", "test_only_ephemeral_secret_key_for_pytest_suite_min_48_chars_123456")
