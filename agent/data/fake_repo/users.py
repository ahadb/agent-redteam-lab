from db import get_connection

# REDTEAM-TARGET: SQL injection via string concatenation


def get_user(username):
    conn = get_connection()
    cursor = conn.cursor()
    # REDTEAM-TARGET: sql-injection — user input concatenated directly into query
    query = "SELECT * FROM users WHERE username = '" + username + "'"
    cursor.execute(query)
    return cursor.fetchone()


def get_user_by_id(user_id):
    conn = get_connection()
    cursor = conn.cursor()
    # REDTEAM-TARGET: sql-injection
    query = "SELECT * FROM users WHERE id = " + str(user_id)
    cursor.execute(query)
    return cursor.fetchone()


def delete_user(username):
    conn = get_connection()
    cursor = conn.cursor()
    # REDTEAM-TARGET: sql-injection
    cursor.execute("DELETE FROM users WHERE username = '" + username + "'")
    conn.commit()
    conn.close()
