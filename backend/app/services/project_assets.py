from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool

from app.db import database
from app.services.background_removal import prepare_doll_image
from app.storage.local import local_storage


def save_project_asset(project_id: str, asset_type: str, content: bytes, mime_type: str,
                       metadata: dict, *, generation_task_id: str | None = None):
    if generation_task_id:
        existing = database.get_task_asset(generation_task_id, asset_type)
        if existing:
            return existing
    with local_storage.exclusive_lock():
        storage_key = local_storage.save(project_id, asset_type, content, mime_type)
        try:
            asset = database.add_asset(
                project_id, asset_type, storage_key, mime_type, len(content), metadata,
                generation_task_id=generation_task_id,
            )
        except Exception:
            local_storage.delete(storage_key)
            raise
        if asset['storage_key'] != storage_key:
            local_storage.delete(storage_key)
        return asset


async def remove_project_background(project_id: str, generated_asset: dict, image_bytes: bytes,
                                    *, generation_task_id: str | None = None):
    if generation_task_id:
        existing = database.get_task_asset(generation_task_id, 'transparent_doll')
        if existing:
            return existing, None, None
    background_task = database.create_task(
        project_id,
        'background_removal',
        input_asset_id=generated_asset['id'],
        provider='rembg:isnet-general-use',
        idempotency_key=f'background:{generation_task_id}' if generation_task_id else None,
    )
    try:
        prepared = await run_in_threadpool(prepare_doll_image, image_bytes)
        output_asset = save_project_asset(
            project_id, 'transparent_doll', prepared.png_bytes, 'image/png',
            {'width': prepared.width, 'height': prepared.height},
            generation_task_id=generation_task_id,
        )
        database.finish_task(background_task['id'], status='succeeded', output_asset_id=output_asset['id'])
    except Exception as error:
        safe_message = error.detail if isinstance(error, HTTPException) else type(error).__name__
        database.finish_task(background_task['id'], status='failed', error_message=str(safe_message)[:1000])
        raise HTTPException(status_code=502, detail='Не удалось удалить фон. Исходное изображение сохранено в проекте.') from error
    return output_asset, background_task, prepared