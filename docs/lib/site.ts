/**
 * Deployment-target configuration, derived from a single environment
 * variable so the canonical URL and the basePath can never disagree.
 *
 * `NEXT_PUBLIC_SITE_URL` is the full public origin *including* any path
 * prefix. The custom domain has none:
 *
 *   https://singularity.byteveda.org
 *
 * Reverting to a GitHub project URL (https://<user>.github.io/<repo>)
 * needs no code change — basePath falls out of the URL's path. Unset
 * (local dev) it is the dev server origin, so basePath is empty.
 * `next.config.mjs` derives basePath from the same variable.
 */
export const siteUrl = (process.env.NEXT_PUBLIC_SITE_URL ?? "http://localhost:3000").replace(
  /\/$/,
  "",
);

/** Path prefix the site is mounted under, e.g. `/singularity-fm` or `""`. */
export const basePath = new URL(siteUrl).pathname.replace(/\/$/, "");

/** Prefix a root-relative path with the basePath, for non-Next `fetch` calls. */
export function withBasePath(path: string): string {
  return `${basePath}${path}`;
}
