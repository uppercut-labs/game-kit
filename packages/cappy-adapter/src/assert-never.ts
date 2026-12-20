/** A new owned variant must be handled where its union is consumed. */
export function assertNever(_value: never): never {
  throw new Error('Unexpected union variant');
}
