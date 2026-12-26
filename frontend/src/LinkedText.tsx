import { Fragment } from 'react'

// Only web addresses: messages come from outside, and must not run anything when clicked.
const LINK = /(https?:\/\/[^\s<>"]+)/i

/** Splits off punctuation that belongs to the sentence, not to the address. */
function splitEnd(address: string): [string, string] {
  let end = address.length
  while (end > 0) {
    const last = address[end - 1]
    const link = address.slice(0, end)
    // Some addresses contain brackets themselves, such as those of Wikipedia.
    const unopened = last === ')' && link.split(')').length > link.split('(').length
    if (!unopened && !/[.,;:!?'*\]}»”’…]/.test(last)) break
    end -= 1
  }
  return [address.slice(0, end), address.slice(end)]
}

/** Shows text with its web addresses as links that open in a new tab. */
export function LinkedText({ text }: { text: string }) {
  // Splitting by a group puts the addresses at the odd places.
  return text.split(LINK).map((part, index) => {
    if (index % 2 === 0) return <Fragment key={index}>{part}</Fragment>
    const [address, rest] = splitEnd(part)
    return (
      <Fragment key={index}>
        <a
          href={address}
          target="_blank"
          rel="noopener noreferrer"
          className="rounded-sm underline underline-offset-4 outline-none hover:text-primary focus-visible:ring-3 focus-visible:ring-ring/50"
        >
          {address}
        </a>
        {rest}
      </Fragment>
    )
  })
}
