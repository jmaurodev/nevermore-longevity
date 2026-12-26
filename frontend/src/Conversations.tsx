import { useEffect, useEffectEvent, useLayoutEffect, useRef, useState, type Ref } from 'react'
import { flushSync } from 'react-dom'
import { ArrowLeftIcon, CircleAlertIcon, MessagesSquareIcon } from 'lucide-react'
import {
  audioUrl,
  getConversation,
  getConversations,
  type ConversationEntry,
  type ConversationSummary,
} from './api'
import { dayLabel, shortDate, timeOfDay } from './dates'
import { LinkedText } from './LinkedText'
import { isRecord, isString, isTextOrNull, useSaved } from './uiState'
import { Alert, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia } from '@/components/ui/empty'
import { Input } from '@/components/ui/input'
import { cn } from '@/utils/utils'

const messageOf = (error: unknown) => (error instanceof Error ? error.message : String(error))
const nameOf = (contact: string) => (contact === 'self' ? 'You' : `+${contact}`)
const timeOf = (seconds: number) => new Date(seconds * 1000)

/** Finds a number however it is typed, such as "+55 (21) 5555". */
function matches(contact: string, query: string) {
  const wanted = query.toLowerCase().replace(/[\s()+.-]/g, '')
  return nameOf(contact).toLowerCase().includes(wanted)
}

/**
 * The contacts beside the open conversation. Narrow screens show one of the two at a time.
 * `version` changes when there are new messages or replies.
 */
export function Conversations({ version }: { version: number }) {
  const [selected, onSelect] = useSaved<string | null>('conversations.open', null, isTextOrNull)
  const [conversations, setConversations] = useState<ConversationSummary[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const list = useRef<HTMLDivElement>(null)
  const back = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    let active = true
    getConversations().then(
      (next) => {
        if (!active) return
        setConversations(next)
        setError(null)
      },
      (e) => active && setError(messageOf(e)),
    )
    return () => {
      active = false
    }
  }, [version])

  // Keyboard focus follows the part that is on screen. On wide screens the back button is
  // hidden, so focusing it does nothing and focus stays in the list.
  const open = (contact: string) => {
    flushSync(() => onSelect(contact))
    back.current?.focus()
  }
  const close = () => {
    const button = list.current?.querySelector<HTMLElement>('[aria-current="true"]')
    flushSync(() => onSelect(null))
    button?.focus()
  }

  const current = conversations?.find(({ contact }) => contact === selected)

  return (
    <section aria-label="Conversations" className="grid gap-4">
      {error && <Problem text={error} />}
      {!conversations && !error && <p className="text-muted-foreground">Loading</p>}
      {conversations?.length === 0 && (
        <Card>
          <Hint text="Conversations will appear here, one per contact." />
        </Card>
      )}
      {conversations && conversations.length > 0 && (
        <Card className="grid h-[calc(100dvh-5.5rem)] min-h-96 grid-cols-[minmax(0,1fr)] grid-rows-[minmax(0,1fr)] gap-0 py-0 lg:h-[calc(100dvh-3rem)] md:grid-cols-[18rem_minmax(0,1fr)] lg:grid-cols-[22rem_minmax(0,1fr)]">
          <ContactList
            ref={list}
            conversations={conversations}
            selected={selected}
            onOpen={open}
            className={cn(current && 'max-md:hidden')}
          />
          {current ? (
            <Conversation
              key={current.contact}
              contact={current.contact}
              count={current.count}
              back={back}
              onClose={close}
            />
          ) : (
            <div className="flex max-md:hidden">
              <Hint text="Choose a conversation to read it." />
            </div>
          )}
        </Card>
      )}
    </section>
  )
}

function Hint({ text }: { text: string }) {
  return (
    <Empty>
      <EmptyHeader>
        <EmptyMedia variant="icon">
          <MessagesSquareIcon />
        </EmptyMedia>
        <EmptyDescription>{text}</EmptyDescription>
      </EmptyHeader>
    </Empty>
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

function ContactList({
  ref,
  conversations,
  selected,
  onOpen,
  className,
}: {
  ref: Ref<HTMLDivElement>
  conversations: ConversationSummary[]
  selected: string | null
  onOpen: (contact: string) => void
  className?: string
}) {
  const [query, setQuery] = useSaved('conversations.search', '', isString)
  const found = conversations.filter(({ contact }) => matches(contact, query))
  return (
    <div ref={ref} className={cn('flex min-h-0 flex-col md:border-r', className)}>
      <div className="border-b p-3">
        <Input
          type="search"
          aria-label="Search contacts"
          placeholder="Search contacts"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      </div>
      <p role="status" className={cn(found.length === 0 && 'p-4 text-muted-foreground')}>
        {found.length === 0 && 'No contact matches.'}
      </p>
      {/* Positioned, or the text for screen readers inside would make the whole page longer. */}
      <ul className="relative min-h-0 flex-1 overflow-y-auto">
        {found.map(({ contact, count, last_at, preview }) => {
          const last = timeOf(last_at)
          return (
            <li key={contact} className="border-b last:border-b-0">
              <button
                type="button"
                aria-current={contact === selected}
                onClick={() => onOpen(contact)}
                className="grid w-full cursor-pointer grid-cols-[minmax(0,1fr)] gap-1 px-4 py-3 text-left outline-none hover:bg-muted/60 focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:ring-inset aria-[current=true]:bg-secondary aria-[current=true]:text-secondary-foreground"
              >
                <span className="flex items-baseline justify-between gap-3">
                  <span className="truncate text-base font-medium">{nameOf(contact)}</span>
                  <time
                    className="shrink-0 text-xs text-muted-foreground"
                    dateTime={last.toISOString()}
                  >
                    {shortDate(last)}
                  </time>
                </span>
                <span className="flex items-baseline justify-between gap-3 text-muted-foreground">
                  <span dir="auto" className="min-w-0 truncate">
                    {preview || 'Voice message'}
                  </span>
                  <span className="shrink-0 text-xs tabular-nums">
                    {count}
                    <span className="sr-only"> {count === 1 ? 'message' : 'messages'}</span>
                  </span>
                </span>
              </button>
            </li>
          )
        })}
      </ul>
    </div>
  )
}

/** The first message on screen, and how far below the upper edge it begins. */
interface Place {
  entry: string
  offset: number
}

const NOWHERE: Record<string, Place> = {}
const isPlaces = (value: unknown): value is Record<string, Place> =>
  isRecord(value) &&
  Object.values(value).every(
    (place) => isRecord(place) && isString(place.entry) && typeof place.offset === 'number',
  )
const keyOf = (entry: ConversationEntry) => `${entry.from_bot ? 'reply' : 'message'}-${entry.id}`

function findPlace(list: HTMLElement): Place | null {
  const { top } = list.getBoundingClientRect()
  for (const item of list.querySelectorAll<HTMLElement>('[data-entry]')) {
    const box = item.getBoundingClientRect()
    if (box.bottom > top) return { entry: item.dataset.entry!, offset: Math.round(box.top - top) }
  }
  return null
}

/** Splits the entries, which are in order, into one group per day. */
function byDay(entries: ConversationEntry[]) {
  const days: { key: string; date: Date; entries: ConversationEntry[] }[] = []
  for (const entry of entries) {
    const date = timeOf(entry.at)
    const key = date.toDateString()
    const day = days.at(-1)
    if (day?.key === key) day.entries.push(entry)
    else days.push({ key, date, entries: [entry] })
  }
  return days
}

function Conversation({
  contact,
  count,
  back,
  onClose,
}: {
  contact: string
  count: number
  back: Ref<HTMLButtonElement>
  onClose: () => void
}) {
  const [entries, setEntries] = useState<ConversationEntry[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const list = useRef<HTMLDivElement>(null)
  // Follow new messages, unless the reader has scrolled up to older ones.
  const atEnd = useRef(true)
  // Where the reader was the last time. Without an entry, at the end.
  const [places, setPlaces] = useSaved('conversations.scroll', NOWHERE, isPlaces)
  const restored = useRef(false)
  const saving = useRef<number>(undefined)
  useEffect(() => () => window.clearTimeout(saving.current), [])

  // The count changes with every message and reply.
  useEffect(() => {
    let active = true
    getConversation(contact).then(
      (next) => {
        if (!active) return
        setEntries(next)
        setError(null)
      },
      (e) => active && setError(messageOf(e)),
    )
    return () => {
      active = false
    }
  }, [contact, count])

  const savePlace = () => {
    if (!list.current) return
    const { [contact]: _, ...others } = places
    const place = atEnd.current ? null : findPlace(list.current)
    setPlaces(place ? { ...others, [contact]: place } : others)
  }

  const showPlace = useEffectEvent((element: HTMLElement) => {
    const place = places[contact]
    const item = place && element.querySelector(`[data-entry="${CSS.escape(place.entry)}"]`)
    if (!item) return
    atEnd.current = false
    const { top } = element.getBoundingClientRect()
    element.scrollTop += item.getBoundingClientRect().top - top - place.offset
  })

  useLayoutEffect(() => {
    if (!list.current || !entries) return
    if (!restored.current) {
      restored.current = true
      showPlace(list.current)
    }
    if (atEnd.current) list.current.scrollTop = list.current.scrollHeight
  }, [entries])

  return (
    <div className="flex min-h-0 min-w-0 flex-col">
      <div className="flex min-h-[4.25rem] items-center gap-2 border-b px-3 md:px-6">
        <Button
          ref={back}
          type="button"
          variant="ghost"
          size="icon"
          className="size-11 md:hidden"
          aria-label="Back to contacts"
          onClick={onClose}
        >
          <ArrowLeftIcon />
        </Button>
        <div className="min-w-0">
          <h2 className="truncate text-base font-medium">{nameOf(contact)}</h2>
          <p className="text-xs text-muted-foreground">
            {count} {count === 1 ? 'message' : 'messages'}
          </p>
        </div>
      </div>
      <div
        ref={list}
        role="region"
        aria-label={`Conversation with ${nameOf(contact)}`}
        tabIndex={0}
        onScroll={({ currentTarget: e }) => {
          atEnd.current = e.scrollHeight - e.scrollTop - e.clientHeight < 40
          window.clearTimeout(saving.current)
          saving.current = window.setTimeout(savePlace, 150)
        }}
        className="relative min-h-0 flex-1 overflow-y-auto p-4 outline-none focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:ring-inset md:px-6"
      >
        {error && <Problem text={error} />}
        {!entries && !error && <p className="text-muted-foreground">Loading</p>}
        {entries && entries.length < count && (
          <p className="pb-4 text-center text-xs text-muted-foreground">
            Showing the latest {entries.length} messages.
          </p>
        )}
        <div className="grid gap-6">
          {entries &&
            byDay(entries).map((day) => (
              <section key={day.key} className="grid gap-3">
                <h3 className="justify-self-center rounded-full bg-muted px-3 py-1 text-xs font-medium text-muted-foreground">
                  {dayLabel(day.date)}
                </h3>
                <ul className="grid gap-2">
                  {day.entries.map((entry, index) => (
                    <Entry
                      key={keyOf(entry)}
                      entry={entry}
                      contact={contact}
                      first={day.entries[index - 1]?.from_bot !== entry.from_bot}
                    />
                  ))}
                </ul>
              </section>
            ))}
        </div>
      </div>
    </div>
  )
}

/** `first` marks the first of several messages in a row from the same side. */
function Entry({
  entry,
  contact,
  first,
}: {
  entry: ConversationEntry
  contact: string
  first: boolean
}) {
  const at = timeOf(entry.at)
  const translated = !entry.from_bot && entry.english && entry.english !== entry.text
  return (
    <li
      data-entry={keyOf(entry)}
      className={cn(
        'grid w-fit max-w-[85%] gap-1.5 rounded-xl px-4 py-2.5 wrap-anywhere lg:max-w-[min(75%,48rem)]',
        entry.from_bot
          ? 'justify-self-end rounded-br-sm bg-secondary text-secondary-foreground'
          : 'rounded-bl-sm bg-muted',
      )}
    >
      <span className={cn('text-xs font-medium opacity-80', !first && 'sr-only')}>
        {entry.from_bot ? 'Nevermore' : nameOf(contact)}
      </span>
      {entry.has_audio && (
        <audio
          controls
          preload="metadata"
          src={audioUrl(entry.id)}
          aria-label={`Voice message from ${nameOf(contact)}`}
          className="w-72 max-w-full"
        />
      )}
      {entry.text && (
        <p dir="auto" className="leading-relaxed whitespace-pre-wrap">
          <LinkedText text={entry.text} />
        </p>
      )}
      {translated && (
        <p className="border-t pt-1.5 leading-relaxed whitespace-pre-wrap text-muted-foreground">
          <span className="font-medium">In English: </span>
          <LinkedText text={entry.english ?? ''} />
        </p>
      )}
      <time className="justify-self-end text-xs opacity-80" dateTime={at.toISOString()}>
        {timeOfDay(at)}
      </time>
    </li>
  )
}
