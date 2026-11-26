from contextlib import closing

from app import open_database
from station.device import DeviceSimulator
from tests.test_source import ProjectCase


CURRENT = '/api/current?station_id=screen-1'
STATION_REQUEST = '/api/display-request?station_id=screen-1&request_id=R1'
DESK_REQUEST = '/desk/display-request?station_id=screen-1&request_id=R1'


class DisplayRequestTests(ProjectCase):
    def setUp(self):
        super().setUp()
        with closing(open_database(self.data / 'device.sqlite3')) as db, db:
            db.execute('UPDATE frame SET sequence = 6, lines_json = "[]", note = NULL'
                       ' WHERE singleton = 1')
        self.device = DeviceSimulator(self.data / 'device.sqlite3')
        self.start('station', device=self.device)
        self.start('desk')
        release, wire = self.issue([('p20', '水汽升起', '资料卡 02'), ('p10', '云滴汇成', '资料卡 01')],
                                   columns=4, max_lines=3)
        self.receipt_id = self.upload(wire)['receipt']['receipt_id']
        self.a, self.b = release['caption_ids']
        shown = self.show(self.receipt_id, self.a)
        self.assertEqual(shown['display']['sequence'], 7)
        self.session = self.call('desk', '/desk/open', {'station_id': 'screen-1', 'label': '午班'},
                                 status=201)
        self.assertEqual(self.session['lower_bound'], 7)

    def _submit(self, caption_id, request_id='R1', status=200):
        return self.call('desk', '/desk/display-request',
                         {'station_id': 'screen-1', 'request_id': request_id,
                          'receipt_id': self.receipt_id, 'caption_id': caption_id}, status=status)

    def _query(self, request_id='R1', status=200):
        return self.call('desk', f'/desk/display-request?station_id=screen-1&request_id={request_id}',
                         status=status)

    def _station_query(self, request_id='R1', status=200):
        return self.call('station', f'/api/display-request?station_id=screen-1&request_id={request_id}',
                         status=status)

    def _sign(self):
        return self.call('desk', '/desk/sign', {'session_id': self.session['session_id']})

    def _claim(self, handover_id):
        return self.call('desk', f'/desk/handover?handover_id={handover_id}')

    def test_normal_request(self):
        submission = self._submit(self.b)
        expected = {'station_id': 'screen-1', 'request_id': 'R1', 'receipt_id': self.receipt_id,
                    'caption_id': self.b, 'state': 'displayed', 'sequence': 8}
        self.assertEqual(submission['application'], expected)
        self.assertEqual(submission['current']['lines'], ['云滴汇成'])
        self.assertEqual(submission['current']['sequence'], 8)
        self.assertEqual(self._query()['application'], expected)
        self.assertEqual(self._station_query(), expected)
        again = self._submit(self.b)
        self.assertEqual(again['application'], expected)
        self.assertEqual(self.call('station', CURRENT)['sequence'], 8)
        self._submit(self.a, status=409)
        self.assertEqual(self._query()['application'], expected)
        self.assertEqual(self.call('station', CURRENT)['sequence'], 8)
        signed = self._sign()
        self.assertEqual([(item['sequence'], item['caption_id'], item['source'])
                          for item in signed['entries']], [(8, self.b, '资料卡 01')])
        self.stop('desk')
        self.start('desk')
        self.assertEqual(self._claim(signed['handover_id']), signed)
        self.assertEqual(self._query()['application'], expected)

    def _failure_rehearsal(self, mode):
        self.device.fail_next(mode)
        submission = self._submit(self.b, status=202)
        self.assertEqual(submission['application'],
                         {'station_id': 'screen-1', 'request_id': 'R1', 'receipt_id': self.receipt_id,
                          'caption_id': self.b, 'state': 'pending', 'sequence': None})
        self.stop('desk')
        self.stop('station')
        self.start('station')
        shown = self.show(self.receipt_id, self.b)
        self.start('desk')
        return submission, shown

    def test_no_reply_before_write(self):
        submission, shown = self._failure_rehearsal('before')
        self.assertEqual(submission['current']['sequence'], 7)
        self.assertEqual(shown['display']['sequence'], 8)
        result = self._query()
        self.assertEqual(result['application']['state'], 'not_displayed')
        self.assertIsNone(result['application']['sequence'])
        self.assertEqual(result['current']['sequence'], 8)
        self.assertEqual(result['current']['lines'], ['云滴汇成'])
        self.assertEqual(self._station_query()['state'], 'not_displayed')
        again = self._submit(self.b)
        self.assertEqual(again['application']['state'], 'not_displayed')
        self.assertEqual(self.call('station', CURRENT)['sequence'], 8)
        self._submit(self.a, status=409)
        self.assertEqual(self._query()['application']['state'], 'not_displayed')
        signed = self._sign()
        self.assertEqual([(item['sequence'], item['caption_id'], item['source'])
                          for item in signed['entries']], [(8, self.b, '资料卡 01')])
        self.assertEqual(self._claim(signed['handover_id']), signed)

    def test_no_reply_after_write(self):
        submission, shown = self._failure_rehearsal('after')
        self.assertEqual(submission['current']['sequence'], 8)
        self.assertEqual(shown['display']['sequence'], 9)
        result = self._query()
        self.assertEqual(result['application']['state'], 'displayed')
        self.assertEqual(result['application']['sequence'], 8)
        self.assertEqual(result['current']['sequence'], 9)
        self.assertEqual(result['current']['lines'], ['云滴汇成'])
        station_record = self._station_query()
        self.assertEqual(station_record['state'], 'displayed')
        self.assertEqual(station_record['sequence'], 8)
        again = self._submit(self.b)
        self.assertEqual(again['application']['sequence'], 8)
        self.assertEqual(self.call('station', CURRENT)['sequence'], 9)
        self._submit(self.a, status=409)
        self.assertEqual(self._query()['application']['sequence'], 8)
        signed = self._sign()
        self.assertEqual([(item['sequence'], item['caption_id'], item['source'])
                          for item in signed['entries']],
                         [(8, self.b, '资料卡 01'), (9, self.b, '资料卡 01')])
        self.stop('station')
        self.stop('content')
        self.assertEqual(self._claim(signed['handover_id']), signed)

    def test_query_settles_without_device_write(self):
        self.device.fail_next('after')
        self._submit(self.b, status=202)
        result = self._query()
        self.assertEqual(result['application']['state'], 'displayed')
        self.assertEqual(result['application']['sequence'], 8)
        self.assertEqual(result['current']['sequence'], 8)
        snapshot = self.call('station', '/api/confirmed?station_id=screen-1')
        self.assertEqual([item['sequence'] for item in snapshot['displays']], [7, 8])
        self.assertEqual(self.call('station', CURRENT)['sequence'], 8)

    def test_station_unreachable_keeps_pending(self):
        self.stop('station')
        submission = self._submit(self.b, status=202)
        self.assertEqual(submission['application']['state'], 'pending')
        self.assertIsNone(submission['current'])
        self.start('station')
        result = self._query(status=202)
        self.assertEqual(result['application']['state'], 'pending')
        self.assertEqual(result['current']['sequence'], 7)

    def test_unknown_request_and_caption(self):
        self._query('missing', status=404)
        self._station_query('missing', status=404)
        self._submit('R1:99', status=404)
        self._query(status=404)
        self.assertEqual(self.call('station', CURRENT)['sequence'], 7)

    def test_station_api_conflict(self):
        fields = {'station_id': 'screen-1', 'request_id': 'R9', 'receipt_id': self.receipt_id,
                  'caption_id': self.b}
        placed = self.call('station', '/api/display-request', fields)
        self.assertEqual(placed['state'], 'displayed')
        self.assertEqual(placed['sequence'], 8)
        again = self.call('station', '/api/display-request', fields)
        self.assertEqual(again, placed)
        self.assertEqual(self.call('station', CURRENT)['sequence'], 8)
        self.call('station', '/api/display-request', {**fields, 'caption_id': self.a}, status=409)
        self.assertEqual(self._station_query('R9'), placed)
        self.assertEqual(self.call('station', CURRENT)['sequence'], 8)

    def test_desk_page_markup(self):
        self._submit(self.b)
        page = self.call('desk', DESK_REQUEST, accept='text/html')
        self.assertIn('固定字幕'.encode(), page)
        self.assertIn('办理状态'.encode(), page)
        self.assertIn('设备现画'.encode(), page)
        home = self.call('desk', '/', accept='text/html')
        self.assertIn('提交换句申请'.encode(), home)
        self.assertIn('查单'.encode(), home)
