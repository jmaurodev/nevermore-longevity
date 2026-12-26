import { useEffect, useState, type ReactNode } from 'react'
import { CircleAlertIcon } from 'lucide-react'
import { getSystem, type CacheDay, type QueueItem, type SystemStatus } from './api'
import { DataTable, type Column } from './DataTable'
import { dayLabel, shortDate, timeOfDay } from './dates'
import { Alert, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { cn } from '@/utils/utils'

const CARD = '[--card-spacing:--spacing(5)] sm:[--card-spacing:--spacing(6)]'

/** `version` changes when a message was queued, started or finished, or the cache was used. */
function useSystem(version: number) {
  const [system, setSystem] = useState<SystemStatus | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    let active = true
    getSystem().then(
      (next) => {
        if (!active) return
        setSystem(next)
        setError(null)
      },
      (e) => active && setError(e instanceof Error ? e.message : String(e)),
    )
    return () => {
      active = false
    }
  }, [version])
  return { system, error }
}

function Page({
  title,
  description,
  error,
  loading,
  children,
}: {
  title: string
  description: string
  error: string | null
  loading: boolean
  children: ReactNode
}) {
  return (
    <Card className={CARD} role="region" aria-label={title}>
      <CardHeader>
        <CardTitle>
          <h2>{title}</h2>
        </CardTitle>
        <CardDescription>{description}</CardDescription>
      </CardHeader>
      <CardContent className="grid grid-cols-[minmax(0,1fr)] gap-6">
        {error && <Problem text={error} />}
        {loading && !error && <p className="text-muted-foreground">Loading</p>}
        {children}
      </CardContent>
    </Card>
  )
}

function Problem({ text }: { text: string }) {
  return (
    <Alert variant="destructive" className="border-destructive/40">
      <CircleAlertIcon />
      <AlertTitle>{text}</AlertTitle>
    </Alert>
  )
}

function Tiles({ tiles }: { tiles: [label: string, value: string][] }) {
  return (
    <dl className="grid grid-cols-2 gap-3 md:grid-cols-4">
      {tiles.map(([label, value]) => (
        <div key={label} className="flex flex-col-reverse justify-end gap-0.5 rounded-lg border p-3 sm:p-4">
          <dt className="text-xs text-muted-foreground">{label}</dt>
          <dd className="text-2xl font-semibold">{value}</dd>
        </div>
      ))}
    </dl>
  )
}

// At noon, or the day before would show west of Greenwich.
const dateOf = (day: string) => new Date(`${day}T12:00:00`)
const percent = (part: number, whole: number) =>
  whole ? `${Math.round((100 * part) / whole)}%` : '–'

const CACHE_COLUMNS: Column<CacheDay>[] = [
  { id: 'day', label: 'Day', cell: ({ day }) => shortDay(day), sortBy: ({ day }) => day },
  { id: 'hit', label: 'Hits', cell: ({ hit }) => hit, sortBy: ({ hit }) => hit, numeric: true },
  { id: 'miss', label: 'Misses', cell: ({ miss }) => miss, sortBy: ({ miss }) => miss, numeric: true },
  {
    id: 'rate',
    label: 'Hit rate',
    cell: ({ hit, miss }) => percent(hit, hit + miss),
    sortBy: ({ hit, miss }) => (hit + miss ? hit / (hit + miss) : -1),
    numeric: true,
  },
  {
    id: 'skipped',
    label: 'Not cacheable',
    cell: ({ skipped }) => skipped,
    sortBy: ({ skipped }) => skipped,
    numeric: true,
  },
  {
    id: 'unavailable',
    label: 'Redis down',
    cell: ({ unavailable }) => unavailable,
    sortBy: ({ unavailable }) => unavailable,
    numeric: true,
    optional: true,
  },
]

function shortDay(day: string) {
  const date = dateOf(day)
  return dayLabel(date) === 'Today' ? 'Today' : shortDate(date)
}

export function CachePage({ version }: { version: number }) {
  const { system, error } = useSystem(version)
  const cache = system?.cache
  const sum = (part: 'hit' | 'miss' | 'skipped') =>
    cache?.days.reduce((total, day) => total + day[part], 0) ?? 0
  const [hits, misses] = [sum('hit'), sum('miss')]
  return (
    <Page
      title="Answer cache"
      description="A hit is a repeated question that got its stored answer. A miss had to be looked up. The last 14 days."
      error={error}
      loading={!cache}
    >
      {cache && (
        <>
          {!cache.enabled && <Problem text="The cache is off, because REDIS_URL is not set." />}
          {cache.enabled && !cache.available && (
            <Problem text="Redis cannot be reached. Every question is looked up meanwhile." />
          )}
          <Tiles
            tiles={[
              ['Hit rate', percent(hits, hits + misses)],
              ['Hits', hits.toLocaleString()],
              ['Misses', misses.toLocaleString()],
              ['Answers stored now', cache.entries?.toLocaleString() ?? '–'],
            ]}
          />
          <CacheChart days={cache.days} />
          <DataTable
            name="cache"
            caption="Per day"
            columns={CACHE_COLUMNS}
            rows={cache.days.filter((d) => d.hit + d.miss + d.skipped + d.unavailable > 0)}
            rowKey={({ day }) => day}
            defaultSort={{ column: 'day', descending: true }}
            empty="Nothing was counted yet. Counting starts with the next message."
          />
        </>
      )}
    </Page>
  )
}

/** Hits and misses per day, stacked. The table below it has the same numbers. */
function CacheChart({ days }: { days: CacheDay[] }) {
  const [shown, setShown] = useState<string | null>(null)
  const most = Math.max(...days.map(({ hit, miss }) => hit + miss))
  if (most === 0) return null
  const day = days.find((item) => item.day === shown)
  return (
    <figure className="grid gap-3">
      <figcaption className="flex flex-wrap items-center justify-between gap-x-6 gap-y-1">
        <span className="font-medium">Questions per day</span>
        <span className="flex gap-4 text-xs text-muted-foreground">
          <span className="flex items-center gap-1.5">
            <span className="size-2.5 rounded-[3px] bg-chart-hit" /> Hits
          </span>
          <span className="flex items-center gap-1.5">
            <span className="size-2.5 rounded-[3px] bg-chart-miss" /> Misses
          </span>
        </span>
      </figcaption>
      <div className="flex gap-2">
        <div
          aria-hidden
          className="flex h-40 flex-col justify-between text-right text-xs leading-none text-muted-foreground tabular-nums"
        >
          <span>{most}</span>
          <span>0</span>
        </div>
        <ul className="flex h-40 min-w-0 flex-1 border-t border-b" onPointerLeave={() => setShown(null)}>
          {days.map(({ day, hit, miss }) => (
            // The whole column reacts, not only the bar.
            <li
              key={day}
              tabIndex={0}
              aria-label={`${dayLabel(dateOf(day))}: ${hit} hits, ${miss} misses`}
              onPointerEnter={() => setShown(day)}
              onPointerDown={() => setShown(day)}
              onFocus={() => setShown(day)}
              onBlur={() => setShown(null)}
              className={cn(
                'flex h-full min-w-0 flex-1 flex-col items-center justify-end gap-0.5 rounded-t-sm outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset',
                shown === day && 'bg-muted',
              )}
            >
              {miss > 0 && (
                <span
                  className="w-3/5 max-w-6 shrink rounded-t-[4px] bg-chart-miss"
                  style={{ height: `${(100 * miss) / most}%` }}
                />
              )}
              {hit > 0 && (
                <span
                  className={cn('w-3/5 max-w-6 shrink bg-chart-hit', miss === 0 && 'rounded-t-[4px]')}
                  style={{ height: `${(100 * hit) / most}%` }}
                />
              )}
            </li>
          ))}
        </ul>
      </div>
      {/* In a fixed place, so that a finger does not cover it. */}
      <p className="flex min-h-5 flex-wrap justify-between gap-x-4 text-xs text-muted-foreground">
        {day ? (
          <span className="text-foreground">
            {dayLabel(dateOf(day.day))}: {day.hit} {day.hit === 1 ? 'hit' : 'hits'}, {day.miss}{' '}
            {day.miss === 1 ? 'miss' : 'misses'}
          </span>
        ) : (
          <>
            <span>{shortDay(days[0].day)}</span>
            <span>Today</span>
          </>
        )}
      </p>
    </figure>
  )
}

function duration(seconds: number) {
  const whole = Math.max(0, Math.round(seconds))
  return whole < 60 ? `${whole} s` : `${Math.floor(whole / 60)} min ${whole % 60} s`
}

type Waiting = QueueItem & { position: number; waited: number }

const QUEUE_COLUMNS: Column<Waiting>[] = [
  {
    id: 'position',
    label: 'Order',
    cell: ({ position }) => position,
    sortBy: ({ position }) => position,
    numeric: true,
  },
  {
    id: 'contact',
    label: 'Contact',
    cell: ({ contact }) => (contact === 'self' ? 'You' : `+${contact}`),
    sortBy: ({ contact }) => contact,
  },
  {
    id: 'state',
    label: 'State',
    cell: ({ working }) => (
      <Badge variant={working ? 'default' : 'secondary'}>{working ? 'Answering' : 'Waiting'}</Badge>
    ),
    sortBy: ({ working }) => (working ? 0 : 1),
  },
  {
    id: 'accepted_at',
    label: 'Arrived',
    cell: ({ accepted_at }) => timeOfDay(new Date(accepted_at * 1000)),
    sortBy: ({ accepted_at }) => accepted_at,
  },
  {
    id: 'waited',
    label: 'Since then',
    cell: ({ waited }) => duration(waited),
    sortBy: ({ waited }) => waited,
    numeric: true,
  },
]

export function QueuePage({ version }: { version: number }) {
  const { system, error } = useSystem(version)
  const queue = system?.queue
  const busy = Boolean(queue?.items.length)
  const [now, setNow] = useState(() => Date.now() / 1000)
  useEffect(() => {
    if (!busy) return
    const timer = window.setInterval(() => setNow(Date.now() / 1000), 1000)
    return () => window.clearInterval(timer)
  }, [busy])

  const rows = queue?.items.map((item, index) => ({
    ...item,
    position: index + 1,
    waited: now - item.accepted_at,
  }))
  const working = queue?.items.filter((item) => item.working).length ?? 0
  const waiting = (queue?.items.length ?? 0) - working + (queue?.stored ?? 0)
  return (
    <Page
      title="Message queue"
      description="In each chat, the first message to arrive is the first to be answered. Different chats do not wait for each other."
      error={error}
      loading={!queue}
    >
      {queue && rows && (
        <>
          {!queue.enabled && (
            <Problem text="The queue is off, because RABBITMQ_URL is not set. Messages are answered as they come." />
          )}
          {queue.enabled && !queue.connected && (
            <Problem text="RabbitMQ cannot be reached. Messages are answered without the queue meanwhile." />
          )}
          {queue.enabled && (
            <p className="text-muted-foreground">
              {queue.connected && 'RabbitMQ is connected. '}
              {queue.connected &&
                !queue.consuming &&
                'Messages wait until WhatsApp is connected again. '}
              Up to {queue.concurrency} chats are answered at the same time.
            </p>
          )}
          <Tiles
            tiles={[
              ['Waiting', waiting.toLocaleString()],
              ['Being answered', working.toLocaleString()],
              ['Finished in 24 hours', queue.finished.toLocaleString()],
              [
                'Average time to answer',
                queue.average_seconds === null ? '–' : duration(queue.average_seconds),
              ],
            ]}
          />
          <DataTable
            name="queue"
            caption="In the queue now"
            columns={QUEUE_COLUMNS}
            rows={rows}
            rowKey={({ position, contact, accepted_at }) => `${accepted_at}-${contact}-${position}`}
            defaultSort={{ column: 'position', descending: false }}
            empty="The queue is empty."
          />
        </>
      )}
    </Page>
  )
}
