"""Score the five offline examples by file, added line and expected bug signature."""

import json

from reviewer import Review, review_events
from samples import SAMPLES, demo_model


def evaluate():
    rows = []
    for sample in SAMPLES:
        result = list(review_events(Review(sample), demo_model))[-1]
        findings = result['findings']
        caught = any(finding['file'] == sample.path and finding['line'] == sample.line
                     and sample.signature.lower() in finding['message'].lower() for finding in findings)
        rows.append({'sample': sample.slug, 'expected_file': sample.path, 'expected_line': sample.line,
                     'caught': caught, 'false_positives': len(findings) - int(caught),
                     'steps': result['steps']})
    return {'mode': 'offline AST linter with deterministic tool caller', 'planted': len(rows),
            'caught': sum(row['caught'] for row in rows),
            'false_positives': sum(row['false_positives'] for row in rows), 'cases': rows}


if __name__ == '__main__':
    result = evaluate()
    print(json.dumps(result, indent=2))
    raise SystemExit(int(result['caught'] != result['planted'] or result['false_positives'] != 0))
