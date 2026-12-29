# Check one change against its requirements

Read the project's review policy and [threat model](THREAT-MODEL.md) first.
Use one read-only review of the requested change. Follow the project's
independence and approval rules. Do not start a broader audit.

1. **Identify the change.** Record the base, head, comparison used and any
   uncommitted changes. List added, moved, modified and removed files. If the
   target is missing or ambiguous, name what is needed to finish.
2. **Name the intended result.** For each changed responsibility, cite the
   approved requirement and the control that should preserve it. Distinguish
   an intentional policy change from a change in implementation.
3. **Compare the evidence.** Read the relevant diff and its tests. Match the
   evidence to the exact version, target and user role. State which outcomes
   were demonstrated and which rely on an assumption. Never infer a live
   setting from a local example.
4. **Report scope.** Give a disposition and reason for each file. Separate
   pre-existing work, new deviations from the requirements and things left
   unverified. Report coverage as reviewed files out of all changed files.
   Missing evidence is an open check. Keep personal data and secrets out.
5. **Recheck.** On a new revision compare the whole current change to its
   base. Revisit affected controls and dependent tests. Retain the earlier
   result with its original scope. Record a fresh conclusion only for evidence
   that still applies.

Return the scoped result in the reply. Do not post, merge, edit the target,
drive a live service or change the project's acceptance state.

This is the local defensive guide for the
[Cloudflare change review mode](https://github.com/cloudflare/security-audit-skill/blob/ff8913ca900023b4b50b7d0db54fb9c321d7d29f/skills/security-audit/DIFF-REVIEW.md).
