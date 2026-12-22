# ClinicOS AI Frontend Design System

## Design intent

ClinicOS uses a restrained clinical-operations visual language intended for repeated daily use by front-desk, clinical, laboratory, pharmacy, finance and administrative teams. The design prioritizes legibility, predictable actions and efficient information scanning over decorative effects.

## Palette

- Canvas: soft neutral grey-green (`--clinic-canvas`)
- Navigation: deep navy/teal (`--clinic-navy`)
- Primary action: clinic teal (`--clinic-teal`)
- Primary text: deep blue-grey (`--clinic-ink`)
- Secondary text: muted slate (`--clinic-muted`)
- Borders: low-contrast grey-green (`--clinic-line`)
- Status colors: muted green, amber, rose and blue

## Shared components

- `AppShell`: role-filtered navigation, responsive collapsible sidebar, topbar, theme control and sign-out.
- `PageTitle`: consistent page heading, eyebrow, supporting description and action slot.
- `Panel`: common bordered surface for work areas.
- `Badge`: consistent muted operational status treatment.
- `Loading`, `ErrorState`, `EmptyState`: consistent query feedback.
- `.btn-primary`, `.btn-secondary`, `.btn-danger`: shared button states.
- `.input`: shared input, select and textarea styling.
- `table` / `.table-wrap`: table hierarchy and local horizontal overflow.

## Role navigation

The application shell renders navigation according to the signed-in user's role. Admin and Super Admin retain access to clinic administration; doctor/nurse/reception/pharmacy/lab/accounting/patient navigation remains separated according to the existing route guards. Backend route authorization remains authoritative; frontend navigation is not a security boundary.

## Accessibility and interaction

- Visible keyboard focus rings are applied to interactive controls.
- Inputs retain spacing for leading/trailing icons.
- Navigation and dialogs should preserve keyboard access.
- `prefers-reduced-motion` disables non-essential transitions.
- Tables scroll within their own container instead of widening the application viewport.
- Status colors are paired with text labels.

## Local verification

From `frontend/`:

```powershell
npm.cmd install
npm.cmd run test:smoke
npm.cmd run build
```

The smoke tests are source-level checks. A successful smoke test does not replace a browser review at desktop and tablet widths.
