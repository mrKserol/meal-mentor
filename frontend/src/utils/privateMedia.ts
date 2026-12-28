// Legacy responses may contain a full URL. Always fetch against our configured API.
export function privateMediaPath(src: string): string | null {
  try {
    const { pathname, protocol } = new URL(src, "https://local.invalid");
    if (protocol !== "https:" && protocol !== "http:") return null;
    return /^\/media\/(meal_photos|additives)\/[1-9]\d*\/(original\/[a-f0-9]{32}|thumbs\/[a-f0-9]{32}_thumb)\.jpg$/.test(pathname)
      ? pathname : null;
  } catch {
    return null;
  }
}
