"""Load PDF reports into a Chroma collection for the Knowledge Research Crew demo.

What this module takes care of, so the notebook can stay focused on agents:

* Cosine distance. Chroma fixes a collection's distance function when the collection
  is created (the default is squared L2). We always create it with cosine and refuse to
  open a collection that was built with anything else.
* Clean chunks. Running headers/footers (e.g. "DEFENSE INTELLIGENCE AGENCY | 7") are
  stripped before splitting, so they don't pollute every chunk.
* Citable pages. `page` metadata is the page number *printed* on the page, not the
  0-based PDF index, so citations point where a reader would look.
* Idempotent ingestion. A PDF that is already in the collection is skipped, so
  re-running the notebook doesn't pay for embeddings again.
"""

import hashlib
import re
from pathlib import Path

import chromadb
from langchain_chroma import Chroma
from langchain_community.document_loaders import PyMuPDFLoader
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

DISTANCE_SPACE = "cosine"

# Lines that are only a page marker, e.g. "[ 12 ]" or "iv |" or "12 |".
PAGE_MARKER_PATTERNS = (r"^\[\s*\d+\s*\]$", r"^[ivxlc\d]+\s*\|$")


def open_vector_store(persist_dir: str, collection_name: str, embeddings: Embeddings) -> Chroma:
    """Open (or create) a Chroma collection that uses cosine distance."""
    store = Chroma(
        collection_name=collection_name,
        embedding_function=embeddings,
        persist_directory=persist_dir,
        collection_metadata={"hnsw:space": DISTANCE_SPACE},  # only honored at creation time
    )
    space = _distance_space(persist_dir, collection_name)
    if space != DISTANCE_SPACE:
        raise ValueError(
            f"Collection '{collection_name}' in '{persist_dir}' uses '{space}' distance, not "
            f"'{DISTANCE_SPACE}'. Chroma cannot change this after creation: delete the folder "
            f"or choose a new collection name, then ingest again."
        )
    return store


def ingest_pdf(
    store: Chroma,
    pdf_path: str,
    title: str | None = None,
    page_offset: int = 1,
    unwanted_pages: tuple[int, ...] = (),
    strip_patterns: tuple[str, ...] = (),
    chunk_size: int = 2000,
    chunk_overlap: int = 250,
) -> int:
    """Split one PDF into chunks and add them to the store. Returns the number of chunks added.

    Args:
        title: display name used in citations (PDF metadata titles are often empty).
        page_offset: printed page number minus 0-based PDF index (1 if the PDF is numbered
            from its first page; negative if front matter is unnumbered or uses roman numerals).
        unwanted_pages: 0-based PDF indices to skip (covers, contents, back pages).
        strip_patterns: regexes for whole lines to drop, e.g. running headers.
    """
    path = Path(pdf_path)
    if not path.exists():
        print(f"!!! {path.name} not found, skipped.")
        return 0
        
    if store.get(where={"source": path.name}, limit=1)["ids"]:
        print(f">>> {path.name} is already in the collection, skipped.")
        return 0

    chunks = load_pdf_chunks(
        pdf_path, title, page_offset, unwanted_pages, strip_patterns, chunk_size, chunk_overlap
    )
    unique = {_chunk_id(chunk): chunk for chunk in chunks}  # duplicate ids would make Chroma fail
    store.add_documents(list(unique.values()), ids=list(unique))
    print(f">>> {path.name}: {len(unique)} chunks added.")
    
    return len(unique)


def load_pdf_chunks(
    pdf_path: str,
    title: str | None = None,
    page_offset: int = 1,
    unwanted_pages: tuple[int, ...] = (),
    strip_patterns: tuple[str, ...] = (),
    chunk_size: int = 2000,
    chunk_overlap: int = 250,
) -> list[Document]:
    """Load a PDF page by page, clean each page, and split it into chunks."""
    path = Path(pdf_path)
    patterns = [re.compile(p) for p in (*PAGE_MARKER_PATTERNS, *strip_patterns)]

    pages = []
    for index, page in enumerate(PyMuPDFLoader(str(path)).load()):
        if index in unwanted_pages:
            continue
        lines = [
            line for line in page.page_content.splitlines()
            if not any(p.match(line.strip()) for p in patterns)
        ]
        pages.append(Document(
            page_content="\n".join(lines),
            metadata={
                "source": path.name,
                "title": title or path.stem,
                "page": index + page_offset,  # the number printed on the page
            },
        ))

    splitter = RecursiveCharacterTextSplitter(chunk_size=chunk_size, chunk_overlap=chunk_overlap)
    
    return [chunk for chunk in splitter.split_documents(pages) if chunk.page_content.strip()]


def load_pdf_chromadb(
    pdf_path: str,
    chroma_persist_dir: str,
    chroma_collection_name: str,
    embeddings: Embeddings,
    unwanted_pages: tuple[int, ...] | None = None,
    chunk_size: int = 2000,
) -> int:
    """Backward-compatible entry point used by the original (v1) notebook.

    Returns the number of chunks added by this call (0 if the PDF was already ingested).
    """
    store = open_vector_store(chroma_persist_dir, chroma_collection_name, embeddings)
    return ingest_pdf(store, pdf_path, unwanted_pages=tuple(unwanted_pages or ()), chunk_size=chunk_size)


def _chunk_id(chunk: Document) -> str:
    # Source and page are part of the key, so identical text in two places stays two chunks.
    key = f"{chunk.metadata['source']}|{chunk.metadata['page']}|{chunk.page_content}"
    return hashlib.md5(key.encode()).hexdigest()[:16]


def _distance_space(persist_dir: str, collection_name: str) -> str:
    collection = chromadb.PersistentClient(path=persist_dir).get_collection(collection_name)
    hnsw = (collection.configuration_json or {}).get("hnsw") or {}
    return hnsw.get("space") or (collection.metadata or {}).get("hnsw:space") or "l2"
