/** Only ENOENT denotes a missing input. Permission and other I/O errors belong to the caller. */
export function isMissingFile(error: unknown): boolean {
  return typeof error === 'object' && error !== null && 'code' in error && error.code === 'ENOENT';
}
