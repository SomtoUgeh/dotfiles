# Sandbox Patterns

Derive tenant identity from authenticated server state and use separate sandbox IDs for isolation. Never interpolate untrusted branch/repository/code text into a shell command, or put credentials into clone URLs. Build dependencies into the image; inspect downloaded install scripts before execution. Keep execution, dependency installation, network access, and publication within the task authorization.

Check the [official Sandbox documentation](https://developers.cloudflare.com/sandbox/) and the installed `@cloudflare/sandbox` declarations for the selected track (stable or the `@next` preview) before producing a runnable example. Container execution requires an actual container runtime and is a separate verification step. Do not claim runtime success from a type check alone.
