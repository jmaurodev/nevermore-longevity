import { createContext, useContext } from 'react'
import type { Profile } from './api'

/** Who is signed in. */
export interface Account {
  username: string
  /** Null while it loads, or if that failed. */
  profile: Profile | null
  /** Why the profile could not be loaded. */
  profileError: string | null
  setProfile: (profile: Profile) => void
  signOut: () => void
  /** Why signing out failed. */
  signOutError: string | null
}

export const AccountContext = createContext<Account | null>(null)

export function useAccount(): Account {
  const account = useContext(AccountContext)
  if (!account) throw new Error('Only for pages behind the login')
  return account
}
