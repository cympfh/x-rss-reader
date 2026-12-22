const JST = "Asia/Tokyo";

export function parseIso(value) {
  if (!value) return null;
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? null : d;
}

export function formatRelative(value, now = new Date()) {
  const d = parseIso(value);
  if (!d) return "";
  const diffSec = Math.max(0, Math.floor((now.getTime() - d.getTime()) / 1000));
  if (diffSec < 45) return "たった今";
  if (diffSec < 3600) return `${Math.floor(diffSec / 60)}分`;
  if (diffSec < 86400) return `${Math.floor(diffSec / 3600)}時間`;
  const parts = jstParts(d);
  const nowParts = jstParts(now);
  if (parts.year === nowParts.year) return `${parts.month}月${parts.day}日`;
  return `${parts.year}年${parts.month}月${parts.day}日`;
}

export function formatFullJst(value) {
  const d = parseIso(value);
  if (!d) return "";
  const p = jstParts(d);
  const hh = String(p.hour).padStart(2, "0");
  const mm = String(p.minute).padStart(2, "0");
  const ss = String(p.second).padStart(2, "0");
  return `${p.year}年${p.month}月${p.day}日 ${hh}:${mm}:${ss} JST`;
}

export function formatFetchTime(value) {
  if (!value) return "未取得";
  return formatFullJst(value);
}

function jstParts(date) {
  const fmt = new Intl.DateTimeFormat("en-US", {
    timeZone: JST,
    year: "numeric",
    month: "numeric",
    day: "numeric",
    hour: "numeric",
    minute: "numeric",
    second: "numeric",
    hourCycle: "h23",
  });
  const map = {};
  for (const part of fmt.formatToParts(date)) {
    if (part.type !== "literal") map[part.type] = part.value;
  }
  return {
    year: Number(map.year),
    month: Number(map.month),
    day: Number(map.day),
    hour: Number(map.hour),
    minute: Number(map.minute),
    second: Number(map.second),
  };
}
