export type NavItem = { title: string; href: string };
export type NavGroup = { title: string; items: NavItem[] };

// Order follows the evaluator brief; the pager at the foot of each page walks this order.
export const NAV: NavGroup[] = [
  {
    title: "Introduction",
    items: [{ title: "Overview", href: "/" }],
  },
  {
    title: "System",
    items: [
      { title: "Architecture", href: "/architecture/" },
      { title: "Design decisions", href: "/decisions/" },
      { title: "How it works", href: "/how-it-works/" },
    ],
  },
  {
    title: "Evidence",
    items: [
      { title: "Recorded runs", href: "/recorded-runs/" },
      { title: "What works", href: "/what-works/" },
      { title: "Failures and limits", href: "/failures/" },
      { title: "Evaluation", href: "/evaluation/" },
    ],
  },
  {
    title: "Next",
    items: [
      { title: "Scaling and future work", href: "/scaling/" },
      { title: "Run it yourself", href: "/run/" },
    ],
  },
];

export const FLAT_NAV: NavItem[] = NAV.flatMap((g) => g.items);
