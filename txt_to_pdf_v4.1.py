import ctypes
import os
from pathlib import Path
import re
import sys
import tempfile
import tkinter as tk
from tkinter import messagebox, ttk
from playwright.sync_api import sync_playwright
from pdf_presets import INPUT_DIR, OUTPUT_DIR, PAPER_PRESETS
from pdf_renderer import render_merged_pdf, render_single_pdf
from pdf_typesetter import build_pages, load_text_safely

# ダークカーキ（迷彩・ミリタリーOD色）配色パレット
KHAKI_BG = "#232B1E"        # メイン背景（深いミリタリーオリーブ）
KHAKI_PANEL = "#2E3827"     # 枠内背景（ODグリーン・カーキ）
KHAKI_BTN = "#435238"       # ボタン背景（迷彩カーキグリーン）
KHAKI_BTN_ACT = "#556847"   # ボタン押下・ホバー時
KHAKI_INPUT = "#192015"     # 入力欄・選択ボックス背景
KHAKI_FG = "#EEF2E8"        # メイン文字色（生成り白）
KHAKI_ACCENT = "#C8DBB8"    # 枠タイトル文字色（ライトオリーブ）
KHAKI_BORDER = "#566948"    # 枠線色

def apply_dark_titlebar(win):
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        value = ctypes.c_int(2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(value), ctypes.sizeof(value))
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 19, ctypes.byref(value), ctypes.sizeof(value))
    except Exception:
        pass

def show_khaki_msg(parent, title: str, message: str):
    dlg = tk.Toplevel(parent)
    dlg.title(title)
    w, h = 420, 165
    dlg.geometry(f"{w}x{h}+{(dlg.winfo_screenwidth()-w)//2}+{(dlg.winfo_screenheight()-h)//2}")
    dlg.resizable(False, False)
    dlg.configure(bg=KHAKI_BG)
    apply_dark_titlebar(dlg)

    tk.Label(
        dlg, text=message, font=("Yu Gothic UI", 9),
        bg=KHAKI_BG, fg=KHAKI_FG, justify="left", wraplength=380
    ).pack(expand=True, padx=20, pady=(16, 8))

    btn = tk.Button(
        dlg, text="OK", font=("Yu Gothic UI", 9, "bold"), width=12,
        bg=KHAKI_BTN, fg=KHAKI_FG, activebackground=KHAKI_BTN_ACT, activeforeground=KHAKI_FG,
        relief="groove", command=dlg.destroy
    )
    btn.pack(pady=(0, 14))
    btn.focus_set()
    dlg.bind("<Return>", lambda e: dlg.destroy())
    dlg.bind("<Escape>", lambda e: dlg.destroy())
    dlg.grab_set()
    parent.wait_window(dlg)

def run_config_dialog(root, default_in_dir: Path):
    from tkinter import filedialog
    result = {}
    box = tk.Toplevel(root)
    box.title("縦書き小説PDF 一括変換ツール v4.1")
    w, h = 880, 410
    box.geometry(f"{w}x{h}+{(box.winfo_screenwidth()-w)//2}+{(box.winfo_screenheight()-h)//2}")
    box.resizable(False, False)
    box.configure(bg=KHAKI_BG)
    apply_dark_titlebar(box)

    selected_dir_var = tk.StringVar(value=str(default_in_dir.resolve()))
    paper_var = tk.StringVar(value="a4")
    merge_var = tk.BooleanVar(value=True)
    cover_var = tk.BooleanVar(value=True)
    init_title = default_in_dir.name if default_in_dir.name != INPUT_DIR else "作品タイトル"
    title_var = tk.StringVar(value=init_title)
    footer_var = tk.BooleanVar(value=True)

    main_container = tk.Frame(box, bg=KHAKI_BG)
    main_container.pack(fill="both", expand=True, padx=16, pady=12)

    left_col = tk.Frame(main_container, bg=KHAKI_BG)
    left_col.pack(side="left", fill="both", expand=True, padx=(0, 8))

    right_col = tk.Frame(main_container, bg=KHAKI_BG)
    right_col.pack(side="right", fill="both", expand=True, padx=(8, 0))

    dir_frame = tk.LabelFrame(
        left_col, text=" 入力テキストフォルダ設定 ", font=("Yu Gothic UI", 9, "bold"),
        bg=KHAKI_PANEL, fg=KHAKI_ACCENT, highlightbackground=KHAKI_BORDER, padx=10, pady=6
    )
    dir_frame.pack(fill="x", pady=(0, 8))

    dir_row = tk.Frame(dir_frame, bg=KHAKI_PANEL)
    dir_row.pack(fill="x")

    dir_lbl = tk.Label(dir_row, text=f"フォルダ：{default_in_dir.name}", font=("Yu Gothic UI", 9), width=32, anchor="w", bg=KHAKI_PANEL, fg=KHAKI_FG)
    dir_lbl.pack(side="left")

    def choose_folder():
        chosen = filedialog.askdirectory(title="テキスト(.txt)が入ったフォルダを選択", initialdir=selected_dir_var.get())
        if chosen:
            p = Path(chosen)
            selected_dir_var.set(str(p))
            dir_lbl.config(text=f"フォルダ：{p.name}")
            if p.name != INPUT_DIR:
                title_var.set(p.name)

    tk.Button(
        dir_row, text="フォルダ変更...", font=("Yu Gothic UI", 9),
        bg=KHAKI_BTN, fg=KHAKI_FG, activebackground=KHAKI_BTN_ACT, activeforeground=KHAKI_FG,
        relief="groove", command=choose_folder
    ).pack(side="right")

    paper_frame = tk.LabelFrame(
        left_col, text=" 用紙サイズ・組版プリセット ", font=("Yu Gothic UI", 9, "bold"),
        bg=KHAKI_PANEL, fg=KHAKI_ACCENT, highlightbackground=KHAKI_BORDER, padx=10, pady=6
    )
    paper_frame.pack(fill="x", pady=(0, 8))

    for key in ("a4", "bunko", "shinsho"):
        tk.Radiobutton(
            paper_frame,
            text=PAPER_PRESETS[key]["label"],
            variable=paper_var,
            value=key,
            font=("Yu Gothic UI", 9),
            bg=KHAKI_PANEL,
            fg=KHAKI_FG,
            selectcolor=KHAKI_INPUT,
            activebackground=KHAKI_PANEL,
            activeforeground=KHAKI_FG,
        ).pack(anchor="w", pady=1)

    mode_frame = tk.LabelFrame(
        left_col, text=" 出力モード設定 ", font=("Yu Gothic UI", 9, "bold"),
        bg=KHAKI_PANEL, fg=KHAKI_ACCENT, highlightbackground=KHAKI_BORDER, padx=10, pady=6
    )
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
        bg=KHAKI_PANEL,
        fg=KHAKI_FG,
        selectcolor=KHAKI_INPUT,
        activebackground=KHAKI_PANEL,
        activeforeground=KHAKI_FG,
        command=toggle_cover_state,
    ).pack(anchor="w")

    sub_cover = tk.Frame(mode_frame, bg=KHAKI_PANEL)
    sub_cover.pack(fill="x", padx=(18, 0), pady=(2, 4))

    chk_cover = tk.Checkbutton(
        sub_cover,
        text="1ページ目に表紙（タイトル）を入れる：",
        variable=cover_var,
        font=("Yu Gothic UI", 9),
        bg=KHAKI_PANEL,
        fg=KHAKI_FG,
        selectcolor=KHAKI_INPUT,
        activebackground=KHAKI_PANEL,
        activeforeground=KHAKI_FG,
        disabledforeground="#7A8273",
        command=toggle_cover_state,
    )
    chk_cover.pack(side="left")

    ent_title = tk.Entry(
        sub_cover, textvariable=title_var, font=("Yu Gothic UI", 9), width=18,
        bg=KHAKI_INPUT, fg=KHAKI_FG, insertbackground=KHAKI_FG,
        disabledbackground="#252A21", disabledforeground="#7A8273", relief="flat"
    )
    ent_title.pack(side="left", padx=(4, 0))

    tk.Radiobutton(
        mode_frame,
        text="ファイルごとに個別のPDFとして出力する（従来通り）",
        variable=merge_var,
        value=False,
        font=("Yu Gothic UI", 9),
        bg=KHAKI_PANEL,
        fg=KHAKI_FG,
        selectcolor=KHAKI_INPUT,
        activebackground=KHAKI_PANEL,
        activeforeground=KHAKI_FG,
        command=toggle_cover_state,
    ).pack(anchor="w")

    tk.Checkbutton(
        mode_frame,
        text="ページ番号（‐ 1 ‐）を表示する",
        variable=footer_var,
        font=("Yu Gothic UI", 9),
        bg=KHAKI_PANEL,
        fg=KHAKI_FG,
        selectcolor=KHAKI_INPUT,
        activebackground=KHAKI_PANEL,
        activeforeground=KHAKI_FG,
    ).pack(anchor="w", pady=(6, 0))

    style_frame = tk.LabelFrame(
        right_col, text=" スタイルを選択して変換開始 ", font=("Yu Gothic UI", 9, "bold"),
        bg=KHAKI_PANEL, fg=KHAKI_ACCENT, highlightbackground=KHAKI_BORDER, padx=12, pady=8
    )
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
        txts = sorted(p for p in in_path.glob("*.txt") if not p.name.startswith("_統合版_"))
        if not txts:
            show_khaki_msg(box, "ファイルなし", f"「{in_path.name}」の中にテキストファイル(.txt)がありません。")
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
            tk.Frame(style_frame, height=1, bg=KHAKI_BORDER).pack(fill="x", padx=8, pady=8)
        tk.Button(
            style_frame,
            text=text,
            font=("Yu Gothic UI", 9),
            width=44,
            height=2,
            bg=KHAKI_BTN,
            fg=KHAKI_FG,
            activebackground=KHAKI_BTN_ACT,
            activeforeground=KHAKI_FG,
            relief="groove",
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
    prog_win.configure(bg=KHAKI_BG)
    apply_dark_titlebar(prog_win)

    status_var = tk.StringVar(value="ブラウザエンジンを起動しています...")
    tk.Label(prog_win, textvariable=status_var, font=("Yu Gothic UI", 9), bg=KHAKI_BG, fg=KHAKI_FG).pack(pady=(16, 8))

    style = ttk.Style()
    style.theme_use("default")
    style.configure("Khaki.Horizontal.TProgressbar", troughcolor=KHAKI_INPUT, background="#6D8259", bordercolor=KHAKI_BORDER)

    pbar = ttk.Progressbar(prog_win, length=360, mode="determinate", style="Khaki.Horizontal.TProgressbar")
    pbar.pack(pady=(0, 12))

    cancel_flag = {"cancelled": False}
    def on_cancel():
        cancel_flag["cancelled"] = True
        status_var.set("キャンセル処理中...（現在の章が終わり次第停止します）")
        btn_cancel.config(state="disabled")

    btn_cancel = tk.Button(
        prog_win, text="キャンセル", font=("Yu Gothic UI", 9), width=14,
        bg=KHAKI_BTN, fg=KHAKI_FG, activebackground=KHAKI_BTN_ACT, activeforeground=KHAKI_FG,
        relief="groove", command=on_cancel
    )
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
                            parsed = build_pages(raw_text, layout, show_footer=show_footer)
                            if cancel_flag["cancelled"]:
                                completed = False
                                break
                            render_single_pdf(br, item, raw_text, parsed, out_p / f"{item.stem}{label}.pdf", tmp, layout, dark, font, show_footer)
                finally:
                    br.close()

        prog_win.destroy()

        if not completed:
            show_khaki_msg(root, "中断", "変換をキャンセルしました。")
        else:
            done_msg = "全4種類の変換が完了しました。" if len(tasks) == 4 else "PDFの変換が完了しました。"
            show_khaki_msg(root, "完了", done_msg)
            if os.path.isdir(OUTPUT_DIR):
                os.startfile(OUTPUT_DIR)

    except PermissionError:
        prog_win.destroy()
        show_khaki_msg(root, "ファイル使用中", "出力先のPDFが他のソフトで開かれています。\nPDFを閉じてからもう一度実行してください。")
    except Exception as err:
        prog_win.destroy()
        show_khaki_msg(root, "エラー", f"変換エラーが発生しました:\n{err}")

if __name__ == "__main__":
    launch_gui_app()