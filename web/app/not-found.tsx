import type { Metadata } from "next";
import Link from "next/link";
import { Cover } from "@/components/Cover";

export const metadata: Metadata = { title: "No page here" };

export default function NotFound() {
  return (
    <>
      <Cover
        title="There's no page here"
        lead={
          <>
            <Link href="/">Ask a question</Link> or <Link href="/compare">compare two filings</Link>{" "}
            instead.
          </>
        }
      />
      <div className="wrap desk blank">
        <div className="sheet">
          <p>This page intentionally left blank</p>
        </div>
      </div>
    </>
  );
}
