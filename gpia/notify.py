import smtplib
import ssl
from email.message import EmailMessage


def send_mail(smtp, subject, body):
    message = EmailMessage()
    message["From"] = smtp["sender"] or smtp["username"]
    message["To"] = smtp["recipient"]
    message["Subject"] = subject
    message.set_content(body)
    context = ssl.create_default_context()
    if smtp["security"] == "ssl":
        server = smtplib.SMTP_SSL(smtp["host"], smtp["port"], timeout=30, context=context)
    else:
        server = smtplib.SMTP(smtp["host"], smtp["port"], timeout=30)
    with server:
        if smtp["security"] == "starttls":
            server.starttls(context=context)
        if smtp["username"]:
            server.login(smtp["username"], smtp["password"])
        server.send_message(message)
