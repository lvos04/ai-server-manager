import type { Page } from "@playwright/test";

export async function metAfdrukmodus(page: Pick<Page, "evaluate">, opnemen: () => Promise<void>): Promise<void> {
  const alActief = await page.evaluate(() => {
    const html = document.documentElement;
    if (html.hasAttribute("data-afdruk")) return true;
    html.setAttribute("data-afdruk", "");
    return false;
  });
  try {
    await opnemen();
  } finally {
    if (!alActief) await page.evaluate(() => document.documentElement.removeAttribute("data-afdruk"));
  }
}
