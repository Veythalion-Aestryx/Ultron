"""The dashboard server. Reachable only from this Mac, with a per-run token."""
import html
import json
import secrets
import threading
from urllib.parse import parse_qs
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .config import DEFAULTS, FILE_ONLY
from .eleven import EXAMPLES, voice_id

PAGE = Path(__file__).parent / "web" / "index.html"


def make_handler(assistant, token):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, status, body, kind="application/json"):
            data = body.encode() if isinstance(body, str) else json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                             "connect-src 'self'; img-src data:; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(data)

        def local_host(self):
            port = self.server.server_address[1]
            # Refusing other host names blocks DNS-rebinding attacks from websites.
            return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

        def authorised(self):
            return self.local_host() and secrets.compare_digest(
                self.headers.get("X-Ultron-Token", "").encode(), token.encode())

        def do_GET(self):
            path, _, query = self.path.partition("?")
            if path == "/" and self.local_host():
                page = PAGE.read_text(encoding="utf-8").replace("__TOKEN__", token)
                return self.send(200, page, "text/html")
            if path == "/blocked" and self.local_host():
                site = html.escape(parse_qs(query).get("site", ["That site"])[0][:100])
                return self.send(200, "<!doctype html><meta charset=utf-8><title>Study Protocol</title>"
                                 "<body style='background:#07080d;color:#dfe4f2;font:18px system-ui;"
                                 f"text-align:center;padding-top:20vh'><h1>{site} is resting</h1>"
                                 "<p>Study Protocol is on. Say &ldquo;Ultron, unlock ...&rdquo;, or use "
                                 "the dashboard to unlock or switch everything off.</p>", "text/html")
            if not self.authorised():
                return self.send(403, {"error": "forbidden"})
            config = assistant.config
            if path == "/api/state":
                since = int(query.split("=")[-1]) if query.startswith("since=") else 0
                pending = assistant.pending
                backend = assistant.brain.backend()
                return self.send(200, {
                    "mode": assistant.mode, "status": assistant.status,
                    "mic": bool(assistant.listener and assistant.listener.is_open),
                    "level": assistant.listener.level if assistant.listener else 0,
                    "log": [e for e in list(assistant.log) if e["id"] > since],
                    "pending": pending["label"] if pending and pending["expires"] > assistant.clock() else None,
                    'voice': config['eleven_voice'],
                    'voiceNotice': getattr(getattr(assistant.speaker,'eleven',None),'notice',''),
                    "model": backend.name, "study": assistant.tools.study.status(),
                    "computer": assistant.computer.state(), "place": config["location"]})
            if path == "/api/settings":
                return self.send(200, {k: config[k] for k in DEFAULTS if k not in FILE_ONLY})
            if path == "/api/data":
                return self.send(200, {"memory": assistant.tools.memory.all(),
                                       "reminders": assistant.tools.reminders.all()})
            return self.send(404, {"error": "not found"})

        def do_POST(self):
            if not self.authorised():
                return self.send(403, {"error": "forbidden"})
            try:
                length = int(self.headers.get("Content-Length", 0))
                if not 0 <= length <= 20000:
                    raise ValueError("Request too large")
                body = json.loads(self.rfile.read(length) or "{}")
                outcome = self.action(body)
            except Exception as error:
                return self.send(400, {"error": str(error)})
            self.send(200, outcome or {"ok": True})

        def action(self, body):
            memory = assistant.tools.memory
            if self.path == '/api/voice/key':
                if not assistant.computer.desktop:
                    raise ValueError('Use the desktop app to set the key.')
                assistant.speaker.eleven.prompt = True
            elif self.path == '/api/voice/list':
                results = assistant.speaker.eleven.voices()
                assistant.speaker.eleven.notice = ''
                return {'voices':results}
            elif self.path == '/api/voice/preview':
                if assistant.mode == 'privacy':
                    raise ValueError('Privacy is on. Switch to Wake before previewing.')
                selected = voice_id(body.get('id'))
                example = EXAMPLES[body['language']]
                assistant.speaker.eleven.notice = 'Preview requested…'
                assistant.jobs.put(('preview',(assistant.revision,assistant.speaker.generation,selected,example)))
            elif self.path == '/api/voice/select':
                selected = voice_id(body.get('id')) if body.get('id') != '' else ''
                if selected and body.get('consent') is not True:
                    raise ValueError('Confirm sending spoken text to ElevenLabs first.')
                config = assistant.config
                config['eleven_voice'] = config.saved['eleven_voice'] = selected
                config.save()
                assistant.speaker.stop()
                assistant.speaker.eleven.notice = 'ElevenLabs enabled.' if selected else 'Mac voices enabled.'
            elif self.path == '/api/computer/request':
                assistant.computer.request_prompt()
            elif self.path == '/api/computer/review':
                assistant.computer.decide(body['id'],body.get('approve') is True)
            elif self.path == '/api/computer/capture':
                question = str(body.get('question','')).strip()[:1000]
                if not question:
                    raise ValueError('Enter a screen question first.')
                return assistant.computer.capture(question)
            elif self.path == "/api/mode":
                if body["mode"] == "ambient" and body.get("cloudConsent") is not True:
                    raise ValueError("Ambient GPT requires consent for this session.")
                assistant.set_mode(body["mode"])
            elif self.path == "/api/stop":
                assistant.stop()
            elif self.path == "/api/study/off":
                assistant.emergency_off()  # direct: works even while Ultron is busy
            elif self.path == "/api/study":
                study = assistant.tools.study
                actions = {"start": lambda: assistant.jobs.put(("text", (assistant.revision, "activate study protocol"))),
                           "pause": study.pause, "resume": study.resume, "restore": study.restore_tabs,
                           "unlock": lambda: study.unlock(body["site"])}
                message = actions[body["action"]]()
                if isinstance(message, str):
                    assistant.add("system", message)
            elif self.path == "/api/message":
                text = str(body["text"]).strip()[:2000]
                if text:
                    assistant.jobs.put(("text", (assistant.revision, text)))
            elif self.path == "/api/confirm":
                assistant.jobs.put(("confirm", body["yes"] is True))
            elif self.path == "/api/settings":
                assistant.config.update_from_ui(body)
            elif self.path == "/api/memory/add":
                memory.add(text=str(body["text"])[:500])
            elif self.path == "/api/memory/edit":
                memory.edit(int(body["id"]), text=str(body["text"])[:500])
            elif self.path == "/api/memory/delete":
                memory.delete(int(body["id"]))
                assistant.brain.forget_conversation()
            elif self.path == "/api/reminder/delete":
                assistant.tools.reminders.delete(int(body["id"]))
            elif self.path == "/api/clear":
                assistant.log.clear()
                assistant.brain.forget_conversation()
            else:
                raise ValueError("Unknown action")

    return Handler


def start_server(assistant, ports=range(8765, 8785)):
    token = secrets.token_urlsafe(24)
    for port in ports:
        try:
            server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(assistant, token))
            break
        except OSError:
            continue
    else:
        raise OSError("No free port for the dashboard")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_address[1]}/"
