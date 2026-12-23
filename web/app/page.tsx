import { Ask } from "@/components/Ask";
import { read } from "@/lib/api";
import type { AnswerResult } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function Home() {
  const examples = await read<AnswerResult[]>("/api/examples", 300);
  const address = process.env.MCP_URL;
  return (
    <>
      <div>
        <h1>Ask what a company told the SEC</h1>
        <p className="lead">
          Each sentence in the answer sits beside the words it came from, so you can check it
          yourself.
        </p>
      </div>
      <Ask examples={examples.data ?? []} />
      {address && (
        <section>
          <h2>Use it inside Claude</h2>
          <p>
            Add a custom connector in Claude&apos;s settings with this address, and choose no
            sign-in. Claude can then search these filings and check its own answer before you see it.
          </p>
          <p>
            <code>{address}</code>
          </p>
        </section>
      )}
    </>
  );
}
