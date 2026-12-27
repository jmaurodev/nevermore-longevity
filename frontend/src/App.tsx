import { useRef, useState, type FormEvent } from 'react'
import {
  BotIcon,
  CheckIcon,
  CircleAlertIcon,
  CloudIcon,
  DatabaseIcon,
  EarthIcon,
  LanguagesIcon,
  ListOrderedIcon,
  LoaderCircleIcon,
  MessagesSquareIcon,
  QrCodeIcon,
  RouteIcon,
  ScaleIcon,
  UnplugIcon,
} from 'lucide-react'
import { useAccount } from './account'
import {
  audioUrl,
  getMessages,
  getSettings,
  getStatus,
  saveSettings,
  startBot,
  stopBot,
  type IncomingMessage,
  type Settings,
  type State,
  type Status,
} from './api'
import { Conversations } from './Conversations'
import { DisputesPage } from './Disputes'
import { useServerEvents } from './events'
import { HowItWorksPage } from './HowItWorks'
import { Layout, type Condition } from './Layout'
import { LinkedText } from './LinkedText'
import { ProfilePage } from './Profile'
import { SearchesPage } from './Searches'
import { CachePage, QueuePage } from './System'
import { isRecord, isString, useSaved } from './uiState'
import { usePageScroll } from './usePageScroll'
import { WordCloud } from './WordCloud'
import { Alert, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardFooter, CardHeader, CardTitle } from '@/components/ui/card'
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia } from '@/components/ui/empty'
import {
  Field,
  FieldContent,
  FieldDescription,
  FieldError,
  FieldGroup,
  FieldLabel,
  FieldTitle,
} from '@/components/ui/field'
import { Switch } from '@/components/ui/switch'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/utils/utils'

const STATE_LABELS: Record<State, string> = {
  stopped: 'Stopped',
  connecting: 'Connecting to WhatsApp',
  waiting_for_scan: 'Waiting for you to scan',
  connected: 'Connected',
}

// Roomier than the shadcn/ui default.
const CARD = '[--card-spacing:--spacing(5)] sm:[--card-spacing:--spacing(6)]'

const messageOf = (error: unknown) => (error instanceof Error ? error.message : String(error))

const parseNumbers = (text: string) =>
  text
    .split(/[\n,;]/)
    .map((line) => line.trim())
    .filter(Boolean)

const PAGES = [
  { id: 'process', label: 'How it works', icon: RouteIcon },
  { id: 'assistant', label: 'Assistant', icon: BotIcon },
  { id: 'conversations', label: 'Conversations', icon: MessagesSquareIcon },
  { id: 'keywords', label: 'Keywords', icon: CloudIcon },
  { id: 'searches', label: 'Searches', icon: EarthIcon },
  { id: 'disputes', label: 'Disputes', icon: ScaleIcon },
  { id: 'cache', label: 'Cache', icon: DatabaseIcon },
  { id: 'queue', label: 'Queue', icon: ListOrderedIcon },
] as const
// The profile is opened with the user's name, not from the list.
type Page = (typeof PAGES)[number]['id'] | 'profile'
const isPage = (value: unknown): value is Page =>
  value === 'profile' || PAGES.some(({ id }) => id === value)

function App() {
  const [status, setStatus] = useState<Status | null>(null)
  const [settings, setSettings] = useState<Settings | null>(null)
  const [messages, setMessages] = useState<IncomingMessage[]>([])
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  // Tells the open conversations to load again.
  const [messagesVersion, setMessagesVersion] = useState(0)
  const [systemVersion, setSystemVersion] = useState(0)
  const [savedPage, setPage] = useSaved<Page>('page', 'assistant', isPage)
  const hidden = (id: string) =>
    (id === 'searches' && !status?.show_searches) || (id === 'keywords' && !status?.show_keywords)
  // It can be turned off while it is the remembered page.
  const page = status && hidden(savedPage) ? 'assistant' : savedPage
  usePageScroll(page)
  const { signOutError } = useAccount()
  // Answers can arrive out of order: only the one to the newest request counts.
  const requests = useRef({ status: 0, messages: 0 })
  const settingsLoaded = useRef(false)

  const loadStatus = async () => {
    const request = ++requests.current.status
    const next = await getStatus()
    if (request === requests.current.status) setStatus(next)
  }

  const loadMessages = async () => {
    const request = ++requests.current.messages
    const latest = await getMessages()
    if (request === requests.current.messages) setMessages(latest)
  }

  const loadSettings = async () => {
    // Only once: the form keeps its own state, which can have unsaved changes.
    if (settingsLoaded.current) return
    const initial = await getSettings()
    settingsLoaded.current = true
    setSettings(initial)
  }

  useServerEvents(
    async (topics) => {
      if (topics.includes('messages')) setMessagesVersion((version) => version + 1)
      if (topics.includes('system')) setSystemVersion((version) => version + 1)
      try {
        await Promise.all([
          topics.includes('status') && loadStatus(),
          topics.includes('messages') && loadMessages(),
          loadSettings(),
        ])
        setError(null)
      } catch (e) {
        setError(messageOf(e))
      }
    },
    // Finds out why: the server is gone, or the session has ended.
    () =>
      loadStatus().catch((e) => {
        // The last known state may no longer be true.
        setStatus(null)
        setError(messageOf(e))
      }),
  )

  const toggleRunning = async () => {
    if (!status || busy) return
    setBusy(true)
    setError(null)
    try {
      await (status.state === 'stopped' ? startBot() : stopBot())
      await loadStatus()
    } catch (e) {
      setError(messageOf(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Layout
      pages={PAGES.filter(({ id }) => !hidden(id))}
      current={page}
      onOpen={(id) => isPage(id) && setPage(id)}
      condition={conditionOf(status, settings?.responding, error !== null)}
    >
      {[error, signOutError].map(
        (problem, index) =>
          problem && (
            <Alert key={index} variant="destructive" className="border-destructive/40 px-4 py-3">
              <CircleAlertIcon />
              <AlertTitle>{problem}</AlertTitle>
            </Alert>
          ),
      )}
      {page === 'assistant' && (
        // On wide screens the settings sit beside both the connection and the messages.
        <div
          className={cn(
            'grid grid-cols-[minmax(0,1fr)] items-start gap-4 lg:gap-6',
            settings && 'xl:grid-cols-[minmax(0,1fr)_25rem] xl:grid-rows-[auto_1fr]',
          )}
        >
          <ConnectionCard
            status={status}
            unavailable={error !== null}
            busy={busy}
            onToggle={toggleRunning}
          />
          {settings && <SettingsForm initial={settings} onSaved={setSettings} />}
          <MessageList messages={messages} />
        </div>
      )}
      {page === 'conversations' && <Conversations version={messagesVersion} />}
      {page === 'keywords' && <WordCloud version={messagesVersion} />}
      {page === 'searches' && !hidden(page) && <SearchesPage version={messagesVersion} />}
      {page === 'disputes' && <DisputesPage />}
      {page === 'process' && <HowItWorksPage />}
      {page === 'cache' && <CachePage version={systemVersion} />}
      {page === 'queue' && <QueuePage version={systemVersion} />}
      {page === 'profile' && <ProfilePage />}
    </Layout>
  )
}

function StateIcon({ state }: { state: State | undefined }) {
  if (state === 'connected') return <CheckIcon />
  if (state === 'waiting_for_scan') return <QrCodeIcon />
  if (state === 'connecting') return <LoaderCircleIcon className="motion-safe:animate-spin" />
  return <UnplugIcon />
}

/** Says on every page whether the assistant works. */
function conditionOf(
  status: Status | null,
  responding: boolean | undefined,
  unavailable: boolean,
): Condition {
  const problem = status ? status.error !== null : unavailable
  const working = status?.state === 'connected' && !problem
  let label = status ? STATE_LABELS[status.state] : unavailable ? 'Not available' : 'Loading'
  if (working && responding !== undefined) label += responding ? ', replying' : ', not replying'
  return {
    label,
    icon: problem ? <CircleAlertIcon /> : <StateIcon state={status?.state} />,
    tone: problem ? 'bad' : working && responding ? 'good' : 'neutral',
  }
}

function ConnectionCard({
  status,
  unavailable,
  busy,
  onToggle,
}: {
  status: Status | null
  unavailable: boolean
  busy: boolean
  onToggle: () => void
}) {
  const running = status !== null && status.state !== 'stopped'
  return (
    <Card className={CARD} role="region" aria-labelledby="connection-title">
      <CardHeader>
        <CardTitle>
          <h2 id="connection-title">Connection</h2>
        </CardTitle>
      </CardHeader>
      <CardContent className="grid gap-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex min-w-0 items-center gap-3">
            <span
              className={cn(
                'grid size-11 shrink-0 place-items-center rounded-full bg-secondary text-secondary-foreground',
                status?.state === 'connected' && 'bg-success/15 text-success',
              )}
            >
              <StateIcon state={status?.state} />
            </span>
            <div className="min-w-0">
              <p className="text-xl leading-tight font-semibold">
                {status ? STATE_LABELS[status.state] : unavailable ? 'Not available' : 'Loading'}
              </p>
              {status?.account && (
                <p className="text-muted-foreground">Linked to +{status.account}</p>
              )}
            </div>
          </div>
          <Button
            type="button"
            variant={running ? 'outline' : 'default'}
            className="h-11 min-w-24 px-5 sm:min-w-28"
            onClick={onToggle}
            disabled={!status}
            // Not disabled while busy: that would drop keyboard focus.
            aria-disabled={busy}
          >
            {running ? 'Stop' : 'Start'}
          </Button>
        </div>

        {status?.error && (
          <Alert variant="destructive" className="border-destructive/40">
            <CircleAlertIcon />
            <AlertTitle className="min-w-0 wrap-anywhere">{status.error}</AlertTitle>
          </Alert>
        )}

        {status?.qr && (
          <div className="grid justify-items-center gap-4 rounded-lg bg-muted p-4 text-center sm:p-6">
            {/* White in dark mode too, or phones cannot read the code. */}
            <img
              className="aspect-square w-full max-w-80 rounded-lg bg-white"
              src={status.qr}
              alt="QR code that links WhatsApp"
            />
            <p className="max-w-80 text-balance">
              On your phone, open WhatsApp, then Linked devices, then Link a device.
            </p>
          </div>
        )}
      </CardContent>
    </Card>
  )
}

function MessageList({ messages }: { messages: IncomingMessage[] }) {
  return (
    <Card className={CARD} role="region" aria-labelledby="messages-title">
      <CardHeader>
        <CardTitle>
          <h2 id="messages-title">Messages in English</h2>
        </CardTitle>
      </CardHeader>
      <CardContent>
        {messages.length === 0 ? (
          <Empty>
            <EmptyHeader>
              <EmptyMedia variant="icon">
                <LanguagesIcon />
              </EmptyMedia>
              <EmptyDescription>
                Messages you receive will appear here, translated.
              </EmptyDescription>
            </EmptyHeader>
          </Empty>
        ) : (
          <ul className="divide-y">
            {messages.map((message) => (
              <MessageItem key={message.id} message={message} />
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  )
}

function MessageItem({ message }: { message: IncomingMessage }) {
  const received = new Date(message.received_at * 1000)
  const sender = message.sender === 'self' ? 'you' : `+${message.sender}`
  return (
    <li className="grid gap-1.5 py-4 wrap-anywhere first:pt-0 last:pb-0">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 text-muted-foreground">
        <span className="font-medium">
          {message.sender === 'self' ? 'You' : `+${message.sender}`}
        </span>
        <time className="text-xs" dateTime={received.toISOString()}>
          {received.toLocaleString()}
        </time>
      </div>
      {message.has_audio && (
        <audio
          controls
          preload="metadata"
          src={audioUrl(message.id)}
          aria-label={`Voice message from ${sender}`}
          className="my-1 w-full max-w-md"
        />
      )}
      {message.english === null ? (
        <Badge variant="destructive" className="h-auto whitespace-normal">
          <CircleAlertIcon />
          This message could not be translated.
        </Badge>
      ) : (
        message.english && (
          <p className="text-lg leading-snug font-medium whitespace-pre-wrap">
            <LinkedText text={message.english} />
          </p>
        )
      )}
      {message.text !== message.english && (
        <p dir="auto" className="text-base leading-relaxed whitespace-pre-wrap text-muted-foreground">
          <LinkedText text={message.text} />
        </p>
      )}
    </li>
  )
}

/** What was typed but not saved. The numbers are text, as they can be incomplete. */
interface Draft {
  instructions: string
  numbers: string
}
const isDraft = (value: unknown): value is Draft | null =>
  value === null || (isRecord(value) && isString(value.instructions) && isString(value.numbers))

function SettingsForm({
  initial,
  onSaved,
}: {
  initial: Settings
  onSaved: (settings: Settings) => void
}) {
  const [saved, setSaved] = useState(initial)
  const [draft, setDraft] = useSaved<Draft | null>('settings.draft', null, isDraft)
  const instructions = draft?.instructions ?? saved.instructions
  const numbers = draft?.numbers ?? saved.allowed_numbers.join('\n')
  const edit = (change: Partial<Draft>) => setDraft({ instructions, numbers, ...change })
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null)

  const changed =
    instructions !== saved.instructions ||
    parseNumbers(numbers).join() !== saved.allowed_numbers.join()

  const save = async (next: Settings) => {
    if (busy) return null
    setBusy(true)
    setResult(null)
    try {
      const stored = await saveSettings(next)
      setSaved(stored)
      onSaved(stored)
      return stored
    } catch (e) {
      setResult({ ok: false, text: messageOf(e) })
      return null
    } finally {
      setBusy(false)
    }
  }

  // Applies at once, and leaves unsaved text in the form alone.
  const toggleResponding = () => save({ ...saved, responding: !saved.responding })

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    const stored = await save({
      responding: saved.responding,
      instructions,
      allowed_numbers: parseNumbers(numbers),
    })
    if (stored) {
      setDraft(null)
      setResult({ ok: true, text: 'Saved.' })
    }
  }

  return (
    <form
      onSubmit={submit}
      aria-labelledby="settings-title"
      className="xl:col-start-2 xl:row-span-2 xl:row-start-1"
    >
      <Card className={CARD}>
        <CardHeader>
          <CardTitle>
            <h2 id="settings-title">Assistant settings</h2>
          </CardTitle>
        </CardHeader>
        <CardContent>
          <FieldGroup>
            <FieldLabel htmlFor="responding" className="cursor-pointer">
              <Field orientation="horizontal">
                <FieldContent>
                  <FieldTitle id="responding-title">Reply to messages</FieldTitle>
                  <FieldDescription id="responding-help">
                    When off, it stays connected but silent and still translates.
                  </FieldDescription>
                </FieldContent>
                <Switch
                  id="responding"
                  checked={saved.responding}
                  onCheckedChange={toggleResponding}
                  aria-disabled={busy}
                  aria-labelledby="responding-title"
                  aria-describedby="responding-help"
                />
              </Field>
            </FieldLabel>

            <Field>
              <FieldLabel htmlFor="instructions">Instructions</FieldLabel>
              <Textarea
                id="instructions"
                className="max-h-96 min-h-48"
                maxLength={20000}
                value={instructions}
                readOnly={busy}
                onChange={(e) => edit({ instructions: e.target.value })}
                placeholder="What should the assistant know, and how should it answer?"
                aria-describedby="instructions-help"
              />
              <FieldDescription id="instructions-help">
                Changing these starts new conversations: earlier messages are not carried over.
              </FieldDescription>
            </Field>

            <Field>
              <FieldLabel htmlFor="numbers">Numbers it may answer</FieldLabel>
              <Textarea
                id="numbers"
                className="max-h-64 min-h-28 tabular-nums"
                inputMode="tel"
                value={numbers}
                readOnly={busy}
                onChange={(e) => edit({ numbers: e.target.value })}
                placeholder="+55 21 5555 0100"
                aria-describedby="numbers-help"
              />
              <FieldDescription id="numbers-help">
                One per line, with country code. It always answers your own “Message yourself”
                chat, and never groups.
              </FieldDescription>
            </Field>
          </FieldGroup>
        </CardContent>
        <CardFooter className="flex-wrap gap-x-4 gap-y-2">
          <Button type="submit" className="h-11 min-w-28 px-6" disabled={!changed} aria-disabled={busy}>
            Save
          </Button>
          {changed && (
            <Button
              type="button"
              variant="ghost"
              className="h-11 px-4"
              aria-disabled={busy}
              onClick={() => !busy && setDraft(null)}
            >
              Discard changes
            </Button>
          )}
          <p role="status">
            {changed ? 'Not saved yet.' : result?.ok && result.text}
          </p>
          {result && !result.ok && (
            <FieldError className="basis-full first-letter:uppercase">{result.text}</FieldError>
          )}
        </CardFooter>
      </Card>
    </form>
  )
}

export default App
