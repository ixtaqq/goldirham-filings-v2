import type { Metadata, Viewport } from "next";
import { Mona_Sans, STIX_Two_Text } from "next/font/google";
import Link from "next/link";
import { Mark } from "@/components/Icon";
import { Nav } from "@/components/Nav";
import { THEME_SCRIPT, ThemeButton } from "@/components/ThemeButton";
import "./styles/base.css";
import "./styles/shell.css";
import "./styles/paper.css";
import "./styles/answer.css";
import "./styles/ask.css";
import "./styles/compare.css";
import "./styles/coverage.css";
import "./styles/accuracy.css";

// Mona Sans is our voice. STIX is a relative of Times, which most filings are set in, so the
// serif face always means the company's own words. Both are downloaded at build time and served
// from this site.
const sans = Mona_Sans({ subsets: ["latin"], axes: ["wdth"], variable: "--sans" });
const filing = STIX_Two_Text({
  subsets: ["latin"],
  style: ["normal", "italic"],
  variable: "--filing",
});

// What a shared link shows. Each page's own title is used, and the picture is
// opengraph-image.png.
export const metadata: Metadata = {
  metadataBase: new URL("https://goldirham-filings.vercel.app"),
  openGraph: { siteName: "Goldirham Filings", type: "website" },
  twitter: { card: "summary_large_image" },
  title: { default: "Goldirham Filings", template: "%s | Goldirham Filings" },
  description:
    "Ask about a company's 10-K and 10-Q filings and see the exact words behind every sentence.",
};
export const viewport: Viewport = { themeColor: "#0f2447", viewportFit: "cover" };

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html
      lang="en"
      data-theme="light"
      className={`${sans.variable} ${filing.variable}`}
      suppressHydrationWarning
    >
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} />
      </head>
      <body>
        <a className="skip" href="#main">
          Skip to the page
        </a>
        <header className="top">
          <div className="wrap">
            <Link href="/" className="name">
              <Mark />
              Goldirham Filings
            </Link>
            <Nav place="header" />
            <ThemeButton />
          </div>
        </header>
        <main id="main">{children}</main>
        <footer className="foot">
          <div className="wrap">
            <p>
              This site summarizes documents filed with the SEC. It is not investment advice, and
              it can be wrong, so read the quoted words before you rely on an answer.
            </p>
            <p>
              Questions are saved without your address and deleted after 30 days. The AI companies
              that receive them have{" "}
              <a href="https://github.com/ixtaqq/goldirham-filings-v2/blob/main/docs/providers.md">
                their own rules
              </a>
              , so leave out personal details.
            </p>
          </div>
        </footer>
        <Nav place="tabs" />
      </body>
    </html>
  );
}
