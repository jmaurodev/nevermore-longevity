import { useEffect, useState, type KeyboardEvent, type ReactNode } from 'react'
import { CircleAlertIcon, XIcon } from 'lucide-react'
import { getSearches, type Place, type Searches, type Term } from './api'
import { DataTable, type Column } from './DataTable'
import shapes from './mapShapes.json'
import { isTextOrNull, useSaved } from './uiState'
import { Alert, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { cn } from '@/utils/utils'

const CARD = '[--card-spacing:--spacing(5)] sm:[--card-spacing:--spacing(6)]'

const PERIODS = [
  [7, '7 days'],
  [30, '30 days'],
  [0, 'All time'],
] as const
type Days = (typeof PERIODS)[number][0]
const isDays = (value: unknown): value is Days => PERIODS.some(([days]) => days === value)

const MAPS = [
  ['world', 'World'],
  ['brazil', 'Brazil'],
] as const
type MapName = (typeof MAPS)[number][0]
const isMap = (value: unknown): value is MapName => MAPS.some(([name]) => name === value)

const states = new Map(shapes.brazil.shapes.map(({ id, name }) => [id, name]))
const countryNames = new Intl.DisplayNames('en', { type: 'region' })
const nameOf = (code: string) => states.get(code) ?? countryNames.of(code) ?? code
const count = (number: number, one: string, many: string) =>
  `${number.toLocaleString()} ${number === 1 ? one : many}`

// From rare to common. The classes are in index.css, as they differ in dark mode.
const HEAT = ['fill-heat-1', 'fill-heat-2', 'fill-heat-3', 'fill-heat-4', 'fill-heat-5']
const HEAT_BOXES = ['bg-heat-1', 'bg-heat-2', 'bg-heat-3', 'bg-heat-4', 'bg-heat-5']

/**
 * The upper limit of each colour. The steps grow by the same factor, or one busy country would
 * leave all others in the lightest colour.
 */
function limitsOf(most: number) {
  const limits = HEAT.map((_, index) => Math.ceil(most ** ((index + 1) / HEAT.length)))
  return [...new Set(limits)]
}

/** The colour of a number. With few different limits, the darkest colours are the ones used. */
const levelOf = (value: number, limits: number[]) =>
  HEAT.length - limits.length + limits.findIndex((limit) => value <= limit)

/** `version` changes when there are new messages. */
export function SearchesPage({ version }: { version: number }) {
  const [days, setDays] = useSaved<Days>('searches.days', 30, isDays)
  const [place, setPlace] = useSaved<string | null>('searches.place', null, isTextOrNull)
  const [map, setMap] = useSaved<MapName>('searches.map', 'world', isMap)
  // With what it was loaded for: the last numbers stay until the next ones arrive.
  const [loaded, setLoaded] = useState<{
    searches: Searches
    days: Days
    place: string | null
  } | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    getSearches(days, place).then(
      (next) => {
        if (!active) return
        setLoaded({ searches: next, days, place })
        setError(null)
      },
      (e) => active && setError(e instanceof Error ? e.message : String(e)),
    )
    return () => {
      active = false
    }
  }, [version, days, place])

  const toggle = (code: string) => setPlace(code === place ? null : code)
  const searches = loaded?.searches
  const outdated = loaded?.days !== days || loaded.place !== place
  const places = map === 'world' ? searches?.countries : searches?.states

  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <Choice label="Period" options={PERIODS} value={days} onChange={setDays} />
        {place && (
          <Button
            type="button"
            variant="secondary"
            className="h-10 px-3"
            onClick={() => setPlace(null)}
          >
            {nameOf(place)}
            <XIcon />
            <span className="sr-only">, show all places</span>
          </Button>
        )}
      </div>
      {error && (
        <Alert variant="destructive" className="border-destructive/40">
          <CircleAlertIcon />
          <AlertTitle>{error}</AlertTitle>
        </Alert>
      )}
      {!searches && !error && <p className="text-muted-foreground">Loading</p>}
      {loaded && searches && places && (
        <div
          aria-busy={outdated && !error}
          className={cn(
            'grid grid-cols-[minmax(0,1fr)] items-start gap-4 transition-opacity lg:gap-6 xl:grid-cols-[minmax(0,1fr)_28rem] xl:grid-rows-[auto_1fr]',
            outdated && 'opacity-60',
          )}
        >
          <Panel
            title="Where searches come from"
            description="By the prefix of the phone number: where it was issued, not where the person is."
          >
            <Choice label="Map" options={MAPS} value={map} onChange={setMap} />
            <HeatMap key={map} name={map} places={places} selected={place} onSelect={toggle} />
          </Panel>
          <Panel
            title="Most searched terms"
            className="xl:row-span-2"
            description={`${loaded.place ? nameOf(loaded.place) : 'Everywhere'}, ${count(searches.searches, 'search', 'searches')}. A term counts once per message.`}
          >
            <DataTable
              name="terms"
              caption="Terms"
              columns={TERM_COLUMNS}
              rows={searches.terms.map((term, index) => ({
                ...term,
                rank: index + 1,
                part: term.searches / searches.terms[0].searches,
              }))}
              rowKey={({ term }) => term}
              defaultSort={{ column: 'rank', descending: false }}
              empty="No searches in this period."
            />
          </Panel>
          <Panel title={map === 'world' ? 'Countries' : 'Brazilian states'}>
            <DataTable
              name={`places.${map}`}
              caption="Places"
              columns={placeColumns(map, place, toggle)}
              rows={places}
              rowKey={({ code }) => code}
              defaultSort={{ column: 'searches', descending: true }}
              empty="No searches in this period."
            />
            {searches.unplaced > 0 && (
              <p className="text-xs text-muted-foreground">
                {count(searches.unplaced, 'search', 'searches')} from numbers without a known country.
              </p>
            )}
          </Panel>
        </div>
      )}
    </>
  )
}

function Panel({
  title,
  description,
  className,
  children,
}: {
  title: string
  description?: string
  className?: string
  children: ReactNode
}) {
  return (
    <Card className={cn(CARD, className)} role="region" aria-label={title}>
      <CardHeader>
        <CardTitle>
          <h2>{title}</h2>
        </CardTitle>
        {description && <CardDescription>{description}</CardDescription>}
      </CardHeader>
      <CardContent className="grid grid-cols-[minmax(0,1fr)] gap-5">{children}</CardContent>
    </Card>
  )
}

function Choice<T extends string | number>({
  label,
  options,
  value,
  onChange,
}: {
  label: string
  options: readonly (readonly [T, string])[]
  value: T
  onChange: (value: T) => void
}) {
  return (
    <div role="group" aria-label={label} className="flex w-fit rounded-xl bg-muted p-1">
      {options.map(([option, name]) => (
        <button
          key={option}
          type="button"
          aria-pressed={option === value}
          onClick={() => onChange(option)}
          className="h-9 cursor-pointer rounded-lg px-3 text-sm font-medium text-muted-foreground outline-none hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50 aria-pressed:bg-card aria-pressed:text-foreground aria-pressed:shadow-sm"
        >
          {name}
        </button>
      ))}
    </div>
  )
}

/** Places smaller than this get a dot. It is larger on phones, where the map is small. */
const SMALL = 24
const DOT = '[r:32px] sm:[r:16px]'

/** Only places with searches can be chosen. The table below has the same numbers. */
function HeatMap({
  name,
  places,
  selected,
  onSelect,
}: {
  name: MapName
  places: Place[]
  selected: string | null
  onSelect: (code: string) => void
}) {
  const [pointed, setPointed] = useState<string | null>(null)
  const { width, height, shapes: outlines } = shapes[name]
  const byCode = new Map(places.map((place) => [place.code, place]))
  const limits = limitsOf(Math.max(1, ...places.map(({ searches }) => searches)))
  const shown = byCode.get(pointed ?? '') ?? byCode.get(selected ?? '')
  const chosen = outlines.find(({ id }) => id !== null && id === selected && byCode.has(id))

  return (
    <figure className="grid gap-3">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        role="group"
        aria-label={`Map of searches, ${name === 'world' ? 'by country' : 'by Brazilian state'}`}
        className={cn('h-auto w-full', name === 'brazil' && 'mx-auto max-w-xl')}
        onPointerLeave={() => setPointed(null)}
      >
        {outlines.map(({ id, name: label, d, x, y, size }) => {
          const place = id ? byCode.get(id) : undefined
          if (!place) {
            return (
              <path
                key={label}
                d={d}
                className="fill-heat-0 stroke-card"
                strokeWidth={1}
                vectorEffect="non-scaling-stroke"
                onPointerEnter={() => setPointed(null)}
              />
            )
          }
          const { code, searches, terms } = place
          return (
            <g
              key={label}
              role="button"
              tabIndex={0}
              aria-pressed={code === selected}
              aria-label={`${nameOf(code)}, ${count(searches, 'search', 'searches')}, mostly ${terms.join(', ')}`}
              className={cn(
                'cursor-pointer stroke-card outline-none hover:stroke-foreground focus-visible:stroke-ring',
                HEAT[levelOf(searches, limits)],
              )}
              strokeWidth={1}
              onPointerEnter={() => setPointed(code)}
              onFocus={() => setPointed(code)}
              onBlur={() => setPointed(null)}
              onClick={() => onSelect(code)}
              onKeyDown={(event: KeyboardEvent) => {
                if (event.key !== 'Enter' && event.key !== ' ') return
                event.preventDefault()
                onSelect(code)
              }}
            >
              <path d={d} vectorEffect="non-scaling-stroke" />
              {/* Too small to see or to hit on its own. */}
              {size < SMALL && (
                <circle cx={x} cy={y} className={DOT} vectorEffect="non-scaling-stroke" />
              )}
            </g>
          )
        })}
        {/* On top, so that no neighbour covers the outline. */}
        {chosen && (
          <g className="pointer-events-none fill-none stroke-foreground" strokeWidth={2}>
            <path d={chosen.d} vectorEffect="non-scaling-stroke" />
            {chosen.size < SMALL && (
              <circle
                cx={chosen.x}
                cy={chosen.y}
                className={DOT}
                vectorEffect="non-scaling-stroke"
              />
            )}
          </g>
        )}
      </svg>
      <figcaption className="flex flex-wrap items-start justify-between gap-x-6 gap-y-2 text-xs text-muted-foreground">
        {/* In a fixed place, so that a finger does not cover it. */}
        <span className="min-h-8 min-w-0 flex-1 basis-60">
          {shown ? (
            <>
              <span className="font-medium text-foreground">{nameOf(shown.code)}</span>:{' '}
              {count(shown.searches, 'search', 'searches')} from{' '}
              {count(shown.people, 'person', 'people')}. Mostly {shown.terms.join(', ')}.
            </>
          ) : places.length ? (
            'Choose a colored place to see its terms.'
          ) : (
            'No searches in this period.'
          )}
        </span>
        {places.length > 0 && <Legend limits={limits} />}
      </figcaption>
    </figure>
  )
}

function Legend({ limits }: { limits: number[] }) {
  return (
    <span className="flex flex-wrap gap-x-3 gap-y-1">
      <span className="sr-only">Searches by color:</span>
      {limits.map((limit, index) => {
        const from = index ? limits[index - 1] + 1 : 1
        return (
          <span key={limit} className="flex items-center gap-1.5 tabular-nums">
            <span
              className={cn('size-2.5 rounded-[3px]', HEAT_BOXES[levelOf(limit, limits)])}
            />
            {from === limit ? limit : `${from}–${limit}`}
          </span>
        )
      })}
    </span>
  )
}

const placeColumns = (
  map: MapName,
  selected: string | null,
  onSelect: (code: string) => void,
): Column<Place>[] => [
  {
    id: 'place',
    label: map === 'world' ? 'Country' : 'State',
    cell: ({ code }) => (
      <button
        type="button"
        aria-pressed={code === selected}
        onClick={() => onSelect(code)}
        className="cursor-pointer rounded-sm font-medium underline-offset-4 outline-none hover:underline focus-visible:ring-3 focus-visible:ring-ring/50 aria-pressed:text-primary aria-pressed:underline"
      >
        {nameOf(code)}
      </button>
    ),
    sortBy: ({ code }) => nameOf(code),
  },
  {
    id: 'searches',
    label: 'Searches',
    cell: ({ searches }) => searches.toLocaleString(),
    sortBy: ({ searches }) => searches,
    numeric: true,
  },
  {
    id: 'people',
    label: 'People',
    cell: ({ people }) => people.toLocaleString(),
    sortBy: ({ people }) => people,
    numeric: true,
  },
  { id: 'terms', label: 'Mostly about', cell: ({ terms }) => terms.join(', ') },
]

const TERM_COLUMNS: Column<Term & { rank: number; part: number }>[] = [
  { id: 'rank', label: '#', cell: ({ rank }) => rank, sortBy: ({ rank }) => rank, numeric: true },
  {
    id: 'term',
    label: 'Term',
    cell: ({ term, part }) => (
      <span className="grid min-w-32 gap-1">
        <span className="font-medium">{term}</span>
        {/* The number is in the next column. */}
        <span aria-hidden className="h-1 rounded-r-full bg-chart-hit" style={{ width: `${100 * part}%` }} />
      </span>
    ),
    sortBy: ({ term }) => term,
  },
  {
    id: 'searches',
    label: 'Searches',
    cell: ({ searches }) => searches.toLocaleString(),
    sortBy: ({ searches }) => searches,
    numeric: true,
  },
  {
    id: 'people',
    label: 'People',
    cell: ({ people }) => people.toLocaleString(),
    sortBy: ({ people }) => people,
    numeric: true,
  },
]
