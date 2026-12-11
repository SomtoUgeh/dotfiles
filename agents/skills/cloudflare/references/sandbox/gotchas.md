# Sandbox Gotchas

A Sandbox session is a shell context within a shared container, not a security boundary between tenants. Container files, including /workspace, are ephemeral unless backed up or mounted to durable storage. Preview URLs are credentials, not proof of user authorization. Do not blindly retry a command after an ambiguous timeout.

Check the [official Sandbox documentation](https://developers.cloudflare.com/sandbox/) and the installed `@cloudflare/sandbox` declarations for the selected track (stable or the `@next` preview) before producing a runnable example. Container execution requires an actual container runtime and is a separate verification step. Do not claim runtime success from a type check alone.
