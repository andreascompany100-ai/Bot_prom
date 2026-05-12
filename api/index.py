from http.server import BaseHTTPRequestHandler
import json
import requests
import os

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")

class handler(BaseHTTPRequestHandler):

    def do_POST(self):
        content_length = int(self.headers['Content-Length'])
        body = self.rfile.read(content_length)

        data = json.loads(body)

        message = data.get("message", {})
        chat_id = message.get("chat", {}).get("id")
        text = message.get("text", "")

        if chat_id:
            requests.post(
                f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                json={
                    "chat_id": chat_id,
                    "text": f"Бот работает 🚀\n\n{text}"
                }
            )

        self.send_response(200)
        self.end_headers()
