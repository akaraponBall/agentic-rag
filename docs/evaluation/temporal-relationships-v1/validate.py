"""Offline source/quote validation for the frozen combined evaluation."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATA = Path(__file__).with_name('dataset.json')
data = json.loads(DATA.read_text())
assert len(data['cases']) == data['case_count'] == 32
assert len({c['id'] for c in data['cases']}) == 32
for name, expected in data['article_sha256'].items():
    assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == expected, name
for case in data['cases']:
    assert case['question'] and case['reference_answer'] and case['required_facts']
    for source in case['sources']:
        text = (ROOT / source['file']).read_text(encoding='utf-8-sig')
        assert source['quotes']
        for quote in source['quotes']:
            assert quote in text, (case['id'], source['file'])
print('PASS: 32 cases, 40 frozen article hashes, all reference quotes match originals')
