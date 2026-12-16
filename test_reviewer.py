import base64
import io
import json
import unittest
from unittest.mock import patch

from app import application
from benchmark import evaluate
from reviewer import (GitHub, Review, ReviewError, get_file, get_pr_diff, parse_url,
                      report_finding, review_events, run_linter)
from samples import SAMPLES, demo_model


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.review = Review(SAMPLES[0])

    def test_diff(self):
        result = get_pr_diff(self.review)
        self.assertEqual(result['files'][0]['path'], 'labels.py')
        self.assertIn('+    return value.strip()', result['files'][0]['patch'])

    def test_get_file(self):
        get_pr_diff(self.review)
        self.assertEqual(get_file(self.review, 'labels.py')['source'], SAMPLES[0].after)
        with self.assertRaises(ReviewError):
            get_file(self.review, '../secrets.py')

    def test_run_linter(self):
        get_pr_diff(self.review)
        messages = run_linter(self.review, 'labels.py')['diagnostics']
        self.assertEqual([(item['code'], item['line']) for item in messages], [('NullableAccess', 2)])

    def test_report_finding(self):
        get_pr_diff(self.review)
        report_finding(self.review, 'medium', 'labels.py', 2, 'Nullable value', 'Handle None.')
        report_finding(self.review, 'medium', 'labels.py', 2, 'Nullable value', 'Handle None.')
        self.assertEqual(len(self.review.findings), 1)
        for line in [3, True, 0]:
            with self.assertRaises(ReviewError):
                report_finding(self.review, 'medium', 'labels.py', line, 'Nullable value', 'Handle None.')

    def test_reject_invalid_urls(self):
        for url in ['https://github.com.example/a/b/pull/2', 'https://github.com/a/../pull/2',
                    'https://github.com/a/b/issues/2', 'https://github.com/a/b/pull/0', None]:
            with self.subTest(url=url), self.assertRaises(ReviewError):
                parse_url(url)

    def test_github_reads_changed_blob_via_public_fork(self):
        url = 'https://github.com/owner/project/pull/9'
        pr_api = 'https://api.github.com/repos/owner/project/pulls/9'
        sha = 'b' * 40
        pr = {'title': 'Example', 'head': {'sha': 'a' * 40, 'repo': {'full_name': 'fork/project'}},
              'base': {'sha': 'c' * 40, 'repo': {'private': False}}, 'changed_files': 1}
        encoded = base64.b64encode(b'print(2)\n').decode()
        replies = {pr_api: pr, pr_api + '/files?per_page=30': [
            {'filename': 'file.py', 'status': 'modified', 'sha': sha, 'patch': '@@ -1 +1 @@\n-print(1)\n+print(2)'}],
            f'https://api.github.com/repos/fork/project/git/blobs/{sha}': {'size': 9, 'encoding': 'base64', 'content': encoded}}
        review = Review(GitHub(url, fetch=replies.__getitem__))
        self.assertEqual(get_pr_diff(review)['title'], 'Example')
        self.assertEqual(get_file(review, 'file.py')['source'], 'print(2)\n')

    def test_step_cap_and_tool_result_append(self):
        seen = []

        def model(messages, tools, timeout):
            seen.append(tuple(message['role'] for message in messages))
            return demo_model(messages, tools, timeout)

        result = list(review_events(self.review, model, limit=2))[-1]
        self.assertEqual(seen, [('system', 'user'), ('system', 'user', 'assistant', 'tool')])
        self.assertEqual((result['reason'], result['steps']), ('step_limit', 2))

    def test_benchmark(self):
        result = evaluate()
        self.assertEqual((result['caught'], result['planted'], result['false_positives']), (5, 5, 0))


class AppTests(unittest.TestCase):
    def request(self, path, data=None):
        body = json.dumps(data).encode() if data is not None else b''
        response = []
        environ = {'PATH_INFO': path, 'REQUEST_METHOD': 'POST' if data is not None else 'GET',
                   'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(body)), 'wsgi.input': io.BytesIO(body)}
        payload = b''.join(application(environ, lambda status, headers: response.extend([status, dict(headers)])))
        return *response, payload

    def test_sample_stream(self):
        status, headers, payload = self.request('/api/review', {'sample': 'nullable-label'})
        self.assertTrue(status.startswith('200'))
        self.assertIn('application/x-ndjson', headers['Content-Type'])
        events = [json.loads(line) for line in payload.splitlines()]
        self.assertEqual(events[0]['mode'], 'Offline demo')
        self.assertEqual([event['tool'] for event in events if event['type'] == 'step'],
                         ['get_pr_diff', 'get_file', 'run_linter', 'report_finding'])
        self.assertEqual(events[-1]['findings'][0]['line'], 2)

    def test_live_requires_credentials(self):
        with patch.dict('os.environ', {'OPENAI_API_KEY': '', 'GROQ_API_KEY': '', 'GEMINI_API_KEY': ''}):
            status, _, payload = self.request('/api/review', {'url': 'https://github.com/owner/repo/pull/1'})
        self.assertTrue(status.startswith('400'))
        self.assertIn('OPENAI_API_KEY', json.loads(payload)['message'])

    def test_live_access_code_rejected_before_upstream(self):
        with patch.dict('os.environ', {'OPENAI_API_KEY': 'test', 'REVIEW_ACCESS_CODE': 'test'}):
            status, _, _ = self.request('/api/review', {'url': 'https://github.com/owner/repo/pull/1'})
        self.assertTrue(status.startswith('403'))

    def test_groq_live_review_uses_existing_tools(self):
        def reply(endpoint, *, token, payload, timeout, service):
            self.assertEqual(endpoint, 'https://api.groq.com/openai/v1/chat/completions')
            self.assertEqual((service, token, payload['model']), ('Groq', 'groq-test', 'openai/gpt-oss-120b'))
            self.assertFalse(payload['parallel_tool_calls'])
            self.assertTrue(all('strict' not in tool['function'] for tool in payload['tools']))
            assistant = demo_model(payload['messages'], payload['tools'], timeout)
            return {'choices': [{'finish_reason': 'tool_calls' if 'tool_calls' in assistant else 'stop',
                                 'message': assistant}]}

        with (patch.dict('os.environ', {'GROQ_API_KEY': 'groq-test', 'OPENAI_API_KEY': 'openai-test'}, clear=True),
              patch('app.GitHub', return_value=SAMPLES[0]), patch('reviewer.request_json', side_effect=reply) as request):
            _, _, config = self.request('/api/config')
            self.assertTrue(json.loads(config)['live'])
            status, _, payload = self.request('/api/review', {'url': 'https://github.com/owner/repo/pull/1'})
        self.assertTrue(status.startswith('200'))
        result = json.loads(payload.splitlines()[-1])
        self.assertEqual((result['type'], result['steps'], result['findings'][0]['line']), ('done', 4, 2))
        self.assertEqual(request.call_count, 5)

    def test_gemini_round_trip_preserves_tool_signature(self):
        tool_turn = {'role': 'model', 'parts': [{'thoughtSignature': 'example-signature',
                     'functionCall': {'id': 'call_1', 'name': 'get_pr_diff'}}]}
        replies = [{'candidates': [{'finishReason': 'STOP', 'content': tool_turn}]},
                   {'candidates': [{'finishReason': 'STOP', 'content': {
                       'role': 'model', 'parts': [{'text': 'Review complete.'}]}}]}]
        with (patch.dict('os.environ', {'GEMINI_API_KEY': 'gemini-test', 'GROQ_API_KEY': 'groq-test'}, clear=True),
              patch('app.GitHub', return_value=SAMPLES[0]), patch('reviewer.request_json', side_effect=replies) as request):
            status, _, stream = self.request('/api/review', {'url': 'https://github.com/owner/repo/pull/1'})
        self.assertTrue(status.startswith('200'))
        final = json.loads(stream.splitlines()[-1])
        self.assertEqual((final['type'], final['steps']), ('done', 1))
        first, second = request.call_args_list
        self.assertTrue(first.args[0].endswith('/gemini-3.5-flash-lite:generateContent'))
        self.assertEqual((first.kwargs['service'], first.kwargs['token']), ('Gemini', 'gemini-test'))
        turns = second.kwargs['payload']['contents']
        self.assertEqual(turns[1], tool_turn)
        returned = turns[2]['parts'][0]['functionResponse']
        self.assertEqual((returned['id'], returned['name'], returned['response']['files'][0]['path']),
                         ('call_1', 'get_pr_diff', 'labels.py'))

    def test_frontend_assets(self):
        for path in ['/', '/app.js', '/styles.css', '/healthz', '/api/config']:
            status, _, payload = self.request(path)
            self.assertTrue(status.startswith('200'), path)
            self.assertTrue(payload, path)


if __name__ == '__main__':
    unittest.main()
