import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import { SiteHeader } from "@/components/docs/site-header";
import { SidebarNav } from "@/components/docs/sidebar-nav";
import { TooltipProvider } from "@/components/ui/tooltip";
import "./globals.css";

const sans = Geist({ variable: "--font-sans", subsets: ["latin"] });
const mono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: { default: "Harmony Memory Layer · evaluator docs", template: "%s · Harmony Memory Layer" },
  description:
    "What was built for the Harmony memory take-home, why, what the evaluation showed, and where it fails. Recorded runs, no live model calls.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${sans.variable} ${mono.variable} antialiased`} suppressHydrationWarning>
      <head>
        <script
          dangerouslySetInnerHTML={{
            __html: `try{var t=localStorage.getItem("theme");if(t==="dark"||(!t&&window.matchMedia("(prefers-color-scheme:dark)").matches)){document.documentElement.classList.add("dark")}}catch(e){}`,
          }}
        />
      </head>
      <body className="min-h-svh bg-background font-sans">
        <TooltipProvider>
          <SiteHeader />
          <div className="mx-auto flex max-w-screen-2xl gap-10 px-4 md:px-6">
            <aside className="hidden w-56 shrink-0 md:block">
              <div className="sticky top-14 h-[calc(100svh-3.5rem)] overflow-y-auto py-8 pr-2">
                <SidebarNav />
              </div>
            </aside>
            <main className="min-w-0 flex-1">{children}</main>
          </div>
        </TooltipProvider>
      </body>
    </html>
  );
}
