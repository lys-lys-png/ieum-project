"""PDF worker only. Make a new text-only file, without original PDF objects."""
import re
import textwrap

import pymupdf

from gateway.dlp import PDF_LIMIT, normalized, reject_credentials, sensitive

# Keep the chat detector unchanged. The PDF path also accepts common KR phone formats.
PHONE = re.compile(
    r"(?<!\d)(?:(?:0|\+82[ .-]?)(?:1[016789]|2|[3-6][1-5]|70))"
    r"[ .-]?\d{3,4}[ .-]?\d{4}(?!\d)"
)
EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.\w+")
RESIDENT = re.compile(r"\d{6}[- ]?\d{7}")


def filter_page(text):
    reject_credentials(text)
    plain = normalized(text).strip()
    # Check higher severity markers before substitutions, even inside an address.
    restricted = not plain or "\ufffd" in plain or "기밀" in plain or bool(RESIDENT.search(plain))
    clean, emails = EMAIL.subn("[EMAIL]", plain)
    clean, phones = PHONE.subn("[PHONE]", clean)
    # If an address or phone appears split across lines, do not downgrade it.
    joined = re.sub(r"\s*\n\s*", "", clean)
    if (PHONE.search(joined) or EMAIL.search(joined) or RESIDENT.search(joined)
            or sensitive(joined) or (not emails and not phones and sensitive(text)) or sensitive(clean)):
        restricted = True
    return clean, phones, emails, restricted


def rebuild(pages):
    """Never copy images, metadata, links, fonts, hidden layers or old revisions."""
    with pymupdf.open() as out:
        for text in pages:
            if text is None:  # Preserve the page number of every subsequent source.
                out.new_page(width=595, height=842)
                continue
            if not text.strip() or "\ufffd" in text:
                raise ValueError("unreadable page")
            lines = []
            for line in text.splitlines():
                lines.extend(textwrap.wrap(line, 55, break_on_hyphens=False) or [""])
            # Keep source page numbers and refuse overflow rather than dropping content.
            if len(lines) > 64:
                raise ValueError("page too dense")
            page = out.new_page(width=595, height=842)
            page.insert_text((30, 44), "\n".join(lines), fontname="korea", fontsize=9,
                             lineheight=1.32)
        data = out.tobytes(garbage=4, deflate=True, no_new_id=True)
    if len(data) > PDF_LIMIT:
        raise ValueError("output too large")
    with pymupdf.open(stream=data, filetype="pdf") as check:
        for page, expected in zip(check, pages, strict=True):
            actual = page.get_text()
            if expected is None:
                if actual or page.get_contents():
                    raise ValueError("blank page changed")
                continue
            if "".join(actual.split()) != "".join(expected.split()):
                raise ValueError("text changed")
            _, phones, emails, restricted = filter_page(actual)
            if restricted or phones or emails:
                raise ValueError("residual data")
    return data
