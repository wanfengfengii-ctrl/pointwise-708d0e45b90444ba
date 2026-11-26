import json

from tests.test_source import ProjectCase, paragraph_form


class ReleaseTests(ProjectCase):
    def test_release_readback(self):
        release, original = self.issue([('p20', '甲乙丙丁戊己', '资料卡 A')])
        self.call('content', '/source/save', paragraph_form([('p20', '新正文', '新出处')]))
        self.stop('content')
        self.start('content')
        readback = self.download(release['release_id'])
        self.assertEqual(readback, original)
        package = json.loads(readback)['package']
        self.assertEqual(package['screen'], {'name': '3列×2行', 'columns': 3, 'max_lines': 2})
        self.assertEqual(package['captions'], [{'caption_id': 'R1:1', 'revision_id': 1,
                         'paragraph_id': 'p20', 'source': '资料卡 A', 'lines': ['甲乙丙', '丁戊己']}])

    def test_filtered_origins(self):
        supplied = [('p90', '', '空段卡'), ('p20', '甲乙丙丁戊己', '资料卡 A'), ('p10', '雨', '资料卡 B')]
        release, original = self.issue(supplied)
        self.call('content', '/source/save', paragraph_form([('p20', '改变的正文', '新卡')]))
        readback = self.download(release['release_id'])
        self.assertEqual(readback, original)
        captions = json.loads(readback)['package']['captions']
        actual = [(item['caption_id'], item['paragraph_id'], item['lines'], item['source']) for item in captions]
        expected = [('R1:1', 'p20', ['甲乙丙', '丁戊己'], '资料卡 A'), ('R1:2', 'p10', ['雨'], '资料卡 B')]
        self.assertEqual(actual, expected)
        self.start('station')
        receipt = self.upload(readback)['receipt']
        shown = self.show(receipt['receipt_id'], 'R1:2')['display']
        downstream = (shown['sequence'], shown['caption_id'], shown['paragraph_id'], shown['lines'], shown['source'])
        required = (1, 'R1:2', 'p10', ['雨'], '资料卡 B')
        self.assertEqual(downstream, required)
        evidence = {'case_id': 'v4.filtered_origins', 'input': {'paragraphs': supplied, 'columns': 3, 'max_lines': 2},
                    'expected': expected, 'actual': actual, 'downstream_expected': required, 'downstream_actual': downstream,
                    'code_paths': ['proof/layout.py', 'release/publish.py', 'release/codec.py', 'station/display.py'],
                    'oracle': '跳过 p90 后按原段手工分行，p10 的雨应在首次实显中保留资料卡 B'}
        print('POINTWISE_SCENARIO ' + json.dumps(evidence, ensure_ascii=False, sort_keys=True))

    def test_unknown_release(self):
        result = self.call('content', '/release/package?release_id=R999', status=404)
        self.assertIn('R999', result['error'])
