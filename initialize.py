import argparse
from contextlib import ExitStack, closing
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from app import ROOT, SCHEMAS, make_server, open_database, prepare_role, running_server
from source.paragraphs import Paragraph
from source.scripts import insert_sample_draft_if_missing
from station.device import DeviceSimulator


def initialize(data):
    data = Path(data)
    databases = {role: prepare_role(role, data) for role in SCHEMAS}
    DeviceSimulator(data / 'device.sqlite3')
    sample = json.loads((ROOT / 'samples' / 'water.json').read_text(encoding='utf-8'))
    paragraphs = tuple(Paragraph(**item) for item in sample['paragraphs'])
    with closing(open_database(databases['content'])) as db:
        insert_sample_draft_if_missing(db, sample['script_id'], paragraphs)


def _call(base, path, fields=None, *, upload=None, raw=False):
    headers = {'Accept': 'application/json'}
    data = None
    if fields is not None:
        data = urlencode(fields, doseq=True).encode('utf-8')
    elif upload is not None:
        data = upload
        headers['Content-Type'] = 'application/json'
    with urlopen(Request(base + path, data, headers), timeout=5) as response:
        return response.read() if raw else json.load(response)


def _check(label, actual, expected):
    if actual != expected:
        raise AssertionError(f'{label}: expected {expected!r}, got {actual!r}')


def demo():
    with TemporaryDirectory(prefix='caption-demo-') as data, ExitStack() as services:
        initialize(data)
        content = services.enter_context(running_server(make_server('content', data)))
        station = services.enter_context(running_server(make_server('station', data)))
        desk = services.enter_context(running_server(make_server('desk', data, station_url=station, archive_url=content)))
        draft = _call(content, '/source?script_id=water')
        submitted = {'script_id': draft['script_id']}
        for field in ('paragraph_id', 'text', 'source'):
            submitted[field] = [item[field] for item in draft['paragraphs']]
        revision = _call(content, '/source/freeze', submitted)
        proof = _call(content, '/proof/create', {'revision_id': revision['revision_id'], 'columns': 4, 'max_lines': 3})
        proof_id = proof['proof_id']
        _call(content, '/proof/approve', {'proof_id': proof_id})
        release = _call(content, '/release/publish', {'proof_id': proof_id})
        wire = _call(content, '/release/package?' + urlencode({'release_id': release['release_id']}), raw=True)
        received = _call(station, '/station/upload', upload=wire)['receipt']
        session = _call(desk, '/desk/open', {'station_id': 'screen-1', 'label': '水循环晨班'})
        actual = [{'paragraph_id': item['paragraph_id'], 'lines': item['lines'], 'source': item['source']}
                  for item in proof['layout']['captions']]
        expected = [{'paragraph_id': 'p20', 'lines': ['水汽升起', '后', '遇冷'], 'source': '水循环资料卡 02'},
                    {'paragraph_id': 'p10', 'lines': ['云滴汇成', '雨'], 'source': '水循环资料卡 01'}]
        _check('校样', actual, expected)
        captions = received['package']['captions']
        for caption, expected_caption in zip(reversed(captions), reversed(expected), strict=True):
            shown = _call(station, '/station/display', {'receipt_id': received['receipt_id'],
                                                       'caption_id': caption['caption_id']})
            _check('设备现画', shown['current']['lines'], expected_caption['lines'])
        signed = _call(desk, '/desk/sign', {'session_id': session['session_id']})
        claimed = _call(desk, '/desk/handover?' + urlencode({'handover_id': signed['handover_id']}))
        _check('按号查领', claimed, signed)
        keys = ('sequence', 'caption_id', 'paragraph_id', 'lines', 'source')
        downstream = [{key: item[key] for key in keys} for item in claimed['entries']]
        needed = [{**expected[1], 'sequence': 1, 'caption_id': 'R1:2'},
                  {**expected[0], 'sequence': 2, 'caption_id': 'R1:1'}]
        _check('按实显顺序签存', downstream, needed)
        print(f'已签存交班 {signed["handover_id"]}，现画 #{claimed["upper_bound"]}')
        evidence = {'case_id': 'v8.sequence_order', 'input': {'draft': draft['paragraphs'],
                    'columns': 4, 'max_lines': 3, 'show': ['R1:2', 'R1:1']},
                    'expected': expected, 'actual': actual, 'downstream_expected': needed,
                    'downstream_actual': downstream,
                    'code_paths': ['proof/linebreak.py', 'proof/layout.py', 'release/publish.py',
                                   'station/display.py', 'desk/collect.py', 'desk/handover.py'],
                    'oracle': '手算固定展样四列断行，从空设备按逆字幕号顺序展示，逐条核对序号和资料卡'}
        print('POINTWISE_SCENARIO ' + json.dumps(evidence, ensure_ascii=False, sort_keys=True))


def main():
    parser = argparse.ArgumentParser(description='补齐水循环固定展样或运行本机演示')
    parser.add_argument('--data', type=Path, default=Path('var'))
    parser.add_argument('--demo', action='store_true')
    args = parser.parse_args()
    if args.demo:
        demo()
    else:
        initialize(args.data)
        print('固定展样已备齐')


if __name__ == '__main__':
    main()
