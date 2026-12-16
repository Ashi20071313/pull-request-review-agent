"""Five single-file review fixtures and a local tool-calling simulator."""

import json
from dataclasses import dataclass

from reviewer import make_patch


@dataclass(frozen=True)
class Sample:
    slug: str
    title: str
    path: str
    before: str
    after: str
    line: int
    signature: str

    def diff(self):
        return self.title, [{'filename': self.path, 'status': 'modified',
                             'patch': make_patch(self.path, self.before, self.after)}]

    def file(self, path):
        if path != self.path:
            raise KeyError(path)
        return self.after


SAMPLES = (
    Sample('nullable-label', 'Allow a missing display label', 'labels.py',
           'def display_label(value: str):\n    return value\n',
           'def display_label(value: str | None):\n    return value.strip()\n', 2, 'may be None'),
    Sample('unused-import', 'Normalize formatted totals', 'totals.py',
           'def formatted_total(amount):\n    return str(amount)\n',
           'import decimal\n\n\ndef formatted_total(amount):\n    return f"{amount:.2f}"\n', 1, 'unused'),
    Sample('mutable-default', 'Collect labels across helper calls', 'collections_demo.py',
           'def collect(label):\n    return [label]\n',
           'def collect(label, labels=[]):\n    labels.append(label)\n    return labels\n', 1, 'shared across calls'),
    Sample('duplicate-key', 'Adjust regional color presets', 'colors.py',
           'PRESETS = {\n    "coast": "blue",\n    "forest": "green",\n}\n',
           'PRESETS = {\n    "coast": "blue",\n    "forest": "green",\n    "coast": "gray",\n}\n', 4, 'overwrites'),
    Sample('bare-except', 'Provide a fallback for invalid counts', 'counts.py',
           'def count(value):\n    return int(value)\n',
           'def count(value):\n    try:\n        return int(value)\n    except:\n        return 0\n', 4, 'interrupt and exit'),
)


def demo_model(messages, _tools, _timeout):
    """Drive the same dispatcher using tool results, without a model key or network."""
    outputs = [json.loads(msg['content']) for msg in messages if msg['role'] == 'tool']
    focus = messages[1]['content'].split('.')[0].removeprefix('Focus: ')
    if not outputs:
        name, args = 'get_pr_diff', {}
    elif len(outputs) == 1:
        name, args = 'get_file', {'path': outputs[0]['files'][0]['path']}
    elif len(outputs) == 2:
        name, args = 'run_linter', {'path': outputs[1]['path']}
    else:
        diagnostics = outputs[2]['diagnostics']
        if focus == 'Style':
            diagnostics = [item for item in diagnostics if item['severity'] == 'low']
        if focus == 'Security':
            diagnostics = []
        recorded = len(outputs) - 3
        if recorded >= len(diagnostics):
            return {'content': 'Review complete.'}
        item = diagnostics[recorded]
        name = 'report_finding'
        args = {key: item[key] for key in ('severity', 'line', 'message', 'fix')}
        args['file'] = outputs[2]['path']
    return {'content': None, 'tool_calls': [{'id': f'demo_{len(outputs)}', 'type': 'function',
             'function': {'name': name, 'arguments': json.dumps(args)}}]}
