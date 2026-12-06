"use client";

import { useState } from "react";
import Link from "next/link";
import { ExternalLink, Menu } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { SidebarNav } from "@/components/docs/sidebar-nav";
import { ThemeToggle } from "@/components/docs/theme-toggle";
import { REPO, COMMIT } from "@/content/links";

export function SiteHeader() {
  const [open, setOpen] = useState(false);
  return (
    <header className="sticky top-0 z-40 w-full border-b bg-background/95 backdrop-blur supports-[backdrop-filter]:bg-background/80">
      <div className="mx-auto flex h-14 max-w-screen-2xl items-center gap-2 px-4 md:px-6">
        <Sheet open={open} onOpenChange={setOpen}>
          <SheetTrigger asChild>
            <Button variant="ghost" size="icon" className="-ml-2 md:hidden" aria-label="Open navigation">
              <Menu />
            </Button>
          </SheetTrigger>
          <SheetContent side="left" className="w-72 overflow-y-auto p-0">
            <SheetHeader className="border-b px-4 py-3">
              <SheetTitle className="text-sm">Harmony Memory Layer</SheetTitle>
            </SheetHeader>
            <div className="px-2 pb-8">
              <SidebarNav onNavigate={() => setOpen(false)} />
            </div>
          </SheetContent>
        </Sheet>
        <Link href="/" className="flex items-center gap-2 font-semibold tracking-tight">
          <span className="inline-block size-5 rounded-[5px] bg-foreground" aria-hidden />
          <span>Harmony Memory Layer</span>
        </Link>
        <span className="hidden text-sm text-muted-foreground sm:inline">· evaluator docs</span>
        <div className="ml-auto flex items-center gap-1">
          <span className="hidden font-mono text-xs text-muted-foreground lg:inline">commit {COMMIT}</span>
          <ThemeToggle />
          <Button variant="ghost" size="sm" asChild>
            <a href={REPO} target="_blank" rel="noreferrer">
              Repository <ExternalLink />
            </a>
          </Button>
        </div>
      </div>
    </header>
  );
}
