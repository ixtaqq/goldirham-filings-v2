import { Ask } from "@/components/Ask";
import { CopyAddress } from "@/components/CopyAddress";
import { read } from "@/lib/api";
import type { AnswerResult, Coverage } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function Home() {
  const [examples, coverage] = await Promise.all([
    read<AnswerResult[]>("/api/examples", 300),
    read<Coverage>("/api/coverage", 300),
  ]);
  const address = process.env.MCP_URL;
  const companies = (coverage.data?.companies ?? [])
    .filter((company) => company.filings.length > 0)
    .map((company) => ({ name: company.name, comparable: canCompare(company, coverage.data!.gaps) }));
  return (
    <>
      <Ask examples={examples.data ?? []} companies={companies} />
      {address && (
        <section className="wrap claude">
          <div className="stack">
            <h2>Use it inside Claude</h2>
            <p>
              Add a custom connector in Claude&apos;s settings with this address, and choose no
              sign-in. Claude can then search these filings and check its own answer before you see
              it.
            </p>
          </div>
          <CopyAddress address={address} />
        </section>
      )}
    </>
  );
}

/** Two annual reports, both with sections that can be told apart. */
function canCompare(company: Coverage["companies"][number], gaps: string[]) {
  const annual = company.filings.filter(
    (filing) => filing.form === "10-K" && !gaps.some((gap) => gap.includes(filing.label)),
  );
  return annual.length > 1;
}
