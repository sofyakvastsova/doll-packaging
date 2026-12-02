import { Fragment, useEffect, useState } from 'react'
import { BRATZ_COLOR_ZONES } from '../data/bratzPalette'

function HexField({ zone, color, onChange, onActivate }) {
  const [draft, setDraft] = useState(color)

  useEffect(() => {
    setDraft(color)
  }, [color])

  const normalized = draft.trim().replace(/^#/, '')
  const valid = /^[0-9a-fA-F]{6}$/.test(normalized)

  const handleChange = (event) => {
    const next = event.target.value
    setDraft(next)
    const hex = next.trim().replace(/^#/, '')
    if (/^[0-9a-fA-F]{6}$/.test(hex)) onChange(`#${hex.toUpperCase()}`)
  }

  return (
    <div className="bratz-color-field">
      <label htmlFor={`bratz-color-${zone.id}`}>{zone.label}</label>
      <input
        id={`bratz-color-${zone.id}`}
        value={draft}
        onChange={handleChange}
        onFocus={onActivate}
        aria-invalid={!valid}
        spellCheck={false}
        maxLength={7}
      />
    </div>
  )
}

export default function BratzColorPanel({ colors, onChange }) {
  const [activeZone, setActiveZone] = useState(BRATZ_COLOR_ZONES[0].id)
  const active = BRATZ_COLOR_ZONES.find((zone) => zone.id === activeZone)

  return (
    <div className="field-block">
      <div className="field-label">Цвета Bratz</div>
      <div className="bratz-color-grid" role="group" aria-label="Цвета Bratz">
        {BRATZ_COLOR_ZONES.map((zone) => (
          <Fragment key={zone.id}>
            <button
              type="button"
              className={`bratz-color-swatch${activeZone === zone.id ? ' bratz-color-swatch--active' : ''}`}
              style={{ backgroundColor: colors[zone.id] }}
              aria-label={zone.label}
              aria-pressed={activeZone === zone.id}
              title={zone.label}
              onClick={() => setActiveZone(zone.id)}
            />
            <HexField
              zone={zone}
              color={colors[zone.id]}
              onActivate={() => setActiveZone(zone.id)}
              onChange={(color) => onChange(zone.id, color)}
            />
          </Fragment>
        ))}
        <div className="bratz-color-picker">
          <label htmlFor="bratz-active-color">{active.label}</label>
          <input
            id="bratz-active-color"
            type="color"
            value={colors[activeZone]}
            onChange={(event) => onChange(activeZone, event.target.value.toUpperCase())}
            aria-label={`Выбор цвета: ${active.label}`}
          />
        </div>
      </div>
    </div>
  )
}