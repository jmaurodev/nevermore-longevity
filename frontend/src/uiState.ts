import { createContext, useCallback, useContext, useSyncExternalStore } from 'react'

/**
 * What the dashboard remembers between visits: one JSON object per user in localStorage, which
 * never expires. To remember something new, call `useSaved` with a new name; nothing else has to
 * change. Names in use:
 *
 *   page                   the open page
 *   menu.collapsed         whether the side menu shows only its icons
 *   page.scroll            how far each page is scrolled
 *   conversations.open     the open conversation
 *   conversations.search   the text in the search field
 *   conversations.scroll   where each conversation was left
 *   searches.<name>        the period, map and place chosen on the Searches page
 *   process.speed          how fast the How it works page plays
 *   settings.draft         settings that were typed but not saved
 *   table.<name>           columns, their order, and the sorting of a table
 *
 * Anyone who can use this browser profile can read it, also after signing out. Never keep
 * passwords, login codes or messages here.
 */
const PREFIX = 'bachataa.ui.'
// Raise it when the meaning of a name changes. Older states are then ignored.
const VERSION = 1

type Values = Record<string, unknown>

function read(user: string): Values {
  try {
    const stored: unknown = JSON.parse(localStorage.getItem(PREFIX + user) ?? 'null')
    if (isRecord(stored) && stored.version === VERSION && isRecord(stored.values)) {
      return stored.values
    }
  } catch {
    // Damaged, or the browser blocks storage: begin with the defaults.
  }
  return {}
}

const states = new Map<string, Values>()
const listeners = new Set<() => void>()

function valuesOf(user: string) {
  let values = states.get(user)
  if (!values) states.set(user, (values = read(user)))
  return values
}

function write(user: string, name: string, value: unknown) {
  states.set(user, { ...valuesOf(user), [name]: value })
  try {
    // Read again, to keep what another browser tab has saved under other names.
    const values = { ...read(user), [name]: value }
    localStorage.setItem(PREFIX + user, JSON.stringify({ version: VERSION, values }))
  } catch {
    // Full or blocked: it still works until the page is closed.
  }
  listeners.forEach((listener) => listener())
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

/** The user whose state is used. */
export const UiUser = createContext('')

/**
 * Like `useState`, but remembered between visits. `isValid` checks what was stored, which can
 * come from an older version of the page. `fallback` must be the same object on every call.
 */
export function useSaved<T>(
  name: string,
  fallback: T,
  isValid: (value: unknown) => value is T,
): [T, (value: T) => void] {
  const user = useContext(UiUser)
  const stored = useSyncExternalStore(subscribe, () => valuesOf(user)[name])
  const save = useCallback((value: T) => write(user, name, value), [user, name])
  return [isValid(stored) ? stored : fallback, save]
}

export const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value)
export const isString = (value: unknown): value is string => typeof value === 'string'
export const isBoolean = (value: unknown): value is boolean => typeof value === 'boolean'
export const isTextOrNull = (value: unknown): value is string | null =>
  value === null || isString(value)
export const isTextList = (value: unknown): value is string[] =>
  Array.isArray(value) && value.every(isString)
export const isNumbers = (value: unknown): value is Record<string, number> =>
  isRecord(value) && Object.values(value).every((item) => typeof item === 'number')
