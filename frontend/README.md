# Nevermore dashboard

Vite + React + TypeScript page that controls the WhatsApp assistant, built with Tailwind CSS and [shadcn/ui](https://ui.shadcn.com). The Python server in `apps/whatsapp` serves the built page and its API.

Requires Node.js 22.12 or newer. Run from this directory:

```sh
npm install    # install dependencies
npm run build  # type-check and build into dist/, which the Python server serves
npm run dev    # dev server; needs the Python server running on port 8000
```

## Components

`npx shadcn@latest add <name>` copies a component into `src/components/ui/`. Check afterwards that:

- the packages it imports are in `package.json`; the CLI can leave some out
- the `data-*` variants it uses are defined in `src/index.css`, which holds only those needed so far, along with the theme colors
- helpers stay in `src/utils/`, set in `components.json`: the root `.gitignore` ignores the usual `src/lib/`

The page controls a private account, so it must not load anything from other sites. It uses system fonts for that reason.

## Licenses

The project is GPL-3.0-only. What the page ships is compatible with it:

| Part | License |
| --- | --- |
| shadcn/ui components (`src/components/ui/`), `cn`, `radix-ui`, `react`, `tailwindcss` | MIT |
| `lucide-react` | ISC |
| `class-variance-authority` | Apache-2.0 |

Do not add items from shadcn/studio: its free tier carries a Commons Clause, a restriction the GPL does not allow.
