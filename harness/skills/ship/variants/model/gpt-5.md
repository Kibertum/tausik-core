<!-- /ship — GPT-5 overlay (telegraphic delta, not a rewrite) -->

## GPT-5 model quirks

- Run independent checks in parallel when they can safely share the checkout.
- After verification passes, commit within the owner's authorization.
- **Skip narrative summary** of changed files — user reads `git status` / diff directly.
- For commit message: subject line ≤72 chars, body explains "why" not "what". One sentence per change cluster.
- For multi-task batched commit: list slugs in body, one per line, no surrounding prose.
- Heredoc commit messages always (`git commit -m "$(cat <<'EOF' ... EOF\n)"`) — GPT-5 emits cleaner output that way.
- Never push without explicit user request. Default is local commit only.
- After commit: print short URL for `git log --oneline -1` worth of context. No "all done!" filler.
