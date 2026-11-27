import type { ComponentProps, FocusEvent } from "react";
import { expect, it, vi } from "vitest";
import { TableWrap } from "@/components/TableWrap";

it.each([
  ["onder de ondernavigatie", 745, 848, true],
  ["onder de kop", 34, 160, true],
  ["volledig in beeld", 100, 240, false],
] as const)("plaatst de toetsenbordfocus op de datasettabel %s", (_geval, top, bottom, verplaatsen) => {
  const stijl = { scrollPaddingTop: "76px", scrollPaddingBottom: "76px" };
  const venster = { innerHeight: 900, getComputedStyle: () => stijl };
  const kader = {
    ownerDocument: { documentElement: {}, defaultView: venster },
    matches: (selector: string) => selector === ":focus-visible",
    getBoundingClientRect: () => ({ top, bottom }),
    scrollIntoView: vi.fn(),
  };
  const props = { label: "Datasets", houdFocusZichtbaar: true, children: null } satisfies ComponentProps<typeof TableWrap>;
  const element = TableWrap(props);
  element.props.onFocus?.({ currentTarget: kader, target: kader } as unknown as FocusEvent<HTMLDivElement>);
  expect(kader.scrollIntoView).toHaveBeenCalledTimes(verplaatsen ? 1 : 0);
  if (verplaatsen) expect(kader.scrollIntoView).toHaveBeenCalledWith({ block: "center", inline: "nearest", behavior: "instant" });
});
