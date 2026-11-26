from tests.test_source import ProjectCase


class ProofTests(ProjectCase):
    def test_screen_overflow(self):
        proof = self.proof([('p20', '甲乙丙丁戊己庚', '卡片 02')])
        self.assertEqual(proof['layout']['captions'][0]['lines'], ['甲乙丙', '丁戊己', '庚'])
        self.assertIn('需要 3 行', proof['layout']['diagnostics'][0])
        rejected = self.call('content', '/proof/approve', {'proof_id': proof['proof_id']}, status=409)
        self.assertFalse(rejected['approved'])
        self.call('content', '/release/publish', {'proof_id': proof['proof_id']}, status=409)
        self.assertEqual(self.count('content', 'releases'), 0)

    def test_explicit_break_overflow(self):
        proof = self.proof([('p20', '甲乙\n\n丙丁', '卡片 02')])
        self.assertEqual(proof['layout']['captions'][0]['lines'], ['甲乙', '', '丙丁'])
        self.assertIn('需要 3 行', proof['layout']['diagnostics'][0])
        html = self.call('content', f'/proof?proof_id={proof["proof_id"]}', accept='text/html')
        self.assertIn('<span>甲乙</span><span>&#160;</span><span>丙丁</span>'.encode(), html)
        self.call('content', '/proof/approve', {'proof_id': proof['proof_id']}, status=409)
        self.call('content', '/release/publish', {'proof_id': proof['proof_id']}, status=409)
        other = self.proof([('p20', '\r\n甲 \r乙\n', '卡片 02')], max_lines=4)
        self.assertEqual(other['layout']['captions'][0]['lines'], ['', '甲 ', '乙', ''])
        approved = self.call('content', '/proof/approve', {'proof_id': other['proof_id']})
        self.assertTrue(approved['approved'])

    def test_empty_proof(self):
        proof = self.proof([('p1', '', '卡片 01'), ('p2', '\n\r\r\n', '卡片 02')])
        self.assertEqual(proof['layout']['captions'], [])
        self.assertEqual(proof['layout']['diagnostics'], ['全稿没有可播放的字幕'])
        self.call('content', '/proof/approve', {'proof_id': proof['proof_id']}, status=409)
        self.call('content', '/release/publish', {'proof_id': proof['proof_id']}, status=409)
        self.assertEqual(self.count('content', 'releases'), 0)

    def test_unknown_revision(self):
        self.call('content', '/proof/create', {'revision_id': 123, 'columns': 3, 'max_lines': 2}, status=404)
        self.assertEqual(self.count('content', 'proofs'), 0)
        revision = self.freeze([('p20', '甲乙', '卡片 02')])
        self.call('content', '/proof/create', {'revision_id': revision['revision_id'],
                  'columns': 0, 'max_lines': 2}, status=400)
        self.assertEqual(self.count('content', 'proofs'), 0)
