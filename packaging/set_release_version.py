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
    source, count = re.subn(
        r"""^__version__\s*=\s*['"][0-9]+\.[0-9]+\.[0-9]+['"]$""",
        f"__version__ = '{version}'",
        source,
        flags=re.MULTILINE,
    )
    if count != 1:
        raise ValueError('Expected exactly one application version')

    # 各字段可能来自不同的旧版本，以发布标签为准。
    info = resource.read_text('utf-8')
    for field in ('filevers', 'prodvers'):
        pattern = rf'\b{field}\s*=\s*\(\s*\d+(?:\s*,\s*\d+){{3}}\s*,?\s*\)'
        info, count = re.subn(pattern, f'{field}={parts}', info)
        if count != 1:
            raise ValueError(f'Expected one Windows resource {field}, found {count}')
    for field in ('FileVersion', 'ProductVersion'):
        pattern = rf"""StringStruct\(\s*['"]{field}['"]\s*,\s*['"]\d+(?:\.\d+){{3}}['"]\s*\)"""
        info, count = re.subn(pattern, f"StringStruct('{field}', '{version}.0')", info)
        if count != 1:
            raise ValueError(f'Expected one Windows resource {field}, found {count}')
    resource.write_text(info, 'utf-8')
    app.write_text(source, 'utf-8')


if __name__ == '__main__':
    set_version(Path(__file__).resolve().parents[1], sys.argv[1])
