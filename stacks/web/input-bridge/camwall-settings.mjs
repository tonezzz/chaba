const isRetiredEffect = effect =>
  String(effect).toLowerCase().startsWith("yolo");

export function stripRetiredCamwallEffects(settings, zone, warn = console.warn) {
  if (!settings || typeof settings !== "object" || Array.isArray(settings))
    return { settings, removed: [] };
  const effects = Array.isArray(settings.effects) ? settings.effects : null;
  if (!effects) return { settings, removed: [] };
  const removed = effects.filter(isRetiredEffect);
  if (!removed.length) return { settings, removed };
  warn(`[input-bridge] ${zone}: stripped retired YOLO effects: ${removed.join(", ")}`);
  return {
    settings: {
      ...settings,
      effects: effects.filter(effect => !isRetiredEffect(effect)),
    },
    removed,
  };
}

export function stripRetiredCamwallState(zones, warn = console.warn) {
  if (!zones || typeof zones !== "object" || Array.isArray(zones))
    return { zones, changed: false };
  let changed = false;
  const sanitized = {};
  for (const [zone, state] of Object.entries(zones)) {
    if (!state || typeof state !== "object" || Array.isArray(state)) {
      sanitized[zone] = state;
      continue;
    }
    const result = stripRetiredCamwallEffects(state.settings, zone, warn);
    if (result.removed.length) {
      changed = true;
      sanitized[zone] = { ...state, settings: result.settings };
    } else {
      sanitized[zone] = state;
    }
  }
  return { zones: changed ? sanitized : zones, changed };
}
