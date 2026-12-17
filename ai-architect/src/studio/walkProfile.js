import DEFAULT_PROFILE from '../data/walkthroughProfile.json';

/**
 * Walkthrough profile & element tagging shared by the GLB optimizer and the walkthrough controller.
 *
 * Source of truth is the production pipeline (ai-architect-backend arch/walk_tags.py): every exported GLB carries
 *   - node extras  `aicf_walk`          -> three.js userData.aicf_walk  ('lift'|'door'|'passable'|'stair'|'floor')
 *   - scene extras `aicf_walk_profile`  -> gltf.scene.userData.aicf_walk_profile (player/lift/level params + rules)
 * The bundled JSON (a copy of the backend profile, kept identical by a backend test) only serves legacy GLBs and
 * procedural scenes that carry no stamp.
 */

function deepMerge(base, over) {
  if (!over || typeof over !== 'object') return base;
  const out = Array.isArray(base) ? [...base] : { ...base };
  for (const [k, v] of Object.entries(over)) {
    out[k] = v && typeof v === 'object' && !Array.isArray(v) && base?.[k] && typeof base[k] === 'object' ? deepMerge(base[k], v) : v;
  }
  return out;
}

export function resolveWalkProfile(override = null) {
  return deepMerge(DEFAULT_PROFILE, override || {});
}

const _compiledCache = new WeakMap();

export function compileWalkRules(profile) {
  if (_compiledCache.has(profile)) return _compiledCache.get(profile);
  const tags = profile.tags || {};
  const order = profile.tag_order || Object.keys(tags);
  const rules = order.map((tag) => {
    const rule = tags[tag] || {};
    const pats = (rule.name_patterns || []).filter(Boolean);
    const ex = (rule.exclude_name_patterns || []).filter(Boolean);
    return {
      tag,
      rule,
      rx: pats.length ? new RegExp(pats.map((p) => `(?:${p})`).join('|'), 'i') : null,
      exclude: ex.length ? new RegExp(ex.map((p) => `(?:${p})`).join('|'), 'i') : null,
    };
  });
  _compiledCache.set(profile, rules);
  return rules;
}

/** Same priority as the backend: IFC class > catalog category > studio part id > name patterns. */
export function classifyWalk({ name = '', ifcClass = '', category = '', partId = '' } = {}, rules) {
  const ok = (r) => !(r.exclude && name && r.exclude.test(name));
  for (const r of rules) if (ifcClass && (r.rule.ifc_classes || []).includes(ifcClass) && ok(r)) return r.tag;
  for (const r of rules) if (category && (r.rule.catalog_categories || []).includes(category) && ok(r)) return r.tag;
  for (const r of rules) if (partId && (r.rule.part_ids || []).includes(partId) && ok(r)) return r.tag;
  for (const r of rules) if (r.rx && name && r.rx.test(name) && ok(r)) return r.tag;
  return '';
}

/** Tag of a three.js object: pipeline stamp (self or ancestors) first, then the profile rules on names/userData. */
export function walkTagFromObject(obj, rules) {
  const names = [];
  let cur = obj;
  let depth = 0;
  let ifcClass = '';
  while (cur && depth < 6) {
    const ud = cur.userData || {};
    if (typeof ud.aicf_walk === 'string') return ud.aicf_walk;
    if (typeof ud.walkTag === 'string' && ud.walkTag) return ud.walkTag;
    if (!ifcClass && ud.ifc_class) ifcClass = String(ud.ifc_class);
    if (cur.name) names.push(cur.name);
    cur = cur.parent;
    depth += 1;
  }
  const mat = Array.isArray(obj.material) ? obj.material[0] : obj.material;
  if (mat?.name) names.push(mat.name);
  return classifyWalk(
    { name: names.join(' '), ifcClass, category: obj.userData?.category || '', partId: obj.userData?.partId || '' },
    rules
  );
}

/** Behaviour of a tag in the tour: 'solid' | 'pass' | 'lift'. */
export function walkBehavior(profile, tag) {
  if (!tag) return 'solid';
  return (profile.behavior || {})[tag] || 'solid';
}
