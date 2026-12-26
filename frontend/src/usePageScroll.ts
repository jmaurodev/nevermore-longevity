import { useEffect, useEffectEvent, useLayoutEffect } from 'react'
import { isNumbers, useSaved } from './uiState'

const NOWHERE: Record<string, number> = {}
const SAVE_DELAY = 150
// Pages grow while they load. After this time, the reader's place is given up.
const RESTORE_MS = 4000

/** Remembers how far each page is scrolled, and goes back there when it is shown again. */
export function usePageScroll(page: string) {
  const [places, setPlaces] = useSaved('page.scroll', NOWHERE, isNumbers)
  const placeOf = useEffectEvent((name: string) => places[name] ?? 0)
  const save = useEffectEvent((name: string, y: number) => {
    if (y !== (places[name] ?? 0)) setPlaces({ ...places, [name]: y })
  })

  useEffect(() => {
    // Otherwise the browser scrolls too, at another moment.
    window.history.scrollRestoration = 'manual'
  }, [])

  useLayoutEffect(() => {
    const target = placeOf(page)
    let restoring = true
    let timer: number | undefined

    const done = () => {
      restoring = false
      observer.disconnect()
      window.clearTimeout(limit)
    }
    const go = () => {
      if (!restoring) return
      window.scrollTo(0, target)
      if (Math.abs(window.scrollY - target) < 2) done()
    }
    const observer = new ResizeObserver(go)
    const limit = window.setTimeout(done, RESTORE_MS)
    const onScroll = () => {
      if (restoring) return
      window.clearTimeout(timer)
      const y = Math.round(window.scrollY)
      timer = window.setTimeout(() => save(page, y), SAVE_DELAY)
    }
    const takeOver = ['wheel', 'touchstart', 'keydown', 'pointerdown'] as const

    observer.observe(document.body)
    go()
    window.addEventListener('scroll', onScroll, { passive: true })
    takeOver.forEach((name) => window.addEventListener(name, done, { passive: true }))
    return () => {
      done()
      window.clearTimeout(timer)
      window.removeEventListener('scroll', onScroll)
      takeOver.forEach((name) => window.removeEventListener(name, done))
    }
  }, [page])
}
