import { useEffect, useState, type FormEvent } from 'react'
import {
  confirmSecondFactor,
  getSecondFactor,
  startSecondFactor,
  stopSecondFactor,
  type Profile,
} from './api'
import { CODE_LENGTH, CodeInput } from './CodeInput'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Field, FieldDescription, FieldError, FieldGroup, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'

const messageOf = (error: unknown) => (error instanceof Error ? error.message : String(error))

/** Turns the code from WhatsApp at every login on or off. */
export function SecondFactorCard({ profile }: { profile: Profile }) {
  // Undefined while loading, and null while it is off.
  const [active, setActive] = useState<string | null>()
  const [number, setNumber] = useState(profile.phone)
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [sent, setSent] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let current = true
    getSecondFactor().then(
      (status) => current && setActive(status.number),
      (e) => current && setError(messageOf(e)),
    )
    return () => {
      current = false
    }
  }, [])

  const run = (step: () => Promise<void>) => async (event: FormEvent) => {
    event.preventDefault()
    if (busy) return
    setBusy(true)
    setError(null)
    try {
      await step()
    } catch (e) {
      setError(messageOf(e))
    } finally {
      setBusy(false)
    }
  }
  const start = run(async () => {
    await startSecondFactor(number, password)
    setPassword('')
    setCode('')
    setSent(true)
  })
  const confirm = run(async () => {
    setActive((await confirmSecondFactor(code)).number)
    setSent(false)
  })
  const stop = run(async () => {
    setActive((await stopSecondFactor(password)).number)
    setPassword('')
  })

  const passwordField = profile.has_password && (
    <Field>
      <FieldLabel htmlFor="factor-password">Your password</FieldLabel>
      <Input
        id="factor-password"
        type="password"
        autoComplete="current-password"
        required
        maxLength={200}
        value={password}
        onChange={(e) => setPassword(e.target.value)}
      />
    </Field>
  )
  const problem = error && <FieldError className="first-letter:uppercase">{error}</FieldError>

  return (
    <Card
      className="[--card-spacing:--spacing(5)] sm:[--card-spacing:--spacing(6)]"
      role="region"
      aria-labelledby="factor-title"
    >
      <CardHeader>
        <CardTitle className="flex items-center justify-between gap-3">
          <h2 id="factor-title">Login code by WhatsApp</h2>
          {active !== undefined && (
            <Badge variant={active ? 'default' : 'secondary'}>{active ? 'On' : 'Off'}</Badge>
          )}
        </CardTitle>
      </CardHeader>
      <CardContent className="grid gap-5">
        <p className="text-muted-foreground">
          {active
            ? `After your password or Google, you also enter a code sent to +${active}.`
            : 'After your password or Google, you also enter a 6-digit code sent to your WhatsApp.'}{' '}
          The assistant has to be connected to send it.
        </p>
        {active === undefined && problem}
        {active && (
          <form onSubmit={stop}>
            <FieldGroup>
              {passwordField}
              {problem}
              <Button
                type="submit"
                variant="outline"
                className="h-11 w-fit px-6"
                aria-disabled={busy}
              >
                Turn off
              </Button>
            </FieldGroup>
          </form>
        )}
        {active === null && !sent && (
          <form onSubmit={start}>
            <FieldGroup>
              <Field>
                <FieldLabel htmlFor="factor-number">WhatsApp number</FieldLabel>
                <Input
                  id="factor-number"
                  type="tel"
                  autoComplete="tel"
                  required
                  maxLength={40}
                  placeholder="+55 21 5555 0100"
                  aria-describedby="factor-number-help"
                  value={number}
                  onChange={(e) => setNumber(e.target.value)}
                />
                <FieldDescription id="factor-number-help">
                  With country code. For the linked account itself, the code comes in the “Message
                  yourself” chat, where phones may not show a notification.
                </FieldDescription>
              </Field>
              {passwordField}
              {problem}
              <Button type="submit" className="h-11 w-fit px-6" aria-disabled={busy}>
                Send me a code
              </Button>
            </FieldGroup>
          </form>
        )}
        {active === null && sent && (
          <form onSubmit={confirm}>
            <FieldGroup>
              <Field>
                <FieldLabel htmlFor="factor-code">Code from WhatsApp</FieldLabel>
                <CodeInput id="factor-code" value={code} onChange={setCode} autoFocus />
              </Field>
              {problem}
              <div className="flex flex-wrap gap-2">
                <Button
                  type="submit"
                  className="h-11 px-6"
                  disabled={code.length < CODE_LENGTH}
                  aria-disabled={busy}
                >
                  Turn on
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  className="h-11 px-4"
                  onClick={() => {
                    setSent(false)
                    setError(null)
                  }}
                >
                  Back
                </Button>
              </div>
            </FieldGroup>
          </form>
        )}
      </CardContent>
    </Card>
  )
}
