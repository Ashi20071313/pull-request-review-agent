"""Serve the reviewer and stream events as newline-delimited JSON."""

import argparse
import hmac
import json
import logging
import os
from pathlib import Path
from socketserver import ThreadingMixIn
from threading import BoundedSemaphore
from wsgiref.simple_server import WSGIServer, make_server

from reviewer import GitHub, Review, ReviewError, configured_model, review_events
from samples import SAMPLES, demo_model


STATIC = Path(__file__).resolve().parent / 'static'
ASSETS = {'/': ('index.html', 'text/html; charset=utf-8'), '/app.js': ('app.js', 'text/javascript; charset=utf-8'),
          '/styles.css': ('styles.css', 'text/css; charset=utf-8')}
SLOTS = BoundedSemaphore(3)


def json_line(data):
    return (json.dumps(data, ensure_ascii=False) + '\n').encode()


def respond(start, status, content_type, body, headers=()):
    start(status, [('Content-Type', content_type), ('Content-Length', str(len(body))),
                   ('X-Content-Type-Options', 'nosniff'), *headers])
    return [body]


def stream(start, review, model, focus, limit, mode):
    if not SLOTS.acquire(blocking=False):
        yield from respond(start, '503 Service Unavailable', 'application/json',
                           json_line({'message': 'Review capacity is busy. Try again shortly.'}))
        return
    try:
        start('200 OK', [('Content-Type', 'application/x-ndjson; charset=utf-8'),
                         ('Cache-Control', 'no-store, no-transform'), ('X-Accel-Buffering', 'no'),
                         ('X-Content-Type-Options', 'nosniff')])
        yield json_line({'type': 'start', 'mode': mode, 'limit': limit})
        for event in review_events(review, model, focus, limit):
            yield json_line(event)
    except ReviewError as error:
        yield json_line({'type': 'error', 'message': str(error)})
    except (KeyError, IndexError, ValueError, TypeError):
        logging.exception('Unexpected upstream response shape')
        yield json_line({'type': 'error', 'message': 'An upstream response had an unexpected format.'})
    finally:
        SLOTS.release()


def application(environ, start):
    path = environ['PATH_INFO']
    method = environ['REQUEST_METHOD']
    if method == 'GET' and path in ASSETS:
        file, mime = ASSETS[path]
        return respond(start, '200 OK', mime, (STATIC / file).read_bytes(), [
            ('Content-Security-Policy', "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"),
            ('Referrer-Policy', 'no-referrer'),
        ])
    if method == 'GET' and path == '/healthz':
        return respond(start, '200 OK', 'text/plain', b'ok\n')
    if method == 'GET' and path == '/api/config':
        return respond(start, '200 OK', 'application/json', json_line({
            'live': configured_model() is not None, 'protected': bool(os.getenv('REVIEW_ACCESS_CODE')),
            'samples': [{'id': item.slug, 'title': item.title} for item in SAMPLES],
        }), [('Cache-Control', 'no-store')])
    if method != 'POST' or path != '/api/review':
        return respond(start, '404 Not Found', 'text/plain', b'Not found\n')
    try:
        if environ.get('CONTENT_TYPE', '').split(';')[0] != 'application/json':
            raise ReviewError('Send an application/json request.')
        size = int(environ.get('CONTENT_LENGTH') or 0)
        if not 0 < size <= 4_096:
            raise ReviewError('The review request exceeds the allowed size or is empty.')
        data = json.loads(environ['wsgi.input'].read(size))
        if not isinstance(data, dict):
            raise ReviewError('Send a JSON object.')
        focus, limit = data.get('focus', 'Bugs'), data.get('limit', 6)
        if focus not in ('Bugs', 'Security', 'Style') or type(limit) is not int or not 1 <= limit <= 6:
            raise ReviewError('Select a valid focus and a limit between 1 and 6.')
        if 'sample' in data:
            sample = next((item for item in SAMPLES if item.slug == data['sample']), None)
            if sample is None:
                raise ReviewError('Choose one of the available sample changes.')
            return stream(start, Review(sample), demo_model, focus, limit, 'Offline demo')
        github = GitHub(data.get('url'))
        model = configured_model()
        if model is None:
            raise ReviewError('Set GEMINI_API_KEY, GROQ_API_KEY, or OPENAI_API_KEY on the server for live reviews. Samples work without a key.')
        code = os.getenv('REVIEW_ACCESS_CODE')
        provided = environ.get('HTTP_X_REVIEW_ACCESS', '')
        if code and not hmac.compare_digest(provided.encode(), code.encode()):
            return respond(start, '403 Forbidden', 'application/json', json_line({'message': 'Invalid review access code.'}))
        return stream(start, Review(github), model, focus, limit, 'GitHub review')
    except (ValueError, ReviewError) as error:
        message = str(error) if isinstance(error, ReviewError) else 'Send a valid JSON review request.'
        return respond(start, '400 Bad Request', 'application/json', json_line({'message': message}))


class LocalServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=int(os.getenv('PORT', '8000')))
    args = parser.parse_args()
    with make_server(args.host, args.port, application, server_class=LocalServer) as server:
        print(f'PR Review Agent available at http://{args.host}:{server.server_port}', flush=True)
        server.serve_forever()
