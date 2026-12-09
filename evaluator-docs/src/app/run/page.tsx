import type { Metadata } from "next";
import { DocPage, H2 } from "@/components/docs/doc-page";
import { CodeBlock } from "@/components/docs/code-block";
import { Callout, SourceLink } from "@/components/docs/primitives";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

export const metadata: Metadata = { title: "Run it yourself" };

const CLI_COMMANDS: [string, string][] = [
  ["cli.py chat USER [--reply]", "Interactive session with a step-by-step trace. In chat: /end, /list, /forget ID, /summary, /quit."],
  ["cli.py ingest FILE", "Learn from a JSONL file of conversations (e.g. provided/take home/conversations.jsonl)."],
  ["cli.py list USER [--all]", "View stored memories (--all includes superseded versions)."],
  ["cli.py explain USER \"msg\"", "Show why each memory would or would not be retrieved for a message."],
  ["cli.py forget USER ID...", "Delete specific memories by id, or use cli.py forget-all USER."],
  ["cli.py demo", "End-to-end scripted walkthrough replaying recorded model output."],
  ["cli.py eval --split dev8 --replay", "Reproduce the 31-user development evaluation offline in ~20 s."],
  ["cli.py eval --split NAME --out run.json", "Run a fresh evaluation with live models."],
  ["cli.py bench", "Measure reply-path latency and storage per memory."],
  ["cli.py config", "Print active model and provider configuration (never prints API keys)."],
];

export default function RunPage() {
  return (
    <DocPage
      href="/run/"
      title="Run it yourself"
      description="Reproduce the tests, demo, and development evaluation offline with no GPU or API key, or run the memory layer live with Ollama or any OpenAI-compatible endpoint."
      toc={[
        { id: "offline", title: "Offline verification (no model)" },
        { id: "key", title: "Persistent store and HMAC key" },
        { id: "live", title: "Live models (Ollama or OpenAI)" },
        { id: "cli", title: "CLI commands" },
        { id: "website", title: "This documentation site" },
      ]}
    >
      <H2 id="offline">Offline verification (no model)</H2>
      <p>
        Requires Python 3.12, <code>uv</code>, and <code>git</code>. Set <code>core.autocrlf false</code> before
        cloning because evaluation data files are hash-checked.
      </p>
      <CodeBlock
        lang="bash"
        title="setup and offline checks"
        code={`git config --global core.autocrlf false
git clone https://github.com/auraCodesKM/harmony-memory-layer.git
cd harmony-memory-layer
uv sync
export PYTHONUTF8=1                         # PowerShell: $env:PYTHONUTF8 = "1"

uv run pytest -q                            # 227 tests, no model needed; 4 known failures (c25, s06)
uv run python cli.py demo                   # scripted demo from recorded model output
uv run python cli.py eval --split dev8 --replay   # reproduces dev8 in ~20 s
uv run python -m eval.score --set both      # provided + synthetic trap sets`}
      />

      <H2 id="key">Persistent store and HMAC key</H2>
      <p>
        Tombstones and child-name hashes require a 64+ hex-character HMAC key outside the database. The code never
        creates one silently; without a key, the CLI uses a temporary store that disappears on exit.
      </p>
      <CodeBlock
        lang="bash"
        title="create an HMAC key for a persistent database"
        code={`python -c "import secrets; print(secrets.token_hex(32))" > ~/.backstory_memory_key
export MEMORY_HMAC_KEY_FILE=~/.backstory_memory_key
export MEMORY_DB=~/backstory.db`}
      />

      <H2 id="live">Live models (Ollama or OpenAI)</H2>
      <p>
        The default configuration uses local <a href="https://ollama.com" target="_blank" rel="noreferrer">Ollama</a>{" "}
        models (10.3 GB VRAM on an RTX 4090; <code>qwen3:4b-instruct</code> is the lower-memory extraction option):
      </p>
      <CodeBlock
        lang="bash"
        title="pull default local models and chat"
        code={`ollama pull qwen3.5:9b && ollama pull gemma4:e4b && ollama pull qwen3-embedding:0.6b
uv run python cli.py chat alice`}
      />
      <p>
        Any OpenAI-compatible endpoint (<code>/chat/completions</code> and <code>/embeddings</code>) also works via{" "}
        <code>.env</code> (see <SourceLink path=".env.example" />):
      </p>
      <CodeBlock
        lang="bash"
        title=".env for an OpenAI-compatible provider"
        code={`MEMORY_LLM_PROVIDER=openai
MEMORY_LLM_URL=https://api.example.com/v1
MEMORY_LLM_API_KEY=...
MEMORY_MODEL=your-chat-model
MEMORY_VERIFY_MODEL=your-small-model      # or off
MEMORY_EMBED_MODEL=your-embedding-model   # or off`}
      />
      <Callout title="Provider notes">
        <p>
          A hosted provider sends every finished conversation to a third party; local Ollama is the default for that
          reason. With Ollama, keep <code>MEMORY_LLM_PROVIDER=ollama</code>: Ollama&apos;s OpenAI-compatible endpoint
          ignores <code>think: false</code>, which slows Qwen3.5 down substantially. Only the default Ollama models have
          been evaluated; measure any other model with <code>cli.py eval</code> first.
        </p>
      </Callout>

      <H2 id="cli">CLI commands</H2>
      <p>
        All commands call <SourceLink path="memory/" /> directly; output is redacted by default (pass{" "}
        <code>--debug</code> to print context blocks, though sensitive rejections are still withheld).
      </p>
      <div className="mt-4 overflow-hidden rounded-lg border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="w-72">Command</TableHead>
              <TableHead>What it does</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {CLI_COMMANDS.map(([cmd, desc]) => (
              <TableRow key={cmd}>
                <TableCell className="whitespace-normal align-top font-mono text-[13px]">{cmd}</TableCell>
                <TableCell className="whitespace-normal align-top">{desc}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>

      <H2 id="website">This documentation site</H2>
      <p>
        The evaluator website lives in <SourceLink path="evaluator-docs/" /> as a self-contained static Next.js export
        with no runtime backend or model calls.
      </p>
      <CodeBlock
        lang="bash"
        title="run or build evaluator-docs locally"
        code={`cd evaluator-docs
npm install
npm run dev      # local dev server at http://localhost:3000
npm run build    # static HTML/CSS/JS export to evaluator-docs/out/`}
      />
    </DocPage>
  );
}
