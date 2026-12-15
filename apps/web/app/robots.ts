import type { MetadataRoute } from "next";

const site = process.env.CODEVOW_SITE_URL ?? "http://localhost:3000";

export default function robots(): MetadataRoute.Robots {
  return { rules: { userAgent: "*", allow: "/", disallow: ["/app", "/api"] }, sitemap: `${site}/sitemap.xml` };
}
