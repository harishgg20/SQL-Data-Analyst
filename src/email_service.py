import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import os

class EmailService:
    def __init__(self):
        self.smtp_server = os.getenv("SMTP_SERVER", "smtp.gmail.com")
        self.smtp_port = int(os.getenv("SMTP_PORT", "587"))
        self.sender_email = os.getenv("SMTP_EMAIL")
        self.sender_password = os.getenv("SMTP_PASSWORD")
        self.app_name = "AI SQL Analyst"
        self.login_url = "http://localhost:8501"
        self.support_email = "support@aisqlanalyst.com"

    def send_welcome_email(self, recipient_email):
        if not self.sender_email or not self.sender_password:
            print("SMTP credentials not set. Skipping email.")
            return False, "SMTP credentials not configured."

        subject = f"Welcome to {self.app_name}, {recipient_email.split('@')[0]}! 🎉"
        
        # Plain Text Content
        text_content = f"""
Hi {recipient_email.split('@')[0]},

Welcome to {self.app_name} — we’re thrilled to have you!

You can log in here: {self.login_url}

A few quick tips to get started:
• Upload a dataset or explore the example data.
• Ask questions in plain language — we’ll convert them to SQL and show results.

If you need anything, reply to this email or contact us at {self.support_email}.

Happy analyzing,
The {self.app_name} Team
"""

        # HTML Content
        html_content = f"""
<!doctype html>
<html>
  <body style="font-family: Arial, sans-serif; color: #111;">
    <h2>Welcome to {self.app_name}, {recipient_email.split('@')[0]}! 🎉</h2>
    <p>We're thrilled you've joined. Ready to turn questions into insights?</p>
    <p style="margin: 12px 0;">
      <a href="{self.login_url}" style="background:#0b79d0;color:#fff;padding:10px 16px;border-radius:6px;text-decoration:none;">Get started — Log in</a>
    </p>
    <h4>Quick tips</h4>
    <ul>
      <li>Upload your CSV and explore the data instantly.</li>
      <li>Ask natural-language questions — we generate safe SQL and charts.</li>
      <li>Preview and save cleaned datasets with one click.</li>
    </ul>
    <p>If you need help, reply to this email or write to <a href="mailto:{self.support_email}">{self.support_email}</a>.</p>
    <p style="color:#666;font-size:12px;">— The {self.app_name} Team</p>
  </body>
</html>
"""

        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = self.sender_email
        msg["To"] = recipient_email

        part1 = MIMEText(text_content, "plain")
        part2 = MIMEText(html_content, "html")

        msg.attach(part1)
        msg.attach(part2)

        try:
            with smtplib.SMTP(self.smtp_server, self.smtp_port) as server:
                server.starttls()
                server.login(self.sender_email, self.sender_password)
                server.sendmail(self.sender_email, recipient_email, msg.as_string())
            return True, "Welcome email sent successfully!"
        except Exception as e:
            return False, f"Failed to send email: {e}"
