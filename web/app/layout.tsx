import type { Metadata, Viewport } from "next";
import { Public_Sans, STIX_Two_Text } from "next/font/google";
import Link from "next/link";
import { Nav } from "@/components/Nav";
import "./globals.css";

// Public Sans was drawn for US government sites. STIX is a relative of Times, which most
// filings are set in. One is our voice and the other is always the filing's.
const sans = Public_Sans({ subsets: ["latin"], variable: "--sans" });
const filing = STIX_Two_Text({ subsets: ["latin"], variable: "--filing" });

export const metadata: Metadata = {
  title: { default: "Goldirham Filings", template: "%s | Goldirham Filings" },
  description:
    "Ask about a company's 10-K and 10-Q filings and see the exact words behind every sentence.",
};
export const viewport: Viewport = { themeColor: "#e4eaee" };

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${sans.variable} ${filing.variable}`}>
      <body>
        <a className="skip" href="#main">
          Skip to the page
        </a>
        <header className="top">
          <Link href="/" className="name">
            Goldirham Filings
          </Link>
          <Nav />
        </header>
        <main id="main">{children}</main>
        <footer>
          <p>
            This site summarizes documents filed with the SEC. It is not investment advice, and it
            can be wrong, so read the quoted words before you rely on an answer.
          </p>
          <p>
            Questions are saved without your address and deleted after 30 days. They go to free AI
            services that may keep them, so leave out personal details.
          </p>
        </footer>
      </body>
    </html>
  );
}
