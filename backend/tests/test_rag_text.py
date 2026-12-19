import pytest

from app.rag.text import clean_text, sha256_text, split_chunks


def test_clean_text_collapses_whitespace_and_blank_lines() -> None:
    assert clean_text("  第一行  \r\n\r\n\t第二行\u3000结束  ") == "第一行\n第二行 结束"


def test_split_chunks_keeps_size_limit_and_overlap() -> None:
    text = "啊" * 1000
    chunks = split_chunks(text, chunk_size=400, overlap=80)

    assert len(chunks) == 3
    assert all(0 < len(chunk) <= 400 for chunk in chunks)
    # 第二块从 320 开始，包含与第一块末尾重叠的 80 个字符。
    assert chunks[1][:80] == chunks[0][-80:]


def test_split_chunks_prefers_sentence_boundary() -> None:
    text = "第一句话内容比较长。" * 80
    chunks = split_chunks(text, chunk_size=100, overlap=20)

    assert len(chunks) > 1
    assert all(len(chunk) <= 100 for chunk in chunks)
    assert chunks[0].endswith("。")


def test_split_chunks_validates_parameters() -> None:
    with pytest.raises(ValueError):
        split_chunks("x", chunk_size=0, overlap=0)
    with pytest.raises(ValueError):
        split_chunks("x", chunk_size=100, overlap=100)


def test_sha256_text_ignores_outer_whitespace() -> None:
    assert sha256_text(" 内容 ") == sha256_text("内容")
