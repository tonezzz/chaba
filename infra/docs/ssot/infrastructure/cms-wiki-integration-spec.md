---
title: "SSOT Content & Knowledge Base (CMS/Wiki/Board) Integration Spec"
category: "architecture"
owner: "Documentation & Infrastructure Team"
status: "proposed"
---

# SSOT-Driven CMS, Wiki, and Board Synchronization via Ansible

## 1. Objective
Extend our established Ansible closed-loop control pane to govern and synchronize our external knowledge bases, MediaWiki installations, Kanban board APIs, and education wikis. This ensures that documentation, spam filters, board-api columns, and knowledge repositories remain strictly aligned with our centralized Single Source of Truth (SSOT).

---

## 2. Proposed Scope of Ansible Automation for CMS/Wiki/Board

### A. MediaWiki & Education Wiki Synchronization (`infra/ansible/mediawiki/`)
* **Spam Filter & Hardening Automation:**
  * Utilize existing roles (`mediawiki_spam_cleanup`, `mediawiki_hardening`) to automatically deploy AbuseFilter rules, TitleBlacklist drafts, and LocalSettings configurations across MediaWiki instances.
* **Education Wiki Publishing:**
  * Automatically publish and sync Markdown education wikis (such as our newly created `education-ansible-control-pane.wiki`) into live MediaWiki page endpoints or database storage via automated API synchronization plays.

### B. Kanban Board & Board-API Column State Enforcement
* **Board Column SSOT Intent (`docs/ssot/board/board-columns.ssot.yml`):**
  * Define expected board columns, card lifecycle stages, and webhook endpoints as declarative SSOT.
* **Ansible Board Auditor (`ansible/tasks/board-audit.yml`):**
  * Query the board-api endpoints during control pane evaluation to verify that required lab columns, triage queues, and operational tags exist and match intent.

---

## 3. Implementation Blueprint: CMS/Wiki Control Pane Task

Here is how we can integrate CMS/Wiki checks into our master orchestrator (`control-pane-eval.yml`):

```yaml
---
- name: Phase 11 - CMS, Wiki & Board State Synchronization
  block:
    - name: Load CMS & Wiki SSOT intent
      ansible.builtin.include_vars:
        file: "{{ playbook_dir }}/../../docs/ssot/infrastructure/cms-ssot.yml"
        name: ssot_cms_intent

    - name: Audit MediaWiki hardening and spam filter deployment
      ansible.builtin.include_tasks: ../mediawiki/playbooks/hardening.yml
      when: ssot_cms_intent.mediawiki_hardening_enabled | default(false) | bool

    - name: Sync education wikis to CMS endpoints
      ansible.builtin.uri:
        url: "{{ ssot_cms_intent.wiki_api_endpoint }}"
        method: POST
        body_format: json
        body:
          title: "{{ item.title }}"
          content: "{{ lookup('file', item.path) }}"
      loop: "{{ ssot_cms_intent.monitored_wikis }}"
      ignore_errors: true
  rescue:
    - name: CMS audit notice
      ansible.builtin.debug:
        msg: "CMS/Wiki synchronization completed with notices."
```
