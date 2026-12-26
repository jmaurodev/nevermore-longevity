// Makes src/mapShapes.json from Natural Earth data (public domain). Only needed to change the map.
//
//   npm install --no-save d3-geo
//   node scripts/make-map.mjs countries.geojson states.geojson
//
// The two files are ne_50m_admin_0_countries and ne_50m_admin_1_states_provinces from
// https://github.com/nvkelso/natural-earth-vector/tree/master/geojson
import { readFileSync, writeFileSync } from 'node:fs'
import { geoArea, geoEqualEarth, geoMercator, geoPath } from 'd3-geo'

const STEP = 3

const read = (path) => JSON.parse(readFileSync(path, 'utf8')).features

// d3 takes the winding of a ring literally: the wrong way round means the rest of the globe.
function rewind(feature) {
  const { type, coordinates } = feature.geometry
  const polygons = (type === 'Polygon' ? [coordinates] : coordinates).map((rings) =>
    geoArea({ type: 'Polygon', coordinates: [rings[0]] }) > 2 * Math.PI
      ? rings.map((ring) => ring.toReversed())
      : rings,
  )
  return { ...feature, geometry: { type: 'MultiPolygon', coordinates: polygons } }
}

/** Writes a path with whole, relative steps, and without points too close to the last one. */
function outline(d) {
  return d
    .split('M')
    .slice(1)
    .map((ring) => {
      const points = ring
        .replace('Z', '')
        .split('L')
        .map((point) => point.split(',').map(Number))
      const kept = [points[0]]
      for (const point of points) {
        const last = kept.at(-1)
        if (Math.hypot(point[0] - last[0], point[1] - last[1]) >= STEP) kept.push(point)
      }
      // Too small for a shape of its own.
      if (kept.length < 3) return ''
      const steps = kept.slice(1).map(([x, y], i) => `${x - kept[i][0]},${y - kept[i][1]}`)
      return `M${kept[0]}l${steps.join(' ')}z`
    })
    .join('')
}

/** Whole units are fine enough at this size. Leaves out islands too small to see. */
function shape(feature, path, smallest) {
  const parts = feature.geometry.coordinates
    .map((coordinates) => ({ type: 'Polygon', coordinates }))
    .map((polygon) => ({ polygon, area: path.area(polygon) }))
    .sort((a, b) => b.area - a.area)
    .filter(({ area }, index) => index === 0 || area > smallest)
  const [main] = parts
  const [[left, top], [right, bottom]] = path.bounds(main.polygon)
  return {
    d: parts.map(({ polygon }) => outline(path(polygon) ?? '')).join(''),
    // The middle of the largest part, to mark places too small to click.
    x: Math.round((left + right) / 2),
    y: Math.round((top + bottom) / 2),
    size: Math.round(Math.max(right - left, bottom - top)),
  }
}

function map(features, projection, width, idOf, nameOf, smallest) {
  const all = { type: 'FeatureCollection', features }
  projection.fitWidth(width, all)
  const path = geoPath(projection).digits(0)
  const height = Math.ceil(path.bounds(all)[1][1])
  const found = features.map((f) => ({ id: idOf(f), name: nameOf(f), ...shape(f, path, smallest) }))
  // Some far islands have a shape of their own under the code of their country. Keep the country.
  const shapes = found
    .filter((a) => !a.id || !found.some((b) => b.id === a.id && b.size > a.size))
    // Small ones last, so that no neighbour covers them.
    .sort((a, b) => b.size - a.size)
  return { width, height, shapes }
}

const [countries, states] = process.argv.slice(2).map(read)
const country = ({ properties: p }) =>
  p.NAME === 'Kosovo' ? 'XK' : /^[A-Z]{2}$/.test(p.ISO_A2_EH) ? p.ISO_A2_EH : null
const world = map(
  countries.filter((f) => f.properties.NAME !== 'Antarctica').map(rewind),
  geoEqualEarth(),
  2000,
  country,
  (f) => f.properties.NAME,
  6,
)
const brazil = map(
  states.filter((f) => f.properties.iso_a2 === 'BR').map(rewind),
  geoMercator(),
  1000,
  (f) => f.properties.iso_3166_2,
  (f) => f.properties.name,
  6,
)
const out = new URL('../src/mapShapes.json', import.meta.url)
writeFileSync(out, JSON.stringify({ world, brazil }) + '\n')
console.log(world.shapes.length, 'countries,', brazil.shapes.length, 'states')
