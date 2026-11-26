from dataclasses import replace
import json

from app import make_server, running_server
from release.codec import decode_package, encode_package
from station.device import DeviceReading, DeviceSimulator
from tests.test_source import ProjectCase, request


CURRENT = '/api/current?station_id=screen-1'
CONFIRMED = '/api/confirmed?station_id=screen-1'


class StationTests(ProjectCase):
    def _issued_pair(self):
        return self.issue([('p20', '甲', '资料卡 02'), ('p10', '乙', '资料卡 01')])

    def _load(self, *, device=None):
        release, wire = self._issued_pair()
        self.start('station', device=device)
        return release, wire, self.upload(wire)['receipt']['receipt_id']

    def test_changed_package(self):
        release, wire, receipt_id = self._load()
        package = decode_package(wire)
        altered = replace(package, captions=(replace(package.captions[0], lines=('改',)), package.captions[1]))
        rejected = self.upload(encode_package(altered), status=409)
        self.assertIn('与原件不同', rejected['error'])
        self.assertEqual(self.count('station', 'receipts'), 1)
        shown = self.show(receipt_id, release['caption_ids'][0])
        self.assertEqual(shown['current']['lines'], ['甲'])
        self.assertEqual(shown['display']['source'], '资料卡 02')

    def test_same_package(self):
        _, wire, receipt_id = self._load()
        formatted = json.dumps(json.loads(wire), ensure_ascii=False, indent=2).encode('utf-8')
        boundary = 'water-package'
        payload = (b'--water-package\r\nContent-Disposition: form-data; name="package"; filename="water.json"\r\n'
                   b'Content-Type: application/json\r\n\r\n' + formatted + b'\r\n--water-package--\r\n')
        receipt = self.call('station', '/station/upload', data=payload,
                            media=f'multipart/form-data; boundary={boundary}')['receipt']
        self.assertEqual(receipt['receipt_id'], receipt_id)
        self.assertEqual(self.count('station', 'receipts'), 1)

    def test_malformed_package(self):
        release, wire, receipt_id = self._load()
        self.upload(wire[:-10], status=400)
        damaged = json.loads(wire)
        damaged['package']['captions'][0]['lines'] = ['改']
        self.upload(json.dumps(damaged).encode(), status=400)
        self.assertEqual(self.count('station', 'receipts'), 1)
        self.assertEqual(self.show(receipt_id, release['caption_ids'][0])['current']['lines'], ['甲'])

    def test_repeat_caption(self):
        release, _, receipt_id = self._load()
        caption_id = release['caption_ids'][0]
        first = self.show(receipt_id, caption_id)['display']
        second = self.show(receipt_id, caption_id)['display']
        self.assertEqual((first['sequence'], second['sequence']), (1, 2))
        self.assertEqual(first['lines'], second['lines'])
        self.assertEqual(self.call('station', CONFIRMED)['displays'], [first, second])
        self.assertEqual(self.call('station', CURRENT), {'station_id': 'screen-1', 'sequence': 2,
                                                         'lines': ['甲'], 'note': None})
        page = self.call('station', '/', accept='text/html')
        self.assertIn('设备现画 · #2'.encode(), page)
        self.assertIn('已确认实显'.encode(), page)

    def test_device_loss_reads(self):
        release, wire = self._issued_pair()
        a, b = release['caption_ids']
        for mode, expected_sequence, expected_lines in (('before', 7, ['甲']), ('after', 8, ['乙'])):
            with self.subTest(mode=mode):
                data = self.data / mode
                data.mkdir()
                path = data / 'device.sqlite3'
                device = DeviceSimulator(path, DeviceReading(6, (), None))
                with running_server(make_server('station', data, device=device)) as base:
                    status, payload = request(base, '/station/upload', data=wire, media='application/json')
                    self.assertEqual(status, 200, payload)
                    receipt_id = payload['receipt']['receipt_id']
                    status, initial = request(base, '/station/display', {'receipt_id': receipt_id, 'caption_id': a})
                    self.assertEqual(status, 200, initial)
                    self.assertEqual(initial['display']['sequence'], 7)
                    self.assertEqual(initial['display']['lines'], ['甲'])
                    device.fail_next(mode)
                    status, failed = request(base, '/station/display', {'receipt_id': receipt_id, 'caption_id': b})
                    self.assertEqual(status, 504, failed)
                    self.assertEqual(failed['current']['sequence'], expected_sequence)
                    self.assertEqual(failed['current']['lines'], expected_lines)
                    self.assertEqual(failed['confirmed']['displays'], [initial['display']])
                with running_server(make_server('station', data)) as base:
                    status, current = request(base, CURRENT)
                    self.assertEqual(status, 200, current)
                    self.assertEqual(current, {'station_id': 'screen-1', 'sequence': expected_sequence,
                                               'lines': expected_lines, 'note': None})
                    status, snapshot = request(base, CONFIRMED)
                    self.assertEqual(status, 200, snapshot)
                    self.assertEqual(snapshot['upper_bound'], 7)
                    self.assertEqual(snapshot['displays'], [initial['display']])
                    status, shown = request(base, '/station/display', {'receipt_id': receipt_id, 'caption_id': b})
                    self.assertEqual(status, 200, shown)
                    self.assertEqual(shown['display']['sequence'], expected_sequence + 1)
                    self.assertEqual(shown['current']['lines'], ['乙'])
                    self.assertEqual(shown['confirmed']['displays'], [initial['display'], shown['display']])

    def test_unknown_caption(self):
        release, _, receipt_id = self._load()
        self.show(receipt_id, release['caption_ids'][0])
        before = self.call('station', CURRENT)
        snapshot = self.call('station', CONFIRMED)
        rejected = self.call('station', '/station/display', {'receipt_id': receipt_id, 'caption_id': 'R1:999'},
                             status=404, accept='text/html')
        self.assertIn('无字幕 R1:999'.encode(), rejected)
        self.assertEqual(self.call('station', CURRENT), before)
        self.assertEqual(self.call('station', CONFIRMED), snapshot)

    def test_device_refusal(self):
        device = DeviceSimulator(self.data / 'device.sqlite3')
        release, _, receipt_id = self._load(device=device)
        self.show(receipt_id, release['caption_ids'][0])
        before = self.call('station', CURRENT)
        snapshot = self.call('station', CONFIRMED)
        device.fail_next('refuse')
        rejected = self.show(receipt_id, release['caption_ids'][1], status=409)
        self.assertIn('设备拒绝', rejected['error'])
        self.assertEqual(self.call('station', CURRENT), before)
        self.assertEqual(self.call('station', CONFIRMED), snapshot)
