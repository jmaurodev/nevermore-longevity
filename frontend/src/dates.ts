// The words are English, like the rest of the page. The hours follow the browser's settings.
const LANGUAGE = 'en-GB'

const sameDay = (a: Date, b: Date) => a.toDateString() === b.toDateString()

/** Returns "Today" or "Yesterday", or null for any other day. */
function nearDay(date: Date) {
  const now = new Date()
  if (sameDay(date, now)) return 'Today'
  const yesterday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1)
  return sameDay(date, yesterday) ? 'Yesterday' : null
}

const yearIfOther = (date: Date) =>
  date.getFullYear() === new Date().getFullYear() ? undefined : 'numeric'

export const timeOfDay = (date: Date) =>
  date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })

/** The heading above the messages of one day. */
export const dayLabel = (date: Date) =>
  nearDay(date) ??
  date.toLocaleDateString(LANGUAGE, {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    year: yearIfOther(date),
  })

/** As short as possible: the hour for today, the day for anything older. */
export function shortDate(date: Date) {
  const near = nearDay(date)
  if (near === 'Today') return timeOfDay(date)
  return (
    near ??
    date.toLocaleDateString(LANGUAGE, { day: 'numeric', month: 'short', year: yearIfOther(date) })
  )
}
