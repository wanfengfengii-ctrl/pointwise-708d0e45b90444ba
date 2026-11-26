from tests.test_source import ProjectCase


class DeskTests(ProjectCase):
    def setUp(self):
        super().setUp()
        self.start('station')
        self.start('desk')

    def _load_captions(self):
        release, wire = self.issue([('p20', '水汽升起', '资料卡 02'), ('p10', '云滴汇成', '资料卡 01')], columns=4)
        receipt_id = self.upload(wire)['receipt']['receipt_id']
        return receipt_id, release['caption_ids']

    def _open(self, label='晨班'):
        return self.call('desk', '/desk/open', {'station_id': 'screen-1', 'label': label}, status=201)

    def _sign(self, session_id, status=200):
        return self.call('desk', '/desk/sign', {'session_id': session_id}, status=status)

    def _claim(self, handover_id):
        return self.call('desk', f'/desk/handover?handover_id={handover_id}')

    def test_handover_readback(self):
        receipt_id, (a, b) = self._load_captions()
        early = self._open()
        self.assertEqual(early['lower_bound'], 0)
        self.show(receipt_id, a)
        self.show(receipt_id, b)
        preview = self.call('desk', f'/desk/session?session_id={early["session_id"]}')
        self.assertEqual(preview['state'], 'pending')
        self.assertEqual([entry['source'] for entry in preview['entries']], ['资料卡 02', '资料卡 01'])
        signed = self._sign(early['session_id'])
        self.assertEqual(signed['entries'], preview['entries'])
        self.assertEqual(signed['upper_bound'], 2)
        self.assertEqual([(item['sequence'], item['caption_id'], item['paragraph_id'], item['lines'], item['source'])
                          for item in signed['entries']],
                         [(1, a, 'p20', ['水汽升起'], '资料卡 02'), (2, b, 'p10', ['云滴汇成'], '资料卡 01')])
        with self.subTest(case='v8.next_session_readback'):
            late = self._open('晚班')
            self.assertEqual(late['lower_bound'], 2)
            self.show(receipt_id, b)
            late_signed = self._sign(late['session_id'])
            self.assertEqual([item['sequence'] for item in late_signed['entries']], [3])
            self.assertNotEqual(late_signed['handover_id'], signed['handover_id'])
            self.stop('desk')
            self.stop('station')
            self.stop('content')
            self.start('desk')
            self.assertEqual(self._claim(signed['handover_id']), signed)
            self.assertEqual(self._sign(early['session_id']), signed)
            page = self.call('desk', f'/desk/handover?handover_id={signed["handover_id"]}', accept='text/html')
            self.assertLess(page.index('资料卡 02'.encode()), page.index('资料卡 01'.encode()))

    def test_sequence_order(self):
        receipt_id, (a, b) = self._load_captions()
        session = self._open()
        shows = [self.show(receipt_id, caption_id)['display'] for caption_id in (b, a, b)]
        self.assertEqual([item['sequence'] for item in shows], [1, 2, 3])
        signed = self._sign(session['session_id'])
        self.assertEqual(signed['entries'], shows)
        self.assertEqual([(item['caption_id'], item['source']) for item in signed['entries']],
                         [(b, '资料卡 01'), (a, '资料卡 02'), (b, '资料卡 01')])
        self.assertEqual(self._claim(signed['handover_id']), signed)

    def test_origin_unavailable(self):
        receipt_id, (a, _) = self._load_captions()
        session = self._open()
        self.show(receipt_id, a)
        self.stop('content')
        failed = self._sign(session['session_id'], status=503)
        self.assertIn('无法领取封存发行', failed['error'])
        self.assertEqual(failed['state'], 'pending')
        self.assertEqual(self.count('desk', 'handovers'), 0)
        self.start('content')
        signed = self._sign(session['session_id'])
        self.assertEqual(signed['entries'][0]['caption_id'], a)
        self.assertEqual(signed['entries'][0]['source'], '资料卡 02')
        self.assertEqual(self.count('desk', 'handovers'), 1)

    def test_unknown_handover(self):
        response = self.call('desk', '/desk/handover?handover_id=999', status=404)
        self.assertIn('未知交班号 999', response['error'])

    def test_empty_handover(self):
        session = self._open()
        rejected = self._sign(session['session_id'], status=409)
        self.assertEqual(rejected['state'], 'pending')
        self.assertIn('没有已确认实显', rejected['error'])
        self.assertEqual(self.count('desk', 'handovers'), 0)

    def test_prior_frame(self):
        receipt_id, (a, _) = self._load_captions()
        self.show(receipt_id, a)
        session = self._open()
        self.assertEqual(session['lower_bound'], 1)
        rejected = self._sign(session['session_id'], status=409)
        self.assertEqual(rejected['state'], 'pending')
        self.assertEqual(self.count('desk', 'handovers'), 0)
        self.assertEqual(self.call('station', '/api/current?station_id=screen-1')['sequence'], 1)

    def test_open_without_station_snapshot(self):
        self.stop('station')
        rejected = self.call('desk', '/desk/open', {'station_id': 'screen-1', 'label': '晨班'}, status=503)
        self.assertIn('确认快照', rejected['error'])
        self.assertEqual(self.count('desk', 'sessions'), 0)
