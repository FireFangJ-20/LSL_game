#!/usr/bin/env python3
"""把模块化客户端打包成单个可独立分发的 HTML。

源码仍是 client/ 下的模块化 HTML/CSS/JS；本脚本把 HTML 中引用的
css/*.css 与 js/**/*.js 按原顺序内联，输出到 dist/LSL_V0.2.html。
生成的单文件双击打开即可运行（接口仍请求线上服务器）。

用法：
    python3 tools/build_single.py
    python3 tools/build_single.py --out /tmp/LSL_V0.2.html
"""

import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLIENT_DIR = os.path.join(ROOT, "client")
DEFAULT_HTML = os.path.join(CLIENT_DIR, "LSL_V0.2.html")
DEFAULT_OUT = os.path.join(ROOT, "dist", "LSL_V0.2.html")

STYLE_LINK_RE = re.compile(r'^[ \t]*<link rel="stylesheet" href="([^"]+)">[ \t]*$', re.MULTILINE)
SCRIPT_SRC_RE = re.compile(r'^[ \t]*<script src="([^"]+)"></script>[ \t]*$', re.MULTILINE)


def read_client_file(rel_path):
    full = os.path.realpath(os.path.join(CLIENT_DIR, rel_path))
    client_root = os.path.realpath(CLIENT_DIR) + os.sep
    if not full.startswith(client_root):
        raise SystemExit("资源路径越界: {}".format(rel_path))
    if not os.path.isfile(full):
        raise SystemExit("找不到客户端资源: {}".format(rel_path))
    with open(full, "r", encoding="utf-8") as f:
        text = f.read()
    if re.search(r"</(?:script|style)", text, re.IGNORECASE):
        raise SystemExit("资源 {} 中包含 </script 或 </style，无法安全内联".format(rel_path))
    return text


def inline_styles(html):
    count = [0]

    def repl(match):
        rel_path = match.group(1)
        text = read_client_file(rel_path)
        count[0] += 1
        return "<style>\n/* {} */\n{}\n</style>".format(rel_path, text.rstrip())

    result = STYLE_LINK_RE.sub(repl, html)
    return result, count[0]


def inline_scripts(html):
    count = [0]

    def repl(match):
        rel_path = match.group(1)
        text = read_client_file(rel_path)
        count[0] += 1
        return "<script>\n/* {} */\n{}\n</script>".format(rel_path, text.rstrip())

    result = SCRIPT_SRC_RE.sub(repl, html)
    return result, count[0]


def build(html_path=DEFAULT_HTML, out_path=DEFAULT_OUT):
    with open(html_path, "r", encoding="utf-8") as f:
        html = f.read()
    html, style_count = inline_styles(html)
    html, script_count = inline_scripts(html)
    if re.search(r'<link[^>]+rel="stylesheet"', html):
        raise SystemExit("仍有未内联的样式表引用")
    if re.search(r'<script[^>]+src=', html):
        raise SystemExit("仍有未内联的脚本引用")
    banner = (
        "<!-- 单文件分发版：由 tools/build_single.py 从 client/ 模块化源码自动生成，"
        "请勿直接修改本文件。 -->\n"
    )
    html = html.replace("<!DOCTYPE html>", "<!DOCTYPE html>\n" + banner, 1)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html)
    return out_path, style_count, script_count


def main():
    parser = argparse.ArgumentParser(description="打包单文件客户端 HTML")
    parser.add_argument("--html", default=DEFAULT_HTML, help="客户端外壳 HTML 路径")
    parser.add_argument("--out", default=DEFAULT_OUT, help="输出文件路径")
    args = parser.parse_args()
    out_path, style_count, script_count = build(args.html, args.out)
    size = os.path.getsize(out_path)
    print("已生成单文件客户端：{}（内联 {} 个 CSS、{} 个 JS，共 {:.1f} KB）".format(
        out_path, style_count, script_count, size / 1024.0
    ))


if __name__ == "__main__":
    try:
        main()
    except BrokenPipeError:
        sys.exit(1)
