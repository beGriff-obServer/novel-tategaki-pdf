import re

# ==============================================================================
# 基本設定（一括変換フォルダ・用紙サイズ別組版プリセット）
# ==============================================================================
INPUT_DIR = "txt_input"     # 入力する小説テキスト(.txt)が入ったフォルダ名
OUTPUT_DIR = "pdf_output"   # 出力するPDFの保存先フォルダ名

PAPER_PRESETS = {
    "a4": {
        "label": "A4判（210×297mm / 50字×20行 / 14pt）※標準・大画面向け",
        "suffix": "_A4判",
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
        "label": "新書判（103×182mm / 47字×15行 / 9pt）※ノベルズ向け",
        "suffix": "_新書判",
        "width_mm": "103mm",
        "height_mm": "182mm",
        "margin_top_mm": "15.0mm",
        "margin_bottom_mm": "14.0mm",
        "margin_lr_mm": "10.0mm",
        "header_h_mm": "15mm",
        "footer_h_mm": "14mm",
        "chars": 47,
        "lines": 15,
        "font_pt": 9.0,
        "ruby_pt": 4.5,
        "footer_pt": 9.0,
        "line_w_pt": 15.5,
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