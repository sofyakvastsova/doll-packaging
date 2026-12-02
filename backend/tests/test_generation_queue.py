from concurrent.futures import ThreadPoolExecutor

import pytest

from app.db import database


@pytest.fixture
def queue_project(tmp_path, monkeypatch):
    monkeypatch.setattr(database, 'DATABASE_PATH', tmp_path / 'queue.sqlite3')
    database.initialize_database()
    project, _ = database.create_project('bratz')
    asset = database.add_asset(project['id'], 'original_photo', 'source.png', 'image/png', 10)
    return project, asset


def enqueue(project, asset, key):
    return database.enqueue_task(
        project['id'], 'doll_generation', input_asset_id=asset['id'], provider='photopanda',
        parameters={'style': 'bratz'}, idempotency_key=key,
    )


def test_queue_is_fifo_and_idempotent(queue_project):
    project, asset = queue_project
    first, created = enqueue(project, asset, 'same-request')
    duplicate, duplicate_created = enqueue(project, asset, 'same-request')
    second, _ = enqueue(project, asset, 'next-request')

    assert created is True
    assert duplicate_created is False
    assert duplicate['id'] == first['id']
    assert database.task_queue_position(first) == 1
    assert database.task_queue_position(second) == 2

    claimed_first = database.claim_next_task('worker-a')
    assert claimed_first['id'] == first['id']
    assert database.claim_next_task('worker-b') is None
    database.finish_task(first['id'], status='succeeded', worker_id='worker-a')
    claimed_second = database.claim_next_task('worker-b')
    assert claimed_second['id'] == second['id']


def test_expired_lease_is_requeued_and_attempt_count_is_bounded(queue_project):
    project, asset = queue_project
    task, _ = enqueue(project, asset, 'recover-me')
    first_claim = database.claim_next_task('worker-before-restart', lease_seconds=-1, max_attempts=2)
    recovered = database.claim_next_task('worker-after-restart', lease_seconds=300, max_attempts=2)
    assert first_claim['id'] == task['id']
    assert recovered['id'] == task['id']
    assert recovered['attempts'] == 2

    with database.connect() as connection:
        connection.execute(
            "UPDATE generation_tasks SET lease_until='2000-01-01T00:00:00+00:00' WHERE id=?",
            (task['id'],),
        )
    assert database.claim_next_task('no-more-retries', max_attempts=2) is None
    assert database.get_task(project['id'], task['id'])['status'] == 'failed'


def test_concurrent_claims_never_return_the_same_task(queue_project):
    project, asset = queue_project
    first, _ = enqueue(project, asset, 'first')
    second, _ = enqueue(project, asset, 'second')
    with ThreadPoolExecutor(max_workers=2) as pool:
        claims = list(pool.map(database.claim_next_task, ['worker-a', 'worker-b']))
    assert [claim['id'] for claim in claims if claim] == [first['id']]
    assert database.get_task(project['id'], second['id'])['status'] == 'queued'


def test_concurrent_enqueue_is_idempotent_and_rejects_mismatched_input(queue_project):
    project, asset = queue_project
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: enqueue(project, asset, 'shared-key'), range(2)))
    assert results[0][0]['id'] == results[1][0]['id']
    assert sorted(result[1] for result in results) == [False, True]
    other_asset = database.add_asset(project['id'], 'original_photo', 'other.png', 'image/png', 10)
    with pytest.raises(ValueError):
        enqueue(project, other_asset, 'shared-key')


def test_migration_accepts_preexisting_task_asset_column(tmp_path, monkeypatch):
    monkeypatch.setattr(database, 'DATABASE_PATH', tmp_path / 'old.sqlite3')
    migrations = database.MIGRATIONS
    monkeypatch.setattr(database, 'MIGRATIONS', migrations[:3])
    database.initialize_database()
    with database.connect() as connection:
        connection.execute('ALTER TABLE assets ADD COLUMN generation_task_id TEXT REFERENCES generation_tasks(id) ON DELETE SET NULL')
        connection.execute('CREATE UNIQUE INDEX idx_assets_task_type ON assets(generation_task_id, asset_type) WHERE generation_task_id IS NOT NULL')
    monkeypatch.setattr(database, 'MIGRATIONS', migrations)
    database.initialize_database()
    with database.connect() as connection:
        assert connection.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0] == 4
        assert connection.execute('PRAGMA foreign_key_check').fetchall() == []