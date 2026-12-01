"""Atomic Member 4 source materialization, with an explicit ownership boundary."""
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import tempfile


def atomic_write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=path.name + '.', suffix='.tmp', dir=path.parent)
    try:
        options = {} if isinstance(text, bytes) else {'encoding': 'utf-8', 'newline': '\n'}
        with os.fdopen(fd, 'wb' if isinstance(text, bytes) else 'w', **options) as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


class SourceWriter:
    def __init__(self, root, allowed, base_commit, version='current'):
        self.root = Path(root).resolve()
        self.allowed = frozenset(allowed)
        self.base_commit = base_commit
        self.version = version
        self.files = {}

    def write(self, relative, source):
        rel = Path(relative)
        win = PureWindowsPath(relative)
        if rel.is_absolute() or win.drive or win.root or '..' in rel.parts or '..' in win.parts:
            raise ValueError('source_path_must_be_relative_without_traversal')
        key = rel.as_posix()
        if key not in self.allowed:
            raise ValueError('source_outside_member4_ownership')
        target = (self.root / rel).resolve()
        if not target.is_relative_to(self.root):
            raise ValueError('source_path_escapes_repository')
        if target != self.root / rel:
            raise ValueError('source_path_must_not_redirect_through_symlinks')
        atomic_write(target, source)
        self.files[key] = hashlib.sha256(target.read_bytes()).hexdigest()
        return target

    def manifest(self):
        return {'base_commit': self.base_commit, 'notebook_version': self.version,
                'files': dict(self.files)}

    def export(self, path):
        atomic_write(path, json.dumps(self.manifest(), indent=2))
