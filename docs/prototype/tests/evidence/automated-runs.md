# Автоматические проверки, 2 декабря 2026

Проверяемая версия: рабочее дерево поверх `ad06d9c602f6829b3587f829f872a94b28d98a9c`, с незакоммиченными изменениями. Точная воспроизводимая версия для сдачи появится после фиксации всех файлов в Git. Среда: macOS, Python 3.12, окружение `backend/.venv-bg`; PhotoPanda и rembg заменяются моками там, где это предусмотрено тестами.

Из каталога `backend/` выполнено:

```bash
.venv-bg/bin/python -m pytest -p no:cacheprovider \
  tests/test_projects_api.py::test_project_generation_creates_task_and_saves_generated_asset \
  tests/test_projects_api.py::test_bratz_pdf_export_is_free_and_uses_a4 \
  tests/test_projects_api.py::test_project_generation_rejects_missing_asset \
  tests/test_generation_pipeline.py::test_model_failure_happens_before_generation \
  tests/test_generation_queue.py::test_expired_lease_is_requeued_and_attempt_count_is_bounded \
  tests/test_projects_api.py::test_uploaded_photo_can_remove_background_without_changing_original -q
```

Результат: `6 passed, 2 warnings in 0.76s`.

Повтор на тех же входных данных:

```bash
.venv-bg/bin/python -m pytest -p no:cacheprovider \
  tests/test_generation_queue.py::test_expired_lease_is_requeued_and_attempt_count_is_bounded -q
```

Результат: `1 passed in 0.04s`. Это повтор тем же исполнителем, не сравнение до и после исправления.

Отдельная проверка R1:

```bash
.venv-bg/bin/python -m pytest -p no:cacheprovider \
  tests/test_image_generation.py::test_missing_photo_panda_key_fails_without_request \
  tests/test_projects_api.py::test_uploaded_photo_can_remove_background_without_changing_original -q
```

Результат: `2 passed, 2 warnings in 0.41s`. Проверки независимы: первая не обращается к PhotoPanda без ключа, вторая использует имитацию удаления фона. Это не доказательство доступности реального сервиса и не запись двух сквозных UI-прогонов.