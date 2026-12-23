/** A value that can be handed to a Lua script. */
export type LuaValue = string | number | boolean | null | undefined | readonly LuaValue[] | { readonly [key: string]: LuaValue };

function luaString(value: string): string {
  // Lua reads `\ddd` as one byte; every other character is kept as it is, so UTF-8 text stays intact.
  const escaped = value.replace(/[\x00-\x1f\x7f"\\]/g, (char) => `\\${String(char.charCodeAt(0)).padStart(3, '0')}`);
  return `"${escaped}"`;
}

/** Writes a value as a Lua expression. Throws `TypeError` for a number Lua has no literal for. */
export function luaValue(value: LuaValue): string {
  if (value === null || value === undefined) return 'nil';
  if (typeof value === 'string') return luaString(value);
  if (typeof value === 'boolean') return value ? 'true' : 'false';
  if (typeof value === 'number') {
    if (!Number.isFinite(value)) throw new TypeError(`Lua has no literal for ${value}`);
    return String(value);
  }
  if (Array.isArray(value)) return `{${value.map(luaValue).join(', ')}}`;
  return `{${Object.entries(value)
    .filter(([, item]) => item !== undefined && item !== null)
    .map(([key, item]) => `[${luaString(key)}] = ${luaValue(item)}`)
    .join(', ')}}`;
}
