import { useEffect, useState, type CSSProperties, type ReactNode } from 'react'
import {
  ChevronLeftIcon,
  ChevronRightIcon,
  CircleCheckIcon,
  FileTextIcon,
  GlobeIcon,
  LockIcon,
  PauseIcon,
  PlayIcon,
  RotateCcwIcon,
  UserIcon,
} from 'lucide-react'
import { useSaved } from './uiState'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { cn } from '@/utils/utils'

const CARD = '[--card-spacing:--spacing(5)] sm:[--card-spacing:--spacing(6)]'

// Time goes in beats, in milliseconds. The last one of a step is longer, to read it all. What a step shows depends only on the beat, so that a pause
// freezes the picture and a step back shows it again.
const BEATS = 4
const BEAT = 2500
const LAST_BEAT = 4500
const FADE_TIME = 1000
const SPEEDS = [0.5, 1, 1.5, 2]
const isSpeed = (value: unknown): value is number => SPEEDS.some((speed) => speed === value)

const STEPS = [
  { name: 'Question', text: 'Someone sends a health claim on WhatsApp. The answer comes at once, marked as provisional.' },
  { name: 'Check', text: 'Before anything leaves, personal data is removed and the wording is checked for insults.' },
  { name: 'Evidence', text: 'A dispute is filed with the claim, the verdict and its sources. At Kleros, this is public for good.' },
  { name: 'Draw', text: 'Three jurors are drawn at random. The more PNK someone has staked, the higher the chance.' },
  { name: 'Sealed votes', text: 'Each juror sends a sealed vote, so nobody can copy the others. Click a juror to change the vote.' },
  { name: 'Reveal', text: 'The votes are opened one by one. The answer with the most votes wins. Click a juror to try another result.' },
  { name: 'Appeal', text: 'Whoever disagrees can pay for a new round with more jurors. If nobody does, the ruling stands.' },
  { name: 'Ruling', text: 'Jurors who voted with the majority share the fees. The others lose part of their locked PNK.' },
]
const LAST = STEPS.length * BEATS - 1

const ANSWERS = ['The verdict stands', 'The verdict should change', 'Refuse to decide']
const VOTES = [0, 0, 1]
const JURORS = ['Ana', 'Ben', 'Chai']
// Invented stakes, in thousands of PNK. The drawn ones are among them.
const POOL = [12, 40, 18, 11, 65, 24, 14, 30, 11, 52, 16, 21]
const DRAWN = [4, 9, 6]
const SSN = '123-45-6789'

/** Returns the answer with the most votes, or null for a tie. */
function leaderOf(votes: number[]) {
  const counts = ANSWERS.map((_, answer) => votes.filter((vote) => vote === answer).length)
  const most = Math.max(...counts)
  const leaders = counts.flatMap((count, answer) => (count === most ? [answer] : []))
  return most > 0 && leaders.length === 1 ? leaders[0] : null
}

const FADE = 'transition-all duration-(--fade) motion-reduce:transition-none'
const shownIf = (shown: boolean) =>
  cn(FADE, shown ? 'opacity-100' : 'invisible translate-y-2 opacity-0')

export function HowItWorksPage() {
  // Whoever wants less motion steps through it by hand, and sees each step complete.
  const [still] = useState(() => window.matchMedia('(prefers-reduced-motion: reduce)').matches)
  const [time, setTime] = useState(still ? BEATS - 1 : 0)
  const [playing, setPlaying] = useState(!still)
  const [votes, setVotes] = useState(VOTES)
  const [speed, setSpeed] = useSaved<number>('process.speed', 1, isSpeed)
  const step = Math.floor(time / BEATS)
  const beat = time % BEATS
  const ended = time === LAST

  useEffect(() => {
    if (!playing || ended) return
    const timer = window.setTimeout(
      () => setTime(time + 1),
      (time % BEATS === BEATS - 1 ? LAST_BEAT : BEAT) / speed,
    )
    return () => window.clearTimeout(timer)
  }, [playing, ended, time, speed])

  const running = playing && !ended
  const open = (next: number) => setTime(next * BEATS + (running ? 0 : BEATS - 1))
  const restart = () => {
    setVotes(VOTES)
    setTime(still ? BEATS - 1 : 0)
    setPlaying(!still)
  }
  const changeVote = (juror: number) => {
    // Stops, so that there is time to look at the new result.
    setPlaying(false)
    setTime(step * BEATS + BEATS - 1)
    setVotes(votes.map((vote, index) => (index === juror ? (vote + 1) % ANSWERS.length : vote)))
  }

  return (
    <Card
      className={CARD}
      style={{ '--fade': `${FADE_TIME / speed}ms` } as CSSProperties}
      role="region"
      aria-label="How a contest works"
    >
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2">
          <h2>How a contest works</h2>
          <Badge variant="outline">Illustration</Badge>
        </CardTitle>
        <CardDescription>The jurors, stakes and votes here are invented.</CardDescription>
      </CardHeader>
      <CardContent className="grid grid-cols-[minmax(0,1fr)] gap-5">
        <ol className="grid grid-cols-8 gap-1 sm:gap-1.5" aria-label="Steps">
          {STEPS.map(({ name }, index) => (
            <li key={name} className="min-w-0">
              <button
                type="button"
                onClick={() => open(index)}
                aria-current={index === step ? 'step' : undefined}
                aria-label={`${index + 1}. ${name}`}
                className="w-full cursor-pointer rounded-sm py-1.5 text-left text-xs outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
              >
                <span
                  className={cn(
                    'block h-1.5 rounded-full transition-colors',
                    index <= step ? 'bg-primary' : 'bg-border',
                  )}
                />
                <span
                  className={cn(
                    'mt-1.5 hidden truncate md:block',
                    index === step ? 'font-medium' : 'text-muted-foreground',
                  )}
                >
                  {name}
                </span>
              </button>
            </li>
          ))}
        </ol>

        {/* Read out only when it does not run by itself. */}
        <div className="grid gap-1" aria-live={running ? 'off' : 'polite'}>
          <h3 className="text-xl font-semibold">
            {step + 1}. {STEPS[step].name}
          </h3>
          <p className="min-h-18 sm:min-h-12">{STEPS[step].text}</p>
        </div>

        {/* As high as the highest step, so that the buttons stay in place. */}
        <div className="grid min-h-128 grid-cols-[minmax(0,1fr)] content-center rounded-lg border bg-background p-4 sm:min-h-88 sm:p-6">
          {step === 0 && <Question beat={beat} />}
          {step === 1 && <Check beat={beat} />}
          {step === 2 && <Evidence beat={beat} />}
          {step === 3 && <Draw beat={beat} />}
          {(step === 4 || step === 5) && (
            <Votes beat={beat} revealing={step === 5} votes={votes} onChange={changeVote} />
          )}
          {step === 6 && <Appeal beat={beat} />}
          {step === 7 && <Ruling beat={beat} votes={votes} />}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="lg"
            className="w-24"
            onClick={() => (ended ? restart() : setPlaying(!playing))}
          >
            {running ? <PauseIcon /> : <PlayIcon />}
            {running ? 'Pause' : 'Play'}
          </Button>
          <Button size="lg" variant="outline" disabled={step === 0} onClick={() => open(step - 1)}>
            <ChevronLeftIcon />
            Back
          </Button>
          <Button
            size="lg"
            variant="outline"
            disabled={step === STEPS.length - 1}
            onClick={() => open(step + 1)}
          >
            Next
            <ChevronRightIcon />
          </Button>
          <Button size="lg" variant="ghost" onClick={restart}>
            <RotateCcwIcon />
            Restart
          </Button>
          <div role="group" aria-label="Playback speed" className="flex gap-1 sm:ml-auto">
            {SPEEDS.map((option) => (
              <Button
                key={option}
                size="lg"
                variant={option === speed ? 'secondary' : 'ghost'}
                aria-pressed={option === speed}
                className="px-3 tabular-nums"
                onClick={() => setSpeed(option)}
              >
                {option}x
              </Button>
            ))}
          </div>
        </div>
      </CardContent>
    </Card>
  )
}

function Bubble({ mine, shown, children }: { mine?: boolean; shown: boolean; children: ReactNode }) {
  return (
    <div
      className={cn(
        'max-w-[85%] rounded-xl px-4 py-2.5',
        mine ? 'justify-self-start bg-secondary' : 'justify-self-end border bg-card',
        shownIf(shown),
      )}
    >
      {children}
    </div>
  )
}

function Question({ beat }: { beat: number }) {
  return (
    <div className="mx-auto grid w-full max-w-xl gap-3">
      <Bubble mine shown>
        My SSN is {SSN}. Does ivermectin cure COVID?
      </Bubble>
      <Bubble shown={beat >= 1}>
        Contradicted. A large review found no benefit for people treated at home.
        <span className="mt-1 block text-sm text-muted-foreground">Source: Cochrane review, 2022</span>
      </Bubble>
      <Bubble shown={beat >= 2}>
        <Badge variant="secondary">Provisional</Badge>
        <span className="mt-1 block">Jurors will check whether the source supports this.</span>
      </Bubble>
    </div>
  )
}

function Check({ beat }: { beat: number }) {
  return (
    <div className="mx-auto grid w-full max-w-xl gap-5">
      <p className="rounded-lg border bg-card p-4 text-lg">
        My SSN is{' '}
        <span
          className={cn(
            'rounded px-1 font-medium',
            FADE,
            beat >= 1 ? 'bg-primary text-primary-foreground' : 'bg-destructive/15 text-destructive',
          )}
        >
          {beat >= 1 ? '[social security number removed]' : SSN}
        </span>
        . Does ivermectin cure COVID?
      </p>
      <ul className="grid gap-3">
        {['Personal data: removed', 'Wording: clean'].map((text, index) => (
          <li key={text} className={cn('flex items-center gap-2', shownIf(beat >= index + 1))}>
            <CircleCheckIcon className="size-5 shrink-0 text-success" aria-hidden />
            {text}
          </li>
        ))}
        <li className={cn('text-sm text-muted-foreground', shownIf(beat >= 3))}>
          With swear words or insults it would stop here.
        </li>
      </ul>
    </div>
  )
}

function Evidence({ beat }: { beat: number }) {
  const rows = [
    ['Claim', 'Ivermectin cures COVID'],
    ['Verdict', 'Contradicted'],
    ['Source', 'pubmed.ncbi.nlm.nih.gov/35726131'],
  ]
  return (
    <div className="mx-auto grid w-full max-w-xl gap-4">
      <div className="grid gap-3 rounded-lg border bg-card p-4">
        <p className="flex items-center gap-2 font-medium">
          <FileTextIcon className="size-5 shrink-0" aria-hidden />
          Do the cited sources support this verdict?
        </p>
        <dl className="grid gap-2">
          {rows.map(([label, value], index) => (
            <div
              key={label}
              className={cn('grid grid-cols-[4.5rem_minmax(0,1fr)] gap-2', shownIf(beat >= index))}
            >
              <dt className="text-muted-foreground">{label}</dt>
              <dd className="wrap-anywhere">{value}</dd>
            </div>
          ))}
        </dl>
      </div>
      <p className={cn('flex items-center gap-2', shownIf(beat >= 3))}>
        <GlobeIcon className="size-5 shrink-0" aria-hidden />
        Public for everyone. Who asked stays private.
      </p>
    </div>
  )
}

function Draw({ beat }: { beat: number }) {
  return (
    <div className="grid gap-5">
      <ul className="mx-auto grid grid-cols-4 place-items-center gap-3 sm:grid-cols-6 sm:gap-5">
        {POOL.map((stake, index) => {
          const order = DRAWN.indexOf(index)
          const drawn = order >= 0 && beat > order
          // The area stands for the stake, not the width.
          const size = `${Math.sqrt(stake) * 0.5}rem`
          return (
            <li key={index} className="grid size-17 place-items-center">
              <span
                style={{ width: size, height: size }}
                className={cn(
                  'grid place-items-center rounded-full text-xs font-medium tabular-nums',
                  FADE,
                  drawn
                    ? 'bg-primary text-primary-foreground ring-4 ring-ring/40'
                    : 'bg-secondary text-secondary-foreground',
                  beat === BEATS - 1 && !drawn && 'opacity-40',
                )}
              >
                {stake}k
                <span className="sr-only"> PNK{drawn && ', drawn'}</span>
              </span>
            </li>
          )
        })}
      </ul>
      <p className="text-center text-sm text-muted-foreground">
        Each circle is a possible juror. Its size is the stake in PNK.
      </p>
    </div>
  )
}

function Votes({
  beat,
  revealing,
  votes,
  onChange,
}: {
  beat: number
  revealing: boolean
  votes: number[]
  onChange: (juror: number) => void
}) {
  const opened = votes.filter((_, index) => revealing && beat >= index)
  const leader = leaderOf(opened)
  return (
    <div className="grid gap-5">
      <ul className="grid gap-3 sm:grid-cols-3">
        {votes.map((vote, index) => {
          const open = revealing && beat >= index
          const sealed = revealing || beat >= index + 1
          return (
            <li key={index}>
              <button
                type="button"
                onClick={() => onChange(index)}
                title="Change this vote"
                className={cn(
                  'grid w-full cursor-pointer gap-1 rounded-lg border bg-card p-3 text-left outline-none hover:border-ring focus-visible:ring-3 focus-visible:ring-ring/50',
                  FADE,
                  open && 'border-primary',
                )}
              >
                <span className="flex items-center gap-2 text-sm text-muted-foreground">
                  {sealed && !open ? (
                    <LockIcon className="size-4" aria-hidden />
                  ) : (
                    <UserIcon className="size-4" aria-hidden />
                  )}
                  {JURORS[index]}
                </span>
                <span className="font-medium">
                  {open ? ANSWERS[vote] : sealed ? 'Vote sealed' : 'Reads the sources'}
                </span>
              </button>
            </li>
          )
        })}
      </ul>
      {revealing ? (
        <>
          <Tally votes={opened} />
          <p className="text-lg font-semibold">
            {leader === null ? 'A tie: no answer leads' : `Ahead: ${ANSWERS[leader]}`}
          </p>
        </>
      ) : (
        <p className="text-sm text-muted-foreground">
          Only a code made from each vote is published. A vote changed here shows in the next step.
        </p>
      )}
    </div>
  )
}

function Tally({ votes }: { votes: number[] }) {
  return (
    <dl className="grid gap-2">
      {ANSWERS.map((label, answer) => {
        const count = votes.filter((vote) => vote === answer).length
        return (
          <div
            key={label}
            className="grid grid-cols-[minmax(0,11.5rem)_minmax(0,1fr)_1rem] items-center gap-3 text-sm"
          >
            <dt>{label}</dt>
            <dd aria-hidden className="h-2.5 overflow-hidden rounded-full bg-muted">
              <span
                className={cn('block h-full rounded-full bg-primary', FADE)}
                style={{ width: `${(100 * count) / JURORS.length}%` }}
              />
            </dd>
            <dd className="text-right tabular-nums">{count}</dd>
          </div>
        )
      })}
    </dl>
  )
}

function Appeal({ beat }: { beat: number }) {
  return (
    <div className="grid gap-5">
      <ol className="grid gap-4 sm:grid-cols-3">
        {[3, 7, 15].map((count, index) => (
          <li
            key={count}
            className={cn('grid content-start gap-3 rounded-lg border bg-card p-4', shownIf(beat >= index))}
          >
            <span className="font-medium">{count} jurors</span>
            <span className="flex flex-wrap gap-1.5" aria-hidden>
              {Array.from({ length: count }, (_, juror) => (
                <span
                  key={juror}
                  className={cn('size-4 rounded-full', index === 0 ? 'bg-primary' : 'bg-heat-2')}
                />
              ))}
            </span>
            <span className="text-sm text-muted-foreground">
              {['First round', 'If someone pays', 'If someone pays again'][index]}
            </span>
          </li>
        ))}
      </ol>
      <div className={cn('grid gap-1', shownIf(beat >= 3))}>
        <p className="font-medium">At the real Kleros: first ruling in about 50 minutes, final in about 19 hours</p>
        <p className="text-sm text-muted-foreground">
          Medians of 58 disputes sampled from its AI court, September to December 2026. Appeals take
          longer.
        </p>
      </div>
    </div>
  )
}

function Ruling({ beat, votes }: { beat: number; votes: number[] }) {
  const leader = leaderOf(votes)
  const result = [
    'The verdict stands: the jurors found that the source supports it.',
    'The verdict should change: the jurors found that the source does not support it.',
    'The jurors refused to decide.',
  ]
  return (
    <div className="grid gap-5">
      <p className="text-center text-2xl font-semibold">
        {leader === null ? 'A tie: no decision' : ANSWERS[leader]}
      </p>
      <ul className={cn('grid gap-3 sm:grid-cols-3', shownIf(beat >= 1))}>
        {votes.map((vote, index) => (
          <li
            key={index}
            className={cn(
              'grid gap-0.5 rounded-lg border bg-card p-3',
              vote === leader && 'border-primary',
            )}
          >
            <span className="text-sm text-muted-foreground">{JURORS[index]}</span>
            <span className="font-medium">{ANSWERS[vote]}</span>
            <span className="text-sm">
              {leader === null
                ? 'No majority to join'
                : vote === leader
                  ? 'Shares the fees'
                  : 'Loses part of the locked PNK'}
            </span>
          </li>
        ))}
      </ul>
      <div className="mx-auto grid w-full max-w-xl">
        <Bubble shown={beat >= 2}>
          Result: {leader === null ? 'the jurors were tied, so nothing was decided.' : result[leader]}
          <span className="mt-1 block text-sm text-muted-foreground">
            Keep following the safety warnings, and ask a doctor when in doubt.
          </span>
        </Bubble>
      </div>
    </div>
  )
}
