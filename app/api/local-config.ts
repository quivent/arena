import { readFile } from "node:fs/promises";
import path from "node:path";

export function trainingRoot() {
  if (process.env.COUNCIL_TRAINING_DIR) return process.env.COUNCIL_TRAINING_DIR;
  return path.join(process.cwd(), ".arena-state");
}

export function arenaRoot() {
  if (process.env.ARENA_DATA_DIR) return process.env.ARENA_DATA_DIR;
  return path.join(process.cwd(), ".arena-state");
}

export async function studioToken() {
  if (process.env.HIVE_STUDIO_TOKEN) return process.env.HIVE_STUDIO_TOKEN;
  const read = async (file: string) => { try { return (await readFile(file, "utf8")).trim(); } catch { return ""; } };
  const [current, legacy] = await Promise.all([
    read(path.join(arenaRoot(), "control", "operator-token")),
    read(path.join(trainingRoot(), "operator-token")),
  ]);
  if (current && legacy && current !== legacy) throw new Error("Arena operator token migration conflict");
  return current || legacy;
}

export function directChatEnabled() {
  return process.env.STUDIO_DIRECT_CHAT_ENABLED === "1" || process.env.ARENA_PROFILE === "local";
}
