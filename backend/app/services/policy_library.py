"""Publication catalog for admin-uploaded synthetic wording, separate from rule manifests."""
import hashlib
import io
import re
import sqlite3
from contextlib import closing

from ..schemas.api import IndexProgress, PolicyClauseSummary, PolicySummary
from .document_processor import MAX_BYTES, extract_document
from .policy_indexer import index_records


POLICY_PDF_MAX_BYTES = 32 * 1024**2


class VersionConflict(ValueError):
    pass


def published_policies(path):
    if not path.exists():
        return []
    with closing(sqlite3.connect(path)) as db:
        _initialize(db)
        rows = db.execute("SELECT summary FROM versions WHERE published = 1 ORDER BY id, version")
        return [PolicySummary.model_validate_json(row[0]) for row in rows]


def _initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS versions
        (id TEXT, version TEXT, digest TEXT NOT NULL, summary TEXT NOT NULL,
         indexed INTEGER NOT NULL DEFAULT 0, total INTEGER NOT NULL,
         published INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (id, version))""")


def index_progress(path, policy_id, version):
    if path.exists():
        with closing(sqlite3.connect(path)) as db:
            _initialize(db)
            row = db.execute("SELECT indexed,total FROM versions WHERE id=? AND version=?",
                             (policy_id, version)).fetchone()
            if row:
                return IndexProgress(indexed=row[0], total=row[1])
    return IndexProgress(indexed=0, total=0)


def _passages(paragraph, limit=4000):
    remaining = paragraph.strip()
    while len(remaining) > limit:
        # Prefer a complete word, but allow unbroken tokens in extracted PDFs.
        boundary = max((m.start() for m in re.finditer(r"\s+", remaining[:limit + 1])), default=limit)
        yield remaining[:boundary]
        remaining = remaining[boundary:].lstrip()
    if remaining:
        yield remaining


def prepare_policy(file, policy_id, version, name, start, end):
    pages = extract_document(io.BytesIO(file.data), file.filename, file.mime_type,
                             max_bytes=POLICY_PDF_MAX_BYTES if file.mime_type == "application/pdf" else MAX_BYTES)
    clauses = []
    identifiers = set()
    for page in pages:
        if page.uncertain or not page.text.strip():
            raise ValueError("Every policy page must have selectable text.")
        for paragraph in re.split(r"\n\s*\n", page.text.replace("\r\n", "\n")):
            identifier = re.match(r"^\[([\w.-]{1,64})\]\s+", paragraph)
            clause_id = identifier[1] if identifier else f"P{page.page}-C{len(clauses)+1}"
            if clause_id in identifiers:
                raise ValueError("Each clause ID must be unique within a policy version.")
            identifiers.add(clause_id)
            for part, passage in enumerate(_passages(paragraph), start=1):
                # The separator cannot occur in an explicitly supplied clause ID.
                passage_id = clause_id if part == 1 else f"{clause_id}~{part}"
                clauses.append(PolicyClauseSummary(clause_id=passage_id, page=page.page, text=passage))
                if len(clauses) > 100:
                    raise ValueError("This policy exceeds the limit of 100 indexed passages per version.")
    return PolicySummary(policy_id=policy_id, policy_version=version, title=name,
                         source_type="synthetic_policy", status="Searchable only",
                         effective_from=start, effective_through=end, clauses=clauses)


def publish_policy(policy, settings, client, embeddings):
    summary = policy.model_dump_json()
    digest = hashlib.sha256(summary.encode()).hexdigest()
    identity = (policy.policy_id, policy.policy_version)
    with closing(sqlite3.connect(settings.policy_catalog_path)) as db:
        with db:
            _initialize(db)
            db.execute("INSERT OR IGNORE INTO versions(id,version,digest,summary,total) VALUES (?,?,?,?,?)",
                       (*identity, digest, summary, len(policy.clauses)))
            existing, ready = db.execute("SELECT digest,published FROM versions WHERE id=? AND version=?",
                                         identity).fetchone()
        if existing != digest:
            raise VersionConflict("This version already has different wording or metadata. Use a new version.")
        if ready:
            return
        records = [dict(**c.model_dump(), record_id=c.clause_id, policy_id=policy.policy_id,
                        policy_version=policy.policy_version, source_type=policy.source_type,
                        source_file=policy.title, binding=False) for c in policy.clauses]
        completed = 0

        def on_batch(count):
            nonlocal completed
            completed += count
            with db:
                db.execute("UPDATE versions SET indexed=max(indexed,?) WHERE id=? AND version=?",
                           (completed, *identity))

        index_records(client, settings.qdrant_collection + "_uploads", records,
                      embeddings.embed, settings.embedding_dimensions, on_batch)
        with db:
            db.execute("UPDATE versions SET published=1 WHERE id=? AND version=?", identity)
