import { useRef, useState, type ChangeEvent, type FormEvent } from 'react'
import { CircleAlertIcon, UserIcon, XIcon } from 'lucide-react'
import { Dialog } from 'radix-ui'
import { useAccount } from './account'
import {
  changePassword,
  photoUrl,
  removePhoto,
  savePhoto,
  saveProfile,
  type Profile,
  type ProfileDetails,
} from './api'
import { SecondFactorCard } from './SecondFactor'
import { Alert, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardFooter, CardHeader, CardTitle } from '@/components/ui/card'
import { Field, FieldDescription, FieldError, FieldGroup, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { cn } from '@/utils/utils'

const CARD = '[--card-spacing:--spacing(5)] sm:[--card-spacing:--spacing(6)]'
const PHOTO_SIZE = 512
// The same as on the server.
const MIN_PASSWORD_LENGTH = 12
const MAX_PASSWORD_LENGTH = 200

type Result = { ok: boolean; text: string }

const messageOf = (error: unknown) => (error instanceof Error ? error.message : String(error))
const failed = (error: unknown): Result => ({ ok: false, text: messageOf(error) })

/** The photo, or else the first letter of the name. */
export function Avatar({ profile, className }: { profile: Profile | null; className?: string }) {
  const letter = [...(profile?.full_name || profile?.username || '')][0]
  return (
    <span
      aria-hidden
      className={cn(
        'grid shrink-0 place-items-center overflow-hidden rounded-full bg-secondary font-medium text-secondary-foreground',
        className,
      )}
    >
      {profile?.photo_version ? (
        <img src={photoUrl(profile.photo_version)} alt="" className="size-full object-cover" />
      ) : (
        (letter?.toUpperCase() ?? <UserIcon className="size-1/2" />)
      )}
    </span>
  )
}

/**
 * Cuts out the middle square and makes it small. Drawing it again also leaves out what cameras
 * add to a file, such as the place where the photo was taken.
 */
async function preparePhoto(file: File): Promise<Blob> {
  const image = await createImageBitmap(file).catch(() => {
    throw new Error('This file cannot be read as a photo. Try a JPEG or PNG image.')
  })
  const side = Math.min(image.width, image.height)
  const size = Math.min(side, PHOTO_SIZE)
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = size
  const context = canvas.getContext('2d')!
  // JPEG has no transparency, which would turn black.
  context.fillStyle = '#ffffff'
  context.fillRect(0, 0, size, size)
  const [x, y] = [(image.width - side) / 2, (image.height - side) / 2]
  context.drawImage(image, x, y, side, side, 0, 0, size, size)
  image.close()
  return new Promise((resolve, reject) =>
    canvas.toBlob(
      (blob) => (blob ? resolve(blob) : reject(new Error('The photo could not be prepared.'))),
      'image/jpeg',
      0.88,
    ),
  )
}

export function ProfilePage() {
  const { profile, profileError: error, setProfile: onChange } = useAccount()
  return (
    <div className="mx-auto grid w-full max-w-2xl grid-cols-[minmax(0,1fr)] gap-4">
      {!profile && !error && <p className="text-muted-foreground">Loading</p>}
      {!profile && error && (
        <Alert variant="destructive" className="border-destructive/40 px-4 py-3">
          <CircleAlertIcon />
          <AlertTitle>{error}</AlertTitle>
        </Alert>
      )}
      {profile && (
        <>
          <PhotoCard profile={profile} onChange={onChange} />
          <DetailsForm profile={profile} onChange={onChange} />
          <SecondFactorCard profile={profile} />
          <PasswordCard profile={profile} />
        </>
      )}
    </div>
  )
}

function ResultText({ result }: { result: Result | null }) {
  return (
    <>
      <p role="status">{result?.ok && result.text}</p>
      {result && !result.ok && (
        <FieldError className="basis-full first-letter:uppercase">{result.text}</FieldError>
      )}
    </>
  )
}

/** The small photo, which opens the whole one. */
function PhotoViewer({ profile, version }: { profile: Profile; version: string }) {
  return (
    <Dialog.Root>
      <Dialog.Trigger
        aria-label="Show photo"
        className="cursor-pointer rounded-full outline-none hover:opacity-90 focus-visible:ring-3 focus-visible:ring-ring/50"
      >
        <Avatar profile={profile} className="size-20" />
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-20 bg-black/70" />
        <Dialog.Content
          aria-describedby={undefined}
          className="fixed inset-0 z-30 m-auto size-[min(32rem,90vw,80dvh)] outline-none"
        >
          <Dialog.Title className="sr-only">Your photo</Dialog.Title>
          <img
            src={photoUrl(version)}
            alt="Your profile photo"
            // As large as it is stored, or as fits on the screen.
            className="size-full rounded-xl bg-card object-cover"
          />
          <Dialog.Close asChild>
            <Button
              type="button"
              variant="secondary"
              className="absolute top-2 right-2 size-11 rounded-full"
              aria-label="Close photo"
            >
              <XIcon className="size-5" />
            </Button>
          </Dialog.Close>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}

function PhotoCard({
  profile,
  onChange,
}: {
  profile: Profile
  onChange: (profile: Profile) => void
}) {
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<Result | null>(null)
  const input = useRef<HTMLInputElement>(null)

  const run = async (change: () => Promise<Profile>, done: string) => {
    if (busy) return
    setBusy(true)
    setResult(null)
    try {
      onChange(await change())
      setResult({ ok: true, text: done })
    } catch (e) {
      setResult(failed(e))
    } finally {
      setBusy(false)
    }
  }

  const choose = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    // Or choosing the same file again would do nothing.
    event.target.value = ''
    if (file) run(async () => savePhoto(await preparePhoto(file)), 'Photo saved.')
  }

  return (
    <Card className={CARD} role="region" aria-labelledby="photo-title">
      <CardContent className="flex flex-wrap items-center gap-5">
        {profile.photo_version ? (
          <PhotoViewer profile={profile} version={profile.photo_version} />
        ) : (
          <Avatar profile={profile} className="size-20 text-3xl" />
        )}
        <div className="grid gap-3">
          <h2 id="photo-title" className="text-base font-medium">
            Photo
          </h2>
          <div className="flex flex-wrap items-center gap-2">
            <input
              ref={input}
              type="file"
              accept="image/*"
              hidden
              aria-label="Photo file"
              onChange={choose}
            />
            <Button
              type="button"
              variant="outline"
              className="h-11 px-4"
              aria-disabled={busy}
              onClick={() => !busy && input.current?.click()}
            >
              {profile.photo_version ? 'Change photo' : 'Upload photo'}
            </Button>
            {profile.photo_version && (
              <Button
                type="button"
                variant="ghost"
                className="h-11 px-4"
                aria-disabled={busy}
                onClick={() => run(removePhoto, 'Photo removed.')}
              >
                Remove
              </Button>
            )}
          </div>
        </div>
        <div className="basis-full empty:hidden">
          <ResultText result={result} />
        </div>
      </CardContent>
    </Card>
  )
}

function DetailsForm({
  profile,
  onChange,
}: {
  profile: Profile
  onChange: (profile: Profile) => void
}) {
  const [details, setDetails] = useState<ProfileDetails>({
    full_name: profile.full_name,
    email: profile.email,
    phone: profile.phone,
  })
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<Result | null>(null)
  const changed = (Object.keys(details) as (keyof ProfileDetails)[]).some(
    (name) => details[name].trim() !== profile[name],
  )

  const edit = (name: keyof ProfileDetails) => (event: ChangeEvent<HTMLInputElement>) => {
    setDetails({ ...details, [name]: event.target.value })
    setResult(null)
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (busy) return
    setBusy(true)
    setResult(null)
    try {
      onChange(await saveProfile(details))
      setResult({ ok: true, text: 'Saved.' })
    } catch (e) {
      setResult(failed(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} aria-labelledby="details-title">
      <Card className={CARD}>
        <CardHeader>
          <CardTitle>
            <h2 id="details-title">Personal details</h2>
          </CardTitle>
        </CardHeader>
        <CardContent>
          <FieldGroup>
            <Field>
              <FieldLabel htmlFor="full-name">Name</FieldLabel>
              <Input
                id="full-name"
                autoComplete="name"
                maxLength={100}
                value={details.full_name}
                readOnly={busy}
                onChange={edit('full_name')}
              />
            </Field>
            <Field>
              <FieldLabel htmlFor="email">Email</FieldLabel>
              <Input
                id="email"
                type="email"
                autoComplete="email"
                maxLength={254}
                value={details.email}
                readOnly={busy}
                onChange={edit('email')}
              />
            </Field>
            <Field>
              <FieldLabel htmlFor="phone">Phone</FieldLabel>
              <Input
                id="phone"
                type="tel"
                autoComplete="tel"
                maxLength={30}
                pattern="\+?[0-9 \(\)\-]+"
                title="Digits, spaces, brackets and dashes, with an optional + in front"
                placeholder="+55 21 5555 0100"
                value={details.phone}
                readOnly={busy}
                onChange={edit('phone')}
              />
            </Field>
            <FieldDescription>
              Only shown here. The assistant does not see these details. You sign in as{' '}
              <span className="font-medium text-foreground wrap-anywhere">{profile.username}</span>,
              which stays the same.
            </FieldDescription>
          </FieldGroup>
        </CardContent>
        <CardFooter className="flex-wrap gap-x-4 gap-y-2">
          <Button type="submit" className="h-11 min-w-28 px-6" disabled={!changed} aria-disabled={busy}>
            Save
          </Button>
          <ResultText result={result} />
        </CardFooter>
      </Card>
    </form>
  )
}

function PasswordCard({ profile }: { profile: Profile }) {
  return (
    <Card className={CARD} role="region" aria-labelledby="password-title">
      <CardHeader>
        <CardTitle>
          <h2 id="password-title">Password</h2>
        </CardTitle>
      </CardHeader>
      <CardContent>
        {profile.has_password ? (
          <PasswordForm username={profile.username} />
        ) : (
          <p className="text-muted-foreground">
            You sign in with Google, so there is no password to change here.
          </p>
        )}
      </CardContent>
    </Card>
  )
}

function PasswordForm({ username }: { username: string }) {
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [again, setAgain] = useState('')
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<Result | null>(null)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (busy) return
    if (next !== again) {
      setResult({ ok: false, text: 'The new passwords are not the same.' })
      return
    }
    setBusy(true)
    setResult(null)
    try {
      await changePassword(current, next)
      setCurrent('')
      setNext('')
      setAgain('')
      setResult({ ok: true, text: 'Password changed. Your other sessions have ended.' })
    } catch (e) {
      setResult(failed(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} aria-labelledby="password-title">
      <FieldGroup>
        {/* Tells password managers whose password this is. */}
        <input type="text" autoComplete="username" value={username} readOnly hidden />
        <Field>
          <FieldLabel htmlFor="current-password">Current password</FieldLabel>
          <Input
            id="current-password"
            type="password"
            autoComplete="current-password"
            required
            maxLength={MAX_PASSWORD_LENGTH}
            value={current}
            onChange={(e) => setCurrent(e.target.value)}
          />
        </Field>
        <Field>
          <FieldLabel htmlFor="new-password">New password</FieldLabel>
          <Input
            id="new-password"
            type="password"
            autoComplete="new-password"
            required
            minLength={MIN_PASSWORD_LENGTH}
            maxLength={MAX_PASSWORD_LENGTH}
            aria-describedby="new-password-help"
            value={next}
            onChange={(e) => setNext(e.target.value)}
          />
          <FieldDescription id="new-password-help">
            At least {MIN_PASSWORD_LENGTH} characters.
          </FieldDescription>
        </Field>
        <Field>
          <FieldLabel htmlFor="again">New password, again</FieldLabel>
          <Input
            id="again"
            type="password"
            autoComplete="new-password"
            required
            maxLength={MAX_PASSWORD_LENGTH}
            value={again}
            onChange={(e) => setAgain(e.target.value)}
          />
        </Field>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <Button type="submit" className="h-11 px-6" aria-disabled={busy}>
            Change password
          </Button>
          <ResultText result={result} />
        </div>
      </FieldGroup>
    </form>
  )
}
