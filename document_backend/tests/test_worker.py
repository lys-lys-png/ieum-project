from unittest.mock import Mock
from uuid import uuid4

import pymupdf
import pytest

from worker.chunker import chunk_pdf
from worker.parser import PDFError, parse_pdf


def pdf(*texts, encrypted=False):
    with pymupdf.open() as doc:
        for text in texts:
            page = doc.new_page()
            if text is None:
                pixel = pymupdf.Pixmap(pymupdf.csRGB, (0, 0, 10, 10), False)
                pixel.clear_with(120)
                page.insert_image(page.rect, pixmap=pixel)
            elif text:
                page.insert_text((40, 60), text, fontname="korea")
        if encrypted:
            return doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256,
                               user_pw="test", owner_pw="owner")
        return doc.tobytes()


def test_sources():
    doc = uuid4()
    chunks = chunk_pdf(pdf("가나다라마바사아", "", "연차규정"), document_id=doc,
                       version=2, department="HR", classification="GENERAL", size=5, overlap=2)
    assert [(c.page, c.chunk_index, c.content) for c in chunks] == [
        (1, 0, "가나다라마"), (1, 1, "라마바사아"), (3, 2, "연차규정")]
    assert all(c.department == "HR" and c.classification == "GENERAL" for c in chunks)
    assert chunks[-1].as_source() == dict(doc_id=str(doc), version=2, page=3,
                                         chunk_id=f"{doc}:v2:2", content="연차규정")


@pytest.mark.parametrize("data,code", [
    (pdf("", ""), "EMPTY_PDF"),
    (pdf(None), "OCR_REQUIRED"),
    (pdf("본문", None), "OCR_REQUIRED"),
    (pdf("기밀", encrypted=True), "ENCRYPTED_PDF"),
    (b"%PDF-1.7\ninvalid\n%%EOF", "DAMAGED_PDF"),
    (pdf("본문")[:-20], "DAMAGED_PDF"),
])
def test_reject(data, code):
    with pytest.raises(PDFError, match=code):
        parse_pdf(data)


@pytest.mark.parametrize("size,overlap", [(0, 0), (2, 2), (2, -1), (2, 3)])
def test_window(size, overlap):
    with pytest.raises(ValueError, match="INVALID_CHUNK_WINDOW"):
        chunk_pdf(b"", document_id=uuid4(), version=1, department="HR",
                  classification="GENERAL", size=size, overlap=overlap)


@pytest.mark.parametrize("level", ["GENERAL", "CONFIDENTIAL", "UNCLASSIFIED"])
def test_local_only(monkeypatch, level):
    connect = Mock(side_effect=AssertionError("unexpected network call"))
    monkeypatch.setattr("socket.socket.connect", connect)
    chunks = chunk_pdf(pdf("문서"), document_id=uuid4(), version=1,
                       department="HR", classification=level)
    assert chunks[0].classification == level
    connect.assert_not_called()
