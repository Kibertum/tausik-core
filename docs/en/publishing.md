# Two lines: where development happens, and what a consumer sees

<!-- doc-map: reader=maintainer; zone=reference -->

Decision #267 (29.08): **GitLab is the development line, GitHub is the release
mirror.** It replaced the 25.08 wording ("GitHub becomes the primary place of
development"), which went unexecuted for five sessions straight — branches lived
in GitLab throughout. The decision was brought to the practice rather than the
practice to the decision.

This page exists because until it, the publication procedure lived ONLY in
decisions. A decision executed by an agent's memory rather than by a mechanism
is not executed, and those five sessions are the evidence.

RU mirror: [`../ru/publishing.md`](../ru/publishing.md).

## Resume without repeating completed steps

Keep the development/public SHAs fixed. Run the existing check with `--tag`:

```sh
tausik publish verify --from <development-sha> --snapshot <public-sha> --tag vX.Y.Z
```

It prints the candidate and one missing step. It changes no refs or files.
Matching tags and Releases are not recreated; conflicting tags or unreadable
remote state refuse. Repeat the check after performing the printed step through
the normal owner-approved command. CI/signature checks still precede a new tag.

If the signature expires or a failed push spends its nonce, rerun only the
original workflow's last `protected-verifier` job:
`gh run rerun <run-id> --job <protected-verifier-job-id>`. Download its updated
attestation artifact into `dist/` and repeat `publish ci-check`. The signer
revalidates retained reports; platform tests do not rerun. The Windows job
retains its own attempt identity. TTL/signature/nonce checks remain unchanged.
This applies to releases built with the updated workflow; immutable older
workflow revisions are not modified.

## Which is which

| Line | What it is | What lives there |
|---|---|---|
| `origin` — GitLab | The development line | The full history: branches, waves, the project's own accounting. Every push goes here and every push builds CI (fast lane in stage `test`, full lane in `test-full`). |
| `github` — GitHub | The release mirror | Releases only, as FLATTENED snapshots. Measured in #189: 16 commits against 405 on `origin/main`. The two lines share no history — `git merge-base` is empty and the roots differ. |
| `tausik/site` — GitLab | The tausik.tech site | A separate repository (VitePress, build, nginx, the site's own CI). Neither core nor the public line carries a trace of it — measured over both trees in session #255 at zero, and `tests/test_site_lives_elsewhere.py` holds the zero (decision #368). A link to tausik.tech in the README is a pointer to the site, not a trace of it. |

One practical rule follows, worth remembering verbatim: **`git push github
v1-9-wave` is not a synchronisation — it carries 431 commits of the private
archive into the public line.** Publication is an act upon the TREE, not upon a
commit (decision #260).

## The publication procedure (decision #368)

GitLab keeps the whole history; GitHub receives **only the tag of the final
version** — a flattened snapshot of the FILTERED tree, committed as a
fast-forward child on top of the confirmed public head. "GitLab is identical
to GitHub" means: the snapshot's content equals the filtered tree of the tag,
byte for byte, and a machine checks that equality, not a memory.

1. The release is assembled and closed on the development line (GitLab); the
   full lane is green by the CI procedure (`.gitlab-ci.yml`: clone,
   `bootstrap --no-detect --ide all`, `pytest -m ''`).
2. The snapshot is built and verified by code — `scripts/publication_snapshot.py`,
   the `tausik publish` command:

   ```bash
   # what goes in, what stays, the leak classes on the snapshot; no commit written
   tausik publish snapshot --from v1.9.0 --parent github/main --dry-run
   # the snapshot on top of the public head; prints the three checks and the next commands
   tausik publish snapshot --from v1.9.0 --parent github/main
   # "identical": the snapshot's tree == the filtered tree of the source
   tausik publish verify --snapshot <sha> --from v1.9.0
   # after push, audit one exact ref and its history through the anonymous endpoint
   tausik publish remote-audit --remote https://github.com/Kibertum/tausik-core.git \
     --ref refs/heads/main --from v1.9.0
   ```

   The command acts on OBJECTS: the working tree, the index, branches and
   remotes are not touched. It refuses when a leak class on the snapshot is not
   zero, when `--parent` is not a commit, when that parent shares development
   ancestry or contains an excluded path anywhere in reachable history, or
   when the snapshot does not equal the filter. What it cannot know is the REMOTE's tip: a stale local
   `github/main` is caught by git's fast-forward-only push in step 4, and the
   answer to that refusal is to fetch and rebuild the snapshot on the new tip.
   Force is not a flag the command has — and the firewall forbids it anyway.
3. The claimed SENAR edition is public: `tausik publish senar-check` asks GitHub Kibertum/SENAR for the tag of the edition TAUSIK claims. It exits 1 when the tag is missing and 2 when it could not ask; either way the TAUSIK release is not tagged. It prints both versions and the SENAR releases link.
4. Push `main` as the owner's act, by hand, after reading what the command
   printed: `git push github <sha>:refs/heads/main` (fast-forward only). Do not
   push the tag yet.
5. Dispatch `Release qualification v2` with the version, exact development
   commit, and exact public snapshot commit. Its unprivileged lane jobs have no
   signing or release-environment secret and no persisted Git credential;
   checkout receives only GitHub's job token with `persist-credentials: false`.
   After the exact-snapshot lint,
   full Linux, macOS compatibility smoke, Linux upgrade-matrix, and native
   Windows Cursor/Codex upgrade lanes pass,
   a separate job in the
   protected `release-qualification` environment checks out the immutable
   workflow revision, fetches the development object through the protected
   read-only `DEVELOPMENT_REPOSITORY_URL`, independently builds the canonical
   candidate, refuses unless `github.workflow_sha` is the exact public snapshot
   SHA, verifies that the Linux matrix JUnit contains exactly 38 passing tests
   and covers all ten required journeys, verifies an empty Ruff JSON report
   against the trusted lint configuration, and ratchets the Linux full-suite JUnit
   report at 14,444 collected, 14,291 passed, and a baseline ceiling of 167
   skipped tests. The owner-approved 1.17 allowance covers six exact new
   testcase identities and reasons: four historical release-page claims,
   one Windows short-path case, and the optional official-registry guard.
   Each can contribute at most one allowance; other skipped cases remain
   subject to the 167 ceiling. Changed reasons, unknown identities and
   duplicates cannot enlarge the allowance. Raw JUnit counts remain intact;
   the case/pass floors and zero-failure rule are unchanged.
   The 1.16 skip delta is exactly four history-only claims on the new bilingual
   release pages and two Windows-only WSL bytecode cases; previous skipped cases
   are unchanged, as proved against the successful 1.15 qualification JUnit.
   It then emits its Ed25519 attestation for the independently evidenced lint,
   Linux full, and isolated upgrade-matrix lanes. Native Windows remains an
   obligatory exact-SHA compatibility canary: the attestation binds GitHub's
   successful `qualification-windows` job result, run ID, attempt, workflow SHA,
   and candidate SHA, but does not treat its candidate-writable 39-test JUnit as
   trusted evidence. The Windows job still validates that diagnostic JUnit with
   the pinned harness, disabled candidate `conftest.py`, and a bounded outer
   controller. macOS remains a required unsigned workflow dependency.
   Provision `DEVELOPMENT_REPOSITORY_URL` with a GitLab deploy token whose only
   scope is `read_repository`. Do not grant `write_repository` or `api`; audit
   the authoritative repository identity and token permissions before release.
   Place the downloaded candidate
   and attestation at
   `dist/release-qualification-v2.json` and
   `dist/release-qualification-v2.attestation.json`, then run
   `tausik publish ci-check --snapshot <sha> --from v1.9.0 --tag v1.9.0`.
   The command still requires the live GitHub `Tests` result for that exact SHA
   and now also consumes one fresh matching v2 attestation. The claim binds the
   version, development commit/tree, public snapshot commit/tree, signed
   verifier revision, projection hashes, the trusted scenario ratchet, and all
   required lane results. A stale
   green run, red or cancelled lane, missing run, timeout, unreadable API,
   missing or stale attestation, object mismatch, bad signature, or replay all
   refuse and print no tag command. GitLab CI remains necessary for development,
   but it does not prove the filtered public tree.
   The attestation expires after 30 minutes; rerun the workflow after expiry.
   The two `dist/` paths are defaults. Use `--qualification-candidate` and
   `--qualification-attestation` only to point at downloaded artifacts.
6. Only a successful `ci-check` prints
   `git push github <sha>:refs/tags/v1.9.0` — a **refspec push**, not a second
   `git tag -a`: the name `v1.9.0` already names the release commit on the
   development line (that is what step 2 built from), and git refuses to
   create it twice. One name, two objects — the release commit on GitLab, the
   snapshot on GitHub — and one filtered tree, which `publish verify` proved
   equal. `tests/test_publish_cli.py` runs the printed acts against a bare
   remote and holds that the remote's `main` and tag land on the snapshot
   while the local name stays on the history. GitHub's tag is LIGHTWEIGHT
   (a ref, no tag object, no message — the annotated tags up to 1.8.0 were
   cut on the orphan line by hand); the release notes are the CHANGELOG and
   the GitHub Release, and `published_tags.json` records the commit either
   way. In the same pass, on the development line, `tausik/published_tags.json`
   is updated (see "Tags" below).
7. Release notes: the GitHub Release body lives at `docs/release/body-<version>.md` (not the repo root). It is written in English; the full text lives in `docs/en/whats-new-X.Y.md` and `docs/ru/whats-new-X.Y.md`; and the body links both pages. `tausik publish notes --version X.Y.Z --body-file docs/release/body-X.Y.Z.md` refuses a body that misses either page; run it before creating the release and only after exact-SHA CI is green. The rule applies from 1.10 on; published tags are not re-cut for it.
8. External authorship survives: a contributor's commits land by merge or by a
   squash carrying their `Co-Authored-By` — otherwise the authorship is erased.

The initial key ceremony is provisioned: the reviewed Ed25519 public key is in
`PINNED_PUBLIC_KEY_HEX`, while the matching hex seed exists only as the
repository secret `RELEASE_QUALIFICATION_SIGNING_SEED` (together with
`DEVELOPMENT_REPOSITORY_URL`). An unprovisioned or invalid key fails closed.
`publish ci-check` verifies against that versioned public identity and never
receives the private seed. Both values are lowercase hex encoding of exactly
32 bytes (64 characters). Generation and transfer happen on a controlled
machine; never print the seed into CI logs or a shell transcript.

The official path is not active merely because provisioning is complete. After
the reviewed workflow and public key reach the protected default branch, run
the first protected activation dry run in this exact order. At dispatch time,
the exact public snapshot SHA must still be the protected default-branch
revision that supplies the workflow: the verifier binds `github.workflow_sha`
and refuses unless it equals that public snapshot. If the branch advances,
build and qualify a new exact snapshot instead of dispatching stale evidence.

1. Dispatch the workflow from that revision with the exact development and
   public snapshot commit SHAs.
2. Confirm that the verifier fetches the authoritative GitLab object with the
   `read_repository`-only credential (no GitHub environment approval step).
3. Download both the candidate and attestation artifacts.
4. Run `publish ci-check` as a no-push acceptance check; do not execute its
   printed tag refspec. This consumes the nonce, so the downloaded artifacts
   are spent. A real tag requires a fresh workflow run and fresh downloads.
5. Record the workflow run URL or ID and its evidence in the release task.
6. Only then declare the official qualification path active.

If activation fails before a release tag exists, keep publication frozen and
do not reuse its artifacts. Revert the workflow and `ci-check` contract
together, or fix forward and repeat the whole exact-SHA activation. If a tag
already exists, never move it: patch forward with a new version. Rotate any
credential that the failed run may have exposed.

Qualification v2 is additive. It does not change the frozen adherence-v1
manifest or verifier. Its guarantee applies to the official procedure through
`publish ci-check`; it is not a claim that local code can overrule a repository
owner. Each nonce is locally single-use through an atomic marker at
`.tausik/release-qualification-v2-used/<nonce>`. This does not provide
cross-machine replay protection, and deleting the marker removes the local
memory. An owner could delete it, run raw `git push`, change
the workflow, or weaken repository settings. The operational boundary must
therefore also enforce a protected default branch, protected
`release-qualification` environment with a scoped secret and protected branch policy, and a
server-side tag ruleset. Those GitHub settings are external controls and must
be audited before every official release.

The Linux matrix and full-suite jobs run candidate bootstrap, plugins, and
tests in a disposable, unprivileged, networkless container. The image,
controller dependencies, scenario manifest, and scenario harness are
hash-pinned. The preceding candidate-dependency build stage is disposable but
networked and writable, and it runs as root inside the Docker builder. It has
no secret, host mount, or Docker socket. The committed candidate source,
generated dependency tree, and offline wheelhouse cross into the runtime image.
The runtime is read-only,
drops all capabilities, has no Docker socket, and cannot see the host artifact
directory. Before execution, the outer controller verifies the effective
Docker inspection for the exact user, network, rootfs, capabilities,
no-new-privileges, process limit, three bounded tmpfs filesystems, and absence
of mounts. The
runtime independently checks the corresponding Linux mount, status, interface,
and route state through `/proc`. After pytest terminates, the container waits
for an explicit release signal. While that same container is still alive, the
outer controller reads at most 32 MiB of untrusted JUnit from the 64 MiB
`/result` tmpfs through `docker exec`, validates it, performs the public-remote
observation itself, and keeps the completed lane JUnit only in controller
memory. It then signals release, verifies the final container exit, atomically
publishes the host JUnit without overwriting an existing target, and cleans up
the container and image. The
protected verifier later builds the candidate and attestation
artifacts. The macOS compatibility smoke contributes only a workflow
job result through the trusted `needs` topology. It has no separately verified
JUnit identity and is excluded from the signed `REQUIRED_LANES` claim. Its
bootstrap venv is installed offline from a platform wheelhouse downloaded with
the same trusted hash lock before candidate execution.

This boundary prevents ordinary candidate bootstrap, dependency, plugin, and
test code from replacing the trusted controller or its evidence. It does not
prove honest behavior by a deliberately test-aware malicious SUT that chooses
to mimic expected answers while it is being tested. That threat requires an
independent oracle or a stronger execution model and is outside this release
qualification claim.
After the ledger directory itself is durable, the marker file and that
directory are fsynced on POSIX. The first creation of the ledger directory is
still subject to parent-filesystem power-loss behavior. On Windows, exclusive
creation prevents concurrent reuse, but power-loss durability still depends on
the filesystem and the external server controls above.

## Containment when a public ref is contaminated

A filtered tip does not repair an exposed ancestor. Stop publication and use
this incident path when `publish remote-audit` reports a wrong tree, an excluded
historical path, or development ancestry:

1. Record the exact anonymous `ls-remote` values for every affected branch and
   tag. Keep the manifest and any bundle in owner-controlled storage, never in
   the public repository.
2. Scan reachable content for credentials and personal data without copying
   matched literals into a report. Rotate a confirmed credential first. The
   owner decides legal or customer notification for confirmed personal data.
3. Build a history-independent candidate with `tausik publish recovery --from
   <development-release-ref>`. It creates an orphan commit object, moves no ref,
   and deliberately prints no push command. `publish verify` must report both an
   equal filtered tree and no excluded reachable history.
4. Before mutation, name the exact old SHA, replacement SHA and every affected
   ref. Back up the old objects privately. Rewriting `main` disrupts clones;
   deleting a branch removes links; moving or deleting a tag changes or breaks
   consumer pins.
5. A force-with-lease replacement, branch deletion, tag move/deletion, Release
   edit, cached-object removal request, or public notice requires the owner's
   explicit approval for those exact acts. Ordinary release permission is not
   containment permission.
6. After approved mutation, run `publish remote-audit` through the anonymous URL
   for every surviving exact ref. Missing, network, or fetch error is a refusal,
   not green. Also prove no remaining advertised ref reaches the contaminated
   commits.
7. Rollback restores the recorded old refs and therefore re-exposes the data.
   Use it only on a new explicit owner decision.

The normal fast-forward-only publication path remains the rule. Recovery exists
for a measured exposure and cannot be enabled by project configuration.

## What is published: a filter, not the whole tree

Before #368 EVERYTHING git tracked went out, `tausik/` included — the
project's own accounting. Measured in session #251: `github/main` carried
2438 files of `tausik/` out of 3576, 70 % of what a consumer cloned — and the
the declared leak classes lived in that accounting.

The exclusions are now ONE declared constant,
`publication_snapshot.EXCLUDED_FROM_PUBLIC_SNAPSHOT`, held by
`tests/test_publication_snapshot.py`:

| Stays on the development line | Why |
|---|---|
| `tausik/tasks/`, `tausik/stories/`, `tausik/epics/`, `tausik/decisions/`, `tausik/memory/`, `tausik/graph-snapshots/` | the state projection that carries state between machines on a branch; of no use to a consumer of the framework |
| `docs/ru/research/release-111-economy-plan-2026-10-01.md` | internal release planning with development-tracker links; the measured results remain public elsewhere |
| `.gitlab-ci.yml` | the development line's pipeline |
| `scripts/ci_lane_dev.py`, `tests/test_ci_lane_dev.py` | the reader for that pipeline: tooling for a host the public repository has no relationship with. `cli_push_ok` imports it OPTIONALLY, so the published tree works without it and stays silent rather than complaining |

`AGENTS.md` and `CLAUDE.md` remain public, but the snapshot empties their generated
`DYNAMIC` blocks. Stable agent guidance ships; the current development session,
task names and host transcript path do not.

The ratchet files `tausik/*.json` (`gates`, `policy`, `published_tags`,
`spec_coverage`) **travel**: gates and tests read them. Measured on the 1.9
tree: 1308 files go out, 3090 stay.

The leak classes are still checked by machine — over the WHOLE tree
(`tests/test_publication_lines.py`) and over the SNAPSHOT (`tausik publish
snapshot` refuses on a non-zero class). Measured in session #256:

| Class | Was (#180) | Whole tree | Snapshot | Status |
|---|---|---|---|---|
| A local path carrying the user's name | 12 files | **0** | **0** | cleaned, held by a ratchet |
| Another client's project name | 44 files | **0** | **0** | cleaned, held by a ratchet |
| The internal host `gitlab.yumash.ru` | 17 files | 4 files | **0** | remainder declared on the tree, zero on the snapshot |
| A dev-machine path such as `D:\Work` | not measured | 22 files | **0** | remainder declared on the tree, zero on the snapshot |

The remainder on the whole tree lives in the accounting that does not go out;
its count is pinned and growth is red. On the snapshot both classes are zero,
and that is a refusal by the command, not a declaration.

A file that DESCRIBES a leak — this page, the task about it, the decision, the
test itself — is not a leak. Otherwise the check would forbid writing about the
problem, which costs more than the problem.

## Tags: a published tag is a promise, not a bookmark

The README tells consumers to add this repository as a git submodule, and a
submodule is pinned by SHA or by tag. Moving a published tag therefore relocates
SOMEBODY ELSE'S pin onto a different tree, silently. Force-push is already
refused here on the same reasoning, and git itself declines to overwrite a tag
with "would clobber existing tag". So:

**a published tag is never moved, never deleted, never re-cut.**

### What was measured (session #233, `git ls-remote` on both lines)

| | public (github) | private (origin) | local |
|---|---|---|---|
| tags | 9 | 17 | 22 |

Only on origin: `v1.1.0` `v1.2.0` `v1.3.0` `v1.3.2` `v1.3.7` `v1.4.0` `v1.4.1`
`v1.4.2` `v1.5.2`. Only on github: `v1.5.3`.

Eight names exist on both, and **all eight point at DIFFERENT objects** — not one
of them agrees:

| tag | github | origin |
|---|---|---|
| `v1.5.5` | `8084cc9f` | `c61bbb10` |
| `v1.5.6` | `f380a2e0` | `698f2d00` |
| `v1.5.7` | `7c311e81` | `7eb40153` |
| `v1.5.8` | `49dcf47d` | `e4f961b0` |
| `v1.6.0` | `c50c6de9` | `af283bdf` |
| `v1.6.1` | `e036321d` | `cdde825a` |
| `v1.7.0` | `bf13a09e` | `2ec833a5` |
| `v1.8.0` | `623fb4ee` | `3866702f` |

The cause was measured rather than assumed: the public tags were cut on an orphan
snapshot that shares no ancestor with the real history. The same release number
names two different trees — and before 1.9 a tag name is NOT a shared address
between the lines.

### What is done about it

The past is not repaired: the thirteen missing tags are NOT backfilled and the
eight divergent ones are NOT reconciled. Either action would relocate somebody
else's pin.

The divergence is declared by this table and held by a mechanism:
`tausik/published_tags.json` carries the nine name→object pairs taken from the
public line, and `tests/test_published_tags_are_promises.py` compares a live
`ls-remote` against them. Changing, vanishing AND appearing all count as
movement. An unreachable remote produces a SKIP with its reason, never a green: a
check that passes without reaching the remote asserts what it never measured.

### The publication step added in 1.9

From 1.9 the two objects behind one name are the MODEL, not an accident
(decision #368): the name on the development line names the release commit
with its history, the name on GitHub names the snapshot of that commit's
filtered tree, and the trees agree under the filter by `publish verify`. What
was an unexplained divergence in the eight rows above is a stated relation
from `v1.9.0` on. `tausik/published_tags.json` is updated on the development
line **in the same pass as the push**, as the commit right after it: the
snapshot cannot carry its own sha, so the copy of that file inside the snapshot
is by construction one release behind — a consumer's clone has no remote named
`github`, and the promise check skips there with its reason rather than
asserting a comparison it never made.

## See also

- [`security-checklist.md`](security-checklist.md) — what is checked before anything goes out
- [`sessions.md`](sessions.md) — where decisions such as #267 are recorded
