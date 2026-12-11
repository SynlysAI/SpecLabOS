/**
 * 拼接参数路径。
 *
 * Args:
 *     prefix: 已有的路径前缀，根级字段为空串。
 *     key: 当前字段名。
 *
 * Returns:
 *     完整的参数路径，如 params.sample_name。
 */
export function joinPath(prefix, key) {
  return prefix ? `${prefix}.${key}` : String(key);
}

/**
 * 读取对象上的一个字段。
 *
 * Args:
 *     value: 参数对象。
 *     key: 字段名。
 *
 * Returns:
 *     字段值；对象为空时返回 undefined。
 */
export function getPath(value, key) {
  if (value === undefined || value === null) {
    return undefined;
  }
  return value[key];
}

/**
 * 设置参数路径上的值，不修改原对象。
 *
 * Args:
 *     value: 原参数对象。
 *     path: 参数路径，用点号分隔。
 *     next: 新值；传 undefined 表示删掉这个字段。
 *
 * Returns:
 *     新的参数对象。
 */
export function setPath(value, path, next) {
  const root = { ...(value || {}) };
  const tokens = String(path).split(".");
  if (next === undefined) {
    omitPath(root, tokens);
  } else {
    assignPath(root, tokens, next);
  }
  return root;
}

/**
 * 沿路径逐层创建对象并写入值，会复制路过的对象，不修改传入的原对象。
 *
 * Args:
 *     target: 已复制的目标对象。
 *     tokens: 用点号拆开的路径。
 *     next: 新值。
 */
function assignPath(target, tokens, next) {
  const [head, ...rest] = tokens;
  if (!rest.length) {
    target[head] = next;
    return;
  }
  const child = target[head];
  const isPlainObject =
    child !== null && typeof child === "object" && !Array.isArray(child);
  target[head] = isPlainObject ? { ...child } : {};
  assignPath(target[head], rest, next);
}

/**
 * 沿路径删掉一个字段，会复制路过的对象，不修改传入的原对象。
 *
 * Args:
 *     target: 已复制的目标对象。
 *     tokens: 用点号拆开的路径。
 */
function omitPath(target, tokens) {
  const [head, ...rest] = tokens;
  if (!rest.length) {
    delete target[head];
    return;
  }
  if (target[head] !== null && typeof target[head] === "object") {
    const child = { ...target[head] };
    omitPath(child, rest);
    target[head] = child;
  }
}
