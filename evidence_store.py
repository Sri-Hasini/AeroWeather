"""Local evidence exchange between AeroWeather and AeroAudit."""
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

RECORDS_DIR = Path(__file__).resolve().parent / 'records'
MAX_BYTES = 20 * 1024 * 1024


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def save_evidence(payload, directory=RECORDS_DIR):
    """Archive identical content once, retaining its original export timestamp."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    content = {k: v for k, v in payload.items() if k not in ('exported_at_utc', 'bundle_sha256')}
    path = directory / ('aeroweather_' + digest(content) + '.json')
    if path.exists():
        old = read_evidence(path)
        if old.get('bundle_sha256') != digest({k:v for k,v in old.items() if k != 'bundle_sha256'}) or {k:v for k,v in old.items() if k not in ('exported_at_utc','bundle_sha256')} != content:
            raise ValueError('Existing evidence does not match its fingerprint.')
        return path
    bundle = dict(content, exported_at_utc=datetime.now(timezone.utc).isoformat())
    bundle['bundle_sha256'] = digest(bundle)
    data = json.dumps(bundle, indent=2, ensure_ascii=False).encode('utf-8')
    if len(data) > MAX_BYTES:
        raise ValueError('Evidence exceeds local archive limit.')
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=directory, suffix='.tmp', delete=False) as f:
            temp = Path(f.name)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        # Publish complete files only. A simultaneous writer may publish the same content.
        if not path.exists():
            os.replace(temp, path)
        return path
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def list_evidence(directory=RECORDS_DIR):
    directory = Path(directory)
    return sorted((p for p in directory.glob('aeroweather_*.json') if p.is_file()), key=lambda p: (p.stat().st_mtime_ns,p.name), reverse=True)


def read_evidence(path):
    with Path(path).open('rb') as f:
        data = f.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError('Evidence exceeds local archive limit.')
    bundle = json.loads(data)
    if not isinstance(bundle, dict):
        raise ValueError('Expected an evidence object.')
    return bundle
