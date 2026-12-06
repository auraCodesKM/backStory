import Link from "next/link";
import { ChevronLeft, ChevronRight, Link as LinkIcon } from "lucide-react";
import { FLAT_NAV } from "@/content/nav";
import { Toc, type TocItem } from "@/components/docs/toc";
import { Separator } from "@/components/ui/separator";

/** One documentation page: title, lead, content, "On this page" and previous/next links. */
export function DocPage({
  href,
  title,
  description,
  toc = [],
  children,
}: {
  href: string;
  title: string;
  description: React.ReactNode;
  toc?: TocItem[];
  children: React.ReactNode;
}) {
  const i = FLAT_NAV.findIndex((n) => n.href === href);
  const prev = i > 0 ? FLAT_NAV[i - 1] : null;
  const next = i >= 0 && i < FLAT_NAV.length - 1 ? FLAT_NAV[i + 1] : null;
  return (
    <div className="flex gap-10">
      <article className="docs-content min-w-0 flex-1 pb-16 pt-8 md:pt-10">
        <h1 className="scroll-m-20 text-3xl font-semibold tracking-tight">{title}</h1>
        <div className="mt-2 text-base leading-7 text-muted-foreground">{description}</div>
        <Separator className="my-8" />
        {children}
        <Separator className="mb-6 mt-14" />
        <nav aria-label="Pager" className="flex items-center justify-between gap-4 text-sm">
          {prev ? (
            <Link href={prev.href} data-slot="pager" className="inline-flex items-center gap-1 rounded-md border px-3 py-2 font-medium no-underline hover:bg-accent">
              <ChevronLeft className="size-4" /> {prev.title}
            </Link>
          ) : <span />}
          {next ? (
            <Link href={next.href} data-slot="pager" className="inline-flex items-center gap-1 rounded-md border px-3 py-2 font-medium no-underline hover:bg-accent">
              {next.title} <ChevronRight className="size-4" />
            </Link>
          ) : <span />}
        </nav>
      </article>
      <aside className="hidden w-52 shrink-0 xl:block">
        <div className="sticky top-14 max-h-[calc(100vh-3.5rem)] overflow-y-auto pt-10">
          <Toc items={toc} />
        </div>
      </aside>
    </div>
  );
}

/** A section heading with a hover anchor, as on shadcn's docs. */
export function H2({ id, children }: { id: string; children: React.ReactNode }) {
  return (
    <h2 id={id} className="group flex items-center gap-2">
      {children}
      <a href={`#${id}`} aria-label="Link to this section" className="opacity-0 transition-opacity group-hover:opacity-100 focus:opacity-100" data-slot="anchor">
        <LinkIcon className="size-3.5 text-muted-foreground" />
      </a>
    </h2>
  );
}

export function H3({ id, children }: { id?: string; children: React.ReactNode }) {
  return <h3 id={id}>{children}</h3>;
}
