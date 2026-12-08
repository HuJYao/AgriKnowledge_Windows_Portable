"""Build an offline HTML guide from the bundled Markdown (standard library only)."""
import html
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
FILES = [('README.md', 'start'), ('docs/01_本地与腾讯云部署.md', 'deploy'),
         ('docs/02_实施范围与后续建设.md', 'scope'), ('docs/03_验收记录_20261108.md', 'checks')]


def inline(text):
    text = html.escape(text)
    text = re.sub(r'`([^`]+)`', r'<code>\1</code>', text)
    return re.sub(r'\*\*([^*]+)\*\*', r'<strong>\1</strong>', text)


def render(text):
    output, code, table, listing = [], None, False, None
    def close_blocks():
        nonlocal table, listing
        if table:
            output.append('</tbody></table></div>')
            table = False
        if listing:
            output.append('</' + listing + '>')
            listing = None
    for line in text.splitlines():
        if line.startswith('```'):
            if code is None:
                close_blocks()
                code = []
            else:
                output.append('<pre><code>' + html.escape('\n'.join(code)) + '</code></pre>')
                code = None
            continue
        if code is not None:
            code.append(line)
            continue
        if line.startswith('|'):
            if re.fullmatch(r'[| :\-]+', line):
                continue
            cells = line.strip('|').split('|')
            if not table:
                close_blocks()
                output.append('<div class="table-wrap"><table><tbody>')
                table = True
                cell = 'th'
            else:
                cell = 'td'
            output.append('<tr>' + ''.join(f'<{cell}>{inline(c.strip())}</{cell}>' for c in cells) + '</tr>')
            continue
        match = re.match(r'^(\d+\. |- )(.*)', line)
        if match:
            kind = 'ul' if match[1].startswith('-') else 'ol'
            if table or listing != kind:
                close_blocks()
                output.append('<' + kind + '>')
                listing = kind
            output.append('<li>' + inline(match[2]) + '</li>')
            continue
        if not line.strip():
            if table:
                close_blocks()
            continue
        close_blocks()
        head = re.match(r'^(#{1,6}) (.*)', line)
        if head:
            n = len(head[1])
            output.append(f'<h{n}>' + inline(head[2]) + f'</h{n}>')
        else:
            output.append('<p>' + inline(line) + '</p>')
    close_blocks()
    return '\n'.join(output)


if __name__ == '__main__':
    sections = ''.join(f'<section id="{anchor}">{render((ROOT / name).read_text())}</section>' for name, anchor in FILES)
    page = '''<!doctype html><html lang="zh-CN"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>农业智能科学数字知识平台 · 开始使用</title><style>
    *{box-sizing:border-box}body{font-family:"Microsoft YaHei",system-ui,sans-serif;margin:0;background:#f5f8f4;color:#243c33;line-height:1.85;font-size:17px}header{background:#123f33;color:white;padding:40px max(24px,calc((100% - 1040px)/2))}header strong{display:block;font-size:30px;line-height:1.5}header p{margin:8px 0;color:#d5e6da}nav{display:flex;gap:12px;flex-wrap:wrap;margin:22px 0 0}nav a{color:white;border:1px solid #6c9b84;border-radius:8px;padding:6px 14px;text-decoration:none}main{max-width:1100px;margin:28px auto;padding:0 24px}section{background:white;border:1px solid #dce7de;border-radius:14px;padding:28px 34px;margin:28px 0;scroll-margin-top:20px}h1,h2,h3{color:#19563e;line-height:1.5}h1{font-size:27px}h2{font-size:22px;margin-top:30px}h3{font-size:19px}.table-wrap{overflow:auto}table{border-collapse:collapse;width:100%;font-size:15px}td,th{border:1px solid #d7e3d9;padding:10px 12px;text-align:left;vertical-align:top}th{background:#edf5eb}pre{padding:18px;background:#edf2ed;border-radius:8px;overflow:auto}code{font-size:.9em;word-break:break-word}p,li{overflow-wrap:anywhere}li{margin:8px 0}a{color:#19563e}@media(max-width:650px){main{padding:0 12px}section{padding:20px 16px}header strong{font-size:24px}}@media print{body{background:white}header{background:white;color:#123f33}header p,nav a{color:#123f33}section{border:0;padding:0;break-before:page}}
    </style></head><body><header><strong>农业智能科学数字知识平台</strong><p>本地试用指南 · 2026-11-09 · 先验证教学流程，再决定云端部署</p><nav><a href="#start">开始使用</a><a href="#deploy">安装与备份</a><a href="#scope">功能范围</a><a href="#checks">验收记录</a></nav></header><main>''' + sections + '</main></body></html>'
    (ROOT / '开始使用.html').write_text(page, encoding='utf-8')
