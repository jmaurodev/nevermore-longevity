import { Input } from '@/components/ui/input'

export const CODE_LENGTH = 6

/** One field for the whole code, so that phones can fill it in and it can be pasted. */
export function CodeInput({
  id,
  value,
  onChange,
  autoFocus,
}: {
  id: string
  value: string
  onChange: (code: string) => void
  autoFocus?: boolean
}) {
  return (
    <Input
      id={id}
      className="h-14 text-center text-2xl tracking-[0.4em] tabular-nums"
      inputMode="numeric"
      autoComplete="one-time-code"
      autoFocus={autoFocus}
      required
      pattern="[0-9]{6}"
      title="The 6 digits of the code"
      value={value}
      // Not with maxLength, which would cut a pasted "123 456" too early.
      onChange={(e) => onChange(e.target.value.replace(/\D/g, '').slice(0, CODE_LENGTH))}
    />
  )
}
