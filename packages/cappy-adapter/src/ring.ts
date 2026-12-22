/** Keeps the last `limit` characters written to it, so a long-running process cannot grow memory without bound. */
export class OutputRing {
  readonly limit: number;
  private text: string = '';
  private readonly decoder: TextDecoder = new TextDecoder();

  constructor(limit: number = 4000) {
    if (!Number.isInteger(limit) || limit < 1) throw new RangeError('an output ring needs a limit of at least 1');
    this.limit = limit;
  }

  /** Adds a chunk. Bytes are decoded as UTF-8, with characters that straddle two chunks kept whole. */
  push(chunk: string | Uint8Array): void {
    const piece: string = typeof chunk === 'string' ? chunk : this.decoder.decode(chunk, { stream: true });
    if (piece.length === 0) return;
    // Copy at most the retained tail. A string slice alone can retain the original
    // oversized backing string (including one inherited from the caller).
    const count: number = Math.min(this.limit, piece.length);
    const tail: string = piece.slice(-count);
    const kept: number = this.limit - count;
    const prefix: string = kept === 0 ? '' : this.text.slice(-kept);
    this.text = Buffer.from(prefix + tail, 'utf16le').toString('utf16le');
  }

  get length(): number {
    return this.text.length;
  }

  toString(): string {
    return this.text;
  }

  /** The last `count` non-empty lines, oldest first. */
  tail(count: number): string[] {
    if (count <= 0) return [];
    return this.text
      .split(/\r?\n/)
      .filter((line: string): boolean => line.trim() !== '')
      .slice(-count);
  }

  clear(): void {
    this.text = '';
  }
}
