/** True in the public site's build (VITE_STATIC=1): there is no API, only the recordings
 * and results published with the page. */
export const STATIC_SITE = import.meta.env.VITE_STATIC === '1'

/** Load a JSON file published with the site. */
export async function staticJson<T>(path: string, missing: string): Promise<T> {
  const r = await fetch(`${import.meta.env.BASE_URL}${path}`)
  // A static host may answer unknown paths with index.html, so check the type too.
  if (!r.ok || !r.headers.get('content-type')?.includes('json')) throw new Error(missing)
  return (await r.json()) as T
}
