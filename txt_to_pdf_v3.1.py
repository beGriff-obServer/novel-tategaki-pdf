import html
import os
from pathlib import Path
import re
import sys
import tempfile
from playwright.sync_api import sync_playwright
from pypdf import PdfReader, PdfWriter

# ==============================================================================
# 基本設定（一括変換フォルダ・1ページの組版グリッド）
# ==============================================================================
INPUT_DIR = "txt_input"     # 入力する小説テキスト(.txt)が入ったフォルダ名
OUTPUT_DIR = "pdf_output"   # 出力するPDFの保存先フォルダ名
CHARS_PER_LINE = 50         # 1行あたりの最大文字数（縦50文字）
LINES_PER_PAGE = 20         # 1ページあたりの行数（横20行）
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
# 行頭禁則（ぶら下げ対象）：句読点と閉じ括弧類のみ（「！」「？」は除外）
HANGING_CHARS = set("、。，．」』）〕］｝〉》】")

# 行頭禁則（追い出し対象）：「！」「？」を追加（51文字目に来た場合は50文字目ごと次行へ送る）
# ※長音記号「ー」および小書き文字は含まないため、そのまま行頭に来ます
OIDASHI_CHARS = set("！？・：；゛゜´｀¨＾￣＿ヽヾゝゞ〃仝々〆〇—‐／＼～∥｜…‥")

# 行末禁則（追い出し対象）：行末（50文字目）に来たら、次の行の先頭へ送る開き括弧類
TAIL_CHARS = set("「『（〔［｛〈《【‘“")

# 分離禁止対象（ペア追い出し）：50文字目と51文字目が同じ記号の連続（…… や ―― など）なら次行へ送る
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

RE_CHAPTER_HEAD = re.compile(r'^([ 　]*)(#{1,6})[ 　]*(.*)$')


def make_ruby_html(b: str, rt: str) -> str:
    # 親文字(b)の「中心」にルビ(rt)が来るよう位置を計算し、はみ出しを制限する
    offset = max((len(b) * 14 - len(rt) * 6) / 2, -14.0)
    if offset > 0:
        style_attr = f' style="padding-top:{offset}pt;"'
    elif offset < 0:
        style_attr = f' style="margin-top:{offset}pt;"'
    else:
        style_attr = ''
    return f'<ruby>{html.escape(b)}<rt{style_attr}>{html.escape(rt)}</rt></ruby>'


def tokenize_line(line: str) -> list[tuple]:
    # 1行のテキストを解析し、ルビ・傍点・通常文字のトークン列に分解する
    line = line.replace("(", "（").replace(")", "）")
    line = RE_RUBY_PIPE_ANGLE.sub('\x00R:\\1:\\2\x00', line)
    line = RE_RUBY_PIPE_PAREN.sub('\x00R:\\1:\\2\x00', line)
    line = RE_RUBY_AUTO_ANGLE.sub('\x00R:\\1:\\2\x00', line)
    line = RE_RUBY_AUTO_PAREN.sub('\x00R:\\1:\\2\x00', line)
    line = RE_BOUTEN.sub('\x00B:\\1\x00', line)

    tokens = []
    for part in RE_TOKEN_SPLIT.split(line):
        if not part:
            continue
        if part.startswith('\x00') and part.endswith('\x00'):
            c = part[1:-1]
            if c.startswith('R:'):
                _, b, rt = c.split(':', 2)
                tokens.append((make_ruby_html(b, rt), len(b), b, rt))
            elif c.startswith('B:'):
                for ch in c[2:]:
                    tokens.append((f'<ruby>{html.escape(ch)}<rt class="bouten-rt" style="padding-top:4pt;">•</rt></ruby>', 1, ch, None))
        else:
            for ch in part:
                tokens.append((html.escape(ch), 1, ch, None))
    return tokens


def wrap_tokens(tokens: list[tuple]) -> list[str]:
    # トークン列を指定文字数（CHARS_PER_LINE）で折り返し、禁則処理および長大ルビの行またぎ分割を行う
    lines, cur, clen, i = [], [], 0, 0
    while i < len(tokens):
        tok = tokens[i]
        html_str, l, raw, rt = tok

        if clen + l > CHARS_PER_LINE:
            # ルビの親文字が行をまたぐ場合：禁則処理を行わず分割し、文字数が長い方にだけルビを表示
            if rt is not None and l > 1:
                rem = CHARS_PER_LINE - clen
                head_b = raw[:rem]
                tail_b = raw[rem:]

                if len(head_b) >= len(tail_b):
                    cur.append(make_ruby_html(head_b, rt))
                    lines.append("".join(cur))
                    while len(tail_b) > CHARS_PER_LINE:
                        lines.append(html.escape(tail_b[:CHARS_PER_LINE]))
                        tail_b = tail_b[CHARS_PER_LINE:]
                    cur = [html.escape(tail_b)] if tail_b else []
                    clen = len(tail_b)
                else:
                    cur.append(html.escape(head_b))
                    lines.append("".join(cur))
                    cur = [make_ruby_html(tail_b, rt)]
                    clen = len(tail_b)
                i += 1
                continue
            else:
                lines.append("".join(cur))
                cur, clen = [html_str], l
        else:
            cur.append(html_str)
            clen += l

        # ちょうど50文字に達した瞬間の禁則チェック（ルビ付きトークンの直後も対象にする）
        if clen == CHARS_PER_LINE:
            # 1. [行末禁則] 50文字目が開き括弧（非ルビ）なら次行へ追い出し
            if rt is None and l == 1 and raw in TAIL_CHARS and len(cur) > 1:
                last = cur.pop()
                lines.append("".join(cur))
                cur, clen = [last], 1
            elif i + 1 < len(tokens):
                _, nl, nraw, nrt = tokens[i + 1]
                # 2. [分離禁止] 50文字目と51文字目が同じダッシュ・三点リーダーの連続（非ルビ）なら分断せず次行へ送る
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
                # 3. [連続句読点・閉じ括弧の追い出し]
                # 50文字目と51文字目がともに HANGING_CHARS（例: 49「い」50「。」51「」」）なら
                # ぶら下げず、49文字目（「い」）と50文字目（「。」）の2トークンごと次行の行頭へ送る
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
                    # 4. [行頭禁則・連続ぶら下げ]
                    # 51文字目以降に続く「句読点・閉じ括弧（HANGING_CHARS）」および
                    # 「！」「？」直後の空白・連続感嘆符疑問符をまとめて行末にぶら下げる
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
                                "　",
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
                    # 5. [行頭禁則・追い出し] ぶら下げ対象外で、次が追い出し禁則文字なら50文字目ごと次行へ送る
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


def build_pages(doc: str) -> tuple[str, list[tuple[str, int, int]]]:
    rows = collect_doc_rows(doc)
    pages, cur, bms = [], [], []
    for r in rows:
        if r["brk"] and cur: pages.append(cur); cur = []
        if r["mark"]: bms.append((r["mark"], len(pages), r["lv"]))
        cur.append((r["txt"], r["lv"]))
        if len(cur) == LINES_PER_PAGE: pages.append(cur); cur = []
    if cur: pages.append(cur)
    return "\n".join(render_page_html(p) for p in pages), bms


def strip_ruby_for_bookmark(text: str) -> str:
    # しおり表示用にルビ記号（｜・《》・（））と傍点記号を取り除く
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


def render_page_html(rows: list[tuple[str, int]]) -> str:
    cells = [f'<div class="line level-{lv}">{txt}</div>' if lv else f'<div class="line">{txt}</div>' for txt, lv in rows]
    while len(cells) < LINES_PER_PAGE:
        cells.append('<div class="line">\u3000</div>')
    return '<div class="page">\n' + '\n'.join(cells) + '\n</div>'


def collect_doc_rows(raw_text: str) -> list[dict]:
    rows = []
    for src in raw_text.splitlines():
        head = parse_heading_line(src.lstrip("\ufeff"))
        if head:
            lv, label, do_brk = head
            rows.extend([{"txt": w, "lv": lv, "brk": do_brk and k == 0, "mark": strip_ruby_for_bookmark(label).strip() if k == 0 else ""} for k, w in enumerate(wrap_tokens(tokenize_line(label)) or ["\u3000"])])
        else:
            rows.extend([{"txt": w, "lv": 0, "brk": False, "mark": ""} for w in (wrap_tokens(tokenize_line(src.lstrip("\ufeff"))) or ["\u3000"])])
    return rows


def get_theme(dark: bool, fk: str) -> tuple[str, str, str, str]:
    bg, fg = ("#000000", "#ffffff") if dark else ("#ffffff", "#000000")
    bf, cf = FONT_SETS.get(fk, FONT_SETS["gothic"])
    return bg, fg, bf, cf


def build_html(pages_html: str, is_dark: bool = True, font_key: str = "gothic") -> str:
    # A4縦・黒背景白文字・縦書き組版の完全なHTMLドキュメントを生成する
    bg_c, fg_c, body_fonts, chap_fonts = get_theme(is_dark, font_key)
    dot_fonts = '"Meiryo", "Yu Gothic", "Hiragino Sans", "Noto Sans CJK JP", sans-serif'

    return f"""<!DOCTYPE html><html lang="ja"><head><meta charset="UTF-8"><style>
    /* A4サイズ（595pt × 842pt）と余白設定 */
    @page {{ size: A4 portrait; margin: 25.03mm 18.04mm 20.09mm 18.04mm; background-color: {bg_c}; }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}

    /* 印刷時にページ端まで完全な黒背景にするための固定レイヤー */
    .page-bg {{ position: fixed; inset: -100pt; background-color: {bg_c}; z-index: -1; }}

    /* 基本フォントと縦書き設定 */
    html, body {{
      background-color: {bg_c};
      color: {fg_c};
      font-family: {body_fonts};
      font-size: 14pt;
      writing-mode: vertical-rl;
      text-orientation: upright;
      font-kerning: none;
      font-variant-east-asian: full-width;
    }}

    /* 1ページ分の描画領域：幅 24.65pt × 20行 = 493pt / 高さ 14pt × 50文字 + 余裕 = 714pt */
    .page {{ width: 493pt; height: 714pt; break-after: page; page-break-after: always; overflow: visible; }}
    .page:last-child {{ break-after: auto; page-break-after: auto; }}

    /* 1行分の枠 */
    .line {{ width: 24.65pt; height: 714pt; line-height: 24.65pt; font-size: 14pt; white-space: nowrap; overflow: visible; }}

    /* 章見出し用フォント */
    .level-1, .level-2, .level-3, .level-4, .level-5, .level-6 {{ font-family: {chap_fonts}; font-size: 14pt; font-weight: bold; }}

    /* ルビ・傍点共通設定 */
    ruby {{
      ruby-align: start;
      ruby-position: over;
    }}
    rt {{
      font-size: 6pt;
      line-height: 1;
      text-align: left;
    }}

    /* 傍点用：四角い中黒を避け、丸いドット（•）を6ptで描画 */
    rt.bouten-rt {{
      font-family: {dot_fonts};
      font-size: 6pt;
    }}
    </style></head><body><div class="page-bg"></div>{pages_html}</body></html>"""


def render_single_pdf(browser, input_path: Path, output_path: Path, tmp_dir: str, is_dark: bool = True, font_key: str = "gothic") -> None:
    

    # 起動済みのブラウザインスタンスを使って1ファイルをPDF変換する
    with open(input_path, "r", encoding="utf-8-sig") as f:
        pages_html, bookmarks = build_pages(f.read())

    _, fg_c, body_fonts, _ = get_theme(is_dark, font_key)
    footer_fonts = body_fonts.replace('"', "'")
    footer = (
        f'<div style="'
        f'width: 100%; '
        f'height: 20mm; '
        f'color: {fg_c} !important; '
        f'font-family: {footer_fonts}; '
        f'font-size: 14pt !important; '
        f'-webkit-print-color-adjust: exact; '
        f'display: flex; '
        f'align-items: center; '
        f'justify-content: center;'
        f'">‐ <span class="pageNumber" style="font-size: 14pt !important; color: {fg_c} !important;"></span> ‐</div>'
    )
    header = '<div style="width:100%;height:25mm;"></div>'
    margin = {"top": "25.03mm", "bottom": "20.09mm", "left": "18.04mm", "right": "18.04mm"}

    t_html = Path(tmp_dir) / f"{input_path.stem}_temp.html"
    t_pdf = Path(tmp_dir) / f"{input_path.stem}_temp.pdf"

    t_html.write_text(build_html(pages_html, is_dark, font_key), encoding="utf-8")

    page = browser.new_page()
    try:
        page.goto(t_html.as_uri())
        page.pdf(
            path=str(t_pdf),
            format="A4",
            print_background=True,
            display_header_footer=True,
            header_template=header,
            footer_template=footer,
            margin=margin,
        )
    finally:
        page.close()

    reader, writer = PdfReader(str(t_pdf)), PdfWriter()
    for p in reader.pages:
        writer.add_page(p)
    parents = {}
    for title, idx, lvl in bookmarks:
        if title and 0 <= idx < len(reader.pages):
            # 自分より上位（小さい数字）の直近の見出しを親にする
            parent_item = next((parents[k] for k in range(lvl - 1, 0, -1) if k in parents), None)
            parents[lvl] = writer.add_outline_item(title=title, page_number=idx, parent=parent_item)
            # 深い階層の古い履歴をクリア
            for k in [k for k in parents if k > lvl]:
                del parents[k]
    with open(output_path, "wb") as f:
        writer.write(f)


def convert_folder_to_pdfs(input_dir: str, output_dir: str, is_dark: bool = True, font_key: str = "gothic") -> None:
    # フォルダ内の全 .txt ファイルを一括で .pdf に変換する
    in_path = Path(input_dir)
    out_path = Path(output_dir)

    if not in_path.exists():
        in_path.mkdir(parents=True, exist_ok=True)
        print(f"入力フォルダを作成しました: {in_path.resolve()}")
        print("このフォルダに .txt ファイルを入れて再実行してください。")
        return

    txt_files = sorted(in_path.glob("*.txt"))
    if not txt_files:
        print(f"変換対象の .txt ファイルが見つかりません: {in_path.resolve()}")
        return

    out_path.mkdir(parents=True, exist_ok=True)
    print(f"{len(txt_files)} 件のファイルを一括変換します...")

    with tempfile.TemporaryDirectory() as tmp_dir, sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            for idx, txt_file in enumerate(txt_files, start=1):
                color_name = "黒背景" if is_dark else "白背景"
                font_name = "游明朝" if font_key == "mincho" else "HGゴシックE"
                tag = f"_{color_name}_{font_name}"
                pdf_file = out_path / f"{txt_file.stem}{tag}.pdf"
                try:
                    render_single_pdf(browser, txt_file, pdf_file, tmp_dir, is_dark, font_key)
                    print(f"[{idx}/{len(txt_files)}] 完了: {txt_file.name} -> {pdf_file.name}")
                except Exception as e:
                    print(f"[{idx}/{len(txt_files)}] エラー ({txt_file.name}): {e}")
        finally:
            browser.close()

    print(f"すべての一括処理が完了しました。保存先: {out_path.resolve()}")


import tkinter as tk
from tkinter import messagebox

def run_choice_dialog(root):
    tasks = []
    box = tk.Toplevel(root)
    box.title("スタイル選択")
    w, h = 390, 355
    box.geometry(f"{w}x{h}+{(box.winfo_screenwidth()-w)//2}+{(box.winfo_screenheight()-h)//2}")
    tk.Label(box, text="出力するPDFのスタイルを選択", font=("Yu Gothic UI", 10, "bold"), pady=12).pack()
    items = [
        ("1. 黒背景・白文字 ／ ゴシック体（スマホ・画面向け）", [(True, "gothic")]),
        ("2. 白背景・黒文字 ／ ゴシック体（すっきり読みやすい）", [(False, "gothic")]),
        ("3. 黒背景・白文字 ／ 明朝体（小説らしい雰囲気）", [(True, "mincho")]),
        ("4. 白背景・黒文字 ／ 明朝体（文庫本・印刷向け）", [(False, "mincho")]),
        ("5. 全4種類を一括出力（比較・配布用）", [(True, "gothic"), (False, "gothic"), (True, "mincho"), (False, "mincho")]),
    ]
    for idx, (text, job) in enumerate(items):
        if idx == 4:
            tk.Frame(box, height=1, bg="#cccccc").pack(fill="x", padx=25, pady=8)
        tk.Button(box, text=text, font=("Yu Gothic UI", 9), width=44, height=2, command=lambda j=job: (tasks.extend(j), box.destroy())).pack(pady=3)
    box.grab_set()
    root.wait_window(box)
    return tasks


def launch_gui_app():
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    root = tk.Tk()
    root.withdraw()

    if not os.path.isdir(INPUT_DIR):
        os.makedirs(INPUT_DIR, exist_ok=True)
        messagebox.showinfo(
            "準備完了",
            f"入力フォルダ「{INPUT_DIR}」を作りました。\n"
            "変換したい小説テキスト（.txt）を入れて、もう一度実行してください。"
        )
        os.startfile(INPUT_DIR)
        return

    if not list(Path(INPUT_DIR).glob("*.txt")):
        messagebox.showwarning(
            "ファイルなし",
            f"「{INPUT_DIR}」の中にテキストファイルがありません。\n"
            "ファイルを入れてから再実行してください。"
        )
        os.startfile(INPUT_DIR)
        return

    # 5択ボタンの選択ウィンドウを作る
    tasks = run_choice_dialog(root)
    if not tasks:
        return
    

    try:
        for dark_mode, font_style in tasks:
            convert_folder_to_pdfs(INPUT_DIR, OUTPUT_DIR, dark_mode, font_style)
        done_msg = "全4種類の変換が完了しました。" if len(tasks) == 4 else "PDFの変換が完了しました。"
        messagebox.showinfo("完了", done_msg)
        if os.path.isdir(OUTPUT_DIR):
            os.startfile(OUTPUT_DIR)
    except Exception as err:
        messagebox.showerror("エラー", f"変換エラーが発生しました:\n{err}")

if __name__ == "__main__":
    launch_gui_app()