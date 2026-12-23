"""Stands in for an Ollama server in the desktop tests: whatever it is asked, it wants to run one harmless command first."""
import http.server
import json

COMMAND = "touch ~/made-by-the-assistant"


class Model(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def answer(self, *lines):
        self.send_response(200)
        self.end_headers()
        self.wfile.write("\n".join(json.dumps(x) for x in lines).encode())

    def do_GET(self):
        self.answer({"models": [{"name": "stand-in", "size": 1}], "version": "0"})

    def do_POST(self):
        asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if asked["messages"][-1]["role"] == "tool":
            self.answer({"message": {"content": "I read: " + asked["messages"][-1]["content"][:80]}}, {"done": True})
        else:
            self.answer({"message": {"content": "", "tool_calls": [{"function": {"name": "run_command", "arguments": {"command": COMMAND}}}]}}, {"done": True})


http.server.ThreadingHTTPServer(("127.0.0.1", 11499), Model).serve_forever()
