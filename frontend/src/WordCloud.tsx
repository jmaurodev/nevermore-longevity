import { useEffect, useState } from 'react'
import { CircleAlertIcon, CloudIcon } from 'lucide-react'
import { getKeywords, type Keyword } from './api'
import { Alert, AlertTitle } from '@/components/ui/alert'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia } from '@/components/ui/empty'
import { cn } from '@/utils/utils'

/** `version` changes when there are new messages or replies. */
export function WordCloud({ version }: { version: number }) {
  const [keywords, setKeywords] = useState<Keyword[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    getKeywords().then(
      (next) => {
        if (!active) return
        setKeywords(next)
        setError(null)
      },
      (e) => active && setError(e instanceof Error ? e.message : String(e)),
    )
    return () => {
      active = false
    }
  }, [version])

  return (
    <section aria-label="Keywords" className="grid gap-4">
      {error && (
        <Alert variant="destructive" className="border-destructive/40">
          <CircleAlertIcon />
          <AlertTitle>{error}</AlertTitle>
        </Alert>
      )}
      <Card className="[--card-spacing:--spacing(5)] sm:[--card-spacing:--spacing(6)]">
        <CardHeader>
          <CardTitle>
            <h2>Keywords in questions</h2>
          </CardTitle>
          <CardDescription>
            The bigger the word, the more messages use it. The number says how many.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {!keywords && !error && <p className="text-muted-foreground">Loading</p>}
          {keywords?.length === 0 && (
            <Empty>
              <EmptyHeader>
                <EmptyMedia variant="icon">
                  <CloudIcon />
                </EmptyMedia>
                <EmptyDescription>
                  Keywords from the messages you receive will appear here.
                </EmptyDescription>
              </EmptyHeader>
            </Empty>
          )}
          {keywords && keywords.length > 0 && <Cloud keywords={keywords} />}
        </CardContent>
      </Card>
    </section>
  )
}

function Cloud({ keywords }: { keywords: Keyword[] }) {
  const roots = keywords.map((keyword) => Math.sqrt(keyword.count))
  const smallest = Math.min(...roots)
  const range = Math.max(...roots) - smallest
  // In alphabetical order, which mixes the sizes and makes a word easy to find.
  const sorted = keywords.toSorted((a, b) => a.word.localeCompare(b.word))
  return (
    <ul className="flex flex-wrap items-baseline justify-center gap-x-5 gap-y-2">
      {sorted.map(({ word, count }) => {
        // From 0 for the rarest to 1 for the most used.
        const weight = range ? (Math.sqrt(count) - smallest) / range : 0
        return (
          <li key={word} className="max-w-full leading-tight wrap-anywhere">
            <span
              // Smaller steps on narrow screens, so that long words fit.
              style={{ fontSize: `calc(1rem + ${weight.toFixed(3)} * min(2rem, 5vw))` }}
              className={cn(
                weight > 0.66
                  ? 'font-semibold text-primary'
                  : weight > 0.33
                    ? 'font-medium'
                    : 'text-muted-foreground',
              )}
            >
              {word}
            </span>{' '}
            <span className="text-xs text-muted-foreground tabular-nums">
              {count}
              <span className="sr-only"> {count === 1 ? 'message' : 'messages'}</span>
            </span>
          </li>
        )
      })}
    </ul>
  )
}
