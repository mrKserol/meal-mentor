export function nutrientInputs(data: Record<string, number>) {
  return Object.fromEntries(Object.entries(data).filter(([,v]) => Number.isFinite(v))
    .map(([k,v]) => [k, String(v)]));
}

export function nutrientValues(inputs: Record<string, string>) {
  const result: Record<string, number> = {};
  for (const [key, raw] of Object.entries(inputs)) {
    if (!raw.trim()) continue;
    const value = Number(raw.replace(",", "."));
    if (!Number.isFinite(value) || value < 0) throw new Error("Проверьте количество нутриента.");
    result[key] = value;
  }
  return result;
}
