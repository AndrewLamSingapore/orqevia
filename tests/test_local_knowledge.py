"""Real FAISS persistence/extraction checks with deterministic embedding fixture.

Real cached HF embedding and Qwen generation have separate runtime receipts.
"""
import json
from pathlib import Path
import pytest
faiss=pytest.importorskip('faiss')
import numpy as np
from app.local_knowledge import KnowledgeEngine,sha

class Encoder:
    def encode(self,texts,**kwargs):
        # Deliberately separable directions for source-isolation regression.
        return np.asarray([[1.,0.] if 'alpha' in t.lower() else [0.,1.] for t in texts],dtype='float32')

@pytest.fixture
def engine(tmp_path):
    (tmp_path/'documents').mkdir();(tmp_path/'rag_index_v2').mkdir()
    raw=b'Alpha reference states the access token expires after ninety days.'
    (tmp_path/'documents'/'alpha.txt').write_bytes(raw)
    record={'source':'alpha.txt','page':None,'text':raw.decode(),'sha256':sha(raw)}
    (tmp_path/'rag_index_v2'/'chunks.json').write_text(json.dumps([record]))
    index=faiss.IndexFlatIP(2);index.add(np.asarray([[1.,0.]],dtype='float32'));faiss.write_index(index,str(tmp_path/'rag_index_v2'/'index.faiss'))
    return KnowledgeEngine(tmp_path,encoder=Encoder(),generator=lambda prompt:'The access token lasts ninety days [1].')

def test_preserved_index_retrieval_and_grounded_generation(engine):
    found=engine.retrieve('alpha access')
    assert found['results'][0]['source']=='alpha.txt' and found['results'][0]['similarity']==1
    generated=engine.answer('alpha access')
    assert generated['model_invoked'] and generated['citations_valid']
    assert generated['status']=='CITED_MODEL_INTERPRETATION'


def test_fresh_private_store_reads_empty_and_first_ingest_persists(tmp_path):
    fresh=KnowledgeEngine(tmp_path,encoder=Encoder())
    assert fresh.list_documents()=={'documents':[]}
    assert fresh.health()['index']['chunks']==0
    assert fresh.retrieve('alpha')['status']=='NO_EVIDENCE'
    assert fresh.reindex()['status']=='EMPTY'
    assert not list(tmp_path.iterdir()), 'Empty observations must not initialize persistent data'
    result=fresh.ingest('alpha.txt',b'Alpha is the sole first document in this isolated fixture.')
    assert result['status']=='INDEXED'
    reopened=KnowledgeEngine(tmp_path,encoder=Encoder())
    assert len(reopened.list_documents()['documents'])==1
    assert reopened.retrieve('alpha')['results'][0]['document_id']==result['document_id']


def test_partial_index_is_not_silently_replaced_with_empty_store(tmp_path):
    (tmp_path/'rag_index_v2').mkdir()
    (tmp_path/'rag_index_v2'/'chunks.json').write_text('[]')
    fresh=KnowledgeEngine(tmp_path,encoder=Encoder())
    with pytest.raises((RuntimeError,OSError)):
        fresh.list_documents()
    assert not (tmp_path/'rag_index_v2'/'CURRENT.json').exists()

def test_ingest_duplicate_restart_and_source_isolation(engine):
    result=engine.ingest('beta.txt',b'Beta reference records a completely different subject.')
    assert result['status']=='INDEXED'
    assert engine.ingest('renamed.txt',b'Beta reference records a completely different subject.')['duplicate_prevented']
    reopened=KnowledgeEngine(engine.root,encoder=Encoder())
    assert reopened.health()['index']['chunks']==2
    hits=reopened.retrieve('beta',document_ids=[result['document_id']])['results']
    assert hits and all(h['source']=='beta.txt' for h in hits)
    assert (engine.store/'index.faiss').is_file() and (engine.store/'CURRENT.json').is_file()

def test_document_update_excludes_superseded_version(engine):
    first=engine.ingest('beta.txt',b'Beta first version.')
    second=engine.ingest('beta.txt',b'Beta revised version.')
    assert second['version']==2
    assert engine.retrieve('beta',document_ids=[first['document_id']])['status']=='NO_EVIDENCE'
    assert engine.retrieve('beta',document_ids=[second['document_id']])['results'][0]['document_version']==2

def test_reindex_and_failed_pointer_commit_preserve_previous_generation(engine,monkeypatch):
    import app.local_knowledge as module
    engine.ingest('beta.txt',b'Beta retained evidence.')
    previous=(engine.store/'CURRENT.json').read_bytes()
    original=module.atomic_json
    def failed(path,value):
        if Path(path).name=='CURRENT.json':raise OSError('controlled pointer failure')
        return original(path,value)
    monkeypatch.setattr(module,'atomic_json',failed)
    with pytest.raises(OSError):engine.reindex()
    assert (engine.store/'CURRENT.json').read_bytes()==previous
    assert KnowledgeEngine(engine.root,encoder=Encoder()).health()['index']['chunks']==2

def test_invalid_documents_and_unknown_citations_fail_explicitly(engine):
    with pytest.raises(ValueError):engine.ingest('../escape.txt',b'bad')
    with pytest.raises(ValueError):engine.ingest('code.exe',b'bad')
    engine.generator=lambda prompt:'Unsupported claim [99]'
    assert engine.answer('alpha access')['citations_valid'] is False

def test_pdf_and_docx_extraction(engine,tmp_path):
    from pypdf import PdfWriter
    writer=PdfWriter();writer.add_blank_page(width=300,height=300)
    blank=tmp_path/'blank.pdf'
    with blank.open('wb') as f:writer.write(f)
    with pytest.raises(ValueError):engine.ingest('blank.pdf',blank.read_bytes())
    from pypdf.generic import DecodedStreamObject,DictionaryObject,NameObject
    font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
    page=writer.pages[0]
    page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):font})})
    stream=DecodedStreamObject();stream.set_data(b'BT /F1 12 Tf 20 200 Td (Beta PDF extraction fixture.) Tj ET')
    page[NameObject('/Contents')]=writer._add_object(stream)
    with blank.open('wb') as f:writer.write(f)
    assert engine.ingest('actual-text.pdf',blank.read_bytes())['status']=='INDEXED'
    from docx import Document
    doc=Document();doc.add_paragraph('Beta DOCX actual extraction fixture.');path=tmp_path/'sample.docx';doc.save(path)
    assert engine.ingest('sample.docx',path.read_bytes())['status']=='INDEXED'


def test_empty_document_observation_does_not_load_encoder(tmp_path, monkeypatch):
    empty = KnowledgeEngine(tmp_path)
    monkeypatch.setattr(empty, "_encoder", lambda: pytest.fail("empty index must not load encoder"))
    assert empty.health()["index"] == {
        "status": "READY", "chunks": 0, "documents": 0, "dimensions": None,
    }
    assert empty.health()["embedding_state"] == "CACHED_MODEL_REQUIRED_ON_FIRST_REQUEST"
    assert empty.list_documents() == {"documents": []}
    assert empty.retrieve("alpha")["status"] == "NO_EVIDENCE"
    assert empty.answer("alpha")["model_invoked"] is False
    assert empty.reindex()["status"] == "EMPTY"
    assert not list(tmp_path.iterdir())


def test_ineligible_document_selection_skips_embedding(engine, monkeypatch):
    monkeypatch.setattr(engine, "_embed", lambda _: pytest.fail("no eligible document"))
    assert engine.retrieve("alpha", document_ids=["0" * 64])["status"] == "NO_EVIDENCE"


def test_cpu_embedding_admission_precedes_encoder_load(tmp_path, monkeypatch):
    from app import compute_profile

    def held():
        raise PermissionError("fixture memory reserve")

    monkeypatch.setattr(compute_profile, "require_bounded_work_capacity", held)
    fresh = KnowledgeEngine(tmp_path)
    monkeypatch.setattr(fresh, "_encoder", lambda: pytest.fail("held inference must not load encoder"))
    with pytest.raises(PermissionError, match="fixture memory reserve"):
        fresh._embed(["fixture"])


@pytest.mark.parametrize("vectors", [[[0., 0.]], [[1., 0.], [0., 1.]], [[float("nan"), 1.]]])
def test_document_embedding_rejects_invalid_vector_batch(engine, monkeypatch, vectors):
    monkeypatch.setattr(engine.encoder, "encode", lambda *args, **kwargs: np.asarray(vectors))
    with pytest.raises(ValueError, match="Invalid embedding output"):
        engine._embed(["fixture"])


def test_document_generation_respects_measured_admission(engine, monkeypatch):
    from app import compute_profile, local_knowledge

    engine.generator = None
    calls = []

    def held(model, endpoint, **bounds):
        calls.append((model, endpoint, bounds))
        raise PermissionError("fixture generation held")

    monkeypatch.setattr(compute_profile, "require_compute_capacity", held)
    monkeypatch.setattr(local_knowledge.urllib.request, "build_opener", lambda *args: pytest.fail("held generation must not contact runtime"))
    with pytest.raises(PermissionError, match="fixture generation held"):
        engine.answer("alpha access")
    assert calls == [(local_knowledge.GENERATION_MODEL, local_knowledge.generation_base_url(),
                      {"context_tokens": 4096, "output_tokens": 512})]


def test_failed_first_ingest_does_not_poison_fresh_store(tmp_path):
    def reject(_):
        raise ValueError("synthetic parser failure")

    fresh = KnowledgeEngine(tmp_path, encoder=Encoder(), extractor=reject)
    with pytest.raises(ValueError, match="synthetic parser failure"):
        fresh.ingest("alpha.txt", b"Alpha fixture.")
    assert not (fresh.store / "CURRENT.json").exists()
    reopened = KnowledgeEngine(tmp_path, encoder=Encoder())
    assert reopened.list_documents() == {"documents": []}
    result = reopened.ingest("alpha.txt", b"Alpha fixture.")
    assert result["status"] == "INDEXED"
    assert reopened.retrieve("alpha")["results"][0]["document_id"] == result["document_id"]


def test_uncommitted_upload_mismatch_refuses_reuse_without_deleting(tmp_path):
    raw = b"Alpha fixture."
    uploads = tmp_path / "documents" / "uploads"
    uploads.mkdir(parents=True)
    target = uploads / (sha(raw) + ".txt")
    target.write_bytes(b"wrong content")
    fresh = KnowledgeEngine(tmp_path, encoder=Encoder())
    with pytest.raises(ValueError, match="Preserved upload integrity mismatch"):
        fresh.ingest("alpha.txt", raw)
    assert target.read_bytes() == b"wrong content"
    assert not (fresh.store / "CURRENT.json").exists()


def test_missing_pointer_with_generation_is_not_empty(tmp_path):
    fresh = KnowledgeEngine(tmp_path, encoder=Encoder())
    (fresh.store / "generations" / ("a" * 32)).mkdir(parents=True)
    with pytest.raises((RuntimeError, OSError)):
        fresh.list_documents()
    assert not (fresh.store / "CURRENT.json").exists()


def test_shared_document_validation_and_parser(tmp_path):
    from app.postgres_intelligence import PostgresKnowledgeEngine

    local = KnowledgeEngine(tmp_path)
    postgres = PostgresKnowledgeEngine(tmp_path, owner="a" * 64, database=object())
    for backend in (local, postgres):
        for filename, raw in [("../escape.txt", b"x"), ("", b"x"), ("a.exe", b"x"),
                              ("a.txt", b""), ("a" * 181 + ".txt", b"x")]:
            with pytest.raises(ValueError):
                backend.ingest(filename, raw)
        for args in [("",), ("x", 0), ("x", True), ("x", 3, ["wrong"])]:
            with pytest.raises(ValueError):
                backend.retrieve(*args)
    assert not list(tmp_path.iterdir())
    source = tmp_path / "shared.txt"
    source.write_text("Shared parser fixture.", encoding="utf-8")
    assert local._extract_pages(source) == postgres._extract_pages(source) == [["Shared parser fixture.", None]]
    source.write_text("", encoding="utf-8")
    for backend in (local, postgres):
        with pytest.raises(ValueError, match="Document extraction failed"):
            backend._extract_pages(source)


def test_unchanged_document_reopen_does_not_parse_or_embed_again(tmp_path, monkeypatch):
    raw = b"Alpha document retained locally."
    first = KnowledgeEngine(tmp_path, encoder=Encoder()).ingest("alpha.txt", raw)
    calls = []

    def reject_parser(_):
        pytest.fail("unchanged document must not be parsed again")

    reopened = KnowledgeEngine(tmp_path, encoder=Encoder(), extractor=reject_parser)
    original = reopened._embed

    def track(texts):
        calls.extend(texts)
        return original(texts)

    monkeypatch.setattr(reopened, "_embed", track)
    assert reopened.ingest("renamed.txt", raw)["status"] == "UNCHANGED"
    assert calls == []
    assert reopened.retrieve("alpha")["results"][0]["document_id"] == first["document_id"]
    assert calls == ["alpha"]


def test_exact_index_reuse_and_filtered_search_parity(tmp_path, monkeypatch):
    local = KnowledgeEngine(tmp_path, encoder=Encoder())
    first = local.ingest("alpha.txt", b"Alpha evidence.")
    second = local.ingest("beta.txt", b"Beta evidence.")
    third = local.ingest("gamma.txt", b"Alpha additional evidence.")
    index, records, documents = local._load()
    assert type(index) is faiss.IndexFlatIP
    baseline = faiss.IndexFlatIP(index.d)
    baseline.add(np.asarray([index.reconstruct(i) for i in range(index.ntotal)], dtype="float32"))
    scores, indices = baseline.search(np.asarray([[1., 0.]], dtype="float32"), 3)
    expected = [(records[int(i)]["document_id"], float(score))
                for score, i in zip(scores[0], indices[0]) if i >= 0 and score >= 0.20]
    with monkeypatch.context() as patch:
        patch.setattr(faiss.IndexFlatIP, "add", lambda *_: pytest.fail("all-eligible search must not rebuild the index"))
        result = local.retrieve("alpha")
        assert [(row["document_id"], row["similarity"]) for row in result["results"]] == expected

    # A preserved index with another metric still follows the original exact
    # inner-product reconstruction path, rather than changing retrieval scores.
    other = faiss.IndexFlatL2(index.d)
    other.add(np.asarray([index.reconstruct(i) for i in range(index.ntotal)], dtype="float32"))
    with monkeypatch.context() as patch:
        patch.setattr(local, "_load", lambda: (other, records, documents))
        result = local.retrieve("alpha")
        assert [(row["document_id"], row["similarity"]) for row in result["results"]] == expected

    selected = local.retrieve("alpha", document_ids=[first["document_id"]])
    assert [r["document_id"] for r in selected["results"]] == [first["document_id"]]
    latest = local.ingest("alpha.txt", b"Alpha revised evidence.")
    result = local.retrieve("alpha")
    assert {r["document_id"] for r in result["results"]} == {latest["document_id"], third["document_id"]}
    assert local.retrieve("alpha", document_ids=[first["document_id"], second["document_id"]])["status"] == "NO_EVIDENCE"


def test_document_binding_legacy_aliases_and_misattribution():
    from copy import deepcopy
    from app.local_knowledge import validate_document_bindings

    raw = b'Alpha fixture.'
    revised = b'Alpha revised.'
    digest = sha(raw)
    latest = sha(revised)
    docs = [
        dict(document_id=digest, source='alpha.txt', version=1, sha256=digest),
        # The preserved V2 index may have identical bytes under two sources.
        dict(document_id=digest, source='legacy-copy.txt', version=1, sha256=digest),
        dict(document_id=latest, source='alpha.txt', version=2, sha256=latest),
    ]
    records = [
        dict(document_id=digest, source='alpha.txt', document_version=1, text=raw.decode(), sha256=digest),
        dict(document_id=digest, source='legacy-copy.txt', document_version=1, text=raw.decode(), sha256=digest),
        dict(document_id=latest, source='alpha.txt', document_version=2, text=revised.decode(), sha256=latest),
    ]
    validate_document_bindings(docs, records)
    for key, value in [('source', 'legacy-copy.txt'), ('document_version', 1),
                       ('document_id', digest), ('sha256', '0' * 64),
                       ('document_version', True), ('text', []), ('document_id', [])]:
        corrupt = deepcopy(records)
        corrupt[2][key] = value
        with pytest.raises(ValueError, match='Chunk provenance/integrity binding failed'):
            validate_document_bindings(docs, corrupt)
    for key, value in [('sha256', '0' * 64), ('version', True),
                       ('version', 0), ('source', ''), ('document_id', [])]:
        corrupt = deepcopy(docs)
        corrupt[2][key] = value
        with pytest.raises(ValueError, match='Document revision provenance/integrity binding failed'):
            validate_document_bindings(corrupt, records)
    with pytest.raises(ValueError, match='Document revision provenance/integrity binding failed'):
        validate_document_bindings(docs + [docs[-1]], records)


def test_load_refuses_misattributed_current_chunk_without_rewrite(tmp_path):
    local = KnowledgeEngine(tmp_path, encoder=Encoder())
    original = local.ingest('alpha.txt', b'Alpha original.')
    latest = local.ingest('alpha.txt', b'Alpha revised.')
    # This batch intentionally preserves the existing on-disk ID format.
    assert original['document_id'] == sha(b'Alpha original.')
    assert latest['document_id'] == sha(b'Alpha revised.')
    index_path, chunks_path, docs_path = local._files()
    records = json.loads(chunks_path.read_text())
    current = next(row for row in records if row['document_id'] == latest['document_id'])
    # The older ID is known and the passage hash is correct; the source and
    # version binding still fails. No observed failure may rewrite evidence.
    current['document_id'] = original['document_id']
    chunks_path.write_text(json.dumps(records))
    paths = [local.store / 'CURRENT.json', chunks_path, docs_path, index_path]
    preserved = {path: path.read_bytes() for path in paths}
    reopened = KnowledgeEngine(tmp_path, encoder=Encoder())
    assert reopened.health()['index']['status'] == 'UNAVAILABLE'
    with pytest.raises(ValueError, match='Chunk provenance/integrity binding failed'):
        reopened.retrieve('alpha')
    with pytest.raises(ValueError, match='Chunk provenance/integrity binding failed'):
        reopened.ingest('alpha.txt', b'Alpha repair must not overwrite prior evidence.')
    assert {path: path.read_bytes() for path in paths} == preserved
