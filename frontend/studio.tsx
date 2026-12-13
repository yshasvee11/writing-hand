import { createRoot } from 'react-dom/client'
import { useState } from 'react'
import { GlassTabs } from './vendor/liquid-glass/glass-tabs'
import { GlassLayer, GlassSwap } from './vendor/liquid-glass/glass-layer'

const select = document.querySelector<HTMLSelectElement>('#format')!
function FormatTabs() {
  const [value, setValue] = useState(select.value)
  return <GlassTabs aria-label="File type" size="sm" value={value} onValueChange={format => {
    select.value = format
    select.dispatchEvent(new Event('change'))
    setValue(format)
  }} options={[{value: 'pdf', label: 'PDF document'}, {value: 'png', label: 'PNG image'}, {value: 'ipynb', label: 'Colab GPU'}]} className="format-tabs" />
}

if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {
  for (const button of document.querySelectorAll<HTMLButtonElement>('button.primary')) {
    const label = button.textContent
    button.dataset.glassHost = ''
    createRoot(button).render(<><GlassLayer material="tinted" pull={false}/><GlassSwap>{label}</GlassSwap></>)
  }
  const mount = document.querySelector<HTMLDivElement>('#format-glass')!
  createRoot(mount).render(<FormatTabs/>)
  select.hidden = true
}
