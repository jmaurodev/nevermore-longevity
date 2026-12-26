import { useEffect, useEffectEvent } from 'react'

export type Topic = 'status' | 'messages' | 'system'

const RETRY_MS = 2000

/**
 * Calls `onChange` with what changed on the server: everything at first and after each
 * reconnection, since changes can have been missed. Calls `onLost` when the connection breaks.
 */
export function useServerEvents(onChange: (topics: Topic[]) => void, onLost: () => void) {
  const changed = useEffectEvent(onChange)
  const lost = useEffectEvent(onLost)

  useEffect(() => {
    let source: EventSource | undefined
    let timer: number | undefined

    const close = () => {
      window.clearTimeout(timer)
      source?.close()
      source = undefined
    }
    const open = () => {
      const current = new EventSource('/api/events')
      source = current
      current.addEventListener('change', (event) => changed(JSON.parse(event.data)))
      current.onerror = () => {
        lost()
        // The browser reconnects by itself, except after an error response.
        if (current.readyState === EventSource.CLOSED) timer = window.setTimeout(open, RETRY_MS)
      }
    }
    // Browsers allow only six connections to a server, shared by all tabs: hidden ones let go.
    const follow = () => {
      close()
      if (!document.hidden) open()
    }

    document.addEventListener('visibilitychange', follow)
    follow()
    return () => {
      document.removeEventListener('visibilitychange', follow)
      close()
    }
  }, [])
}
