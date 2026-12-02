from enum import Enum

from fastapi import APIRouter, File, Form, Header, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse

from app.db import database
from app.api.projects import _authorized_project
from app.services.ai.photopanda import generate_doll_illustration
from app.services.background_removal import BackgroundRemovalError, initialize_background_removal, prepare_doll_image
from app.services.image_service import save_generated_image, save_uploaded_image
from app.services.project_assets import remove_project_background
from app.storage.local import local_storage

router = APIRouter(prefix='/api', tags=['images'])


class DollStyle(str, Enum):
    BRATZ = 'bratz'
    MONSTER_HIGH = 'monster_high'


@router.post('/images/upload')
async def upload_image(file: UploadFile = File(...)):
    with local_storage.exclusive_lock():
        return save_uploaded_image(file)


@router.post('/projects/{project_id}/assets/{asset_id}/remove-background')
async def remove_generated_background(project_id: str, asset_id: str, x_guest_token: str | None = Header(default=None)):
    _authorized_project(project_id, x_guest_token)
    generated_asset = database.get_asset(project_id, asset_id)
    if generated_asset is None or generated_asset['asset_type'] not in {'generated_doll', 'original_photo'}:
        raise HTTPException(status_code=404, detail='Изображение проекта не найдено.')
    try:
        image_bytes = local_storage.read(generated_asset['storage_key'])
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail='Изображение не найдено в хранилище.') from error
    try:
        await run_in_threadpool(initialize_background_removal)
    except BackgroundRemovalError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    output_asset, background_task, prepared = await remove_project_background(project_id, generated_asset, image_bytes)
    return {
        **database.asset_response(output_asset),
        'success': True,
        'background_task_id': background_task['id'],
        'width': prepared.width,
        'height': prepared.height,
    }


@router.post('/images/generate')
async def generate_image(
    source_filename: str = Form(...),
    style: DollStyle = Form(...),
    project_id: str | None = Form(default=None),
    guest_token: str | None = Form(default=None),
    x_guest_token: str | None = Header(default=None),
    idempotency_key: str | None = Header(default=None, alias='Idempotency-Key'),
):
    if project_id:
        payload = _enqueue_project_image(
            source_filename, style, project_id, guest_token or x_guest_token, idempotency_key,
        )
        return JSONResponse(payload, status_code=202)

    if style in (DollStyle.BRATZ, DollStyle.MONSTER_HIGH):
        try:
            await run_in_threadpool(initialize_background_removal)
        except BackgroundRemovalError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

    result = await generate_doll_illustration(source_filename, style.value)
    with local_storage.exclusive_lock():
        saved = save_generated_image(result.image_bytes, result.content_type)
    if style in (DollStyle.BRATZ, DollStyle.MONSTER_HIGH):
        try:
            prepared = await run_in_threadpool(prepare_doll_image, result.image_bytes)
        except BackgroundRemovalError as error:
            raise HTTPException(status_code=502, detail=f'{error} Исходный результат сохранён: {saved["url"]}') from error
        with local_storage.exclusive_lock():
            saved = save_generated_image(prepared.png_bytes, 'image/png')
        saved.update({'width': prepared.width, 'height': prepared.height})
    return {
        **saved,
        'model_id': result.model_id,
        'resolution': result.resolution,
        'attempts': result.attempts,
        'started_at': result.started_at,
        'ended_at': result.ended_at,
        'duration_ms': result.duration_ms,
    }


def _enqueue_project_image(source_asset_id: str, style: DollStyle, project_id: str,
                           guest_token: str | None, idempotency_key: str | None):
    project = _authorized_project(project_id, guest_token)
    if idempotency_key is not None and (not idempotency_key.strip() or len(idempotency_key) > 200):
        raise HTTPException(status_code=400, detail='Некорректный ключ идемпотентности.')
    if project['style'] != style.value:
        raise HTTPException(status_code=409, detail='Стиль запроса не совпадает со стилем проекта.')
    source_asset = database.get_asset(project_id, source_asset_id)
    if source_asset is None or source_asset['asset_type'] != 'original_photo':
        raise HTTPException(status_code=404, detail='Исходное фото проекта не найдено.')
    try:
        local_storage.read(source_asset['storage_key'])
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail='Исходное фото не найдено в хранилище.') from error
    try:
        task, created = database.enqueue_task(
            project_id,
            'doll_generation',
            input_asset_id=source_asset_id,
            provider='photopanda',
            parameters={'style': style.value},
            idempotency_key=idempotency_key,
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail='Исходное фото проекта не найдено.') from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail='Ключ идемпотентности уже использован для другого запроса.') from error
    status = {'queued': 'queued', 'running': 'processing', 'succeeded': 'completed', 'failed': 'failed', 'cancelled': 'failed'}[task['status']]
    return {
        'task_id': task['id'],
        'status': status,
        'queue_position': database.task_queue_position(task),
        'created': created,
        'poll_url': f'/api/projects/{project_id}/tasks/{task["id"]}',
    }
