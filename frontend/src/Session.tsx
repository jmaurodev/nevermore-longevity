import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { CircleAlertIcon } from 'lucide-react'
import {
  cancelSignIn,
  enterCode,
  getProfile,
  getSession,
  GOOGLE_SIGN_IN,
  sendCode,
  SIGNED_OUT,
  signIn,
  signOut,
  type Profile,
  type Session,
} from './api'
import { AccountContext } from './account'
import { CODE_LENGTH, CodeInput } from './CodeInput'
import { UiUser } from './uiState'
import { Alert, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Field, FieldError, FieldGroup, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'

const RETRY_MS = 1500

const GOOGLE_ERRORS: Record<string, string> = {
  not_admin: 'This Google account may not sign in here.',
  cancelled: 'Signing in with Google was cancelled.',
  expired: 'Signing in took too long or began in another window. Try again.',
  failed: 'Google could not confirm who you are. Try again.',
}

/** Read why signing in with Google failed, which the server puts in the address. */
function googleError() {
  const code = new URLSearchParams(window.location.search).get('login_error')
  return code && (GOOGLE_ERRORS[code] ?? GOOGLE_ERRORS.failed)
}

const messageOf = (error: unknown) => (error instanceof Error ? error.message : String(error))

/** Shows its children only to somebody who is signed in. */
export function SessionGate({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [refused, setRefused] = useState(googleError)
  const waiting = session === null || !(session.has_users || session.google)

  // Until there is an answer, and a user who can sign in, keep asking.
  useEffect(() => {
    if (!waiting) return
    let active = true
    let timer: number | undefined
    const load = async () => {
      try {
        const next = await getSession()
        if (active) {
          setSession(next)
          setError(null)
        }
      } catch (e) {
        if (active) setError(messageOf(e))
      }
      if (active) timer = window.setTimeout(load, RETRY_MS)
    }
    load()
    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [waiting])

  // Reloading the page should not show the error again.
  useEffect(() => {
    if (refused) window.history.replaceState(null, '', window.location.pathname)
  }, [refused])

  useEffect(() => {
    const end = () => setSession((current) => current && { ...current, username: null })
    window.addEventListener(SIGNED_OUT, end)
    return () => window.removeEventListener(SIGNED_OUT, end)
  }, [])

  const leave = async () => {
    try {
      setSession(await signOut())
      setRefused(null)
      setError(null)
    } catch (e) {
      setError(messageOf(e))
    }
  }

  const problem = error && (
    <Alert variant="destructive" className="border-destructive/40 px-4 py-3">
      <CircleAlertIcon />
      <AlertTitle>{error}</AlertTitle>
    </Alert>
  )

  if (session?.username) {
    return (
      <UiUser value={session.username}>
        <SignedIn username={session.username} error={error} onLeave={leave}>
          {children}
        </SignedIn>
      </UiUser>
    )
  }

  return (
    <main className="mx-auto grid max-w-md gap-6 px-4 py-10 sm:py-20">
      <header className="grid justify-items-center gap-3">
        <img src="/mascot.svg" alt="" className="w-52" />
        <h1 className="text-2xl leading-tight font-semibold tracking-tight">Nevermore</h1>
      </header>
      {problem}
      {refused && (
        <Alert variant="destructive" className="border-destructive/40 px-4 py-3">
          <CircleAlertIcon />
          <AlertTitle>{refused}</AlertTitle>
        </Alert>
      )}
      {session?.code && <CodeForm code={session.code} onChange={setSession} />}
      {session?.google && !session.code && (
        <Button asChild className="h-11">
          <a href={GOOGLE_SIGN_IN}>Sign in with Google</a>
        </Button>
      )}
      {session?.has_users && !session.code && <SignInForm onSignIn={setSession} />}
      {session && !session.has_users && !session.google && <NoUsers />}
    </main>
  )
}

/** Loads the profile, for the menu and the profile page. */
function SignedIn({
  username,
  error,
  onLeave,
  children,
}: {
  username: string
  error: string | null
  onLeave: () => void
  children: ReactNode
}) {
  const [profile, setProfile] = useState<Profile | null>(null)
  const [profileError, setProfileError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    getProfile().then(
      (next) => active && setProfile(next),
      (e) => active && setProfileError(messageOf(e)),
    )
    return () => {
      active = false
    }
  }, [])

  return (
    <AccountContext
      value={{ username, profile, profileError, setProfile, signOut: onLeave, signOutError: error }}
    >
      {children}
    </AccountContext>
  )
}

function NoUsers() {
  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <h2>Create the first user</h2>
        </CardTitle>
      </CardHeader>
      <CardContent className="grid gap-3">
        <p>Run this in the project folder, with a name of your choice:</p>
        <code className="rounded-lg bg-muted p-3 text-sm wrap-anywhere">
          uv run --package bachataa-whatsapp bachataa-whatsapp set-password NAME
        </code>
      </CardContent>
    </Card>
  )
}

/** The second step: the code that was sent over WhatsApp. */
function CodeForm({
  code: { number_end, sent },
  onChange,
}: {
  code: NonNullable<Session['code']>
  onChange: (session: Session) => void
}) {
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const run = async (step: () => Promise<Session>, done?: string) => {
    if (busy) return
    setBusy(true)
    setError(null)
    setNote(null)
    try {
      onChange(await step())
      if (done) setNote(done)
    } catch (e) {
      setError(messageOf(e))
      setCode('')
    } finally {
      setBusy(false)
    }
  }
  const check = (digits: string) => run(() => enterCode(digits))

  return (
    <form
      aria-labelledby="code-title"
      onSubmit={(event) => {
        event.preventDefault()
        check(code)
      }}
    >
      <Card>
        <CardHeader>
          <CardTitle>
            <h2 id="code-title">Enter the code from WhatsApp</h2>
          </CardTitle>
        </CardHeader>
        <CardContent>
          <FieldGroup>
            {sent ? (
              <p className="text-muted-foreground">
                It was sent to the number that ends in {number_end}, and works for 10 minutes.
              </p>
            ) : (
              <div className="grid gap-3">
                <p>
                  The code could not be sent. If WhatsApp is not connected, run this in the project
                  folder to get one, with your user name:
                </p>
                <code className="rounded-lg bg-muted p-3 text-sm wrap-anywhere">
                  uv run --package bachataa-whatsapp bachataa-whatsapp login-code NAME
                </code>
              </div>
            )}
            <Field>
              <FieldLabel htmlFor="login-code">Code</FieldLabel>
              <CodeInput
                id="login-code"
                autoFocus
                value={code}
                onChange={(digits) => {
                  setCode(digits)
                  if (digits.length === CODE_LENGTH && digits !== code) check(digits)
                }}
              />
            </Field>
            {error && <FieldError>{error}</FieldError>}
            <p role="status" className="empty:hidden">
              {note}
            </p>
            <Button type="submit" className="h-11" aria-disabled={busy}>
              Sign in
            </Button>
            <div className="flex flex-wrap justify-between gap-2">
              <Button
                type="button"
                variant="ghost"
                className="h-11 px-3"
                onClick={() => run(sendCode, 'A new code was sent.')}
              >
                Send a new code
              </Button>
              <Button
                type="button"
                variant="ghost"
                className="h-11 px-3"
                onClick={() => run(cancelSignIn)}
              >
                Start again
              </Button>
            </div>
          </FieldGroup>
        </CardContent>
      </Card>
    </form>
  )
}

function SignInForm({ onSignIn }: { onSignIn: (session: Session) => void }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (busy) return
    setBusy(true)
    setError(null)
    try {
      onSignIn(await signIn(username, password))
    } catch (e) {
      setError(messageOf(e))
      setPassword('')
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} aria-labelledby="sign-in-title">
      <Card>
        <CardHeader>
          <CardTitle>
            <h2 id="sign-in-title">Sign in with a password</h2>
          </CardTitle>
        </CardHeader>
        <CardContent>
          <FieldGroup>
            <Field>
              <FieldLabel htmlFor="username">Email or user name</FieldLabel>
              <Input
                id="username"
                autoComplete="username"
                autoCapitalize="none"
                required
                maxLength={254}
                value={username}
                onChange={(e) => setUsername(e.target.value)}
              />
            </Field>
            <Field>
              <FieldLabel htmlFor="password">Password</FieldLabel>
              <Input
                id="password"
                type="password"
                autoComplete="current-password"
                required
                maxLength={200}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </Field>
            {error && <FieldError>{error}</FieldError>}
            <Button type="submit" className="h-11" aria-disabled={busy}>
              Sign in
            </Button>
          </FieldGroup>
        </CardContent>
      </Card>
    </form>
  )
}
