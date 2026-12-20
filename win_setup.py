import os
import subprocess
import sys
import tkinter as tk
from tkinter import messagebox

def main():
    # スクリプト自身のフォルダを作業基準にする
    os.chdir(os.path.dirname(os.path.abspath(__file__)))

    root = tk.Tk()
    root.withdraw()

    messagebox.showinfo(
        "準備開始",
        "初期設定を開始します。\n"
        "必要なデータのダウンロードに1〜3分ほどかかります。\n\n"
        "「OK」を押したあと、完了の案内が出るまでそのままお待ちください。"
    )

    try:
        # Windowsで黒い画面（コンソール）を一切出さないための設定
        creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

        # 1. playwright と pypdf のインストール
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "playwright", "pypdf"],
            check=True,
            creationflags=creationflags,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace"
        )

        # 2. Chromiumブラウザのインストール
        subprocess.run(
            [sys.executable, "-m", "playwright", "install", "chromium"],
            check=True,
            creationflags=creationflags,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace"
        )

        messagebox.showinfo(
            "準備完了",
            "すべての初期設定が完了しました！\n\n"
            "次は「Step2_convert.vbs」をダブルクリックしてください。"
        )

    except subprocess.CalledProcessError as e:
        err_detail = e.stderr.strip() if e.stderr else str(e)
        messagebox.showerror(
            "エラー",
            "初期設定の途中でエラーが発生しました。\n"
            "インターネットに接続されているか確認してください。\n\n"
            f"【エラー詳細】\n{err_detail[:400]}"
        )
    except Exception as e:
        messagebox.showerror(
            "エラー",
            f"予期しないエラーが発生しました。\n\n【エラー詳細】\n{e}"
        )

if __name__ == "__main__":
    main()