"""Exercise reconstruction, grouping, leakage boundaries and reproducible selection."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from prepare_data_handoff import (Groups, INPUT_FIELDS, build, canonical,
                                  extract_aihub, segments)
from reconstruct_data_handoff import reconstruct
from finalize_initial_review_packet import finalize


class HandoffTests(unittest.TestCase):
    def test_reconstruction_uses_processed_text_without_answers(self):
        source = {'partNum': 'P1', 'newsTitle': 'original', 'newsContent': 'full\nbody'}
        label = {'newTitle': 'effective', 'clickbaitClass': 0}
        self.assertEqual(extract_aihub({'sourceDataInfo': source, 'labeledDataInfo': label}),
                         ('effective', 'full\nbody', 'full\nbody'))
        source['partNum'] = 'P2'
        label['processSentenceInfo'] = [
            {'sentenceNo': 2, 'sentenceContent': 'second', 'subjectConsistencyYn': 'N'},
            {'sentenceNo': 1, 'sentenceContent': 'first'}]
        self.assertEqual(extract_aihub({'sourceDataInfo': source, 'labeledDataInfo': label}),
                         ('original', 'first\nsecond', 'full\nbody'))
        label['processSentenceInfo'].append({'sentenceNo': 1, 'sentenceContent': 'duplicate'})
        with self.assertRaisesRegex(ValueError, 'duplicate_sentence_number'):
            extract_aihub({'sourceDataInfo': source, 'labeledDataInfo': label})
        source['partNum'] = 'P3'
        with self.assertRaisesRegex(ValueError, 'unknown_part'):
            extract_aihub({'sourceDataInfo': source, 'labeledDataInfo': label})

    def test_offsets_are_unicode_codepoints_and_lossless(self):
        body = '  가😀나다\r\n\n뒤쪽 조건\n  '
        spans = segments(body)
        previous = 0
        restored = ''
        for span in spans:
            restored += body[previous:span['start']] + body[span['start']:span['end']]
            self.assertFalse(body[previous:span['start']].strip())
            previous = span['end']
        restored += body[previous:]
        self.assertEqual(restored, body)
        self.assertEqual(body[spans[0]['start']:spans[0]['end']], '  가😀나다')

    def test_grouping_closes_cross_part_transitive_links(self):
        groups = Groups()
        groups.union('original-A', 'processed-B')
        groups.union('processed-B', 'original-C')
        groups.union('different', 'different')
        self.assertEqual(groups.find('original-A'), groups.find('original-C'))
        self.assertNotEqual(groups.find('different'), groups.find('original-A'))

    def test_end_to_end_drafts_are_neutral_reproducible_and_gated(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            aihub, webis = root / 'aihub', root / 'webis'
            webis.mkdir()
            for split in ('Training', 'Validation'):
                folder = aihub / '01-1.정식개방데이터' / split / '02.라벨링데이터'
                folder.mkdir(parents=True)
                with ZipFile(folder / 'labels.zip', 'w') as z:
                    for part in ('P1', 'P2'):
                        for label in (0, 1):
                            for length in (600, 1400):
                                for i in range(2):
                                    identifier = f'{split}-{part}-{label}-{length}-{i}'
                                    body = identifier + '\n' + '본문 조건. ' * (length // 7)
                                    obj = {'sourceDataInfo': {
                                        'partNum': part, 'newsTitle': 'original ' + identifier,
                                        'newsContent': body, 'newsID': identifier,
                                        'newsCategory': '경제'},
                                        'labeledDataInfo': {'clickbaitClass': label,
                                            'newTitle': 'effective ' + identifier,
                                            'processSentenceInfo': [
                                                {'sentenceNo': 1, 'sentenceContent': body}]}}
                                    z.writestr(identifier + '.json', canonical(obj))
            with ZipFile(webis / 'clickbait17-train-170630.zip', 'w') as z:
                instances = [
                    {'id': 'w1', 'postText': ['A neutral example'],
                     'targetParagraphs': ['Body. ' * 150]},
                    {'id': 'w2', 'postText': [], 'targetParagraphs': ['No title']}]
                # Reversed truth order verifies ID joining rather than line joining.
                truth = [{'id': 'w2', 'truthClass': 'clickbait'},
                         {'id': 'w1', 'truthClass': 'no-clickbait'}]
                for file, rows in (('instances', instances), ('truth', truth)):
                    z.writestr('internal/' + file + '.jsonl',
                               ''.join(canonical(r) + '\n' for r in rows))
            outputs = [root / 'first', root / 'second']
            for out in outputs:
                with redirect_stdout(io.StringIO()):
                    build(aihub, webis, out)
                summary = json.loads((out / 'summary.json').read_text())
                self.assertEqual(summary['technical_drafts'], 3)
                self.assertEqual(summary['initial_review_proposal'], 8)
                self.assertEqual(summary['selected_group_intersection'], 0)
                self.assertEqual(summary['errors'], 0)
                self.assertEqual(summary['webis_records_missing_title_or_body'], 1)
                inputs = [json.loads(line) for file in
                          ('technical/inputs.pending.jsonl', 'independent/articles.pending.jsonl')
                          for line in (out / file).read_text().splitlines()]
                self.assertEqual(len({r['source_group_id'] for r in inputs}), 11)
                for row in inputs:
                    self.assertEqual(set(row), INPUT_FIELDS)
                    self.assertIsNone(row['rights']['inference'])
                    self.assertEqual(row['display_context']['status'], 'unavailable')
                    self.assertNotIn('source_label', row)
                    self.assertNotIn('newsID', row)
                    if row['case_id'].startswith('CASE-'):
                        self.assertTrue(row['exposure']['reserved'])
                        self.assertEqual(row['exposure']['purpose'], 'initial_independent_review')
                    else:
                        self.assertFalse(row['exposure']['reserved'])
                template = (out / 'independent/blank_judgments.jsonl').read_text()
                self.assertNotIn('"score":0', template)
                self.assertEqual(template.count('"status":"not_started"'), 24)
                with self.assertRaisesRegex(ValueError, 'new output directory'):
                    build(aihub, webis, out)
            for file in ('technical/inputs.pending.jsonl', 'independent/articles.pending.jsonl'):
                self.assertEqual((outputs[0] / file).read_bytes(), (outputs[1] / file).read_bytes())
            for role, original in (('technical', 'inputs.pending.jsonl'),
                                   ('independent', 'articles.pending.jsonl')):
                recipe_path = outputs[0] / role / 'selection.recipe.json'
                restored = root / ('reconstructed-' + role)
                receipt = reconstruct(recipe_path, aihub, webis, restored)
                self.assertTrue(receipt['all_input_hashes_match'])
                self.assertEqual((restored / 'inputs.pending.jsonl').read_bytes(),
                                 (outputs[0] / role / original).read_bytes())
                recipe = json.loads(recipe_path.read_text())
                recipe['entries'][0]['metadata']['rights']['inference'] = True
                tampered = root / ('tampered-' + role + '.json')
                tampered.write_text(canonical(recipe))
                with self.assertRaisesRegex(ValueError, 'must_not_grant_permission'):
                    reconstruct(tampered, aihub, webis, root / ('bad-' + role))
            decision = Path(__file__).resolve().parents[1] / 'docs/data/INITIAL_REVIEW_DECISION_2026-11-07.json'
            approved = root / 'approved-context'
            finalize(outputs[0] / 'independent', decision, approved)
            before = [json.loads(s) for s in (outputs[0] / 'independent/articles.pending.jsonl').read_text().splitlines()]
            after = [json.loads(s) for s in (approved / 'articles.jsonl').read_text().splitlines()]
            for old, new in zip(before, after):
                for field in ('case_id', 'source_group_id', 'title', 'body', 'body_version', 'segments', 'rights', 'exposure'):
                    self.assertEqual(old[field], new[field])
                self.assertEqual(new['display_context'], {'status': 'absent', 'text': ''})
                self.assertNotEqual(old['context_version'], new['context_version'])
            with ZipFile(approved.with_suffix('.zip')) as z:
                self.assertEqual(len(z.namelist()), 6)
                self.assertTrue(all('private' not in name for name in z.namelist()))
            forms_path = outputs[0] / 'independent/blank_judgments.jsonl'
            forms = [json.loads(s) for s in forms_path.read_text().splitlines()]
            forms[0]['axes']['IG']['score'] = 0
            forms_path.write_text(''.join(canonical(s)+'\n' for s in forms))
            with self.assertRaisesRegex(ValueError, 'existing human judgment'):
                finalize(outputs[0] / 'independent', decision, root / 'must-not-overwrite')


if __name__ == '__main__':
    unittest.main()
