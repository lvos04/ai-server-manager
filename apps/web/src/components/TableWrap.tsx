import type { FocusEvent, ReactNode } from "react";

function toonToetsenbordfocus(event: FocusEvent<HTMLDivElement>) {
  const kader = event.currentTarget;
  const venster = kader.ownerDocument.defaultView;
  if (event.target !== kader || !venster || !kader.matches(":focus-visible")) return;
  const stijl = venster.getComputedStyle(kader.ownerDocument.documentElement);
  const boven = parseFloat(stijl.scrollPaddingTop) || 0;
  const onder = venster.innerHeight - (parseFloat(stijl.scrollPaddingBottom) || 0);
  const vak = kader.getBoundingClientRect();
  if (vak.top < boven || vak.bottom > onder) {
    kader.scrollIntoView({ block: "center", inline: "nearest", behavior: "instant" });
  }
}

/**
 * Tabel in een eigen scrollkader voor 2D-inhoud die niet als kaartenlijst past (datasets, schijven, auditregels,
 * gates). Kerninformatie (apps, diensten, incidenten) gebruikt ResponsieveLijst (C-34, K1). Het kader is met het
 * toetsenbord bereikbaar en heeft een naam (WCAG 2.1.1).
 */
export function TableWrap({ label, children, houdFocusZichtbaar = false }: { label: string; children: ReactNode; houdFocusZichtbaar?: boolean }) {
  const hoogte = houdFocusZichtbaar ? " max-lg:max-h-[calc(100svh-var(--header-h)-var(--bottomnav-h)-env(safe-area-inset-bottom,0px)-2rem)]" : "";
  return (
    // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex, jsx-a11y/no-noninteractive-element-interactions -- een scrollregio is met Tab bereikbaar en houdt haar focusring zichtbaar
    <div className={`table-wrap min-h-touch max-w-full overflow-x-auto rounded-lg border border-border bg-card${hoogte}`} role="region" aria-label={label} tabIndex={0} onFocus={houdFocusZichtbaar ? toonToetsenbordfocus : undefined}>
      {children}
    </div>
  );
}
