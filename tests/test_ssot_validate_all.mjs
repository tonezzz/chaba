import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const REPO = join(dirname(fileURLToPath(import.meta.url)), "..");
const CARD_REL = "docs/ssot/kanban/cards/tmp-ssot-card-bloat-probe.yml";
const SSOT_REL = "docs/ssot/tmp-ssot-bloat-probe.yml";
const CARD_IP_REL = "docs/ssot/kanban/cards/tmp-ssot-card-ip-probe.yml";
const SSOT_IP_REL = "docs/ssot/tmp-ssot-ip-probe.yml";

function oversizedYaml() {
  return `title: Tmp Bloat Probe\n${"# padding\n".repeat(760)}`;
}

function ipYaml() {
  return "title: Tmp IP Probe\nnote: resolver 1.1.1.1 and backup 9.9.9.9\n";
}

function validate(relPath) {
  const result = spawnSync(process.execPath, ["scripts/ssot-validate-all.mjs", relPath], {
    cwd: REPO,
    encoding: "utf8",
  });
  return {
    status: result.status,
    output: `${result.stdout ?? ""}\n${result.stderr ?? ""}`,
  };
}

test("kanban cards are exempt from bloat warnings while SSOT files still gate", () => {
  const cardPath = join(REPO, CARD_REL);
  const ssotPath = join(REPO, SSOT_REL);
  try {
    writeFileSync(cardPath, oversizedYaml(), "utf8");
    writeFileSync(ssotPath, oversizedYaml(), "utf8");

    const card = validate(CARD_REL);
    assert.equal(card.status, 0, card.output);
    assert.match(card.output, /Validating: kanban\/cards\/tmp-ssot-card-bloat-probe\.yml/);
    assert.doesNotMatch(card.output, /Bloat:/);

    const ssot = validate(SSOT_REL);
    assert.equal(ssot.status, 0, ssot.output);
    assert.match(ssot.output, /Bloat: \d+ lines exceeds hard threshold of 750/);
  } finally {
    rmSync(cardPath, { force: true });
    rmSync(ssotPath, { force: true });
  }
});

test("kanban cards are exempt from hardcoded-IPv4 warnings while SSOT files still gate", () => {
  const cardPath = join(REPO, CARD_IP_REL);
  const ssotPath = join(REPO, SSOT_IP_REL);
  try {
    writeFileSync(cardPath, ipYaml(), "utf8");
    writeFileSync(ssotPath, ipYaml(), "utf8");

    const card = validate(CARD_IP_REL);
    assert.equal(card.status, 0, card.output);
    assert.match(card.output, /Validating: kanban\/cards\/tmp-ssot-card-ip-probe\.yml/);
    assert.doesNotMatch(card.output, /hardcoded IPv4/);

    const ssot = validate(SSOT_IP_REL);
    assert.equal(ssot.status, 0, ssot.output);
    assert.match(ssot.output, /Data isolation: hardcoded IPv4 address 1\.1\.1\.1/);
  } finally {
    rmSync(cardPath, { force: true });
    rmSync(ssotPath, { force: true });
  }
});
