import argparse
from contextlib import closing, contextmanager
from dataclasses import dataclass
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
from threading import Thread
from urllib.parse import parse_qs, urlsplit

from desk.collect import StationReadError
from desk.handover import create_handover_schema
from desk.reconcile import ReconciliationError
from desk.requests import create_desk_request_schema
from desk.sessions import create_session_schema
from desk.views import (render_desk, render_display_request as render_desk_display_request,
                        render_handover, render_session, submit_display_request as
                        submit_desk_display_request, submit_handover, submit_open_session)
from proof.approval import ProofStateError, create_proof_schema
from proof.views import render_proof, submit_approval, submit_proof
from release.archive import create_release_schema
from release.views import download_release, render_release_form, submit_release
from source.revisions import create_revision_schema
from source.scripts import create_draft_schema
from source.views import render_revision, render_script_editor, submit_draft, submit_freeze
from station.device import DeviceSimulator
from station.history import create_history_schema
from station.intake import create_receipt_schema
from station.requests import create_request_schema
from station.views import (confirmed_displays_response, current_frame_response,
                           render_display_request, render_station, submit_display,
                           submit_display_request, submit_upload)
from web import Page, Problem, RawResponse, Request, html_document, link, text


ROOT = Path(__file__).resolve().parent
ROLE_TITLES = {'content': '内容工作台', 'station': '现场展台', 'desk': '馆务台'}
SCHEMAS = {
    'content': (create_draft_schema, create_revision_schema, create_proof_schema, create_release_schema),
    'station': (create_receipt_schema, create_history_schema, create_request_schema),
    'desk': (create_session_schema, create_handover_schema, create_desk_request_schema),
}
ROUTES = {
    'content': {
        ('GET', '/'): render_script_editor,
        ('GET', '/source'): render_script_editor,
        ('POST', '/source/save'): submit_draft,
        ('POST', '/source/freeze'): submit_freeze,
        ('GET', '/source/revision'): render_revision,
        ('POST', '/proof/create'): submit_proof,
        ('GET', '/proof'): render_proof,
        ('POST', '/proof/approve'): submit_approval,
        ('GET', '/release'): render_release_form,
        ('POST', '/release/publish'): submit_release,
        ('GET', '/release/package'): download_release,
    },
    'station': {
        ('GET', '/'): render_station,
        ('GET', '/station'): render_station,
        ('POST', '/station/upload'): submit_upload,
        ('POST', '/station/display'): submit_display,
        ('GET', '/api/current'): current_frame_response,
        ('GET', '/api/confirmed'): confirmed_displays_response,
        ('POST', '/api/display-request'): submit_display_request,
        ('GET', '/api/display-request'): render_display_request,
    },
    'desk': {
        ('GET', '/'): render_desk,
        ('POST', '/desk/open'): submit_open_session,
        ('GET', '/desk/session'): render_session,
        ('POST', '/desk/sign'): submit_handover,
        ('GET', '/desk/handover'): render_handover,
        ('POST', '/desk/display-request'): submit_desk_display_request,
        ('GET', '/desk/display-request'): render_desk_display_request,
    },
}


@dataclass(frozen=True)
class Context:
    db: sqlite3.Connection
    station_id: str
    station_url: str
    archive_url: str
    device: DeviceSimulator | None


def open_database(path):
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


def prepare_role(role, data):
    data = Path(data)
    data.mkdir(parents=True, exist_ok=True)
    database = data / f'{role}.sqlite3'
    with closing(open_database(database)) as db, db:
        for create_schema in SCHEMAS[role]:
            create_schema(db)
    return database


def _form_fields(encoded):
    return parse_qs(encoded, keep_blank_values=True, errors='strict', max_num_fields=10000)


def _multipart_package(content_type, body):
    prefix = f'Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n'.encode('ascii')
    message = BytesParser(policy=policy.default).parsebytes(prefix + body)
    if message.defects or not message.is_multipart():
        raise ValueError('上传表单格式无效')
    parts = [part for part in message.iter_parts()
             if part.get_content_disposition() == 'form-data'
             and part.get_param('name', header='content-disposition') == 'package']
    if len(parts) != 1 or not parts[0].get_filename() or parts[0].is_multipart():
        raise ValueError('请选择一份字幕包文件')
    payload = parts[0].get_payload(decode=True)
    if payload is None or parts[0].defects:
        raise ValueError('无法读取上传的文件')
    return payload


def _request(handler, parsed):
    query = _form_fields(parsed.query)
    if handler.command != 'POST':
        return Request(query=query)
    size = int(handler.headers.get('Content-Length', '0'))
    if size < 0 or size > 8 * 1024 * 1024:
        raise Problem(413, '提交内容过大')
    body = handler.rfile.read(size)
    if len(body) != size:
        raise ValueError('提交内容不完整')
    content_type = handler.headers.get_content_type()
    if parsed.path == '/station/upload':
        if content_type == 'application/json':
            return Request(query=query, upload=body)
        if content_type == 'multipart/form-data':
            return Request(query=query, upload=_multipart_package(handler.headers['Content-Type'], body))
    if content_type == 'application/x-www-form-urlencoded':
        return Request(query=query, form=_form_fields(body.decode('utf-8')))
    raise Problem(415, '不支持的提交格式')


def _error(status, message):
    return Page('办理失败', f'<p role="alert">{text(message)}</p><p>{link("/", "返回工作台")}</p>',
                {'error': message}, status)


def make_server(role, data, port=0, *, station_id='screen-1',
                station_url='http://127.0.0.1:8012', archive_url='http://127.0.0.1:8011', device=None):
    data = Path(data)
    database = prepare_role(role, data)
    if role == 'station' and device is None:
        device = DeviceSimulator(data / 'device.sqlite3')
    routes = ROUTES[role]
    stylesheet = (ROOT / 'style.css').read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self._serve()

        def do_POST(self):
            self._serve()

        def _route(self):
            parsed = urlsplit(self.path)
            if self.command == 'GET' and parsed.path == '/style.css':
                return RawResponse(stylesheet, 'text/css; charset=utf-8')
            action = routes.get((self.command, parsed.path))
            if action is None:
                raise Problem(404, '没有这个入口')
            request = _request(self, parsed)
            with closing(open_database(database)) as db:
                return action(Context(db, station_id, station_url, archive_url, device), request)

        def _serve(self):
            try:
                result = self._route()
            except Problem as error:
                result = _error(error.status, str(error))
            except KeyError as error:
                result = _error(404, error.args[0])
            except ProofStateError as error:
                result = _error(409, str(error))
            except (StationReadError, ReconciliationError) as error:
                result = _error(503, str(error))
            except ValueError as error:
                result = _error(400, str(error))
            if isinstance(result, RawResponse):
                self._send(result.status, result.content_type, result.body, result.filename)
            elif 'application/json' in self.headers.get('Accept', '').split(',')[0].split(';')[0].strip().lower():
                payload = json.dumps(result.data, ensure_ascii=False).encode('utf-8')
                self._send(result.status, 'application/json; charset=utf-8', payload)
            else:
                self._send(result.status, 'text/html; charset=utf-8', html_document(ROLE_TITLES[role], result))

        def _send(self, status, content_type, body, filename=None):
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Vary', 'Accept')
            if filename:
                self.send_header('Content-Disposition', f'attachment; filename="{filename}"')
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):
            if self.server.log_requests:
                super().log_message(format, *args)

    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    server.log_requests = False
    return server


@contextmanager
def running_server(server):
    thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02})
    with server:
        thread.start()
        try:
            yield f'http://127.0.0.1:{server.server_port}'
        finally:
            server.shutdown()
            thread.join()


def main():
    parser = argparse.ArgumentParser(description='榆桥科学馆字幕工作台')
    parser.add_argument('role', choices=ROLE_TITLES)
    parser.add_argument('--data', type=Path, default=Path('var'))
    parser.add_argument('--port', type=int)
    parser.add_argument('--station-id', default='screen-1')
    parser.add_argument('--station-url', default='http://127.0.0.1:8012')
    parser.add_argument('--archive-url', default='http://127.0.0.1:8011')
    args = parser.parse_args()
    default_port = {'content': 8011, 'station': 8012, 'desk': 8013}[args.role]
    port = default_port if args.port is None else args.port
    with make_server(args.role, args.data, port, station_id=args.station_id,
                     station_url=args.station_url, archive_url=args.archive_url) as server:
        server.log_requests = True
        print(f'{ROLE_TITLES[args.role]} http://127.0.0.1:{server.server_port}/', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == '__main__':
    main()
