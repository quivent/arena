import { readFile } from "node:fs/promises";
import path from "node:path";

export function trainingRoot() {
  if (process.env.COUNCIL_TRAINING_DIR) return process.env.COUNCIL_TRAINING_DIR;
  return path.join(process.cwd(), ".arena-state");
}

export async function studioToken() {
  if (process.env.HIVE_STUDIO_TOKEN) return process.env.HIVE_STUDIO_TOKEN;
  try { return (await readFile(path.join(trainingRoot(), "operator-token"), "utf8")).trim(); }
  catch { return ""; }
}

export function directChatEnabled() {
  return process.env.STUDIO_DIRECT_CHAT_ENABLED === "1" || trainingRoot().endsWith(".arena-state");
}
