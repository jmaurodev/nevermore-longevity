export type State = 'stopped' | 'connecting' | 'waiting_for_scan' | 'connected'

export interface Status {
  state: State
  qr: string | null
  account: string | null
  error: string | null
  /** Whether the Searches page is turned on. */
  show_searches: boolean
  show_keywords: boolean
}

export interface Settings {
  responding: boolean
  instructions: string
  allowed_numbers: string[]
}

export interface IncomingMessage {
  id: number
  sender: string
  received_at: number
  text: string
  english: string | null
  has_audio: boolean
}

export interface ConversationSummary {
  /** A phone number, or "self" for the owner's own chat. */
  contact: string
  count: number
  last_at: number
  preview: string
}

export interface ConversationEntry {
  id: number
  from_bot: boolean
  at: number
  text: string
  english: string | null
  has_audio: boolean
}

export interface Keyword {
  word: string
  /** The number of messages that use it. */
  count: number
}

export interface Place {
  /** "BR" for a country, "BR-SP" for a Brazilian state. */
  code: string
  searches: number
  people: number
  /** The most used terms there. */
  terms: string[]
}

export interface Term {
  term: string
  searches: number
  people: number
}

export interface Searches {
  countries: Place[]
  states: Place[]
  /** Searches from numbers whose country is unknown. */
  unplaced: number
  /** The terms of the chosen place, or of everywhere, and how many searches they come from. */
  terms: Term[]
  searches: number
}

export interface Session {
  username: string | null
  /** Whether anyone has a password. Set on the command line. */
  has_users: boolean
  /** Whether signing in with Google is set up. */
  google: boolean
  /** Set while a login waits for the code from WhatsApp. */
  code: { number_end: string; sent: boolean } | null
}

export interface SecondFactor {
  /** The digits of the number that gets the codes, or null while this is off. */
  number: string | null
}

export interface CacheDay {
  /** Such as 2026-01-31. */
  day: string
  hit: number
  miss: number
  /** Follow-ups, images and personal messages, which are never answered from the cache. */
  skipped: number
  unavailable: number
}

export interface QueueItem {
  contact: string
  accepted_at: number
  working: boolean
}

export interface SystemStatus {
  now: number
  cache: { enabled: boolean; available: boolean; entries: number | null; days: CacheDay[] }
  queue: {
    enabled: boolean
    connected: boolean
    consuming: boolean
    concurrency: number
    stored: number | null
    items: QueueItem[]
    finished: number
    average_seconds: number | null
  }
}

export interface NewDispute {
  claim: string
  verdict: string
  risk: string
  reasoning: string
  sources: string[]
  /** That the user knows it will be public. */
  public: true
}

export interface Juror {
  address: string
  state: 'waiting' | 'drawn' | 'committed' | 'revealed'
  /** Secret until it is revealed. */
  vote: number | null
  /** Whether the vote matches the final ruling. */
  coherent: boolean | null
}

export interface Dispute extends Omit<NewDispute, 'public'> {
  id: number
  created_at: number
  simulated: boolean
  chain: string
  filing: 'pending' | 'filed' | 'failed' | 'unknown'
  evidence: 'pending' | 'submitted' | 'failed' | 'unknown'
  problem: string | null
  /** Kinds of personal data that were removed from the text. */
  redacted: string[]
  core_id: string | null
  /** Evidence, Commit, Vote, Appeal or Executed. */
  status: string | null
  ruling: number | null
  final: boolean
  /** When the period ends, in seconds. */
  deadline: number | null
  /** Only of simulated disputes. */
  jurors: Juror[]
}

export interface Disputes {
  mode: 'off' | 'mock' | 'live'
  question: string
  /** What each ruling number means. */
  rulings: Record<string, string>
  verdicts: string[]
  risks: string[]
  disputes: Dispute[]
}

/** What a user can edit about themselves. Empty means not given. */
export interface ProfileDetails {
  full_name: string
  email: string
  phone: string
}

export interface Profile extends ProfileDetails {
  username: string
  /** Changes with every new photo. */
  photo_version: string | null
  /** Whoever signs in only with Google has none to change. */
  has_password: boolean
}

/** Sent to `window` when the server no longer accepts the session. */
export const SIGNED_OUT = 'bachataa:signed-out'

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api/${path}`, {
      method,
      // A file is sent as it is, and the browser adds its type.
      headers:
        body === undefined || body instanceof Blob
          ? undefined
          : { 'Content-Type': 'application/json' },
      body: body === undefined || body instanceof Blob ? body : JSON.stringify(body),
    })
  } catch {
    throw new Error('Cannot reach the Nevermore server. Is it running?')
  }
  if (!response.ok) {
    if (response.status === 401 && path !== 'login') window.dispatchEvent(new Event(SIGNED_OUT))
    const data = await response.json().catch(() => null)
    // FastAPI sends a list of problems when a value is invalid.
    const detail = Array.isArray(data?.detail) ? data.detail[0]?.msg : data?.detail
    throw new Error(
      typeof detail === 'string'
        ? detail.replace(/^Value error, /, '')
        : `The server answered with an error (${response.status}).`,
    )
  }
  return response.status === 204 ? (undefined as T) : response.json()
}

export const getSession = () => request<Session>('GET', 'session')
export const signIn = (username: string, password: string) =>
  request<Session>('POST', 'login', { username, password })
export const enterCode = (code: string) => request<Session>('POST', 'login/code', { code })
export const sendCode = () => request<Session>('POST', 'login/code/send')
export const cancelSignIn = () => request<Session>('POST', 'login/cancel')
export const GOOGLE_SIGN_IN = '/api/login/google'
export const signOut = () => request<Session>('POST', 'logout')
export const getStatus = () => request<Status>('GET', 'status')
export const startBot = () => request<Status>('POST', 'start')
export const stopBot = () => request<Status>('POST', 'stop')
export const getMessages = () => request<IncomingMessage[]>('GET', 'messages')
export const audioUrl = (messageId: number) => `/api/messages/${messageId}/audio`
export const getConversations = () => request<ConversationSummary[]>('GET', 'conversations')
export const getConversation = (contact: string) =>
  request<ConversationEntry[]>('GET', `conversations/${encodeURIComponent(contact)}`)
export const getKeywords = () => request<Keyword[]>('GET', 'keywords')
/** `days` is 0 for all time. */
export const getSearches = (days: number, place: string | null) =>
  request<Searches>('GET', `searches?days=${days}${place ? `&place=${encodeURIComponent(place)}` : ''}`)
export const getProfile = () => request<Profile>('GET', 'profile')
export const saveProfile = (details: ProfileDetails) =>
  request<Profile>('PUT', 'profile', details)
export const savePhoto = (photo: Blob) => request<Profile>('PUT', 'profile/photo', photo)
export const removePhoto = () => request<Profile>('DELETE', 'profile/photo')
export const photoUrl = (version: string) => `/api/profile/photo?v=${encodeURIComponent(version)}`
export const changePassword = (current: string, next: string) =>
  request<void>('POST', 'profile/password', { current, new: next })
export const getSecondFactor = () => request<SecondFactor>('GET', 'profile/second-factor')
export const startSecondFactor = (number: string, password: string) =>
  request<void>('POST', 'profile/second-factor', { number, password })
export const confirmSecondFactor = (code: string) =>
  request<SecondFactor>('POST', 'profile/second-factor/confirm', { code })
export const stopSecondFactor = (password: string) =>
  request<SecondFactor>('POST', 'profile/second-factor/off', { password })
export const getSystem = () => request<SystemStatus>('GET', 'system')
export const getDisputes = () => request<Disputes>('GET', 'disputes')
export const fileDispute = (dispute: NewDispute) =>
  request<Disputes>('POST', 'disputes', dispute)
export const getSettings = () => request<Settings>('GET', 'settings')
export const saveSettings = (settings: Settings) =>
  request<Settings>('PUT', 'settings', settings)
