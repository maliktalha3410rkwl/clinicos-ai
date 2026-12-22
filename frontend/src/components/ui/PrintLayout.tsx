export function escHtml(value: unknown): string {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

export function openPrintDocument({
  title,
  subtitle,
  bodyHtml,
  footer,
}: {
  title: string
  subtitle?: string
  bodyHtml: string
  footer?: string
}) {
  const win = window.open('', '_blank', 'width=860,height=740')
  if (!win) {
    window.print()
    return
  }

  const generatedAt = new Date().toLocaleString()
  win.document.open()
  win.document.write(`<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>${escHtml(title)} — ClinicOS AI</title>
<style>
  :root { color-scheme: light; }
  * { box-sizing: border-box; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, Roboto, sans-serif;
    margin: 0;
    padding: 32px;
    color: #0f172a;
    background: #ffffff;
    font-size: 13px;
    line-height: 1.5;
  }
  .doc-header {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 16px;
    border-bottom: 2px solid #102b38;
    padding-bottom: 14px;
    margin-bottom: 20px;
  }
  .brand { font-size: 11px; font-weight: 800; letter-spacing: .16em; text-transform: uppercase; color: #0f766e; }
  h1 { margin: 4px 0 0; font-size: 20px; color: #102b38; }
  .subtitle { margin: 4px 0 0; color: #475569; font-size: 12px; }
  .meta { text-align: right; font-size: 11px; color: #64748b; }
  h2 { font-size: 12px; text-transform: uppercase; letter-spacing: .08em; color: #102b38; margin: 18px 0 8px; }
  .grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px 18px; margin: 12px 0; }
  .kv { border: 1px solid #e2e8f0; border-radius: 8px; padding: 8px 10px; background: #f8fafc; }
  .kv span { display: block; font-size: 10px; text-transform: uppercase; letter-spacing: .08em; color: #64748b; font-weight: 700; }
  .kv b { display: block; margin-top: 2px; font-size: 13px; color: #0f172a; }
  table { width: 100%; border-collapse: collapse; margin: 12px 0 18px; font-size: 12px; }
  th { background: #f1f5f9; color: #334155; text-align: left; padding: 8px 10px; border-bottom: 1px solid #cbd5e1; font-size: 11px; text-transform: uppercase; letter-spacing: .06em; }
  td { padding: 8px 10px; border-bottom: 1px solid #e2e8f0; vertical-align: top; }
  .totals { margin-left: auto; width: 280px; border: 1px solid #cbd5e1; border-radius: 8px; padding: 10px 14px; background: #f8fafc; }
  .totals div { display: flex; justify-content: space-between; padding: 3px 0; }
  .totals .grand { border-top: 1px solid #cbd5e1; margin-top: 6px; padding-top: 6px; font-weight: 800; font-size: 14px; color: #102b38; }
  .doc-footer { margin-top: 28px; border-top: 1px solid #cbd5e1; padding-top: 10px; font-size: 11px; color: #64748b; display: flex; justify-content: space-between; gap: 12px; }
  @media print { body { padding: 14px; } }
</style>
</head>
<body>
  <header class="doc-header">
    <div>
      <div class="brand">ClinicOS AI · Clinical Document</div>
      <h1>${escHtml(title)}</h1>
      ${subtitle ? `<p class="subtitle">${escHtml(subtitle)}</p>` : ''}
    </div>
    <div class="meta">Generated<br/>${escHtml(generatedAt)}</div>
  </header>
  <main>${bodyHtml}</main>
  <footer class="doc-footer">
    <span>${escHtml(footer || 'ClinicOS AI · Confidential Medical & Billing Record')}</span>
    <span>Printed for clinical / patient verification</span>
  </footer>
  <script>window.addEventListener('load', () => { setTimeout(() => window.print(), 120); });</script>
</body>
</html>`)
  win.document.close()
}
