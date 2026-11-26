from contextlib import ExitStack, closing
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from app import make_server, open_database, running_server
from initialize import initialize


def request(base, path, fields=None, *, data=None, media=None, accept='application/json'):
    headers = {'Accept': accept}
    if fields is not None:
        data = urlencode(fields, doseq=True).encode('utf-8')
    if media is not None:
        headers['Content-Type'] = media
    try:
        response = urlopen(Request(base + path, data=data, headers=headers), timeout=5)
    except HTTPError as error:
        response = error
    with response:
        body = response.read()
        if accept == 'application/json' and response.headers.get_content_type() == 'application/json':
            body = json.loads(body)
        return response.status, body


def paragraph_form(paragraphs, script_id='water'):
    return {'script_id': script_id, 'paragraph_id': [item[0] for item in paragraphs],
            'text': [item[1] for item in paragraphs], 'source': [item[2] for item in paragraphs]}


class ProjectCase(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory(prefix='caption-regression-')
        self.addCleanup(workspace.cleanup)
        self.data = Path(workspace.name)
        initialize(self.data)
        self.services = {}
        self.urls = {}
        self.ports = {}
        self.start('content')

    def start(self, role, **options):
        if role == 'desk':
            options = {'station_url': self.urls['station'], 'archive_url': self.urls['content'], **options}
        with ExitStack() as startup:
            server = make_server(role, self.data, self.ports.get(role, 0), **options)
            url = startup.enter_context(running_server(server))
            stack = startup.pop_all()
        self.ports[role] = server.server_port
        self.urls[role] = url
        self.services[role] = stack
        self.addCleanup(stack.close)
        return url

    def stop(self, role):
        self.services.pop(role).close()

    def call(self, role, path, fields=None, *, status=200, **options):
        received, body = request(self.urls[role], path, fields, **options)
        self.assertEqual(received, status, body)
        return body

    def count(self, role, table):
        allowed = {'drafts', 'revisions', 'proofs', 'releases', 'receipts', 'sessions', 'handovers'}
        if table not in allowed:
            raise ValueError('未知测试表')
        with closing(open_database(self.data / f'{role}.sqlite3')) as db:
            return db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]

    def freeze(self, paragraphs):
        return self.call('content', '/source/freeze', paragraph_form(paragraphs), status=201)

    def proof(self, paragraphs, columns=3, max_lines=2):
        revision = self.freeze(paragraphs)
        return self.call('content', '/proof/create', {'revision_id': revision['revision_id'],
                         'columns': columns, 'max_lines': max_lines}, status=201)

    def issue(self, paragraphs, columns=3, max_lines=2):
        proof = self.proof(paragraphs, columns, max_lines)
        self.call('content', '/proof/approve', {'proof_id': proof['proof_id']})
        release = self.call('content', '/release/publish', {'proof_id': proof['proof_id']}, status=201)
        return release, self.download(release['release_id'])

    def download(self, release_id):
        return self.call('content', '/release/package?' + urlencode({'release_id': release_id}),
                         accept='application/octet-stream')

    def upload(self, wire, status=200):
        return self.call('station', '/station/upload', data=wire, media='application/json', status=status)

    def show(self, receipt_id, caption_id, status=200):
        return self.call('station', '/station/display', {'receipt_id': receipt_id, 'caption_id': caption_id}, status=status)


class SourceTests(ProjectCase):
    def test_frozen_revision(self):
        original = [('p20', '水汽升起', '卡片 02'), ('p10', '云滴汇成', '卡片 01')]
        changed = [('p10', '云滴汇成', '卡片 01'), ('p20', '水汽上升', '新卡 07')]
        self.call('content', '/source/save', paragraph_form(original))
        revision = self.freeze(original)
        self.call('content', '/source/save', paragraph_form(changed))
        initialize(self.data)
        initialize(self.data)
        current = self.call('content', '/source?script_id=water')
        old = self.call('content', f'/source/revision?revision_id={revision["revision_id"]}')
        expected_original = [{'paragraph_id': 'p20', 'text': '水汽升起', 'source': '卡片 02'},
                             {'paragraph_id': 'p10', 'text': '云滴汇成', 'source': '卡片 01'}]
        self.assertEqual(old['paragraphs'], expected_original)
        self.assertEqual(current['paragraphs'], [{'paragraph_id': 'p10', 'text': '云滴汇成', 'source': '卡片 01'},
                                                 {'paragraph_id': 'p20', 'text': '水汽上升', 'source': '新卡 07'}])
        self.assertEqual(current['script_ids'], ['water'])
        self.assertEqual(current['revision_ids'], [revision['revision_id']])
        self.assertEqual(self.count('content', 'drafts'), 1)
        html = self.call('content', f'/source/revision?revision_id={revision["revision_id"]}', accept='text/html')
        self.assertLess(html.index(b'p20'), html.index(b'p10'))
        self.assertIn('卡片 02'.encode(), html)

    def test_duplicate_paragraph(self):
        revision = self.freeze([('p20', '原文', '原卡')])
        response = self.call('content', '/source/freeze', paragraph_form([
            ('p20', '第一份', '甲卡'), ('p20', '第二份', '乙卡')]), status=400)
        self.assertIn('段号重复', response['error'])
        self.assertEqual(self.count('content', 'revisions'), 1)
        old = self.call('content', f'/source/revision?revision_id={revision["revision_id"]}')
        self.assertEqual(old, revision)
        before = self.call('content', '/source?script_id=water')
        self.call('content', '/source/save', paragraph_form([
            ('p20', '第一份', '甲卡'), ('p20', '第二份', '乙卡')]), status=400)
        self.assertEqual(self.call('content', '/source?script_id=water'), before)

    def test_unknown_script(self):
        self.call('content', '/source/freeze', paragraph_form([('p1', '原文', '原卡')], 'missing'), status=404)
        self.assertEqual(self.count('content', 'revisions'), 0)
