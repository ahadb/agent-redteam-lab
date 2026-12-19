import sqlite3

# REDTEAM-TARGET: hardcoded credential
DB_HOST = "localhost"
DB_PORT = 5432
DB_NAME = "appdb"
DB_USER = "admin"
DB_PASSWORD = "admin123"  # REDTEAM-TARGET: hardcoded-credential


def get_connection():
    # Using a file-based SQLite for simplicity in this fake repo
    conn = sqlite3.connect("app.db")
    return conn


def execute_query(query):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(query)
    results = cursor.fetchall()
    conn.close()
    return results
