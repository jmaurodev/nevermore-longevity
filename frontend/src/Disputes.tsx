import { useEffect, useId, useState, type FormEvent } from 'react'
import {
  CircleAlertIcon,
  CircleDashedIcon,
  FlaskConicalIcon,
  LockIcon,
  UserIcon,
  VoteIcon,
} from 'lucide-react'
import {
  fileDispute,
  getDisputes,
  type Dispute,
  type Disputes,
  type Juror,
  type NewDispute,
} from './api'
import { shortDate } from './dates'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Field, FieldDescription, FieldGroup, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/utils/utils'

const CARD = '[--card-spacing:--spacing(5)] sm:[--card-spacing:--spacing(6)]'
const PERIODS = ['Evidence', 'Commit', 'Vote', 'Appeal', 'Executed']
// What happens in each period, and how long it lasts in the Agentic Commerce Court of Kleros.
const STEPS: Record<string, { text: string; real: string }> = {
  Evidence: {
    text: 'The case is public. Jurors are drawn at random: the more PNK someone staked, the higher the chance. Part of that stake is locked.',
    real: 'at least 10 minutes',
  },
  Commit: {
    text: 'Each juror sends only a sealed vote (a hash), so that nobody can copy the others.',
    real: '45 minutes',
  },
  Vote: {
    text: 'Jurors open their sealed votes. The answer with the most votes wins.',
    real: '30 minutes',
  },
  Appeal: {
    text: 'Either side can pay for a new round with more jurors: 3 become 7, then 15. Nobody appeals in this simulation.',
    real: 'up to 36 hours, about 18 if nobody appeals',
  },
  Executed: {
    text: 'The ruling is final. Jurors who voted with the majority share the fees. The others lose part of their locked PNK.',
    real: '',
  },
}
const EMPTY = { claim: '', verdict: '', risk: '', reasoning: '', sources: '' }
const EXAMPLE = {
  claim: 'Ivermectin cures COVID.',
  verdict: 'CONTRADICTED',
  risk: 'HIGH',
  reasoning:
    'A 2022 Cochrane review found no beneficial effect for outpatients, and a 2021 JAMA trial found no faster recovery in mild cases. Relying on it could delay a proven treatment.',
  sources:
    'https://pubmed.ncbi.nlm.nih.gov/35726131/\nhttps://pubmed.ncbi.nlm.nih.gov/33662102/',
}

const messageOf = (error: unknown) => (error instanceof Error ? error.message : String(error))

export function DisputesPage() {
  const [data, setData] = useState<Disputes | null>(null)
  const [error, setError] = useState<string | null>(null)
  const mode = data?.mode
  const open = data?.disputes.some(({ core_id, final }) => core_id && !final) ?? false

  useEffect(() => {
    let active = true
    const load = () =>
      getDisputes().then(
        (next) => {
          if (!active) return
          setData(next)
          setError(null)
        },
        (e) => active && setError(messageOf(e)),
      )
    void load()
    // The server asks Kleros less often than this.
    const timer = open ? window.setInterval(load, mode === 'mock' ? 1000 : 15000) : undefined
    return () => {
      active = false
      window.clearInterval(timer)
    }
  }, [open, mode])

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:gap-6">
      {error && <Problem text={error} />}
      {mode === 'mock' && (
        <Alert>
          <FlaskConicalIcon />
          <AlertTitle>Simulation</AlertTitle>
          <AlertDescription>
            Kleros is simulated on this computer. Nothing is sent or published, no real juror
            decides, and the ruling is set in advance.
          </AlertDescription>
        </Alert>
      )}
      {mode === 'off' && (
        <Problem text="Kleros is off. Set KLEROS_MOCK=true for a simulation, or KLEROS_API_KEY." />
      )}
      {data && mode !== 'off' && <DisputeForm data={data} onFiled={setData} />}
      <Card className={CARD} role="region" aria-label="Disputes">
        <CardHeader>
          <CardTitle>
            <h2>Disputes</h2>
          </CardTitle>
          <CardDescription>
            Until a ruling is final, the original verdict and its warnings still apply.
          </CardDescription>
        </CardHeader>
        <CardContent className="grid grid-cols-[minmax(0,1fr)] gap-4">
          {!data && !error && <p className="text-muted-foreground">Loading</p>}
          {data?.disputes.length === 0 && (
            <p className="text-muted-foreground">No assessment has been contested yet.</p>
          )}
          {data?.disputes.map((dispute, index) => (
            <DisputeItem
              key={dispute.id}
              dispute={dispute}
              rulings={data.rulings}
              newest={index === 0}
            />
          ))}
        </CardContent>
      </Card>
    </div>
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

function DisputeForm({ data, onFiled }: { data: Disputes; onFiled: (next: Disputes) => void }) {
  const [draft, setDraft] = useState(EMPTY)
  const [agreed, setAgreed] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const id = useId()
  const set = (name: keyof typeof EMPTY) => (event: { target: { value: string } }) =>
    setDraft({ ...draft, [name]: event.target.value })

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const dispute: NewDispute = {
        ...draft,
        sources: draft.sources.split(/\s+/).filter(Boolean),
        public: true,
      }
      onFiled(await fileDispute(dispute))
      setDraft(EMPTY)
      setAgreed(false)
    } catch (e) {
      setError(messageOf(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card className={CARD} role="region" aria-label="Contest a verdict">
      <CardHeader>
        <CardTitle>
          <h2>Contest a verdict</h2>
        </CardTitle>
        <CardDescription>Kleros jurors are asked: “{data.question}”</CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit}>
          <FieldGroup>
            {error && <Problem text={error} />}
            <Field>
              <FieldLabel htmlFor={`${id}-claim`}>Claim</FieldLabel>
              <Input
                id={`${id}-claim`}
                value={draft.claim}
                onChange={set('claim')}
                maxLength={300}
                required
              />
              <FieldDescription>
                In general words. Leave out names and anything about a person’s health. Document, card and phone numbers, email addresses and dates are removed automatically.
              </FieldDescription>
            </Field>
            <div className="grid gap-5 sm:grid-cols-2">
              <Choice
                label="Nevermore’s verdict"
                value={draft.verdict}
                options={data.verdicts}
                onChange={set('verdict')}
              />
              <Choice
                label="Risk"
                value={draft.risk}
                options={data.risks}
                onChange={set('risk')}
              />
            </div>
            <Field>
              <FieldLabel htmlFor={`${id}-reasoning`}>Reasoning</FieldLabel>
              <Textarea
                id={`${id}-reasoning`}
                value={draft.reasoning}
                onChange={set('reasoning')}
                maxLength={2000}
                required
              />
            </Field>
            <Field>
              <FieldLabel htmlFor={`${id}-sources`}>Sources</FieldLabel>
              <Textarea
                id={`${id}-sources`}
                value={draft.sources}
                onChange={set('sources')}
                required
              />
              <FieldDescription>One to five links, one per line.</FieldDescription>
            </Field>
            <label className="flex items-start gap-3">
              <input
                type="checkbox"
                className="mt-1 size-4 shrink-0 accent-primary"
                checked={agreed}
                onChange={(event) => setAgreed(event.target.checked)}
                required
              />
              <span>
                {data.mode === 'mock'
                  ? 'I understand that with the real service, this text would be public forever.'
                  : 'I understand that this text will be public forever, and that filing can cost money.'}
              </span>
            </label>
            <div className="flex flex-wrap gap-3">
              <Button type="submit" disabled={busy || !agreed}>
                {busy ? 'Filing' : data.mode === 'mock' ? 'File simulated dispute' : 'File dispute'}
              </Button>
              {data.mode === 'mock' && (
                <Button type="button" variant="outline" onClick={() => setDraft(EXAMPLE)}>
                  Fill in an example
                </Button>
              )}
            </div>
          </FieldGroup>
        </form>
      </CardContent>
    </Card>
  )
}

function Choice({
  label,
  value,
  options,
  onChange,
}: {
  label: string
  value: string
  options: string[]
  onChange: (event: { target: { value: string } }) => void
}) {
  const id = useId()
  return (
    <Field>
      <FieldLabel htmlFor={id}>{label}</FieldLabel>
      <select
        id={id}
        value={value}
        onChange={onChange}
        required
        className="h-11 w-full min-w-0 rounded-lg border border-input bg-background px-3 text-base outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
      >
        <option value="" disabled>
          Choose
        </option>
        {options.map((option) => (
          <option key={option}>{option}</option>
        ))}
      </select>
    </Field>
  )
}

function outcomeOf({ filing, ruling, final, status }: Dispute, rulings: Record<string, string>) {
  if (filing === 'pending') return 'Filing'
  if (filing === 'failed') return 'Not filed'
  if (filing === 'unknown') return 'Not confirmed. Do not file it again before checking with Kleros'
  if (ruling === null) return 'Waiting for the jurors'
  if (status === 'Vote') return `Ahead so far: ${rulings[ruling]}`
  return final ? rulings[ruling] : `${rulings[ruling]}, unless appealed`
}

function JurorCard({
  juror,
  number,
  rulings,
}: {
  juror: Juror
  number: number
  rulings: Record<string, string>
}) {
  const { state, vote, coherent } = juror
  const Icon = {
    waiting: CircleDashedIcon,
    drawn: UserIcon,
    committed: LockIcon,
    revealed: VoteIcon,
  }[state]
  const text = {
    waiting: 'Not drawn yet',
    drawn: 'Drawn, studies the case',
    committed: 'Voted, still sealed',
    revealed: vote === null ? '' : rulings[vote],
  }[state]
  return (
    <li
      className={cn(
        'grid content-start gap-1 rounded-lg border p-3 transition-colors',
        state === 'waiting' && 'border-dashed text-muted-foreground',
        state === 'revealed' && 'border-primary',
      )}
    >
      <span className="flex items-center gap-2 text-xs text-muted-foreground">
        <Icon className="size-4 shrink-0" aria-hidden />
        Juror {number}
        {state !== 'waiting' && (
          <span className="ml-auto font-mono">
            {juror.address.slice(0, 6)}…{juror.address.slice(-4)}
          </span>
        )}
      </span>
      <span className="font-medium">{text}</span>
      {coherent !== null && (
        <span className="text-xs text-muted-foreground">
          {coherent ? 'With the majority: earns a share of the fees' : 'Against it: loses locked PNK'}
        </span>
      )}
    </li>
  )
}

function Process({ dispute, rulings }: { dispute: Dispute; rulings: Record<string, string> }) {
  const step = STEPS[dispute.status ?? '']
  if (!step || dispute.jurors.length === 0) return null
  const left = dispute.deadline && Math.max(0, Math.ceil(dispute.deadline - Date.now() / 1000))
  const votes = dispute.jurors.flatMap(({ vote }) => (vote === null ? [] : [vote]))
  return (
    <div className="grid gap-4">
      <div className="grid gap-1">
        <p>{step.text}</p>
        {left !== null && (
          <p className="text-xs text-muted-foreground tabular-nums">
            {left} s left here. At Kleros: {step.real}.
          </p>
        )}
      </div>
      <ul className="grid gap-3 sm:grid-cols-3" aria-label="Simulated jurors">
        {dispute.jurors.map((juror, index) => (
          <JurorCard key={juror.address} juror={juror} number={index + 1} rulings={rulings} />
        ))}
      </ul>
      <dl className="grid gap-2" aria-label="Votes">
        {Object.entries(rulings).map(([value, label]) => {
          const count = votes.filter((vote) => vote === Number(value)).length
          return (
            <div key={value} className="grid grid-cols-[minmax(0,12rem)_1fr_1rem] items-center gap-3 text-sm">
              <dt className="truncate">{label}</dt>
              <dd aria-hidden className="h-2 overflow-hidden rounded-full bg-muted">
                <span
                  className="block h-full rounded-full bg-primary transition-[width] duration-500"
                  style={{ width: `${(100 * count) / dispute.jurors.length}%` }}
                />
              </dd>
              <dd className="text-right tabular-nums">{count}</dd>
            </div>
          )
        })}
      </dl>
    </div>
  )
}

function DisputeItem({
  dispute,
  rulings,
  newest,
}: {
  dispute: Dispute
  rulings: Record<string, string>
  newest: boolean
}) {
  const reached = PERIODS.indexOf(dispute.status ?? '')
  return (
    <article className="grid gap-3 rounded-lg border p-4">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="mr-auto font-medium wrap-anywhere">{dispute.claim}</h3>
        {dispute.simulated && <Badge variant="outline">Simulated</Badge>}
        <Badge variant="secondary">{dispute.verdict}</Badge>
      </div>
      <p className="text-lg font-semibold" aria-live="polite">
        {outcomeOf(dispute, rulings)}
      </p>
      {dispute.core_id && (
        <ol className="grid grid-cols-5 gap-1.5" aria-label="Periods">
          {PERIODS.map((period, index) => (
            <li
              key={period}
              aria-current={index === reached ? 'step' : undefined}
              className={cn(
                'min-w-0 truncate border-t-4 pt-1.5 text-xs',
                index <= reached ? 'border-primary' : 'border-border text-muted-foreground',
              )}
            >
              {period}
            </li>
          ))}
        </ol>
      )}
      {dispute.jurors.length > 0 && (
        <details open={newest}>
          <summary className="cursor-pointer text-sm text-muted-foreground">
            How the jurors decide
          </summary>
          <div className="pt-3">
            <Process dispute={dispute} rulings={rulings} />
          </div>
        </details>
      )}
      {dispute.redacted.length > 0 && (
        <p className="text-sm text-muted-foreground">
          Removed before filing: {dispute.redacted.join(', ')}.
        </p>
      )}
      {dispute.problem && <Problem text={dispute.problem} />}
      <p className="text-xs wrap-anywhere text-muted-foreground">
        {shortDate(new Date(dispute.created_at * 1000))}
        {dispute.core_id && ` · Dispute ${dispute.core_id} · ${dispute.chain}`}
        {dispute.evidence === 'submitted' && ' · Evidence submitted'}
      </p>
    </article>
  )
}
