# Do not remove this directory's venv

`venv/` in this directory is a **live runtime dependency of
`okta-poller.service`**, a systemd unit on this VM belonging to an unrelated
repo (`okta-aws-siem`, Stage 1 of the Okta SIEM pipeline).

That service's `ExecStart` runs:

```
/home/user/multicloud-identity-governance-NEW/venv/bin/python3 /home/user/okta-aws-siem/scripts/poller.py
```

This was confirmed directly on 2026-09-09 — not just read from the unit file,
but cross-checked against the actual running process: `systemctl status
okta-poller.service` showed an active PID with 5 days of uptime, and its
cgroup entry showed the exact same interpreter path actually being executed.

**Before deleting, renaming, or archiving this directory (or just its `venv/`)
as part of cleaning up MIG's multiple local directories
(`multicloud-identity-governance`, `-STALE-DO-NOT-USE`, the backup bare
repos), check whether `okta-poller.service` still depends on this exact
path.** If it does, that service needs to be repointed at its own dedicated
venv *first* — otherwise it will silently stop running the moment this
directory goes away, with nothing here or in that repo's own tooling to
signal why.

This file is documentation only. It doesn't fix the underlying coupling
(an unrelated repo's production service borrowing this project's venv is
its own known issue, tracked separately) — it just makes the dependency
visible before someone finds out about it the hard way.
