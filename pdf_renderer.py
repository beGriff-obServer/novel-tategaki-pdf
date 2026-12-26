import html
from pathlib import Path
import re
from pypdf import PdfReader, PdfWriter
from pdf_typesetter import (
    build_html,
    build_pages,
    load_text_safely,
    strip_ruby_for_bookmark,
)

def render_html_to_pdf(browser, html_str: str, pdf_path: Path, tmp_html_path: Path, layout: dict):
    margin = {
        "top": "0mm",
        "bottom": "0mm",
        "left": "0mm",
        "right": "0mm",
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
            display_header_footer=False,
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

    render_html_to_pdf(browser, build_html(pages_html, layout, is_dark, font_key), t_pdf, t_html, layout)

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
    body_page_num = 1

    if use_cover and book_title.strip():
        cover_html = build_html(f'<div class="cover-page">{html.escape(book_title.strip())}</div>', layout, is_dark, font_key)
        c_html = Path(tmp_dir) / "cover_temp.html"
        c_pdf = Path(tmp_dir) / "cover_temp.pdf"
        render_html_to_pdf(browser, cover_html, c_pdf, c_html, layout)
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
        pages_html, bookmarks = build_pages(raw_text, layout, start_page_num=body_page_num, show_footer=show_footer)
        t_html = Path(tmp_dir) / f"part_{idx:04d}.html"
        t_pdf = Path(tmp_dir) / f"part_{idx:04d}.pdf"

        render_html_to_pdf(
            browser,
            build_html(pages_html, layout, is_dark, font_key),
            t_pdf,
            t_html,
            layout,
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

        added_pages = len(reader.pages)
        current_page_count += added_pages
        body_page_num += added_pages

    if cancel_flag["cancelled"]:
        return False

    write_bookmarks(writer, all_bookmarks, current_page_count)
    with open(output_path, "wb") as f:
        writer.write(f)
    return True