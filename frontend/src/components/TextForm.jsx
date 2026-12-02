function TextForm({ dollName, description, onNameChange, onDescriptionChange, latinNameOnly = false }) {
  return (
    <div className="field-block">
      <label className="field-label" htmlFor="doll-name">Имя</label>
      <input
        id="doll-name"
        className="text-input"
        type="text"
        value={latinNameOnly ? dollName.replace(/[^a-zA-Z ]/g, '').toUpperCase() : dollName}
        onChange={(event) => onNameChange(latinNameOnly ? event.target.value.replace(/[^a-zA-Z ]/g, '').toUpperCase() : event.target.value)}
        placeholder="Введите имя"
      />

      <label className="field-label field-label--top" htmlFor="description">История / описание</label>
      <textarea
        id="description"
        className="text-area"
        value={latinNameOnly ? description.replace(/[^a-zA-Z0-9 ,.!?'\-\t\n]/g, '') : description}
        onChange={(event) => onDescriptionChange(latinNameOnly ? event.target.value.replace(/[^a-zA-Z0-9 ,.!?'\-\t\n]/g, '') : event.target.value)}
        onKeyDown={(event) => {
          if (!latinNameOnly || event.key !== 'Tab') return
          event.preventDefault()
          const input = event.currentTarget
          const start = input.selectionStart
          const end = input.selectionEnd
          const next = `${description.slice(0, start)}\t${description.slice(end)}`
          onDescriptionChange(next)
          requestAnimationFrame(() => {
            input.selectionStart = start + 1
            input.selectionEnd = start + 1
          })
        }}
        placeholder="Введите описание"
        rows={4}
      />
    </div>
  )
}

export default TextForm
