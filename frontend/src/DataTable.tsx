import { useId, useState, type ReactNode } from 'react'
import { ArrowDownIcon, ArrowUpDownIcon, ArrowUpIcon, Columns3Icon } from 'lucide-react'
import { isBoolean, isRecord, isString, isTextList, useSaved } from './uiState'
import { Button } from '@/components/ui/button'
import { cn } from '@/utils/utils'

export interface Column<Row> {
  /** Kept in the saved state, so do not rename it. */
  id: string
  label: string
  cell: (row: Row) => ReactNode
  /** Makes the column sortable. */
  sortBy?: (row: Row) => string | number
  numeric?: boolean
  /** Not shown until the user chooses it. */
  optional?: boolean
}

interface Sorting {
  column: string
  descending: boolean
}

interface View {
  order: string[]
  hidden: string[]
  sort: Sorting | null
}

const isSorting = (value: unknown): value is Sorting =>
  isRecord(value) && isString(value.column) && isBoolean(value.descending)
const isView = (value: unknown): value is View =>
  isRecord(value) &&
  isTextList(value.order) &&
  isTextList(value.hidden) &&
  (value.sort === null || isSorting(value.sort))
const isViewOrNull = (value: unknown): value is View | null => value === null || isView(value)

/**
 * The standard table of the dashboard. The user chooses which columns to see, their order, and
 * what to sort by. That is remembered under `table.<name>`.
 */
export function DataTable<Row>({
  name,
  caption,
  columns,
  rows,
  rowKey,
  defaultSort,
  empty,
}: {
  name: string
  caption: string
  columns: Column<Row>[]
  rows: Row[]
  rowKey: (row: Row) => string
  defaultSort: Sorting
  empty: string
}) {
  const [saved, setSaved] = useSaved<View | null>(`table.${name}`, null, isViewOrNull)
  const [choosing, setChoosing] = useState(false)
  const chooser = useId()

  const byId = new Map(columns.map((column) => [column.id, column]))
  // Columns that no longer exist are dropped, and new ones come last.
  const known = (saved?.order ?? []).filter((id) => byId.has(id))
  const added = columns.filter(({ id }) => !known.includes(id))
  const order = [...known, ...added.map(({ id }) => id)]
  const hidden = [
    ...(saved?.hidden ?? []).filter((id) => known.includes(id)),
    ...added.filter(({ optional }) => optional).map(({ id }) => id),
  ]
  const sort = saved?.sort && byId.get(saved.sort.column)?.sortBy ? saved.sort : defaultSort
  const view: View = { order, hidden, sort: saved?.sort ?? null }
  const visible = order.filter((id) => !hidden.includes(id)).map((id) => byId.get(id)!)

  const sortBy = byId.get(sort.column)?.sortBy
  const sorted = sortBy
    ? rows.toSorted((a, b) => {
        const [x, y] = [sortBy(a), sortBy(b)]
        const result =
          typeof x === 'number' && typeof y === 'number'
            ? x - y
            : String(x).localeCompare(String(y))
        return sort.descending ? -result : result
      })
    : rows

  const move = (id: string, step: number) => {
    const next = [...order]
    const from = next.indexOf(id)
    next.splice(from, 1)
    next.splice(from + step, 0, id)
    setSaved({ ...view, order: next })
  }
  const toggle = (id: string) =>
    setSaved({
      ...view,
      hidden: hidden.includes(id) ? hidden.filter((other) => other !== id) : [...hidden, id],
    })

  return (
    <div className="grid gap-3">
      <div className="flex items-center justify-between gap-3">
        <h3 className="font-medium">{caption}</h3>
        <Button
          type="button"
          variant="outline"
          className="h-10 px-3"
          aria-expanded={choosing}
          aria-controls={chooser}
          onClick={() => setChoosing(!choosing)}
        >
          <Columns3Icon />
          Columns
        </Button>
      </div>

      <div id={chooser} hidden={!choosing} className="rounded-lg border p-3">
        <ul aria-label="Columns, in order" className="grid gap-1">
          {order.map((id, index) => {
            const { label } = byId.get(id)!
            const shown = !hidden.includes(id)
            return (
              <li key={id} className="flex items-center gap-1">
                <label className="flex h-10 min-w-0 flex-1 cursor-pointer items-center gap-3">
                  <input
                    type="checkbox"
                    className="size-4 accent-primary"
                    checked={shown}
                    // The last one has to stay.
                    disabled={shown && visible.length === 1}
                    onChange={() => toggle(id)}
                  />
                  <span className="truncate">{label}</span>
                </label>
                <Button
                  type="button"
                  variant="ghost"
                  className="size-10"
                  aria-label={`Move ${label} earlier`}
                  aria-disabled={index === 0}
                  onClick={() => index > 0 && move(id, -1)}
                >
                  <ArrowUpIcon className={cn(index === 0 && 'opacity-30')} />
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  className="size-10"
                  aria-label={`Move ${label} later`}
                  aria-disabled={index === order.length - 1}
                  onClick={() => index < order.length - 1 && move(id, 1)}
                >
                  <ArrowDownIcon className={cn(index === order.length - 1 && 'opacity-30')} />
                </Button>
              </li>
            )
          })}
        </ul>
        <Button
          type="button"
          variant="ghost"
          className="mt-2 h-10 px-3"
          disabled={saved === null}
          onClick={() => setSaved(null)}
        >
          Reset columns and sorting
        </Button>
      </div>

      {/* Wide tables scroll by themselves, not the whole page. */}
      <div
        role="region"
        aria-label={caption}
        tabIndex={0}
        className="relative overflow-x-auto rounded-lg border outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
      >
        <table className="w-full border-collapse text-left">
          <thead className="bg-muted text-muted-foreground">
            <tr>
              {visible.map(({ id, label, sortBy: sortable, numeric }) => {
                const active = sort.column === id
                const Icon = !active ? ArrowUpDownIcon : sort.descending ? ArrowDownIcon : ArrowUpIcon
                return (
                  <th
                    key={id}
                    scope="col"
                    aria-sort={active ? (sort.descending ? 'descending' : 'ascending') : undefined}
                    className={cn('p-1 font-medium whitespace-nowrap', numeric && 'text-right')}
                  >
                    {sortable ? (
                      <button
                        type="button"
                        className={cn(
                          'inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-md px-2 outline-none hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50',
                          active && 'text-foreground',
                        )}
                        onClick={() =>
                          setSaved({
                            ...view,
                            sort: { column: id, descending: active && !sort.descending },
                          })
                        }
                      >
                        {label}
                        <Icon aria-hidden className={cn('size-3.5', !active && 'opacity-40')} />
                      </button>
                    ) : (
                      <span className="px-2">{label}</span>
                    )}
                  </th>
                )
              })}
            </tr>
          </thead>
          <tbody>
            {sorted.map((row) => (
              <tr key={rowKey(row)} className="border-t">
                {visible.map(({ id, cell, numeric }) => (
                  <td
                    key={id}
                    className={cn(
                      'px-3 py-2.5 whitespace-nowrap',
                      numeric && 'text-right tabular-nums',
                    )}
                  >
                    {cell(row)}
                  </td>
                ))}
              </tr>
            ))}
            {rows.length === 0 && (
              <tr className="border-t">
                <td colSpan={visible.length} className="px-3 py-6 text-center text-muted-foreground">
                  {empty}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
