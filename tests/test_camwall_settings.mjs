import assert from "node:assert/strict";
import test from "node:test";

import {
  stripRetiredCamwallEffects,
  stripRetiredCamwallState,
} from "../stacks/web/input-bridge/camwall-settings.mjs";

test("strips only retired YOLO effects from settings", () => {
  const warnings = [];
  const result = stripRetiredCamwallEffects(
    { effects: ["timestamp", "YOLO:person@0.35", "grid"] },
    "traffic",
    message => warnings.push(message),
  );
  assert.deepEqual(result.settings.effects, ["timestamp", "grid"]);
  assert.deepEqual(result.removed, ["YOLO:person@0.35"]);
  assert.match(warnings[0], /traffic: stripped retired YOLO effects/);
});

test("sanitizes persisted zones and preserves unrelated settings", () => {
  const warnings = [];
  const source = {
    traffic: { enabled: true, settings: { interval: 60, effects: ["grid", "yolo"] } },
    house: { enabled: false, settings: { effects: ["timestamp"] } },
  };
  const result = stripRetiredCamwallState(source, message => warnings.push(message));
  assert.equal(result.changed, true);
  assert.deepEqual(result.zones.traffic.settings, {
    interval: 60,
    effects: ["grid"],
  });
  assert.equal(result.zones.house, source.house);
  assert.equal(warnings.length, 1);
  assert.equal(stripRetiredCamwallState(result.zones).changed, false);
});
