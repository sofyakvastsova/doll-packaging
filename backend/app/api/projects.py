import json
from enum import Enum
from pathlib import Path

from fastapi import APIRouter, File, Form, Header, HTTPException, UploadFile
from pydantic import BaseModel, Field
from starlette.responses import Response

from app.db import database
from app.services.export.pdf_export import build_pdf, can_export_pdf, export_snapshot_hash
from app.storage.local import local_storage

router = APIRouter(prefix='/api/projects', tags=['projects'])


class ProjectStyle(str, Enum):
    BRATZ = 'bratz'
    MONSTER_HIGH = 'monster_high'


class ProjectCreate(BaseModel):
    name: str = Field(default='Новый проект', max_length=200)
    style: ProjectStyle
    settings: dict = Field(default_factory=dict)


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    style: ProjectStyle | None = None
    settings: dict | None = None


def _authorized_project(project_id: str, guest_token: str | None):
    if not guest_token:
        raise HTTPException(status_code=401, detail='Нужен токен доступа к гостевому проекту.')
    project = database.authorize_project(project_id, guest_token)
    if project is None:
        raise HTTPException(status_code=404, detail='Проект не найден.')
    return project


@router.post('', status_code=201)
def create_project(payload: ProjectCreate):
    project, guest_token = database.create_project(payload.style.value, payload.name, payload.settings)
    snapshot = database.project_snapshot(project['id'])
    return {**snapshot, 'guest_token': guest_token}


@router.get('/{project_id}')
def get_project(project_id: str, x_guest_token: str | None = Header(default=None)):
    _authorized_project(project_id, x_guest_token)
    return database.project_snapshot(project_id)


@router.get('/{project_id}/tasks/{task_id}')
def get_project_task(project_id: str, task_id: str, x_guest_token: str | None = Header(default=None)):
    _authorized_project(project_id, x_guest_token)
    task = database.get_task(project_id, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail='Задача проекта не найдена.')
    status = {'queued': 'queued', 'running': 'processing', 'succeeded': 'completed', 'failed': 'failed', 'cancelled': 'failed'}[task['status']]
    result = json.loads(task.get('result_json') or '{}')
    output_asset = database.get_task_asset(task_id, 'transparent_doll')
    if output_asset is None and task.get('output_asset_id'):
        output_asset = database.get_asset(project_id, task['output_asset_id'])
    generated_asset = database.get_task_asset(task_id, 'generated_doll')
    return {
        'task_id': task_id,
        'status': status,
        'queue_position': database.task_queue_position(task),
        'attempts': task['attempts'],
        'error_message': task['error_message'],
        'result': result,
        'asset': database.asset_response(output_asset) if output_asset else None,
        'generated_asset': database.asset_response(generated_asset) if generated_asset else None,
        'updated_at': task.get('finished_at') or task.get('started_at') or task['created_at'],
    }


@router.patch('/{project_id}')
def patch_project(project_id: str, payload: ProjectUpdate, x_guest_token: str | None = Header(default=None)):
    _authorized_project(project_id, x_guest_token)
    try:
        database.update_project(
            project_id,
            name=payload.name,
            style=payload.style.value if payload.style else None,
            settings=payload.settings,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail='Недопустимый стиль проекта.') from error
    return database.project_snapshot(project_id)


@router.delete('/{project_id}', status_code=204)
def remove_project(project_id: str, x_guest_token: str | None = Header(default=None)):
    _authorized_project(project_id, x_guest_token)
    with local_storage.exclusive_lock():
        try:
            storage_keys = database.delete_project(project_id)
        except database.ActiveTaskConflict as error:
            raise HTTPException(status_code=409, detail='Нельзя удалить проект, пока выполняются задачи.') from error
        for storage_key in storage_keys:
            local_storage.delete(storage_key)
    return Response(status_code=204)


@router.post('/{project_id}/assets', status_code=201)
async def upload_project_asset(
    project_id: str,
    file: UploadFile = File(...),
    asset_type: str = Form(...),
    asset_metadata: str = Form(default='{}'),
    x_guest_token: str | None = Header(default=None),
):
    _authorized_project(project_id, x_guest_token)
    content = await file.read(25 * 1024 * 1024 + 1)
    mime_type = (file.content_type or '').split(';', 1)[0].strip().lower()
    allowed = {
        'original_photo': {'image/jpeg', 'image/png'},
        'generated_doll': {'image/jpeg', 'image/png', 'image/webp'},
        'transparent_doll': {'image/png'},
        'logo': {'image/jpeg', 'image/png'},
        'packaging_preview': {'image/png'},
        'pdf': {'application/pdf'},
        'intermediate': {'image/png', 'image/jpeg', 'image/webp'},
    }
    if asset_type not in allowed or mime_type not in allowed[asset_type]:
        raise HTTPException(status_code=400, detail='Формат файла не разрешён для этого типа asset.')
    magic = {
        'image/png': content.startswith(b'\x89PNG\r\n\x1a\n'),
        'image/jpeg': content.startswith(b'\xff\xd8\xff'),
        'image/webp': content.startswith(b'RIFF') and content[8:12] == b'WEBP',
        'application/pdf': content.startswith(b'%PDF-'),
    }
    if not content or len(content) > 25 * 1024 * 1024:
        raise HTTPException(status_code=413 if content else 400, detail='Файл пуст или превышает допустимый размер.')
    if not magic[mime_type]:
        raise HTTPException(status_code=400, detail='Содержимое файла не соответствует указанному формату.')
    try:
        metadata = json.loads(asset_metadata)
    except ValueError as error:
        raise HTTPException(status_code=400, detail='Метаданные файла имеют неверный формат.') from error
    if not isinstance(metadata, dict) or len(asset_metadata) > 4000:
        raise HTTPException(status_code=400, detail='Метаданные файла имеют неверный формат.')
    if set(metadata) - {'slot'} or (metadata.get('slot') is not None and metadata['slot'] not in {'outer_background', 'inner_background'}):
        raise HTTPException(status_code=400, detail='Недопустимые метаданные файла.')
    with local_storage.exclusive_lock():
        storage_key = local_storage.save(project_id, asset_type, content, mime_type)
        try:
            asset = database.add_asset(project_id, asset_type, storage_key, mime_type, len(content), {
                'original_name': Path(file.filename or '').name[:255],
                **metadata,
            })
        except Exception:
            local_storage.delete(storage_key)
            raise
    return database.asset_response(asset)


@router.get('/{project_id}/assets/{asset_id}/content')
def get_project_asset(project_id: str, asset_id: str, x_guest_token: str | None = Header(default=None)):
    _authorized_project(project_id, x_guest_token)
    asset = database.get_asset(project_id, asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail='Файл проекта не найден.')
    try:
        content = local_storage.read(asset['storage_key'])
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail='Файл проекта не найден в хранилище.') from error
    return Response(content, media_type=asset['mime_type'], headers={'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'})


@router.delete('/{project_id}/assets/{asset_id}', status_code=204)
def remove_project_asset(project_id: str, asset_id: str, x_guest_token: str | None = Header(default=None)):
    _authorized_project(project_id, x_guest_token)
    with local_storage.exclusive_lock():
        try:
            storage_key = database.delete_asset(project_id, asset_id)
        except database.ActiveTaskConflict as error:
            raise HTTPException(status_code=409, detail='Файл используется активной задачей.') from error
        if storage_key is None:
            raise HTTPException(status_code=404, detail='Файл проекта не найден.')
        local_storage.delete(storage_key)
    return Response(status_code=204)


@router.post('/{project_id}/export', status_code=201)
def export_project(project_id: str, x_guest_token: str | None = Header(default=None)):
    project = _authorized_project(project_id, x_guest_token)
    if not can_export_pdf(project_id):
        raise HTTPException(status_code=403, detail='Экспорт проекта невозможен.')
    hash_ = export_snapshot_hash(project_id)
    build_pdf.delay(project_id, hash_)
    return {'detail': 'Проект находится в процессе экспорта.'}


@router.post('/{project_id}/export/pdf')
def export_project_pdf(project_id: str, x_guest_token: str | None = Header(default=None)):
    _authorized_project(project_id, x_guest_token)
    if not can_export_pdf():
        raise HTTPException(status_code=402, detail='Скачивание PDF требует подтверждения права экспорта.')

    snapshot = database.project_snapshot(project_id)
    snapshot_hash = export_snapshot_hash(snapshot)

    for asset in reversed(snapshot['assets']):
        if asset['asset_type'] == 'pdf' and asset.get('metadata', {}).get('snapshot_hash') == snapshot_hash:
            internal_asset = database.get_asset(project_id, asset['id'])
            if internal_asset:
                try:
                    content = local_storage.read(internal_asset['storage_key'])
                    return Response(content, media_type='application/pdf', headers={
                        'Content-Disposition': f'attachment; filename="{project_id}-packaging.pdf"',
                        'Cache-Control': 'private, no-store',
                        'X-Design-Snapshot': snapshot_hash,
                    })
                except FileNotFoundError:
                    pass

    task = database.create_task(project_id, 'pdf_export', provider='cairosvg', parameters={'snapshot_hash': snapshot_hash})
    transparent_asset = next((asset for asset in reversed(snapshot['assets']) if asset['asset_type'] == 'transparent_doll'), None)
    transparent_bytes = None
    if transparent_asset:
        try:
            transparent_bytes = local_storage.read(database.get_asset(project_id, transparent_asset['id'])['storage_key'])
        except (FileNotFoundError, TypeError):
            transparent_bytes = None

    if snapshot['style'] == 'monster_high' and transparent_asset is None:
        database.finish_task(task['id'], status='failed', error_message='Требуется прозрачное изображение куклы Monster High.')
        raise HTTPException(status_code=409, detail='Сначала сформируйте и обработайте изображение куклы.')

    try:
        pdf_bytes = build_pdf(snapshot, transparent_bytes)
        with local_storage.exclusive_lock():
            storage_key = local_storage.save(project_id, 'pdf', pdf_bytes, 'application/pdf')
            asset = database.add_asset(project_id, 'pdf', storage_key, 'application/pdf', len(pdf_bytes), {
                'snapshot_hash': snapshot_hash,
                'page_count': 5 if snapshot['style'] == 'bratz' else 4,
                'page_format': 'A4',
            })
        database.finish_task(task['id'], status='succeeded', output_asset_id=asset['id'])
    except Exception as error:
        database.finish_task(task['id'], status='failed', error_message=type(error).__name__)
        raise HTTPException(status_code=502, detail=f'Не удалось сформировать PDF: {type(error).__name__}') from error

    return Response(pdf_bytes, media_type='application/pdf', headers={
        'Content-Disposition': f'attachment; filename="{project_id}-packaging.pdf"',
        'Cache-Control': 'private, no-store',
        'X-Design-Snapshot': snapshot_hash,
    })