import { codeToHtml, type ThemeRegistration } from "shiki";
import { CopyButton } from "@/components/docs/copy-button";

// Grayscale highlighting: weight, italics and shades of gray instead of colour.
const GRAY: ThemeRegistration = {
  name: "harmony-gray",
  type: "light",
  colors: { "editor.background": "#00000000", "editor.foreground": "#171717" },
  tokenColors: [
    { scope: ["comment", "punctuation.definition.comment"], settings: { foreground: "#8a8a8a", fontStyle: "italic" } },
    { scope: ["keyword", "storage", "keyword.operator.new", "support.function.builtin"], settings: { foreground: "#0a0a0a", fontStyle: "bold" } },
    { scope: ["string", "string.quoted"], settings: { foreground: "#525252" } },
    { scope: ["constant.numeric", "constant.language"], settings: { foreground: "#404040" } },
    { scope: ["entity.name.function", "support.function", "entity.name.command"], settings: { foreground: "#0a0a0a", fontStyle: "bold" } },
    { scope: ["variable.parameter", "variable.other", "variable"], settings: { foreground: "#262626" } },
    { scope: ["punctuation", "meta.brace"], settings: { foreground: "#737373" } },
  ],
};

/** A code block highlighted at build time, with a copy button. */
export async function CodeBlock({ code, lang = "bash", title }: { code: string; lang?: string; title?: string }) {
  const html = await codeToHtml(code.trim(), { lang, theme: GRAY });
  return (
    <figure className="code-block group relative my-5 overflow-hidden rounded-lg border bg-muted/30">
      {title && (
        <figcaption className="border-b px-4 py-2 font-mono text-xs text-muted-foreground">{title}</figcaption>
      )}
      <CopyButton text={code.trim()} />
      <div dangerouslySetInnerHTML={{ __html: html }} />
    </figure>
  );
}
