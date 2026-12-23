# Wireless CarPlay SoftAP bring-up — review pass 2: fix verification

This is the second pass over the wireless-ap-bringup diff. Pass 1 (NEEDS_CHANGES) flagged three issues: a service-restart defect in `ap-bringup.sh`, a misleading mechanism comment in `71-cplay-ap-net.rules`, and an undocumented rules-vs-policy limitation in the firewall re-apply loop. The fix commit addresses all three, and each fix holds up under inspection: the stop path now renames `wlan0` back to `eth_wifi` behind a guard that also handles the distinct-AP-interface case, the udev comment now describes first-NAME-wins ordering with an [I] tag, and the policy limitation is now documented in both the payload comment and EVIDENCE.md, backed by a parse of the dump's tcf blob. I independently spot-checked that blob: its sha256 matches the citation and it contains zero `wlan` references, confirming the part of the claim that decides the issue — the tcf reload does not wipe the CarPlay rules.

Watch for: nothing blocking. One informational note — the blob's chain policies are binary verdict fields I did not decode myself, so the `:INPUT DROP` claim rests on the coder's parse; it is consistent with the blob format and with the chain bench's observed DROP default.

**Verdict**: APPROVED

## High-level view

The restart fix is the only behavioral change. The stop path now down-renames `wlan0` back to `eth_wifi` when `eth_wifi` is absent — the same-device case from the pass-1 finding — restoring the precondition the start path's `iwpriv eth_wifi sap*` commands need. When the driver creates a distinct AP interface, `eth_wifi` (the primary) still exists, the guard skips the rename, and nothing tries to steal the primary's name.

The other two fixes are comment-only. The udev rule's text is unchanged and was never the problem; the comment now attributes the primary's protection to first-NAME-wins ordering rather than to the sysfs gate, honestly tagged [I] since that is standard udev semantics unverified against the target's udev build. The firewall comment and EVIDENCE.md document the rules-only re-apply limitation and cite a parse of the dump's tcf blob: the reload sets policy itself (`:INPUT DROP`, `:FORWARD DROP`, `:OUTPUT ACCEPT`) and carries no `wlan+` rules. My own strings-level check of that blob corroborates the decisive half — zero `wlan` references in the 4,912-byte ruleset the reload installs — so a tcf reload cannot remove rules it never carried, which closes the pass-1 concern.

<details>
<summary>Issues (0)</summary>

No blocking concerns remain. All three pass-1 findings are resolved in the fix commit; verification details are in the Details section below.

</details>

<details>
<summary>Details</summary>

## Restart fix: residual lifecycle detail

The guarded rename-back leaves the link down. The start path tolerates that: `iwpriv` operates regardless of link state, and the start path ends with `ip link set wlan0 up` after its own rename. The script remains a written on-target procedure that no bench exercises, so the commit's claim that no re-run was owed is correct; `bash -n` on the edited scripts passed per the commit message.

## Policy limitation: what the blob check does and does not confirm

The cited blob (`etc/sysconfig/libiptc-so_set_replace.blob`, sha256 BB317E85…13FA1C) exists and matches its digest. A strings pass over it shows a genuine libiptc filter-table ruleset (table name `filter`, `ERROR` chain, `conntrack`/`multiport` matches, `tcp`/`udp` modules, interfaces `eth_wifi`, `ppp0`, `eth_inter`) and zero occurrences of `wlan`. Since the reload installs no `wlan+` rules, it cannot delete them, and the re-applied CarPlay ACCEPT rules remain load-bearing after any tcf reload the dump can perform.

The one part not independently verified is the specific policy values — policies live in binary verdict fields in this format, not strings — so `:INPUT DROP` specifically rests on the coder's parse. It is consistent with everything else observed (the chain bench's negative control relied on a DROP default) and with the blob's structure, so this is informational, not a concern. The unhandled case (a reload resetting INPUT to ACCEPT) is explicitly named in both the payload comment and EVIDENCE.md as not occurring in the dump.

</details>

<details>
<summary>File map</summary>

Fix commit (`92cc066`) only; the rest of the diff was reviewed in pass 1.

- `.agents/tasks/wireless-ap-bringup/payload/ap-bringup.sh` — stop path renames `wlan0` back to `eth_wifi` behind a both-cases guard
- `.agents/tasks/wireless-ap-bringup/payload/71-cplay-ap-net.rules` — comment corrected to first-NAME-wins; rule text unchanged
- `.agents/tasks/wireless-ap-bringup/payload/gr86-cplay-firewall.sh` — comment documents the rules-only re-apply limitation with the blob-parse result
- `.agents/tasks/wireless-ap-bringup/EVIDENCE.md` — step 5 gains the chain-policy follow-up paragraph

Full diff: `git diff origin/main` in `d:\Downloads\Kiro WorkSpaces\Toyobaru-Open-Headunit`.

</details>
