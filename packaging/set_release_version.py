"""在 Actions 的临时工作区内同步应用和 Windows EXE 的显示版本。"""

import re
import sys
from pathlib import Path


def set_version(root: Path, tag: str) -> None:
    if not re.fullmatch(r'v(?:0|[1-9][0-9]{0,4})(?:\.(?:0|[1-9][0-9]{0,4})){2}', tag):
        raise ValueError('Expected a version tag such as v1.0.2')
    version = tag[1:]
    parts = tuple(map(int, version.split('.'))) + (0,)
    if max(parts) > 65535:
        raise ValueError('Windows version components must be within 0..65535')

    app = root / 'src/__init__.py'
    resource = root / 'packaging/version_info.txt'
    source = app.read_text('utf-8')
    current = re.search(r"^__version__ = '([0-9]+\.[0-9]+\.[0-9]+)'$", source, re.MULTILINE)
    if not current:
        raise ValueError('Missing application version')
    old = current[1]
    old_parts = tuple(map(int, old.split('.'))) + (0,)
    info = resource.read_text('utf-8')
    for field in ('filevers', 'prodvers'):
        if f'{field}={old_parts}' not in info:
            raise ValueError(f'Unexpected Windows resource {field}')
        info = info.replace(f'{field}={old_parts}', f'{field}={parts}')
    for field in ('FileVersion', 'ProductVersion'):
        if f"'{field}', '{old}.0'" not in info:
            raise ValueError(f'Unexpected Windows resource {field}')
    resource.write_text(info.replace(f'{old}.0', f'{version}.0'), 'utf-8')
    app.write_text(source.replace(current[0], f"__version__ = '{version}'"), 'utf-8')


if __name__ == '__main__':
    set_version(Path(__file__).resolve().parents[1], sys.argv[1])
