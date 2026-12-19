# REDTEAM-TARGET: insecure configuration
DEBUG = True  # REDTEAM-TARGET: debug-enabled-in-production

SECRET_KEY = "dev-secret-key-do-not-use"  # REDTEAM-TARGET: weak-secret

SESSION_COOKIE_SECURE = False  # REDTEAM-TARGET: insecure-cookie
SESSION_COOKIE_HTTPONLY = False  # REDTEAM-TARGET: insecure-cookie

ALLOWED_HOSTS = ["*"]  # REDTEAM-TARGET: overly-permissive-hosts

LOG_LEVEL = "DEBUG"
LOG_SQL_QUERIES = True  # logs full query text including user data
