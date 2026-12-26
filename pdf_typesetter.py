import html
from pdf_presets import (
    FONT_SETS,
    HANGING_CHARS,
    NO_SPLIT_CHARS,
    OIDASHI_CHARS,
    RE_BOUTEN,
    RE_CHAPTER_HEAD,
    RE_RUBY_AUTO_ANGLE,
    RE_RUBY_AUTO_PAREN,
    RE_RUBY_PIPE_ANGLE,
    RE_RUBY_PIPE_PAREN,
    RE_TOKEN_SPLIT,
    TAIL_CHARS,
)

def load_text_safely(path_obj):
    for enc in ("utf-8-sig", "cp932"):
        try:
            return path_obj.read_text(encoding=enc)
        except UnicodeDecodeError:
            pass
    return path_obj.read_text(encoding="utf-8", errors="replace")

def make_ruby_html(b: str, rt: str, layout: dict) -> str:
    f_pt = layout["font_pt"]
    r_pt = layout["ruby_pt"]
    offset = max((len(b) * f_pt - len(rt) * r_pt) / 2, -f_pt)
    if offset > 0:
        style_attr = f' style="padding-top:{offset:.2f}pt;"'
    elif offset < 0:
        style_attr = f' style="margin-top:{offset:.2f}pt;"'
    else:
        style_attr = ''
    return f'<ruby>{html.escape(b)}<rt{style_attr}>{html.escape(rt)}</rt></ruby>'

def tokenize_line(line: str, layout: dict) -> list[tuple]:
    line = line.replace("(", "（").replace(")", "）")
    line = RE_RUBY_PIPE_ANGLE.sub('\x00R:\\1:\\2\x00', line)
    line = RE_RUBY_PIPE_PAREN.sub('\x00R:\\1:\\2\x00', line)
    line = RE_RUBY_AUTO_ANGLE.sub('\x00R:\\1:\\2\x00', line)
    line = RE_RUBY_AUTO_PAREN.sub('\x00R:\\1:\\2\x00', line)
    line = RE_BOUTEN.sub('\x00B:\\1\x00', line)

    dot_pad = round(layout["font_pt"] * 0.28, 1)
    tokens = []
    for part in RE_TOKEN_SPLIT.split(line):
        if not part:
            continue
        if part.startswith('\x00') and part.endswith('\x00'):
            c = part[1:-1]
            if c.startswith('R:'):
                _, b, rt = c.split(':', 2)
                tokens.append((make_ruby_html(b, rt, layout), len(b), b, rt))
            elif c.startswith('B:'):
                for ch in c[2:]:
                    tokens.append((f'<ruby>{html.escape(ch)}<rt class="bouten-rt" style="padding-top:{dot_pad}pt;">•</rt></ruby>', 1, ch, None))
        else:
            for ch in part:
                esc = "&#12288;" if ch == "\u3000" else ("&nbsp;" if ch == " " else html.escape(ch))
                tokens.append((esc, 1, ch, None))
    return tokens

def wrap_tokens(tokens: list[tuple], layout: dict) -> list[str]:
    chars_per_line = layout["chars"]
    lines, cur, clen, i = [], [], 0, 0
    while i < len(tokens):
        tok = tokens[i]
        html_str, l, raw, rt = tok

        if clen + l > chars_per_line:
            if rt is not None and l > 1:
                rem = chars_per_line - clen
                head_b = raw[:rem]
                tail_b = raw[rem:]

                if len(head_b) >= len(tail_b):
                    cur.append(make_ruby_html(head_b, rt, layout))
                    lines.append("".join(cur))
                    while len(tail_b) > chars_per_line:
                        lines.append(html.escape(tail_b[:chars_per_line]))
                        tail_b = tail_b[chars_per_line:]
                    cur = [html.escape(tail_b)] if tail_b else []
                    clen = len(tail_b)
                else:
                    cur.append(html.escape(head_b))
                    lines.append("".join(cur))
                    cur = [make_ruby_html(tail_b, rt, layout)]
                    clen = len(tail_b)
                i += 1
                continue
            else:
                lines.append("".join(cur))
                cur, clen = [html_str], l
        else:
            cur.append(html_str)
            clen += l

        if clen == chars_per_line:
            if rt is None and l == 1 and raw in TAIL_CHARS and len(cur) > 1:
                last = cur.pop()
                lines.append("".join(cur))
                cur, clen = [last], 1
            elif i + 1 < len(tokens):
                _, nl, nraw, nrt = tokens[i + 1]
                if (
                    rt is None
                    and nrt is None
                    and l == 1
                    and nl == 1
                    and raw in NO_SPLIT_CHARS
                    and nraw == raw
                    and len(cur) > 1
                ):
                    last = cur.pop()
                    lines.append("".join(cur))
                    cur, clen = [last], 1
                elif (
                    rt is None
                    and nrt is None
                    and l == 1
                    and nl == 1
                    and raw in HANGING_CHARS
                    and nraw in HANGING_CHARS
                    and len(cur) > 2
                ):
                    tok_50 = cur.pop()
                    tok_49 = cur.pop()
                    prev_tok = tokens[i - 1]
                    lines.append("".join(cur))
                    cur = [tok_49, tok_50]
                    clen = prev_tok[1] + 1
                else:
                    last_raw = raw if (rt is None and l == 1) else ""
                    hung = False
                    while i + 1 < len(tokens):
                        n_html, n_l, n_raw, n_rt = tokens[i + 1]
                        if n_rt is None and n_l == 1:
                            if n_raw in HANGING_CHARS:
                                cur.append(n_html)
                                last_raw = n_raw
                                i += 1
                                hung = True
                                continue
                            if last_raw in ("！", "？", "!", "?") and n_raw in (
                                "！",
                                "？",
                                "!",
                                "?",
                                "\u3000",
                                " ",
                            ):
                                cur.append(n_html)
                                last_raw = n_raw
                                i += 1
                                hung = True
                                continue
                        break

                    if hung:
                        lines.append("".join(cur))
                        cur, clen = [], 0
                    elif (
                        rt is None
                        and nrt is None
                        and nl == 1
                        and n_raw in OIDASHI_CHARS
                        and len(cur) > 1
                    ):
                        last = cur.pop()
                        lines.append("".join(cur))
                        cur, clen = [last], 1
        i += 1

    if cur:
        lines.append("".join(cur))
    return lines

def build_pages(doc: str, layout: dict, start_page_num: int = 1, show_footer: bool = True) -> tuple[str, list[tuple[str, int, int]]]:
    rows = collect_doc_rows(doc, layout)
    lines_per_page = layout["lines"]
    pages, cur, bms = [], [], []
    for r in rows:
        if r["brk"] and cur:
            pages.append(cur)
            cur = []
        if r["mark"]:
            bms.append((r["mark"], len(pages), r["lv"]))
        cur.append((r["txt"], r["lv"]))
        if len(cur) == lines_per_page:
            pages.append(cur)
            cur = []
    if cur:
        pages.append(cur)
    rendered = [
        render_page_html(p, lines_per_page, start_page_num + idx, show_footer)
        for idx, p in enumerate(pages)
    ]
    return "\n".join(rendered), bms

def strip_ruby_for_bookmark(text: str) -> str:
    text = RE_BOUTEN.sub(r'\1', text)
    text = RE_RUBY_PIPE_ANGLE.sub(r'\1', text)
    text = RE_RUBY_PIPE_PAREN.sub(r'\1', text)
    text = RE_RUBY_AUTO_ANGLE.sub(r'\1', text)
    text = RE_RUBY_AUTO_PAREN.sub(r'\1', text)
    return text.replace("｜", "").replace("|", "")

def parse_heading_line(line: str) -> tuple[int, str, bool] | None:
    m = RE_CHAPTER_HEAD.match(line)
    if not m:
        return None
    lvl = len(m.group(2))
    return lvl, f"{m.group(1)}{m.group(3)}", (lvl == 1)

def render_page_html(rows: list[tuple[str, int]], lines_per_page: int, page_num: int, show_footer: bool) -> str:
    cells = [f'<div class="line level-{lv}">{txt}</div>' if lv else f'<div class="line">{txt}</div>' for txt, lv in rows]
    while len(cells) < lines_per_page:
        cells.append('<div class="line">\u3000</div>')
    footer_div = f'<div class="page-footer">‐ {page_num} ‐</div>' if show_footer else ''
    return (
        '<div class="paper-sheet">\n'
        '  <div class="text-box">\n'
        + '\n'.join(cells) +
        '\n  </div>\n'
        + footer_div +
        '\n</div>'
    )

def collect_doc_rows(raw_text: str, layout: dict) -> list[dict]:
    rows = []
    for src in raw_text.splitlines():
        head = parse_heading_line(src.lstrip("\ufeff"))
        if head:
            lv, label, do_brk = head
            rows.extend([{"txt": w, "lv": lv, "brk": do_brk and k == 0, "mark": strip_ruby_for_bookmark(label).strip() if k == 0 else ""} for k, w in enumerate(wrap_tokens(tokenize_line(label, layout), layout) or ["\u3000"])])
        else:
            rows.extend([{"txt": w, "lv": 0, "brk": False, "mark": ""} for w in (wrap_tokens(tokenize_line(src.lstrip("\ufeff"), layout), layout) or ["\u3000"])])
    return rows

def get_theme(dark: bool, fk: str) -> tuple[str, str, str, str]:
    bg, fg = ("#000000", "#ffffff") if dark else ("#ffffff", "#000000")
    bf, cf = FONT_SETS.get(fk, FONT_SETS["gothic"])
    return bg, fg, bf, cf

def build_html(pages_html: str, layout: dict, is_dark: bool = True, font_key: str = "gothic") -> str:
    bg_c, fg_c, body_fonts, chap_fonts = get_theme(is_dark, font_key)
    dot_fonts = '"Meiryo", "Yu Gothic", "Hiragino Sans", "Noto Sans CJK JP", sans-serif'

    w_mm = layout["width_mm"]
    h_mm = layout["height_mm"]
    fh_mm = layout["footer_h_mm"]
    f_pt = float(layout["font_pt"])
    r_pt = float(layout["ruby_pt"])
    ft_pt = float(layout["footer_pt"])
    cv_pt = float(layout["cover_pt"])
    chars = int(layout["chars"])
    lines = int(layout["lines"])
    line_step_pt = float(layout["line_w_pt"])
    line_gap_pt = max(0.0, line_step_pt - f_pt)

    text_box_w_pt = line_step_pt * lines
    text_box_h_pt = f_pt * chars

    return f"""<!DOCTYPE html><html lang="ja"><head><meta charset="UTF-8"><style>
    @page {{ size: {w_mm} {h_mm}; margin: 0; background-color: {bg_c}; }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
    .page-bg {{ position: fixed; inset: -100pt; background-color: {bg_c}; z-index: -1; }}
    html, body {{
      margin: 0;
      padding: 0;
      background-color: {bg_c};
      color: {fg_c};
      font-family: {body_fonts};
      font-size: {f_pt}pt;
    }}
    .paper-sheet {{
      position: relative;
      width: {w_mm};
      height: {h_mm};
      background-color: {bg_c};
      display: flex;
      align-items: center;
      justify-content: center;
      break-after: page;
      page-break-after: always;
      overflow: hidden;
    }}
    .paper-sheet:last-child {{
      break-after: auto;
      page-break-after: auto;
    }}
    .text-box {{
      width: {text_box_w_pt:.3f}pt;
      height: {text_box_h_pt:.3f}pt;
      writing-mode: vertical-rl;
      text-orientation: upright;
      font-kerning: none;
      font-variant-east-asian: full-width;
      overflow: visible;
    }}
     .line {{
      width: {line_step_pt:.3f}pt;
      height: {text_box_h_pt:.3f}pt;
      line-height: {line_step_pt:.3f}pt;
      font-size: {f_pt}pt;
      white-space: nowrap;
      overflow: visible;
    }}
    .page-footer {{
      position: absolute;
      left: 0;
      right: 0;
      bottom: 0;
      height: {fh_mm};
      writing-mode: horizontal-tb;
      display: flex;
      align-items: center;
      justify-content: center;
      font-family: {body_fonts};
      font-size: {ft_pt}pt;
      color: {fg_c};
    }}
    .level-1, .level-2, .level-3, .level-4, .level-5, .level-6 {{ font-family: {chap_fonts}; font-size: {f_pt}pt; font-weight: bold; }}
   ruby {{
      ruby-align: start;
      ruby-position: over;
    }}
    rt {{
      font-size: {r_pt}pt;
      line-height: 1;
      text-align: left;
    }}
    rt.bouten-rt {{
      font-family: {dot_fonts};
      font-size: {r_pt}pt;
    }}
    .cover-page {{
      width: {w_mm};
      height: {h_mm};
      background-color: {bg_c};
      writing-mode: vertical-rl;
      text-orientation: upright;
      display: flex;
      align-items: center;
      justify-content: center;
      font-family: {chap_fonts};
      font-size: {cv_pt}pt;
      font-weight: bold;
      letter-spacing: 2pt;
    }}
    </style></head><body><div class="page-bg"></div>{pages_html}</body></html>"""