import asyncio
import json
import os
import socket
import uuid
from pathlib import Path

from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool

from app.db import database
from app.services.ai.photopanda import generate_doll_illustration
from app.services.background_removal import initialize_background_removal
from app.services.project_assets import remove_project_background, save_project_asset
from app.storage.local import local_storage

LEASE_SECONDS = int(os.getenv('GENERATION_LEASE_SECONDS', '300'))
HEARTBEAT_SECONDS = max(1, min(30, LEASE_SECONDS // 3))
MAX_ATTEMPTS = int(os.getenv('GENERATION_MAX_ATTEMPTS', '3'))


async def _heartbeat(task_id: str, worker_id: str) -> None:
    while True:
        await asyncio.sleep(HEARTBEAT_SECONDS)
        if not database.heartbeat_task(task_id, worker_id, lease_seconds=LEASE_SECONDS):
            return


async def _process_generation(task: dict, worker_id: str) -> None:
    task_id = task['id']
    project_id = task['project_id']
    parameters = json.loads(task['parameters_json'])
    project = database.project_snapshot(project_id)
    source_asset = database.get_asset(project_id, task['input_asset_id'])
    if source_asset is None or source_asset['asset_type'] != 'original_photo':
        raise HTTPException(status_code=404, detail='Исходное фото проекта не найдено.')
    source_bytes = local_storage.read(source_asset['storage_key'])
    source_name = Path(source_asset['storage_key']).name
    style = parameters.get('style')
    if style != project['style']:
        raise HTTPException(status_code=409, detail='Стиль задачи больше не совпадает со стилем проекта.')

    await run_in_threadpool(initialize_background_removal)
    generated_asset = database.get_task_asset(task_id, 'generated_doll')
    if generated_asset is None:
        result = await generate_doll_illustration(
            source_name, style, source_image=(source_bytes, source_name),
        )
        metrics = {
            'model_id': result.model_id,
            'resolution': result.resolution,
            'attempts': result.attempts,
            'started_at': result.started_at,
            'ended_at': result.ended_at,
            'duration_ms': result.duration_ms,
        }
        generated_asset = save_project_asset(
            project_id, 'generated_doll', result.image_bytes, result.content_type,
            {'model_id': result.model_id, 'resolution': result.resolution, **metrics},
            generation_task_id=task_id,
        )
        generated_bytes = result.image_bytes
    else:
        metrics = json.loads(generated_asset['metadata_json'])
        generated_bytes = local_storage.read(generated_asset['storage_key'])

    output_asset = database.get_task_asset(task_id, 'transparent_doll')
    if output_asset is None:
        output_asset, _, prepared = await remove_project_background(
            project_id, generated_asset, generated_bytes, generation_task_id=task_id,
        )
        metrics.update({'width': prepared.width, 'height': prepared.height})
    else:
        metrics.update(json.loads(output_asset['metadata_json']))
        for related_task in project['tasks']:
            if (related_task['task_type'] == 'background_removal'
                    and related_task['input_asset_id'] == generated_asset['id']
                    and related_task['status'] in {'queued', 'running'}):
                database.finish_task(
                    related_task['id'], status='succeeded', output_asset_id=output_asset['id'],
                )

    database.finish_task(
        task_id, status='succeeded', output_asset_id=generated_asset['id'],
        result={**metrics, 'generated_asset_id': generated_asset['id']}, worker_id=worker_id,
    )


async def _run_claimed(task: dict, worker_id: str, max_attempts: int) -> None:
    heartbeat = asyncio.create_task(_heartbeat(task['id'], worker_id))
    try:
        await _process_generation(task, worker_id)
    except Exception as error:
        message = error.detail if isinstance(error, HTTPException) else type(error).__name__
        retryable = isinstance(error, HTTPException) and error.status_code in {429, 500, 502, 503, 504}
        if retryable and task['attempts'] < max_attempts:
            delay = min(5 * (2 ** (task['attempts'] - 1)), 60)
            database.retry_task(task['id'], worker_id, error_message=str(message), delay_seconds=delay)
        else:
            database.finish_task(
                task['id'], status='failed', error_message=str(message)[:1000], worker_id=worker_id,
            )
    finally:
        heartbeat.cancel()
        try:
            await heartbeat
        except asyncio.CancelledError:
            pass


async def run_worker(*, poll_interval: float = 1.0, concurrency: int = 1,
                     stop_event: asyncio.Event | None = None) -> None:
    worker_id = f'{socket.gethostname()}:{os.getpid()}:{uuid.uuid4()}'
    active: set[asyncio.Task] = set()
    while stop_event is None or not stop_event.is_set():
        while len(active) < max(1, concurrency):
            task = database.claim_next_task(
                worker_id, lease_seconds=LEASE_SECONDS, max_attempts=MAX_ATTEMPTS, concurrency=concurrency,
            )
            if task is None:
                break
            active.add(asyncio.create_task(_run_claimed(task, worker_id, MAX_ATTEMPTS)))
        if active:
            done, active = await asyncio.wait(active, timeout=poll_interval, return_when=asyncio.FIRST_COMPLETED)
            for completed in done:
                completed.result()
        elif stop_event is None:
            await asyncio.sleep(poll_interval)
        else:
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=poll_interval)
            except asyncio.TimeoutError:
                pass
    if active:
        await asyncio.gather(*active)


def configured_concurrency() -> int:
    return max(1, int(os.getenv('GENERATION_WORKER_CONCURRENCY', '1')))