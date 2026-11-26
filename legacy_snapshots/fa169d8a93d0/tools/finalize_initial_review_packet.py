"""Apply a recorded test condition to eight neutral review drafts, without scoring them."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from prepare_data_handoff import canonical, sha, write_json, write_jsonl


def finalize(source, decision_path, output):
    if output.exists():
        raise ValueError('Use a new output directory.')
    archive = output.with_suffix('.zip')
    if archive.exists():
        raise ValueError('Packet archive already exists.')
    decision = json.loads(decision_path.read_text(encoding='utf-8'))
    if (decision.get('decision_author') != 'Hangi-n42'
            or decision.get('scope') != 'initial_review_test_condition_only'
            or decision.get('approved_initial_count') != 8
            or decision.get('reader_view') != {
                'title': 'full', 'introduction': 'not_displayed_in_test', 'title_truncation': False}
            or decision.get('assessor_view') != {
                'human': ['full_title', 'full_body'], 'model': ['full_title', 'full_body']}):
        raise ValueError('Unsupported or incomplete recorded test decision.')
    rows = [json.loads(line) for line in (source / 'articles.pending.jsonl').read_text(encoding='utf-8').splitlines()]
    blank = [json.loads(line) for line in (source / 'blank_judgments.jsonl').read_text(encoding='utf-8').splitlines()]
    if len(rows) != 8 or len({r['case_id'] for r in rows}) != 8:
        raise ValueError('Eight distinct preselected cases required.')
    if len({r['source_group_id'] for r in rows}) != 8:
        raise ValueError('Review groups overlap.')
    if {r['case_id'] for r in rows} != {r['case_id'] for r in blank} or len(blank) != 8:
        raise ValueError('Blank forms do not match the articles.')
    context_version = 'test-title-only-v1:' + sha(canonical({
        'reader_view': decision['reader_view'], 'assessor_view': decision['assessor_view'],
        'source_url': decision['source_url']}))
    preserved = {r['case_id']: (r['title'], r['body'], r['body_version'], r['segments']) for r in rows}
    for row in rows:
        if (row['rights'] != {'inference': None, 'quotation': None}
                or row['exposure'] != {'purpose': 'initial_independent_review', 'reserved': True}
                or row['body_version'] != 'sha256:' + sha(row['body'])):
            raise ValueError('Unexpected permissions, exposure, or body hash.')
        row['context_version'] = context_version
        row['display_context'] = {'status': 'absent', 'text': ''}
    for form in blank:
        if any(axis['status'] != 'not_started' or axis['score'] is not None
               for axis in form['axes'].values()):
            raise ValueError('Refusing to rewrite an existing human judgment.')
        form['context_version'] = context_version
    output.mkdir(parents=True, mode=0o700)
    write_jsonl(output / 'articles.jsonl', rows)
    write_jsonl(output / 'blank_judgments.jsonl', blank)
    instructions = (
        'CLUE 초기 독립 판정 8건 · 시험 조건 확정본\n\n'
        '독자: 전체 제목만 봄. 소개문 없음, 제목 잘림 없음은 이번 시험 조건.\n'
        '판정자와 모델의 입력: 전체 제목과 전체 본문. 원 뉴스 화면 문맥은 미확보.\n'
        '이번 문맥 합의를 원래 뉴스 화면의 실제 소개 부재로 해석하지 않음.\n'
        '기사 원문·정답이나 AI 결과를 새로 생성하지 않았으며 기존 8건의 텍스트 유지.\n\n'
        '판정 순서\n'
        '1. 각자 별도 로컬 폴더에 복사. 두 최초본 제출 전 상대 판정·AI 결과 미열람.\n'
        '2. review_articles.txt에서 제목·본문 전체 확인. source/private 자료는 열람하지 않음.\n'
        '3. blank_judgments.jsonl을 본인의 별도 사본으로 작성. 미작성과 null·0 구분.\n'
        '4. IG·SE·HCI별 점수, 정확한 본문 인용·문단ID·이유·조건·소요 기록.\n'
        '5. 원천 정답을 본 기억·AI 결과 열람이 있으면 노출 이력 기재.\n'
        '6. 원 최초본을 보존하고 두 사람 모두 제출 후 별도 조정. 공유 폴더의 같은 답안 파일에 함께 쓰지 않음.\n\n'
        '주의: 이 묶음은 사람 판정용이며 개발자 추론용3건과 분리. 현재 모델 전송 예약 유지.\n'
        '문맥/분량 합의는 추론·인용·외부 전송 권리나 공개 승인을 대신하지 않음.\n'
        '기사 주제 적합성·입력 부족·미포괄도 검토하며 임의 AI 판정으로 사람 최초본을 채우지 않음.\n\n'
        '팀장 결정: ' + decision['source_url'] + '\n'
        '문맥 버전: ' + context_version + '\n')
    (output / 'README.txt').write_text(instructions, encoding='utf-8')
    text = [instructions]
    for row in rows:
        text.extend(['\n' + '=' * 48, row['case_id'], '본문 버전: ' + row['body_version'],
                     '\n[제목 전체]', row['title'], '\n[판정자용 전체 본문]'])
        for segment in row['segments']:
            text.extend(['[' + segment['id'] + ']', row['body'][segment['start']:segment['end']]])
        assert preserved[row['case_id']] == (row['title'], row['body'], row['body_version'], row['segments'])
    (output / 'review_articles.txt').write_text('\n'.join(text) + '\n', encoding='utf-8')
    write_json(output / 'decision.json', decision)
    checks = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(output.iterdir()) if p.is_file()}
    receipt = {'decision_id': decision['decision_id'], 'decision_url': decision['source_url'],
               'case_count': 8, 'all_original_titles_bodies_and_segments_preserved': True,
               'context_version': context_version, 'original_screen_context': 'unavailable',
               'human_judgments': 'not_started', 'source_answers_or_AI_outputs': 'not_included',
               'inference_rights': 'unconfirmed_unchanged', 'model_reserved': True,
               'drive_upload': 'not_performed', 'file_sha256': checks}
    write_json(output / 'packet_manifest.json', receipt)
    with ZipFile(archive, 'x', compression=ZIP_DEFLATED) as z:
        for path in sorted(output.iterdir()):
            z.write(path, arcname=output.name + '/' + path.name)
    return {'case_count': 8, 'output': str(output), 'archive': str(archive),
            'context_version': context_version, 'human_judgments': 'not_started'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--decision', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    print(json.dumps(finalize(args.source, args.decision, args.output), ensure_ascii=False))
