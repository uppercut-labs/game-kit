/**
 * The owner of work nothing awaits. Each detached task handles its own expected failures, so anything that arrives
 * here is a defect: it is thrown where the process sees it, as loud as an unhandled rejection.
 */
export function detach(task: Promise<void>): void {
  task.catch((error: unknown): void => {
    process.nextTick((): never => {
      throw error;
    });
  });
}
