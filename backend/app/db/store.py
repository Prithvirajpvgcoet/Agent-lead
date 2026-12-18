from pathlib import Path
from datetime import datetime, timezone
from sqlalchemy import create_engine, MetaData, Table, Column, Integer, String, Text, ForeignKey, select, text
from alembic import command
from alembic.config import Config
from app.core.config import settings
from app.schemas import Analysis, AnalysisError, EditRecord, Lead, RunRecord

metadata = MetaData()
leads = Table('leads', metadata, Column('id', Integer, primary_key=True), Column('name', String(200), nullable=False), Column('stage', String(30), nullable=False), Column('created_at', String(40), nullable=False))
analyses = Table('analyses', metadata, Column('id', Integer, primary_key=True), Column('lead_id', Integer, ForeignKey('leads.id'), nullable=False), Column('payload', Text, nullable=False), Column('model', String(200), nullable=False), Column('created_at', String(40), nullable=False))
edits = Table('edits', metadata, Column('id', Integer, primary_key=True), Column('analysis_id', Integer, ForeignKey('analyses.id'), nullable=False), Column('section', String(50), nullable=False), Column('before_json', Text, nullable=False), Column('after_json', Text, nullable=False), Column('created_at', String(40), nullable=False))
runs = Table('runs', metadata, Column('id', Integer, primary_key=True), Column('analysis_id', Integer, ForeignKey('analyses.id'), nullable=False), Column('node', String(80), nullable=False), Column('model', String(200), nullable=False), Column('status', String(30), nullable=False), Column('latency_ms', Integer, nullable=False), Column('prompt_tokens', Integer, nullable=False), Column('completion_tokens', Integer, nullable=False), Column('error', Text, nullable=True), Column('created_at', String(40), nullable=False))
if not settings.database_url:
    Path(settings.database_path).parent.mkdir(parents=True, exist_ok=True)
engine = create_engine(settings.database_url or f'sqlite:///{settings.database_path}', pool_pre_ping=True)

def init_db():
    cfg = Config()
    cfg.set_main_option('script_location', str(Path(__file__).resolve().parents[1] / 'migrations'))
    with engine.begin() as conn:
        cfg.attributes['connection'] = conn
        command.upgrade(cfg, 'head')

def check_db():
    with engine.connect() as conn:
        conn.execute(text('SELECT 1'))

def _view(conn, row):
    last = conn.execute(select(analyses).where(analyses.c.lead_id == row.id).order_by(analyses.c.id.desc()).limit(1)).first()
    a = Analysis.model_validate_json(last.payload) if last else None
    return Lead(id=row.id, name=row.name, stage=row.stage, created_at=str(row.created_at), score=a.score.score if a and a.score else None, tier=a.score.tier if a and a.score else None, top_town=a.matches[0].name if a and a.matches else None)

def create_lead(name):
    with engine.begin() as conn:
        ident = conn.execute(leads.insert().values(name=name, stage='new', created_at=datetime.now(timezone.utc).isoformat())).inserted_primary_key[0]
        return _view(conn, conn.execute(select(leads).where(leads.c.id == ident)).one())

def get_lead(lead_id):
    with engine.connect() as conn:
        row = conn.execute(select(leads).where(leads.c.id == lead_id)).first()
        return _view(conn, row) if row else None

def list_leads():
    with engine.connect() as conn:
        return [_view(conn, row) for row in conn.execute(select(leads).order_by(leads.c.id.desc())).all()]

def save_analysis(lead_id, analysis):
    with engine.begin() as conn:
        if conn.execute(select(leads.c.id).where(leads.c.id == lead_id)).first() is None:
            raise ValueError('Lead not found')
        ident = conn.execute(analyses.insert().values(lead_id=lead_id, payload='{}', model=analysis.model, created_at=datetime.now(timezone.utc).isoformat())).inserted_primary_key[0]
        result = analysis.model_copy(update={'id': ident, 'lead_id': lead_id})
        conn.execute(analyses.update().where(analyses.c.id == ident).values(payload=result.model_dump_json()))
        return result

def get_analysis(analysis_id):
    with engine.connect() as conn:
        row = conn.execute(select(analyses).where(analyses.c.id == analysis_id)).first()
        return Analysis.model_validate_json(row.payload).model_copy(update={'id': row.id, 'lead_id': row.lead_id}) if row else None


def list_lead_analyses(lead_id):
    with engine.connect() as conn:
        if conn.execute(select(leads.c.id).where(leads.c.id == lead_id)).first() is None:
            return None
        rows = conn.execute(
            select(analyses).where(analyses.c.lead_id == lead_id).order_by(analyses.c.id.desc())
        ).all()
        return [
            Analysis.model_validate_json(row.payload).model_copy(update={'id': row.id, 'lead_id': row.lead_id})
            for row in rows
        ]


def update_lead(lead_id, name=None, stage=None):
    values = {}
    if name is not None:
        values['name'] = name
    if stage is not None:
        values['stage'] = stage
    with engine.begin() as conn:
        row = conn.execute(select(leads).where(leads.c.id == lead_id)).first()
        if row is None:
            return None
        if values:
            conn.execute(leads.update().where(leads.c.id == lead_id).values(**values))
            row = conn.execute(select(leads).where(leads.c.id == lead_id)).one()
        return _view(conn, row)


def delete_lead(lead_id):
    with engine.begin() as conn:
        if conn.execute(select(leads.c.id).where(leads.c.id == lead_id)).first() is None:
            return False
        analysis_ids = [
            row[0] for row in conn.execute(select(analyses.c.id).where(analyses.c.lead_id == lead_id)).all()
        ]
        if analysis_ids:
            conn.execute(runs.delete().where(runs.c.analysis_id.in_(analysis_ids)))
            conn.execute(edits.delete().where(edits.c.analysis_id.in_(analysis_ids)))
        conn.execute(analyses.delete().where(analyses.c.lead_id == lead_id))
        conn.execute(leads.delete().where(leads.c.id == lead_id))
        return True


def record_edit(analysis_id: int, section: str, before_json: str, after_json: str) -> EditRecord:
    created_at = datetime.now(timezone.utc).isoformat()
    with engine.begin() as conn:
        ident = conn.execute(
            edits.insert().values(
                analysis_id=analysis_id,
                section=section,
                before_json=before_json,
                after_json=after_json,
                created_at=created_at,
            )
        ).inserted_primary_key[0]
        return EditRecord(
            id=ident,
            analysis_id=analysis_id,
            section=section,
            before_json=before_json,
            after_json=after_json,
            created_at=created_at,
        )


def list_analysis_edits(analysis_id: int) -> list[EditRecord] | None:
    with engine.connect() as conn:
        if conn.execute(select(analyses.c.id).where(analyses.c.id == analysis_id)).first() is None:
            return None
        rows = conn.execute(
            select(edits).where(edits.c.analysis_id == analysis_id).order_by(edits.c.id.desc())
        ).all()
        return [
            EditRecord(
                id=row.id,
                analysis_id=row.analysis_id,
                section=row.section,
                before_json=row.before_json,
                after_json=row.after_json,
                created_at=str(row.created_at),
            )
            for row in rows
        ]


def mark_interrupted_analyses_failed() -> int:
    """Mark any leftover queued/running analyses as failed after a server restart."""
    updated_count = 0
    with engine.begin() as conn:
        rows = conn.execute(select(analyses)).all()
        for row in rows:
            item = Analysis.model_validate_json(row.payload).model_copy(
                update={"id": row.id, "lead_id": row.lead_id}
            )
            if item.status in {"queued", "running"}:
                failed = item.model_copy(
                    update={
                        "status": "failed",
                        "errors": item.errors
                        + [
                            AnalysisError(
                                section="extraction",
                                category="provider_unavailable",
                                message="Analysis was interrupted by a server restart. Please retry.",
                                retryable=True,
                                attempts=1,
                            )
                        ],
                    }
                )
                conn.execute(
                    analyses.update().where(analyses.c.id == row.id).values(payload=failed.model_dump_json())
                )
                updated_count += 1
    return updated_count


def record_run(
    analysis_id: int,
    node: str,
    model: str,
    status: str,
    latency_ms: int = 0,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    error: str | None = None,
) -> RunRecord:
    created_at = datetime.now(timezone.utc).isoformat()
    with engine.begin() as conn:
        ident = conn.execute(
            runs.insert().values(
                analysis_id=analysis_id,
                node=node,
                model=model,
                status=status,
                latency_ms=latency_ms,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                error=error,
                created_at=created_at,
            )
        ).inserted_primary_key[0]
        return RunRecord(
            id=ident,
            analysis_id=analysis_id,
            node=node,
            model=model,
            status=status,
            latency_ms=latency_ms,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            error=error,
            created_at=created_at,
        )


def list_analysis_runs(analysis_id: int) -> list[RunRecord] | None:
    with engine.connect() as conn:
        if conn.execute(select(analyses.c.id).where(analyses.c.id == analysis_id)).first() is None:
            return None
        rows = conn.execute(
            select(runs).where(runs.c.analysis_id == analysis_id).order_by(runs.c.id.asc())
        ).all()
        return [
            RunRecord(
                id=row.id,
                analysis_id=row.analysis_id,
                node=row.node,
                model=row.model,
                status=row.status,
                latency_ms=row.latency_ms,
                prompt_tokens=row.prompt_tokens,
                completion_tokens=row.completion_tokens,
                error=row.error,
                created_at=str(row.created_at),
            )
            for row in rows
        ]


def update_analysis(analysis_id, analysis):
    with engine.begin() as conn:
        row = conn.execute(select(analyses).where(analyses.c.id == analysis_id)).first()
        if row is None:
            return None
        updated = analysis.model_copy(update={'id': row.id, 'lead_id': row.lead_id})
        conn.execute(
            analyses.update().where(analyses.c.id == analysis_id).values(payload=updated.model_dump_json())
        )
        return updated
