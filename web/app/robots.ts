import type { MetadataRoute } from "next";

// Search engines may read the pages about the site. Filing text and comparisons run to many
// thousands of addresses, and each one uses the free database. The SEC already publishes the
// filings. Apps that draw a link preview may read every page.
export default function robots(): MetadataRoute.Robots {
  return {
    rules: [
      { userAgent: "*", disallow: ["/api/", "/evidence", "/compare?"] },
      {
        userAgent: ["facebookexternalhit", "LinkedInBot", "Slackbot", "Twitterbot", "WhatsApp"],
        allow: "/",
        disallow: "/api/",
      },
    ],
  };
}
