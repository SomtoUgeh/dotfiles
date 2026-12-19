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

    let timedOut = false;
    const timer = setTimeout(() => {
      timedOut = true;
      proc.kill("SIGKILL");
    }, timeoutMs);
    const stderrPromise = new Response(proc.stderr).text();

    try {
      const [exitCode, stderr] = await Promise.all([proc.exited, stderrPromise]);
      if (timedOut) {
        return {
          status: null,
          stderr: `Hook command timed out after ${timeoutMs}ms`,
          timedOut: true,
        };
      }
      return {
        status: exitCode,
        stderr: stderr.trim(),
      };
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
