/**
 * Refuses an option by the name it had in 1.x. TypeScript reports the old name; a JavaScript adapter would otherwise run
 * with the default instead of what it asked for, such as a hidden game window that records as black.
 */
export function refuseRenamedOption(options: object, oldName: string, newName: string): void {
  if (oldName in options) throw new TypeError(`the option "${oldName}" is named "${newName}" since cappy-adapter 2.0`);
}
