import html
import os
from pathlib import Path
import re
import sys
import tempfile
import tkinter as tk
from tkinter import messagebox, ttk
from playwright.sync_api import sync_playwright
from pypdf import PdfReader, PdfWriter

# ==============================================================================
# 基本設定（一括変換フォルダ・用紙サイズ別組版プリセット）
# ==============================================================================
INPUT_DIR = "txt_input"     # 入力する小説テキスト(.txt)が入ったフォルダ名
OUTPUT_DIR = "pdf_output"   # 出力するPDFの保存先フォルダ名

PAPER_PRESETS = {
    "a4": {
        "label": "A4判（210×297mm / 50字×20行 / 14pt）※標準・大画面向け",
        "suffix": "",
        "width_mm": "210mm",
        "height_mm": "297mm",
        "margin_top_mm": "25.03mm",
        "margin_bottom_mm": "20.09mm",
        "margin_lr_mm": "18.04mm",
        "header_h_mm": "25mm",
        "footer_h_mm": "20mm",
        "chars": 50,
        "lines": 20,
        "font_pt": 14.0,
        "ruby_pt": 6.0,
        "footer_pt": 14.0,
        "line_w_pt": 24.65,
        "page_w_pt": 493.0,
        "page_h_pt": 714.0,
        "cover_pt": 24.0,
    },
    "bunko": {
        "label": "文庫判・A6（105×148mm / 40字×16行 / 8.5pt）※スマホ・文庫向け",
        "suffix": "_文庫A6",
        "width_mm": "105mm",
        "height_mm": "148mm",
        "margin_top_mm": "13.0mm",
        "margin_bottom_mm": "12.0mm",
        "margin_lr_mm": "10.0mm",
        "header_h_mm": "13mm",
        "footer_h_mm": "12mm",
        "chars": 40,
        "lines": 16,
        "font_pt": 8.5,
        "ruby_pt": 4.2,
        "footer_pt": 8.5,
        "line_w_pt": 15.0,
        "page_w_pt": 240.0,
        "page_h_pt": 348.0,
        "cover_pt": 16.0,
    },
    "shinsho": {
        "label": "新書判（103×182mm / 47字×17行 / 9pt）※ノベルズ向け",
        "suffix": "_新書判",
        "width_mm": "103mm",
        "height_mm": "182mm",
        "margin_top_mm": "15.0mm",
        "margin_bottom_mm": "14.0mm",
        "margin_lr_mm": "10.0mm",
        "header_h_mm": "15mm",
        "footer_h_mm": "14mm",
        "chars": 47,
        "lines": 17,
        "font_pt": 9.0,
        "ruby_pt": 4.5,
        "footer_pt": 9.0,
        "line_w_pt": 13.8,
        "page_w_pt": 234.6,
        "page_h_pt": 433.0,
        "cover_pt": 17.0,
    },
}

FONT_SETS = {
    "gothic": (
        '"HGゴシックE", "HGGothicE", "BIZ UDGothic", "Yu Gothic", "Hiragino Kaku Gothic ProN", "Noto Sans CJK JP", sans-serif',
        '"HG創英角ゴシックUB", "HGSoeiKakugothicUB", "Yu Gothic UI", "Hiragino Kaku Gothic StdN", "Noto Sans CJK JP", sans-serif',
    ),
    "mincho": (
        '"Yu Mincho", "YuMincho", "Hiragino Mincho ProN", "Noto Serif CJK JP", "Noto Serif JP", serif',
        '"Yu Mincho", "YuMincho", "Hiragino Mincho ProN", "Noto Serif CJK JP", "Noto Serif JP", serif',
    ),
}

# ==============================================================================
# 日本語禁則処理用の文字セット定義
# ==============================================================================
HANGING_CHARS = set("、。，．」』）〕］｝〉》】")
OIDASHI_CHARS = set("！？・：；゛゜´｀¨＾￣＿ヽヾゝゞ〃仝々〆〇—‐／＼～∥｜…‥")
TAIL_CHARS = set("「『（〔［｛〈《【‘“")
NO_SPLIT_CHARS = set("…‥—―─")

# ==============================================================================
# 事前コンパイル済み正規表現（ルビ・傍点・見出し解析）
# ==============================================================================
RE_RUBY_PIPE_ANGLE = re.compile(r'[｜|]([^｜|\n《》]+)《([^》\n]+)》')
RE_RUBY_PIPE_PAREN = re.compile(r'[｜|]([^｜|\n（）()]+)[（(]([ぁ-んァ-ヴー・\s]+)[）)]')
RE_RUBY_AUTO_ANGLE = re.compile(
    r'([\u4E00-\u9FFF\u3400-\u4DBF\uF900-\uFAFF々〆〇ヶヵ]+)《([^》\n]+)》'
)
RE_RUBY_AUTO_PAREN = re.compile(
    r'([\u4E00-\u9FFF\u3400-\u4DBF\uF900-\uFAFF々〆〇ヶヵ]+|[ァ-ヴー]+)[（(]([ぁ-んァ-ヴー・]+)[）)]'
)
RE_BOUTEN = re.compile(r'《《([^》\n]+)》》')
RE_TOKEN_SPLIT = re.compile(r'(\x00[^\x00]+\x00)')
RE_CHAPTER_HEAD = re.compile(r'^([ 　]*)(#{1,6}) ?(.*)$')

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

def build_pages(doc: str, layout: dict) -> tuple[str, list[tuple[str, int, int]]]:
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
    return "\n".join(render_page_html(p, lines_per_page) for p in pages), bms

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

def render_page_html(rows: list[tuple[str, int]], lines_per_page: int) -> str:
    cells = [f'<div class="line level-{lv}">{txt}</div>' if lv else f'<div class="line">{txt}</div>' for txt, lv in rows]
    while len(cells) < lines_per_page:
        cells.append('<div class="line">\u3000</div>')
    return '<div class="page">\n' + '\n'.join(cells) + '\n</div>'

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
    mt_mm = layout["margin_top_mm"]
    mb_mm = layout["margin_bottom_mm"]
    mlr_mm = layout["margin_lr_mm"]
    f_pt = layout["font_pt"]
    r_pt = layout["ruby_pt"]
    lw_pt = layout["line_w_pt"]
    pw_pt = layout["page_w_pt"]
    ph_pt = layout["page_h_pt"]
    cv_pt = layout["cover_pt"]

    return f"""<!DOCTYPE html><html lang="ja"><head><meta charset="UTF-8"><style>
    @page {{ size: {w_mm} {h_mm}; margin: {mt_mm} {mlr_mm} {mb_mm} {mlr_mm}; background-color: {bg_c}; }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
    .page-bg {{ position: fixed; inset: -100pt; background-color: {bg_c}; z-index: -1; }}
    html, body {{
      background-color: {bg_c};
      color: {fg_c};
      font-family: {body_fonts};
      font-size: {f_pt}pt;
      writing-mode: vertical-rl;
      text-orientation: upright;
      font-kerning: none;
      font-variant-east-asian: full-width;
    }}
    .page {{ width: {pw_pt}pt; height: {ph_pt}pt; break-after: page; page-break-after: always; overflow: visible; }}
    .page:last-child {{ break-after: auto; page-break-after: auto; }}
    .line {{ width: {lw_pt}pt; height: {ph_pt}pt; line-height: {lw_pt}pt; font-size: {f_pt}pt; white-space: nowrap; overflow: visible; }}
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
      width: {pw_pt}pt;
      height: {ph_pt}pt;
      display: flex;
      align-items: center;
      justify-content: center;
      font-family: {chap_fonts};
      font-size: {cv_pt}pt;
      font-weight: bold;
      letter-spacing: 2pt;
    }}
    </style></head><body><div class="page-bg"></div>{pages_html}</body></html>"""

def make_footer_html(fg_c: str, body_fonts: str, layout: dict, page_offset: int = 0) -> str:
    footer_fonts = body_fonts.replace('"', "'")
    ft_pt = layout["footer_pt"]
    fh_mm = layout["footer_h_mm"]
    if page_offset == 0:
        num_html = f'<span class="pageNumber" style="font-size: {ft_pt}pt !important; color: {fg_c} !important;"></span>'
    else:
        num_html = (
            f'<span class="pageNumber" id="pnum" style="font-size: {ft_pt}pt !important; color: {fg_c} !important;"></span>'
            f'<script>document.getElementById("pnum").textContent = parseInt(document.getElementById("pnum").textContent || "1") + {page_offset};</script>'
        )
    return (
        f'<div style="'
        f'width: 100%; '
        f'height: {fh_mm}; '
        f'color: {fg_c} !important; '
        f'font-family: {footer_fonts}; '
        f'font-size: {ft_pt}pt !important; '
        f'-webkit-print-color-adjust: exact; '
        f'display: flex; '
        f'align-items: center; '
        f'justify-content: center;'
        f'">‐ {num_html} ‐</div>'
    )

def render_html_to_pdf(browser, html_str: str, pdf_path: Path, tmp_html_path: Path, layout: dict, is_dark: bool, font_key: str, show_footer: bool = True, page_offset: int = 0):
    _, fg_c, body_fonts, _ = get_theme(is_dark, font_key)
    hh_mm = layout["header_h_mm"]
    fh_mm = layout["footer_h_mm"]
    header = f'<div style="width:100%;height:{hh_mm};"></div>'
    footer = make_footer_html(fg_c, body_fonts, layout, page_offset) if show_footer else f'<div style="width:100%;height:{fh_mm};"></div>'
    margin = {
        "top": layout["margin_top_mm"],
        "bottom": layout["margin_bottom_mm"],
        "left": layout["margin_lr_mm"],
        "right": layout["margin_lr_mm"],
    }

    tmp_html_path.write_text(html_str, encoding="utf-8")
    page = browser.new_page()
    try:
        page.goto(tmp_html_path.as_uri())
        page.pdf(
            path=str(pdf_path),
            width=layout["width_mm"],
            height=layout["height_mm"],
            print_background=True,
            display_header_footer=True,
            header_template=header,
            footer_template=footer,
            margin=margin,
        )
    finally:
        page.close()

def write_bookmarks(writer: PdfWriter, bookmarks: list[tuple[str, int, int]], total_pages: int):
    parents = {}
    for title, idx, lvl in bookmarks:
        if title and 0 <= idx < total_pages:
            parent_item = next((parents[k] for k in range(lvl - 1, 0, -1) if k in parents), None)
            parents[lvl] = writer.add_outline_item(title=title, page_number=idx, parent=parent_item)
            for k in [k for k in parents if k > lvl]:
                del parents[k]

def extract_chapter_title_from_file(item: Path, raw_text: str) -> str:
    for line in raw_text.splitlines():
        clean = strip_ruby_for_bookmark(line.lstrip("\ufeff")).strip(" \t\r\n　")
        if clean:
            clean = re.sub(r"^#{1,6}\s*", "", clean).strip(" \t\r\n　")
            if clean:
                return clean
    return re.sub(r"^\d+_", "", item.stem).strip(" \t\r\n　")

def render_single_pdf(browser, item: Path, raw_text: str, parsed_data, output_path, tmp_dir, layout: dict, is_dark=True, font_key="gothic", show_footer: bool = True):
    pages_html, bookmarks = parsed_data
    t_html = Path(tmp_dir) / f"{item.stem}_temp.html"
    t_pdf = Path(tmp_dir) / f"{item.stem}_temp.pdf"

    render_html_to_pdf(browser, build_html(pages_html, layout, is_dark, font_key), t_pdf, t_html, layout, is_dark, font_key, show_footer=show_footer, page_offset=0)

    reader, writer = PdfReader(str(t_pdf)), PdfWriter()
    for p in reader.pages:
        writer.add_page(p)
    if not bookmarks:
        bookmarks = [(extract_chapter_title_from_file(item, raw_text), 0, 1)]
    write_bookmarks(writer, bookmarks, len(reader.pages))
    with open(output_path, "wb") as f:
        writer.write(f)

def render_merged_pdf(browser, txt_files, output_path, tmp_dir, layout: dict, is_dark, font_key, use_cover, book_title, show_footer, progress_cb, cancel_flag):
    writer = PdfWriter()
    all_bookmarks = []
    current_page_count = 0

    if use_cover and book_title.strip():
        cover_html = build_html(f'<div class="cover-page">{html.escape(book_title.strip())}</div>', layout, is_dark, font_key)
        c_html = Path(tmp_dir) / "cover_temp.html"
        c_pdf = Path(tmp_dir) / "cover_temp.pdf"
        render_html_to_pdf(browser, cover_html, c_pdf, c_html, layout, is_dark, font_key, show_footer=False, page_offset=0)
        c_reader = PdfReader(str(c_pdf))
        for p in c_reader.pages:
            writer.add_page(p)
        current_page_count += len(c_reader.pages)

    total = len(txt_files)
    for idx, item in enumerate(txt_files, 1):
        if cancel_flag["cancelled"]:
            return False
        progress_cb(idx, total, item.name)

        raw_text = load_text_safely(item)
        pages_html, bookmarks = build_pages(raw_text, layout)
        t_html = Path(tmp_dir) / f"part_{idx:04d}.html"
        t_pdf = Path(tmp_dir) / f"part_{idx:04d}.pdf"

        render_html_to_pdf(
            browser,
            build_html(pages_html, layout, is_dark, font_key),
            t_pdf,
            t_html,
            layout,
            is_dark,
            font_key,
            show_footer=show_footer,
            page_offset=current_page_count,
        )

        reader = PdfReader(str(t_pdf))
        for p in reader.pages:
            writer.add_page(p)

        if bookmarks:
            for title, page_idx, lvl in bookmarks:
                clean_bm = title.strip(" \t\r\n　")
                if clean_bm:
                    all_bookmarks.append((clean_bm, page_idx + current_page_count, lvl))
        else:
            chap_title = extract_chapter_title_from_file(item, raw_text)
            all_bookmarks.append((chap_title, current_page_count, 1))

        current_page_count += len(reader.pages)

    if cancel_flag["cancelled"]:
        return False

    write_bookmarks(writer, all_bookmarks, current_page_count)
    with open(output_path, "wb") as f:
        writer.write(f)
    return True

def run_config_dialog(root, default_in_dir: Path):
    from tkinter import filedialog
    result = {}
    box = tk.Toplevel(root)
    box.title("縦書き小説PDF 一括変換ツール v4.0")
    w, h = 880, 410
    box.geometry(f"{w}x{h}+{(box.winfo_screenwidth()-w)//2}+{(box.winfo_screenheight()-h)//2}")
    box.resizable(False, False)

    selected_dir_var = tk.StringVar(value=str(default_in_dir.resolve()))
    paper_var = tk.StringVar(value="a4")
    merge_var = tk.BooleanVar(value=True)
    cover_var = tk.BooleanVar(value=True)
    init_title = default_in_dir.name if default_in_dir.name != INPUT_DIR else "作品タイトル"
    title_var = tk.StringVar(value=init_title)
    footer_var = tk.BooleanVar(value=True)

    main_container = tk.Frame(box)
    main_container.pack(fill="both", expand=True, padx=16, pady=12)

    left_col = tk.Frame(main_container)
    left_col.pack(side="left", fill="both", expand=True, padx=(0, 8))

    right_col = tk.Frame(main_container)
    right_col.pack(side="right", fill="both", expand=True, padx=(8, 0))

    dir_frame = tk.LabelFrame(left_col, text=" 入力テキストフォルダ設定 ", font=("Yu Gothic UI", 9, "bold"), padx=10, pady=6)
    dir_frame.pack(fill="x", pady=(0, 8))

    dir_row = tk.Frame(dir_frame)
    dir_row.pack(fill="x")

    dir_lbl = tk.Label(dir_row, text=f"フォルダ：{default_in_dir.name}", font=("Yu Gothic UI", 9), width=32, anchor="w")
    dir_lbl.pack(side="left")

    def choose_folder():
        chosen = filedialog.askdirectory(title="テキスト(.txt)が入ったフォルダを選択", initialdir=selected_dir_var.get())
        if chosen:
            p = Path(chosen)
            selected_dir_var.set(str(p))
            dir_lbl.config(text=f"フォルダ：{p.name}")
            if p.name != INPUT_DIR:
                title_var.set(p.name)

    tk.Button(dir_row, text="フォルダ変更...", font=("Yu Gothic UI", 9), command=choose_folder).pack(side="right")

    paper_frame = tk.LabelFrame(left_col, text=" 用紙サイズ・組版プリセット ", font=("Yu Gothic UI", 9, "bold"), padx=10, pady=6)
    paper_frame.pack(fill="x", pady=(0, 8))

    for key in ("a4", "bunko", "shinsho"):
        tk.Radiobutton(
            paper_frame,
            text=PAPER_PRESETS[key]["label"],
            variable=paper_var,
            value=key,
            font=("Yu Gothic UI", 9),
        ).pack(anchor="w", pady=1)

    mode_frame = tk.LabelFrame(left_col, text=" 出力モード設定 ", font=("Yu Gothic UI", 9, "bold"), padx=10, pady=6)
    mode_frame.pack(fill="both", expand=True)

    def toggle_cover_state():
        state = "normal" if merge_var.get() else "disabled"
        chk_cover.config(state=state)
        ent_title.config(state=state if cover_var.get() else "disabled")

    tk.Radiobutton(
        mode_frame,
        text="フォルダ内の全テキストを1冊のPDFに結合出力する（章ごとに改ページ）",
        variable=merge_var,
        value=True,
        font=("Yu Gothic UI", 9),
        command=toggle_cover_state,
    ).pack(anchor="w")

    sub_cover = tk.Frame(mode_frame)
    sub_cover.pack(fill="x", padx=(18, 0), pady=(2, 4))

    chk_cover = tk.Checkbutton(
        sub_cover,
        text="1ページ目に表紙（タイトル）を入れる：",
        variable=cover_var,
        font=("Yu Gothic UI", 9),
        command=toggle_cover_state,
    )
    chk_cover.pack(side="left")

    ent_title = tk.Entry(sub_cover, textvariable=title_var, font=("Yu Gothic UI", 9), width=18)
    ent_title.pack(side="left", padx=(4, 0))

    tk.Radiobutton(
        mode_frame,
        text="ファイルごとに個別のPDFとして出力する（従来通り）",
        variable=merge_var,
        value=False,
        font=("Yu Gothic UI", 9),
        command=toggle_cover_state,
    ).pack(anchor="w")

    tk.Checkbutton(
        mode_frame,
        text="ページ番号（‐ 1 ‐）を表示する",
        variable=footer_var,
        font=("Yu Gothic UI", 9),
    ).pack(anchor="w", pady=(6, 0))

    style_frame = tk.LabelFrame(right_col, text=" スタイルを選択して変換開始 ", font=("Yu Gothic UI", 9, "bold"), padx=12, pady=8)
    style_frame.pack(fill="both", expand=True)

    items = [
        ("1. 黒背景・白文字 ／ ゴシック体（高速・画面向け）", [(True, "gothic")]),
        ("2. 白背景・黒文字 ／ ゴシック体（高速・印刷向け）", [(False, "gothic")]),
        ("3. 黒背景・白文字 ／ 明朝体（小説風・描画に時間要）", [(True, "mincho")]),
        ("4. 白背景・黒文字 ／ 明朝体（文庫風・描画に時間要）", [(False, "mincho")]),
        ("5. 全4種類を一括出力（※長編は1種ずつ推奨）", [(True, "gothic"), (False, "gothic"), (True, "mincho"), (False, "mincho")]),
    ]

    def start_with(job):
        in_path = Path(selected_dir_var.get())
        txts = sorted(in_path.glob("*.txt"))
        if not txts:
            messagebox.showwarning("ファイルなし", f"「{in_path.name}」の中にテキストファイル(.txt)がありません。", parent=box)
            return
        result["tasks"] = job
        result["paper"] = paper_var.get()
        result["in_dir"] = in_path
        result["txt_files"] = txts
        result["merge"] = merge_var.get()
        result["cover"] = cover_var.get()
        result["title"] = title_var.get()
        result["show_footer"] = footer_var.get()
        box.destroy()

    for idx, (text, job) in enumerate(items):
        if idx == 4:
            tk.Frame(style_frame, height=1, bg="#cccccc").pack(fill="x", padx=8, pady=8)
        tk.Button(
            style_frame,
            text=text,
            font=("Yu Gothic UI", 9),
            width=44,
            height=2,
            command=lambda j=job: start_with(j),
        ).pack(pady=4, fill="x")

    box.grab_set()
    root.wait_window(box)
    return result

def launch_gui_app():
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    root = tk.Tk()
    root.withdraw()

    default_in = Path(INPUT_DIR)
    default_in.mkdir(parents=True, exist_ok=True)

    cfg = run_config_dialog(root, default_in)
    if not cfg:
        return

    tasks = cfg["tasks"]
    layout = PAPER_PRESETS[cfg["paper"]]
    txt_files = cfg["txt_files"]
    is_merge = cfg["merge"]
    use_cover = cfg["cover"]
    book_title = cfg["title"]
    show_footer = cfg["show_footer"]

    prog_win = tk.Toplevel(root)
    prog_win.title("PDF変換中...")
    pw_w, pw_h = 420, 150
    prog_win.geometry(f"{pw_w}x{pw_h}+{(prog_win.winfo_screenwidth()-pw_w)//2}+{(prog_win.winfo_screenheight()-pw_h)//2}")
    prog_win.resizable(False, False)

    status_var = tk.StringVar(value="ブラウザエンジンを起動しています...")
    tk.Label(prog_win, textvariable=status_var, font=("Yu Gothic UI", 9)).pack(pady=(16, 8))

    pbar = ttk.Progressbar(prog_win, length=360, mode="determinate")
    pbar.pack(pady=(0, 12))

    cancel_flag = {"cancelled": False}
    def on_cancel():
        cancel_flag["cancelled"] = True
        status_var.set("キャンセル処理中...（現在の章が終わり次第停止します）")
        btn_cancel.config(state="disabled")

    btn_cancel = tk.Button(prog_win, text="キャンセル", font=("Yu Gothic UI", 9), width=14, command=on_cancel)
    btn_cancel.pack()
    prog_win.protocol("WM_DELETE_WINDOW", on_cancel)
    prog_win.update()

    def update_progress(curr, total, fname, style_idx=1, style_total=1):
        pbar["maximum"] = total
        pbar["value"] = curr
        prefix = f"[スタイル {style_idx}/{style_total}] " if style_total > 1 else ""
        status_var.set(f"{prefix}処理中 ({curr}/{total}) : {fname}")
        prog_win.update()

    out_p = Path(OUTPUT_DIR)
    out_p.mkdir(parents=True, exist_ok=True)

    try:
        completed = True
        with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
            for s_idx, (dark, font) in enumerate(tasks, 1):
                if cancel_flag["cancelled"]:
                    completed = False
                    break
                label = f"{layout['suffix']}_{'黒背景' if dark else '白背景'}_{'游明朝' if font == 'mincho' else 'HGゴシックE'}"
                br = pw.chromium.launch()
                try:
                    if is_merge:
                        safe_title = re.sub(r'[\\/:*?"<>|]', "_", book_title.strip()) or "結合作品"
                        out_file = out_p / f"{safe_title}{label}.pdf"
                        ok = render_merged_pdf(
                            br,
                            txt_files,
                            out_file,
                            tmp,
                            layout,
                            dark,
                            font,
                            use_cover,
                            book_title,
                            show_footer,
                            lambda c, t, fn, si=s_idx, st=len(tasks): update_progress(c, t, fn, si, st),
                            cancel_flag,
                        )
                        if not ok:
                            completed = False
                            break
                    else:
                        total = len(txt_files)
                        for idx, item in enumerate(txt_files, 1):
                            if cancel_flag["cancelled"]:
                                completed = False
                                break
                            update_progress(idx, total, item.name, s_idx, len(tasks))
                            raw_text = load_text_safely(item)
                            parsed = build_pages(raw_text, layout)
                            render_single_pdf(br, item, raw_text, parsed, out_p / f"{item.stem}{label}.pdf", tmp, layout, dark, font, show_footer)
                finally:
                    br.close()

        prog_win.destroy()

        if not completed:
            messagebox.showinfo("中断", "変換をキャンセルしました。")
        else:
            done_msg = "全4種類の変換が完了しました。" if len(tasks) == 4 else "PDFの変換が完了しました。"
            messagebox.showinfo("完了", done_msg)
            if os.path.isdir(OUTPUT_DIR):
                os.startfile(OUTPUT_DIR)

    except PermissionError:
        prog_win.destroy()
        messagebox.showerror("ファイル使用中", "出力先のPDFが他のソフトで開かれています。\nPDFを閉じてからもう一度実行してください。")
    except Exception as err:
        prog_win.destroy()
        messagebox.showerror("エラー", f"変換エラーが発生しました:\n{err}")

if __name__ == "__main__":
    launch_gui_app()