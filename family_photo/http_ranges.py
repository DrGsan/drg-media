"""Single byte ranges for downloads served by the archive API."""
import re

from flask import Response, request


def _byte_range(header, size):
    match = re.fullmatch(r'bytes=(\d*)-(\d*)', header)
    if not match or not any(match.groups()):
        return None
    first, last = match.groups()
    start = int(first) if first else max(0, size - int(last))
    end = min(int(last), size - 1) if first and last else size - 1
    return (start, end) if start <= end else None


def ranged_response(size, read, *, mimetype, headers):
    """Call read(start, end) with inclusive bounds only after validating the range."""
    start, end, status = 0, size - 1, 200
    if header := request.headers.get('Range'):
        bounds = _byte_range(header, size)
        if bounds is None:
            return Response(status=416, headers={'Content-Range': f'bytes */{size}'})
        start, end = bounds
        status = 206
        headers = headers | {'Content-Range': f'bytes {start}-{end}/{size}'}
    headers = headers | {'Accept-Ranges': 'bytes', 'Content-Length': str(end - start + 1)}
    return Response(read(start, end), status=status, headers=headers, mimetype=mimetype)
