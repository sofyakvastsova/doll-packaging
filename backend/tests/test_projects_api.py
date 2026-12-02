from io import BytesIO
from types import SimpleNamespace
import asyncio

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.api import images
from app.db import database
from app.main import app
from app.services import background_removal
from app.services import generation_worker, project_assets
from app.storage.local import LocalFileStorage


def make_png():
    image = Image.new('RGB', (40, 60), 'white')
    ImageDraw.Draw(image).rectangle((10, 5, 29, 49), fill='black')
    output = BytesIO()
    image.save(output, format='PNG')
    return output.getvalue()


@pytest.fixture
def project_client(tmp_path, monkeypatch):
    monkeypatch.setattr(database, 'DATABASE_PATH', tmp_path / 'projects.sqlite3')
    database.initialize_database()
    monkeypatch.setattr('app.api.projects.local_storage', LocalFileStorage(tmp_path / 'storage'))
    monkeypatch.setattr('app.api.images.local_storage', LocalFileStorage(tmp_path / 'storage'))
    monkeypatch.setattr('app.services.project_assets.local_storage', LocalFileStorage(tmp_path / 'storage'))
    monkeypatch.setattr('app.services.generation_worker.local_storage', LocalFileStorage(tmp_path / 'storage'))
    return TestClient(app)


def test_guest_project_requires_token_and_uploads_private_asset(project_client):
    created = project_client.post('/api/projects', json={'style': 'bratz', 'name': 'Test'}).json()
    project_id = created['id']
    token = created['guest_token']
    assert project_client.get(f'/api/projects/{project_id}').status_code == 401
    assert project_client.get(f'/api/projects/{project_id}', headers={'X-Guest-Token': 'wrong'}).status_code == 404

    uploaded = project_client.post(
        f'/api/projects/{project_id}/assets',
        headers={'X-Guest-Token': token},
        data={'asset_type': 'original_photo'},
        files={'file': ('my photo.png', make_png(), 'image/png')},
    )
    assert uploaded.status_code == 201
    asset = uploaded.json()
    assert 'storage_key' not in asset
    assert asset['metadata']['original_name'] == 'my photo.png'
    content = project_client.get(asset['url'], headers={'X-Guest-Token': token})
    assert content.status_code == 200 and content.content.startswith(b'\x89PNG')
    assert project_client.get(asset['url']).status_code == 401


def test_project_generation_creates_task_and_saves_generated_asset(project_client, monkeypatch):
    created = project_client.post('/api/projects', json={'style': 'bratz'}).json()
    project_id = created['id']
    token = created['guest_token']
    uploaded = project_client.post(
        f'/api/projects/{project_id}/assets',
        headers={'X-Guest-Token': token},
        data={'asset_type': 'original_photo'},
        files={'file': ('source.png', make_png(), 'image/png')},
    ).json()
    source = make_png()

    async def fake_generate(filename, style, *, source_image=None):
        assert filename.endswith('.png')
        assert style == 'bratz'
        assert source_image and source_image[0].startswith(b'\x89PNG')
        return SimpleNamespace(image_bytes=source, content_type='image/png', model_id='model', resolution='1K',
                               attempts=1, started_at='start', ended_at='end', duration_ms=1)

    monkeypatch.setattr(generation_worker, 'generate_doll_illustration', fake_generate)
    monkeypatch.setattr(generation_worker, 'initialize_background_removal', lambda: None)
    monkeypatch.setattr(project_assets, 'prepare_doll_image', lambda image: SimpleNamespace(png_bytes=image, width=40, height=60))
    response = project_client.post('/api/images/generate', data={
        'source_filename': uploaded['id'], 'style': 'bratz', 'project_id': project_id, 'guest_token': token,
    }, headers={'Idempotency-Key': 'generation-test-1'})
    assert response.status_code == 202
    queued = response.json()
    assert queued['status'] == 'queued' and queued['queue_position'] == 1
    duplicate = project_client.post('/api/images/generate', data={
        'source_filename': uploaded['id'], 'style': 'bratz', 'project_id': project_id, 'guest_token': token,
    }, headers={'Idempotency-Key': 'generation-test-1'}).json()
    assert duplicate['task_id'] == queued['task_id'] and duplicate['created'] is False
    task_url = f"/api/projects/{project_id}/tasks/{queued['task_id']}"
    assert project_client.get(task_url).status_code == 401
    assert project_client.get(task_url, headers={'X-Guest-Token': 'wrong'}).status_code == 404
    assert project_client.delete(
        f"/api/projects/{project_id}/assets/{uploaded['id']}", headers={'X-Guest-Token': token},
    ).status_code == 409
    assert project_client.delete(
        f'/api/projects/{project_id}', headers={'X-Guest-Token': token},
    ).status_code == 409
    task = database.claim_next_task('test-worker')
    asyncio.run(generation_worker._run_claimed(task, 'test-worker', 3))
    status = project_client.get(
        f"/api/projects/{project_id}/tasks/{queued['task_id']}", headers={'X-Guest-Token': token},
    ).json()
    payload = status['asset']
    assert status['status'] == 'completed'
    assert payload['asset_type'] == 'transparent_doll'
    assert project_client.get(payload['url'], headers={'X-Guest-Token': token}).content == source
    snapshot = project_client.get(f'/api/projects/{project_id}', headers={'X-Guest-Token': token}).json()
    assert snapshot['status'] == 'ready'
    tasks = {task['task_type']: task for task in snapshot['tasks']}
    assert tasks['doll_generation']['status'] == 'succeeded'
    assert tasks['background_removal']['status'] == 'succeeded'
    assert tasks['background_removal']['input_asset_id'] == tasks['doll_generation']['output_asset_id']
    assert tasks['background_removal']['output_asset_id'] == payload['id']
    assert len(snapshot['assets']) == 3


def test_project_generation_rejects_missing_asset(project_client):
    project = project_client.post('/api/projects', json={'style': 'bratz'}).json()
    response = project_client.post('/api/images/generate', data={
        'source_filename': 'non-existent-asset', 'style': 'bratz',
        'project_id': project['id'], 'guest_token': project['guest_token'],
    })
    assert response.status_code == 404


def test_worker_retries_transient_provider_error(project_client, monkeypatch):
    project = project_client.post('/api/projects', json={'style': 'bratz'}).json()
    headers = {'X-Guest-Token': project['guest_token']}
    source = project_client.post(
        f"/api/projects/{project['id']}/assets", headers=headers,
        data={'asset_type': 'original_photo'}, files={'file': ('source.png', make_png(), 'image/png')},
    ).json()
    queued = project_client.post('/api/images/generate', data={
        'source_filename': source['id'], 'style': 'bratz', 'project_id': project['id'],
        'guest_token': project['guest_token'],
    }).json()

    async def unavailable(*args, **kwargs):
        raise HTTPException(status_code=429, detail='Временно недоступно.')

    monkeypatch.setattr(generation_worker, 'generate_doll_illustration', unavailable)
    monkeypatch.setattr(generation_worker, 'initialize_background_removal', lambda: None)
    claimed = database.claim_next_task('worker')
    asyncio.run(generation_worker._run_claimed(claimed, 'worker', 3))
    task = database.get_task(project['id'], queued['task_id'])
    assert task['status'] == 'queued' and task['attempts'] == 1
    assert task['error_message'] == 'Временно недоступно.'
    assert database.claim_next_task('worker') is None


def test_worker_reuses_saved_generated_asset_on_recovery(project_client, monkeypatch):
    project = project_client.post('/api/projects', json={'style': 'bratz'}).json()
    headers = {'X-Guest-Token': project['guest_token']}
    source = project_client.post(
        f"/api/projects/{project['id']}/assets", headers=headers,
        data={'asset_type': 'original_photo'}, files={'file': ('source.png', make_png(), 'image/png')},
    ).json()
    queued = project_client.post('/api/images/generate', data={
        'source_filename': source['id'], 'style': 'bratz', 'project_id': project['id'],
        'guest_token': project['guest_token'],
    }).json()
    claimed = database.claim_next_task('worker-before-crash', lease_seconds=-1)
    raw_asset = project_assets.save_project_asset(
        project['id'], 'generated_doll', make_png(), 'image/png',
        {'model_id': 'model', 'resolution': '1K'}, generation_task_id=queued['task_id'],
    )

    async def unexpected_provider_call(*args, **kwargs):
        raise AssertionError('Saved result must be reused')

    monkeypatch.setattr(generation_worker, 'generate_doll_illustration', unexpected_provider_call)
    monkeypatch.setattr(generation_worker, 'initialize_background_removal', lambda: None)
    monkeypatch.setattr(project_assets, 'prepare_doll_image', lambda image: SimpleNamespace(png_bytes=image, width=40, height=60))
    recovered = database.claim_next_task('worker-after-crash')
    assert recovered['id'] == claimed['id'] and recovered['attempts'] == 2
    asyncio.run(generation_worker._run_claimed(recovered, 'worker-after-crash', 3))
    status = project_client.get(
        f"/api/projects/{project['id']}/tasks/{queued['task_id']}", headers=headers,
    ).json()
    assert status['status'] == 'completed'
    assert status['generated_asset']['id'] == raw_asset['id']


def test_existing_bratz_generation_can_remove_background_without_new_generation(project_client, monkeypatch):
    project = project_client.post('/api/projects', json={'style': 'bratz'}).json()
    project_id = project['id']
    headers = {'X-Guest-Token': project['guest_token']}
    generated_bytes = make_png()
    generated = project_client.post(
        f'/api/projects/{project_id}/assets',
        headers=headers,
        data={'asset_type': 'generated_doll'},
        files={'file': ('generated.png', generated_bytes, 'image/png')},
    ).json()

    def remove_background(image):
        alpha = Image.new('L', image.size)
        ImageDraw.Draw(alpha).rectangle((10, 5, 29, 49), fill=255)
        image.putalpha(alpha)
        return image

    async def fail_if_called(*args, **kwargs):
        raise AssertionError('PhotoPanda must not be called')

    monkeypatch.setattr(images, 'initialize_background_removal', lambda: None)
    monkeypatch.setattr(background_removal, '_remove_background', remove_background)
    monkeypatch.setattr(images, 'generate_doll_illustration', fail_if_called)
    endpoint = f'/api/projects/{project_id}/assets/{generated["id"]}/remove-background'
    assert project_client.post(endpoint).status_code == 401
    assert project_client.post(endpoint, headers={'X-Guest-Token': 'wrong'}).status_code == 404
    response = project_client.post(endpoint, headers=headers)
    assert response.status_code == 200
    payload = response.json()
    assert payload['asset_type'] == 'transparent_doll'
    output = Image.open(BytesIO(project_client.get(payload['url'], headers=headers).content))
    assert output.format == 'PNG' and output.mode == 'RGBA'
    assert output.getpixel((0, 0))[3] == 0
    assert output.getchannel('A').getextrema() == (0, 255)
    assert project_client.get(generated['url'], headers=headers).content == generated_bytes
    snapshot = project_client.get(f'/api/projects/{project_id}', headers=headers).json()
    assert snapshot['tasks'][-1]['task_type'] == 'background_removal'
    assert snapshot['tasks'][-1]['status'] == 'succeeded'
    assert snapshot['tasks'][-1]['input_asset_id'] == generated['id']
    assert snapshot['tasks'][-1]['output_asset_id'] == payload['id']


def test_uploaded_photo_can_remove_background_without_changing_original(project_client, monkeypatch):
    project = project_client.post('/api/projects', json={'style': 'bratz'}).json()
    other_project = project_client.post('/api/projects', json={'style': 'monster_high'}).json()
    headers = {'X-Guest-Token': project['guest_token']}
    original_bytes = make_png()
    original = project_client.post(
        f"/api/projects/{project['id']}/assets",
        headers=headers,
        data={'asset_type': 'original_photo'},
        files={'file': ('photo.png', original_bytes, 'image/png')},
    ).json()

    def remove_background(image):
        alpha = Image.new('L', image.size)
        ImageDraw.Draw(alpha).rectangle((10, 5, 29, 49), fill=255)
        image.putalpha(alpha)
        return image

    monkeypatch.setattr(images, 'initialize_background_removal', lambda: None)
    monkeypatch.setattr(background_removal, '_remove_background', remove_background)
    endpoint = f"/api/projects/{project['id']}/assets/{original['id']}/remove-background"
    assert project_client.post(endpoint).status_code == 401
    assert project_client.post(endpoint, headers={'X-Guest-Token': other_project['guest_token']}).status_code == 404
    response = project_client.post(endpoint, headers=headers)
    assert response.status_code == 200
    result = response.json()
    assert result['asset_type'] == 'transparent_doll'
    output = Image.open(BytesIO(project_client.get(result['url'], headers=headers).content))
    assert output.mode == 'RGBA' and output.getchannel('A').getextrema() == (0, 255)
    assert project_client.get(original['url'], headers=headers).content == original_bytes
    snapshot = project_client.get(f"/api/projects/{project['id']}", headers=headers).json()
    assert snapshot['tasks'][-1]['input_asset_id'] == original['id']
    assert snapshot['tasks'][-1]['output_asset_id'] == result['id']


def test_delete_project_asset_removes_database_row_and_file(project_client):
    project = project_client.post('/api/projects', json={'style': 'bratz'}).json()
    token = project['guest_token']
    uploaded = project_client.post(
        f"/api/projects/{project['id']}/assets",
        headers={'X-Guest-Token': token},
        data={'asset_type': 'original_photo'},
        files={'file': ('source.png', make_png(), 'image/png')},
    ).json()
    response = project_client.delete(
        f"/api/projects/{project['id']}/assets/{uploaded['id']}",
        headers={'X-Guest-Token': token},
    )
    assert response.status_code == 204
    snapshot = project_client.get(f"/api/projects/{project['id']}", headers={'X-Guest-Token': token}).json()
    assert snapshot['assets'] == []
    assert project_client.get(uploaded['url'], headers={'X-Guest-Token': token}).status_code == 404


def test_custom_background_is_a_project_asset_not_inline_data(project_client):
    project = project_client.post('/api/projects', json={'style': 'bratz'}).json()
    response = project_client.post(
        f"/api/projects/{project['id']}/assets",
        headers={'X-Guest-Token': project['guest_token']},
        data={'asset_type': 'intermediate', 'asset_metadata': '{"slot":"outer_background"}'},
        files={'file': ('wallpaper.png', make_png(), 'image/png')},
    )
    assert response.status_code == 201
    asset = response.json()
    assert asset['asset_type'] == 'intermediate'
    assert asset['metadata']['slot'] == 'outer_background'
    assert 'storage_key' not in asset


def test_monster_high_project_tracks_generation_and_background_tasks(project_client, monkeypatch):
    created = project_client.post('/api/projects', json={'style': 'monster_high'}).json()
    project_id = created['id']
    token = created['guest_token']
    uploaded = project_client.post(
        f'/api/projects/{project_id}/assets',
        headers={'X-Guest-Token': token},
        data={'asset_type': 'original_photo'},
        files={'file': ('source.png', make_png(), 'image/png')},
    ).json()
    generated_bytes = make_png()

    async def fake_generate(_filename, _style, *, source_image=None):
        return SimpleNamespace(image_bytes=generated_bytes, content_type='image/png', model_id='model', resolution='1K',
                               attempts=1, started_at='start', ended_at='end', duration_ms=1)

    def fake_prepare(_image_bytes):
        return SimpleNamespace(png_bytes=generated_bytes, width=40, height=60)

    monkeypatch.setattr(generation_worker, 'generate_doll_illustration', fake_generate)
    monkeypatch.setattr(generation_worker, 'initialize_background_removal', lambda: None)
    monkeypatch.setattr(project_assets, 'prepare_doll_image', fake_prepare)
    response = project_client.post('/api/images/generate', data={
        'source_filename': uploaded['id'], 'style': 'monster_high', 'project_id': project_id, 'guest_token': token,
    }, headers={'Idempotency-Key': 'generation-test-monster'})
    assert response.status_code == 202
    task = database.claim_next_task('test-worker')
    asyncio.run(generation_worker._run_claimed(task, 'test-worker', 3))
    status = project_client.get(
        f"/api/projects/{project_id}/tasks/{response.json()['task_id']}",
        headers={'X-Guest-Token': token},
    ).json()
    payload = status['asset']
    assert status['status'] == 'completed'
    assert payload['asset_type'] == 'transparent_doll'
    assert status['result']['width'] == 40 and status['result']['height'] == 60
    snapshot = project_client.get(f'/api/projects/{project_id}', headers={'X-Guest-Token': token}).json()
    tasks = {task['task_type']: task for task in snapshot['tasks']}
    assert tasks['doll_generation']['status'] == 'succeeded'
    assert tasks['background_removal']['status'] == 'succeeded'
    assert tasks['background_removal']['input_asset_id'] == tasks['doll_generation']['output_asset_id']
    assert tasks['background_removal']['output_asset_id'] == payload['id']
    assert len(snapshot['assets']) == 3


def test_bratz_pdf_export_is_free_and_uses_a4(project_client):
    project = project_client.post('/api/projects', json={
        'style': 'bratz',
        'name': 'Test PDF',
        'settings': {
            'dollName': 'SASHA',
            'bratzColors': {
                'text': '#8D3A95', 'background1': '#FFF4DD', 'background2': '#FAE9FF',
                'decoration1': '#FBD48D', 'decoration2': '#EEB4F4',
            },
        },
    }).json()
    headers = {'X-Guest-Token': project['guest_token']}

    first = project_client.post(f"/api/projects/{project['id']}/export/pdf", headers=headers)
    assert first.status_code == 200
    assert first.headers['content-type'].startswith('application/pdf')
    assert first.headers['content-disposition'].startswith('attachment;')
    assert first.headers['x-design-snapshot']
    assert first.content.startswith(b'%PDF-')

    from io import BytesIO
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(first.content))
    assert len(reader.pages) == 5
    for page in reader.pages:
        assert round(float(page.mediabox.width), 2) == 595.28
        assert round(float(page.mediabox.height), 2) == 841.89


def test_pdf_export_access_hook_can_deny(project_client, monkeypatch):
    project = project_client.post('/api/projects', json={'style': 'bratz'}).json()
    monkeypatch.setenv('PDF_EXPORT_ACCESS', 'deny')
    response = project_client.post(
        f"/api/projects/{project['id']}/export/pdf",
        headers={'X-Guest-Token': project['guest_token']},
    )
    assert response.status_code == 402