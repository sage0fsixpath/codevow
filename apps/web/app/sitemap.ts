import type { MetadataRoute } from "next";

const site = process.env.CODEVOW_SITE_URL ?? "http://localhost:3000";

export default function sitemap(): MetadataRoute.Sitemap {
  return ["", "/security", "/signin", "/signup"].map((p) => ({ url: `${site}${p}` }));
}
