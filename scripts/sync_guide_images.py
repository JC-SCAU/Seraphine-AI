"""Bundle public Riot/Tencent icons so advice remains visual while offline."""
import concurrent.futures
import hashlib
import json
from pathlib import Path
import sys
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.ai.guide import bundled_data


def sync():
    data = bundled_data()
    folder = ROOT / 'app/resource/guide/images'
    try:
        previous = {r['path']: r['url'] for r in json.loads((folder / 'sources.json').read_text(encoding='utf-8')) if 'path' in r}
    except (OSError, ValueError):
        previous = {}
    jobs = []
    for kind, records in (('champions', data['champions']), ('items', data['inventory']),
                          ('augments', data['mayhem']['augments'])):
        for key, record in records.items():
            url = record.get('iconUrl')
            if url:
                jobs.append((kind, key, url))
    def fetch(job):
        kind, key, url = job
        path = folder / kind / (key + '.png')
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists() or previous.get(path.relative_to(folder).as_posix()) != url:
            request = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            last_error = None
            for _ in range(3):
                try:
                    with urllib.request.urlopen(request, timeout=20) as response:
                        raw = response.read(512 * 1024)
                    if not raw.startswith(b'\x89PNG\r\n\x1a\n'):
                        raise ValueError('Not a PNG icon')
                    path.write_bytes(raw)
                    break
                except Exception as exc:
                    last_error = exc
            else:
                return {'kind': kind, 'key': key, 'error': str(last_error)}
        return {'path': path.relative_to(folder).as_posix(), 'url': url,
                'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as executor:
        results = list(executor.map(fetch, jobs))
    (folder / 'sources.json').write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')
    failures = [r for r in results if 'error' in r]
    print(json.dumps({'icons': len(results) - len(failures), 'failures': failures}, ensure_ascii=False))
    return bool(failures)


if __name__ == '__main__':
    raise SystemExit(sync())
