"""Check that every relative link in the repository's Markdown files points to an existing path.

External links (http, https, mailto) and pure #anchors are not checked. Exit 1 on a broken link.
Usage: python scripts/check_links.py [ROOT]
"""
import re
import sys
from pathlib import Path

LINK = re.compile(r'(?<!!)\[[^\]]*\]\(([^)\s]+)(?:\s+"[^"]*")?\)|!\[[^\]]*\]\(([^)\s]+)\)')
SKIP_DIRS = {'.git', '.venv-engr501', 'outputs', 'node_modules'}


def broken_links(root):
    root = Path(root)
    broken = []
    for md in sorted(root.rglob('*.md')):
        if SKIP_DIRS & set(md.relative_to(root).parts) or any(p.startswith('.venv') for p in md.parts):
            continue
        text = re.sub(r'```.*?```', '', md.read_text(errors='replace'), flags=re.S)  # ignore code blocks
        for match in LINK.finditer(text):
            target = (match.group(1) or match.group(2)).split('#', 1)[0]
            if not target or re.match(r'^[a-z]+:', target):
                continue
            if not (md.parent / target).exists():
                broken.append(f'{md.relative_to(root)} -> {target}')
    return broken


if __name__ == '__main__':
    found = broken_links(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[1])
    print('\n'.join(found) if found else 'all relative Markdown links resolve')
    sys.exit(1 if found else 0)
