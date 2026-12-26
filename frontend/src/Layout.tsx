import { useState, type ReactNode } from 'react'
import {
  LogOutIcon,
  MenuIcon,
  PanelLeftCloseIcon,
  PanelLeftOpenIcon,
  XIcon,
  type LucideIcon,
} from 'lucide-react'
import { Dialog } from 'radix-ui'
import { useAccount } from './account'
import { Avatar } from './Profile'
import { isBoolean, useSaved } from './uiState'
import { Button } from '@/components/ui/button'
import { cn } from '@/utils/utils'

export interface MenuPage {
  id: string
  label: string
  icon: LucideIcon
}

/** What the assistant is doing, shown on every page. */
export interface Condition {
  label: string
  icon: ReactNode
  tone: 'good' | 'bad' | 'neutral'
}

interface MenuProps {
  pages: readonly MenuPage[]
  current: string
  onOpen: (id: string) => void
  condition: Condition
}

const TONES = { good: 'text-success', bad: 'text-destructive', neutral: 'text-foreground' }

/**
 * The menu beside the page. It can be reduced to its icons, which is remembered. On screens
 * too narrow for both, it slides in from the side instead.
 */
export function Layout({ children, ...menu }: MenuProps & { children: ReactNode }) {
  const [collapsed, setCollapsed] = useSaved('menu.collapsed', false, isBoolean)
  const [open, setOpen] = useState(false)
  const { pages, current, condition, onOpen } = menu
  const title = pages.find(({ id }) => id === current)?.label ?? 'Your profile'

  return (
    <div className="lg:flex">
      <aside
        className={cn(
          'sticky top-0 hidden h-dvh shrink-0 flex-col border-r bg-card lg:flex',
          collapsed ? 'w-17' : 'w-60',
        )}
      >
        <Menu {...menu} collapsed={collapsed}>
          <Button
            type="button"
            variant="ghost"
            className="size-11 text-muted-foreground"
            aria-label={collapsed ? 'Expand menu' : 'Collapse menu'}
            title={collapsed ? 'Expand menu' : 'Collapse menu'}
            onClick={() => setCollapsed(!collapsed)}
          >
            {collapsed ? (
              <PanelLeftOpenIcon className="size-5" />
            ) : (
              <PanelLeftCloseIcon className="size-5" />
            )}
          </Button>
        </Menu>
      </aside>

      <header className="sticky top-0 z-10 flex h-14 items-center gap-2 border-b bg-card px-2 lg:hidden">
        <Dialog.Root open={open} onOpenChange={setOpen}>
          <Dialog.Trigger asChild>
            <Button type="button" variant="ghost" className="size-11" aria-label="Open menu">
              <MenuIcon className="size-5" />
            </Button>
          </Dialog.Trigger>
          <Dialog.Portal>
            <Dialog.Overlay className="fixed inset-0 z-20 bg-black/40" />
            <Dialog.Content
              aria-describedby={undefined}
              className="fixed inset-y-0 left-0 z-30 flex w-72 max-w-[85vw] flex-col border-r bg-card outline-none"
            >
              <Dialog.Title className="sr-only">Menu</Dialog.Title>
              <Dialog.Close asChild>
                <Button
                  type="button"
                  variant="ghost"
                  className="absolute top-2.5 right-2 size-11"
                  aria-label="Close menu"
                >
                  <XIcon className="size-5" />
                </Button>
              </Dialog.Close>
              <Menu
                {...menu}
                onOpen={(id) => {
                  onOpen(id)
                  setOpen(false)
                }}
              />
            </Dialog.Content>
          </Dialog.Portal>
        </Dialog.Root>
        <span aria-hidden className="min-w-0 flex-1 truncate text-base font-medium">
          {title}
        </span>
        <Button
          type="button"
          variant="ghost"
          className={cn('h-11 px-3', TONES[condition.tone])}
          onClick={() => onOpen('assistant')}
        >
          {condition.icon}
          <span className="max-sm:sr-only">{condition.label}</span>
        </Button>
      </header>

      {/* Read aloud when it changes, which a button is not. */}
      <span role="status" className="sr-only">
        {condition.label}
      </span>
      <main className="grid min-w-0 flex-1 grid-cols-[minmax(0,1fr)] content-start gap-4 p-4 lg:p-6">
        <h1 className="sr-only">{title}</h1>
        {children}
      </main>
    </div>
  )
}

function Menu({
  pages,
  current,
  onOpen,
  condition,
  collapsed = false,
  children,
}: MenuProps & {
  collapsed?: boolean
  /** Shown beside the logo. */
  children?: ReactNode
}) {
  const { username, profile, signOut } = useAccount()
  return (
    <>
      <div
        className={cn(
          'flex shrink-0 items-center gap-3',
          collapsed ? 'flex-col gap-2 pt-4' : 'h-16 pr-2 pl-4',
        )}
      >
        <img src="/favicon.svg" alt="" className="size-8" />
        <span className={cn('flex-1 text-xl font-semibold tracking-tight', collapsed && 'sr-only')}>
          Nevermore
        </span>
        {children}
      </div>
      <nav aria-label="Pages" className="relative min-h-0 flex-1 overflow-y-auto px-3 py-2">
        <ul className="grid gap-1">
          {pages.map(({ id, label, icon: Icon }) => (
            <li key={id}>
              <MenuButton
                icon={<Icon />}
                label={label}
                current={id === current}
                collapsed={collapsed}
                onClick={() => onOpen(id)}
              />
            </li>
          ))}
        </ul>
      </nav>
      <div className="grid gap-1 border-t p-3">
        <MenuButton
          icon={condition.icon}
          label={condition.label}
          collapsed={collapsed}
          className={TONES[condition.tone]}
          onClick={() => onOpen('assistant')}
        />
        <MenuButton
          icon={<Avatar profile={profile} className="-mx-1 size-7 text-xs" />}
          label={profile?.full_name || username}
          hint="Your profile"
          current={current === 'profile'}
          collapsed={collapsed}
          onClick={() => onOpen('profile')}
        />
        <MenuButton icon={<LogOutIcon />} label="Sign out" collapsed={collapsed} onClick={signOut} />
      </div>
    </>
  )
}

function MenuButton({
  icon,
  label,
  hint,
  current = false,
  collapsed,
  className,
  onClick,
}: {
  icon: ReactNode
  label: string
  /** Says where it leads, if the label does not. */
  hint?: string
  current?: boolean
  collapsed: boolean
  className?: string
  onClick: () => void
}) {
  return (
    <button
      type="button"
      aria-current={current ? 'page' : undefined}
      // Without the words, a mouse still finds out what an icon means.
      title={collapsed ? [label, hint].filter(Boolean).join(', ') : undefined}
      onClick={onClick}
      className={cn(
        'flex h-11 w-full cursor-pointer items-center gap-3 rounded-lg px-3 text-left text-sm font-medium outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50 [&>svg]:size-5 [&>svg]:shrink-0',
        current && 'bg-secondary text-primary hover:bg-secondary',
        collapsed && 'justify-center px-0',
        className,
      )}
    >
      {icon}
      <span className={cn('min-w-0 truncate', collapsed && 'sr-only')}>{label}</span>
      {hint && <span className="sr-only">, {hint}</span>}
    </button>
  )
}
