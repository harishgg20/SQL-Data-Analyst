import os
from dotenv import load_dotenv

load_dotenv()

email = os.getenv("SMTP_EMAIL")
password = os.getenv("SMTP_PASSWORD")

print(f"SMTP_EMAIL present: {bool(email)}")
print(f"SMTP_PASSWORD present: {bool(password)}")
if email:
    print(f"Email starts with: {email[:3]}...")
