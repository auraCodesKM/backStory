"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { NAV } from "@/content/nav";
import { cn } from "@/lib/utils";

const norm = (p: string) => (p.length > 1 ? p.replace(/\/+$/, "") : p);

export function SidebarNav({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = norm(usePathname() || "/");
  return (
    <nav aria-label="Documentation" className="flex flex-col gap-6 text-sm">
      {NAV.map((group) => (
        <div key={group.title} className="flex flex-col gap-1">
          <p className="px-2 pb-1 text-xs font-medium text-muted-foreground">{group.title}</p>
          {group.items.map((item) => {
            const active = norm(item.href) === pathname;
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={onNavigate}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "rounded-md px-2 py-1.5 transition-colors hover:bg-accent hover:text-foreground",
                  active ? "bg-accent font-medium text-foreground" : "text-foreground/70",
                )}
              >
                {item.title}
              </Link>
            );
          })}
        </div>
      ))}
    </nav>
  );
}
