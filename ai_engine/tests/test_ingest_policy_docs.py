from ai_engine.scripts.ingest_policy_docs import _chunk_text


def test_chunk_text_splits_on_paragraph_boundaries_under_size_limit():
    text = "Para one.\n\nPara two.\n\nPara three."
    chunks = _chunk_text(text, chunk_size=15)
    assert chunks == ["Para one.", "Para two.", "Para three."]


def test_chunk_text_merges_short_paragraphs_up_to_limit():
    text = "A.\n\nB.\n\nC."
    chunks = _chunk_text(text, chunk_size=100)
    assert chunks == ["A.\n\nB.\n\nC."]


def test_chunk_text_handles_empty_input():
    assert _chunk_text("") == []


def test_real_policy_docs_directory_produces_chunks():
    import glob
    import os

    from ai_engine.scripts.ingest_policy_docs import DATA_DIR

    md_files = glob.glob(os.path.join(DATA_DIR, "*.md"))
    assert len(md_files) >= 3

    total_chunks = 0
    for path in md_files:
        with open(path, encoding="utf-8") as f:
            total_chunks += len(_chunk_text(f.read()))
    assert total_chunks >= len(md_files)
