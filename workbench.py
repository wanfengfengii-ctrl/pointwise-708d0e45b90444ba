import argparse
from contextlib import ExitStack, contextmanager
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from app import make_server, running_server
from initialize import initialize
from web import Page, html_document, link


def make_gateway(host, port, origins):
    ports = {role: urlsplit(origin).port for role, origin in origins.items()}
    home = html_document("榆桥科学馆", Page("字幕工作台", "<ul>" + "".join(
        f"<li>{link(path, label)}</li>" for path, label in (
            ("/source?script_id=water", "内容工作台"),
            ("/station", "现场展台"), ("/desk", "馆务台"),
        )) + "</ul>", {}))

    class Gateway(BaseHTTPRequestHandler):
        def do_GET(self):
            if urlsplit(self.path).path == "/":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(home)))
                self.end_headers()
                self.wfile.write(home)
            else:
                self.forward()

        def do_POST(self):
            self.forward()

        def forward(self):
            parsed = urlsplit(self.path)
            prefix = parsed.path.split("/", 2)[1]
            role = "station" if prefix in {"station", "api"} else "desk" if prefix == "desk" else "content"
            target = ("/" + ("?" + parsed.query if parsed.query else "")) if parsed.path == "/desk" else self.path
            headers = {name: self.headers[name] for name in ("Accept", "Content-Type") if name in self.headers}
            data = None
            if self.command == "POST":
                try:
                    size = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    self.send_error(400)
                    return
                if not 0 <= size <= 8 * 1024 * 1024:
                    self.send_error(413)
                    return
                data = self.rfile.read(size)
                if len(data) != size:
                    self.send_error(400)
                    return
            upstream = HTTPConnection("127.0.0.1", ports[role], timeout=15)
            try:
                upstream.request(self.command, target, body=data, headers=headers)
                with upstream.getresponse() as reply:
                    response_headers = {name: reply.getheader(name) for name in (
                        "Content-Type", "Content-Disposition", "Vary", "Location")}
                    payload = reply.read()
                    status = reply.status
            except (OSError, HTTPException):
                self.send_error(502)
                return
            finally:
                upstream.close()
            self.send_response(status)
            for name, value in response_headers.items():
                if value is not None:
                    self.send_header(name, value)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    return ThreadingHTTPServer((host, port), Gateway)


@contextmanager
def workbench(data, host, port):
    with ExitStack() as services:
        initialize(data)
        content = services.enter_context(running_server(make_server("content", data)))
        station = services.enter_context(running_server(make_server("station", data)))
        desk = services.enter_context(running_server(make_server("desk", data, station_url=station, archive_url=content)))
        with make_gateway(host, port, {"content": content, "station": station, "desk": desk}) as gateway:
            yield gateway


def main():
    parser = argparse.ArgumentParser(description="从浏览器打开字幕工作台")
    parser.add_argument("--host", choices=["127.0.0.1"], default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8010)
    parser.add_argument("--data", type=Path)
    options = parser.parse_args()
    with ExitStack() as stack:
        directory = options.data if options.data is not None else stack.enter_context(TemporaryDirectory())
        gateway = stack.enter_context(workbench(directory, options.host, options.port))
        gateway.serve_forever()


if __name__ == "__main__":
    main()
