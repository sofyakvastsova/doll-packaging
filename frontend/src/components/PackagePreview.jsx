import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import '@fontsource/lobster/latin-400.css'
import '@fontsource/pirata-one/latin-400.css'
import { createMonsterHighSvg, monsterHighSheets } from '../data/monsterHighPalette'
import { createBratzSvg } from '../data/bratzPalette'
import bratzSheet20 from '../../../templates/bratz/A4 - 20.svg?url'
import bratzSheet21 from '../../../templates/bratz/A4 - 21.svg?url'
import bratzSheet24 from '../../../templates/bratz/A4 - 24.svg?url'
import bratzSheet25 from '../../../templates/bratz/A4 - 25.svg?url'
import bratzBlister from '../../../templates/bratz/блитсер.svg?url'
import monsterHighLogo1 from '../../../templates/monster-high/Monster-High-Logo.png'
import monsterHighLogo2 from '../../../templates/monster-high/Monster-high-logo2.png'

const bratzSheets = [
  { name: 'Лист 1', id: 'sheet20', url: bratzSheet20 },
  { name: 'Лист 2', id: 'sheet21', url: bratzSheet21 },
  { name: 'Лист 3', id: 'sheet24', url: bratzSheet24 },
  { name: 'Лист 4', id: 'sheet25', url: bratzSheet25 },
  { name: 'Блистер', url: bratzBlister },
]

function PackagePreview({
  packagingType,
  accentColor,
  dollImage,
  bratzColors,
  dollName,
  description,
}) {
  const [monsterHighSvgSources, setMonsterHighSvgSources] = useState([])
  const [bratzSvgSources, setBratzSvgSources] = useState({})
  const nameAreaRef = useRef(null)
  const nameLayerRef = useRef(null)
  const nameTextRef = useRef(null)
  const bratzName = dollName?.replace(/[^a-zA-Z ]/g, '').trim().toUpperCase() || ''

  useLayoutEffect(() => {
    const area = nameAreaRef.current
    const layer = nameLayerRef.current
    const text = nameTextRef.current
    if (!area || !layer || !text || !bratzName) return

    let active = true
    const fitName = () => {
      if (!active) return
      const areaRect = area.getBoundingClientRect()
      const layerRect = layer.getBoundingClientRect()
      const bounds = text.getBBox()
      if (!areaRect.width || !areaRect.height || !layerRect.width || !layerRect.height || !bounds.width || !bounds.height) return

      const scaleX = 595 / layerRect.width
      const scaleY = 842 / layerRect.height
      const left = (areaRect.left - layerRect.left) * scaleX
      const top = (areaRect.top - layerRect.top) * scaleY
      const width = areaRect.width * scaleX
      const height = areaRect.height * scaleY
      const padding = 3
      const scale = Math.min(1, Math.max(0, width - padding * 2) / bounds.width, Math.max(0, height - padding * 2) / bounds.height)
      const translateX = left + (width - bounds.width * scale) / 2 - bounds.x * scale
      const translateY = top + (height - bounds.height * scale) / 2 - bounds.y * scale
      text.setAttribute('transform', `translate(${translateX} ${translateY}) scale(${scale})`)
      text.style.visibility = 'visible'
    }

    fitName()
    const observer = new ResizeObserver(fitName)
    observer.observe(area)
    observer.observe(layer)
    document.fonts.ready.then(fitName)
    document.fonts.addEventListener('loadingdone', fitName)
    return () => {
      active = false
      observer.disconnect()
      document.fonts.removeEventListener('loadingdone', fitName)
    }
  }, [packagingType, bratzName])

  useEffect(() => {
    let active = true

    Promise.all(monsterHighSheets.map((url) => fetch(url).then((response) => {
      if (!response.ok) throw new Error('Не удалось загрузить шаблон')
      return response.text()
    })))
      .then((sources) => {
        if (active) setMonsterHighSvgSources(sources)
      })
      .catch(() => {
        if (active) setMonsterHighSvgSources(null)
      })

    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    let active = true
    Promise.all(bratzSheets.filter((sheet) => sheet.id).map(async (sheet) => {
      const response = await fetch(sheet.url)
      if (!response.ok) throw new Error('Не удалось загрузить шаблон')
      return [sheet.id, await response.text()]
    }))
      .then((sources) => { if (active) setBratzSvgSources(Object.fromEntries(sources)) })
      .catch(() => { if (active) setBratzSvgSources(null) })
    return () => { active = false }
  }, [])

  if (packagingType === 'monster-high') {
    return (
      <div className="package-preview package-preview--monster-high">
        {monsterHighSvgSources === null ? (
          <span className="template-loading" role="alert">Не удалось загрузить шаблон Monster High.</span>
        ) : monsterHighSvgSources.length === 0 ? (
          <span className="template-loading">Загрузка шаблона…</span>
        ) : (
          <div className="bratz-sheets" aria-label="Листы шаблона Monster High">
            {monsterHighSvgSources.map((source, index) => (
              <figure className="bratz-sheet" key={monsterHighSheets[index]}>
                <div className="monster-high-sheet">
                  <div className="monster-high-template" dangerouslySetInnerHTML={{ __html: createMonsterHighSvg(source, accentColor) }} />
                  {index === 1 && dollImage ? <img src={dollImage} alt="Кукла" className="monster-high-doll" /> : null}
                  {index === 0 ? <div className="monster-high-name-area monster-high-name-area--sheet-1" aria-label="Область имени на листе 1" /> : null}
                  {index === 1 ? <div className="monster-high-name-area monster-high-name-area--sheet-2" aria-label="Область имени на листе 2" /> : null}
                  {index === 1 ? <div className="monster-high-description-area" aria-label="Область описания на листе 2" /> : null}
                  {(index === 0 || index === 1 || index === 2) && (
                    <div className="monster-high-logo-overlay">
                      {index === 0 ? <img src={monsterHighLogo1} alt="Логотип Monster High" className="monster-high-logo monster-high-logo--sheet-1" /> : null}
                      {index === 2 ? <img src={monsterHighLogo1} alt="Логотип Monster High" className="monster-high-logo monster-high-logo--sheet-3" /> : null}
                      {index === 1 ? <img src={monsterHighLogo1} alt="Логотип Monster High" className="monster-high-logo monster-high-logo--sheet-2" /> : null}
                      {index === 1 ? <img src={monsterHighLogo2} alt="Логотип Monster High 2" className="monster-high-logo monster-high-logo--sheet-2-bottom" /> : null}
                    </div>
                  )}
                  {index === 0 && dollName ? (
                    <div className="monster-high-name-text monster-high-name-text--sheet-1">{dollName.replace(/[^a-zA-Z ]/g, '').trim()}</div>
                  ) : null}
                  {index === 1 && dollName ? (
                    <div className="monster-high-name-text monster-high-name-text--sheet-2">{dollName.replace(/[^a-zA-Z ]/g, '').trim()}</div>
                  ) : null}
                  {index === 1 && description ? (
                    <div className="monster-high-description-text">{description.replace(/[^a-zA-Z0-9 ,.!?'\-\n\t]/g, ' ').replace(/\t/g, '    ')}</div>
                  ) : null}
                </div>
                <figcaption>Лист {index + 1}</figcaption>
              </figure>
            ))}
          </div>
        )}
      </div>
    )
  }

  return (
    <div className="package-preview package-preview--bratz">
        {bratzSvgSources === null ? <span className="template-loading" role="alert">Не удалось загрузить цвета шаблона Bratz.</span> : null}
        <div className="bratz-sheets" aria-label="Листы шаблона Bratz">
          {bratzSheets.map((sheet) => {
            const source = bratzSvgSources?.[sheet.id]
            const url = source
              ? `data:image/svg+xml;charset=utf-8,${encodeURIComponent(createBratzSvg(source, sheet.id, bratzColors))}`
              : sheet.url
            return (
            <figure className="bratz-sheet" key={sheet.name}>
              {sheet.id === 'sheet20' || sheet.id === 'sheet21' ? (
                <div className="bratz-sheet-art">
                  <img className="bratz-sheet-background" src={url} alt={`Bratz: ${sheet.name}`} />
                  {dollImage ? <img src={dollImage} alt="Кукла" className={sheet.id === 'sheet20' ? 'bratz-doll-half' : 'bratz-doll'} /> : null}
                  {sheet.id === 'sheet21' ? <div ref={nameAreaRef} className="bratz-name-area" aria-hidden="true" /> : null}
                  {sheet.id === 'sheet21' && bratzName ? (
                    <svg ref={nameLayerRef} className="bratz-name-layer" viewBox="0 0 595 842" aria-label="Имя на упаковке">
                      <text ref={nameTextRef} className="bratz-name-text" x="0" y="0" textAnchor="start" style={{ stroke: bratzColors?.text || '#8D3A95' }}>
                        {bratzName}
                      </text>
                    </svg>
                  ) : null}
                  {sheet.id === 'sheet21' && description ? (
                    <svg className="bratz-description-layer" viewBox="0 0 595 842" aria-label="History text">
                      {(() => {
                        const latinDescription = description
                          .replace(/\t/g, '    ')
                          .replace(/[^a-zA-Z0-9 ,.!?'\-\n ]/g, ' ')
                          .replace(/[ ]+/g, ' ')
                          .trim()
                        const maxChars = 24
                        const lines = []
                        for (const sourceLine of latinDescription.split('\n')) {
                          const words = sourceLine.split(' ').filter(Boolean)
                          let line = ''
                          for (const word of words) {
                            const candidate = line ? `${line} ${word}` : word
                            if (candidate.length <= maxChars) line = candidate
                            else {
                              if (line) lines.push(line)
                              line = word
                            }
                          }
                          if (line) lines.push(line)
                          else lines.push('')
                        }
                        return lines.slice(0, 9).map((textLine, lineIndex) => (
                          <text
                            key={`${textLine}-${lineIndex}`}
                            className="bratz-description-text"
                            x="59.5"
                            y={292.06 + lineIndex * 28}
                            style={{ fill: bratzColors?.text || '#8D3A95' }}
                          >
                            {textLine}
                          </text>
                        ))
                      })()}
                    </svg>
                  ) : null}
                </div>
              ) : (
                <img src={url} alt={`Bratz: ${sheet.name}`} />
              )}
            </figure>
            )
          })}
        </div>
      </div>
  )
}

export default PackagePreview
