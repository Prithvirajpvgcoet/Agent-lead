import asyncio
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

from app.core.config import settings
from app.db.store import record_run, save_analysis, update_analysis
from app.schemas import Analysis, AnalysisError, BuyerProfile
from app.services.analysis import analyze


@dataclass
class RunChannel:
    history: list[dict] = field(default_factory=list)
    subscribers: list[asyncio.Queue] = field(default_factory=list)
    done: bool = False


class AnalysisRunner:
    """In-process background runner publishing SSE progress events per analysis."""

    def __init__(self) -> None:
        self._channels: dict[int, RunChannel] = {}
        self._tasks: dict[int, asyncio.Task] = {}

    def _publish(self, analysis_id: int, event: str, node: str, status: str, error_category: str | None = None) -> None:
        channel = self._channels.setdefault(analysis_id, RunChannel())
        payload = {
            "event": event,
            "analysis_id": analysis_id,
            "sequence": len(channel.history) + 1,
            "node": node,
            "status": status,
            "error_category": error_category,
        }
        channel.history.append(payload)
        if event == "analysis_completed":
            channel.done = True
        for queue in list(channel.subscribers):
            queue.put_nowait(payload)

    def start(self, lead_id: int, raw_text: str, name: str, source_type: str) -> Analysis:
        queued = Analysis(
            id=0,
            lead_id=lead_id,
            raw_text=raw_text,
            source_type=source_type,
            profile=BuyerProfile(),
            status="queued",
            model=settings.llm_model,
            provider="openrouter" if settings.openrouter_api_key else "deterministic-demo",
        )
        saved = save_analysis(lead_id, queued)
        self._channels[saved.id] = RunChannel()

        async def _execute() -> None:
            running = saved.model_copy(update={"status": "running"})
            update_analysis(saved.id, running)

            async def on_progress(event: str, node: str, status: str, error_category: str | None) -> None:
                self._publish(saved.id, event, node, status, error_category)

            try:
                result = await analyze(raw_text, name, source_type, settings.llm_model, on_progress=on_progress)
                persisted = update_analysis(saved.id, result.model_copy(update={"id": saved.id, "lead_id": lead_id}))
                final_status = persisted.status if persisted else result.status
                record_run(
                    analysis_id=saved.id,
                    node="analyze_async",
                    model=result.model,
                    status=final_status,
                    latency_ms=result.latency_ms,
                    prompt_tokens=result.total_tokens,
                    completion_tokens=0,
                    error=result.errors[0].message if result.errors else None,
                )
                self._publish(saved.id, "analysis_completed", "assemble_and_persist", final_status)
            except Exception:
                failed = running.model_copy(
                    update={
                        "status": "failed",
                        "errors": [
                            AnalysisError(
                                section="extraction",
                                category="provider_unavailable",
                                message="Unexpected error during background analysis.",
                                retryable=True,
                                attempts=1,
                            )
                        ],
                    }
                )
                update_analysis(saved.id, failed)
                self._publish(saved.id, "analysis_completed", "assemble_and_persist", "failed", "provider_unavailable")
            finally:
                self._tasks.pop(saved.id, None)

        self._tasks[saved.id] = asyncio.create_task(_execute())
        return saved

    async def stream(self, analysis_id: int, fallback_analysis: Analysis) -> AsyncIterator[str]:
        channel = self._channels.get(analysis_id)
        if channel is None:
            terminal = {
                "event": "analysis_completed",
                "analysis_id": analysis_id,
                "sequence": 1,
                "node": "assemble_and_persist",
                "status": fallback_analysis.status,
                "error_category": fallback_analysis.errors[0].category if fallback_analysis.errors else None,
            }
            yield f"data: {json.dumps(terminal)}\n\n"
            return

        queue: asyncio.Queue = asyncio.Queue()
        for item in list(channel.history):
            yield f"data: {json.dumps(item)}\n\n"
        if channel.done:
            return

        channel.subscribers.append(queue)
        try:
            while True:
                item = await queue.get()
                yield f"data: {json.dumps(item)}\n\n"
                if item.get("event") == "analysis_completed":
                    break
        finally:
            if queue in channel.subscribers:
                channel.subscribers.remove(queue)


runner = AnalysisRunner()
