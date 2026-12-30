# Historical milestones

Audit: 30 December 2026. All eight original branch heads were inspected. Each earlier head is a strict ancestor of the frozen beta; no divergent commits were found. Preserve these commit IDs and use a merge commit (not squash or rebase) for consolidation to maintain ancestry. Do not delete branches until proposed milestone tags are created and verified and the maintainer explicitly approves deletion.

| Original branch | Immutable commit | Proposed tag (not created) | Commits to beta |
|---|---|---|---:|
| main | [`806013b90f87`](https://github.com/N7155N/Universal-EHSI---Lua-X-plane-12.x/tree/806013b90f8783752c218f33a493036c1506770a) | `v0.7.3` | 7 |
| v0.7.4-vsd-weather | [`4650d04229a4`](https://github.com/N7155N/Universal-EHSI---Lua-X-plane-12.x/tree/4650d04229a47fb91c6fe0f51d31b77ffa2ff30a) | `v0.7.4` | 6 |
| v0.7.5-compact-display | [`5950b278d0de`](https://github.com/N7155N/Universal-EHSI---Lua-X-plane-12.x/tree/5950b278d0def377a3d0c3ffd698cce231eb6a72) | `v0.7.5` | 5 |
| v0.7.6-native-weather | [`ef337cc11a29`](https://github.com/N7155N/Universal-EHSI---Lua-X-plane-12.x/tree/ef337cc11a29d0cc3f599b81b0c8155bccc41490) | `v0.7.6` | 4 |
| v0.7.7-research-lab | [`5ecbe25fb295`](https://github.com/N7155N/Universal-EHSI---Lua-X-plane-12.x/tree/5ecbe25fb295be9745ce8592eef567b6441fae14) | `v0.7.7` | 3 |
| v0.7.8-fms-opera | [`3c29d46a8005`](https://github.com/N7155N/Universal-EHSI---Lua-X-plane-12.x/tree/3c29d46a8005f3c1513bd5a80cd496e47ed8f46c) | `v0.7.8` | 2 |
| v0.7.9-beta-candidate | [`49b32330b568`](https://github.com/N7155N/Universal-EHSI---Lua-X-plane-12.x/tree/49b32330b568f135dd9473dd8ca5334ad7efcf7e) | `v0.7.9` | 1 |
| v0.8.0-community-beta1 | [`3001f31fd1ff`](https://github.com/N7155N/Universal-EHSI---Lua-X-plane-12.x/tree/3001f31fd1ff7929a492eed200664104f082385c) | `v0.8.0-beta.1` | 0 |

Historical payload copies are proposed for removal from the **working tree only**. The commits above retain all original source and release snapshots. For rollback download or check out the v0.7.9 commit and use its Release_v0.7.9 directory. Tags and releases were absent at audit; no tags have been created.
