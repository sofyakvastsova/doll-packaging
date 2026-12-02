import { BRATZ_COLOR_ZONES, DEFAULT_BRATZ_COLORS, createBratzSvg } from '../src/data/bratzPalette.js'
import sheet20 from '../../templates/bratz/A4 - 20.svg?raw'
import sheet21 from '../../templates/bratz/A4 - 21.svg?raw'
import sheet24 from '../../templates/bratz/A4 - 24.svg?raw'
import sheet25 from '../../templates/bratz/A4 - 25.svg?raw'

const sheets = { sheet20, sheet21, sheet24, sheet25 }
const parse = (source) => new DOMParser().parseFromString(source, 'image/svg+xml')
const assert = (condition, message) => { if (!condition) throw new Error(message) }
const summary = []

try {
  assert(BRATZ_COLOR_ZONES.length === 5, 'Expected exactly five zones')
  for (const [sheetId, source] of Object.entries(sheets)) {
    const original = [...parse(source).querySelectorAll('*')]
    const rendered = [...parse(createBratzSvg(source, sheetId, DEFAULT_BRATZ_COLORS)).querySelectorAll('*')]
    for (let index = 0; index < original.length; index += 1) {
      for (const attribute of ['fill', 'stroke']) {
        const oldValue = original[index].getAttribute(attribute)
        const zone = BRATZ_COLOR_ZONES.find(({ sourceColor }) => sourceColor === oldValue?.toUpperCase())
        const expected = zone && !original[index].closest('defs, clipPath, mask') ? zone.defaultColor : oldValue
        assert(rendered[index].getAttribute(attribute) === expected, `${sheetId}: incorrect default ${attribute}`)
      }
    }
  }
  for (const zone of BRATZ_COLOR_ZONES) {
    let changes = 0
    for (const [sheetId, source] of Object.entries(sheets)) {
      const baseline = parse(createBratzSvg(source, sheetId, DEFAULT_BRATZ_COLORS))
      const changed = parse(createBratzSvg(source, sheetId, { ...DEFAULT_BRATZ_COLORS, [zone.id]: '#123456' }))
      const before = [...baseline.querySelectorAll('*')]
      const after = [...changed.querySelectorAll('*')]
      assert(before.length === after.length, `${zone.id}: geometry changed`)
      for (let index = 0; index < before.length; index += 1) {
        const oldElement = before[index]
        const newElement = after[index]
        assert(oldElement.tagName === newElement.tagName, `${zone.id}: element changed`)
        assert(oldElement.getAttribute('d') === newElement.getAttribute('d'), `${zone.id}: path changed`)
        for (const attribute of ['fill', 'stroke']) {
          const oldValue = oldElement.getAttribute(attribute)
          const newValue = newElement.getAttribute(attribute)
          if (oldValue === zone.defaultColor && !oldElement.closest('defs, clipPath, mask')) {
            assert(newValue === '#123456', `${zone.id}: missed ${attribute}`)
            changes += 1
          } else {
            assert(newValue === oldValue, `${zone.id}: changed another zone or a definition`)
          }
        }
      }
    }
    assert(changes > 0, `${zone.id}: no SVG elements changed`)
    summary.push(`${zone.id}: ${changes} attributes`)
  }
  document.querySelector('#result').textContent = `PASS\n${summary.join('\n')}`
} catch (error) {
  document.querySelector('#result').textContent = `FAIL: ${error.message}`
  throw error
}