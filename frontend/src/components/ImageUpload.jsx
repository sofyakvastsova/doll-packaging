import { useEffect, useRef, useState } from 'react'
import { generateProjectDoll, removeGeneratedBackground, uploadProjectAsset } from '../services/api'

const ACCEPTED_TYPES = ['image/jpeg', 'image/jpg', 'image/png']

function ImageUpload({
  value,
  fileName,
  imageSource,
  sourceImageUrl,
  sourceFilename,
  generatedAssetId,
  project,
  style,
  onSourceChange,
  onUpload,
  onGenerated,
  onUploadedBackgroundRemoved,
  onRemove,
}) {
  const inputRef = useRef(null)
  const [previewImage, setPreviewImage] = useState(value || '')
  const [uploadState, setUploadState] = useState(value ? 'success' : 'idle')
  const [statusMessage, setStatusMessage] = useState(value ? 'Изображение загружено' : '')
  const [generationState, setGenerationState] = useState('idle')
  const [generationError, setGenerationError] = useState('')
  const [generationResult, setGenerationResult] = useState(null)

  useEffect(() => {
    if (value) {
      setPreviewImage(value)
      setUploadState('success')
      setStatusMessage('Изображение загружено')
    } else {
      setPreviewImage('')
      setUploadState('idle')
      setStatusMessage('')
    }
  }, [value])

  const handleFileChange = async (event) => {
    const file = event.target.files?.[0]
    if (!file) {
      return
    }
    if (!project) {
      setUploadState('error')
      setStatusMessage('Проект ещё загружается. Попробуйте выбрать фото через несколько секунд.')
      event.target.value = ''
      return
    }

    const fileType = (file.type || '').toLowerCase()
    const fileExtension = file.name.split('.').pop()?.toLowerCase()
    const typeAllowed = ACCEPTED_TYPES.includes(fileType) || ['jpg', 'jpeg', 'png'].includes(fileExtension)

    if (!typeAllowed) {
      setUploadState('error')
      setStatusMessage('Поддерживаются только изображения JPG, JPEG и PNG.')
      event.target.value = ''
      return
    }

    if (file.size > 10 * 1024 * 1024) {
      setUploadState('error')
      setStatusMessage('Размер изображения не должен превышать 10 МБ.')
      event.target.value = ''
      return
    }

    const localPreview = URL.createObjectURL(file)
    setPreviewImage(localPreview)
    setUploadState('uploading')
    setStatusMessage('Загрузка...')

    const result = await uploadProjectAsset(file, 'original_photo', project)

    if (!result.ok) {
      setUploadState('error')
      setStatusMessage(result.error || 'Не удалось загрузить изображение. Проверьте формат и размер файла.')
      setPreviewImage('')
      onRemove()
      event.target.value = ''
      return
    }

    const serverUrl = project ? result.data.url : new URL(result.data.url, 'http://localhost:8000').toString()
    onUpload(serverUrl, file.name, project ? result.data.id : result.data.filename, project ? result.data.id : null)
    setGenerationState('idle')
    setGenerationError('')
    setGenerationResult(null)
    setUploadState('success')
    setStatusMessage('Изображение загружено')
    event.target.value = ''
  }

  const handleGenerate = async () => {
    if (!sourceFilename || generationState === 'loading' || generationState === 'removing-background') return

    setGenerationState('loading')
    setGenerationError('')
    setGenerationResult(null)
    if (!project) {
      setGenerationState('error')
      setGenerationError('Проект ещё загружается. Попробуйте позже.')
      return
    }
    const result = await generateProjectDoll(sourceFilename, style, project)

    if (!result.ok) {
      setGenerationState('error')
      setGenerationError(result.error)
      return
    }

    const generatedUrl = project ? result.data.url : new URL(result.data.url, 'http://localhost:8000').toString()
    setGenerationResult({ ...result.data, displayUrl: generatedUrl })
    setGenerationState('success')
    onGenerated(
      generatedUrl,
      result.data.filename,
      project ? result.data.id : null,
      project ? result.data.generated_asset?.id : null,
    )
  }

  const handleRemoveGeneratedBackground = async () => {
    if (!project || !generatedAssetId || generationState === 'loading' || generationState === 'removing-background') return
    setGenerationState('removing-background')
    setGenerationError('')
    const result = await removeGeneratedBackground(generatedAssetId, project)
    if (!result.ok) {
      setGenerationState('error')
      setGenerationError(result.error)
      return
    }
    setGenerationResult((previous) => previous ? { ...previous, displayUrl: result.data.url } : null)
    setGenerationState('success')
    onGenerated(result.data.url, result.data.filename, result.data.id, generatedAssetId)
  }

  const handleRemoveUploadedBackground = async () => {
    if (!project || !sourceFilename || uploadState === 'processing' || generationState === 'loading' || generationState === 'removing-background') return
    setUploadState('processing')
    setStatusMessage('Удаление фона...')
    const result = await removeGeneratedBackground(sourceFilename, project)
    if (!result.ok) {
      setUploadState('error')
      setStatusMessage(result.error)
      return
    }
    onUploadedBackgroundRemoved(result.data.url, result.data.filename, result.data.id)
    setUploadState('success')
    setStatusMessage('Фон удалён')
  }

  const handleRemove = () => {
    setPreviewImage('')
    setUploadState('idle')
    setStatusMessage('')
    setGenerationState('idle')
    setGenerationError('')
    setGenerationResult(null)
    onRemove()
  }

  return (
    <div className="field-block">
      <label className="field-label">Изображение</label>

      <div className="segmented-control">
        <button
          type="button"
          className={imageSource === 'upload' ? 'segmented-button segmented-button--active' : 'segmented-button'}
          disabled={uploadState === 'processing'}
          onClick={() => onSourceChange('upload')}
        >
          Загрузить
        </button>
        <button
          type="button"
          className={imageSource === 'ai' ? 'segmented-button segmented-button--active' : 'segmented-button'}
          disabled={uploadState === 'processing'}
          onClick={() => onSourceChange('ai')}
        >
          Создать по фото
        </button>
      </div>

      {imageSource === 'ai' ? (
        <div className="ai-generation" aria-busy={generationState === 'loading' || generationState === 'removing-background'}>
          {sourceImageUrl ? (
            <div className="media-card ai-generation__source">
              <img src={sourceImageUrl} alt="Исходное фото для генерации" className="media-preview" />
              <div className="media-meta">
                <span>{sourceFilename}</span>
                <span>{style === 'monster_high' ? 'Стиль Monster High' : 'Стиль Bratz'}</span>
              </div>
            </div>
          ) : (
            <div className="inline-note">
              Для генерации сначала загрузите исходное фото.
              <button type="button" className="text-button ai-generation__upload-link" onClick={() => onSourceChange('upload')}>
                Перейти к загрузке
              </button>
            </div>
          )}

          <button
            type="button"
            className="ghost-button ai-generation__button"
            disabled={!sourceFilename || generationState === 'loading' || generationState === 'removing-background'}
            onClick={handleGenerate}
          >
            {generationState === 'loading' ? 'Создаём иллюстрацию…' : generationResult ? 'Создать ещё раз' : 'Создать иллюстрацию'}
          </button>

          {generatedAssetId ? (
            <button
              type="button"
              className="ghost-button ai-generation__button"
              disabled={generationState === 'loading' || generationState === 'removing-background'}
              onClick={handleRemoveGeneratedBackground}
            >
              {generationState === 'removing-background' ? 'Удаляем фон…' : 'Удалить фон у результата'}
            </button>
          ) : null}

          {generationState === 'removing-background' ? <p className="upload-status upload-status--uploading" role="status">Удаление фона...</p> : null}
          {generationState === 'loading' ? (
            <p className="upload-status upload-status--uploading" role="status">Запрос отправлен. Это может занять до трёх минут.</p>
          ) : null}
          {generationError ? <p className="upload-status upload-status--error" role="alert">{generationError}</p> : null}
          {generationResult ? (
            <div className="ai-generation__result" aria-label="Результат генерации">
              <img src={generationResult.displayUrl} alt="Стилизованная кукла" className="ai-generation__image" />
              <p className="ai-generation__metrics" role="status">
                Готово · PhotoPanda · {generationResult.model_id} · {generationResult.duration_ms} мс · попыток: {generationResult.attempts}
              </p>
            </div>
          ) : null}
        </div>
      ) : null}

      {imageSource === 'upload' ? (
        <div className="upload-area">
          <input
            ref={inputRef}
            type="file"
            accept=".jpg,.jpeg,.png,image/jpeg,image/png"
            hidden
            onChange={handleFileChange}
          />

          {!previewImage ? (
            <button type="button" className="ghost-button" onClick={() => inputRef.current?.click()}>
              Выбрать изображение
            </button>
          ) : (
            <div className="media-card">
              <img src={previewImage} alt="Выбранное изображение куклы" className="media-preview" />
              <div className="media-meta">
                <span>{fileName || 'Изображение'}</span>
                <div className="media-actions">
                  <button type="button" className="text-button" disabled={uploadState === 'processing'} onClick={() => inputRef.current?.click()}>
                    Заменить
                  </button>
                  <button type="button" className="text-button text-button--danger" disabled={uploadState === 'processing'} onClick={handleRemove}>
                    Удалить
                  </button>
                </div>
              </div>
            </div>
          )}
          {sourceFilename ? (
            <button
              type="button"
              className="ghost-button ai-generation__button"
              disabled={!project || uploadState === 'uploading' || uploadState === 'processing' || generationState === 'loading' || generationState === 'removing-background'}
              onClick={handleRemoveUploadedBackground}
            >
              {uploadState === 'processing' ? 'Удаляем фон…' : 'Удалить фон у загруженного фото'}
            </button>
          ) : null}
          {statusMessage ? <p className={`upload-status upload-status--${uploadState}`}>{statusMessage}</p> : null}
        </div>
      ) : null}
    </div>
  )
}

export default ImageUpload
