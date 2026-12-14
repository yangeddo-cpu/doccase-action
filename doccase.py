"""Check repository-relative Markdown links without network access."""
from html import escape
import sys
import tempfile
import argparse
import os
import re
from pathlib import Path
from urllib.parse import unquote, quote

LINK = re.compile(r'\[[^\]]*\]\(\s*(?:<([^>]+)>|((?:[^()\s]|\([^()\s]*\))+))(?:\s+"[^"]*")?\s*\)')
FENCE = re.compile(r'^ {0,3}(`{3,}|~{3,})')


IMPORT = re.compile(r'(?<!\S)@((?:\.{1,2}/)?[\w.-]+(?:/[\w.-]+)*\.[a-zA-Z0-9]+)(?=\s|$)')
INLINE = re.compile(r'(`+).*?\1')
VERSION = '1.1.0'


def references(lines, instructions, outline=None):
    fence = None
    comment = False
    for index, line in enumerate(lines):
        if fence:
            if re.fullmatch(r' {0,3}' + fence[0] + '{' + str(len(fence)) + r',}\s*', line):
                fence = None
            continue
        if comment:
            comment = '-->' not in line
            continue
        match = FENCE.match(line)
        if match:
            fence = match[1]
            continue
        if '<!--' in line:
            comment = '-->' not in line.split('<!--')[-1]
            continue
        if line.startswith(('    ', '\t')):
            continue
        heading = re.match(r'^(#{1,6})\s+', line)
        if heading and outline is not None:
            outline.append(len(heading[1]))
        masked = INLINE.sub(lambda m: ' ' * len(m[0]), line)
        occupied = []
        for match in LINK.finditer(masked):
            occupied.append(match.span())
            start, end = match.span(1 if match[1] else 2)
            if line[start:end] == masked[start:end]:
                yield index, start, end, False
        if instructions:
            for match in IMPORT.finditer(masked):
                if not any(a <= match.start() < b for a, b in occupied):
                    yield index, *match.span(1), True


def local_path(url):
    path = re.split('[?#]', url, 1)[0]
    if not path or re.match(r'^([a-zA-Z][\w+.-]*:|/)', path):
        return
    return path


def check(root, parent, url):
    path = local_path(url)
    if not path:
        return
    current = parent
    corrected = []
    changed = False
    for part in unquote(path, errors='surrogateescape').split('/'):
        if '/' in part or '\x00' in part or any(0xdc80 <= ord(c) <= 0xdcff for c in part):
            return 'invalid path'
        if part in ('', '.'):
            corrected.append(part)
            continue
        if part == '..':
            if current == root:
                return 'outside repository'
            current = current.parent
        else:
            if not current.is_dir():
                return 'not a directory'
            names = [p.name for p in current.iterdir()]
            if part not in names:
                matches = [n for n in names if n.casefold() == part.casefold()]
                if not matches:
                    return 'missing'
                if len(matches) > 1:
                    return 'ambiguous case'
                part = matches[0]
                changed = True
            current = current / part
            if current.is_symlink():
                return 'symlink skipped'
        corrected.append(part)
    if changed:
        return 'case mismatch -> ' + quote('/'.join(corrected)) + url[len(path):]


def replace_file(file, original, updated):
    with tempfile.NamedTemporaryFile(dir=file.parent, delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(updated)
            out.close()
            if file.is_symlink() or file.read_bytes() != original:
                raise OSError(f'{file} changed during scan')
            temp.chmod(file.stat().st_mode & 0o777)
            temp.replace(file)
        finally:
            temp.unlink(missing_ok=True)


def scan(root, fixes=None, stats=None):
    for folder, dirs, files in os.walk(root, onerror=raise_error):
        dirs[:] = sorted(set(dirs) - {'.git', 'node_modules', '.venv'})
        for name in sorted(files):
            file = Path(folder) / name
            if file.suffix.lower() != '.md' or file.is_symlink():
                continue
            if not file.is_file():
                continue
            original = file.read_bytes()
            lines = original.decode('utf-8').splitlines(keepends=True)
            instructions = name.upper() in {'CLAUDE.MD', 'AGENTS.MD'}
            edits = []
            outline = []
            if stats is not None:
                stats['files'][file.relative_to(root)] = outline
            for i, start, end, literal in references(lines, instructions, outline):
                url = lines[i][start:end]
                if stats is not None and local_path(url):
                    stats['links'] += 1
                issue = check(root, file.parent, url)
                if not issue:
                    continue
                label = f'{file.relative_to(root)}:{i+1}: {url} — {issue}'
                if fixes is not None and issue.startswith('case mismatch -> '):
                    target = issue.split(' -> ', 1)[1]
                    edits.append((i, start, end, unquote(target) if literal else target))
                    fixes.append(label)
                else:
                    yield label
            if edits:
                for i, start, end, target in sorted(edits, reverse=True):
                    lines[i] = lines[i][:start] + target + lines[i][end:]
                replace_file(file, original, ''.join(lines).encode('utf-8'))


def compare(files):
    pairs, warnings = 0, []
    for path, outline in files.items():
        other = path.with_suffix('.zh-CN.md')
        if other in files:
            pairs += 1
            if outline != files[other]:
                warnings.append(f'{path} ↔ {other} — heading levels {outline} vs {files[other]}')
    return pairs, warnings


def health(total, failures):
    return f'{100 * (total - failures) // total}%' if total else 'N/A'


def html_report(stats, issues, fixes, pairs, warnings):
    total = stats['links']
    score = health(total, len(issues))

    def section(title, items, empty):
        rows = ''.join(f'<li>{escape(item)}</li>' for item in items)
        body = f'<ol>{rows}</ol>' if rows else f'<p>{empty}</p>'
        return f'<section><h2>{title} · {len(items)}</h2>{body}</section>'

    return """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>DocCase · Link report</title>
<style>
*{box-sizing:border-box}body{background:#f3f5f3;color:#162e35;font:16px/1.6 system-ui;
max-width:940px;margin:auto;padding:4vw}header,section{border-radius:18px;padding:24px 5%;margin:16px 0}
header{background:#112f36;color:white}strong{display:block;font-size:clamp(48px,10vw,84px);
color:#92f2be;line-height:1.2}h1,h2{font-size:19px;margin:0}section{background:white;
border:1px solid #dce4df}li{padding:10px 0;border-top:1px solid #dee6e1;
font:14px/1.6 monospace;overflow-wrap:anywhere;white-space:pre-wrap}ol{padding-left:2em}
p{margin:8px 0}small{color:#b0d8d4;letter-spacing:2px}
</style><body>""" + f"""
<header><small>DOCCASE / {VERSION}</small><h1>Local link health</h1>
<strong>{score}</strong>
<p>{total-len(issues)} of {total} local references passed · {len(stats['files'])} Markdown files</p>
</header>
{section('Open issues', issues, 'No unresolved local paths.')}
{section('Outline differences', warnings, f'{pairs} bilingual pairs checked.')}
{section('Repaired paths', fixes, 'No changes made.')}
<footer>Score covers local paths only. Heading differences are advisory.</footer></body></html>"""


def raise_error(error):
    raise error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', nargs='?', default='.', type=Path)
    parser.add_argument('--version', action='version', version='DocCase ' + VERSION)
    parser.add_argument('--fix', action='store_true', help='write unique case corrections')
    parser.add_argument('--color', choices=['auto', 'always', 'never'], default='auto')
    parser.add_argument('--html', type=Path, help='create a new offline HTML report')
    parser.add_argument('--bilingual', action='store_true', help='compare .md and .zh-CN.md outlines')
    args = parser.parse_args()
    if args.html and (args.html.suffix.lower() != '.html' or args.html.exists()):
        parser.error('choose a new .html file')
    color = args.color == 'always' or (args.color == 'auto' and sys.stdout.isatty()
                                      and 'NO_COLOR' not in os.environ)

    def report(message, code):
        print(f'\033[{code}m{message}\033[0m' if color else message)

    fixes = []
    try:
        root = args.root.resolve()
        if args.fix:
            list(scan(root, fixes))
        stats = {'files': {}, 'links': 0}
        issues = list(scan(root, stats=stats))
        pairs, warnings = compare(stats['files']) if args.bilingual or args.html else (0, [])
        if args.html:
            with args.html.open('x', encoding='utf-8') as out:
                out.write(html_report(stats, issues, fixes, pairs, warnings))
    except (OSError, UnicodeError) as error:
        parser.error(str(error))
    if args.bilingual or args.html:
        report(f'{pairs} bilingual pair(s) | {len(warnings)} outline difference(s)', 33 if warnings else 36)
        for warning in warnings:
            report(warning, 33)
    print(f"Local link health: {health(stats['links'], len(issues))} ({stats['links']} checked)")
    for fix in fixes:
        report('Fixed ' + fix, 32)
    for issue in issues:
        report(issue, 33 if 'case mismatch -> ' in issue else 31)
    report(f'DocCase {VERSION} | {len(fixes)} fixed | {len(issues)} issue(s)', 31 if issues else 32)
    raise SystemExit(int(bool(issues)))


if __name__ == '__main__':
    main()
