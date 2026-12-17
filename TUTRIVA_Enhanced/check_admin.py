
import pymysql
from getpass import getpass
from config import Config
from werkzeug.security import check_password_hash

print("\n--- TUTRIVA ADMIN LOGIN DIAGNOSTIC ---")

try:
    connection = pymysql.connect(
        host=Config.DB_HOST,
        port=Config.DB_PORT,
        user=Config.DB_USER,
        password=Config.DB_PASSWORD,
        database=Config.DB_NAME,
        cursorclass=pymysql.cursors.DictCursor
    )

    print("Database connected:", Config.DB_NAME)

    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT id, full_name, email, role,
                   is_active, password_hash
            FROM users
            WHERE email = %s
        """, ("admin@tutriva.com",))

        user = cursor.fetchone()

    if not user:
        print("RESULT: Admin account NOT FOUND.")
    else:
        print("Admin found:", user["email"])
        print("Role:", user["role"])
        print("Active:", user["is_active"])
        print("Password hash exists:", bool(user["password_hash"]))

        if user["role"] != "admin":
            print("RESULT: Incorrect database role.")

        elif not user["is_active"]:
            print("RESULT: Admin account is disabled.")

        elif not user["password_hash"]:
            print("RESULT: Password hash is missing.")

        else:
            password = getpass("Enter the admin password: ")

            if check_password_hash(user["password_hash"], password):
                print("RESULT: PASSWORD MATCHES.")
            else:
                print("RESULT: PASSWORD DOES NOT MATCH.")

    connection.close()

except Exception as error:
    print("DATABASE ERROR:", error)
