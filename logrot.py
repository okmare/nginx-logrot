'''Size-based nginx access log rotation.'''

from __future__ import annotations

import argparse
import gzip
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence


DEFAULT_MAX_BYTES = 10 * 1024 * 1024
DEFAULT_KEEP = 7
ACTIVE_NAME = 'access.log'


@dataclass(frozen=True)
class RotationConfig:
    '''Settings for one rotation pass.'''

    directory: Path
    max_bytes: int = DEFAULT_MAX_BYTES
    keep: int = DEFAULT_KEEP
    active_name: str = ACTIVE_NAME

    def __post_init__(self) -> None:
        if self.max_bytes <= 0:
            raise ValueError('max_bytes must be positive')
        if self.keep < 0:
            raise ValueError('keep must be zero or greater')

    @property
    def active_path(self) -> Path:
        return self.directory / self.active_name


@dataclass(frozen=True)
class RotationResult:
    '''Outcome of a rotation attempt.'''

    rotated: bool
    archive: Path | None = None
    removed: tuple[Path, ...] = field(default_factory=tuple)
    reason: str = ''


def archive_path(config: RotationConfig, index: int) -> Path:
    '''Return the numbered gzip path for an archive slot.'''
    name = f'{config.active_path.name}.{index}.gz'
    return config.active_path.with_name(name)


def existing_archives(config: RotationConfig) -> list[Path]:
    '''List numbered archives in ascending slot order.'''
    pattern = f'{config.active_path.name}.*.gz'
    found: list[Path] = []
    for path in config.directory.glob(pattern):
        parts = path.name.rsplit('.', 2)
        if len(parts) == 3 and parts[1].isdigit():
            found.append(path)
    return sorted(found, key=lambda item: int(item.name.rsplit('.', 2)[1]))


def _shift_archives(config: RotationConfig) -> tuple[Path, ...]:
    '''Drop expired slots and move survivors up by one.'''
    removed: list[Path] = []
    if config.keep == 0:
        for path in existing_archives(config):
            path.unlink()
            removed.append(path)
        return tuple(removed)
    for path in existing_archives(config):
        index = int(path.name.rsplit('.', 2)[1])
        if index >= config.keep:
            path.unlink()
            removed.append(path)
    for index in range(config.keep - 1, 0, -1):
        source = archive_path(config, index)
        if source.exists():
            source.replace(archive_path(config, index + 1))
    return tuple(removed)


def _gzip_active(config: RotationConfig) -> Path:
    '''Compress the active log into slot one and truncate it.'''
    target = archive_path(config, 1)
    target.parent.mkdir(parents=True, exist_ok=True)
    with config.active_path.open('rb') as source, gzip.open(target, 'wb') as sink:
        shutil.copyfileobj(source, sink, length=1024 * 1024)
    config.active_path.write_bytes(b'')
    return target


def rotate(config: RotationConfig) -> RotationResult:
    '''Rotate the active log when it reaches the configured size.'''
    active = config.active_path
    if not active.exists():
        return RotationResult(rotated=False, reason='active log is missing')
    if not active.is_file():
        return RotationResult(rotated=False, reason='active log is not a file')
    if active.stat().st_size < config.max_bytes:
        return RotationResult(rotated=False, reason='active log is below threshold')
    removed = _shift_archives(config)
    if config.keep == 0:
        active.write_bytes(b'')
        return RotationResult(rotated=True, archive=None, removed=removed)
    archive = _gzip_active(config)
    return RotationResult(rotated=True, archive=archive, removed=removed)


def build_parser() -> argparse.ArgumentParser:
    '''Create the command line parser.'''
    parser = argparse.ArgumentParser(prog='logrot', description='Rotate nginx access logs by size')
    parser.add_argument('--dir', required=True, type=Path, help='directory containing access.log')
    parser.add_argument('--max-bytes', type=int, default=DEFAULT_MAX_BYTES, help='rotate at or above this size')
    parser.add_argument('--keep', type=int, default=DEFAULT_KEEP, help='number of gzip archives to keep')
    parser.add_argument('--quiet', action='store_true', help='suppress summary output')
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    '''Run the CLI and return a process exit code.'''
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        config = RotationConfig(directory=args.dir, max_bytes=args.max_bytes, keep=args.keep)
    except ValueError as exc:
        parser.error(str(exc))
    if not config.directory.is_dir():
        print(f'logrot: not a directory: {config.directory}')
        return 2
    result = rotate(config)
    if not args.quiet:
        if result.rotated:
            print(f'rotated {config.active_path} -> {result.archive}')
            for path in result.removed:
                print(f'removed {path}')
        else:
            print(f'skipped: {result.reason}')
    if result.rotated:
        return 0
    return 0 if result.reason == 'active log is below threshold' else 1


if __name__ == '__main__':
    raise SystemExit(main())
