const textEncoder = new TextEncoder();

export async function runCommand(command, args = [], input, cwd, timeoutMs = 15_000) {
  try {
    if (typeof Bun === "undefined") {
      return {
        status: null,
        stderr: "OpenCode shared hooks require the Bun runtime",
      };
    }

    const proc = Bun.spawn([command, ...args], {
      stdin: input ? textEncoder.encode(input) : undefined,
      cwd,
      stdout: "ignore",
      stderr: "pipe",
    });

    const stderrPromise = new Response(proc.stderr).text();
    const completion = Promise.all([proc.exited, stderrPromise]);
    completion.catch(() => {});
    stderrPromise.catch(() => {});

    let timer;
    const timeout = new Promise((resolve) => {
      timer = setTimeout(() => {
        try {
          proc.kill("SIGKILL");
        } catch {}
        try {
          proc.stderr?.cancel?.().catch(() => {});
        } catch {}
        resolve({
          status: null,
          stderr: `Hook command timed out after ${timeoutMs}ms`,
          timedOut: true,
        });
      }, timeoutMs);
    });

    try {
      return await Promise.race([
        completion.then(([exitCode, stderr]) => ({
          status: exitCode,
          stderr: stderr.trim(),
        })),
        timeout,
      ]);
    } finally {
      clearTimeout(timer);
    }
  } catch (error) {
    return {
      status: null,
      stderr: error instanceof Error ? error.message : "Unknown command error",
    };
  }
}

export function getSessionID(eventData) {
  return eventData.sessionID ?? eventData.properties?.sessionID ?? "";
}
