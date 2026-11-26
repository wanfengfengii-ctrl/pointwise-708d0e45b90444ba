"""馆务换句失答演练：实际办理正常、写前失答与写后失答，展示原单与现画各自的结果。"""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from app import make_server
from initialize import initialize
from station.device import DeviceSimulator


def _call(base, path, fields=None, *, upload=None, status=200):
    headers = {'Accept': 'application/json'}
    data = None
    if fields is not None:
        data = urlencode(fields, doseq=True).encode('utf-8')
    elif upload is not None:
        data = upload
        headers['Content-Type'] = 'application/json'
    try:
        with urlopen(Request(base + path, data, headers), timeout=5) as response:
            code, payload = response.status, json.load(response)
    except HTTPError as error:
        code, payload = error.code, json.loads(error.read())
    if status is not None and code != status:
        raise AssertionError(f'{path}: 期望状态 {status}，实际 {code}：{payload}')
    return payload


def _check(label, actual, expected):
    if actual != expected:
        raise AssertionError(f'{label}: 期望 {expected!r}，实际 {actual!r}')


class Service:
    """可停启的本机服务，重开时沿用同一数据目录与端口。"""

    def __init__(self, role, data, **options):
        self.role, self.data, self.options = role, data, options
        self.port = 0
        self.url = None
        self.server = None
        self.start()

    def start(self):
        self.server = make_server(self.role, self.data, self.port, **self.options)
        self.port = self.server.server_port
        self.url = f'http://127.0.0.1:{self.port}'
        self.thread = Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.02})
        self.thread.start()

    def stop(self):
        if self.server is None:
            return
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()
        self.server = None


def rehearse(mode):
    """办理一次馆务换句演练。mode 为 None、'before' 或 'after'。"""
    with TemporaryDirectory(prefix='display-request-demo-') as directory:
        data = Path(directory)
        initialize(data)
        with closing(sqlite3.connect(data / 'device.sqlite3')) as db, db:
            db.execute('UPDATE frame SET sequence = 6 WHERE singleton = 1')
        content = Service('content', data)
        device = DeviceSimulator(data / 'device.sqlite3')
        station = Service('station', data, device=device)
        desk = Service('desk', data, station_url=station.url, archive_url=content.url)
        try:
            draft = _call(content.url, '/source?script_id=water')
            submitted = {'script_id': draft['script_id']}
            for field in ('paragraph_id', 'text', 'source'):
                submitted[field] = [item[field] for item in draft['paragraphs']]
            revision = _call(content.url, '/source/freeze', submitted, status=201)
            proof = _call(content.url, '/proof/create', {'revision_id': revision['revision_id'],
                                                         'columns': 4, 'max_lines': 3}, status=201)
            _call(content.url, '/proof/approve', {'proof_id': proof['proof_id']})
            release = _call(content.url, '/release/publish', {'proof_id': proof['proof_id']}, status=201)
            with urlopen(content.url + '/release/package?'
                         + urlencode({'release_id': release['release_id']}), timeout=5) as response:
                wire = response.read()
            receipt_id = _call(station.url, '/station/upload', upload=wire)['receipt']['receipt_id']
            a, b = release['caption_ids']
            shown = _call(station.url, '/station/display', {'receipt_id': receipt_id, 'caption_id': a})
            _check('A 成为设备第 7 次显示', shown['display']['sequence'], 7)
            session = _call(desk.url, '/desk/open', {'station_id': 'screen-1', 'label': '水循环午班'},
                            status=201)
            _check('新展次开场游标', session['lower_bound'], 7)
            form = {'station_id': 'screen-1', 'request_id': 'R1', 'receipt_id': receipt_id,
                    'caption_id': b}
            if mode is not None:
                device.fail_next(mode)
            submission = _call(desk.url, '/desk/display-request', form,
                               status=200 if mode is None else 202)
            if mode is None:
                result = submission
            else:
                desk.stop()
                station.stop()
                station.options.pop('device')
                station.start()
                continued = _call(station.url, '/station/display',
                                  {'receipt_id': receipt_id, 'caption_id': b})
                desk.start()
                result = _call(desk.url, '/desk/display-request?station_id=screen-1&request_id=R1')
                result['continued'] = continued['display']
            again = _call(desk.url, '/desk/display-request', form)
            _check('同号同参重投不再换句', again['application'], result['application'])
            conflict = dict(form, caption_id=a)
            _call(desk.url, '/desk/display-request', conflict, status=409)
            _check('同号异参后原结论继续可领',
                   _call(desk.url, '/desk/display-request?station_id=screen-1&request_id=R1')
                   ['application'], result['application'])
            signed = _call(desk.url, '/desk/sign', {'session_id': session['session_id']})
            claimed = _call(desk.url, '/desk/handover?handover_id=' + str(signed['handover_id']))
            _check('核定后的交班领取', claimed, signed)
            return {'submission': submission, 'result': result, 'handover': signed}
        finally:
            desk.stop()
            station.stop()
            content.stop()


def _caption_text(lines):
    return ' / '.join(lines)


def main():
    scenarios = [
        (None, '正常办理', {'state': 'displayed', 'sequence': 8, 'current': 8, 'entries': [8]}),
        ('before', '写前失答', {'state': 'not_displayed', 'sequence': None, 'current': 8,
                              'entries': [8]}),
        ('after', '写后失答', {'state': 'displayed', 'sequence': 8, 'current': 9, 'entries': [8, 9]}),
    ]
    labels = {'pending': '待核', 'not_displayed': '确实未显示', 'displayed': '已显示'}
    evidence = {}
    for mode, title, expected in scenarios:
        outcome = rehearse(mode)
        application = outcome['result']['application']
        current = outcome['result']['current']
        entries = outcome['handover']['entries']
        _check(f'{title} 核定结论', application['state'], expected['state'])
        _check(f'{title} 实显序号', application['sequence'], expected['sequence'])
        _check(f'{title} 现画序号', current['sequence'], expected['current'])
        _check(f'{title} 交班实显', [item['sequence'] for item in entries], expected['entries'])
        sequence = application['sequence']
        conclusion = labels[application['state']] + ('' if sequence is None else f' #{sequence}')
        print(f'== {title} ==')
        print(f'  原单 R1：{conclusion}（固定字幕 {application["caption_id"]}）')
        print(f'  现画 #{current["sequence"]}：{_caption_text(current["lines"])}')
        handover = outcome['handover']
        items = '、'.join(f'#{item["sequence"]} {" / ".join(item["lines"])}（{item["source"]}）'
                          for item in entries)
        print(f'  交班 {handover["handover_id"]}：{items}')
        evidence[title] = {'application': application, 'current_sequence': current['sequence'],
                           'handover_entries': [item['sequence'] for item in entries]}
    print('写前失答未换画，核定确实未显示；写后失答已换画，核定已显示并列出当时的实显序号。')
    print('POINTWISE_SCENARIO ' + json.dumps({'case_id': 'display-request-no-reply',
                                               'oracle': '写前失答设备未换画核定为确实未显示；'
                                                         '写后失答设备已换画核定为已显示并补记实显',
                                               'scenarios': evidence},
                                              ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    main()
