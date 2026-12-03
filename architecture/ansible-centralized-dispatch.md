# Centralized Job Dispatch via Ansible: Architecture Analysis

## Executive Summary

Moving from **distributed agents** (one per host) to **centralized Ansible-based dispatch** trades operational simplicity for architectural control. This document expands the idea, maps trade-offs, and identifies where the approach shines vs. where it hits limits.

---

## Current Model: Distributed Agents

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│   Host A    │     │   Host B    │     │   Host C    │
│  ┌───────┐  │     │  ┌───────┐  │     │  ┌───────┐  │
│  │ Agent │  │     │  │ Agent │  │     │  │ Agent │  │
│  └───────┘  │     │  └───────┘  │     │  └───────┘  │
└─────────────┘     └─────────────┘     └─────────────┘
       ▲                   ▲                   ▲
       │                   │                   │
       └───────────────────┴───────────────────┘
                           │
                    ┌──────┴──────┐
                    │  Queue/     │
                    │  Scheduler  │
                    └─────────────┘
```

**Characteristics:**
- Agents pull work or receive push from central scheduler
- Each agent knows local state (GPU, memory, disk, running jobs)
- Scheduler makes placement decisions based on reported heartbeats
- Horizontal scaling: add host → add agent

---

## Proposed Model: Ansible-Centralized Dispatch

```
┌─────────────────────────────────────────────────────┐
│              Control Node (Ansible)                 │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────┐  │
│  │ Inventory &  │  │  Load        │  │  Job     │  │
│  │  Grouping    │──│  Assessment  │──│  Router  │  │
│  └──────────────┘  └──────────────┘  └──────────┘  │
└─────────────────────────────────────────────────────┘
         │                    │                  │
    ┌────┴────┐          ┌────┴────┐        ┌────┴────┐
    ▼         ▼          ▼         ▼        ▼         ▼
┌───────┐ ┌───────┐  ┌───────┐ ┌───────┐ ┌───────┐ ┌───────┐
│Host A │ │Host B │  │Host C │ │Host D │ │Host E │ │Host F │
│(bare) │ │(bare) │  │(bare) │ │(bare) │ │(bare) │ │(bare) │
└───────┘ └───────┘  └───────┘ └───────┘ └───────┘ └───────┘
```

**Characteristics:**
- Control node runs Ansible playbooks to **probe** host capacity
- Playbook gathers facts → filters eligible hosts → dispatches job
- Job execution via `ansible-playbook` or `ansible` ad-hoc with `async`
- No persistent agent on targets; SSH + Python only

---

## Detailed Comparison

| Dimension | Distributed Agents | Ansible Centralized |
|-----------|-------------------|---------------------|
| **Control granularity** | Scheduler decides, agent executes | Control node decides *and* executes |
| **State freshness** | Heartbeat interval (seconds) | On-demand facts (minutes) |
| **Scalability** | 100s–1000s hosts | ~50–200 hosts practical |
| **Latency to dispatch** | Sub-second | 10s–60s (fact gathering + playbook) |
| **Host requirements** | Agent runtime, auth, config | SSH + Python only |
| **Fault isolation** | Agent crash = one host down | Control node crash = fleet down |
| **Idempotency** | Agent-managed | Native (Ansible modules) |
| **Audit trail** | Scheduler logs | Playbook runs + `changed` status |
| **Rollback** | Agent-specific | `ansible-playbook --reverse` / handlers |
| **Dynamic inventory** | Native | `inventory` plugins + `add_host` |
| **GPU/accelerator awareness** | Agent reports | `community.general.gpu_info` / custom facts |

---

## Where Ansible-Centralized Shines

### 1. **Heterogeneous / Bare-Metal Fleets**
- No agent bootstrap needed; SSH keys + Python = done
- Works on any Linux/BSD with SSH
- Ideal for: on-prem clusters, edge nodes, mixed OS

### 2. **Compliance & Audit Requirements**
- Every dispatch = playbook run = logged, reviewable, signed
- `changed`/`failed` status per task = natural evidence
- Integrates with Ansible AAP / AWX for RBAC, approval gates

### 3. **Infrastructure-as-Code Consistency**
- Job dispatch *is* infrastructure change
- Same tooling for provisioning, config, and workload placement
- GitOps: dispatch playbooks in repo, PR-reviewed

### 4. **Low-Frequency, High-Impact Jobs**
- ML training runs, batch renders, DB migrations
- Minutes/hours per job → dispatch latency negligible
- Idempotent re-run on failure built in

### 5. **Policy-Driven Placement**
```yaml
# Example: place on GPU hosts with >20GB VRAM, <70% load
- name: Assess GPU capacity
  community.general.gpu_info:
  register: gpu_facts

- name: Select eligible hosts
  set_fact:
    eligible_hosts: "{{ groups.gpu_hosts | selectattr('ansible_facts.gpu_info[0].memory_free_mb', '>', 20000) | selectattr('ansible_facts.loadavg[0]', '<', ansible_facts.processor_vcpus * 0.7) | list }}"
```

---

## Where It Struggles

### 1. **Scale & Latency**
| Host Count | Fact Gather | Playbook Dispatch | Total |
|------------|-------------|-------------------|-------|
| 10         | ~5s         | ~3s               | ~8s   |
| 50         | ~25s        | ~10s              | ~35s  |
| 100        | ~50s        | ~20s              | ~70s  |
| 200        | ~100s       | ~40s              | ~140s |

- **Mitigation**: `fact_caching` (jsonfile/redis), `async` + `poll: 0`, limit parallelism with `serial`/`throttle`
- **Hard limit**: SSH connection storm, Python process fork overhead on control node

### 2. **No Persistent Local Intelligence**
- Agent can react *instantly* to OOM, GPU reset, thermal throttle
- Ansible sees this only on next fact gather
- **Hybrid fix**: lightweight `systemd` watchdog on host → posts to control API

### 3. **Control Node = SPOF**
- Mitigate: HA control nodes (AAP), or `ansible-pull` fallback on hosts
- But `ansible-pull` reverts to agent model

### 4. **Streaming / Long-Running Job Visibility**
- `async` + `poll` gives limited stdout streaming
- No native "tail -f" across 50 hosts
- **Fix**: `callback_plugins` → log aggregation (Loki, Elastic), or `async_status` polling

### 5. **Queue Semantics**
- Ansible has no queue: no priority, no fair-share, no backpressure
- You build it: playbook → writes to DB/Redis → consumer playbook picks up
- At that point, you've rebuilt a scheduler

---

## Hybrid Architecture (Recommended)

```
┌──────────────────────────────────────────────────────────────┐
│                      Control Plane                           │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────┐   │
│  │  Scheduler  │──│  Ansible    │──│  Inventory / CMDB   │   │
│  │  (Queue,    │  │  Dispatcher │  │  (NetBox, Nautobot, │   │
│  │   Priority) │  │  (Playbooks)│  │   dynamic inventory)│   │
│  └─────────────┘  └─────────────┘  └─────────────────────┘   │
└──────────────────────────────────────────────────────────────┘
                              │
              ┌───────────────┼───────────────┐
              ▼               ▼               ▼
        ┌──────────┐    ┌──────────┐    ┌──────────┐
        │ Host A   │    │ Host B   │    │ Host C   │
        │ ┌──────┐ │    │ ┌──────┐ │    │ ┌──────┐ │
        │ │ Side-│ │    │ │ Side-│ │    │ │ Side-│ │
        │ │ car  │ │    │ │ car  │ │    │ │ car  │ │
        │ └──────┘ │    │ └──────┘ │    │ └──────┘ │
        └──────────┘    └──────────┘    └──────────┘
```

**Sidecar responsibilities (minimal, ~100 lines):**
- Heartbeat: CPU, mem, GPU, disk, running job IDs → push to control API (HTTP/gRPC)
- Health endpoint: `/healthz` for liveness
- Local action: SIGTERM job on OOM, GPU reset on Xid error
- **No**: job pull, scheduling, config management

**Ansible responsibilities:**
- Authoritative inventory + group membership
- Baseline config (drivers, containers, users, firewall)
- Job dispatch playbook (parameterized, idempotent)
- Remediation playbooks (drain, reboot, GPU reset)

**Scheduler responsibilities:**
- Queue, priority, fair-share, backpressure
- Placement algorithm using fresh sidecar metrics
- Emits `dispatch` event → triggers Ansible playbook via webhook / `ansible-runner` / AAP job template

---

## Concrete Implementation Sketch

### 1. Dynamic Inventory (source of truth)
```yaml
# inventory.yml
plugin: constructed
strict: false
groups:
  gpu_hosts: "'gpu' in (ansible_facts.hardware.capabilities | default([]))"
  high_mem: "ansible_facts.memtotal_mb > 65536"
  low_load: "ansible_facts.loadavg[0] < ansible_facts.processor_vcpus * 0.6"
compose:
  ansible_host: "{{ ansible_default_ipv4.address }}"
  dispatch_priority: "{{ 100 - (ansible_facts.loadavg[0] / ansible_facts.processor_vcpus * 100) | int }}"
```

### 2. Dispatch Playbook (`dispatch_job.yml`)
```yaml
---
- name: Dispatch job to eligible host
  hosts: "{{ target_group | default('gpu_hosts') }}"
  gather_facts: true
  vars:
    job_id: "{{ lookup('env', 'JOB_ID') }}"
    job_image: "{{ lookup('env', 'JOB_IMAGE') }}"
    job_command: "{{ lookup('env', 'JOB_CMD') }}"
    job_gpu_count: "{{ lookup('env', 'JOB_GPUS', default='1') | int }}"
  serial: 1  # one at a time; remove for parallel
  throttle: 5
  tasks:
    - name: Pre-flight check — GPU capacity
      community.general.gpu_info:
      register: gpu
      failed_when: false

    - name: Assert sufficient free VRAM
      assert:
        that:
          - "gpu.gpu_info | selectattr('memory_free_mb', '>', 8000) | list | length >= job_gpu_count"
        fail_msg: "Insufficient GPU memory on {{ inventory_hostname }}"
        quiet: true

    - name: Assert load headroom
      assert:
        that:
          - "ansible_facts.loadavg[0] < ansible_facts.processor_vcpus * 0.75"
        fail_msg: "Host {{ inventory_hostname }} overloaded"
        quiet: true

    - name: Pull image (idempotent)
      containers.podman.podman_image:
        name: "{{ job_image }}"
        state: present

    - name: Launch job container (async, detached)
      containers.podman.podman_container:
        name: "job-{{ job_id }}"
        image: "{{ job_image }}"
        command: "{{ job_command }}"
        device_requests:
          - driver: nvidia
            count: "{{ job_gpu_count }}"
            capabilities: [gpu]
        env:
          JOB_ID: "{{ job_id }}"
        state: started
        detach: true
      async: 86400  # 24h max
      poll: 0
      register: job_launch

    - name: Record dispatch mapping
      delegate_to: localhost
      run_once: true
      lineinfile:
        path: /var/lib/ansible/dispatch_map.txt
        line: "{{ job_id }} {{ inventory_hostname }} {{ job_launch.ansible_job_id }}"
        create: true
```

### 3. Scheduler Integration (pseudo)
```python
# scheduler.py
def place_job(job_spec):
    # 1. Query fresh facts from sidecar API (Redis cache, TTL 30s)
    candidates = sidecar_api.get_hosts(
        gpus_needed=job_spec.gpus,
        min_vram_gb=job_spec.vram_gb,
        max_load_pct=70
    )
    # 2. Score: priority, affinity, spread
    target = max(candidates, key=score_host)
    # 3. Trigger Ansible
    runner.run(
        playbook="dispatch_job.yml",
        env={"JOB_ID": job.id, "JOB_IMAGE": job.image, "JOB_CMD": job.cmd, "JOB_GPUS": job.gpus},
        limit=target.hostname,
        artifacts_dir=f"/var/log/ansible/dispatch/{job.id}"
    )
    # 4. Track async job ID for status polling
    db.save(JobDispatch(job_id=job.id, host=target.hostname, ansible_job_id=...))
```

---

## Decision Matrix: When to Choose Which

| Scenario | Recommended Model |
|----------|-------------------|
| <50 hosts, batch/ML jobs, compliance-heavy | **Ansible-centralized** |
| 50–200 hosts, mixed workloads, need queue semantics | **Hybrid (sidecar + Ansible dispatch)** |
| >200 hosts, high-throughput, sub-minute dispatch | **Distributed agents (Nomad, K8s, custom)** |
| Ephemeral cloud instances (spot, auto-scale) | **Agent + cloud-init** |
| Bare-metal, air-gapped, heterogeneous OS | **Ansible-centralized** |
| Need GPU migration, checkpoint/restore | **Agent (knows local runtime)** |
| Team already uses AAP/AWX, GitOps | **Ansible-centralized** |
| Team uses K8s/nomad for other workloads | **Unify on that scheduler** |

---

## Risks & Mitigations

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| Control node overload at scale | High | High | Fact caching, `throttle`, `serial`, HA control nodes |
| SSH key rotation / auth drift | Medium | High | `ansible.posix.authorized_key` playbook, cert-based SSH |
| Stale facts → bad placement | Medium | Medium | Sidecar heartbeats, TTL-based cache invalidation |
| No visibility into running job logs | Medium | Medium | `callback_plugin` → Loki; `async_status` polling job |
| Job stuck on unreachable host | Low | High | `timeout` on async, remediation playbook for drain/reboot |
| Ansible version drift across control nodes | Low | Medium | Containerized control plane (`ansible-runner` image) |

---

## Migration Path (If Starting from Agents)

1. **Phase 0**: Keep agents. Add Ansible for *config only* (drivers, users, hardening).
2. **Phase 1**: Deploy sidecars alongside agents. Sidecars own metrics; agents own execution.
3. **Phase 2**: New job types → Ansible dispatch. Compare latency, reliability.
4. **Phase 3**: Migrate batch/ML workloads. Keep agents for interactive/low-latency.
5. **Phase 4**: Decommission agents where Ansible covers 95%+ of dispatches.

---

## Open Questions for Your Context

1. **Host count & growth trajectory?** (Changes everything above 100)
2. **Job profile?** (Seconds vs. hours; interactive vs. batch)
3. **Current scheduler?** (Nomad, Slurm, custom, none)
4. **Compliance/audit requirements?**
5. **Team Ansible maturity?** (Playbook complexity, AAP access)
6. **GPU heterogeneity?** (A100/H100/mixed; NVLink topology matters?)
7. **Network topology?** (Flat SSH vs. jump hosts vs. mesh)
8. **Failure domain tolerance?** (Can control node downtime pause *all* dispatches?)

---

## TL;DR

> **Ansible as dispatcher** = strong for **control, audit, heterogeneous bare-metal, low-frequency jobs**.
> **Ansible as scheduler** = weak (no queue, no priority, latency at scale).
> **Hybrid (sidecar metrics + Ansible dispatch + external scheduler)** = best of both for 50–200 host GPU fleets.

**Recommendation**: Prototype the hybrid. Keep sidecars minimal (metrics only). Use Ansible for *authoritative* config + *idempotent* dispatch. Plug into your existing or new scheduler for queue semantics.