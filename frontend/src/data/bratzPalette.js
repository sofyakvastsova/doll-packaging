export const BRATZ_COLOR_ZONES = [
  { id: 'text', label: 'Цвет текста', sourceColor: '#833F91', defaultColor: '#8D3A95' },
  { id: 'background1', label: 'Цвет фона 1', sourceColor: '#FFF4DF', defaultColor: '#FFF4DD' },
  { id: 'background2', label: 'Цвет фона 2', sourceColor: '#F7EAFF', defaultColor: '#FAE9FF' },
  { id: 'decoration1', label: 'Декоративные элементы 1', sourceColor: '#F5D596', defaultColor: '#FBD48D' },
  { id: 'decoration2', label: 'Декоративные элементы 2', sourceColor: '#E6B6F0', defaultColor: '#EEB4F4' },
]

export const DEFAULT_BRATZ_COLORS = Object.fromEntries(
  BRATZ_COLOR_ZONES.map(({ id, defaultColor }) => [id, defaultColor]),
)

const COLOR_SHEETS = new Set(['sheet20', 'sheet21', 'sheet24', 'sheet25'])

export function createBratzSvg(svgSource, sheetId, colors = {}) {
  if (!COLOR_SHEETS.has(sheetId)) return svgSource

  const document = new DOMParser().parseFromString(svgSource, 'image/svg+xml')
  if (document.querySelector('parsererror')) return svgSource

  const sourceZones = new Map()
  BRATZ_COLOR_ZONES.forEach((zone) => {
    sourceZones.set(zone.sourceColor.toUpperCase(), zone)
    sourceZones.set(zone.defaultColor.toUpperCase(), zone)
  })
  document.querySelectorAll('[fill], [stroke]').forEach((element) => {
    if (element.closest('defs, clipPath, mask')) return
    for (const attribute of ['fill', 'stroke']) {
      const zone = sourceZones.get(element.getAttribute(attribute)?.toUpperCase())
      if (zone) element.setAttribute(attribute, colors[zone.id] || zone.defaultColor)
    }
  })
  return new XMLSerializer().serializeToString(document.documentElement)
}